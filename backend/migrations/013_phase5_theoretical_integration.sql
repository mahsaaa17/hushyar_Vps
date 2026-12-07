BEGIN;

CREATE TABLE IF NOT EXISTS theoretical_relationship_proposals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    source_phase4_version_id UUID NOT NULL,
    theoretical_model_version_id UUID,
    source_category_id UUID NOT NULL,
    target_category_id UUID NOT NULL,
    relationship_type TEXT NOT NULL,
    direction TEXT NOT NULL,
    rationale TEXT NOT NULL,
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    contradicting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    confidence NUMERIC(4,3) NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    ai_status VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (ai_status IN ('pending','acceptable','needs_revision','uncertain')),
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN ('pending','accepted','modified','rejected','needs_discussion')),
    approved_relationship_type TEXT,
    approved_direction TEXT,
    approved_rationale TEXT,
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_phase4_version_id, source_category_id, target_category_id, relationship_type),
    UNIQUE (id, project_id),
    FOREIGN KEY (source_category_id, project_id)
        REFERENCES category_development_items(id, project_id),
    FOREIGN KEY (target_category_id, project_id)
        REFERENCES category_development_items(id, project_id),
    FOREIGN KEY (source_phase4_version_id, project_id)
        REFERENCES stage_versions(id, project_id)
);

CREATE TABLE IF NOT EXISTS core_category_proposals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    source_phase4_version_id UUID NOT NULL,
    theoretical_model_version_id UUID,
    category_id UUID NOT NULL,
    rationale TEXT NOT NULL,
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    contradicting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    related_category_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN ('pending','accepted','rejected','replaced','needs_discussion')),
    replacement_category_id UUID,
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (source_phase4_version_id, category_id),
    UNIQUE (id, project_id),
    FOREIGN KEY (category_id, project_id)
        REFERENCES category_development_items(id, project_id),
    FOREIGN KEY (replacement_category_id, project_id)
        REFERENCES category_development_items(id, project_id),
    FOREIGN KEY (source_phase4_version_id, project_id)
        REFERENCES stage_versions(id, project_id)
);

CREATE TABLE IF NOT EXISTS theoretical_models (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    stage_version_id UUID NOT NULL,
    source_phase4_version_id UUID NOT NULL,
    version_number INTEGER NOT NULL,
    status VARCHAR(30) NOT NULL DEFAULT 'draft'
        CHECK (status IN ('draft','under_review','approved','rejected','stale')),
    model_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    mermaid_source TEXT,
    coherence_assessment JSONB NOT NULL DEFAULT '{}'::jsonb,
    core_category_id UUID,
    approved_by TEXT,
    approved_at TIMESTAMPTZ,
    rejected_by TEXT,
    rejected_at TIMESTAMPTZ,
    created_by TEXT NOT NULL DEFAULT 'researcher',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (project_id, stage_version_id, version_number),
    UNIQUE (id, project_id),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (source_phase4_version_id, project_id)
        REFERENCES stage_versions(id, project_id),
    FOREIGN KEY (core_category_id, project_id)
        REFERENCES category_development_items(id, project_id)
);

ALTER TABLE theoretical_relationship_proposals
    ADD CONSTRAINT theoretical_relationship_model_fk
    FOREIGN KEY (theoretical_model_version_id, project_id)
    REFERENCES theoretical_models(id, project_id);

ALTER TABLE core_category_proposals
    ADD CONSTRAINT core_category_model_fk
    FOREIGN KEY (theoretical_model_version_id, project_id)
    REFERENCES theoretical_models(id, project_id);

CREATE TABLE IF NOT EXISTS theoretical_model_relationships (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    model_id UUID NOT NULL,
    relationship_proposal_id UUID NOT NULL,
    source_category_id UUID NOT NULL,
    target_category_id UUID NOT NULL,
    relationship_type TEXT NOT NULL,
    direction TEXT NOT NULL,
    rationale TEXT NOT NULL,
    supporting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    contradicting_evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    confidence NUMERIC(4,3) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_id, relationship_proposal_id),
    FOREIGN KEY (model_id, project_id)
        REFERENCES theoretical_models(id, project_id),
    FOREIGN KEY (relationship_proposal_id, project_id)
        REFERENCES theoretical_relationship_proposals(id, project_id),
    FOREIGN KEY (source_category_id, project_id)
        REFERENCES category_development_items(id, project_id),
    FOREIGN KEY (target_category_id, project_id)
        REFERENCES category_development_items(id, project_id)
);

CREATE TABLE IF NOT EXISTS theoretical_coherence_findings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES research_projects(id),
    model_id UUID NOT NULL,
    finding_type VARCHAR(60) NOT NULL,
    severity VARCHAR(20) NOT NULL DEFAULT 'info'
        CHECK (severity IN ('info','warning','error')),
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    evidence_references JSONB NOT NULL DEFAULT '[]'::jsonb,
    researcher_decision VARCHAR(30) NOT NULL DEFAULT 'pending'
        CHECK (researcher_decision IN ('pending','accepted','rejected','needs_discussion')),
    researcher_comment TEXT,
    reviewed_by TEXT,
    reviewed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (model_id, finding_type, title),
    FOREIGN KEY (model_id, project_id)
        REFERENCES theoretical_models(id, project_id)
);

CREATE TABLE IF NOT EXISTS theoretical_model_events (
    id BIGSERIAL PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES research_projects(id),
    model_id UUID NOT NULL,
    action VARCHAR(40) NOT NULL,
    actor TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (model_id, project_id)
        REFERENCES theoretical_models(id, project_id)
);

CREATE INDEX IF NOT EXISTS idx_phase5_relationship_project
    ON theoretical_relationship_proposals(project_id, source_phase4_version_id);
CREATE INDEX IF NOT EXISTS idx_phase5_core_project
    ON core_category_proposals(project_id, source_phase4_version_id);
CREATE INDEX IF NOT EXISTS idx_phase5_models_project
    ON theoretical_models(project_id, stage_version_id);
CREATE INDEX IF NOT EXISTS idx_phase5_findings_model
    ON theoretical_coherence_findings(model_id);

CREATE TABLE IF NOT EXISTS theoretical_relationship_decision_events (
    id BIGSERIAL PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES research_projects(id),
    proposal_id UUID NOT NULL,
    decision VARCHAR(30) NOT NULL,
    approved_relationship_type TEXT,
    approved_direction TEXT,
    approved_rationale TEXT,
    comment TEXT,
    actor TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (proposal_id, project_id)
        REFERENCES theoretical_relationship_proposals(id, project_id)
);

CREATE TABLE IF NOT EXISTS core_category_decision_events (
    id BIGSERIAL PRIMARY KEY,
    project_id UUID NOT NULL REFERENCES research_projects(id),
    proposal_id UUID NOT NULL,
    decision VARCHAR(30) NOT NULL,
    category_id UUID NOT NULL,
    replacement_category_id UUID,
    comment TEXT,
    actor TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    FOREIGN KEY (proposal_id, project_id)
        REFERENCES core_category_proposals(id, project_id)
);

CREATE OR REPLACE FUNCTION validate_phase5_relationship_endpoint()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    source_category category_development_items%ROWTYPE;
    target_category category_development_items%ROWTYPE;
BEGIN
    SELECT * INTO source_category
    FROM category_development_items
    WHERE id=NEW.source_category_id AND project_id=NEW.project_id;
    SELECT * INTO target_category
    FROM category_development_items
    WHERE id=NEW.target_category_id AND project_id=NEW.project_id;

    IF source_category.id IS NULL OR target_category.id IS NULL THEN
        RAISE EXCEPTION 'Relationship endpoint does not exist';
    END IF;
    IF source_category.stage_version_id <> NEW.source_phase4_version_id
       OR target_category.stage_version_id <> NEW.source_phase4_version_id THEN
        RAISE EXCEPTION 'Relationship endpoints must share the exact Phase 4 version';
    END IF;
    IF source_category.researcher_decision NOT IN ('accepted','modified')
       OR target_category.researcher_decision NOT IN ('accepted','modified') THEN
        RAISE EXCEPTION 'Relationship endpoints must be approved';
    END IF;
    IF jsonb_array_length(COALESCE(NEW.supporting_evidence, '[]'::jsonb)) = 0 THEN
        RAISE EXCEPTION 'Supporting evidence is required';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_phase5_relationship_endpoint
    ON theoretical_relationship_proposals;
CREATE TRIGGER trg_phase5_relationship_endpoint
BEFORE INSERT OR UPDATE OF source_category_id, target_category_id,
                              source_phase4_version_id, supporting_evidence
ON theoretical_relationship_proposals
FOR EACH ROW EXECUTE FUNCTION validate_phase5_relationship_endpoint();

CREATE OR REPLACE FUNCTION validate_phase5_core_category()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    category category_development_items%ROWTYPE;
BEGIN
    SELECT * INTO category
    FROM category_development_items
    WHERE id=NEW.category_id
      AND project_id=NEW.project_id;
    IF category.id IS NULL
       OR category.stage_version_id <> NEW.source_phase4_version_id
       OR category.researcher_decision NOT IN ('accepted','modified') THEN
        RAISE EXCEPTION 'Core category must be approved in the exact Phase 4 version';
    END IF;
    IF NEW.replacement_category_id IS NOT NULL THEN
        SELECT * INTO category
        FROM category_development_items
        WHERE id=NEW.replacement_category_id
          AND project_id=NEW.project_id;
        IF category.id IS NULL
           OR category.stage_version_id <> NEW.source_phase4_version_id
           OR category.researcher_decision NOT IN ('accepted','modified') THEN
            RAISE EXCEPTION 'Replacement core category must be approved in the exact Phase 4 version';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_phase5_core_category
    ON core_category_proposals;
CREATE TRIGGER trg_phase5_core_category
BEFORE INSERT OR UPDATE OF category_id, replacement_category_id,
                              source_phase4_version_id
ON core_category_proposals
FOR EACH ROW EXECUTE FUNCTION validate_phase5_core_category();

COMMIT;
