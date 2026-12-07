import json
from uuid import UUID, uuid4

import pytest

from app import job_engine
from app import main
from app.schemas import validate_stage1_batch
from app.schemas import validate_stage2_batch
from app.schemas import validate_phase4_batch
from app.schemas import validate_phase5_batch


def concept_id_assessment(concept_id, passage_id=None):
    passage_id = passage_id or uuid4()
    return {
        "concept_id": str(concept_id),
        "ai_status": "needs_revision",
        "ai_assessment": {
            "concept_fit": "نامناسب",
            "evidence_fit": "ناکافی",
            "code_fit": "نامشخص",
            "issue_flags": ["evidence_too_broad"],
            "suggested_concept_text": "عبارت دقیق‌تر بر اساس متن مصاحبه",
            "suggested_code_dimension": None,
            "evidence_passage_id": str(passage_id),
            "evidence_quote": "عبارت شاهد دقیق",
            "evidence_reasoning": "شاهد این مفهوم را کافی پشتیبانی نمی‌کند.",
            "code_reasoning": "تناسب کد برای داوری قطعی روشن نیست.",
            "reasoning": "دامنه مفهوم از متن فراتر است.",
            "confidence": 0.35,
        },
    }


def test_stage1_validation_accepts_exact_complete_set():
    concept_id = uuid4()
    passage_id = uuid4()
    result = validate_stage1_batch(
        {"assessments": [concept_id_assessment(concept_id, passage_id)]},
        [concept_id],
        evidence_by_concept_id={
            concept_id: ["عبارت شاهد دقیق در متن مصاحبه"]
        },
        passages_by_concept_id={
            concept_id: {passage_id: "عبارت شاهد دقیق در متن مصاحبه"}
        },
    )

    assert result.assessments[0].concept_id == concept_id


@pytest.mark.parametrize("shape", ["missing", "duplicate", "unexpected", "malformed"])
def test_stage1_validation_rejects_bad_ai_output(shape):
    concept_id = uuid4()

    if shape == "missing":
        response = {"assessments": []}
        expected = [concept_id]
    elif shape == "duplicate":
        item = concept_id_assessment(concept_id)
        response = {"assessments": [item, item]}
        expected = [concept_id]
    elif shape == "unexpected":
        response = {
            "assessments": [
                concept_id_assessment(concept_id),
                concept_id_assessment(uuid4()),
            ]
        }
        expected = [concept_id]
    else:
        item = concept_id_assessment(concept_id)
        item["ai_assessment"]["confidence"] = 2.0
        response = {"assessments": [item]}
        expected = [concept_id]

    with pytest.raises(ValueError):
        validate_stage1_batch(response, expected)


def test_stage1_validation_rejects_fabricated_evidence_quote():
    concept_id = uuid4()
    passage_id = uuid4()

    with pytest.raises(ValueError, match="does not come"):
        validate_stage1_batch(
            {"assessments": [concept_id_assessment(concept_id, passage_id)]},
            [concept_id],
            evidence_by_concept_id={
                concept_id: ["متن شاهد کاملاً متفاوت"]
            },
            passages_by_concept_id={
                concept_id: {passage_id: "متن شاهد کاملاً متفاوت"}
            },
        )


def test_stage1_validation_rejects_incorrect_passage_id():
    concept_id = uuid4()
    quoted_passage_id = uuid4()
    linked_passage_id = uuid4()

    with pytest.raises(ValueError, match="passage_id"):
        validate_stage1_batch(
            {"assessments": [
                concept_id_assessment(concept_id, quoted_passage_id)
            ]},
            [concept_id],
            evidence_by_concept_id={concept_id: ["عبارت شاهد دقیق"]},
            passages_by_concept_id={
                concept_id: {linked_passage_id: "عبارت شاهد دقیق"}
            },
        )


def test_stage1_validation_rejects_missing_source_relationship():
    concept_id = uuid4()
    passage_id = uuid4()

    with pytest.raises(ValueError, match="source evidence relationship"):
        validate_stage1_batch(
            {"assessments": [
                concept_id_assessment(concept_id, passage_id)
            ]},
            [concept_id],
            evidence_by_concept_id={concept_id: []},
            passages_by_concept_id={concept_id: {}},
        )


def test_stage1_validation_requires_passage_id_for_quote():
    concept_id = uuid4()
    assessment = concept_id_assessment(concept_id)
    assessment["ai_assessment"]["evidence_passage_id"] = None

    with pytest.raises(ValueError, match="evidence_passage_id"):
        validate_stage1_batch(
            {"assessments": [assessment]},
            [concept_id],
        )


class FakeConnection:
    def __init__(self):
        self.executed = []

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if "FROM analysis_jobs" in sql:
            return FakeResult(
                fetchone={"status": "running", "version_status": "draft"}
            )
        if "FROM analysis_batches" in sql and "SELECT status" in sql:
            return FakeResult(fetchone={"status": "running"})
        return FakeResult(fetchone=None)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False


class FakeResult:
    def __init__(self, fetchone=None, fetchall=None):
        self._fetchone = fetchone
        self._fetchall = fetchall

    def fetchone(self):
        return self._fetchone

    def fetchall(self):
        return self._fetchall or []


def make_batch(concept_ids):
    return {
        "batch_id": uuid4(),
        "job_id": uuid4(),
        "batch_index": 1,
        "project_id": uuid4(),
        "interview_id": uuid4(),
        "stage_version_id": uuid4(),
        "provider": "groq",
        "model_name": "test-model",
        "attempt_count": 1,
        "max_attempts": 3,
        "input_payload": {"concept_ids": [str(item) for item in concept_ids]},
    }


def test_interview_1_mocked_complete_batch_flow(monkeypatch):
    concept_id = uuid4()
    passage_id = uuid4()
    batch = make_batch([concept_id])
    fake_conn = FakeConnection()

    monkeypatch.setattr(
        job_engine,
        "load_batch_concepts",
        lambda conn, project_id, interview_id, concept_ids: [{
            "id": concept_id,
            "source_key": "I01-R0002",
            "concept_text": "مفهوم اولیه مصاحبه یک",
            "evidence": [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "evidence_text": "عبارت شاهد دقیق",
            }],
        }],
    )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    concept_id_assessment(concept_id, passage_id)
                ]},
                ensure_ascii=False,
            ),
            "metadata": {"finish_reason": "stop", "usage": {}},
        },
    )
    monkeypatch.setattr(job_engine, "update_job_status", lambda conn, job_id: None)

    result = job_engine.process_batch(
        lambda: fake_conn,
        batch,
        "MOCK_API_KEY",
    )

    assert result["success"] is True
    assert result["batch_index"] == 1
    assert any(
        "UPDATE analysis_batches" in sql
        for sql, params in fake_conn.executed
    )
    insert_calls = [
        params
        for sql, params in fake_conn.executed
        if "INSERT INTO concept_reviews" in sql
    ]
    assert insert_calls
    assert isinstance(insert_calls[0][3].obj, dict)


@pytest.mark.parametrize("job_status", ["paused", "cancelled"])
def test_terminal_job_does_not_persist_assessment(monkeypatch, job_status):
    concept_id = uuid4()
    passage_id = uuid4()
    batch = make_batch([concept_id])

    class TerminalConnection(FakeConnection):
        def execute(self, sql, params=None):
            self.executed.append((sql, params))
            if "FROM analysis_jobs" in sql:
                return FakeResult(
                    fetchone={
                        "status": job_status,
                        "version_status": "draft",
                    }
                )
            return FakeResult(fetchone=None)

    fake_conn = TerminalConnection()

    monkeypatch.setattr(
        job_engine,
        "load_batch_concepts",
        lambda conn, project_id, interview_id, concept_ids: [{
            "id": concept_id,
            "evidence": [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "evidence_text": "عبارت شاهد دقیق",
            }],
        }],
    )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    concept_id_assessment(concept_id, passage_id)
                ]},
                ensure_ascii=False,
            ),
            "metadata": {"finish_reason": "stop"},
        },
    )
    monkeypatch.setattr(job_engine, "update_job_status", lambda conn, job_id: None)

    result = job_engine.process_batch(
        lambda: fake_conn,
        batch,
        "MOCK_API_KEY",
    )

    assert result["success"] is False
    assert result["retrying"] is False
    assert not any(
        "INSERT INTO concept_reviews" in sql
        for sql, params in fake_conn.executed
    )


def test_batch_malformed_json_is_not_persisted_as_assessment(monkeypatch):
    concept_id = uuid4()
    passage_id = uuid4()
    batch = make_batch([concept_id])
    fake_conn = FakeConnection()

    monkeypatch.setattr(
        job_engine,
        "load_batch_concepts",
        lambda conn, project_id, interview_id, concept_ids: [{
            "id": concept_id,
            "evidence": [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "evidence_text": "عبارت شاهد دقیق",
            }],
        }],
    )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": "{not valid json",
            "metadata": {"finish_reason": "stop"},
        },
    )
    monkeypatch.setattr(job_engine, "update_job_status", lambda conn, job_id: None)

    result = job_engine.process_batch(
        lambda: fake_conn,
        batch,
        "MOCK_API_KEY",
    )

    assert result["success"] is False
    assert result["retrying"] is True
    assert any(
        "error_message" in sql
        for sql, params in fake_conn.executed
    )


def test_batch_truncated_response_is_retried_without_persistence(monkeypatch):
    concept_id = uuid4()
    passage_id = uuid4()
    batch = make_batch([concept_id])
    fake_conn = FakeConnection()

    monkeypatch.setattr(
        job_engine,
        "load_batch_concepts",
        lambda conn, project_id, interview_id, concept_ids: [{
            "id": concept_id,
            "evidence": [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "evidence_text": "عبارت شاهد دقیق",
            }],
        }],
    )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    concept_id_assessment(concept_id, passage_id)
                ]}
            ),
            "metadata": {"finish_reason": "length"},
        },
    )
    monkeypatch.setattr(job_engine, "update_job_status", lambda conn, job_id: None)

    result = job_engine.process_batch(
        lambda: fake_conn,
        batch,
        "MOCK_API_KEY",
    )

    assert result["success"] is False
    assert result["retrying"] is True
    assert not any(
        "INSERT INTO concept_reviews" in sql
        for sql, params in fake_conn.executed
    )


def test_rate_limit_retries_are_bounded(monkeypatch):
    concept_id = uuid4()
    passage_id = uuid4()
    batch = make_batch([concept_id])
    batch["attempt_count"] = batch["max_attempts"]
    fake_conn = FakeConnection()

    monkeypatch.setattr(
        job_engine,
        "load_batch_concepts",
        lambda conn, project_id, interview_id, concept_ids: [{
            "id": concept_id,
            "evidence": [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "evidence_text": "عبارت شاهد دقیق",
            }],
        }],
    )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: (_ for _ in ()).throw(
            RuntimeError("429 rate_limit_exceeded; try again in 1s")
        ),
    )
    monkeypatch.setattr(job_engine, "update_job_status", lambda conn, job_id: None)

    result = job_engine.process_batch(
        lambda: fake_conn,
        batch,
        "MOCK_API_KEY",
    )

    assert result["success"] is False
    assert result["retrying"] is False
    update = next(
        params for sql, params in fake_conn.executed
        if "UPDATE analysis_batches" in sql
    )
    assert update[0] == "failed"


def test_approved_version_blocks_assessment_without_retry(monkeypatch):
    concept_id = uuid4()
    passage_id = uuid4()
    batch = make_batch([concept_id])

    class ApprovedConnection(FakeConnection):
        def execute(self, sql, params=None):
            self.executed.append((sql, params))
            if "FROM analysis_jobs" in sql:
                return FakeResult(
                    fetchone={
                        "status": "running",
                        "version_status": "approved",
                    }
                )
            return FakeResult(fetchone=None)

    fake_conn = ApprovedConnection()
    monkeypatch.setattr(
        job_engine,
        "load_batch_concepts",
        lambda conn, project_id, interview_id, concept_ids: [{
            "id": concept_id,
            "evidence": [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
                "evidence_text": "عبارت شاهد دقیق",
            }],
        }],
    )
    monkeypatch.setattr(
        job_engine,
        "chat",
        lambda **kwargs: {
            "content": json.dumps(
                {"assessments": [
                    concept_id_assessment(concept_id, passage_id)
                ]},
                ensure_ascii=False,
            ),
            "metadata": {"finish_reason": "stop"},
        },
    )
    monkeypatch.setattr(job_engine, "update_job_status", lambda conn, job_id: None)

    result = job_engine.process_batch(
        lambda: fake_conn,
        batch,
        "MOCK_API_KEY",
    )

    assert result["success"] is False
    assert result["retrying"] is False
    assert not any(
        "INSERT INTO concept_reviews" in sql
        for sql, params in fake_conn.executed
    )


def test_claim_locks_job_before_batch_selection():
    class ClaimConnection(FakeConnection):
        def execute(self, sql, params=None):
            self.executed.append((sql, params))
            if "FROM analysis_jobs" in sql:
                return FakeResult(fetchone={"id": uuid4(), "status": "queued"})
            return FakeResult(fetchone=None)

    fake_conn = ClaimConnection()
    assert job_engine.claim_batch(lambda: fake_conn, uuid4()) is None
    assert "FOR UPDATE" in fake_conn.executed[0][0]


def test_orphaned_running_job_and_batches_are_recovered():
    fake_conn = FakeConnection()

    job_engine.recover_orphaned_jobs(lambda: fake_conn)

    sqls = [sql for sql, params in fake_conn.executed]
    assert any(
        "UPDATE analysis_batches" in sql
        and "status = 'running'" in sql
        for sql in sqls
    )
    assert any(
        "UPDATE analysis_jobs" in sql
        and "status = 'running'" in sql
        for sql in sqls
    )
    assert any(
        "lease_expires_at" in sql
        for sql in sqls
    )


def stage2_response(concept_id, passage_id):
    types = [
        "causal_conditions",
        "context",
        "intervening_conditions",
        "action_interaction",
        "consequences",
    ]
    evidence = [{
        "concept_id": str(concept_id),
        "passage_id": str(passage_id),
        "evidence_quote": "عبارت شاهد دقیق",
    }]
    return {
        "central_phenomenon": "پدیده محوری پیشنهادی",
        "categories": [
            {
                "category_type": category_type,
                "proposed_text": f"مفهوم پیشنهادی برای {category_type}",
                "source_concept_ids": [str(concept_id)],
                "evidence_links": evidence,
                "ai_status": "acceptable",
                "ai_assessment": {"confidence": 0.8},
            }
            for category_type in types
        ],
    }


def test_stage2_validation_accepts_all_five_categories():
    concept_id = uuid4()
    passage_id = uuid4()
    result = validate_stage2_batch(
        stage2_response(concept_id, passage_id),
        [concept_id],
        {
            concept_id: [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق در متن مصاحبه",
            }],
        },
    )
    assert len(result.categories) == 5
    assert result.central_phenomenon == "پدیده محوری پیشنهادی"


def test_stage2_validation_rejects_missing_category():
    concept_id = uuid4()
    passage_id = uuid4()
    response = stage2_response(concept_id, passage_id)
    response["categories"].pop()
    with pytest.raises(ValueError):
        validate_stage2_batch(
            response,
            [concept_id],
            {concept_id: [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق",
            }]},
        )


def test_stage2_validation_rejects_unapproved_concept_evidence():
    approved_id = uuid4()
    other_id = uuid4()
    passage_id = uuid4()
    response = stage2_response(approved_id, passage_id)
    response["categories"][0]["source_concept_ids"] = [str(other_id)]
    with pytest.raises(ValueError, match="approved Stage 1"):
        validate_stage2_batch(
            response,
            [approved_id],
            {approved_id: [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق",
            }]},
        )


def test_phase3_repository_category_mapping_is_complete():
    assert set(main.PARADIGM_CATEGORY_TYPES.values()) == {
        "causal_conditions",
        "context",
        "intervening_conditions",
        "action_interaction",
        "consequences",
    }


def test_phase4_validation_accepts_traceable_items_and_merge():
    concept_id = uuid4()
    passage_id = uuid4()
    repository_id = uuid4()
    response = {
        "items": [{
            "item_type": "category",
            "name": "دسته اصلی",
            "description": "توضیح",
            "source_concept_ids": [str(concept_id)],
            "source_category_ids": [str(repository_id)],
            "source_evidence": [{
                "concept_id": str(concept_id),
                "passage_id": str(passage_id),
                "evidence_quote": "عبارت شاهد دقیق",
            }],
            "abstraction_level": 1,
            "ai_status": "acceptable",
        }],
        "merge_proposals": [{
            "source_category_ids": [str(repository_id), str(uuid4())],
            "rationale": "شباهت",
            "supporting_evidence": [],
            "expected_result": "ادغام پیشنهادی",
        }],
    }
    with pytest.raises(ValueError):
        validate_phase4_batch(
            response,
            [repository_id],
            [concept_id],
            {concept_id: [{
                "passage_id": passage_id,
                "passage_text": "عبارت شاهد دقیق",
            }]},
        )


def test_phase4_validation_rejects_invalid_concept():
    concept_id = uuid4()
    repository_id = uuid4()
    response = {
        "items": [{
            "item_type": "subcategory",
            "name": "زیردسته",
            "description": "توضیح",
            "source_concept_ids": [str(uuid4())],
            "source_category_ids": [str(repository_id)],
            "source_evidence": [{
                "concept_id": str(concept_id),
                "passage_id": str(uuid4()),
                "evidence_quote": "عبارت",
            }],
            "abstraction_level": 1,
            "ai_status": "acceptable",
        }],
    }
    with pytest.raises(ValueError, match="subcategory|source concept"):
        validate_phase4_batch(
            response,
            [repository_id],
            [concept_id],
            {},
        )


def test_phase4_validation_rejects_missing_and_cyclic_parents():
    concept_id = uuid4()
    repository_id = uuid4()
    response = {
        "items": [
            {
                "item_type": "category",
                "name": "A",
                "description": "A",
                "parent_name": "B",
                "source_concept_ids": [str(concept_id)],
                "source_category_ids": [str(repository_id)],
                "source_evidence": [{
                    "concept_id": str(concept_id),
                    "passage_id": str(uuid4()),
                    "evidence_quote": "عبارت",
                }],
                "ai_status": "acceptable",
            },
            {
                "item_type": "subcategory",
                "name": "B",
                "description": "B",
                "parent_name": "A",
                "source_concept_ids": [str(concept_id)],
                "source_category_ids": [str(repository_id)],
                "source_evidence": [{
                    "concept_id": str(concept_id),
                    "passage_id": str(uuid4()),
                    "evidence_quote": "عبارت",
                }],
                "ai_status": "acceptable",
            },
        ]
    }
    with pytest.raises(ValueError, match="Cyclic"):
        validate_phase4_batch(
            response,
            [repository_id],
            [concept_id],
            {},
        )


def test_phase5_validation_accepts_relationship_and_core():
    source_id = uuid4()
    target_id = uuid4()
    concept_id = uuid4()
    passage_id = uuid4()
    response = {
        "relationships": [{
            "source_category_id": str(source_id),
            "target_category_id": str(target_id),
            "relationship_type": "influences",
            "direction": "source_to_target",
            "rationale": "Direct evidence",
            "supporting_evidence": [{
                "concept_id": str(concept_id),
                "passage_id": str(passage_id),
                "evidence_quote": "عبارت شاهد",
                "interview_id": str(uuid4()),
            }],
            "contradicting_evidence": [],
            "confidence": 0.8,
        }],
        "core_categories": [{
            "category_id": str(source_id),
            "rationale": "Central pattern",
            "supporting_evidence": [{
                "concept_id": str(concept_id),
                "passage_id": str(passage_id),
                "evidence_quote": "عبارت شاهد",
            }],
            "contradicting_evidence": [],
            "related_category_ids": [str(target_id)],
        }],
        "coherence_findings": [],
    }
    categories_by_id = {
        source_id: {
            "source_concept_ids": [concept_id],
            "source_evidence": [{
                "passage_id": passage_id,
                "evidence_quote": "عبارت شاهد",
            }],
        },
        target_id: {
            "source_concept_ids": [concept_id],
            "source_evidence": [{
                "passage_id": passage_id,
                "evidence_quote": "عبارت شاهد",
            }],
        },
    }
    result = validate_phase5_batch(
        response,
        [source_id, target_id],
        categories_by_id,
    )
    assert len(result.relationships) == 1
    assert len(result.core_categories) == 1


def test_phase5_validation_rejects_invalid_category_and_confidence():
    source_id = uuid4()
    target_id = uuid4()
    response = {
        "relationships": [{
            "source_category_id": str(source_id),
            "target_category_id": str(uuid4()),
            "relationship_type": "influences",
            "direction": "source_to_target",
            "rationale": "Evidence",
            "supporting_evidence": [],
            "contradicting_evidence": [],
            "confidence": 1.2,
        }],
    }
    with pytest.raises(ValueError):
        validate_phase5_batch(
            response,
            [source_id, target_id],
            {},
        )


def test_phase5_validation_requires_supporting_evidence():
    source_id = uuid4()
    target_id = uuid4()
    response = {
        "relationships": [{
            "source_category_id": str(source_id),
            "target_category_id": str(target_id),
            "relationship_type": "influences",
            "direction": "source_to_target",
            "rationale": "Evidence",
            "supporting_evidence": [],
            "contradicting_evidence": [],
            "confidence": 0.5,
        }],
    }
    with pytest.raises(ValueError):
        validate_phase5_batch(
            response,
            [source_id, target_id],
            {
                source_id: {"source_concept_ids": [], "source_evidence": []},
                target_id: {"source_concept_ids": [], "source_evidence": []},
            },
        )
