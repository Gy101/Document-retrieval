from __future__ import annotations

import json
import logging

from app.config import Settings
from app.rag.chunking import chunk_knowledge
from app.rag.embeddings import Embedder, build_embedder, tokenize
from app.rag.store import SearchHit, build_store

log = logging.getLogger(__name__)


class RAGService:
    def __init__(self, settings: Settings, embedder: Embedder | None = None):
        self.settings = settings
        self.embedder = embedder or build_embedder(settings)
        self.store = build_store(settings)

    def ingest_template(self, template_id: int, knowledge: dict) -> int:
        chunks = chunk_knowledge(template_id, knowledge)
        if not chunks:
            return 0
        self.store.delete_template(template_id)
        vectors = self.embedder.embed([chunk.text for chunk in chunks])
        self.store.upsert(chunks, vectors)
        log.info("template %s ingested: %s chunks", template_id, len(chunks))
        return len(chunks)

    def has_template(self, template_id: int) -> bool:
        return self.store.count_template(template_id) > 0

    def search(self, query: str, template_id: int, limit: int | None = None) -> list[SearchHit]:
        limit = limit or self.settings.rag_top_k
        query_vector = self.embedder.embed([query])[0]
        candidates = self.store.search(query_vector, max(limit * 4, 20))
        query_tokens = set(tokenize(query))
        reranked: list[SearchHit] = []
        for hit in candidates:
            if int(hit.metadata.get("template_id", -1)) != template_id:
                continue
            doc_tokens = set(tokenize(hit.text))
            overlap = len(query_tokens & doc_tokens) / max(len(query_tokens), 1)
            hit.score = 0.7 * hit.score + 0.3 * overlap
            reranked.append(hit)
        reranked.sort(key=lambda item: item.score, reverse=True)
        return reranked[:limit]

    @staticmethod
    def as_context(hits: list[SearchHit]) -> str:
        return json.dumps(
            [
                {
                    "chunk_id": hit.chunk_id,
                    "text": hit.text,
                    "anchor": hit.metadata.get("anchor"),
                    "kind": hit.metadata.get("kind"),
                    "score": round(hit.score, 4),
                }
                for hit in hits
            ],
            ensure_ascii=False,
        )
