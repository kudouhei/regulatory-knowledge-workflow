"""Qdrant retrieval with a versioned corpus and optional grounded LLM answer.

Indexing is explicit. Changing source content, source versions or the embedding
configuration selects a new collection, without deleting another corpus.
"""

import hashlib
import json
import re
from uuid import NAMESPACE_URL, uuid5

from qdrant_client import QdrantClient, models

from .ai import AIClient
from .models import Passage, Source


class VectorRetriever:
    def __init__(self, settings, sources: list[Source], passages: list[Passage], ai: AIClient, client=None):
        self.settings = settings
        self.sources = {source.id: source for source in sources}
        self.passages = {passage.id: passage for passage in passages}
        self.ai = ai
        if not self.passages or len(self.passages) != len(passages):
            raise ValueError("The vector corpus requires unique, non-empty passage IDs.")
        if any(passage.source_id not in self.sources for passage in passages):
            raise ValueError("Every passage must reference a known source.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", settings.qdrant_collection):
            raise ValueError("Qdrant collection prefix must use letters, digits, underscores or hyphens.")
        corpus = {
            "format": "regtrace-vector-corpus-v1",
            "embedding_model": settings.embedding_model,
            "embedding_base_url": settings.embedding_base_url.rstrip("/"),
            "sources": [source.model_dump() for source in sorted(sources, key=lambda source: source.id)],
            "passages": [passage.model_dump() for passage in sorted(passages, key=lambda passage: passage.id)],
        }
        self.fingerprint = hashlib.sha256(json.dumps(corpus, sort_keys=True).encode()).hexdigest()
        self.collection = f"{settings.qdrant_collection}-{self.fingerprint[:16]}"
        local_path = getattr(settings, "qdrant_local_path", None)
        if client is not None:
            # A corpus update reuses the same connection, especially important
            # for local Qdrant's single-process directory lock.
            self.client = client
        elif local_path:
            # Official persistent local mode, useful before a Qdrant server is
            # available. One process owns the directory at a time.
            self.client = QdrantClient(path=local_path)
        else:
            self.client = QdrantClient(
                url=settings.qdrant_url, api_key=settings.qdrant_api_key,
                timeout=min(settings.request_timeout, 30), check_compatibility=False,
            )

    def close(self) -> None:
        self.client.close()

    def _filter(self) -> models.Filter:
        return models.Filter(must=[
            models.FieldCondition(key="workspace_id", match=models.MatchValue(value=self.settings.workspace_id)),
            models.FieldCondition(key="corpus_fingerprint", match=models.MatchValue(value=self.fingerprint)),
        ])

    def verify(self) -> None:
        try:
            exists = self.client.collection_exists(self.collection)
            if exists:
                count = self.client.count(self.collection, count_filter=self._filter(), exact=True).count
            else:
                count = 0
        except Exception:
            raise RuntimeError("Qdrant is unavailable. Check the configured vector database service.") from None
        if not exists or count != len(self.passages):
            raise RuntimeError(
                "This source/model snapshot has not been indexed completely. "
                "Run `python -m regtrace bootstrap` before searching."
            )

    def _citation(self, passage: Passage) -> dict:
        source = self.sources[passage.source_id]
        return {
            "id": passage.id, "source_id": source.id, "title": source.title,
            "text": passage.text, "section": passage.section, "url": source.url,
            "source_kind": source.kind, "version": source.version,
        }

    def bootstrap(self) -> dict:
        try:
            exists = self.client.collection_exists(self.collection)
            if exists:
                count = self.client.count(self.collection, count_filter=self._filter(), exact=True).count
                if count == len(self.passages):
                    return {"backend": "qdrant", "collection": self.collection,
                            "passages": count, "created": False, "embedding_model": self.settings.embedding_model}
                if count > len(self.passages):
                    raise RuntimeError("The existing corpus index contains unexpected records; inspect it before re-indexing.")
        except RuntimeError:
            raise
        except Exception:
            raise RuntimeError("Qdrant is unavailable. Start the vector database before indexing.") from None

        passages = sorted(self.passages.values(), key=lambda passage: passage.id)
        texts = [f"{self.sources[p.source_id].title}\n{p.section}\n{p.text}" for p in passages]
        vectors = []
        for start in range(0, len(texts), 64):
            vectors.extend(self.ai.embed(texts[start:start + 64]))
        dimension = len(vectors[0])
        try:
            if not exists:
                try:
                    self.client.create_collection(
                        self.collection,
                        vectors_config=models.VectorParams(size=dimension, distance=models.Distance.COSINE),
                    )
                except Exception:
                    # A second bootstrap process may have created this collection.
                    if not self.client.collection_exists(self.collection):
                        raise
            configuration = self.client.get_collection(self.collection).config.params.vectors
            if not isinstance(configuration, models.VectorParams) or configuration.size != dimension:
                raise RuntimeError("The stored vector dimension differs from the configured embedding model.")
            points = [
                models.PointStruct(
                    id=str(uuid5(NAMESPACE_URL, f"regtrace:{self.settings.workspace_id}:{self.fingerprint}:{passage.id}")),
                    vector=vector,
                    payload={**self._citation(passage), "passage_id": passage.id,
                             "node_ids": passage.node_ids, "workspace_id": self.settings.workspace_id,
                             "corpus_fingerprint": self.fingerprint, "embedding_model": self.settings.embedding_model},
                )
                for passage, vector in zip(passages, vectors)
            ]
            self.client.upsert(self.collection, points=points, wait=True)
        except RuntimeError:
            raise
        except Exception:
            raise RuntimeError("Could not write the Qdrant index. Check database connectivity and vector configuration.") from None
        self.verify()
        return {"backend": "qdrant", "collection": self.collection,
                "passages": len(passages), "created": not exists,
                "embedding_model": self.settings.embedding_model}

    def search(self, question: str) -> dict:
        self.verify()
        vector = self.ai.embed([question])[0]
        try:
            hits = self.client.query_points(
                self.collection, query=vector, query_filter=self._filter(),
                limit=self.settings.retrieval_top_k, score_threshold=self.settings.vector_min_score,
                with_payload=True,
            ).points
        except Exception:
            raise RuntimeError("Vector retrieval failed. Check Qdrant and the embedding model configuration.") from None
        selected = []
        for hit in hits:
            passage_id = (hit.payload or {}).get("passage_id")
            if passage_id not in self.passages:
                raise RuntimeError("The stored vector index does not match the configured source corpus.")
            # Read source text from the configured, fingerprinted corpus, not model output.
            selected.append(self.passages[passage_id])
        citations = [self._citation(passage) for passage in selected]
        generated = None
        if citations and self.settings.llm_enabled:
            generated = self.ai.answer(question, citations)
        answer = (
            generated["answer"] if generated
            else "\n\n".join(f"[{c['id']}] {c['text']}" for c in citations)
            or "I cannot answer this from the available sources."
        )
        return {
            "mode": "rag" if self.settings.llm_enabled else "vector",
            "abstained": generated["abstained"] if generated else not bool(citations),
            "answer": answer,
            "citations": citations,
            "related_node_ids": sorted({node_id for passage in selected for node_id in passage.node_ids}),
            "message": (
                "Semantic retrieval from Qdrant. The LLM is instructed to use retrieved context. "
                "Citation IDs are checked, but factual and legal sufficiency still require human review."
                if self.settings.llm_enabled else
                "Semantic retrieval from Qdrant. These are matched source passages, not a generated answer or a legal determination."
            ),
            "retrieval": {"backend": "qdrant", "embedding_model": self.settings.embedding_model,
                          "collection": self.collection, "top_k": self.settings.retrieval_top_k},
            "generation": {"enabled": self.settings.llm_enabled,
                           "model": self.settings.llm_model if self.settings.llm_enabled else None,
                           "cited_passage_ids": generated["cited_passage_ids"] if generated else []},
        }
