-- TradeAI V2 Phase 1: apply to an existing PostgreSQL V1 database.
CREATE TABLE IF NOT EXISTS email_accounts (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    provider VARCHAR(20) NOT NULL,
    email VARCHAR(255) NOT NULL,
    access_token TEXT NOT NULL,
    refresh_token TEXT,
    sync_cursor VARCHAR(255),
    status VARCHAR(30) NOT NULL DEFAULT 'connected',
    last_sync_at TIMESTAMP,
    last_error TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_email_account_identity UNIQUE (user_id, provider, email)
);
CREATE INDEX IF NOT EXISTS ix_email_accounts_user_id ON email_accounts(user_id);
CREATE INDEX IF NOT EXISTS ix_email_accounts_provider ON email_accounts(provider);

ALTER TABLE inquiries ADD COLUMN IF NOT EXISTS source VARCHAR(40) NOT NULL DEFAULT 'manual';
ALTER TABLE inquiries ADD COLUMN IF NOT EXISTS external_message_id VARCHAR(255);
ALTER TABLE inquiries ADD COLUMN IF NOT EXISTS email_account_id INTEGER REFERENCES email_accounts(id) ON DELETE SET NULL;
ALTER TABLE inquiries ADD COLUMN IF NOT EXISTS attachments JSON NOT NULL DEFAULT '[]';
CREATE UNIQUE INDEX IF NOT EXISTS ix_inquiries_external_message_id
    ON inquiries(external_message_id) WHERE external_message_id IS NOT NULL;
