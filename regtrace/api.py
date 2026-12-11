"""Transport layer: read sources, create impact snapshots, record human review."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .graph import Graph
from .models import AnalysisRequest, ReviewRequest, SearchRequest
from .retrieval import Retriever
from .seed import load_seed
from .store import Conflict, Store

STATIC = Path(__file__).parent / "static"


def create_app(db_path: str | Path | None = None) -> FastAPI:
    nodes, edges, scenarios, sources, passages = load_seed()
    app = FastAPI(title="RegTrace", version="0.1.0", redoc_url=None,
                  description="Local learning prototype. Reviews accept an impact plan, not legal compliance.")
    app.state.graph = Graph(nodes, edges, scenarios)
    app.state.store = Store(db_path or os.environ.get("REGTRACE_DB_PATH", ".data/regtrace.sqlite3"))
    retriever = Retriever(sources, passages)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver", "[::1]"])

    @app.middleware("http")
    async def local_boundary(request: Request, call_next):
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

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/workspace")
    def workspace():
        graph = app.state.graph
        return {"name": "RegTrace", "description": "A fictional Luxembourg fund manager's regulatory knowledge workflow.",
                "nodes": [node.model_dump() for node in graph.nodes.values()],
                "edges": [edge.model_dump() for edge in graph.edges],
                "scenarios": [scenario.model_dump() for scenario in graph.scenarios.values()],
                "sources": [source.model_dump() for source in sources], "revision": graph.revision}

    @app.post("/api/search")
    def search(request: SearchRequest):
        return retriever.search(request.question)

    @app.post("/api/analyses", status_code=201)
    def analyse(request: AnalysisRequest):
        if request.scenario_id not in app.state.graph.scenarios:
            raise HTTPException(404, "Scenario not found.")
        try:
            plan = app.state.graph.analyse(request.scenario_id)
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
            return app.state.store.review(analysis_id, request, app.state.graph.revision)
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
