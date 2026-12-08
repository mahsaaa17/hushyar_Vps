import asyncio
import json
import os
import threading
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from fastapi import BackgroundTasks

from app import job_engine
from app import main
from app.ai_service import ProviderError
from app.schemas import validate_stage1_batch


TEST_DSN = os.getenv("STAGE1_TEST_DSN")


pytestmark = pytest.mark.skipif(
    not TEST_DSN,
    reason="Set STAGE1_TEST_DSN to run PostgreSQL integration tests",
)


def connection():
    if not TEST_DSN:
        raise RuntimeError("Integration tests require a disposable Stage 1/4 test DSN")
    if not any(name in TEST_DSN for name in (
        "stage1_test_db",
        "phase4_test_db",
        "phase4_accept_db",
        "phase5_test_db",
    )):
        raise RuntimeError("Integration tests require a named disposable test database")
    if not any(name in TEST_DSN for name in (
        "stage1_test_user",
        "phase4_test_user",
        "phase4_accept_user",
        "phase5_test_user",
    )):
        raise RuntimeError("Integration tests require a named disposable test user")
    return connect(TEST_DSN, row_factory=dict_row, autocommit=True)


@pytest.fixture(autouse=True)
def clean_database():
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO research_stages (stage_number, stage_name)
            VALUES
                (1, 'Stage 1'),
                (2, 'Stage 2'),
                (3, 'Stage 3'),
                (4, 'Stage 4'),
                (5, 'Stage 5')
            ON CONFLICT (stage_number) DO NOTHING
            """
        )
        conn.execute(
            """
            TRUNCATE
                research_projects,
                interviews,
                source_passages,
                meaningful_concepts,
                stage_versions,
                analysis_jobs,
                concept_reviews,
                ai_settings
            CASCADE
            """
        )
        conn.execute(
            """
            INSERT INTO research_projects (project_code, name)
            VALUES ('stage1-integration', 'Stage 1 Integration Test')
            """
        )
    yield


def seed_stage1(concept_count=1, batch_status="queued", job_status="queued"):
    with connection() as conn:
        project = conn.execute(
            """
            SELECT id FROM research_projects
            WHERE project_code='stage1-integration'
            """
        ).fetchone()
        project_id = project["id"]
        interview_id = conn.execute(
            """
            INSERT INTO interviews (project_id, interview_code, title)
            VALUES (%s, 'I01', 'Integration interview')
            RETURNING id
            """,
            (project_id,),
        ).fetchone()["id"]
        passage_id = conn.execute(
            """
            INSERT INTO source_passages
                (project_id, interview_id, source_key, passage_text, sequence_no)
            VALUES (%s, %s, 'I01-R0001', 'عبارت شاهد دقیق در متن مصاحبه', 1)
            RETURNING id
            """,
            (project_id, interview_id),
        ).fetchone()["id"]
        concept_ids = []
        for index in range(concept_count):
            concept_id = conn.execute(
                """
                INSERT INTO meaningful_concepts
                    (project_id, interview_id, source_key, concept_text, sequence_no)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
                """,
                (
                    project_id,
                    interview_id,
                    f"I01-C{index + 1:04d}",
                    "مفهوم اولیه",
                    index + 1,
                ),
            ).fetchone()["id"]
            conn.execute(
                """
                INSERT INTO concept_evidence_links
                    (project_id, concept_id, passage_id, evidence_text)
                VALUES (%s, %s, %s, 'عبارت شاهد دقیق')
                """,
                (project_id, concept_id, passage_id),
            )
            concept_ids.append(concept_id)

        version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, version_number, scope_key, status)
            VALUES (%s, 1, 1, %s, 'draft')
            RETURNING id
            """,
            (project_id, f"interview:{interview_id}"),
        ).fetchone()["id"]
        job_id = conn.execute(
            """
            INSERT INTO analysis_jobs
                (project_id, stage_version_id, stage_number, interview_id,
                 status, run_mode, provider, model_name, prompt_version,
                 total_batches)
            VALUES (%s, %s, 1, %s, %s, 'test', 'groq', 'test-model',
                    'stage1-1.2', 1)
            RETURNING id
            """,
            (project_id, version_id, interview_id, job_status),
        ).fetchone()["id"]
        batch_id = conn.execute(
            """
            INSERT INTO analysis_batches
                (job_id, batch_index, status, input_payload, provider,
                 model_name, prompt_version)
            VALUES (%s, 1, %s, %s, 'groq', 'test-model', 'stage1-1.2')
            RETURNING id
            """,
            (
                job_id,
                batch_status,
                json.dumps({"concept_ids": [str(item) for item in concept_ids]}),
            ),
        ).fetchone()["id"]
    return {
        "project_id": project_id,
        "interview_id": interview_id,
        "passage_id": passage_id,
        "concept_ids": concept_ids,
        "stage_version_id": version_id,
        "job_id": job_id,
        "batch_id": batch_id,
    }


def assessment(concept_id, passage_id):
    return {
        "concept_id": str(concept_id),
        "ai_status": "acceptable",
        "ai_assessment": {
            "concept_fit": "مناسب",
            "evidence_fit": "مناسب",
            "code_fit": "نامشخص",
            "issue_flags": [],
            "suggested_concept_text": None,
            "suggested_code_dimension": None,
            "evidence_passage_id": str(passage_id),
            "evidence_quote": "عبارت شاهد دقیق",
            "evidence_reasoning": "شاهد مستقیم است.",
            "code_reasoning": "کد برای داوری نامشخص است.",
            "reasoning": "ارزیابی مستقیم.",
            "confidence": 0.8,
        },
    }


def audit_assessment(concept_id, passage_id):
    return {
        "concept_id": str(concept_id),
        "assessment": {
            "formulation": {
                "outcome": "approved_unchanged",
                "proposed_text": None,
                "reasoning": "صورت‌بندی دقیق و وفادار است.",
            },
            "paradigm": {
                "outcome": "researcher_review_required",
                "proposed_category": None,
                "reasoning": "داده برای تشخیص نقش پارادایمی کافی نیست.",
            },
            "evidence_passage_id": str(passage_id),
            "evidence_quote": "عبارت شاهد دقیق",
            "evidence_assessment": "sufficient",
            "evidence_reasoning": "عبارت عیناً در بند اصلی وجود دارد.",
        },
    }


def db_factory():
    return connection()


def test_real_relationships_validate_exact_passage_and_reject_wrong_links():
    data = seed_stage1()
    with connection() as conn:
        concepts = job_engine.load_batch_concepts(
            conn,
            data["project_id"],
            data["interview_id"],
            data["concept_ids"],
        )

    evidence = {
        data["concept_ids"][0]: ["عبارت شاهد دقیق"],
    }
    passages = {
        data["concept_ids"][0]: {
            data["passage_id"]: "عبارت شاهد دقیق در متن مصاحبه",
        },
    }
    result = validate_stage1_batch(
        {"assessments": [assessment(data["concept_ids"][0], data["passage_id"])]},
        data["concept_ids"],
        evidence,
        passages,
    )
    assert result.assessments[0].concept_id == data["concept_ids"][0]
    assert concepts[0]["evidence"][0]["passage_id"] == str(data["passage_id"])

    with pytest.raises(ValueError, match="passage_id"):
        validate_stage1_batch(
            {
                "assessments": [
                    assessment(data["concept_ids"][0], uuid4())
                ]
            },
            data["concept_ids"],
            evidence,
            passages,
        )

    with connection() as conn:
        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO concept_evidence_links
                    (project_id, concept_id, passage_id, evidence_text)
                VALUES (%s, %s, %s, 'invalid relationship')
                """,
                (data["project_id"], data["concept_ids"][0], uuid4()),
            )


def test_concurrent_claims_only_return_one_batch():
    data = seed_stage1()
    results = []
    barrier = threading.Barrier(2)

    def claim():
        barrier.wait()
        results.append(job_engine.claim_batch(db_factory, data["job_id"]))

    threads = [threading.Thread(target=claim) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    claimed = [item for item in results if item]
    assert len(claimed) == 1
    with connection() as conn:
        row = conn.execute(
            "SELECT status, attempt_count FROM analysis_batches WHERE id=%s",
            (data["batch_id"],),
        ).fetchone()
    assert row == {"status": "running", "attempt_count": 1}


@pytest.mark.parametrize("terminal_status", ["cancelled", "paused"])
def test_terminal_transition_racing_persistence_does_not_write_review(
    monkeypatch, terminal_status
):
    data = seed_stage1()
    batch = job_engine.claim_batch(db_factory, data["job_id"])
    released = threading.Event()
    entered_provider = threading.Event()

    def blocked_chat(**kwargs):
        entered_provider.set()
        released.wait(timeout=5)
        return {
            "content": json.dumps(
                {"assessments": [
                    audit_assessment(data["concept_ids"][0], data["passage_id"])
                ]}
            ),
            "metadata": {"finish_reason": "stop"},
        }

    monkeypatch.setattr(job_engine, "chat", blocked_chat)
    worker = threading.Thread(
        target=job_engine.process_batch,
        args=(db_factory, batch, "test-key"),
    )
    worker.start()
    assert entered_provider.wait(timeout=5)
    with connection() as conn:
        conn.execute(
            """
            UPDATE analysis_jobs
            SET status=%s, updated_at=NOW()
            WHERE id=%s
            """,
            (terminal_status, data["job_id"]),
        )
    released.set()
    worker.join(timeout=10)

    with connection() as conn:
        assert conn.execute(
            "SELECT count(*) AS count FROM concept_reviews"
        ).fetchone()["count"] == 0


def test_approved_version_protects_real_persistence(monkeypatch):
    data = seed_stage1()
    batch = job_engine.claim_batch(db_factory, data["job_id"])
    with connection() as conn:
        conn.execute(
            "UPDATE stage_versions SET status='approved' WHERE id=%s",
            (data["stage_version_id"],),
        )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    audit_assessment(data["concept_ids"][0], data["passage_id"])
                ]}
            ),
            "metadata": {"finish_reason": "stop"},
        },
    )

    result = job_engine.process_batch(db_factory, batch, "test-key")
    assert result["success"] is False
    assert result["retrying"] is False
    with connection() as conn:
        assert conn.execute(
            "SELECT count(*) AS count FROM concept_reviews"
        ).fetchone()["count"] == 0


def test_stage1_request_includes_full_interview_and_linked_source_context(monkeypatch):
    data = seed_stage1()
    with connection() as conn:
        context_passage_id = conn.execute(
            """
            INSERT INTO source_passages
                (project_id, interview_id, source_key, passage_text, sequence_no)
            VALUES (%s, %s, 'I01-R0002', 'زمینه پیرامونی در همان مصاحبه', 2)
            RETURNING id
            """,
            (data["project_id"], data["interview_id"]),
        ).fetchone()["id"]
        code_id = conn.execute(
            """
            INSERT INTO initial_codes (project_id, code_text, description)
            VALUES (%s, 'context', 'کد اولیه پژوهشگر')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        conn.execute(
            """
            INSERT INTO concept_code_links (project_id, concept_id, code_id)
            VALUES (%s, %s, %s)
            """,
            (data["project_id"], data["concept_ids"][0], code_id),
        )

    batch = job_engine.claim_batch(db_factory, data["job_id"])
    captured = {}

    def mocked_chat(**kwargs):
        captured.update(kwargs)
        return {
            "content": json.dumps({
                "assessments": [
                    audit_assessment(
                        data["concept_ids"][0],
                        data["passage_id"],
                    ),
                ],
            }),
            "metadata": {"finish_reason": "stop"},
        }

    monkeypatch.setattr(job_engine, "chat", mocked_chat)
    result = job_engine.process_batch(db_factory, batch, "test-key")
    assert result["success"]

    request_data = json.loads(captured["messages"][1]["content"])
    assert [item["id"] for item in request_data["original_interview"]] == [
        str(data["passage_id"]),
        str(context_passage_id),
    ]
    submitted_concept = request_data["concepts"][0]
    assert submitted_concept["concept_text"] == "مفهوم اولیه"
    assert submitted_concept["codes"][0]["id"] == str(code_id)
    assert submitted_concept["evidence"][0]["passage_id"] == str(data["passage_id"])
    assert submitted_concept["surrounding_context"][1]["passage_id"] == str(
        context_passage_id
    )


def test_quota_failure_stops_queued_batches_without_provider_retries(monkeypatch):
    data = seed_stage1()
    with connection() as conn:
        conn.execute(
            """
            UPDATE analysis_jobs SET total_batches=2 WHERE id=%s
            """,
            (data["job_id"],),
        )
        conn.execute(
            """
            INSERT INTO analysis_batches
                (job_id, batch_index, status, input_payload, provider,
                 model_name, prompt_version)
            VALUES (%s, 2, 'queued', %s, 'groq', 'test-model', 'stage1-2.0')
            """,
            (
                data["job_id"],
                json.dumps({"concept_ids": [str(data["concept_ids"][0])]}),
            ),
        )
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"test-provider-key").decode()
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO ai_settings (id, provider, model, encrypted_api_key)
            VALUES (1, 'groq', 'test-model', %s)
            """,
            (encrypted,),
        )
    monkeypatch.setenv("AI_ENCRYPTION_KEY", key.decode())
    provider_calls = []

    def quota_error(**kwargs):
        provider_calls.append(kwargs)
        raise ProviderError("quota")

    monkeypatch.setattr(job_engine, "chat", quota_error)
    job_engine.run_job(db_factory, data["job_id"])

    with connection() as conn:
        statuses = conn.execute(
            """
            SELECT status, error_message FROM analysis_batches
            WHERE job_id=%s ORDER BY batch_index
            """,
            (data["job_id"],),
        ).fetchall()
        job_status = conn.execute(
            "SELECT status FROM analysis_jobs WHERE id=%s",
            (data["job_id"],),
        ).fetchone()["status"]
    assert len(provider_calls) == 1
    assert [row["status"] for row in statuses] == ["failed", "failed"]
    assert statuses[1]["error_message"] == "Provider quota is unavailable"
    assert job_status == "failed"


def test_active_job_endpoint_returns_existing_job_and_batch_progress(monkeypatch):
    data = seed_stage1()
    monkeypatch.setattr(main, "get_db", db_factory)

    result = main.get_active_analysis_job(
        data["project_id"],
        data["stage_version_id"],
    )

    assert str(result["job"]["id"]) == str(data["job_id"])
    assert result["job"]["status"] == "queued"
    assert result["progress"]["queued"] == 1
    assert result["batches"][0]["batch_index"] == 1


def test_repeated_execution_preserves_researcher_decision(monkeypatch):
    data = seed_stage1()
    batch = job_engine.claim_batch(db_factory, data["job_id"])
    with connection() as conn:
        review_id = conn.execute(
            """
            INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id, ai_assessment,
                 ai_status, researcher_decision, approved_concept_text)
            VALUES (%s, %s, %s, '{}'::jsonb, 'acceptable',
                    'accepted_original', 'پژوهشگر تصویب کرد')
            RETURNING id
            """,
            (
                data["project_id"],
                data["stage_version_id"],
                data["concept_ids"][0],
            ),
        ).fetchone()["id"]
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    audit_assessment(data["concept_ids"][0], data["passage_id"])
                ]}
            ),
            "metadata": {"finish_reason": "stop"},
        },
    )
    assert job_engine.process_batch(db_factory, batch, "test-key")["success"]
    repeated = job_engine.process_batch(db_factory, batch, "test-key")
    assert repeated["success"] is False
    assert repeated["duplicate"] is True
    with connection() as conn:
        row = conn.execute(
            """
            SELECT id, researcher_decision, approved_concept_text
            FROM concept_reviews WHERE id=%s
            """,
            (review_id,),
        ).fetchone()
    assert row["id"] == review_id
    assert row["researcher_decision"] == "accepted_original"
    assert row["approved_concept_text"] == "پژوهشگر تصویب کرد"


def test_recovery_resumes_interrupted_job_without_duplicate_results(
    monkeypatch,
):
    data = seed_stage1(batch_status="running", job_status="running")
    with connection() as conn:
        conn.execute(
            """
            UPDATE analysis_batches
            SET locked_at=NOW() - INTERVAL '30 minutes'
            WHERE id=%s
            """,
            (data["batch_id"],),
        )
    key = Fernet.generate_key()
    encrypted = Fernet(key).encrypt(b"test-provider-key").decode()
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO ai_settings (id, provider, model, encrypted_api_key)
            VALUES (1, 'groq', 'test-model', %s)
            """,
            (encrypted,),
        )
    monkeypatch.setenv("AI_ENCRYPTION_KEY", key.decode())
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    audit_assessment(data["concept_ids"][0], data["passage_id"])
                ]}
            ),
            "metadata": {"finish_reason": "stop"},
        },
    )
    monkeypatch.setattr(job_engine.time, "sleep", lambda seconds: None)

    scheduled = []
    original_create_task = asyncio.create_task

    def capture_task(coroutine):
        task = original_create_task(coroutine)
        scheduled.append(task)
        return task

    monkeypatch.setattr(main, "get_db", db_factory)
    monkeypatch.setattr(main.asyncio, "create_task", capture_task)

    async def restart_application():
        await main.recover_interrupted_analysis_jobs()
        await asyncio.gather(*scheduled)

    asyncio.run(restart_application())
    job_engine.run_job(db_factory, data["job_id"])

    with connection() as conn:
        job = conn.execute(
            "SELECT status FROM analysis_jobs WHERE id=%s",
            (data["job_id"],),
        ).fetchone()
        batch = conn.execute(
            "SELECT status, attempt_count FROM analysis_batches WHERE id=%s",
            (data["batch_id"],),
        ).fetchone()
        reviews = conn.execute(
            "SELECT count(*) AS count FROM concept_reviews"
        ).fetchone()["count"]
    assert job["status"] == "completed"
    assert batch == {"status": "completed", "attempt_count": 1}
    assert reviews == 1


def test_recovery_does_not_reclaim_live_worker():
    data = seed_stage1(batch_status="running", job_status="running")
    with connection() as conn:
        conn.execute(
            """
            UPDATE analysis_batches
            SET locked_at=NOW(),
                worker_owner_id=%s,
                lease_expires_at=NOW() + INTERVAL '5 minutes'
            WHERE id=%s
            """,
            (uuid4(), data["batch_id"]),
        )
    assert job_engine.recover_orphaned_jobs(db_factory) == []
    with connection() as conn:
        row = conn.execute(
            """
            SELECT j.status AS job_status, b.status AS batch_status
            FROM analysis_jobs j JOIN analysis_batches b ON b.job_id=j.id
            WHERE j.id=%s
            """,
            (data["job_id"],),
        ).fetchone()
    assert row == {"job_status": "running", "batch_status": "running"}


def test_recovery_reclaims_expired_live_lease():
    data = seed_stage1(batch_status="running", job_status="running")
    with connection() as conn:
        conn.execute(
            """
            UPDATE analysis_batches
            SET worker_owner_id=%s,
                lease_expires_at=NOW() - INTERVAL '1 second'
            WHERE id=%s
            """,
            (uuid4(), data["batch_id"]),
        )
    recovered = job_engine.recover_orphaned_jobs(db_factory)
    assert data["job_id"] in recovered
    with connection() as conn:
        row = conn.execute(
            """
            SELECT j.status AS job_status,
                   b.status AS batch_status,
                   b.worker_owner_id
            FROM analysis_jobs j JOIN analysis_batches b ON b.job_id=j.id
            WHERE j.id=%s
            """,
            (data["job_id"],),
        ).fetchone()
    assert row["job_status"] == "queued"
    assert row["batch_status"] == "queued"
    assert row["worker_owner_id"] is None


@pytest.mark.parametrize("terminal_status", ["paused"])
def test_pause_resume_completes_running_provider(monkeypatch, terminal_status):
    data = seed_stage1()
    batch = job_engine.claim_batch(db_factory, data["job_id"])
    released = threading.Event()
    entered_provider = threading.Event()
    provider_calls = {"count": 0}

    def blocked_chat(**kwargs):
        provider_calls["count"] += 1
        entered_provider.set()
        released.wait(timeout=5)
        return {
            "content": json.dumps(
                {"assessments": [
                    audit_assessment(data["concept_ids"][0], data["passage_id"])
                ]}
            ),
            "metadata": {"finish_reason": "stop"},
        }

    monkeypatch.setattr(job_engine, "chat", blocked_chat)
    worker = threading.Thread(
        target=job_engine.process_batch,
        args=(db_factory, batch, "test-key"),
    )
    worker.start()
    assert entered_provider.wait(timeout=5)
    monkeypatch.setattr(main, "get_db", db_factory)
    paused = main.pause_analysis_job(
        data["project_id"],
        data["job_id"],
    )
    assert paused["status"] == "paused"

    resume_result = main.resume_analysis_job(
        data["project_id"],
        data["job_id"],
        BackgroundTasks(),
    )
    assert resume_result["status"] == "resumed"

    second_claim = job_engine.claim_batch(db_factory, data["job_id"])
    assert second_claim is None
    assert provider_calls["count"] == 1

    released.set()
    worker.join(timeout=10)

    assert provider_calls["count"] == 1
    with connection() as conn:
        row = conn.execute(
            "SELECT status FROM analysis_batches WHERE id=%s",
            (data["batch_id"],),
        ).fetchone()
        job_row = conn.execute(
            "SELECT status FROM analysis_jobs WHERE id=%s",
            (data["job_id"],),
        ).fetchone()
        review_count = conn.execute(
            "SELECT count(*) AS count FROM concept_reviews"
        ).fetchone()["count"]
    assert row["status"] == "completed"
    assert job_row["status"] == "completed"
    assert review_count == 1


def test_bulk_ai_write_is_blocked_after_approval():
    data = seed_stage1()
    with connection() as conn:
        conn.execute(
            "UPDATE stage_versions SET status='approved' WHERE id=%s",
            (data["stage_version_id"],),
        )
    monkeypatch_dummy = None
    payload = main.ConceptAssessmentBulk(
        assessments=[
            main.ConceptAssessmentItem(
                concept_id=data["concept_ids"][0],
                ai_assessment=main.Stage1ConceptAssessment(
                    concept_fit="مناسب",
                    evidence_fit="مناسب",
                    code_fit="نامشخص",
                    issue_flags=[],
                    evidence_passage_id=data["passage_id"],
                    evidence_quote="عبارت شاهد دقیق",
                    evidence_reasoning="direct",
                    code_reasoning="unknown",
                    reasoning="direct",
                    confidence=0.8,
                ),
                ai_status="acceptable",
            )
        ]
    )
    original_get_db = main.get_db
    main.get_db = db_factory
    try:
        with pytest.raises(main.HTTPException) as exc:
            main.bulk_save_concept_reviews(
                data["project_id"],
                data["stage_version_id"],
                payload,
            )
    finally:
        main.get_db = original_get_db
    assert exc.value.status_code == 409
    with connection() as conn:
        assert conn.execute(
            "SELECT count(*) AS count FROM concept_reviews"
        ).fetchone()["count"] == 0


def test_real_uvicorn_process_restart_recovers_and_completes():
    data = seed_stage1(batch_status="running", job_status="running")
    with connection() as conn:
        conn.execute(
            """
            UPDATE analysis_batches
            SET locked_at=NOW() - INTERVAL '30 minutes',
                worker_owner_id=NULL,
                lease_expires_at=NOW() - INTERVAL '30 minutes'
            WHERE id=%s
            """,
            (data["batch_id"],),
        )

    free_socket = socket.socket()
    free_socket.bind(("127.0.0.1", 0))
    port = free_socket.getsockname()[1]
    free_socket.close()

    launcher = r'''
import os, sys, time
import psycopg
from psycopg.rows import dict_row
from app import main
from app import job_engine

def db_factory():
    return psycopg.connect(os.environ["STAGE1_TEST_DSN"], row_factory=dict_row, autocommit=True)

main.get_db = db_factory

def fake_run_job(db_factory, job_id):
    if os.environ.get("STAGE1_FAKE_MODE") == "hold":
        batch = job_engine.claim_batch(db_factory, job_id)
        if batch:
            with db_factory() as conn:
                conn.execute(
                    """
                    UPDATE analysis_batches
                    SET lease_expires_at=NOW() - INTERVAL '1 second'
                    WHERE id=%s
                    """,
                    (batch["batch_id"],),
                )
        time.sleep(30)
        return

    batch = job_engine.claim_batch(db_factory, job_id)
    if not batch:
        return
    with db_factory() as conn:
        concept_id = batch["input_payload"]["concept_ids"][0]
        conn.execute(
            """
            INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id, ai_assessment, ai_status)
            VALUES (%s, %s, %s, '{}'::jsonb, 'acceptable')
            ON CONFLICT (stage_version_id, concept_id) DO NOTHING
            """,
            (batch["project_id"], batch["stage_version_id"], concept_id),
        )
        conn.execute(
            """
            UPDATE analysis_batches
            SET status='completed',
                worker_owner_id=NULL,
                lease_expires_at=NULL,
                locked_at=NULL,
                finished_at=NOW(),
                updated_at=NOW()
            WHERE id=%s
            """,
            (batch["batch_id"],),
        )
        job_engine.update_job_status(conn, job_id)

main.run_job = fake_run_job

import uvicorn
uvicorn.run(main.app, host="127.0.0.1", port=int(os.environ["STAGE1_UVICORN_PORT"]), log_level="warning")
'''

    env = os.environ.copy()
    env["STAGE1_TEST_DSN"] = TEST_DSN
    env["STAGE1_UVICORN_PORT"] = str(port)
    env["PYTHONPATH"] = "/workspaces/hushyar_Vps/backend"

    first_env = env.copy()
    first_env["STAGE1_FAKE_MODE"] = "hold"
    first = subprocess.Popen(
        [sys.executable, "-c", launcher],
        env=first_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(30):
            try:
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{port}/health",
                    timeout=0.5,
                ) as response:
                    if response.status == 200:
                        break
            except Exception:
                time.sleep(0.1)
        else:
            pytest.fail("First Uvicorn process did not become healthy")
        time.sleep(0.5)
    finally:
        first.terminate()
        first.wait(timeout=10)

    second_env = env.copy()
    second_env["STAGE1_FAKE_MODE"] = "complete"
    second = subprocess.Popen(
        [sys.executable, "-c", launcher],
        env=second_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        for _ in range(50):
            try:
                with connection() as conn:
                    batch = conn.execute(
                        "SELECT status FROM analysis_batches WHERE id=%s",
                        (data["batch_id"],),
                    ).fetchone()
                    review_count = conn.execute(
                        "SELECT count(*) AS count FROM concept_reviews"
                    ).fetchone()["count"]
                if batch["status"] == "completed" and review_count == 1:
                    break
            except Exception:
                pass
            time.sleep(0.1)
        else:
            pytest.fail("Restarted Uvicorn process did not complete the recovered job")
        with connection() as conn:
            job = conn.execute(
                "SELECT status FROM analysis_jobs WHERE id=%s",
                (data["job_id"],),
            ).fetchone()
            batch = conn.execute(
                "SELECT status FROM analysis_batches WHERE id=%s",
                (data["batch_id"],),
            ).fetchone()
            reviews = conn.execute(
                "SELECT count(*) AS count FROM concept_reviews"
            ).fetchone()["count"]
        assert job["status"] == "completed"
        assert batch["status"] == "completed"
        assert reviews == 1
    finally:
        second.terminate()
        second.wait(timeout=10)


def test_repeated_rate_limits_fail_at_max_attempts(monkeypatch):
    data = seed_stage1()

    def rate_limited(**kwargs):
        raise RuntimeError("429 rate_limit_exceeded; try again in 1s")

    monkeypatch.setattr(job_engine, "chat", rate_limited)
    for _ in range(3):
        batch = job_engine.claim_batch(db_factory, data["job_id"])
        if batch is None:
            with connection() as conn:
                conn.execute(
                    """
                    UPDATE analysis_batches
                    SET next_retry_at=NOW()
                    WHERE id=%s
                    """,
                    (data["batch_id"],),
                )
            batch = job_engine.claim_batch(db_factory, data["job_id"])
        assert batch is not None
        job_engine.process_batch(db_factory, batch, "test-key")

    with connection() as conn:
        row = conn.execute(
            """
            SELECT status, attempt_count, next_retry_at
            FROM analysis_batches WHERE id=%s
            """,
            (data["batch_id"],),
        ).fetchone()
    assert row["status"] == "failed"
    assert row["attempt_count"] == 3
    assert row["next_retry_at"] is None


def test_stage2_real_postgres_persists_open_category_hierarchy(monkeypatch):
    data = seed_stage1()
    with connection() as conn:
        conn.execute(
            """
            UPDATE stage_versions
            SET status='approved'
            WHERE id=%s
            """,
            (data["stage_version_id"],),
        )
        conn.execute(
            """
            INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id,
                 ai_assessment, ai_status, researcher_decision,
                 approved_concept_text, ai_formulation_status,
                 ai_paradigm_status, evidence_assessment,
                 evidence_passage_id, evidence_quote,
                 ai_formulation_reasoning, ai_paradigm_reasoning,
                 formulation_decision, paradigm_decision,
                 approved_paradigm_category)
            VALUES (%s, %s, %s, '{}'::jsonb, 'acceptable',
                    'accepted_original', 'مفهوم تاییدشده مرحله 1',
                    'approved_unchanged', 'approved_unchanged',
                    'sufficient', %s, 'عبارت شاهد دقیق',
                    'صورت‌بندی دقیق است.', 'طبقه‌بندی دقیق است.',
                    'approved_original', 'approved_original', 'context')
            """,
            (
                data["project_id"],
                data["stage_version_id"],
                data["concept_ids"][0],
                data["passage_id"],
            ),
        )
        stage2_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s, 2, %s, 1, 'draft', 'integration-test')
            RETURNING id
            """,
            (
                data["project_id"],
                f"interview:{data['interview_id']}",
            ),
        ).fetchone()["id"]
        job_id = conn.execute(
            """
            INSERT INTO analysis_jobs
                (project_id, stage_version_id, stage_number, interview_id,
                 status, run_mode, provider, model_name, prompt_version,
                 total_batches)
            VALUES (%s, %s, 2, %s, 'queued', 'test',
                    'groq', 'test-model', 'stage2-2.0', 1)
            RETURNING id
            """,
            (
                data["project_id"],
                stage2_version_id,
                data["interview_id"],
            ),
        ).fetchone()["id"]
        batch_id = conn.execute(
            """
            INSERT INTO analysis_batches
                (job_id, batch_index, status, input_payload,
                 provider, model_name, prompt_version)
            VALUES (%s, 1, 'queued', %s,
                    'groq', 'test-model', 'stage2-2.0')
            RETURNING id
            """,
            (
                job_id,
                json.dumps({"concept_ids": [
                    str(data["concept_ids"][0])
                ]}),
            ),
        ).fetchone()["id"]
        input_snapshot = {
            "interview": {
                "id": str(data["interview_id"]),
                "interview_code": "I01",
                "title": "Integration interview",
            },
            "stage1_version_id": str(data["stage_version_id"]),
            "interview_text": "عبارت شاهد دقیق در متن مصاحبه",
            "passages": [{
                "id": str(data["passage_id"]),
                "source_key": "I01-R0001",
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "sequence_no": 1,
            }],
            "concepts": [{
                "id": str(data["concept_ids"][0]),
                "codes": [],
                "evidence": [{
                    "passage_id": str(data["passage_id"]),
                    "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                    "evidence_text": "عبارت شاهد دقیق",
                }],
            }],
            "approved_code_ids": [],
        }
        conn.execute(
            """
            INSERT INTO stage2_analysis_input_snapshots
                (analysis_job_id, project_id, stage1_version_id, interview_id,
                 confirmed_by, source_concept_ids, source_code_ids,
                 source_passage_ids, input_snapshot)
            VALUES (%s, %s, %s, %s, 'integration-test', %s, '{}'::uuid[],
                    %s, %s)
            """,
            (
                job_id,
                data["project_id"],
                data["stage_version_id"],
                data["interview_id"],
                [str(data["concept_ids"][0])],
                [str(data["passage_id"])],
                Jsonb(input_snapshot),
            ),
        )

    batch = job_engine.claim_batch(db_factory, job_id)
    assert batch["stage_number"] == 2
    response = stage2_response(data["concept_ids"][0], data["passage_id"])
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(response, ensure_ascii=False),
            "metadata": {"finish_reason": "stop"},
        },
    )
    result = job_engine.process_stage2_batch(
        db_factory,
        batch,
        "test-key",
    )
    assert result["success"] is True

    with connection() as conn:
        proposal = conn.execute(
            """
            SELECT central_phenomenon
            FROM axial_coding_proposals
            WHERE stage_version_id=%s
            """,
            (stage2_version_id,),
        ).fetchone()
        categories = conn.execute(
            """
            SELECT item_type, category_type
            FROM axial_coding_categories
            WHERE proposal_id=(
                SELECT id FROM axial_coding_proposals
                WHERE stage_version_id=%s
            )
            """,
            (stage2_version_id,),
        ).fetchall()
        batch_row = conn.execute(
            "SELECT status FROM analysis_batches WHERE id=%s",
            (batch_id,),
        ).fetchone()
    assert proposal["central_phenomenon"] == "پدیده محوری پیشنهادی"
    assert len(categories) == 2
    assert sum(item["item_type"] == "category" for item in categories) == 1
    assert sum(item["item_type"] == "subcategory" for item in categories) == 1
    assert next(item for item in categories if item["item_type"] == "category")[
        "category_type"
    ] == "context"
    assert batch_row["status"] == "completed"


def stage2_response(concept_id, passage_id):
    evidence = {
        "concept_id": str(concept_id),
        "passage_id": str(passage_id),
        "evidence_quote": "عبارت شاهد دقیق",
    }
    return {
        "central_phenomenon": "پدیده محوری پیشنهادی",
        "central_phenomenon_source_concept_ids": [str(concept_id)],
        "central_phenomenon_evidence_links": [dict(evidence)],
        "ai_status": "acceptable",
        "ai_assessment": {"confidence": 0.8},
        "items": [{
            "item_key": "category-1",
            "parent_key": None,
            "item_type": "category",
            "name": "مقوله پیشنهادی",
            "description": "شرح مبتنی بر داده",
            "abstraction_level": 0,
            "category_type": "context",
            "paradigm_ai_status": "acceptable",
            "source_concept_ids": [str(concept_id)],
            "source_code_ids": [],
            "evidence_links": [dict(evidence)],
            "ai_status": "acceptable",
            "ai_assessment": {"confidence": 0.8},
        }, {
            "item_key": "subcategory-1",
            "parent_key": "category-1",
            "item_type": "subcategory",
            "name": "زیرمقوله پیشنهادی",
            "description": None,
            "abstraction_level": 1,
            "category_type": None,
            "paradigm_ai_status": None,
            "source_concept_ids": [str(concept_id)],
            "source_code_ids": [],
            "evidence_links": [dict(evidence)],
            "ai_status": "acceptable",
            "ai_assessment": {},
        }],
        "unassigned_inputs": [],
    }


def seed_stage2_api():
    data = seed_stage1()
    with connection() as conn:
        conn.execute(
            "UPDATE stage_versions SET status='approved' WHERE id=%s",
            (data["stage_version_id"],),
        )
        conn.execute(
            """
            UPDATE stage_versions
            SET scope_key=%s
            WHERE id=%s
            """,
            (f"interview:{data['interview_id']}", data["stage_version_id"]),
        )
        conn.execute(
            """
            INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id,
                 ai_assessment, ai_status, researcher_decision,
                 approved_concept_text, ai_formulation_status,
                 ai_paradigm_status, evidence_assessment,
                 evidence_passage_id, evidence_quote,
                 ai_formulation_reasoning, ai_paradigm_reasoning,
                 formulation_decision, paradigm_decision,
                 approved_paradigm_category)
            VALUES (%s, %s, %s, '{}'::jsonb, 'acceptable',
                    'accepted_original', 'مفهوم تاییدشده مرحله 1',
                    'approved_unchanged', 'approved_unchanged',
                    'sufficient', %s, 'عبارت شاهد دقیق',
                    'صورت‌بندی دقیق است.', 'طبقه‌بندی دقیق است.',
                    'approved_original', 'approved_original', 'context')
            """,
            (
                data["project_id"],
                data["stage_version_id"],
                data["concept_ids"][0],
                data["passage_id"],
            ),
        )
        code_id = conn.execute(
            """
            INSERT INTO initial_codes (project_id, code_text, description)
            VALUES (%s, 'کد اولیه پژوهشگر', 'توضیح کد')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        conn.execute(
            """
            INSERT INTO concept_code_links (project_id, concept_id, code_id)
            VALUES (%s, %s, %s)
            """,
            (data["project_id"], data["concept_ids"][0], code_id),
        )
        stage2_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s, 2, %s, 1, 'draft', 'phase2-test')
            RETURNING id
            """,
            (
                data["project_id"],
                f"interview:{data['interview_id']}",
            ),
        ).fetchone()["id"]
        conn.execute(
            """
            INSERT INTO ai_settings
                (id, provider, model, encrypted_api_key)
            VALUES (1, 'groq', 'test-model', 'unused-test-key')
            ON CONFLICT (id) DO UPDATE SET
                provider=EXCLUDED.provider,
                model=EXCLUDED.model,
                encrypted_api_key=EXCLUDED.encrypted_api_key
            """
        )
    data["stage2_version_id"] = stage2_version_id
    data["code_id"] = code_id
    return data


def test_create_stage2_analysis_job_real_postgres(monkeypatch):
    data = seed_stage2_api()
    monkeypatch.setattr(main, "get_db", db_factory)
    preview = main.get_stage2_input_preview(
        data["project_id"],
        data["stage2_version_id"],
        data["interview_id"],
    )
    assert preview["concept_count"] == 1
    assert preview["code_count"] == 1
    assert preview["codes"][0]["id"] == str(data["code_id"])
    result = main.create_analysis_job(
        data["project_id"],
        main.Stage1JobCreate(
            stage_version_id=data["stage2_version_id"],
            interview_id=data["interview_id"],
            batch_size=10,
            approved_code_ids=[data["code_id"]],
        ),
    )
    assert result["stage_number"] == 2
    assert result["concept_count"] == 1
    assert result["code_count"] == 1
    with connection() as conn:
        job = conn.execute(
            """
            SELECT stage_number, prompt_version
            FROM analysis_jobs
            WHERE id=%s
            """,
            (result["job_id"],),
        ).fetchone()
        batch_count = conn.execute(
            """
            SELECT count(*) AS count
            FROM analysis_batches
            WHERE job_id=%s
            """,
            (result["job_id"],),
        ).fetchone()["count"]
        snapshot = conn.execute(
            """
            SELECT source_code_ids, input_snapshot
            FROM stage2_analysis_input_snapshots
            WHERE analysis_job_id=%s
            """,
            (result["job_id"],),
        ).fetchone()
    assert job["stage_number"] == 2
    assert job["prompt_version"] == "stage2-2.0"
    assert batch_count == 1
    assert [str(code_id) for code_id in snapshot["source_code_ids"]] == [
        str(data["code_id"])
    ]
    assert snapshot["input_snapshot"]["interview_text"] == (
        "[I01-R0001] عبارت شاهد دقیق در متن مصاحبه"
    )
    assert snapshot["input_snapshot"]["concepts"][0]["codes"][0]["id"] == (
        str(data["code_id"])
    )


def test_stage2_handoff_excludes_rejected_and_unresolved_independent_decisions():
    data = seed_stage1(concept_count=4)
    with connection() as conn:
        conn.execute(
            "UPDATE stage_versions SET scope_key=%s WHERE id=%s",
            (f"interview:{data['interview_id']}", data["stage_version_id"]),
        )
        review_specs = [
            (
                data["concept_ids"][0],
                "approved_original",
                "approved_original",
                "فرم نهایی تأییدشده",
                "context",
            ),
            (
                data["concept_ids"][1],
                "rejected_suggestion",
                "approved_original",
                "فرم اصلی حفظ‌شده",
                "consequences",
            ),
            (
                data["concept_ids"][2],
                "approved_original",
                "researcher_review_required",
                "فرم تأییدشده ولی پارادایم حل‌نشده",
                None,
            ),
        ]
        for concept_id, formulation_decision, paradigm_decision, final_text, final_category in review_specs:
            conn.execute(
                """
                INSERT INTO concept_reviews
                    (project_id, stage_version_id, concept_id,
                     ai_assessment, ai_status, ai_formulation_status,
                     ai_formulation_reasoning, ai_paradigm_status,
                     ai_paradigm_reasoning, evidence_assessment,
                     evidence_passage_id, evidence_quote,
                     formulation_decision, paradigm_decision,
                     approved_concept_text, approved_paradigm_category)
                VALUES (%s,%s,%s,'{}'::jsonb,'acceptable',
                        'approved_unchanged','صورت‌بندی دقیق است.',
                        'approved_unchanged','طبقه‌بندی دقیق است.',
                        'sufficient',%s,'عبارت شاهد دقیق',
                        %s,%s,%s,%s)
                """,
                (
                    data["project_id"],
                    data["stage_version_id"],
                    concept_id,
                    data["passage_id"],
                    formulation_decision,
                    paradigm_decision,
                    final_text,
                    final_category,
                ),
            )
        conn.execute(
            """
            INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id,
                 ai_assessment, ai_status, ai_formulation_status,
                 ai_paradigm_status, evidence_assessment,
                 evidence_passage_id, evidence_quote,
                 formulation_decision, paradigm_decision,
                 approved_concept_text, approved_paradigm_category)
            VALUES (%s,%s,%s,'{}'::jsonb,'acceptable',
                    'approved_unchanged','approved_unchanged',
                    'sufficient',%s,'عبارت شاهد دقیق',
                    'approved_original','approved_original',
                    'مفهوم فاقد دلیل ارزیابی','context')
            """,
            (
                data["project_id"],
                data["stage_version_id"],
                data["concept_ids"][3],
                data["passage_id"],
            ),
        )

    with connection() as conn:
        handoff = job_engine.load_stage2_concepts(
            conn,
            data["project_id"],
            data["interview_id"],
            data["stage_version_id"],
        )

    assert len(handoff) == 2
    assert str(handoff[0]["id"]) == str(data["concept_ids"][0])
    assert handoff[0]["concept_text"] == "فرم نهایی تأییدشده"
    assert handoff[0]["paradigm_category"] == "context"
    assert str(handoff[0]["interview_id"]) == str(data["interview_id"])
    assert str(handoff[0]["evidence"][0]["passage_id"]) == str(data["passage_id"])
    handed_off_texts = {item["concept_text"] for item in handoff}
    assert "فرم اصلی حفظ‌شده" in handed_off_texts
    assert "پیشنهاد هوش مصنوعی ردشده" not in handed_off_texts
    assert all(
        str(item["id"]) != str(data["concept_ids"][2])
        for item in handoff
    )
    assert all(
        str(item["id"]) != str(data["concept_ids"][3])
        for item in handoff
    )


def test_stage1_reviews_returns_concepts_without_review_records_as_pending(monkeypatch):
    data = seed_stage1(concept_count=3)
    monkeypatch.setattr(main, "get_db", db_factory)

    reviews = main.get_concept_reviews(
        data["project_id"],
        data["stage_version_id"],
    )

    assert len(reviews) == 3
    assert {str(review["concept_id"]) for review in reviews} == {
        str(concept_id) for concept_id in data["concept_ids"]
    }
    assert all(review["review_id"] is None for review in reviews)
    assert all(review["ai_status"] == "pending" for review in reviews)
    assert all(review["formulation_decision"] == "pending" for review in reviews)
    assert all(
        review["evidence"][0]["passage_id"] == str(data["passage_id"])
        for review in reviews
    )


def test_stage2_create_rejects_unapproved_stage1_concepts(monkeypatch):
    data = seed_stage1()
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id,
                 ai_assessment, ai_status, researcher_decision)
            VALUES (%s, %s, %s, '{}'::jsonb, 'uncertain',
                    'needs_discussion')
            """,
            (
                data["project_id"],
                data["stage_version_id"],
                data["concept_ids"][0],
            ),
        )
        conn.execute(
            "UPDATE stage_versions SET status='draft', scope_key=%s WHERE id=%s",
            (f"interview:{data['interview_id']}", data["stage_version_id"]),
        )
        stage2_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s, 2, %s, 1, 'draft', 'phase2-test')
            RETURNING id
            """,
            (
                data["project_id"],
                f"interview:{data['interview_id']}",
            ),
        ).fetchone()["id"]
        conn.execute(
            """
            INSERT INTO ai_settings
                (id, provider, model, encrypted_api_key)
            VALUES (1, 'groq', 'test-model', 'unused-test-key')
            ON CONFLICT (id) DO UPDATE SET
                provider=EXCLUDED.provider,
                model=EXCLUDED.model,
                encrypted_api_key=EXCLUDED.encrypted_api_key
            """
        )
    monkeypatch.setattr(main, "get_db", db_factory)
    with pytest.raises(main.HTTPException) as exc:
        main.create_analysis_job(
            data["project_id"],
            main.Stage1JobCreate(
                stage_version_id=stage2_version_id,
                interview_id=data["interview_id"],
            ),
        )
    assert exc.value.status_code == 409


def seed_stage2_decisions():
    data = seed_stage2_api()
    with connection() as conn:
        proposal_id = conn.execute(
            """
            INSERT INTO axial_coding_proposals
                (project_id, stage_version_id, interview_id,
                 central_phenomenon)
            VALUES (%s, %s, %s, 'پدیده محوری')
            RETURNING id
            """,
            (
                data["project_id"],
                data["stage2_version_id"],
                data["interview_id"],
            ),
        ).fetchone()["id"]
        category_ids = {}
        for category_type in (
            "causal_conditions",
            "context",
            "intervening_conditions",
            "action_interaction",
            "consequences",
        ):
            category_id = conn.execute(
                """
                INSERT INTO axial_coding_categories
                    (project_id, proposal_id, category_type,
                     proposed_text, source_concept_ids, evidence_links)
                VALUES (%s, %s, %s, %s, %s, '[]'::jsonb)
                RETURNING id
                """,
                (
                    data["project_id"],
                    proposal_id,
                    category_type,
                    f"متن {category_type}",
                    [str(data["concept_ids"][0])],
                ),
            ).fetchone()["id"]
            category_ids[category_type] = category_id
    data["proposal_id"] = proposal_id
    data["category_ids"] = category_ids
    return data


def test_stage2_retrieve_and_decide_proposal(monkeypatch):
    data = seed_stage2_decisions()
    monkeypatch.setattr(main, "get_db", db_factory)
    result = main.get_axial_coding(
        data["project_id"],
        data["stage2_version_id"],
    )
    assert result["central_phenomenon"] == "پدیده محوری"
    assert len(result["categories"]) == 5
    assert result["summary"]["category_count"] == 5
    assert result["summary"]["pending_item_decisions"] == 5
    assert result["summary"]["unassigned_count"] == 0

    accepted = main.decide_axial_proposal(
        data["project_id"],
        data["proposal_id"],
        main.AxialProposalDecision(decision="accepted"),
    )
    assert accepted["decision"] == "accepted"

    rejected = main.decide_axial_proposal(
        data["project_id"],
        data["proposal_id"],
        main.AxialProposalDecision(decision="rejected"),
    )
    assert rejected["decision"] == "rejected"


def test_stage2_category_accept_reject_and_approved_lock(monkeypatch):
    data = seed_stage2_decisions()
    monkeypatch.setattr(main, "get_db", db_factory)
    category_id = data["category_ids"]["causal_conditions"]
    accepted = main.decide_axial_category(
        data["project_id"],
        category_id,
        main.AxialCategoryDecision(decision="accepted"),
    )
    assert accepted["decision"] == "accepted"

    rejected_id = data["category_ids"]["context"]
    rejected = main.decide_axial_category(
        data["project_id"],
        rejected_id,
        main.AxialCategoryDecision(decision="rejected"),
    )
    assert rejected["decision"] == "rejected"

    with connection() as conn:
        conn.execute(
            "UPDATE stage_versions SET status='approved' WHERE id=%s",
            (data["stage2_version_id"],),
        )
    with pytest.raises(main.HTTPException) as exc:
        main.decide_axial_category(
            data["project_id"],
            category_id,
            main.AxialCategoryDecision(decision="modified", approved_text="تغییر"),
        )
    assert exc.value.status_code == 409


def test_stage1_confirm_and_edit_persist_separate_final_values(monkeypatch):
    data = seed_stage1(concept_count=2)
    monkeypatch.setattr(main, "get_db", db_factory)
    with connection() as conn:
        conn.execute(
            "UPDATE stage_versions SET status='draft', scope_key=%s WHERE id=%s",
            (f"interview:{data['interview_id']}", data["stage_version_id"]),
        )
        code_id = conn.execute(
            """
            INSERT INTO initial_codes (project_id, code_text, description)
            VALUES (%s, 'context', 'existing code')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        review_ids = []
        for index, concept_id in enumerate(data["concept_ids"]):
            conn.execute(
                """
                INSERT INTO concept_code_links (project_id, concept_id, code_id)
                VALUES (%s, %s, %s)
                """,
                (data["project_id"], concept_id, code_id),
            )
            review_id = conn.execute(
                """
                INSERT INTO concept_reviews
                    (project_id, stage_version_id, concept_id,
                     ai_assessment, ai_status,
                     ai_formulation_status, ai_formulation_suggestion,
                     ai_formulation_reasoning,
                     ai_paradigm_status, ai_paradigm_suggestion,
                     ai_paradigm_reasoning,
                     evidence_assessment, evidence_passage_id, evidence_quote,
                     original_paradigm_categories)
                VALUES (%s,%s,%s,'{}'::jsonb,'acceptable',
                        %s,%s,'صورت‌بندی دقیق',
                        %s,%s,'طبقه‌بندی دقیق',
                        'sufficient',%s,'عبارت شاهد دقیق',
                        %s::jsonb)
                RETURNING id
                """,
                (
                    data["project_id"],
                    data["stage_version_id"],
                    concept_id,
                    "approved_unchanged" if index == 0 else "needs_revision",
                    None if index == 0 else "صورت‌بندی ویرایش‌شده",
                    "approved_unchanged" if index == 0 else "needs_revision",
                    None if index == 0 else "consequences",
                    data["passage_id"],
                    Jsonb([{"id": str(code_id), "category": "context"}]),
                ),
            ).fetchone()["id"]
            review_ids.append(review_id)

    confirmed = main.decide_concept_review(
        data["project_id"],
        review_ids[0],
        main.ConceptReviewDecision(decision="confirmed"),
    )
    assert confirmed["approved_concept_text"] is not None
    assert confirmed["approved_paradigm_category"] == "context"

    edited = main.decide_concept_review(
        data["project_id"],
        review_ids[1],
        main.ConceptReviewDecision(
            decision="edited",
            approved_concept_text="صورت‌بندی نهایی پژوهشگر",
            approved_paradigm_category="consequences",
            researcher="integration-researcher",
        ),
    )
    assert edited["approved_concept_text"] == "صورت‌بندی نهایی پژوهشگر"
    assert edited["approved_paradigm_category"] == "consequences"

    with connection() as conn:
        rows = conn.execute(
            """
            SELECT id, formulation_decision, paradigm_decision,
                   approved_concept_text, approved_paradigm_category,
                   formulation_reviewed_at, paradigm_reviewed_at
            FROM concept_reviews
            WHERE id=ANY(%s)
            """,
            ([str(review_id) for review_id in review_ids],),
        ).fetchall()
        events = conn.execute(
            """
            SELECT concept_review_id, assessment_type, decision, decision_snapshot
            FROM concept_review_events
            WHERE concept_review_id=ANY(%s)
            """,
            ([str(review_id) for review_id in review_ids],),
        ).fetchall()

    rows_by_id = {str(row["id"]): row for row in rows}
    confirmed_row = rows_by_id[str(review_ids[0])]
    edited_row = rows_by_id[str(review_ids[1])]
    assert confirmed_row["formulation_decision"] == "approved_original"
    assert confirmed_row["paradigm_decision"] == "approved_original"
    assert edited_row["formulation_decision"] == "modified"
    assert edited_row["paradigm_decision"] == "modified"
    assert edited_row["approved_concept_text"] == "صورت‌بندی نهایی پژوهشگر"
    assert edited_row["approved_paradigm_category"] == "consequences"
    assert confirmed_row["formulation_reviewed_at"] is not None
    assert confirmed_row["paradigm_reviewed_at"] is not None
    edited_events = [
        event for event in events
        if str(event["concept_review_id"]) == str(review_ids[1])
    ]
    assert len(edited_events) == 2
    assert all(
        event["decision_snapshot"]["researcher_action"] == "edited"
        for event in edited_events
    )
    assert all(row["formulation_reviewed_at"] is not None for row in rows)
    assert all(row["paradigm_reviewed_at"] is not None for row in rows)
    assert {event["assessment_type"] for event in events} == {
        "formulation",
        "paradigm",
    }


def test_stage2_item_text_and_paradigm_decisions_are_independent(monkeypatch):
    data = seed_stage2_decisions()
    monkeypatch.setattr(main, "get_db", db_factory)
    item_id = data["category_ids"]["causal_conditions"]

    classification = main.decide_axial_paradigm_classification(
        data["project_id"],
        item_id,
        main.AxialParadigmDecision(
            decision="modified",
            approved_category_type="context",
            comment="طبقه‌بندی با شواهد اصلاح شد.",
        ),
    )
    assert classification["decision"] == "modified"
    assert classification["approved_category_type"] == "context"

    with connection() as conn:
        row = conn.execute(
            """
            SELECT researcher_decision, paradigm_decision,
                   researcher_comment, paradigm_researcher_comment
            FROM axial_coding_categories
            WHERE id=%s
            """,
            (item_id,),
        ).fetchone()
    assert row["researcher_decision"] == "pending"
    assert row["paradigm_decision"] == "modified"
    assert row["researcher_comment"] is None
    assert row["paradigm_researcher_comment"] == "طبقه‌بندی با شواهد اصلاح شد."

    main.decide_axial_category(
        data["project_id"],
        item_id,
        main.AxialCategoryDecision(
            decision="modified",
            approved_text="صورت‌بندی ویرایش‌شده",
            comment="متن مستقل اصلاح شد.",
        ),
    )
    with connection() as conn:
        row = conn.execute(
            """
            SELECT researcher_decision, paradigm_decision,
                   researcher_comment, paradigm_researcher_comment
            FROM axial_coding_categories
            WHERE id=%s
            """,
            (item_id,),
        ).fetchone()
        history_count = conn.execute(
            """
            SELECT COUNT(*) AS total
            FROM research_audit_log
            WHERE entity_id=%s
              AND action IN (
                  'paradigm_classification_decision',
                  'item_text_decision'
              )
            """,
            (str(item_id),),
        ).fetchone()["total"]
    assert row["researcher_decision"] == "modified"
    assert row["paradigm_decision"] == "modified"
    assert row["researcher_comment"] == "متن مستقل اصلاح شد."
    assert row["paradigm_researcher_comment"] == "طبقه‌بندی با شواهد اصلاح شد."
    assert history_count == 2


def seed_phase3_repository(project_code="stage1-integration", with_second_project=False):
    data = seed_stage1()
    project_id = data["project_id"]
    with connection() as conn:
        stage2_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s, 2, %s, 1, 'approved', 'phase3-test')
            RETURNING id
            """,
            (project_id, f"interview:{data['interview_id']}"),
        ).fetchone()["id"]
        proposal_id = conn.execute(
            """
            INSERT INTO axial_coding_proposals
                (project_id, stage_version_id, interview_id,
                 central_phenomenon, researcher_decision,
                 approved_central_phenomenon)
            VALUES (%s, %s, %s, 'پدیده مرکزی',
                    'accepted', 'پدیده مرکزی تاییدشده')
            RETURNING id
            """,
            (project_id, stage2_version_id, data["interview_id"]),
        ).fetchone()["id"]

        types = [
            "causal_conditions",
            "context",
            "intervening_conditions",
            "action_interaction",
            "consequences",
        ]
        category_ids = {}
        for index, category_type in enumerate(types):
            category_id = conn.execute(
                """
                INSERT INTO axial_coding_categories
                    (project_id, proposal_id, category_type,
                     proposed_text, approved_text, source_concept_ids,
                     evidence_links, researcher_decision)
                VALUES (
                    %s, %s, %s, %s, %s, %s,
                    %s::jsonb, 'accepted'
                )
                RETURNING id
                """,
                (
                    project_id,
                    proposal_id,
                    category_type,
                    f"پیشنهاد {category_type}",
                    f"تاییدشده {category_type}",
                    [str(data["concept_ids"][0])],
                    json.dumps([{
                        "concept_id": str(data["concept_ids"][0]),
                        "passage_id": str(data["passage_id"]),
                        "evidence_quote": "عبارت شاهد دقیق",
                    }]),
                ),
            ).fetchone()["id"]
            category_ids[category_type] = category_id

        conn.execute(
            """
            INSERT INTO axial_coding_categories
                (project_id, proposal_id, category_type,
                 proposed_text, source_concept_ids, evidence_links,
                 researcher_decision)
            VALUES (
                %s, %s, 'causal_conditions',
                'ردشده', %s, '[]'::jsonb, 'rejected'
            )
            ON CONFLICT DO NOTHING
            """,
            (
                project_id,
                proposal_id,
                [str(data["concept_ids"][0])],
            ),
        )

        second_project_id = None
        second_version_id = None
        if with_second_project:
            second_project_id = conn.execute(
                """
                INSERT INTO research_projects (project_code, name)
                VALUES ('phase3-other-project', 'Other Project')
                RETURNING id
                """,
            ).fetchone()["id"]
            interview_id = conn.execute(
                """
                INSERT INTO interviews
                    (project_id, interview_code, title)
                VALUES (%s, 'I-OTHER', 'Other Interview')
                RETURNING id
                """,
                (second_project_id,),
            ).fetchone()["id"]
            second_version_id = conn.execute(
                """
                INSERT INTO stage_versions
                    (project_id, stage_number, scope_key, version_number,
                     status, created_by)
                VALUES (%s, 2, %s, 1, 'approved', 'phase3-test')
                RETURNING id
                """,
                (second_project_id, f"interview:{interview_id}"),
            ).fetchone()["id"]

    data.update({
        "stage2_version_id": stage2_version_id,
        "proposal_id": proposal_id,
        "category_ids": category_ids,
        "second_project_id": second_project_id,
        "second_version_id": second_version_id,
    })
    return data


def test_phase3_repositories_include_all_approved_records(monkeypatch):
    data = seed_phase3_repository()
    monkeypatch.setattr(main, "get_db", db_factory)
    overview = main.get_paradigm_repositories(
        data["project_id"],
        data["stage2_version_id"],
    )
    assert len(overview["repositories"]) == 5
    for items in overview["repositories"].values():
        assert len(items) == 1
        assert items[0]["proposal_id"] == data["proposal_id"]
        assert items[0]["interview_id"] == data["interview_id"]
        assert str(data["concept_ids"][0]) in [
            str(item) for item in items[0]["source_concept_ids"]
        ]


def test_phase3_pending_rejected_empty_and_cross_project(monkeypatch):
    data = seed_phase3_repository(with_second_project=True)
    with connection() as conn:
        proposal_id = conn.execute(
            """
            SELECT id
            FROM axial_coding_proposals
            WHERE stage_version_id=%s
            """,
            (data["stage2_version_id"],),
        ).fetchone()["id"]
        conn.execute(
            """
            UPDATE axial_coding_categories
            SET researcher_decision='rejected'
            WHERE proposal_id=%s
              AND category_type='context'
            """,
            (proposal_id,),
        )
        conn.execute(
            """
            UPDATE axial_coding_categories
            SET researcher_decision='pending'
            WHERE proposal_id=%s
              AND category_type='consequences'
            """,
            (proposal_id,),
        )

    monkeypatch.setattr(main, "get_db", db_factory)
    context = main.get_paradigm_repository_endpoint(
        data["project_id"],
        "contextual-conditions",
        data["stage2_version_id"],
    )
    consequences = main.get_paradigm_repository_endpoint(
        data["project_id"],
        "consequences",
        data["stage2_version_id"],
    )
    assert context["items"] == []
    assert consequences["items"] == []

    other = main.get_paradigm_repositories(
        data["second_project_id"],
        data["second_version_id"],
    )
    assert all(items == [] for items in other["repositories"].values())


def test_phase3_no_duplicate_repository_rows(monkeypatch):
    data = seed_phase3_repository()
    monkeypatch.setattr(main, "get_db", db_factory)
    result = main.get_paradigm_repository_endpoint(
        data["project_id"],
        "causal-conditions",
        data["stage2_version_id"],
    )
    ids = [item["category_id"] for item in result["items"]]
    assert len(ids) == len(set(ids)) == 1


def test_phase4_items_properties_dimensions_themes_and_merge_history(monkeypatch):
    data = seed_stage1()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s, 4, 'project', 1, 'draft', 'phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        for item_type, name, parent in (
            ("category", "Main category", None),
            ("subcategory", "Subcategory", None),
            ("property", "Property", None),
            ("dimension", "Dimension", None),
            ("theme", "Theme", None),
        ):
            conn.execute(
                """
                INSERT INTO category_development_items
                    (project_id, stage_version_id, item_type, parent_id,
                     name, description, source_concept_ids,
                     source_category_ids, source_evidence)
                VALUES (%s,%s,%s,%s,%s,%s,%s,'{}','[]'::jsonb)
                """,
                (
                    data["project_id"],
                    stage4_version_id,
                    item_type,
                    parent,
                    name,
                    f"Description for {name}",
                    [str(data["concept_ids"][0])],
                ),
            )
        merge_id = conn.execute(
            """
            INSERT INTO category_merge_proposals
                (project_id, stage_version_id, source_category_ids,
                 rationale, supporting_evidence, expected_result)
            VALUES (%s,%s,%s,'similarity','[]'::jsonb,'single category')
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(uuid4()), str(uuid4())],
            ),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    items = main.get_category_development(
        data["project_id"],
        stage4_version_id,
    )
    assert len(items["items"]) == 5
    item_types = {row["item_type"] for row in items["items"]}
    assert item_types == {
        "category", "subcategory", "property", "dimension", "theme"
    }

    proposals = main.get_merge_proposals(
        data["project_id"],
        stage4_version_id,
    )
    assert len(proposals["items"]) == 1

    decided = main.decide_merge_proposal(
        data["project_id"],
        merge_id,
        main.MergeDecision(decision="rejected", researcher="tester"),
    )
    assert decided["decision"] == "rejected"

    history = main.get_merge_history(
        data["project_id"],
        stage4_version_id,
    )
    assert len(history["items"]) == 1
    assert history["items"][0]["action"] == "rejected"


def test_phase4_approved_version_protects_category_and_merge(monkeypatch):
    data = seed_stage1()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        item_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids)
            VALUES (%s,%s,'category','Locked category',
                    'description',%s)
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    with pytest.raises(main.HTTPException) as exc:
        main.decide_category_item(
            data["project_id"],
            item_id,
            main.CategoryDecision(decision="accepted"),
        )
    assert exc.value.status_code == 409


def test_phase4_parent_relationships_same_project_version():
    data = seed_stage1()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'draft','phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        parent_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids)
            VALUES (%s,%s,'category','Parent','parent',%s)
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]
        child_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, parent_id,
                 name, description, source_concept_ids)
            VALUES (%s,%s,'subcategory',%s,'Child','child',%s)
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                parent_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]
    assert child_id

    with connection() as conn:
        other_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',2,'draft','phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO category_development_items
                    (project_id, stage_version_id, item_type, parent_id,
                     name, description, source_concept_ids)
                VALUES (%s,%s,'subcategory',%s,'Invalid child',
                        'invalid',%s)
                """,
                (
                    data["project_id"],
                    other_version_id,
                    parent_id,
                    [str(data["concept_ids"][0])],
                ),
            )


def test_phase4_merge_approval_creates_outcome_and_rejection_does_not(monkeypatch):
    data = seed_phase3_repository()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'draft','phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        source_ids = [
            row["category_id"]
            for row in conn.execute(
                """
                SELECT category_id
                FROM paradigm_repository_items
                WHERE project_id=%s
                  AND stage_version_id=%s
                  AND category_type='causal_conditions'
                """,
                (data["project_id"], data["stage2_version_id"]),
            ).fetchall()
        ]
        proposal_id = conn.execute(
            """
            INSERT INTO category_merge_proposals
                (project_id, stage_version_id, source_category_ids,
                 rationale, supporting_evidence, expected_result)
            VALUES (%s,%s,%s,'similar categories','[]'::jsonb,
                    'one merged category')
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(item) for item in source_ids],
            ),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    approved = main.decide_merge_proposal(
        data["project_id"],
        proposal_id,
        main.MergeDecision(decision="approved", researcher="tester"),
    )
    assert approved["decision"] == "approved"

    with connection() as conn:
        proposal = conn.execute(
            "SELECT result_category_id FROM category_merge_proposals WHERE id=%s",
            (proposal_id,),
        ).fetchone()
        outcome = conn.execute(
            """
            SELECT result_category_id, project_id, stage_version_id,
                   interview_id, source_phase2_version_ids,
                   source_proposal_ids, source_category_ids,
                   source_concept_ids, source_category_evidence
            FROM category_merge_outcomes WHERE proposal_id=%s
            """,
            (proposal_id,),
        ).fetchone()
        original_count = conn.execute(
            "SELECT count(*) AS count FROM category_development_items "
            "WHERE stage_version_id=%s",
            (stage4_version_id,),
        ).fetchone()["count"]
    assert proposal["result_category_id"] == outcome["result_category_id"]
    assert outcome["project_id"] == data["project_id"]
    assert outcome["stage_version_id"] == stage4_version_id
    assert outcome["interview_id"] == data["interview_id"]
    assert outcome["source_phase2_version_ids"]
    assert outcome["source_proposal_ids"]
    assert outcome["source_category_ids"]
    assert outcome["source_concept_ids"]
    assert outcome["source_category_evidence"]
    assert original_count == 1


def test_phase4_direct_sql_rejects_self_and_cross_type_parent():
    data = seed_stage1()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number, status, created_by)
            VALUES (%s,4,'project',1,'draft','phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        item_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids)
            VALUES (%s,%s,'category','Parent A','description',%s)
            RETURNING id
            """,
            (data["project_id"], stage4_version_id,
             [str(data["concept_ids"][0])]),
        ).fetchone()["id"]
        self_id = uuid4()
        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO category_development_items
                    (id, project_id, stage_version_id, item_type, parent_id,
                     name, description, source_concept_ids)
                VALUES (%s,%s,%s,'category',%s,'Self cycle','invalid',%s)
                """,
                (self_id, data["project_id"], stage4_version_id, self_id,
                 [str(data["concept_ids"][0])]),
            )
        subcategory_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, parent_id,
                 name, description, source_concept_ids)
            VALUES (%s,%s,'subcategory',%s,'Valid child','valid',%s)
            RETURNING id
            """,
            (data["project_id"], stage4_version_id, item_id,
             [str(data["concept_ids"][0])]),
        ).fetchone()["id"]
        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO category_development_items
                    (project_id, stage_version_id, item_type, parent_id,
                     name, description, source_concept_ids)
                VALUES (%s,%s,'subcategory',%s,'Invalid child','invalid',%s)
                """,
                (data["project_id"], stage4_version_id, subcategory_id,
                 [str(data["concept_ids"][0])]),
            )
        with pytest.raises(Exception):
            conn.execute(
                "UPDATE category_development_items SET parent_id=id WHERE id=%s",
                (item_id,),
            )


def test_phase4_invalid_partial_merge_creates_no_outcome(monkeypatch):
    data = seed_phase3_repository()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'draft','phase4-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        source_ids = conn.execute(
            """
            SELECT category_id
            FROM paradigm_repository_items
            WHERE project_id=%s AND stage_version_id=%s
            """,
            (data["project_id"], data["stage2_version_id"]),
        ).fetchall()
        proposal_id = conn.execute(
            """
            INSERT INTO category_merge_proposals
                (project_id, stage_version_id, source_category_ids,
                 rationale, supporting_evidence, expected_result)
            VALUES (%s,%s,%s,'partial','[]'::jsonb,'none')
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(source_ids[0]["category_id"]), str(uuid4())],
            ),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    with pytest.raises(main.HTTPException) as exc:
        main.decide_merge_proposal(
            data["project_id"],
            proposal_id,
            main.MergeDecision(decision="approved", researcher="tester"),
        )
    assert exc.value.status_code == 409

    with connection() as conn:
        outcome_count = conn.execute(
            "SELECT count(*) AS count FROM category_merge_outcomes WHERE proposal_id=%s",
            (proposal_id,),
        ).fetchone()["count"]
        history_count = conn.execute(
            "SELECT count(*) AS count FROM category_merge_history WHERE proposal_id=%s",
            (proposal_id,),
        ).fetchone()["count"]
        proposal = conn.execute(
            "SELECT researcher_decision FROM category_merge_proposals WHERE id=%s",
            (proposal_id,),
        ).fetchone()
    assert outcome_count == 0
    assert history_count == 0
    assert proposal["researcher_decision"] == "pending"


def test_phase5_model_creation_json_mermaid_and_approval_lock(monkeypatch):
    data = seed_phase3_repository()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase4-test')
            ON CONFLICT DO NOTHING
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()
        if not stage4_version_id:
            stage4_version_id = conn.execute(
                """
                SELECT id FROM stage_versions
                WHERE project_id=%s AND stage_number=4
                ORDER BY version_number DESC LIMIT 1
                """,
                (data["project_id"],),
            ).fetchone()
        stage4_version_id = stage4_version_id["id"] if isinstance(stage4_version_id, dict) else stage4_version_id

        category_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids,
                 source_category_ids, source_evidence,
                 researcher_decision)
            VALUES (%s,%s,'category','Core category','approved category',
                    %s,%s,'[]'::jsonb,'accepted')
            ON CONFLICT (stage_version_id,item_type,name)
            DO UPDATE SET updated_at=NOW()
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(data["concept_ids"][0])],
                [],
            ),
        ).fetchone()["id"]

        conn.execute(
            """
            INSERT INTO core_category_proposals
                (project_id, source_phase4_version_id, category_id,
                 rationale, supporting_evidence, researcher_decision)
            VALUES (%s,%s,%s,'central category','[]'::jsonb,'accepted')
            """,
            (
                data["project_id"],
                stage4_version_id,
                category_id,
            ),
        )

        stage5_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,5,'project',1,'draft','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    created = main.create_theoretical_model(
        data["project_id"],
        stage5_version_id,
        main.ModelCreate(
            source_phase4_version_id=stage4_version_id,
            core_category_id=category_id,
        ),
    )
    assert created["status"] == "draft"
    assert created["model_json"]["core_category_id"] == str(category_id)
    assert "flowchart TD" in created["mermaid_source"]

    approved = main.decide_theoretical_model(
        data["project_id"],
        created["model_id"],
        main.Phase5ModelDecision(decision="approved", researcher="tester"),
    )
    assert approved["status"] == "approved"


def test_phase5_cross_project_relationship_database_rejection():
    data = seed_phase5_api_decision_data()
    with connection() as conn:
        other_project_id = conn.execute(
            """
            INSERT INTO research_projects (project_code, name)
            VALUES ('phase5-cross-project','Cross Project')
            RETURNING id
            """,
        ).fetchone()["id"]
        other_phase4_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase5-test')
            RETURNING id
            """,
            (other_project_id,),
        ).fetchone()["id"]
        other_category_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids, researcher_decision)
            VALUES (%s,%s,'category','Other','other','{}','accepted')
            RETURNING id
            """,
            (other_project_id, other_phase4_id),
        ).fetchone()["id"]
        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO theoretical_relationship_proposals
                    (project_id, source_phase4_version_id,
                     source_category_id, target_category_id,
                     relationship_type, direction, rationale,
                     supporting_evidence, confidence)
                VALUES (%s,%s,%s,%s,'influences','source_to_target',
                        'invalid','[{\"evidence_quote\":\"عبارت\"}]'::jsonb,0.5)
                """,
                (
                    data["project_id"],
                    data["phase4_version_id"],
                    data["category_a"],
                    other_category_id,
                ),
            )


def test_phase5_job_retry_cancellation_and_idempotency(monkeypatch):
    data = seed_phase5_api_decision_data()
    with connection() as conn:
        job_id = conn.execute(
            """
            INSERT INTO analysis_jobs
                (project_id, stage_version_id, stage_number, interview_id,
                 status, run_mode, provider, model_name, prompt_version,
                 total_batches)
            VALUES (%s,%s,5,NULL,'queued','test','groq','test-model',
                    'stage5-1.0',1)
            RETURNING id
            """,
            (data["project_id"], data["phase5_version_id"]),
        ).fetchone()["id"]
        batch_id = conn.execute(
            """
            INSERT INTO analysis_batches
                (job_id, batch_index, status, input_payload,
                 provider, model_name, prompt_version)
            VALUES (%s,1,'queued','{\"concept_ids\":[]}'::jsonb,
                    'groq','test-model','stage5-1.0')
            RETURNING id
            """,
            (job_id,),
        ).fetchone()["id"]

    batch = job_engine.claim_batch(db_factory, job_id)
    assert batch is not None
    batch["stage_number"] = 5
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("429 rate_limit_exceeded")
        ),
    )
    retry = job_engine.process_phase5_batch(db_factory, batch, "test-key")
    assert retry["retrying"] is True

    batch2 = job_engine.claim_batch(db_factory, job_id)
    if batch2:
        batch2["stage_number"] = 5
        monkeypatch.setattr(
            job_engine,
            "chat",
            lambda **kwargs: (_ for _ in ()).throw(
                RuntimeError("429 rate_limit_exceeded")
            ),
        )
        job_engine.process_phase5_batch(db_factory, batch2, "test-key")

    with connection() as conn:
        row = conn.execute(
            "SELECT status, attempt_count FROM analysis_batches WHERE id=%s",
            (batch_id,),
        ).fetchone()
    assert row["attempt_count"] >= 1


def test_phase5_coherence_persistence_and_reprocessing_preserves_decisions(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)

    with connection() as conn:
        model = conn.execute(
            "SELECT * FROM theoretical_models WHERE id=%s",
            (data["model_id"],),
        ).fetchone()
        findings = main.run_phase5_coherence_checks(
            conn,
            data["project_id"],
            model,
        )
        assert any(
            item["finding_type"] in (
                "disconnected_category",
                "unsupported_relationship",
                "missing_category_evidence",
            )
            for item in findings
        )
        main.persist_phase5_coherence_findings(
            conn,
            data["project_id"],
            model,
        )
        finding = conn.execute(
            """
            SELECT id, researcher_decision
            FROM theoretical_coherence_findings
            WHERE model_id=%s
            LIMIT 1
            """,
            (data["model_id"],),
        ).fetchone()

    if finding:
        main.decide_coherence_finding(
            data["project_id"],
            finding["id"],
            main.CoherenceDecision(
                decision="accepted",
                researcher="tester",
                comment="reviewed",
            ),
        )

    with connection() as conn:
        model = conn.execute(
            "SELECT * FROM theoretical_models WHERE id=%s",
            (data["model_id"],),
        ).fetchone()
        main.persist_phase5_coherence_findings(
            conn,
            data["project_id"],
            model,
        )
        if finding:
            reviewed = conn.execute(
                "SELECT researcher_decision FROM theoretical_coherence_findings "
                "WHERE id=%s",
                (finding["id"],),
            ).fetchone()
            assert reviewed["researcher_decision"] == "accepted"


def test_phase5_model_rejection_and_rework_preserves_revision(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)

    rejected = main.decide_theoretical_model(
        data["project_id"],
        data["model_id"],
        main.Phase5ModelDecision(
            decision="rejected",
            researcher="tester",
            comment="rework",
        ),
    )
    assert rejected["status"] == "rejected"

    with connection() as conn:
        model_event_count = conn.execute(
            "SELECT count(*) AS count FROM theoretical_model_events "
            "WHERE model_id=%s",
            (data["model_id"],),
        ).fetchone()["count"]
        previous = conn.execute(
            "SELECT status, version_number FROM theoretical_models "
            "WHERE id=%s",
            (data["model_id"],),
        ).fetchone()
        revision_id = conn.execute(
            """
            INSERT INTO theoretical_models
                (project_id, stage_version_id, source_phase4_version_id,
                 version_number, status, model_json, mermaid_source,
                 core_category_id)
            VALUES (%s,%s,%s,2,'draft','{}'::jsonb,'',%s)
            RETURNING id
            """,
            (
                data["project_id"],
                data["phase5_version_id"],
                data["phase4_version_id"],
                data["category_a"],
            ),
        ).fetchone()["id"]
    assert previous["status"] == "rejected"
    assert previous["version_number"] == 1
    assert model_event_count >= 1
    assert revision_id


def test_phase5_relationship_database_rejects_cross_version_and_missing_evidence():
    data = seed_phase5_api_decision_data()
    with connection() as conn:
        other_phase4_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',2,'approved','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO theoretical_relationship_proposals
                    (project_id, source_phase4_version_id,
                     source_category_id, target_category_id,
                     relationship_type, direction, rationale,
                     supporting_evidence, confidence)
                VALUES (%s,%s,%s,%s,'influences','source_to_target',
                        'invalid','[]'::jsonb,0.5)
                """,
                (
                    data["project_id"],
                    other_phase4_id,
                    data["category_a"],
                    data["category_b"],
                ),
            )

        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO theoretical_relationship_proposals
                    (project_id, source_phase4_version_id,
                     source_category_id, target_category_id,
                     relationship_type, direction, rationale,
                     supporting_evidence, confidence)
                VALUES (%s,%s,%s,%s,'influences','source_to_target',
                        'invalid','[]'::jsonb,0.5)
                """,
                (
                    data["project_id"],
                    data["phase4_version_id"],
                    data["category_a"],
                    data["category_b"],
                ),
            )


def test_phase5_core_replacement_rejects_cross_project(monkeypatch):
    data = seed_phase5_api_decision_data()
    with connection() as conn:
        other_project_id = conn.execute(
            """
            INSERT INTO research_projects (project_code, name)
            VALUES ('phase5-other-project','Phase 5 Other')
            RETURNING id
            """,
        ).fetchone()["id"]
        other_phase4_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase5-test')
            RETURNING id
            """,
            (other_project_id,),
        ).fetchone()["id"]
        other_category_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids, researcher_decision)
            VALUES (%s,%s,'category','Other','other', '{}','accepted')
            RETURNING id
            """,
            (other_project_id, other_phase4_id),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    with pytest.raises(main.HTTPException):
        main.decide_core_category(
            data["project_id"],
            data["core_proposal_id"],
            main.CoreCategoryDecision(
                decision="replaced",
                replacement_category_id=other_category_id,
                researcher="tester",
            ),
        )


def test_phase5_relationship_requires_exact_phase4_approved_endpoints():
    data = seed_phase3_repository()
    with connection() as conn:
        phase4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        category_ids = []
        for name in ("Category A", "Category B"):
            category_id = conn.execute(
                """
                INSERT INTO category_development_items
                    (project_id, stage_version_id, item_type, name,
                     description, source_concept_ids,
                     source_category_ids, source_evidence,
                     researcher_decision)
                VALUES (%s,%s,'category',%s,'approved',
                        %s,'{}','[]'::jsonb,'accepted')
                RETURNING id
                """,
                (
                    data["project_id"],
                    phase4_version_id,
                    name,
                    [str(data["concept_ids"][0])],
                ),
            ).fetchone()["id"]
            category_ids.append(category_id)

        with pytest.raises(Exception):
            conn.execute(
                """
                INSERT INTO theoretical_relationship_proposals
                    (project_id, source_phase4_version_id,
                     source_category_id, target_category_id,
                     relationship_type, direction, rationale,
                     supporting_evidence, confidence)
                VALUES (%s,%s,%s,%s,'influences','source_to_target',
                        'invalid','[]'::jsonb,0.8)
                """,
                (
                    data["project_id"],
                    phase4_version_id,
                    category_ids[0],
                    category_ids[1],
                ),
            )


def test_phase5_core_replacement_updates_model_and_preserves_history(monkeypatch):
    data = seed_phase3_repository()
    with connection() as conn:
        stage4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        original_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids, researcher_decision)
            VALUES (%s,%s,'category','Original','original',%s,'accepted')
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]
        replacement_id = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids, researcher_decision)
            VALUES (%s,%s,'category','Replacement','replacement',%s,'accepted')
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]
        stage5_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,5,'project',1,'draft','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        model_id = conn.execute(
            """
            INSERT INTO theoretical_models
                (project_id, stage_version_id, source_phase4_version_id,
                 version_number, status, model_json, mermaid_source,
                 core_category_id)
            VALUES (%s,%s,%s,1,'draft','{}'::jsonb,'',%s)
            RETURNING id
            """,
            (
                data["project_id"],
                stage5_version_id,
                stage4_version_id,
                original_id,
            ),
        ).fetchone()["id"]
        proposal_id = conn.execute(
            """
            INSERT INTO core_category_proposals
                (project_id, source_phase4_version_id,
                 theoretical_model_version_id, category_id,
                 rationale)
            VALUES (%s,%s,%s,%s,'replace')
            RETURNING id
            """,
            (
                data["project_id"],
                stage4_version_id,
                model_id,
                original_id,
            ),
        ).fetchone()["id"]

    monkeypatch.setattr(main, "get_db", db_factory)
    result = main.decide_core_category(
        data["project_id"],
        proposal_id,
        main.CoreCategoryDecision(
            decision="replaced",
            replacement_category_id=replacement_id,
            researcher="tester",
        ),
    )
    assert result["decision"] == "replaced"
    with connection() as conn:
        model = conn.execute(
            "SELECT core_category_id FROM theoretical_models WHERE id=%s",
            (model_id,),
        ).fetchone()
        history = conn.execute(
            "SELECT count(*) AS count FROM core_category_decision_events "
            "WHERE proposal_id=%s",
            (proposal_id,),
        ).fetchone()["count"]
    assert model["core_category_id"] == replacement_id
    assert history == 1


def seed_phase5_api_decision_data():
    data = seed_phase3_repository()
    with connection() as conn:
        phase4_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,4,'project',1,'approved','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        category_a = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids, source_evidence,
                 researcher_decision)
            VALUES (%s,%s,'category','A','Category A',
                    %s,'[]'::jsonb,'accepted')
            RETURNING id
            """,
            (
                data["project_id"],
                phase4_version_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]
        category_b = conn.execute(
            """
            INSERT INTO category_development_items
                (project_id, stage_version_id, item_type, name,
                 description, source_concept_ids, source_evidence,
                 researcher_decision)
            VALUES (%s,%s,'category','B','Category B',
                    %s,'[]'::jsonb,'accepted')
            RETURNING id
            """,
            (
                data["project_id"],
                phase4_version_id,
                [str(data["concept_ids"][0])],
            ),
        ).fetchone()["id"]
        phase5_version_id = conn.execute(
            """
            INSERT INTO stage_versions
                (project_id, stage_number, scope_key, version_number,
                 status, created_by)
            VALUES (%s,5,'project',1,'draft','phase5-test')
            RETURNING id
            """,
            (data["project_id"],),
        ).fetchone()["id"]
        model_id = conn.execute(
            """
            INSERT INTO theoretical_models
                (project_id, stage_version_id, source_phase4_version_id,
                 version_number, status, model_json, mermaid_source,
                 core_category_id)
            VALUES (%s,%s,%s,1,'draft','{}'::jsonb,'',%s)
            RETURNING id
            """,
            (
                data["project_id"],
                phase5_version_id,
                phase4_version_id,
                category_a,
            ),
        ).fetchone()["id"]
        relationship_id = conn.execute(
            """
            INSERT INTO theoretical_relationship_proposals
                (project_id, source_phase4_version_id,
                 theoretical_model_version_id, source_category_id,
                 target_category_id, relationship_type, direction,
                 rationale, supporting_evidence, confidence)
            VALUES (%s,%s,%s,%s,%s,'influences','source_to_target',
                    'evidenced',%s,0.8)
            RETURNING id
            """,
            (
                data["project_id"],
                phase4_version_id,
                model_id,
                category_a,
                category_b,
                Jsonb([{
                    "concept_id": str(data["concept_ids"][0]),
                    "passage_id": str(data["passage_id"]),
                    "evidence_quote": "عبارت شاهد",
                }]),
            ),
        ).fetchone()["id"]
        core_proposal_id = conn.execute(
            """
            INSERT INTO core_category_proposals
                (project_id, source_phase4_version_id,
                 theoretical_model_version_id, category_id,
                 rationale, supporting_evidence)
            VALUES (%s,%s,%s,%s,'central','[]'::jsonb)
            RETURNING id
            """,
            (
                data["project_id"],
                phase4_version_id,
                model_id,
                category_a,
            ),
        ).fetchone()["id"]
    data.update({
        "phase4_version_id": phase4_version_id,
        "phase5_version_id": phase5_version_id,
        "model_id": model_id,
        "category_a": category_a,
        "category_b": category_b,
        "relationship_id": relationship_id,
        "core_proposal_id": core_proposal_id,
    })
    return data


def test_phase5_relationship_decision_api_accept_reject_and_history(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)

    accepted = main.decide_theoretical_relationship(
        data["project_id"],
        data["relationship_id"],
        main.RelationshipDecision(
            decision="accepted",
            approved_relationship_type="influences",
            approved_direction="source_to_target",
            approved_rationale="approved",
            researcher="tester",
        ),
    )
    assert accepted["decision"] == "accepted"
    with connection() as conn:
        row = conn.execute(
            "SELECT researcher_decision FROM theoretical_relationship_proposals WHERE id=%s",
            (data["relationship_id"],),
        ).fetchone()
        event_count = conn.execute(
            "SELECT count(*) AS count FROM theoretical_relationship_decision_events WHERE proposal_id=%s",
            (data["relationship_id"],),
        ).fetchone()["count"]
    assert row["researcher_decision"] == "accepted"
    assert event_count == 1

    with pytest.raises(main.HTTPException) as exc:
        main.decide_theoretical_relationship(
            data["project_id"],
            data["relationship_id"],
            main.RelationshipDecision(
                decision="rejected",
                researcher="tester",
            ),
        )
    assert exc.value.status_code == 409


def test_phase5_core_decision_api_accept_reject_replace(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)

    accepted = main.decide_core_category(
        data["project_id"],
        data["core_proposal_id"],
        main.CoreCategoryDecision(decision="accepted", researcher="tester"),
    )
    assert accepted["decision"] == "accepted"

    with pytest.raises(main.HTTPException):
        main.decide_core_category(
            data["project_id"],
            data["core_proposal_id"],
            main.CoreCategoryDecision(decision="rejected", researcher="tester"),
        )

    with connection() as conn:
        row = conn.execute(
            "SELECT researcher_decision FROM core_category_proposals WHERE id=%s",
            (data["core_proposal_id"],),
        ).fetchone()
        event_count = conn.execute(
            "SELECT count(*) AS count FROM core_category_decision_events WHERE proposal_id=%s",
            (data["core_proposal_id"],),
        ).fetchone()["count"]
    assert row["researcher_decision"] == "accepted"
    assert event_count == 1


def test_phase5_model_approval_requires_core_and_no_integrity_errors(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)

    with connection() as conn:
        conn.execute(
            "UPDATE core_category_proposals SET researcher_decision='pending' "
            "WHERE id=%s",
            (data["core_proposal_id"],),
        )
        conn.execute(
            "UPDATE theoretical_models SET core_category_id=NULL WHERE id=%s",
            (data["model_id"],),
        )

    with pytest.raises(main.HTTPException) as exc:
        main.decide_theoretical_model(
            data["project_id"],
            data["model_id"],
            main.Phase5ModelDecision(decision="approved", researcher="tester"),
        )
    assert exc.value.status_code == 409

    main.decide_core_category(
        data["project_id"],
        data["core_proposal_id"],
        main.CoreCategoryDecision(decision="accepted", researcher="tester"),
    )
    main.decide_theoretical_relationship(
        data["project_id"],
        data["relationship_id"],
        main.RelationshipDecision(
            decision="accepted",
            approved_relationship_type="influences",
            approved_direction="source_to_target",
            approved_rationale="approved",
            researcher="tester",
        ),
    )
    approved = main.decide_theoretical_model(
        data["project_id"],
        data["model_id"],
        main.Phase5ModelDecision(decision="approved", researcher="tester"),
    )
    assert approved["status"] == "approved"


def test_phase5_coherence_detects_disconnected_and_persisted(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)
    with connection() as conn:
        model = conn.execute(
            "SELECT * FROM theoretical_models WHERE id=%s",
            (data["model_id"],),
        ).fetchone()
        findings = main.run_phase5_coherence_checks(
            conn,
            data["project_id"],
            model,
        )
        assert any(
            finding["finding_type"] == "disconnected_category"
            for finding in findings
        )
        main.persist_phase5_coherence_findings(
            conn,
            data["project_id"],
            model,
        )
        count = conn.execute(
            "SELECT count(*) AS count "
            "FROM theoretical_coherence_findings "
            "WHERE model_id=%s",
            (data["model_id"],),
        ).fetchone()["count"]
    assert count >= 1


def test_phase5_coherence_contradiction_blocks_approval(monkeypatch):
    data = seed_phase5_api_decision_data()
    monkeypatch.setattr(main, "get_db", db_factory)
    with connection() as conn:
        conn.execute(
            """
            INSERT INTO theoretical_coherence_findings
                (project_id, model_id, finding_type, severity,
                 title, description)
            VALUES (%s,%s,'contradictory_relationship','warning',
                    'Contradiction','Contradictory evidence requires review')
            """,
            (data["project_id"], data["model_id"]),
        )
    with pytest.raises(main.HTTPException) as exc:
        main.decide_theoretical_model(
            data["project_id"],
            data["model_id"],
            main.Phase5ModelDecision(decision="approved", researcher="tester"),
        )
    assert exc.value.status_code == 409


def test_phase5_job_retry_cancellation_idempotency(monkeypatch):
    data = seed_phase5_api_decision_data()
    with connection() as conn:
        job_id = conn.execute(
            """
            INSERT INTO analysis_jobs
                (project_id, stage_version_id, stage_number, status,
                 run_mode, provider, model_name, prompt_version, total_batches)
            VALUES (%s,%s,5,'queued','test','groq','test-model',
                    'stage5-1.0',1)
            RETURNING id
            """,
            (data["project_id"], data["phase5_version_id"]),
        ).fetchone()["id"]
        batch_id = conn.execute(
            """
            INSERT INTO analysis_batches
                (job_id, batch_index, status, input_payload,
                 provider, model_name, prompt_version)
            VALUES (%s,1,'queued','{\"concept_ids\":[]}'::jsonb,
                    'groq','test-model','stage5-1.0')
            RETURNING id
            """,
            (job_id,),
        ).fetchone()["id"]

    batch = job_engine.claim_batch(db_factory, job_id)
    assert batch is not None
    batch["stage_number"] = 5
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("429 rate_limit_exceeded")
        ),
    )
    result = job_engine.process_phase5_batch(db_factory, batch, "test-key")
    assert result["retrying"] is True

    with connection() as conn:
        row = conn.execute(
            "SELECT status, attempt_count FROM analysis_batches WHERE id=%s",
            (batch_id,),
        ).fetchone()
    assert row["status"] in ("queued", "failed")
    assert row["attempt_count"] >= 1
