-- TradeAI V2 Phase 3: AI Sales Copilot schema upgrade for PostgreSQL.
ALTER TABLE customers ADD COLUMN IF NOT EXISTS opportunity_score INTEGER NOT NULL DEFAULT 0;
ALTER TABLE customers ADD COLUMN IF NOT EXISTS opportunity_level VARCHAR(10) NOT NULL DEFAULT 'LOW';
ALTER TABLE customers ADD COLUMN IF NOT EXISTS last_ai_analysis_time TIMESTAMP;

DO $$ BEGIN
    ALTER TABLE customers ADD CONSTRAINT ck_customer_opportunity_score
        CHECK (opportunity_score >= 0 AND opportunity_score <= 100);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
DO $$ BEGIN
    ALTER TABLE customers ADD CONSTRAINT ck_customer_opportunity_level
        CHECK (opportunity_level IN ('HIGH','MEDIUM','LOW'));
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;

CREATE INDEX IF NOT EXISTS ix_customers_opportunity_score ON customers(opportunity_score);
CREATE INDEX IF NOT EXISTS ix_customers_opportunity_level ON customers(opportunity_level);

CREATE TABLE IF NOT EXISTS sales_tasks (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    task_type VARCHAR(30) NOT NULL,
    priority VARCHAR(10) NOT NULL,
    content TEXT NOT NULL,
    status VARCHAR(10) NOT NULL DEFAULT 'TODO',
    due_date TIMESTAMP NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_sales_task_type CHECK (
        task_type IN ('REPLY_INQUIRY','FOLLOW_UP_QUOTATION','CUSTOMER_REACTIVATE','SEND_UPDATE')
    ),
    CONSTRAINT ck_sales_task_priority CHECK (priority IN ('HIGH','MEDIUM','LOW')),
    CONSTRAINT ck_sales_task_status CHECK (status IN ('TODO','DONE','IGNORED'))
);
CREATE INDEX IF NOT EXISTS ix_sales_tasks_customer_id ON sales_tasks(customer_id);
CREATE INDEX IF NOT EXISTS ix_sales_tasks_status ON sales_tasks(status);
CREATE INDEX IF NOT EXISTS ix_sales_tasks_priority ON sales_tasks(priority);
CREATE INDEX IF NOT EXISTS ix_sales_tasks_due_date ON sales_tasks(due_date);
CREATE INDEX IF NOT EXISTS ix_sales_tasks_created_at ON sales_tasks(created_at);
