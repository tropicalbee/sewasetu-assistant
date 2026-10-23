-- Additive migration: per-client request counters (OTP sends, client registration). No pension data is changed.
CREATE TABLE IF NOT EXISTS request_counters (
    counter_key  VARCHAR(80) PRIMARY KEY,
    window_start TIMESTAMP NOT NULL,
    hits         INTEGER NOT NULL
);
