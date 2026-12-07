BEGIN;

ALTER TABLE stage_versions
    ADD COLUMN IF NOT EXISTS scope_key TEXT;

CREATE TEMP TABLE stage1_2_scope_backfill (
    version_id UUID PRIMARY KEY,
    scope_key TEXT NOT NULL
) ON COMMIT DROP;

WITH candidates AS (
    SELECT DISTINCT
        j.stage_version_id AS version_id,
        'interview:' || j.interview_id::text AS scope_key
    FROM analysis_jobs j
    JOIN stage_versions sv
      ON sv.id = j.stage_version_id
     AND sv.project_id = j.project_id
    WHERE sv.stage_number IN (1, 2)
      AND j.interview_id IS NOT NULL

    UNION

    SELECT DISTINCT
        svi.stage_version_id AS version_id,
        'interview:' || j.interview_id::text AS scope_key
    FROM stage_version_inputs svi
    JOIN stage_versions sv
      ON sv.id = svi.stage_version_id
     AND sv.project_id = svi.project_id
    JOIN stage_versions input_sv
      ON input_sv.id = svi.input_version_id
     AND input_sv.project_id = svi.project_id
    JOIN analysis_jobs j
      ON j.stage_version_id = input_sv.id
     AND j.project_id = input_sv.project_id
    WHERE sv.stage_number = 2
      AND j.interview_id IS NOT NULL
)
INSERT INTO stage1_2_scope_backfill (version_id, scope_key)
SELECT version_id, MIN(scope_key)
FROM candidates
GROUP BY version_id
HAVING COUNT(DISTINCT scope_key) = 1;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM stage_versions sv
        LEFT JOIN stage1_2_scope_backfill b
          ON b.version_id = sv.id
        WHERE sv.stage_number IN (1, 2)
          AND (
              sv.scope_key IS NOT NULL
              AND sv.scope_key NOT IN ('')
              OR b.version_id IS NULL
          )
          AND NOT (
              sv.scope_key IS NOT NULL
              AND sv.scope_key ~ '^interview:[0-9a-fA-F-]{36}$'
          )
    ) THEN
        RAISE EXCEPTION
            'Migration 006 cannot safely infer one interview scope for every Stage 1/2 version';
    END IF;
END $$;

UPDATE stage_versions sv
SET scope_key = b.scope_key
FROM stage1_2_scope_backfill b
WHERE sv.id = b.version_id
  AND sv.stage_number IN (1, 2)
  AND (sv.scope_key IS NULL OR sv.scope_key = '');

UPDATE stage_versions
SET scope_key = 'project'
WHERE stage_number IN (3, 4, 5)
  AND (scope_key IS NULL OR scope_key = '');

ALTER TABLE stage_versions
    DROP CONSTRAINT IF EXISTS stage_versions_scope_key_check;

ALTER TABLE stage_versions
    ALTER COLUMN scope_key SET NOT NULL;

ALTER TABLE stage_versions
    ADD CONSTRAINT stage_versions_scope_key_check
    CHECK (
        (stage_number IN (1, 2)
         AND scope_key ~ '^interview:[0-9a-fA-F-]{36}$')
        OR
        (stage_number IN (3, 4, 5)
         AND scope_key = 'project')
    );

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM stage_versions
        WHERE stage_number IN (1, 2)
          AND scope_key !~ '^interview:[0-9a-fA-F-]{36}$'
    ) THEN
        RAISE EXCEPTION
            'Migration 006 postcondition failed: Stage 1/2 scope_key is invalid';
    END IF;

    IF EXISTS (
        SELECT 1
        FROM stage_versions
        WHERE stage_number IN (3, 4, 5)
          AND scope_key <> 'project'
    ) THEN
        RAISE EXCEPTION
            'Migration 006 postcondition failed: Stage 3/4/5 scope_key is not project';
    END IF;
END $$;

COMMIT;
