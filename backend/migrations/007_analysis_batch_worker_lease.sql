BEGIN;

ALTER TABLE analysis_batches
    ADD COLUMN IF NOT EXISTS worker_owner_id UUID,
    ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ;

CREATE INDEX IF NOT EXISTS idx_analysis_batches_worker_lease
    ON analysis_batches(status, worker_owner_id, lease_expires_at);

COMMIT;
