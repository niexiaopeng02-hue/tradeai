-- TradeAI V2 Phase 5: product delivery, audit, quotation versioning and settings.
ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(20) NOT NULL DEFAULT 'ADMIN';
CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);

ALTER TABLE customers ADD COLUMN IF NOT EXISTS phone VARCHAR(60);
ALTER TABLE products ADD COLUMN IF NOT EXISTS minimum_price NUMERIC(12,2);
UPDATE products SET minimum_price = price * 0.72 WHERE minimum_price IS NULL;
ALTER TABLE quotation_history ADD COLUMN IF NOT EXISTS payment_term VARCHAR(255)
    NOT NULL DEFAULT '30% deposit, 70% before shipment';
ALTER TABLE quotation_history ADD COLUMN IF NOT EXISTS delivery_time VARCHAR(120)
    NOT NULL DEFAULT '20–25 days';

CREATE TABLE IF NOT EXISTS audit_logs (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    action VARCHAR(80) NOT NULL,
    resource_type VARCHAR(80) NOT NULL,
    resource_id VARCHAR(80),
    before_data JSON,
    after_data JSON,
    ip_address VARCHAR(64),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_audit_logs_user_id ON audit_logs(user_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS ix_audit_logs_resource_type ON audit_logs(resource_type);
CREATE INDEX IF NOT EXISTS ix_audit_logs_resource_id ON audit_logs(resource_id);
CREATE INDEX IF NOT EXISTS ix_audit_logs_created_at ON audit_logs(created_at);

CREATE TABLE IF NOT EXISTS quotation_versions (
    id SERIAL PRIMARY KEY,
    quotation_history_id INTEGER NOT NULL REFERENCES quotation_history(id) ON DELETE CASCADE,
    version_number INTEGER NOT NULL,
    unit_price NUMERIC(12,4) NOT NULL,
    quantity INTEGER NOT NULL,
    currency VARCHAR(10) NOT NULL,
    payment_term VARCHAR(255) NOT NULL,
    delivery_time VARCHAR(120) NOT NULL,
    change_reason TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_quotation_version_number UNIQUE (quotation_history_id, version_number)
);
CREATE INDEX IF NOT EXISTS ix_quotation_versions_quotation_id ON quotation_versions(quotation_history_id);
CREATE INDEX IF NOT EXISTS ix_quotation_versions_created_by ON quotation_versions(created_by);
CREATE INDEX IF NOT EXISTS ix_quotation_versions_created_at ON quotation_versions(created_at);

CREATE TABLE IF NOT EXISTS system_settings (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    setting_key VARCHAR(120) NOT NULL,
    setting_value TEXT NOT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_system_setting_user_key UNIQUE (user_id, setting_key)
);
CREATE INDEX IF NOT EXISTS ix_system_settings_user_id ON system_settings(user_id);
CREATE INDEX IF NOT EXISTS ix_system_settings_key ON system_settings(setting_key);
