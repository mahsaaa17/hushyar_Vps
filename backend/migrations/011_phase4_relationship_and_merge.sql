BEGIN;

ALTER TABLE category_merge_proposals
    ADD COLUMN IF NOT EXISTS result_category_id UUID;

CREATE TABLE IF NOT EXISTS category_merge_outcomes (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL,
    stage_version_id UUID NOT NULL,
    proposal_id UUID NOT NULL,
    result_category_id UUID NOT NULL,
    source_category_ids UUID[] NOT NULL,
    source_concept_ids UUID[] NOT NULL DEFAULT '{}'::uuid[],
    evidence_references JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (proposal_id),
    FOREIGN KEY (proposal_id, project_id)
        REFERENCES category_merge_proposals(id, project_id),
    FOREIGN KEY (result_category_id, project_id)
        REFERENCES category_development_items(id, project_id),
    FOREIGN KEY (stage_version_id, project_id)
        REFERENCES stage_versions(id, project_id)
);

CREATE OR REPLACE FUNCTION validate_category_parent()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
DECLARE
    parent_project_id UUID;
    parent_stage_version_id UUID;
    parent_item_type VARCHAR(20);
BEGIN
    IF NEW.parent_id IS NULL THEN
        RETURN NEW;
    END IF;
    
    IF NEW.parent_id = NEW.id THEN
        RAISE EXCEPTION 'A category cannot be its own parent';
    END IF;

    SELECT c.project_id, c.stage_version_id, c.item_type
    INTO parent_project_id, parent_stage_version_id, parent_item_type
    FROM category_development_items c
    WHERE c.id=NEW.parent_id;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'Category parent does not exist';
    END IF;
    IF parent_project_id <> NEW.project_id
       OR parent_stage_version_id <> NEW.stage_version_id THEN
        RAISE EXCEPTION 'Category parent must share project and Phase 4 version';
    END IF;
    IF NEW.item_type='subcategory' AND parent_item_type <> 'category' THEN
        RAISE EXCEPTION 'A subcategory parent must be a main category';
    END IF;
    IF NEW.item_type='category' AND NEW.parent_id IS NOT NULL THEN
        RAISE EXCEPTION 'A main category cannot have a parent';
    END IF;

    IF NEW.id IS NOT NULL THEN
        IF EXISTS (
            WITH RECURSIVE ancestry(id,parent_id) AS (
                SELECT id,parent_id
                FROM category_development_items
                WHERE id=NEW.parent_id
                UNION ALL
                SELECT c.id,c.parent_id
                FROM category_development_items c
                JOIN ancestry a ON c.id=a.parent_id
            )
            SELECT 1
            FROM ancestry
            WHERE id=NEW.id
        ) THEN
            RAISE EXCEPTION 'Cyclic category parent relationship';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_category_parent_validation
    ON category_development_items;
CREATE TRIGGER trg_category_parent_validation
BEFORE INSERT OR UPDATE OF parent_id, project_id, stage_version_id
ON category_development_items
FOR EACH ROW EXECUTE FUNCTION validate_category_parent();

COMMIT;
