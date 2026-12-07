BEGIN;

CREATE OR REPLACE VIEW paradigm_repository_items AS
SELECT
    c.project_id,
    p.stage_version_id,
    p.interview_id,
    p.id AS proposal_id,
    c.id AS category_id,
    c.category_type,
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
WHERE c.researcher_decision IN ('accepted', 'modified')
  AND p.researcher_decision IN ('accepted', 'modified');

COMMIT;
