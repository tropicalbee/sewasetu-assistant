-- Additive migration: named block officers and sign-in throttling. No pension data is changed.
CREATE TABLE IF NOT EXISTS officers (
    username      VARCHAR(40) PRIMARY KEY,
    display_name  VARCHAR(100) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    blocks        VARCHAR(300) NOT NULL,
    active        BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMP NOT NULL
);
CREATE TABLE IF NOT EXISTS login_throttle (
    throttle_key VARCHAR(80) PRIMARY KEY,
    failures     INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMP
);
