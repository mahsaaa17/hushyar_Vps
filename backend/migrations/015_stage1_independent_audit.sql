BEGIN;

ALTER TABLE concept_reviews
    ADD COLUMN IF NOT EXISTS original_paradigm_categories JSONB
        NOT NULL DEFAULT '[]'::jsonb,
    ADD COLUMN IF NOT EXISTS ai_formulation_status VARCHAR(30),
    ADD COLUMN IF NOT EXISTS ai_formulation_suggestion TEXT,
    ADD COLUMN IF NOT EXISTS ai_formulation_reasoning TEXT,
    ADD COLUMN IF NOT EXISTS ai_paradigm_status VARCHAR(30),
    ADD COLUMN IF NOT EXISTS ai_paradigm_suggestion TEXT,
    ADD COLUMN IF NOT EXISTS ai_paradigm_reasoning TEXT,
    ADD COLUMN IF NOT EXISTS evidence_passage_id UUID,
    ADD COLUMN IF NOT EXISTS evidence_quote TEXT,
    ADD COLUMN IF NOT EXISTS evidence_assessment VARCHAR(30),
    ADD COLUMN IF NOT EXISTS evidence_reasoning TEXT,
    ADD COLUMN IF NOT EXISTS formulation_decision VARCHAR(30)
        NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS paradigm_decision VARCHAR(30)
        NOT NULL DEFAULT 'pending',
    ADD COLUMN IF NOT EXISTS approved_paradigm_category TEXT,
    ADD COLUMN IF NOT EXISTS formulation_researcher_comment TEXT,
    ADD COLUMN IF NOT EXISTS paradigm_researcher_comment TEXT,
    ADD COLUMN IF NOT EXISTS formulation_reviewed_by TEXT,
    ADD COLUMN IF NOT EXISTS formulation_reviewed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS paradigm_reviewed_by TEXT,
    ADD COLUMN IF NOT EXISTS paradigm_reviewed_at TIMESTAMPTZ;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'concept_reviews_ai_formulation_status_check'
    ) THEN
        ALTER TABLE concept_reviews
            ADD CONSTRAINT concept_reviews_ai_formulation_status_check
            CHECK (ai_formulation_status IS NULL OR ai_formulation_status IN (
                'approved_unchanged', 'needs_revision',
                'researcher_review_required'
            ));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'concept_reviews_ai_paradigm_status_check'
    ) THEN
        ALTER TABLE concept_reviews
            ADD CONSTRAINT concept_reviews_ai_paradigm_status_check
            CHECK (ai_paradigm_status IS NULL OR ai_paradigm_status IN (
                'approved_unchanged', 'needs_revision',
                'researcher_review_required'
            ));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'concept_reviews_evidence_assessment_check'
    ) THEN
        ALTER TABLE concept_reviews
            ADD CONSTRAINT concept_reviews_evidence_assessment_check
            CHECK (evidence_assessment IS NULL OR evidence_assessment IN (
                'sufficient', 'insufficient', 'source_not_found'
            ));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'concept_reviews_formulation_decision_check'
    ) THEN
        ALTER TABLE concept_reviews
            ADD CONSTRAINT concept_reviews_formulation_decision_check
            CHECK (formulation_decision IN (
                'pending', 'approved_original', 'accepted_suggestion',
                'modified', 'rejected_suggestion',
                'researcher_review_required'
            ));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'concept_reviews_paradigm_decision_check'
    ) THEN
        ALTER TABLE concept_reviews
            ADD CONSTRAINT concept_reviews_paradigm_decision_check
            CHECK (paradigm_decision IN (
                'pending', 'approved_original', 'accepted_suggestion',
                'modified', 'rejected_suggestion',
                'researcher_review_required'
            ));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'concept_reviews_evidence_passage_project_fkey'
    ) THEN
        ALTER TABLE concept_reviews
            ADD CONSTRAINT concept_reviews_evidence_passage_project_fkey
            FOREIGN KEY (evidence_passage_id, project_id)
            REFERENCES source_passages (id, project_id);
    END IF;
END $$;

ALTER TABLE concept_review_events
    ADD COLUMN IF NOT EXISTS assessment_type VARCHAR(30),
    ADD COLUMN IF NOT EXISTS approved_paradigm_category TEXT,
    ADD COLUMN IF NOT EXISTS decision_snapshot JSONB;

UPDATE concept_reviews cr
SET original_paradigm_categories = COALESCE((
    SELECT jsonb_agg(
        jsonb_build_object('id', ic.id, 'category', ic.code_text)
        ORDER BY ic.code_text
    )
    FROM concept_code_links ccl
    JOIN initial_codes ic
      ON ic.id = ccl.code_id
     AND ic.project_id = ccl.project_id
    WHERE ccl.project_id = cr.project_id
      AND ccl.concept_id = cr.concept_id
), '[]'::jsonb)
WHERE cr.original_paradigm_categories = '[]'::jsonb;

UPDATE concept_reviews
SET formulation_decision = CASE researcher_decision
    WHEN 'accepted_original' THEN 'approved_original'
    WHEN 'accepted_ai_suggestion' THEN 'accepted_suggestion'
    WHEN 'modified' THEN 'modified'
    ELSE 'pending'
END
WHERE researcher_decision IN (
    'accepted_original', 'accepted_ai_suggestion', 'modified'
);

UPDATE concept_reviews
SET approved_concept_text = CASE
    WHEN researcher_decision='accepted_original' THEN (
        SELECT c.concept_text
        FROM meaningful_concepts c
        WHERE c.id=concept_reviews.concept_id
          AND c.project_id=concept_reviews.project_id
    )
    ELSE approved_concept_text
END
WHERE researcher_decision IN (
    'accepted_original', 'accepted_ai_suggestion', 'modified'
);


INSERT INTO concept_reviews
    (project_id, stage_version_id, concept_id, original_paradigm_categories)
SELECT
    sv.project_id,
    sv.id,
    c.id,
    COALESCE((
        SELECT jsonb_agg(
            jsonb_build_object('id', ic.id, 'category', ic.code_text)
            ORDER BY ic.code_text
        )
        FROM concept_code_links ccl
        JOIN initial_codes ic
          ON ic.id = ccl.code_id
         AND ic.project_id = ccl.project_id
        WHERE ccl.project_id = c.project_id
          AND ccl.concept_id = c.id
    ), '[]'::jsonb)
FROM stage_versions sv
JOIN interviews i
  ON i.project_id = sv.project_id
 AND i.id::text = split_part(sv.scope_key, ':', 2)
JOIN meaningful_concepts c
  ON c.project_id = i.project_id
 AND c.interview_id = i.id
WHERE sv.stage_number = 1
  AND sv.scope_key LIKE 'interview:%'
ON CONFLICT (stage_version_id, concept_id) DO NOTHING;

CREATE INDEX IF NOT EXISTS idx_concept_reviews_independent_decisions
    ON concept_reviews (
        project_id, stage_version_id, formulation_decision, paradigm_decision
    );

COMMIT;
