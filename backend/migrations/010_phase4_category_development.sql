BEGIN;

CREATE TABLE IF NOT EXISTS category_development_items (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    item_type VARCHAR(20) NOT NULL CHECK (item_type IN ('category','subcategory','property','dimension','theme')),
    parent_id UUID,
    name TEXT NOT NULL,
    description TEXT,
    abstraction_level INTEGER NOT NULL DEFAULT 0 CHECK (abstraction_level >= 0),
    source_concept_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    source_category_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    source_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (ai_status IN ('pending','acceptable','needs_revision','uncertain')),
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN ('pending','accepted','modified','needs_discussion','rejected')),
    approved_name TEXT,
    approved_description TEXT,
    reviewed_by TEXT,
    researcher_comment TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, project_id),
    UNIQUE (stage_version_id, item_type, name),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id)
);

CREATE TABLE IF NOT EXISTS category_merge_proposals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    source_category_ids UUID[] NOT NULL,
    rationale TEXT NOT NULL,
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    expected_result TEXT NOT NULL,
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN ('pending','approved','rejected')),
    reviewed_by TEXT,
    researcher_comment TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (id, project_id),
    UNIQUE (id, project_id),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id)
);

CREATE TABLE IF NOT EXISTS category_merge_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    proposal_id UUID NOT NULL,
    action VARCHAR(30) NOT NULL CHECK (action IN ('approved','rejected')),
    source_category_ids UUID[] NOT NULL,
    result_category_id UUID,
    actor TEXT NOT NULL,
    comment TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (proposal_id, project_id)
        REFERENCES category_merge_proposals(id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_category_items_project_version
    ON category_development_items(project_id, stage_version_id);
CREATE INDEX IF NOT EXISTS idx_category_merges_project_version
    ON category_merge_proposals(project_id, stage_version_id);

COMMIT;
