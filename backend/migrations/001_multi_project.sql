BEGIN;

-- 1. Create research projects
CREATE TABLE research_projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_code VARCHAR(100) NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT,
    status VARCHAR(20) NOT NULL DEFAULT 'active'
        CHECK (status IN ('active', 'archived')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Create the first research project
INSERT INTO research_projects (project_code, name, description)
VALUES (
    'competency-separation-001',
    'مدل انفصال شایستگی در سازمان‌های دولتی',
    'پروژه پژوهشی اولیه هوشیار'
);

-- 3. Interviews
ALTER TABLE interviews ADD COLUMN project_id UUID;

UPDATE interviews
SET project_id = (
    SELECT id FROM research_projects
    WHERE project_code = 'competency-separation-001'
)
WHERE project_id IS NULL;

ALTER TABLE interviews ALTER COLUMN project_id SET NOT NULL;
ALTER TABLE interviews
    DROP CONSTRAINT interviews_interview_code_key;

ALTER TABLE interviews
    ADD CONSTRAINT interviews_project_code_unique
    UNIQUE (project_id, interview_code);

ALTER TABLE interviews
    ADD CONSTRAINT interviews_id_project_unique
    UNIQUE (id, project_id);

ALTER TABLE interviews
    ADD CONSTRAINT interviews_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES research_projects(id);

CREATE INDEX idx_interviews_project
    ON interviews(project_id);

-- 4. Source passages
ALTER TABLE source_passages ADD COLUMN project_id UUID;

UPDATE source_passages sp
SET project_id = i.project_id
FROM interviews i
WHERE sp.interview_id = i.id;

ALTER TABLE source_passages ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE source_passages
    DROP CONSTRAINT source_passages_interview_id_fkey;

ALTER TABLE source_passages
    ADD CONSTRAINT source_passages_id_project_unique
    UNIQUE (id, project_id);

ALTER TABLE source_passages
    ADD CONSTRAINT source_passages_interview_project_fkey
    FOREIGN KEY (interview_id, project_id)
    REFERENCES interviews(id, project_id);

CREATE INDEX idx_source_passages_project
    ON source_passages(project_id);

-- 5. Meaningful concepts
ALTER TABLE meaningful_concepts ADD COLUMN project_id UUID;

UPDATE meaningful_concepts mc
SET project_id = i.project_id
FROM interviews i
WHERE mc.interview_id = i.id;

ALTER TABLE meaningful_concepts ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE meaningful_concepts
    DROP CONSTRAINT meaningful_concepts_interview_id_fkey;

ALTER TABLE meaningful_concepts
    ADD CONSTRAINT meaningful_concepts_id_project_unique
    UNIQUE (id, project_id);

ALTER TABLE meaningful_concepts
    ADD CONSTRAINT meaningful_concepts_interview_project_fkey
    FOREIGN KEY (interview_id, project_id)
    REFERENCES interviews(id, project_id);

CREATE INDEX idx_meaningful_concepts_project
    ON meaningful_concepts(project_id);

-- 6. Initial codes
ALTER TABLE initial_codes ADD COLUMN project_id UUID;

UPDATE initial_codes
SET project_id = (
    SELECT id FROM research_projects
    WHERE project_code = 'competency-separation-001'
)
WHERE project_id IS NULL;

ALTER TABLE initial_codes ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE initial_codes
    DROP CONSTRAINT initial_codes_code_text_key;

ALTER TABLE initial_codes
    ADD CONSTRAINT initial_codes_project_code_unique
    UNIQUE (project_id, code_text);

ALTER TABLE initial_codes
    ADD CONSTRAINT initial_codes_id_project_unique
    UNIQUE (id, project_id);

ALTER TABLE initial_codes
    ADD CONSTRAINT initial_codes_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES research_projects(id);

CREATE INDEX idx_initial_codes_project
    ON initial_codes(project_id);

-- 7. Concept-to-code links
ALTER TABLE concept_code_links ADD COLUMN project_id UUID;

UPDATE concept_code_links ccl
SET project_id = mc.project_id
FROM meaningful_concepts mc
WHERE ccl.concept_id = mc.id;

ALTER TABLE concept_code_links ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE concept_code_links
    DROP CONSTRAINT concept_code_links_concept_id_fkey;

ALTER TABLE concept_code_links
    DROP CONSTRAINT concept_code_links_code_id_fkey;

ALTER TABLE concept_code_links
    ADD CONSTRAINT concept_code_links_concept_project_fkey
    FOREIGN KEY (concept_id, project_id)
    REFERENCES meaningful_concepts(id, project_id);

ALTER TABLE concept_code_links
    ADD CONSTRAINT concept_code_links_code_project_fkey
    FOREIGN KEY (code_id, project_id)
    REFERENCES initial_codes(id, project_id);

CREATE INDEX idx_concept_code_links_project
    ON concept_code_links(project_id);

-- 8. Concept-to-evidence links
ALTER TABLE concept_evidence_links ADD COLUMN project_id UUID;

UPDATE concept_evidence_links cel
SET project_id = mc.project_id
FROM meaningful_concepts mc
WHERE cel.concept_id = mc.id;

ALTER TABLE concept_evidence_links ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE concept_evidence_links
    DROP CONSTRAINT concept_evidence_links_concept_id_fkey;

ALTER TABLE concept_evidence_links
    DROP CONSTRAINT concept_evidence_links_passage_id_fkey;

ALTER TABLE concept_evidence_links
    ADD CONSTRAINT concept_evidence_links_concept_project_fkey
    FOREIGN KEY (concept_id, project_id)
    REFERENCES meaningful_concepts(id, project_id);

ALTER TABLE concept_evidence_links
    ADD CONSTRAINT concept_evidence_links_passage_project_fkey
    FOREIGN KEY (passage_id, project_id)
    REFERENCES source_passages(id, project_id);

CREATE INDEX idx_concept_evidence_links_project
    ON concept_evidence_links(project_id);

-- 9. Stage versions
ALTER TABLE stage_versions ADD COLUMN project_id UUID;

UPDATE stage_versions
SET project_id = (
    SELECT id FROM research_projects
    WHERE project_code = 'competency-separation-001'
)
WHERE project_id IS NULL;

ALTER TABLE stage_versions ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE stage_versions
    DROP CONSTRAINT stage_versions_stage_number_version_number_key;

ALTER TABLE stage_versions
    ADD CONSTRAINT stage_versions_project_stage_version_unique
    UNIQUE (project_id, stage_number, version_number);

ALTER TABLE stage_versions
    ADD CONSTRAINT stage_versions_id_project_unique
    UNIQUE (id, project_id);

ALTER TABLE stage_versions
    ADD CONSTRAINT stage_versions_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES research_projects(id);

CREATE INDEX idx_stage_versions_project
    ON stage_versions(project_id, stage_number, version_number);

-- 10. Stage version inputs: prevent cross-project connections
ALTER TABLE stage_version_inputs ADD COLUMN project_id UUID;

UPDATE stage_version_inputs svi
SET project_id = sv.project_id
FROM stage_versions sv
WHERE svi.stage_version_id = sv.id;

DO $$
BEGIN
    IF EXISTS (
        SELECT 1
        FROM stage_version_inputs svi
        JOIN stage_versions source_version
          ON source_version.id = svi.stage_version_id
        JOIN stage_versions input_version
          ON input_version.id = svi.input_version_id
        WHERE source_version.project_id <> input_version.project_id
    ) THEN
        RAISE EXCEPTION
            'Cross-project stage version input detected. Migration stopped.';
    END IF;
END $$;

ALTER TABLE stage_version_inputs
    ALTER COLUMN project_id SET NOT NULL;

ALTER TABLE stage_version_inputs
    DROP CONSTRAINT stage_version_inputs_stage_version_id_fkey;

ALTER TABLE stage_version_inputs
    DROP CONSTRAINT stage_version_inputs_input_version_id_fkey;

ALTER TABLE stage_version_inputs
    ADD CONSTRAINT stage_inputs_source_project_fkey
    FOREIGN KEY (stage_version_id, project_id)
    REFERENCES stage_versions(id, project_id);

ALTER TABLE stage_version_inputs
    ADD CONSTRAINT stage_inputs_input_project_fkey
    FOREIGN KEY (input_version_id, project_id)
    REFERENCES stage_versions(id, project_id);

CREATE INDEX idx_stage_inputs_project
    ON stage_version_inputs(project_id);

-- 11. Project-aware audit log
ALTER TABLE research_audit_log ADD COLUMN project_id UUID;

ALTER TABLE research_audit_log
    ADD CONSTRAINT research_audit_project_id_fkey
    FOREIGN KEY (project_id) REFERENCES research_projects(id);

CREATE INDEX idx_audit_project
    ON research_audit_log(project_id);

COMMIT;
