BEGIN;

CREATE TABLE IF NOT EXISTS axial_coding_proposals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    interview_id UUID NOT NULL,
    central_phenomenon TEXT NOT NULL,
    ai_assessment JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (ai_status IN ('pending', 'acceptable', 'needs_revision', 'uncertain')),
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN (
            'pending', 'accepted', 'modified', 'needs_discussion', 'rejected'
        )),
    approved_central_phenomenon TEXT,
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (stage_version_id, interview_id),
    UNIQUE (id, project_id),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (interview_id, project_id)
        REFERENCES interviews(id, project_id)
);

CREATE TABLE IF NOT EXISTS axial_coding_categories (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    proposal_id UUID NOT NULL,
    category_type VARCHAR(40) NOT NULL
        CHECK (category_type IN (
            'causal_conditions',
            'context',
            'intervening_conditions',
            'action_interaction',
            'consequences'
        )),
    proposed_text TEXT NOT NULL,
    source_concept_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    evidence_links JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_assessment JSONB NOT NULL DEFAULT '{}'::jsonb,
    ai_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (ai_status IN ('pending', 'acceptable', 'needs_revision', 'uncertain')),
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN (
            'pending', 'accepted', 'modified', 'needs_discussion', 'rejected'
        )),
    approved_text TEXT,
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (proposal_id, category_type),
    FOREIGN KEY (proposal_id, project_id)
        REFERENCES axial_coding_proposals(id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_axial_proposals_project_version
    ON axial_coding_proposals(project_id, stage_version_id);

CREATE INDEX IF NOT EXISTS idx_axial_categories_proposal
    ON axial_coding_categories(project_id, proposal_id);

COMMIT;
