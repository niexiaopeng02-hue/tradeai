-- TradeAI V2 Phase 4: AI Revenue Engine schema upgrade for PostgreSQL.
CREATE TABLE IF NOT EXISTS quotation_history (
    id SERIAL PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK (quantity >= 1),
    unit_price NUMERIC(12,4) NOT NULL CHECK (unit_price > 0),
    currency VARCHAR(10) NOT NULL DEFAULT 'USD',
    status VARCHAR(15) NOT NULL DEFAULT 'DRAFT',
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_quotation_history_status
        CHECK (status IN ('DRAFT','SENT','ACCEPTED','REJECTED','EXPIRED'))
);
CREATE INDEX IF NOT EXISTS ix_quotation_history_customer_id ON quotation_history(customer_id);
CREATE INDEX IF NOT EXISTS ix_quotation_history_product_id ON quotation_history(product_id);
CREATE INDEX IF NOT EXISTS ix_quotation_history_status ON quotation_history(status);
CREATE INDEX IF NOT EXISTS ix_quotation_history_created_at ON quotation_history(created_at);

CREATE TABLE IF NOT EXISTS pricing_rules (
    id SERIAL PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    min_quantity INTEGER NOT NULL,
    max_quantity INTEGER NOT NULL,
    discount_rate NUMERIC(6,4) NOT NULL DEFAULT 0,
    country_factor NUMERIC(6,4) NOT NULL DEFAULT 1,
    customer_level_factor NUMERIC(6,4) NOT NULL DEFAULT 1,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT ck_pricing_rule_min_quantity CHECK (min_quantity >= 1),
    CONSTRAINT ck_pricing_rule_quantity_range CHECK (max_quantity >= min_quantity),
    CONSTRAINT ck_pricing_rule_discount CHECK (discount_rate >= 0 AND discount_rate < 1)
);
CREATE INDEX IF NOT EXISTS ix_pricing_rules_product_id ON pricing_rules(product_id);

CREATE TABLE IF NOT EXISTS quote_analysis (
    id SERIAL PRIMARY KEY,
    quotation_id INTEGER NOT NULL REFERENCES quotation_history(id) ON DELETE CASCADE,
    recommended_price NUMERIC(12,4) NOT NULL,
    win_probability NUMERIC(6,4) NOT NULL,
    analysis_result JSON NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_quote_analysis_quotation_id ON quote_analysis(quotation_id);
CREATE INDEX IF NOT EXISTS ix_quote_analysis_created_at ON quote_analysis(created_at);
