-- Powerwise database schema (SQLite). A MySQL version is in schema_mysql.sql.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT    NOT NULL,
    email         TEXT    NOT NULL UNIQUE,
    password_hash TEXT    NOT NULL,
    meter_type    TEXT    NOT NULL DEFAULT 'prepaid' CHECK (meter_type IN ('prepaid', 'postpaid')),
    meter_number  TEXT,
    is_demo       INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS settings (
    user_id            INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    rate_per_kwh       REAL    NOT NULL DEFAULT 10.63,
    occupants          INTEGER NOT NULL DEFAULT 4,
    sanctioned_load_kw REAL,                         -- NULL = estimate from appliances
    fridge_duty        REAL    NOT NULL DEFAULT 0.3333
);

CREATE TABLE IF NOT EXISTS bills (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    month      TEXT    NOT NULL,                     -- 'YYYY-MM'
    amount_bdt REAL,
    kwh        REAL,
    UNIQUE (user_id, month),
    CHECK (amount_bdt IS NOT NULL OR kwh IS NOT NULL)
);

CREATE TABLE IF NOT EXISTS appliances (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name    TEXT    NOT NULL,
    units   INTEGER NOT NULL CHECK (units >= 0),
    watt    REAL    NOT NULL CHECK (watt >= 0),
    hours   REAL    NOT NULL CHECK (hours >= 0 AND hours <= 24),
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS forecasts (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id        INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at     TEXT    NOT NULL DEFAULT CURRENT_TIMESTAMP,
    target_month   TEXT    NOT NULL,
    month_kwh      REAL    NOT NULL,
    month_bill_bdt REAL    NOT NULL,
    week_kwh       REAL    NOT NULL,
    week_bill_bdt  REAL    NOT NULL,
    result_json    TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_forecasts_user ON forecasts(user_id, created_at);
