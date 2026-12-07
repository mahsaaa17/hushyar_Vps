BEGIN;

ALTER TABLE concept_reviews
    DROP CONSTRAINT concept_reviews_researcher_decision_check;

ALTER TABLE concept_reviews
    ADD CONSTRAINT concept_reviews_researcher_decision_check
    CHECK (researcher_decision IN (
        'pending',
        'accepted_original',
        'accepted_ai_suggestion',
        'modified',
        'needs_discussion',
        'rejected'
    ));

COMMIT;
