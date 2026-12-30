-- Mobility dispatch recovery schema for PostgreSQL 16.4.
-- Applied once by the postgres image entrypoint from db/init.
CREATE TABLE IF NOT EXISTS drivers (
    driver_id TEXT PRIMARY KEY,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    last_heartbeat BIGINT NOT NULL,
    cell_row BIGINT NOT NULL,
    cell_col BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS gps_events (
    id BIGSERIAL PRIMARY KEY,
    driver_id TEXT NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lon DOUBLE PRECISION NOT NULL,
    ts BIGINT NOT NULL,
    payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS gps_dlq (
    id BIGSERIAL PRIMARY KEY,
    driver_id TEXT,
    reason TEXT NOT NULL,
    payload JSONB NOT NULL,
    quarantined_at BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS trips (
    trip_id TEXT PRIMARY KEY,
    amount_cents BIGINT NOT NULL,
    row_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS fare_journal (
    id BIGSERIAL PRIMARY KEY,
    trip_id TEXT NOT NULL REFERENCES trips (trip_id),
    kind TEXT NOT NULL CHECK (kind IN ('charge', 'compensation')),
    amount_cents BIGINT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS assignments (
    trip_id TEXT PRIMARY KEY,
    driver_id TEXT NOT NULL UNIQUE,
    assigned_at BIGINT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_drivers_cell ON drivers (cell_row, cell_col);
CREATE INDEX IF NOT EXISTS idx_gps_events_driver ON gps_events (driver_id);
CREATE INDEX IF NOT EXISTS idx_dlq_reason ON gps_dlq (reason);
CREATE INDEX IF NOT EXISTS idx_fare_journal_trip ON fare_journal (trip_id);
