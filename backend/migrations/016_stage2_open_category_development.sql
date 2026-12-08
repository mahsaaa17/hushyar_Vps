BEGIN;

ALTER TABLE axial_coding_proposals
    ADD COLUMN IF NOT EXISTS source_concept_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    ADD COLUMN IF NOT EXISTS source_code_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    ADD COLUMN IF NOT EXISTS source_code_links JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS evidence_links JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS central_phenomenon_source_concept_ids
        UUID[] NOT NULL DEFAULT '{}'::uuid[],
    ADD COLUMN IF NOT EXISTS central_phenomenon_source_code_ids
        UUID[] NOT NULL DEFAULT '{}'::uuid[],
    ADD COLUMN IF NOT EXISTS central_phenomenon_source_code_links
        JSONB NOT NULL DEFAULT '[]'::jsonb;

ALTER TABLE axial_coding_categories
    DROP CONSTRAINT IF EXISTS axial_coding_categories_proposal_id_category_type_key,
    DROP CONSTRAINT IF EXISTS axial_coding_categories_category_type_check;

ALTER TABLE axial_coding_categories
    ALTER COLUMN category_type DROP NOT NULL,
    ADD COLUMN IF NOT EXISTS item_type VARCHAR(20) NOT NULL DEFAULT 'category',
    ADD COLUMN IF NOT EXISTS parent_item_id UUID,
    ADD COLUMN IF NOT EXISTS description TEXT,
    ADD COLUMN IF NOT EXISTS abstraction_level INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS source_code_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    ADD COLUMN IF NOT EXISTS source_code_links JSONB NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS paradigm_ai_status VARCHAR(30),
    ADD COLUMN IF NOT EXISTS paradigm_ai_assessment JSONB NOT NULL DEFAULT '{}'::jsonb,
    ADD COLUMN IF NOT EXISTS paradigm_decision VARCHAR(30),
    ADD COLUMN IF NOT EXISTS approved_category_type VARCHAR(40),
    ADD COLUMN IF NOT EXISTS paradigm_researcher_comment TEXT,
    ADD COLUMN IF NOT EXISTS paradigm_reviewed_by TEXT,
    ADD COLUMN IF NOT EXISTS paradigm_reviewed_at TIMESTAMPTZ;

ALTER TABLE axial_coding_categories
    ADD CONSTRAINT axial_coding_categories_category_type_check
        CHECK (category_type IS NULL OR category_type IN (
            'causal_conditions',
            'context',
            'intervening_conditions',
            'action_interaction',
            'consequences'
        )),
    ADD CONSTRAINT axial_coding_categories_item_type_check
        CHECK (item_type IN ('category', 'subcategory', 'property', 'dimension')),
    ADD CONSTRAINT axial_coding_categories_role_item_check
        CHECK (category_type IS NULL OR item_type = 'category'),
    ADD CONSTRAINT axial_coding_categories_abstraction_level_check
        CHECK (abstraction_level >= 0),
    ADD CONSTRAINT axial_coding_categories_paradigm_ai_status_check
        CHECK (paradigm_ai_status IS NULL OR paradigm_ai_status IN (
            'pending', 'acceptable', 'needs_revision', 'uncertain'
        )),
    ADD CONSTRAINT axial_coding_categories_paradigm_decision_check
        CHECK (paradigm_decision IS NULL OR paradigm_decision IN (
            'pending', 'accepted', 'modified', 'needs_discussion', 'rejected'
        )),
    ADD CONSTRAINT axial_coding_categories_approved_role_check
        CHECK (approved_category_type IS NULL OR approved_category_type IN (
            'causal_conditions',
            'context',
            'intervening_conditions',
            'action_interaction',
            'consequences'
        )),
    ADD CONSTRAINT axial_coding_categories_id_project_proposal_unique
        UNIQUE (id, project_id, proposal_id);

ALTER TABLE axial_coding_categories
    ADD CONSTRAINT axial_coding_categories_parent_item_fkey
        FOREIGN KEY (parent_item_id, project_id, proposal_id)
        REFERENCES axial_coding_categories (id, project_id, proposal_id)
        ON DELETE CASCADE;

CREATE TABLE IF NOT EXISTS axial_coding_unassigned_inputs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    proposal_id UUID NOT NULL,
    concept_id UUID NOT NULL,
    source_code_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    reason TEXT NOT NULL,
    evidence_links JSONB NOT NULL DEFAULT '[]'::jsonb,
    ai_status VARCHAR(30) NOT NULL DEFAULT 'acceptable'
        CHECK (ai_status IN ('acceptable', 'needs_revision', 'uncertain')),
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN (
            'pending', 'accepted', 'modified', 'needs_discussion', 'rejected'
        )),
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (proposal_id, concept_id),
    FOREIGN KEY (proposal_id, project_id)
        REFERENCES axial_coding_proposals(id, project_id),
    FOREIGN KEY (concept_id, project_id)
        REFERENCES meaningful_concepts(id, project_id)
);

CREATE TABLE IF NOT EXISTS stage2_analysis_input_snapshots (
    analysis_job_id UUID PRIMARY KEY REFERENCES analysis_jobs(id),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage1_version_id UUID NOT NULL,
    interview_id UUID NOT NULL,
    confirmed_by TEXT NOT NULL,
    source_concept_ids UUID[] NOT NULL,
    source_code_ids UUID[] NOT NULL,
    source_passage_ids UUID[] NOT NULL,
    input_snapshot JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (stage1_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (interview_id, project_id)
        REFERENCES interviews(id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_axial_items_parent
    ON axial_coding_categories(project_id, proposal_id, parent_item_id);

CREATE INDEX IF NOT EXISTS idx_axial_unassigned_project_proposal
    ON axial_coding_unassigned_inputs(project_id, proposal_id);

CREATE OR REPLACE VIEW paradigm_repository_items AS
SELECT
    c.project_id,
    p.stage_version_id,
    p.interview_id,
    p.id AS proposal_id,
    c.id AS category_id,
    COALESCE(c.approved_category_type, c.category_type) AS category_type,
    COALESCE(c.approved_text, c.proposed_text) AS repository_text,
    c.source_concept_ids,
    c.evidence_links,
    c.researcher_decision AS category_decision,
    p.researcher_decision AS proposal_decision,
    p.approved_central_phenomenon,
    p.researcher_decision,
    c.reviewed_by,
    c.reviewed_at
FROM axial_coding_categories c
JOIN axial_coding_proposals p
  ON p.id=c.proposal_id
 AND p.project_id=c.project_id
WHERE c.item_type='category'
  AND c.researcher_decision IN ('accepted', 'modified')
  AND p.researcher_decision IN ('accepted', 'modified')
  AND (
      (
          c.paradigm_decision IN ('accepted', 'modified')
          AND COALESCE(c.approved_category_type, c.category_type) IS NOT NULL
      )
      OR (
          c.paradigm_decision IS NULL
          AND c.category_type IS NOT NULL
      )
  );

COMMIT;
