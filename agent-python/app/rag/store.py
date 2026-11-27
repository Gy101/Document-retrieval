from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.config import Settings
from app.rag.chunking import Chunk

log = logging.getLogger(__name__)


@dataclass
class SearchHit:
    chunk_id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)
    score: float = 0.0


class MemoryVectorStore:
    def __init__(self, dim: int):
        self.dim = dim
        self._texts: dict[str, str] = {}
        self._metadata: dict[str, dict[str, Any]] = {}
        self._vectors: dict[str, np.ndarray] = {}

    def upsert(self, chunks: list[Chunk], vectors: np.ndarray) -> None:
        for chunk, vector in zip(chunks, vectors):
            self._texts[chunk.chunk_id] = chunk.text
            self._metadata[chunk.chunk_id] = chunk.metadata
            self._vectors[chunk.chunk_id] = np.asarray(vector, dtype=np.float32)

    def delete_template(self, template_id: int) -> None:
        ids = [
            chunk_id
            for chunk_id, meta in self._metadata.items()
            if int(meta.get("template_id", -1)) == template_id
        ]
        for chunk_id in ids:
            self._texts.pop(chunk_id, None)
            self._metadata.pop(chunk_id, None)
            self._vectors.pop(chunk_id, None)

    def count_template(self, template_id: int) -> int:
        return sum(
            1
            for meta in self._metadata.values()
            if int(meta.get("template_id", -1)) == template_id
        )

    def search(self, vector: np.ndarray, limit: int = 20) -> list[SearchHit]:
        if not self._vectors:
            return []
        query = np.asarray(vector, dtype=np.float32)
        scored: list[SearchHit] = []
        for chunk_id, stored in self._vectors.items():
            score = float(np.dot(query, stored))
            scored.append(
                SearchHit(
                    chunk_id=chunk_id,
                    text=self._texts[chunk_id],
                    metadata=self._metadata[chunk_id],
                    score=score,
                )
            )
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:limit]


class PgVectorStore:
    """pgvector-backed store. Requires CREATE EXTENSION vector and a reachable DB."""

    def __init__(self, settings: Settings):
        self.dsn = settings.postgres_dsn
        self.dim = settings.embedding_dim
        self._init_schema()

    def _connect(self):
        import psycopg
        from pgvector.psycopg import register_vector

        conn = psycopg.connect(self.dsn)
        register_vector(conn)
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS rag_chunk (
                    chunk_id TEXT PRIMARY KEY,
                    template_id BIGINT NOT NULL,
                    text TEXT NOT NULL,
                    metadata JSONB NOT NULL DEFAULT '{{}}'::jsonb,
                    embedding vector({self.dim}) NOT NULL,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunk_template ON rag_chunk(template_id)"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunk_embedding "
                "ON rag_chunk USING hnsw (embedding vector_cosine_ops)"
            )
            conn.commit()

    def upsert(self, chunks: list[Chunk], vectors: np.ndarray) -> None:
        if not chunks:
            return
        with self._connect() as conn:
            for chunk, vector in zip(chunks, vectors):
                conn.execute(
                    """
                    INSERT INTO rag_chunk(chunk_id, template_id, text, metadata, embedding)
                    VALUES (%s, %s, %s, %s::jsonb, %s)
                    ON CONFLICT (chunk_id) DO UPDATE SET
                      text = EXCLUDED.text,
                      metadata = EXCLUDED.metadata,
                      embedding = EXCLUDED.embedding,
                      updated_at = now()
                    """,
                    (
                        chunk.chunk_id,
                        int(chunk.metadata.get("template_id", 0)),
                        chunk.text,
                        json.dumps(chunk.metadata, ensure_ascii=False),
                        np.asarray(vector, dtype=np.float32),
                    ),
                )
            conn.commit()

    def delete_template(self, template_id: int) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM rag_chunk WHERE template_id = %s", (template_id,))
            conn.commit()

    def count_template(self, template_id: int) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM rag_chunk WHERE template_id = %s", (template_id,)
            ).fetchone()
        return int(row[0]) if row else 0

    def search(self, vector: np.ndarray, limit: int = 20) -> list[SearchHit]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT chunk_id, text, metadata, 1 - (embedding <=> %s::vector) AS score
                FROM rag_chunk
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (np.asarray(vector, dtype=np.float32), np.asarray(vector, dtype=np.float32), limit),
            ).fetchall()
        return [
            SearchHit(chunk_id=row[0], text=row[1], metadata=row[2] or {}, score=float(row[3]))
            for row in rows
        ]


def build_store(settings: Settings):
    if settings.vector_store.lower() == "pgvector":
        try:
            return PgVectorStore(settings)
        except Exception as exc:  # noqa: BLE001
            log.warning("pgvector 不可用，回退到内存向量库: %s", exc)
    return MemoryVectorStore(settings.embedding_dim)
