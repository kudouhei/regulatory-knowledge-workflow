"""Run with: python -m regtrace [--port 8000]."""

import argparse
import json
import os

import uvicorn

from .api import create_app
from .config import Settings


def bootstrap(settings: Settings) -> dict:
    """Explicit, idempotent imports: never replace an edited Neo4j workspace."""
    from .seed import load_seed

    nodes, edges, scenarios, sources, passages = load_seed()
    report = {}
    if settings.graph_backend == "neo4j":
        from .neo4j_store import Neo4jGraphRepository
        graph = Neo4jGraphRepository(settings)
        try:
            graph.verify()
            report["graph"] = graph.bootstrap(nodes, edges, scenarios)
        finally:
            graph.close()
    if settings.search_backend == "qdrant":
        from .document_store import DocumentStore
        from .knowledge import KnowledgeService
        documents = DocumentStore(os.environ.get("REGTRACE_DB_PATH", ".data/regtrace.sqlite3"), settings.workspace_id)
        knowledge = KnowledgeService(settings, documents, sources, passages)
        try:
            result = knowledge.reindex()
            if result["status"] != "ready":
                raise RuntimeError(result["message"])
            report["vector"] = {**result, "collection": knowledge.collection, "passages": len(knowledge.passages)}
        finally:
            knowledge.close()
    return report or {"mode": "offline", "message": "Offline fixtures need no service initialization."}


def main():
    parser = argparse.ArgumentParser(description="Run the local RegTrace learning prototype.")
    parser.add_argument("command", choices=["serve", "bootstrap"], default="serve", nargs="?")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    settings = Settings.from_env()
    if args.command == "bootstrap":
        try:
            print(json.dumps(bootstrap(settings), indent=2))
        except RuntimeError as exc:
            parser.exit(1, str(exc) + "\n")
        return
    uvicorn.run(create_app(settings=settings), host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
