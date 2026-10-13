-- Additive migration for an existing portal database. No pension data is changed.
CREATE TABLE IF NOT EXISTS mcp_documents (
    document_id       VARCHAR(64) PRIMARY KEY,
    mobile            VARCHAR(15) NOT NULL,
    ticket_hash       VARCHAR(64) UNIQUE NOT NULL,
    ticket_expires_at TIMESTAMP NOT NULL,
    expires_at        TIMESTAMP NOT NULL,
    doc_path          VARCHAR(200),
    created_at        TIMESTAMP NOT NULL
);
