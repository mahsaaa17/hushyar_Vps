BEGIN;

ALTER TABLE stage_versions
    ADD COLUMN IF NOT EXISTS execution_mode VARCHAR(10);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname='stage_versions_execution_mode_check'
    ) THEN
        ALTER TABLE stage_versions
            ADD CONSTRAINT stage_versions_execution_mode_check
            CHECK (execution_mode IS NULL OR execution_mode IN ('manual', 'ai'));
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS stage1_review_bundles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    interview_id UUID NOT NULL,
    bundle_index INTEGER NOT NULL,
    prompt_version TEXT NOT NULL,
    concept_numbers JSONB NOT NULL DEFAULT '[]'::jsonb,
    concept_ids UUID[] NOT NULL DEFAULT '{}',
    data_snapshot JSONB NOT NULL DEFAULT '{}'::jsonb,
    complete_prompt TEXT NOT NULL,
    complete_prompt_sha256 VARCHAR(64) NOT NULL,
    estimated_tokens INTEGER NOT NULL DEFAULT 0,
    oversized BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (stage_version_id, bundle_index),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (interview_id, project_id)
        REFERENCES interviews(id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_stage1_review_bundles_project_version
    ON stage1_review_bundles(project_id, stage_version_id, bundle_index);

COMMIT;
