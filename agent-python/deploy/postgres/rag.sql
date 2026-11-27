CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS rag_chunk (
    chunk_id    TEXT PRIMARY KEY,
    template_id BIGINT NOT NULL,
    text        TEXT NOT NULL,
    metadata    JSONB NOT NULL DEFAULT '{}'::jsonb,
    embedding   vector(256) NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_rag_chunk_template
    ON rag_chunk (template_id);

CREATE INDEX IF NOT EXISTS idx_rag_chunk_embedding
    ON rag_chunk USING hnsw (embedding vector_cosine_ops);
