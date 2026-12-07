BEGIN;

ALTER TABLE category_merge_outcomes
    ADD COLUMN IF NOT EXISTS interview_id UUID,
    ADD COLUMN IF NOT EXISTS source_phase2_version_ids UUID[],
    ADD COLUMN IF NOT EXISTS source_proposal_ids UUID[],
    ADD COLUMN IF NOT EXISTS source_category_evidence JSONB NOT NULL DEFAULT '[]'::jsonb;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname='category_merge_outcomes_interview_project_fkey'
    ) THEN
        ALTER TABLE category_merge_outcomes
            ADD CONSTRAINT category_merge_outcomes_interview_project_fkey
            FOREIGN KEY (interview_id, project_id)
            REFERENCES interviews(id, project_id);
    END IF;
END $$;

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
        SELECT 1 FROM ancestry WHERE id=NEW.id
    ) THEN
        RAISE EXCEPTION 'Cyclic category parent relationship';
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
