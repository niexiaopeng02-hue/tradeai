-- TradeAI V2 Phase 2: AI CRM schema upgrade for an existing PostgreSQL database.
ALTER TABLE customers ADD COLUMN IF NOT EXISTS owner_user_id INTEGER REFERENCES users(id) ON DELETE CASCADE;
UPDATE customers
SET owner_user_id = (SELECT id FROM users ORDER BY id LIMIT 1)
WHERE owner_user_id IS NULL;
ALTER TABLE customers ALTER COLUMN owner_user_id SET NOT NULL;

ALTER TABLE customers ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'NEW';
ALTER TABLE customers ADD COLUMN IF NOT EXISTS customer_level VARCHAR(1) NOT NULL DEFAULT 'C';
ALTER TABLE customers ADD COLUMN IF NOT EXISTS last_contact_time TIMESTAMP;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS next_follow_up_time TIMESTAMP;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS customer_notes TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS ai_summary TEXT;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS total_inquiries INTEGER NOT NULL DEFAULT 0;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS total_quotations INTEGER NOT NULL DEFAULT 0;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP NOT NULL DEFAULT NOW();

DO $$ BEGIN
    ALTER TABLE customers ADD CONSTRAINT ck_customer_status
        CHECK (status IN ('NEW','CONTACTED','QUOTED','NEGOTIATING','WON','LOST'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE customers ADD CONSTRAINT ck_customer_level
        CHECK (customer_level IN ('A','B','C'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS ix_customers_owner_user_id ON customers(owner_user_id);
CREATE INDEX IF NOT EXISTS ix_customers_status ON customers(status);
CREATE INDEX IF NOT EXISTS ix_customers_customer_level ON customers(customer_level);
CREATE INDEX IF NOT EXISTS ix_customers_next_follow_up_time ON customers(next_follow_up_time);

CREATE TABLE IF NOT EXISTS customer_activities (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    activity_type VARCHAR(20) NOT NULL,
    content TEXT NOT NULL,
    related_id INTEGER,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_customer_activity_type
        CHECK (activity_type IN ('EMAIL','INQUIRY','QUOTATION','FOLLOW_UP','NOTE'))
);
CREATE INDEX IF NOT EXISTS ix_customer_activities_customer_id ON customer_activities(customer_id);
CREATE INDEX IF NOT EXISTS ix_customer_activities_type ON customer_activities(activity_type);
CREATE INDEX IF NOT EXISTS ix_customer_activities_created_at ON customer_activities(created_at);

UPDATE customers c SET
    total_inquiries = (SELECT COUNT(*) FROM inquiries i WHERE i.customer_id = c.id),
    total_quotations = (
        SELECT COUNT(*) FROM quotations q
        JOIN inquiries i ON i.id = q.inquiry_id
        WHERE i.customer_id = c.id
    );
