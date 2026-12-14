"""One active corpus and one database connection across uploads and queries."""

from threading import RLock

from .config import Settings
from .document_store import DocumentStore
from .retrieval import Retriever


class KnowledgeService:
    def __init__(self, settings: Settings, documents: DocumentStore, sources, passages):
        self.settings = settings
        self.documents = documents
        self.base_sources = sources
        self.base_passages = passages
        self.lock = RLock()
        self.ai = None
        self.retriever = None
        if settings.search_backend == "qdrant":
            from .ai import AIClient
            self.ai = AIClient(settings)
        self._refresh()

    def _refresh(self):
        uploaded_sources, uploaded_passages = self.documents.corpus()
        self.sources = self.base_sources + uploaded_sources
        self.passages = self.base_passages + uploaded_passages
        if self.settings.search_backend == "qdrant":
            from .vector_search import VectorRetriever
            client = self.retriever.client if self.retriever else None
            self.retriever = VectorRetriever(self.settings, self.sources, self.passages, self.ai, client=client)
        else:
            self.retriever = Retriever(self.sources, self.passages)

    @property
    def collection(self):
        return getattr(self.retriever, "collection", None)

    def verify(self):
        with self.lock:
            if self.settings.search_backend == "qdrant":
                self.retriever.verify()

    def index_state(self) -> dict:
        try:
            self.verify()
            return {"status": "ready", "message": "The current sources are available for search."}
        except RuntimeError as exc:
            return {"status": "pending" if "not been indexed" in str(exc) else "error", "message": str(exc)}

    def _index(self) -> dict:
        self._refresh()
        if self.settings.search_backend == "qdrant":
            self.retriever.bootstrap()
        return {"status": "ready", "message": "Parsed sources are indexed and available for search."}

    def reindex(self) -> dict:
        with self.lock:
            try:
                return self._index()
            except RuntimeError as exc:
                # The active corpus already changed. Searches must not silently
                # use an old index that omits an upload or includes a removed file.
                return {"status": "error", "message": str(exc)}

    def add(self, parsed: dict, original: bytes) -> dict:
        with self.lock:
            summary, duplicate = self.documents.save(parsed, original)
            return {"document": summary, "duplicate": duplicate, "indexing": self.reindex()}

    def remove(self, document_id: str) -> dict:
        with self.lock:
            self.documents.delete(document_id)
            return {"deleted_id": document_id, "indexing": self.reindex()}

    def search(self, question: str) -> dict:
        with self.lock:
            return self.retriever.search(question)

    def source_list(self):
        with self.lock:
            return list(self.sources)

    def close(self):
        if self.settings.search_backend == "qdrant":
            self.retriever.close()
        if self.ai:
            self.ai.close()
