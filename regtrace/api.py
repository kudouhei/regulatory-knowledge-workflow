"""Transport layer: read sources, create impact snapshots, record human review."""

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool

from .graph import Graph
from .config import Settings
from .document_store import DocumentStore
from .knowledge import KnowledgeService
from .models import AnalysisRequest, ReviewRequest, SearchRequest
from .seed import load_seed
from .store import Conflict, Store
from .upload_limits import UploadSizeLimitMiddleware

STATIC = Path(__file__).parent / "static"


def create_app(db_path: str | Path | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    nodes, edges, scenarios, sources, passages = load_seed()
    review_store = Store(db_path or os.environ.get("REGTRACE_DB_PATH", ".data/regtrace.sqlite3"))
    documents = DocumentStore(review_store.path, settings.workspace_id)
    knowledge = KnowledgeService(settings, documents, sources, passages)
    repository = None
    if settings.graph_backend == "neo4j":
        from .neo4j_store import Neo4jGraphRepository
        repository = Neo4jGraphRepository(settings)

    @asynccontextmanager
    async def lifespan(app):
        yield
        if repository:
            repository.close()
        knowledge.close()

    app = FastAPI(title="RegTrace", version="0.3.0", redoc_url=None, lifespan=lifespan,
                  description="Local learning prototype. Reviews accept an impact plan, not legal compliance.")
    app.state.settings = settings
    app.state.graph = Graph(nodes, edges, scenarios)
    app.state.graph_repository = repository
    app.state.retriever = knowledge
    app.state.knowledge = knowledge
    app.state.documents = documents
    app.state.store = review_store
    app.add_middleware(UploadSizeLimitMiddleware)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", "[::1]"])

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
        if request.method == "POST" and request.url.path == "/api/documents":
            try:
                declared_size = int(request.headers.get("content-length", "0"))
            except ValueError:
                return JSONResponse({"detail": "Invalid upload size."}, status_code=400)
            if declared_size > 11 * 1024 * 1024:
                return JSONResponse({"detail": "Upload a PDF or DOCX file no larger than 10 MiB."}, status_code=413)
        # Same-origin browser writes only. CLI/test clients can omit Origin.
        origin = request.headers.get("origin")
        if request.method not in {"GET", "HEAD", "OPTIONS"} and origin:
            try:
                parsed = urlsplit(origin)
            except ValueError:
                return JSONResponse({"detail": "Invalid request origin."}, status_code=403)
            if parsed.scheme not in {"http", "https"} or parsed.netloc != request.headers.get("host"):
                return JSONResponse({"detail": "Cross-origin requests are not allowed."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith("/docs"):
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers["Cache-Control"] = "no-store"
        return response

    def get_analysis(analysis_id: str) -> dict:
        try:
            return app.state.store.get(analysis_id)
        except KeyError:
            raise HTTPException(404, "Analysis not found.") from None

    def current_graph() -> Graph:
        if repository is None:
            return app.state.graph
        try:
            return repository.load()
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.get("/api/integrations")
    def integrations():
        graph_state = {"backend": settings.graph_backend, "status": "ready"}
        vector_state = {"backend": settings.search_backend, "status": "ready"}
        if repository:
            try:
                repository.load()
            except RuntimeError as exc:
                message = str(exc)
                graph_state.update(status="not_initialized" if "not been initialized" in message else "unavailable", message=message)
        if settings.search_backend == "qdrant":
            vector_state.update(embedding_model=settings.embedding_model, collection=knowledge.collection)
            try:
                knowledge.verify()
            except RuntimeError as exc:
                message = str(exc)
                vector_state.update(status="not_initialized" if "not been indexed" in message else "unavailable", message=message)
        return {"mode": settings.mode, "graph": graph_state, "vector": vector_state,
                "llm": {"backend": "openai_compatible" if settings.llm_enabled else "disabled",
                        "enabled": settings.llm_enabled,
                        "model": settings.llm_model if settings.llm_enabled else None,
                        "status": "configured" if settings.llm_enabled else "disabled",
                        "message": "Model availability is verified when a question is answered." if settings.llm_enabled else None}}

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/workspace")
    def workspace():
        graph = current_graph()
        return {"name": "RegTrace", "description": "A fictional Luxembourg fund manager's regulatory knowledge workflow.",
                "nodes": [node.model_dump() for node in graph.nodes.values()],
                "edges": [edge.model_dump() for edge in graph.edges],
                "scenarios": [scenario.model_dump() for scenario in graph.scenarios.values()],
                "sources": [source.model_dump() for source in knowledge.source_list()], "revision": graph.revision}

    @app.get("/api/sources")
    def list_sources():
        # Document ingestion and knowledge search remain available even while
        # the independent Neo4j dependency graph is temporarily unavailable.
        return [source.model_dump() for source in knowledge.source_list()]

    @app.post("/api/search")
    def search(request: SearchRequest):
        try:
            return knowledge.search(request.question)
        except RuntimeError as exc:
            raise HTTPException(503, str(exc)) from exc

    @app.get("/api/documents")
    def list_documents():
        return {"documents": documents.list(), "indexing": knowledge.index_state()}

    @app.post("/api/documents", status_code=201)
    async def upload_document(file: UploadFile = File(...)):
        from .documents import DocumentParseError, parse_document
        try:
            content = await file.read(10 * 1024 * 1024 + 1)
            if len(content) > 10 * 1024 * 1024:
                raise HTTPException(413, "Upload a PDF or DOCX file no larger than 10 MiB.")
            parsed = await run_in_threadpool(parse_document, file.filename or "", content)
            return await run_in_threadpool(knowledge.add, parsed, content)
        except (DocumentParseError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        finally:
            await file.close()

    @app.post("/api/documents/reindex")
    def reindex_documents():
        return knowledge.reindex()

    @app.get("/api/documents/{document_id}")
    def document_detail(document_id: str):
        try:
            return documents.detail(document_id)
        except KeyError:
            raise HTTPException(404, "Document not found.") from None

    @app.get("/api/documents/{document_id}/file")
    def original_document(document_id: str):
        try:
            row = documents.get(document_id)
        except KeyError:
            raise HTTPException(404, "Document not found.") from None
        return Response(row["original"], media_type=row["media_type"],
                        headers={"Content-Disposition": "attachment; filename*=UTF-8''" + quote(row["filename"], safe="")})

    @app.delete("/api/documents/{document_id}")
    def remove_document(document_id: str):
        try:
            return knowledge.remove(document_id)
        except KeyError:
            raise HTTPException(404, "Document not found.") from None

    @app.post("/api/analyses", status_code=201)
    def analyse(request: AnalysisRequest):
        graph = current_graph()
        if request.scenario_id not in graph.scenarios:
            raise HTTPException(404, "Scenario not found.")
        try:
            plan = graph.analyse(request.scenario_id)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return app.state.store.create(plan)

    @app.get("/api/analyses")
    def analyses():
        return app.state.store.list()

    @app.get("/api/analyses/{analysis_id}")
    def analysis(analysis_id: str):
        return get_analysis(analysis_id)

    @app.post("/api/analyses/{analysis_id}/review")
    def review(analysis_id: str, request: ReviewRequest):
        try:
            return app.state.store.review(analysis_id, request, current_graph().revision)
        except KeyError:
            raise HTTPException(404, "Analysis not found.") from None
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/analyses/{analysis_id}/export")
    def export(analysis_id: str):
        payload = {"format": "regtrace-impact-plan-v1", "notice": "Synthetic example. Review accepts or rejects a reassessment plan; recommended actions have not been executed.",
                   "analysis": get_analysis(analysis_id)}
        return Response(json.dumps(payload, ensure_ascii=False, indent=2), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="regtrace-{payload["analysis"]["id"]}.json"'})

    @app.get("/", include_in_schema=False)
    def index():
        if not (STATIC / "index.html").is_file():
            return HTMLResponse(
                "<h1>RegTrace API is running</h1>"
                "<p>Build the Angular frontend from the project directory, then restart this server:</p>"
                "<pre>npm --prefix frontend ci\nnpm --prefix frontend run build</pre>"
                '<p>The backend API is ready at <a href="/docs">/docs</a>.</p>',
                status_code=503,
            )
        return FileResponse(STATIC / "index.html")

    # Angular emits a static application here. API routes are registered first.
    # A fresh source checkout can run the API without having built the UI yet.
    if STATIC.is_dir():
        app.mount("/", StaticFiles(directory=STATIC), name="frontend")
    return app
