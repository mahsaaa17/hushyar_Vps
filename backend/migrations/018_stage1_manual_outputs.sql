BEGIN;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname='stage1_review_bundles_id_project_unique'
    ) THEN
        ALTER TABLE stage1_review_bundles
            ADD CONSTRAINT stage1_review_bundles_id_project_unique
            UNIQUE (id, project_id);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS stage1_model_pastes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    interview_id UUID NOT NULL,
    bundle_id UUID,
    bundle_index INTEGER,
    attempt_no INTEGER NOT NULL DEFAULT 1,
    prompt_version TEXT NOT NULL DEFAULT 'stage1/v1',
    raw_text TEXT NOT NULL,
    normalized_text TEXT,
    raw_sha256 VARCHAR(64) NOT NULL,
    repair_log JSONB NOT NULL DEFAULT '[]'::jsonb,
    parsed_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    validation_report JSONB NOT NULL DEFAULT '{}'::jsonb,
    status VARCHAR(20) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','parsed','needs_review','failed')),
    parse_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (project_id, interview_id, bundle_index, raw_sha256),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (interview_id, project_id)
        REFERENCES interviews(id, project_id),
    FOREIGN KEY (bundle_id, project_id)
        REFERENCES stage1_review_bundles(id, project_id)
);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname='stage1_model_pastes_id_project_unique'
    ) THEN
        ALTER TABLE stage1_model_pastes
            ADD CONSTRAINT stage1_model_pastes_id_project_unique
            UNIQUE (id, project_id);
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS stage1_review_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    interview_id UUID NOT NULL,
    concept_id UUID NOT NULL,
    paste_id UUID,
    bundle_id UUID,
    concept_number INTEGER,
    original_concept_text TEXT NOT NULL,
    original_paradigm_category TEXT,
    proposed_concept_text TEXT,
    proposed_paradigm_category TEXT,
    proposal_reason TEXT,
    model_status VARCHAR(20) NOT NULL
        CHECK (model_status IN (
            'unchanged','suggested','unsure','not_reviewed','needs_review'
        )),
    is_unknown BOOLEAN NOT NULL DEFAULT FALSE,
    is_replaced BOOLEAN NOT NULL DEFAULT FALSE,
    replacement_source_paste_id UUID,
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN (
            'pending','accepted_ai','kept_original','modified','rejected'
        )),
    final_concept_text TEXT,
    final_paradigm_category TEXT,
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    if_version UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (stage_version_id, concept_id),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (interview_id, project_id)
        REFERENCES interviews(id, project_id),
    FOREIGN KEY (concept_id, project_id)
        REFERENCES meaningful_concepts(id, project_id),
    FOREIGN KEY (paste_id, project_id)
        REFERENCES stage1_model_pastes(id, project_id),
    FOREIGN KEY (bundle_id, project_id)
        REFERENCES stage1_review_bundles(id, project_id)
);

CREATE TABLE IF NOT EXISTS stage1_interview_locks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    interview_id UUID NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'unlocked'
        CHECK (status IN ('unlocked','locked')),
    locked_by TEXT,
    locked_at TIMESTAMPTZ,
    final_output_hash VARCHAR(64),
    final_output JSONB,
    unlock_reason TEXT,
    unlocked_by TEXT,
    unlocked_at TIMESTAMPTZ,
    previous_lock_hash VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (stage_version_id, interview_id),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (interview_id, project_id)
        REFERENCES interviews(id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_stage1_pastes_project_interview
    ON stage1_model_pastes(project_id, interview_id, created_at);
CREATE INDEX IF NOT EXISTS idx_stage1_results_version
    ON stage1_review_results(project_id, stage_version_id, concept_id);
CREATE INDEX IF NOT EXISTS idx_stage1_locks_project_status
    ON stage1_interview_locks(project_id, status);

COMMIT;
