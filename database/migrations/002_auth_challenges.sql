-- Add challenge limits and grant families without changing pension records.
ALTER TABLE otps ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE otps ADD COLUMN IF NOT EXISTS consumed_at TIMESTAMP;
ALTER TABLE oauth_requests ADD COLUMN IF NOT EXISTS pending_challenge_id INTEGER;
ALTER TABLE oauth_refresh_tokens ADD COLUMN IF NOT EXISTS grant_id VARCHAR(64);
-- Legacy grants lack lineage: end them rather than leave rotated descendants live.
UPDATE oauth_refresh_tokens SET grant_id = token_hash, revoked_at = COALESCE(revoked_at, CURRENT_TIMESTAMP) WHERE grant_id IS NULL;
ALTER TABLE oauth_refresh_tokens ALTER COLUMN grant_id SET NOT NULL;
CREATE INDEX IF NOT EXISTS idx_refresh_grant ON oauth_refresh_tokens(grant_id);
