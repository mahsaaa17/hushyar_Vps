BEGIN;

CREATE TABLE IF NOT EXISTS concept_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    stage_version_id UUID NOT NULL,
    concept_id UUID NOT NULL,

    ai_assessment JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (ai_status IN ('pending', 'acceptable', 'needs_revision', 'uncertain')),

    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN (
            'pending',
            'accepted_original',
            'accepted_ai_suggestion',
            'modified',
            'needs_discussion'
        )),

    approved_concept_text TEXT,
    approved_code_id UUID,
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,

    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    UNIQUE (id, project_id),
    UNIQUE (stage_version_id, concept_id),

    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions (id, project_id),

    FOREIGN KEY (concept_id, project_id)
        REFERENCES meaningful_concepts (id, project_id),

    FOREIGN KEY (approved_code_id, project_id)
        REFERENCES initial_codes (id, project_id)
);

CREATE TABLE IF NOT EXISTS concept_review_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    concept_review_id UUID NOT NULL,

    decision VARCHAR(30) NOT NULL,
    approved_concept_text TEXT,
    approved_code_id UUID,
    comment TEXT,
    actor TEXT NOT NULL DEFAULT 'researcher',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    FOREIGN KEY (concept_review_id, project_id)
        REFERENCES concept_reviews (id, project_id),

    FOREIGN KEY (approved_code_id, project_id)
        REFERENCES initial_codes (id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_concept_reviews_version
    ON concept_reviews (project_id, stage_version_id);

CREATE INDEX IF NOT EXISTS idx_concept_reviews_decision
    ON concept_reviews (project_id, researcher_decision);

CREATE INDEX IF NOT EXISTS idx_concept_review_events_review
    ON concept_review_events (project_id, concept_review_id, created_at);

COMMIT;
