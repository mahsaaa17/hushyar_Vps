from uuid import uuid4

import pytest

from app import main


class Result:
    def __init__(self, one=None, many=None):
        self.one = one
        self.many = many or []

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


class Connection:
    def __init__(self, project_id, version_id, interview_id, concept_ids):
        self.project_id = project_id
        self.version_id = version_id
        self.interview_id = interview_id
        self.concept_ids = concept_ids
        self.executed = []
        self.active_job_id = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, sql, params=None):
        normalized = " ".join(sql.lower().split())
        self.executed.append((normalized, params))

        if "from research_projects" in normalized:
            return Result({"id": self.project_id, "status": "active", "valid": False})
        if "from stage_versions" in normalized:
            return Result({
                "id": self.version_id,
                "stage_number": 1,
                "scope_key": f"interview:{self.interview_id}",
                "status": "draft",
            })
        if "from ai_settings" in normalized:
            return Result({"provider": "groq", "model": "configured-model"})
        if "from meaningful_concepts" in normalized:
            return Result(many=[{"id": item} for item in self.concept_ids])
        if "from analysis_jobs" in normalized and normalized.startswith("select id"):
            return Result(
                {"id": self.active_job_id} if self.active_job_id else None
            )
        if normalized.startswith("insert into analysis_jobs"):
            return Result({
                "id": uuid4(),
                "status": "queued",
                "total_batches": 1,
                "provider": "groq",
                "model_name": "configured-model",
            })
        if normalized.startswith("insert into analysis_batches"):
            return Result()

        raise AssertionError(f"Unexpected SQL in Stage 1 job creation: {normalized}")


def create_endpoint_fixture(monkeypatch, concept_ids):
    project_id = uuid4()
    version_id = uuid4()
    interview_id = uuid4()
    connection = Connection(project_id, version_id, interview_id, concept_ids)
    audit_entries = []
    monkeypatch.setattr(main, "get_db", lambda: connection)
    monkeypatch.setattr(
        main,
        "write_audit",
        lambda *args: audit_entries.append(args),
    )
    return project_id, version_id, interview_id, connection, audit_entries


def test_stage1_job_uses_interview_and_global_groq_without_prior_approval_or_valid_flag(
    monkeypatch,
):
    concept_ids = [uuid4(), uuid4()]
    project_id, version_id, interview_id, connection, audit_entries = (
        create_endpoint_fixture(monkeypatch, concept_ids)
    )

    result = main.create_analysis_job(
        project_id,
        main.Stage1JobCreate(
            stage_version_id=version_id,
            interview_id=interview_id,
            batch_size=10,
        ),
    )

    assert result["stage_number"] == 1
    assert result["interview_id"] == interview_id
    assert result["concept_count"] == len(concept_ids)
    assert result["provider"] == "groq"
    assert result["model"] == "configured-model"
    assert audit_entries
    assert not any(
        "status='approved'" in sql or "status = 'approved'" in sql
        for sql, _ in connection.executed
    )


def test_stage1_job_rejects_missing_concepts_with_clear_prerequisite_error(
    monkeypatch,
):
    project_id, version_id, interview_id, _, _ = create_endpoint_fixture(
        monkeypatch, []
    )

    with pytest.raises(main.HTTPException) as error:
        main.create_analysis_job(
            project_id,
            main.Stage1JobCreate(
                stage_version_id=version_id,
                interview_id=interview_id,
            ),
        )

    assert error.value.status_code == 409
    assert error.value.detail == "This interview has no concepts"


def test_stage1_job_duplicate_reports_the_existing_job_id(monkeypatch):
    concept_ids = [uuid4()]
    project_id, version_id, interview_id, connection, _ = create_endpoint_fixture(
        monkeypatch, concept_ids
    )
    existing_job_id = uuid4()
    connection.active_job_id = existing_job_id

    with pytest.raises(main.HTTPException) as error:
        main.create_analysis_job(
            project_id,
            main.Stage1JobCreate(
                stage_version_id=version_id,
                interview_id=interview_id,
            ),
        )

    assert error.value.status_code == 409
    assert str(existing_job_id) in error.value.detail
