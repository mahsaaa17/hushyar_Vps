CREATE TABLE IF NOT EXISTS analysis_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    stage_number INTEGER NOT NULL REFERENCES research_stages(stage_number),
    interview_id UUID,
    status VARCHAR(20) NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'paused', 'completed', 'failed', 'cancelled')),
    run_mode VARCHAR(20) NOT NULL DEFAULT 'production'
        CHECK (run_mode IN ('production', 'test')),
    test_auto_approve BOOLEAN NOT NULL DEFAULT FALSE,
    provider VARCHAR(30),
    model_name TEXT,
    prompt_version TEXT,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    total_batches INTEGER NOT NULL DEFAULT 0,
    completed_batches INTEGER NOT NULL DEFAULT 0,
    failed_batches INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT analysis_jobs_stage_version_project_fk
        FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),

    CONSTRAINT analysis_jobs_scope_check
        CHECK (
            (stage_number IN (1, 2) AND interview_id IS NOT NULL)
            OR
            (stage_number IN (3, 4, 5) AND interview_id IS NULL)
        )
);

CREATE TABLE IF NOT EXISTS analysis_batches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    batch_index INTEGER NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    input_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    raw_response TEXT,
    parsed_response JSONB,
    provider VARCHAR(30),
    model_name TEXT,
    prompt_version TEXT,
    parameters JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT,
    next_retry_at TIMESTAMPTZ,
    locked_at TIMESTAMPTZ,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT analysis_batches_job_index_unique
        UNIQUE (job_id, batch_index),

    CONSTRAINT analysis_batches_attempts_check
        CHECK (attempt_count >= 0 AND max_attempts >= 1)
);

CREATE INDEX IF NOT EXISTS idx_analysis_jobs_project
    ON analysis_jobs(project_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_analysis_jobs_status
    ON analysis_jobs(status);

CREATE INDEX IF NOT EXISTS idx_analysis_batches_job_status
    ON analysis_batches(job_id, status);

CREATE INDEX IF NOT EXISTS idx_analysis_batches_retry
    ON analysis_batches(status, next_retry_at);
