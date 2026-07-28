-- TradeAI trial-readiness hardening: per-user product ownership and real RAG metadata.
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE products ADD COLUMN IF NOT EXISTS owner_user_id INTEGER;
UPDATE products p
SET owner_user_id = COALESCE(
    (SELECT c.owner_user_id
     FROM quotation_history q
     JOIN customers c ON c.id = q.customer_id
     WHERE q.product_id = p.id
     ORDER BY q.created_at ASC
     LIMIT 1),
    (SELECT id FROM users ORDER BY id ASC LIMIT 1)
)
WHERE owner_user_id IS NULL;
ALTER TABLE products ALTER COLUMN owner_user_id SET NOT NULL;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'fk_products_owner_user') THEN
        ALTER TABLE products ADD CONSTRAINT fk_products_owner_user
            FOREIGN KEY (owner_user_id) REFERENCES users(id) ON DELETE CASCADE;
    END IF;
END $$;
CREATE INDEX IF NOT EXISTS ix_products_owner_user_id ON products(owner_user_id);
ALTER TABLE products DROP CONSTRAINT IF EXISTS products_product_code_key;
DROP INDEX IF EXISTS ix_products_product_code;
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_product_owner_code') THEN
        ALTER TABLE products ADD CONSTRAINT uq_product_owner_code UNIQUE(owner_user_id, product_code);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS knowledge_documents (
    id SERIAL PRIMARY KEY,
    owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    filename VARCHAR(255) NOT NULL,
    content_type VARCHAR(160) NOT NULL,
    size_bytes INTEGER NOT NULL,
    product_code VARCHAR(80),
    status VARCHAR(30) NOT NULL DEFAULT 'processing',
    embedding_model VARCHAR(160) NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    storage_path TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_owner ON knowledge_documents(owner_user_id);
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_product_code ON knowledge_documents(product_code);
CREATE INDEX IF NOT EXISTS ix_knowledge_documents_status ON knowledge_documents(status);

CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id SERIAL PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES knowledge_documents(id) ON DELETE CASCADE,
    owner_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    filename VARCHAR(255) NOT NULL,
    product_code VARCHAR(80),
    page_or_sheet VARCHAR(120),
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding JSON NOT NULL,
    embedding_vector vector(1536),
    embedding_model VARCHAR(160) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_knowledge_chunk_index UNIQUE(document_id, chunk_index)
);
ALTER TABLE knowledge_chunks ADD COLUMN IF NOT EXISTS embedding_vector vector(1536);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_document ON knowledge_chunks(document_id);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_owner ON knowledge_chunks(owner_user_id);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_product ON knowledge_chunks(product_id);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_product_code ON knowledge_chunks(product_code);
CREATE INDEX IF NOT EXISTS ix_knowledge_chunks_embedding_vector
    ON knowledge_chunks USING hnsw (embedding_vector vector_cosine_ops);
