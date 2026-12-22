-- EquipOps-Agent PostgreSQL 16 Schema
-- Matches SQLAlchemy ORM definitions in backend/app/db/models.py

CREATE TABLE IF NOT EXISTS devices (
    id            VARCHAR(64) PRIMARY KEY,
    name          VARCHAR(128) NOT NULL,
    category      VARCHAR(64) NOT NULL,
    brand         VARCHAR(64) NOT NULL,
    model         VARCHAR(128) NOT NULL,
    line_name     VARCHAR(128) NOT NULL,
    doc_id        VARCHAR(64) NOT NULL,
    status        VARCHAR(32) NOT NULL DEFAULT 'normal',
    installed_at  TIMESTAMPTZ,
    specs_json    JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS idx_devices_doc_id ON devices (doc_id);
CREATE INDEX IF NOT EXISTS idx_devices_status ON devices (status);

CREATE TABLE IF NOT EXISTS bom_components (
    id                  SERIAL PRIMARY KEY,
    device_id           VARCHAR(64) NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    parent_id           INTEGER REFERENCES bom_components(id) ON DELETE CASCADE,
    part_code           VARCHAR(64) NOT NULL,
    part_name           VARCHAR(128) NOT NULL,
    spec                VARCHAR(256) NOT NULL DEFAULT '',
    is_wear_part        BOOLEAN NOT NULL DEFAULT FALSE,
    replace_cycle_days  INTEGER,
    last_replaced_at    TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_bom_device_id ON bom_components (device_id);
CREATE INDEX IF NOT EXISTS idx_bom_part_code ON bom_components (part_code);

CREATE TABLE IF NOT EXISTS sensor_telemetry (
    id              SERIAL PRIMARY KEY,
    device_id       VARCHAR(64) NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    metric_name     VARCHAR(64) NOT NULL,
    metric_label    VARCHAR(128) NOT NULL,
    value           DOUBLE PRECISION NOT NULL,
    unit            VARCHAR(32) NOT NULL DEFAULT '',
    threshold_low   DOUBLE PRECISION,
    threshold_high  DOUBLE PRECISION,
    ts              TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_telemetry_device_metric_ts
    ON sensor_telemetry (device_id, metric_name, ts DESC);

CREATE TABLE IF NOT EXISTS work_orders (
    id                 SERIAL PRIMARY KEY,
    device_id          VARCHAR(64) NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    fault_code         VARCHAR(64),
    severity           VARCHAR(32) NOT NULL,
    title              VARCHAR(256) NOT NULL,
    diagnosis_summary  TEXT NOT NULL,
    action_taken       TEXT NOT NULL DEFAULT '',
    spare_parts_json   JSONB NOT NULL DEFAULT '[]'::jsonb,
    status             VARCHAR(32) NOT NULL DEFAULT 'open',
    created_by         VARCHAR(64) NOT NULL DEFAULT 'agent_hitl',
    created_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    closed_at          TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_work_orders_device_created
    ON work_orders (device_id, created_at DESC);

CREATE TABLE IF NOT EXISTS spare_parts (
    part_code          VARCHAR(64) PRIMARY KEY,
    part_name          VARCHAR(128) NOT NULL,
    compatible_models  JSONB NOT NULL DEFAULT '[]'::jsonb,
    stock_qty          INTEGER NOT NULL DEFAULT 0,
    safety_stock       INTEGER NOT NULL DEFAULT 1,
    warehouse_loc      VARCHAR(128) NOT NULL DEFAULT '',
    lead_time_days     INTEGER NOT NULL DEFAULT 7,
    unit_price_cny     NUMERIC(12, 2) NOT NULL DEFAULT 0.00
);

CREATE TABLE IF NOT EXISTS alert_events (
    id              SERIAL PRIMARY KEY,
    scenario_key    VARCHAR(64) NOT NULL UNIQUE,
    device_id       VARCHAR(64) NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    fault_code      VARCHAR(64),
    severity        VARCHAR(32) NOT NULL,
    title           VARCHAR(256) NOT NULL,
    symptom_prompt  TEXT NOT NULL,
    status          VARCHAR(32) NOT NULL DEFAULT 'active',
    triggered_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_alert_events_status ON alert_events (status);

-- Isolated schema for self-hosted Langfuse (avoids Prisma P3005 on shared Postgres DB)
CREATE SCHEMA IF NOT EXISTS langfuse;
