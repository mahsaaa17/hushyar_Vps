BEGIN;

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

CREATE OR REPLACE FUNCTION validate_phase5_relationship()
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

    IF NOT FOUND OR source_category.id IS NULL OR target_category.id IS NULL THEN
        RAISE EXCEPTION 'Relationship endpoints must exist in the project';
    END IF;
    IF source_category.stage_version_id <> NEW.source_phase4_version_id
       OR target_category.stage_version_id <> NEW.source_phase4_version_id THEN
        RAISE EXCEPTION 'Relationship endpoints must belong to the exact Phase 4 version';
    END IF;
    IF source_category.researcher_decision NOT IN ('accepted','modified')
       OR target_category.researcher_decision NOT IN ('accepted','modified') THEN
        RAISE EXCEPTION 'Relationship endpoints must be approved';
    END IF;
    IF jsonb_array_length(COALESCE(NEW.supporting_evidence, '[]'::jsonb)) = 0 THEN
        RAISE EXCEPTION 'Relationship requires supporting evidence';
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_phase5_relationship_validation
    ON theoretical_relationship_proposals;
CREATE TRIGGER trg_phase5_relationship_validation
BEFORE INSERT OR UPDATE OF source_category_id, target_category_id,
                              source_phase4_version_id, supporting_evidence
ON theoretical_relationship_proposals
FOR EACH ROW EXECUTE FUNCTION validate_phase5_relationship();

CREATE OR REPLACE FUNCTION validate_phase5_core_category()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    category category_development_items%ROWTYPE;
    replacement category_development_items%ROWTYPE;
BEGIN
    SELECT * INTO category
    FROM category_development_items
    WHERE id=NEW.category_id AND project_id=NEW.project_id;
    IF NOT FOUND
       OR category.stage_version_id <> NEW.source_phase4_version_id
       OR category.researcher_decision NOT IN ('accepted','modified') THEN
        RAISE EXCEPTION 'Core category must be approved in the exact Phase 4 version';
    END IF;
    IF NEW.replacement_category_id IS NOT NULL THEN
        SELECT * INTO replacement
        FROM category_development_items
        WHERE id=NEW.replacement_category_id
          AND project_id=NEW.project_id;
        IF NOT FOUND
           OR replacement.stage_version_id <> NEW.source_phase4_version_id
           OR replacement.researcher_decision NOT IN ('accepted','modified') THEN
            RAISE EXCEPTION 'Replacement core category must be approved in the exact Phase 4 version';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_phase5_core_category_validation
    ON core_category_proposals;
CREATE TRIGGER trg_phase5_core_category_validation
BEFORE INSERT OR UPDATE OF category_id, replacement_category_id,
                              source_phase4_version_id
ON core_category_proposals
FOR EACH ROW EXECUTE FUNCTION validate_phase5_core_category();

COMMIT;
