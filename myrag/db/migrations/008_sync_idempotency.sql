CREATE TABLE IF NOT EXISTS sync_idempotency (
    idempotency_key TEXT PRIMARY KEY,
    payload_hash TEXT NOT NULL,
    job_id TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    result_json TEXT NOT NULL DEFAULT '{}',
    error_code TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(job_id) REFERENCES async_jobs(id)
);

CREATE INDEX IF NOT EXISTS idx_sync_idempotency_job_id ON sync_idempotency(job_id);
