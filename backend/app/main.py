import asyncio
import json
import logging
import os
import tempfile
from datetime import datetime, timezone
import re
import unicodedata
from uuid import UUID
from pathlib import Path
from typing import Any, Literal
from hashlib import sha256
from zipfile import BadZipFile
from xml.etree.ElementTree import ParseError

from fastapi import FastAPI, HTTPException, BackgroundTasks, File, UploadFile
from pydantic import BaseModel, Field, SecretStr
from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg.errors import UniqueViolation
from cryptography.fernet import Fernet, InvalidToken
try:
    from dry_run_import import extract_file
except ModuleNotFoundError:
    from backend.dry_run_import import extract_file
from .ai_service import PROVIDERS, ProviderError, chat
from .job_engine import (
    load_stage2_concepts,
    run_job,
    recover_orphaned_jobs,
)
from .schemas import (
    Stage1ConceptAssessment,
    canonical_paradigm_category,
    original_paradigm_category,
    validate_stage1_batch,
)
from .stage1_output import normalize_output, parse_output
from .stage1_review import (
    PROMPT_VERSION,
    build_stage1_review_data,
    package_review_data,
)
from .paradigm import PARADIGM_POSITIONS


logger = logging.getLogger(__name__)

app = FastAPI(
    title="HOOSHYAR API",
    version="2.0.0",
    description="Multi-Project Grounded Theory Research Platform"
)


@app.on_event("startup")
async def recover_interrupted_analysis_jobs():
    recovered_job_ids = recover_orphaned_jobs(get_db)
    for job_id in recovered_job_ids:
        asyncio.create_task(
            asyncio.to_thread(run_job, get_db, job_id)
        )


# -------------------------
# Database connection
# -------------------------


class ConceptAssessmentItem(BaseModel):
    concept_id: UUID
    ai_assessment: Stage1ConceptAssessment
    ai_status: str = "uncertain"


class ConceptAssessmentBulk(BaseModel):
    assessments: list[ConceptAssessmentItem]
    actor: str = "ai"


class ConceptReviewDecision(BaseModel):
    dimension: Literal["formulation", "paradigm"] | None = None
    decision: Literal[
        "confirmed",
        "edited",
        "accepted_original",
        "accepted_ai_suggestion",
        "modified",
        "needs_discussion",
        "rejected",
        "approved_original",
        "accepted_suggestion",
        "rejected_suggestion",
        "researcher_review_required",
    ]
    approved_concept_text: str | None = None
    approved_paradigm_category: str | None = None
    approved_code_id: UUID | None = None
    comment: str | None = None
    researcher: str = "researcher"


def get_db():
    return connect(
        host=os.getenv("DB_HOST", "postgres"),
        port=int(os.getenv("DB_PORT", "5432")),
        dbname=os.getenv("DB_NAME", "hooshyar_app"),
        user=os.getenv("DB_USER", "hooshyar_app"),
        password=os.environ["DB_PASSWORD"],
        row_factory=dict_row
    )


def review_has_valid_evidence(conn, project_id, review) -> bool:
    if (
        review["evidence_assessment"] != "sufficient"
        or not review["evidence_passage_id"]
        or not review["evidence_quote"]
    ):
        return False
    source = conn.execute(
        """
        SELECT sp.passage_text
        FROM concept_evidence_links cel
        JOIN source_passages sp
          ON sp.id=cel.passage_id
         AND sp.project_id=cel.project_id
        WHERE cel.project_id=%s
          AND cel.concept_id=%s
          AND cel.passage_id=%s
        """,
        (project_id, review["concept_id"], review["evidence_passage_id"]),
    ).fetchone()
    return bool(source and review["evidence_quote"] in source["passage_text"])


# -------------------------
# Request models
# -------------------------

class ProjectCreate(BaseModel):
    project_code: str
    name: str
    description: str | None = None


class VersionCreate(BaseModel):
    scope_key: str = "project"
    input_version_ids: list[UUID] = Field(default_factory=list)
    output_data: dict[str, Any] = Field(default_factory=dict)
    created_by: str = "researcher"
    execution_mode: Literal["manual", "ai"] | None = None


class ApprovalPayload(BaseModel):
    researcher: str = "researcher"
    comment: str | None = None


class AISettingsPayload(BaseModel):
    provider: str
    model: str
    api_key: SecretStr | None = None


class AISettingsTestPayload(BaseModel):
    provider: str | None = None
    model: str | None = None
    api_key: SecretStr | None = None


class Stage1JobCreate(BaseModel):
    stage_version_id: UUID
    interview_id: UUID
    batch_size: int = Field(default=10, ge=1, le=20)
    actor: str = "researcher"
    approved_code_ids: list[UUID] = Field(default_factory=list)


class Stage1ManualPaste(BaseModel):
    interview_id: UUID
    bundle_id: UUID | None = None
    bundle_index: int | None = None
    attempt_no: int = Field(default=1, ge=1, le=2)
    prompt_version: str = "stage1/v2"
    raw_text: str
    replacement_confirmed: bool = False


class Stage1ResultDecision(BaseModel):
    decision: Literal["accepted_ai", "kept_original", "modified", "rejected"]
    final_concept_text: str | None = None
    final_paradigm_category: str | None = None
    researcher: str = "researcher"
    comment: str | None = None
    if_version: UUID | None = None


class Stage1UnlockRequest(BaseModel):
    reason: str = ""
    researcher: str = "researcher"


class Stage1PasteConfirm(BaseModel):
    replacement_confirmed: bool = False
    actor: str = "researcher"


class AxialProposalDecision(BaseModel):
    decision: Literal["accepted", "modified", "needs_discussion", "rejected"]
    approved_central_phenomenon: str | None = None
    comment: str | None = None
    researcher: str = "researcher"


class AxialCategoryDecision(BaseModel):
    decision: Literal["accepted", "modified", "needs_discussion", "rejected"]
    approved_text: str | None = None
    comment: str | None = None
    researcher: str = "researcher"


class AxialParadigmDecision(BaseModel):
    decision: Literal["accepted", "modified", "needs_discussion", "rejected"]
    approved_category_type: Literal[
        "causal_conditions",
        "context",
        "intervening_conditions",
        "action_interaction",
        "consequences",
    ] | None = None
    comment: str | None = None
    researcher: str = "researcher"


class AxialUnassignedDecision(BaseModel):
    decision: Literal["accepted", "needs_discussion", "rejected"]
    comment: str | None = None
    researcher: str = "researcher"


class CategoryDecision(BaseModel):
    decision: Literal["accepted", "modified", "needs_discussion", "rejected"]
    approved_name: str | None = None
    approved_description: str | None = None
    comment: str | None = None
    researcher: str = "researcher"


class MergeDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = None
    researcher: str = "researcher"


class RelationshipDecision(BaseModel):
    decision: Literal["accepted", "modified", "rejected", "needs_discussion"]
    approved_relationship_type: str | None = None
    approved_direction: str | None = None
    approved_rationale: str | None = None
    comment: str | None = None
    researcher: str = "researcher"


class CoreCategoryDecision(BaseModel):
    decision: Literal["accepted", "rejected", "replaced", "needs_discussion"]
    replacement_category_id: UUID | None = None
    comment: str | None = None
    researcher: str = "researcher"


class CoherenceDecision(BaseModel):
    decision: Literal["accepted", "rejected", "needs_discussion"]
    comment: str | None = None
    researcher: str = "researcher"


class ModelCreate(BaseModel):
    source_phase4_version_id: UUID
    core_category_id: UUID | None = None
    created_by: str = "researcher"


class Phase5ModelDecision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str | None = None
    researcher: str = "researcher"


# -------------------------
# Shared helpers
# -------------------------

def require_project(conn, project_id: UUID, active=False):
    project = conn.execute(
        "SELECT * FROM research_projects WHERE id = %s",
        (project_id,)
    ).fetchone()

    if not project:
        raise HTTPException(404, "Research project not found")

    if active and project["status"] != "active":
        raise HTTPException(409, "This project is archived")

    return project


def validate_stage(stage_number: int):
    if stage_number not in range(1, 6):
        raise HTTPException(400, "Invalid stage number")


def validate_scope(conn, project_id, stage_number, scope_key):
    if stage_number in (1, 2):
        if not scope_key.startswith("interview:"):
            raise HTTPException(
                400, "Stages 1 and 2 require scope_key=interview:<UUID>"
            )
        try:
            interview_id = UUID(scope_key.split(":", 1)[1])
        except ValueError:
            raise HTTPException(400, "Invalid interview scope UUID")

        canonical_scope = f"interview:{interview_id}"
        if scope_key != canonical_scope:
            raise HTTPException(400, "Interview scope UUID must be canonical")

        exists = conn.execute(
            "SELECT 1 FROM interviews WHERE id=%s AND project_id=%s",
            (interview_id, project_id)
        ).fetchone()
        if not exists:
            raise HTTPException(404, "Interview not found in this project")
    elif scope_key != "project":
        raise HTTPException(400, "Stages 3 to 5 require scope_key=project")


def expected_input_versions(conn, project_id, stage_number, scope_key):
    if stage_number == 1:
        return []

    if stage_number == 2:
        row = conn.execute(
            """
            SELECT id FROM stage_versions
            WHERE project_id=%s AND stage_number=1
              AND scope_key=%s AND status='approved'
            ORDER BY version_number DESC LIMIT 1
            """,
            (project_id, scope_key)
        ).fetchone()
        if not row:
            raise HTTPException(
                409, "This interview needs an approved Stage 1 version first"
            )
        return [row["id"]]

    if stage_number == 3:
        interviews = conn.execute(
            "SELECT id FROM interviews WHERE project_id=%s ORDER BY interview_code",
            (project_id,)
        ).fetchall()

        if not interviews:
            raise HTTPException(409, "This project has no interviews")

        result = []
        missing = []
        for interview in interviews:
            interview_scope = f"interview:{interview['id']}"
            row = conn.execute(
                """
                SELECT id FROM stage_versions
                WHERE project_id=%s AND stage_number=2
                  AND scope_key=%s AND status='approved'
                ORDER BY version_number DESC LIMIT 1
                """,
                (project_id, interview_scope)
            ).fetchone()
            if row:
                result.append(row["id"])
            else:
                missing.append(interview_scope)

        if missing:
            raise HTTPException(
                409,
                "Stage 2 is not approved for every interview. Missing: "
                + ", ".join(missing)
            )
        return result

    previous_stage = stage_number - 1
    row = conn.execute(
        """
        SELECT id FROM stage_versions
        WHERE project_id=%s AND stage_number=%s
          AND scope_key='project' AND status='approved'
        ORDER BY version_number DESC LIMIT 1
        """,
        (project_id, previous_stage)
    ).fetchone()

    if not row:
        raise HTTPException(
            409, f"Stage {previous_stage} needs an approved project version first"
        )
    return [row["id"]]


def write_audit(conn, project_id, entity_type, entity_id,
                action, actor, details=None):
    conn.execute(
        """
        INSERT INTO research_audit_log
        (project_id, entity_type, entity_id, action, actor, details)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (
            project_id,
            entity_type,
            str(entity_id),
            action,
            actor,
            Jsonb(details or {})
        )
    )


# -------------------------
# Health
# -------------------------

@app.get("/health")
def health():
    try:
        with get_db() as conn:
            conn.execute("SELECT 1")

        return {
            "status": "ok",
            "database": "connected"
        }

    except Exception:
        raise HTTPException(503, "Database unavailable")


# -------------------------
# Projects
# -------------------------

@app.get("/projects")
def get_projects():
    with get_db() as conn:
        return conn.execute(
            """
            SELECT id, project_code, name, description,
                   status, created_at, updated_at
            FROM research_projects
            ORDER BY created_at DESC
            """
        ).fetchall()


@app.post("/projects", status_code=201)
def create_project(payload: ProjectCreate):
    try:
        with get_db() as conn:
            row = conn.execute(
                """
                INSERT INTO research_projects
                (project_code, name, description)
                VALUES (%s, %s, %s)
                RETURNING *
                """,
                (
                    payload.project_code,
                    payload.name,
                    payload.description
                )
            ).fetchone()

            write_audit(
                conn,
                row["id"],
                "research_project",
                row["id"],
                "created",
                "researcher"
            )

            return row

    except UniqueViolation:
        raise HTTPException(
            409,
            "This project code already exists"
        )


@app.get("/projects/{project_id}")
def get_project(project_id: UUID):
    with get_db() as conn:
        return require_project(conn, project_id)


# -------------------------
# Research stages
# -------------------------

@app.get("/stages")
def get_stages():
    with get_db() as conn:
        return conn.execute(
            """
            SELECT stage_number, stage_name, description
            FROM research_stages
            ORDER BY stage_number
            """
        ).fetchall()


# -------------------------
# Project interviews
# -------------------------

@app.get("/projects/{project_id}/interviews")
def get_interviews(project_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)

        return conn.execute(
            """
            SELECT *
            FROM interviews
            WHERE project_id = %s
            ORDER BY interview_code
            """,
            (project_id,)
        ).fetchall()


@app.post("/projects/{project_id}/interviews", status_code=201)
async def upload_interview(
    project_id: UUID,
    file: UploadFile = File(...),
):
    filename = Path((file.filename or "").replace("\\", "/")).name
    if not filename:
        raise HTTPException(400, "نام فایل مشخص نیست")
    if Path(filename).suffix.lower() != ".docx":
        raise HTTPException(415, "فقط فایل‌های DOCX پشتیبانی می‌شوند")

    content = await file.read()
    if not content:
        raise HTTPException(400, "فایل مصاحبه خالی است")

    file_hash = sha256(content).hexdigest()

    try:
        with tempfile.TemporaryDirectory() as temporary_directory:
            temporary_file = Path(temporary_directory) / filename
            temporary_file.write_bytes(content)
            imported = extract_file(temporary_file)
    except (BadZipFile, KeyError, ParseError, ValueError):
        raise HTTPException(
            422,
            "ساختار فایل با الگوی مصاحبه‌های پروژه سازگار نیست؛ "
            "نام فایل باید شماره مصاحبه و جدول سه‌ستونه متن، مفهوم و کد داشته باشد",
        )
    except OSError:
        raise HTTPException(500, "فایل برای پردازش موقتاً قابل دسترس نیست")

    if imported["warnings"]:
        raise HTTPException(
            422,
            "ساختار فایل کامل نیست و بخشی از ردیف‌ها قابل پردازش نیستند",
        )
    if not imported["passages"]:
        raise HTTPException(422, "فایل هیچ متن منبع قابل واردکردنی ندارد")

    interview = imported["interview"]
    interview_code = interview["interview_code"]
    storage_root = Path(
        os.getenv(
            "INTERVIEW_STORAGE_DIR",
            str(Path(__file__).resolve().parents[1] / "data" / "interviews"),
        )
    )
    stored_path = storage_root / str(project_id) / f"{file_hash}.docx"
    file_created = False
    committed = False

    try:
        with get_db() as conn:
            require_project(conn, project_id, active=True)
            conn.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"interview-upload:{project_id}:{file_hash}",),
            )
            duplicate = conn.execute(
                """
                SELECT id
                FROM interviews
                WHERE project_id = %s
                  AND (
                    interview_code = %s
                    OR metadata->>'sha256' = %s
                  )
                LIMIT 1
                """,
                (project_id, interview_code, file_hash),
            ).fetchone()
            if duplicate:
                raise HTTPException(
                    409,
                    "این مصاحبه یا همین فایل قبلاً به پروژه افزوده شده است",
                )

            try:
                stored_path.parent.mkdir(parents=True, exist_ok=True)
                with stored_path.open("xb") as stored_file:
                    file_created = True
                    stored_file.write(content)
            except FileExistsError:
                raise HTTPException(
                    409,
                    "فایل مشابهی از قبل در فضای ذخیره‌سازی پروژه وجود دارد",
                )
            except OSError:
                raise HTTPException(
                    500,
                    "ذخیره فایل مصاحبه ناموفق بود؛ فضای ذخیره‌سازی را بررسی کنید",
                )

            interview_row = conn.execute(
                """
                INSERT INTO interviews
                    (project_id, interview_code, title, metadata)
                VALUES (%s, %s, %s, %s)
                RETURNING id, project_id, interview_code, title, metadata,
                          created_at
                """,
                (
                    project_id,
                    interview_code,
                    interview["title"],
                    Jsonb({
                        "filename": filename,
                        "sha256": file_hash,
                        "import_method": "docx_upload",
                        "stored_filename": stored_path.name,
                    }),
                ),
            ).fetchone()

            passage_ids = {}
            for passage in imported["passages"]:
                passage_row = conn.execute(
                    """
                    INSERT INTO source_passages
                        (project_id, interview_id, source_key, passage_text,
                         sequence_no, metadata)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        project_id,
                        interview_row["id"],
                        passage["source_key"],
                        passage["passage_text"],
                        passage["sequence_no"],
                        Jsonb(passage.get("metadata") or {}),
                    ),
                ).fetchone()
                passage_ids[passage["source_key"]] = passage_row["id"]

            concept_ids = {}
            for concept in imported["concepts"]:
                concept_row = conn.execute(
                    """
                    INSERT INTO meaningful_concepts
                        (project_id, interview_id, source_key, concept_text,
                         sequence_no)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        project_id,
                        interview_row["id"],
                        concept["source_key"],
                        concept["concept_text"],
                        concept["sequence_no"],
                    ),
                ).fetchone()
                concept_ids[concept["source_key"]] = concept_row["id"]

            code_ids = {}
            for code in imported["codes"]:
                code_row = conn.execute(
                    """
                    INSERT INTO initial_codes
                        (project_id, code_text, description)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (project_id, code_text)
                    DO UPDATE SET code_text = EXCLUDED.code_text
                    RETURNING id
                    """,
                    (project_id, code["code_text"], code.get("description")),
                ).fetchone()
                code_ids[code["code_text"]] = code_row["id"]

            for link in imported["concept_code_links"]:
                conn.execute(
                    """
                    INSERT INTO concept_code_links
                        (project_id, concept_id, code_id)
                    VALUES (%s, %s, %s)
                    """,
                    (
                        project_id,
                        concept_ids[link["concept_source_key"]],
                        code_ids[link["code_text"]],
                    ),
                )

            for link in imported["concept_evidence_links"]:
                conn.execute(
                    """
                    INSERT INTO concept_evidence_links
                        (project_id, concept_id, passage_id, evidence_text)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        project_id,
                        concept_ids[link["concept_source_key"]],
                        passage_ids[link["passage_source_key"]],
                        link["evidence_text"],
                    ),
                )

            conn.execute(
                """
                INSERT INTO research_audit_log
                    (project_id, entity_type, entity_id, action, actor, details)
                VALUES (%s, 'interview', %s, 'imported_from_docx',
                        'researcher_upload', %s)
                """,
                (
                    project_id,
                    interview_row["id"],
                    Jsonb({
                        "filename": filename,
                        "sha256": file_hash,
                        "passages": len(passage_ids),
                        "concepts": len(concept_ids),
                        "codes": len(code_ids),
                        "audit_rows": imported["audit_rows"],
                    }),
                ),
            )

        committed = True
        return interview_row
    except UniqueViolation:
        raise HTTPException(
            409,
            "کد این مصاحبه قبلاً برای پروژه ثبت شده است",
        )
    finally:
        if file_created and not committed and stored_path.exists():
            try:
                stored_path.unlink()
            except OSError:
                logger.exception("Could not clean up an uncommitted interview file")


# -------------------------
# Project stage versions
# -------------------------

@app.get("/projects/{project_id}/stages/{stage_number}/versions")
def get_versions(
    project_id: UUID,
    stage_number: int,
    scope_key: str | None = None
):
    validate_stage(stage_number)

    with get_db() as conn:
        require_project(conn, project_id)

        query = """
            SELECT *
            FROM stage_versions
            WHERE project_id = %s AND stage_number = %s
        """
        params = [project_id, stage_number]

        if scope_key is not None:
            validate_scope(conn, project_id, stage_number, scope_key)
            query += " AND scope_key = %s"
            params.append(scope_key)

        query += " ORDER BY version_number DESC"

        return conn.execute(query, params).fetchall()


@app.post(
    "/projects/{project_id}/stages/{stage_number}/versions",
    status_code=201
)
def create_version(
    project_id: UUID,
    stage_number: int,
    payload: VersionCreate
):
    validate_stage(stage_number)

    if len(payload.input_version_ids) != len(set(payload.input_version_ids)):
        raise HTTPException(400, "Duplicate input version IDs")

    with get_db() as conn:
        require_project(conn, project_id, active=True)
        validate_scope(conn, project_id, stage_number, payload.scope_key)

        expected = expected_input_versions(
            conn, project_id, stage_number, payload.scope_key
        )

        if set(payload.input_version_ids) != set(expected):
            raise HTTPException(
                409,
                "Input versions do not match the required latest approved "
                "versions for this stage and scope"
            )

        next_version = conn.execute(
            """
            SELECT COALESCE(MAX(version_number), 0) + 1 AS next_version
            FROM stage_versions
            WHERE project_id=%s AND stage_number=%s AND scope_key=%s
            """,
            (project_id, stage_number, payload.scope_key)
        ).fetchone()["next_version"]

        row = conn.execute(
            """
            INSERT INTO stage_versions
            (project_id, stage_number, scope_key, version_number,
             output_data, status, created_by, execution_mode)
            VALUES (%s, %s, %s, %s, %s, 'draft', %s, %s)
            RETURNING *
            """,
            (
                project_id,
                stage_number,
                payload.scope_key,
                next_version,
                Jsonb(payload.output_data),
                payload.created_by,
                payload.execution_mode if stage_number == 1 else None,
            )
        ).fetchone()

        if stage_number == 1:
            interview_id = UUID(payload.scope_key.split(":", 1)[1])
            conn.execute(
                """
                INSERT INTO concept_reviews
                    (project_id, stage_version_id, concept_id,
                     original_paradigm_categories)
                SELECT c.project_id, %s, c.id,
                       COALESCE((
                           SELECT jsonb_agg(
                               jsonb_build_object(
                                   'id', ic.id, 'category', ic.code_text
                               )
                               ORDER BY ic.code_text
                           )
                           FROM concept_code_links ccl
                           JOIN initial_codes ic
                             ON ic.id=ccl.code_id
                            AND ic.project_id=ccl.project_id
                           WHERE ccl.project_id=c.project_id
                             AND ccl.concept_id=c.id
                       ), '[]'::jsonb)
                FROM meaningful_concepts c
                WHERE c.project_id=%s AND c.interview_id=%s
                ON CONFLICT (stage_version_id, concept_id) DO NOTHING
                """,
                (row["id"], project_id, interview_id),
            )

        for input_id in expected:
            conn.execute(
                """
                INSERT INTO stage_version_inputs
                (stage_version_id, input_version_id, project_id)
                VALUES (%s, %s, %s)
                """,
                (row["id"], input_id, project_id)
            )

        write_audit(
            conn,
            project_id,
            "stage_version",
            row["id"],
            "created",
            payload.created_by,
            {
                "stage_number": stage_number,
                "scope_key": payload.scope_key,
                "input_version_ids": [str(x) for x in expected]
            }
        )

        return row


@app.post("/projects/{project_id}/versions/{version_id}/approve")
def approve_version(
    project_id: UUID,
    version_id: UUID,
    payload: ApprovalPayload
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)

        row = conn.execute(
            """
            SELECT * FROM stage_versions
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (version_id, project_id)
        ).fetchone()

        if not row:
            raise HTTPException(404, "Version not found in this project")

        if row["status"] not in ("draft", "under_review"):
            raise HTTPException(
                409, "Only draft or under-review versions can be approved"
            )

        # Stage 1 cannot be approved until every concept is resolved.
        if row["stage_number"] == 1:
            interview_id = UUID(row["scope_key"].split(":", 1)[1])

            concept_count = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM meaningful_concepts
                WHERE project_id=%s AND interview_id=%s
                """,
                (project_id, interview_id)
            ).fetchone()["total"]

            resolved_count = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM concept_reviews
                WHERE project_id=%s
                  AND stage_version_id=%s
                  AND formulation_decision IN (
                      'approved_original', 'accepted_suggestion',
                      'modified', 'rejected_suggestion'
                  )
                  AND paradigm_decision IN (
                      'approved_original', 'accepted_suggestion',
                      'modified', 'rejected_suggestion'
                  )
                  AND approved_concept_text IS NOT NULL
                  AND approved_paradigm_category IS NOT NULL
                  """ + (
                    """
                  AND ai_formulation_status IS NOT NULL
                  AND NULLIF(BTRIM(ai_formulation_reasoning), '') IS NOT NULL
                  AND (
                      (ai_formulation_status='needs_revision'
                       AND NULLIF(BTRIM(ai_formulation_suggestion), '') IS NOT NULL)
                      OR (ai_formulation_status IN (
                          'approved_unchanged', 'researcher_review_required'
                      ) AND ai_formulation_suggestion IS NULL)
                  )
                  AND ai_paradigm_status IS NOT NULL
                  AND NULLIF(BTRIM(ai_paradigm_reasoning), '') IS NOT NULL
                  AND (
                      (ai_paradigm_status='needs_revision'
                       AND NULLIF(BTRIM(ai_paradigm_suggestion), '') IS NOT NULL)
                      OR (ai_paradigm_status IN (
                          'approved_unchanged', 'researcher_review_required'
                      ) AND ai_paradigm_suggestion IS NULL)
                  )
                  AND evidence_assessment='sufficient'
                  AND evidence_passage_id IS NOT NULL
                  AND NULLIF(BTRIM(evidence_quote), '') IS NOT NULL
                  AND EXISTS (
                      SELECT 1
                      FROM concept_evidence_links cel
                      JOIN source_passages sp
                        ON sp.id=cel.passage_id
                       AND sp.project_id=cel.project_id
                      WHERE cel.project_id=concept_reviews.project_id
                        AND cel.concept_id=concept_reviews.concept_id
                        AND cel.passage_id=concept_reviews.evidence_passage_id
                        AND POSITION(concept_reviews.evidence_quote IN sp.passage_text) > 0
                  )
                    """
                    if row.get("execution_mode") != "manual"
                    else ""
                  ) + """
                """,
                (project_id, version_id)
            ).fetchone()["total"]

            if resolved_count != concept_count:
                raise HTTPException(
                    409,
                    f"Stage 1 review incomplete: "
                    f"{resolved_count} of {concept_count} concepts resolved"
                )

        if row["stage_number"] == 2:
            proposal = conn.execute(
                """
                SELECT id
                FROM axial_coding_proposals
                WHERE project_id=%s
                  AND stage_version_id=%s
                  AND researcher_decision IN (
                      'accepted', 'modified'
                  )
                """,
                (project_id, version_id),
            ).fetchone()
            if not proposal:
                raise HTTPException(
                    409,
                    "Stage 2 central phenomenon is unresolved",
                )
            item_status = conn.execute(
                """
                SELECT
                    COUNT(*) AS item_count,
                    COUNT(*) FILTER (
                        WHERE c.researcher_decision IN ('pending', 'needs_discussion')
                           OR (
                               c.item_type='category'
                               AND (
                                   c.paradigm_decision IN (
                                       'pending', 'needs_discussion'
                                   )
                                   OR (
                                       c.paradigm_decision IS NULL
                                       AND c.category_type IS NULL
                                   )
                               )
                           )
                    ) AS unresolved_count,
                    COUNT(*) FILTER (
                        WHERE c.item_type='category'
                          AND c.researcher_decision IN ('accepted', 'modified')
                          AND (
                              c.paradigm_decision IN ('accepted', 'modified')
                              OR (
                                  c.paradigm_decision IS NULL
                                  AND c.category_type IS NOT NULL
                              )
                          )
                          AND COALESCE(
                              c.approved_category_type,
                              c.category_type
                          ) IS NOT NULL
                    ) AS repository_category_count
                FROM axial_coding_categories c
                JOIN axial_coding_proposals p
                  ON p.id=c.proposal_id AND p.project_id=c.project_id
                WHERE c.project_id=%s AND p.stage_version_id=%s
                """,
                (project_id, version_id),
            ).fetchone()
            unresolved_unassigned = conn.execute(
                """
                SELECT COUNT(*) AS total
                FROM axial_coding_unassigned_inputs u
                JOIN axial_coding_proposals p
                  ON p.id=u.proposal_id AND p.project_id=u.project_id
                WHERE u.project_id=%s
                  AND p.stage_version_id=%s
                  AND u.researcher_decision IN (
                      'pending', 'needs_discussion', 'rejected'
                  )
                """,
                (project_id, version_id),
            ).fetchone()["total"]
            if (
                item_status["item_count"] == 0
                or item_status["unresolved_count"] > 0
                or unresolved_unassigned > 0
                or item_status["repository_category_count"] == 0
            ):
                raise HTTPException(
                    409,
                    "Stage 2 has pending researcher decisions, or no approved "
                    "paradigm categories are available for Stage 3",
                )

        if row["stage_number"] == 5:
            model = conn.execute(
                """
                SELECT id
                FROM theoretical_models
                WHERE project_id=%s
                  AND stage_version_id=%s
                  AND status='approved'
                LIMIT 1
                """,
                (project_id, version_id),
            ).fetchone()
            if not model:
                raise HTTPException(
                    409,
                    "Phase 5 requires an approved theoretical model",
                )

        expected = expected_input_versions(
            conn,
            project_id,
            row["stage_number"],
            row["scope_key"]
        )

        linked_rows = conn.execute(
            """
            SELECT input_version_id
            FROM stage_version_inputs
            WHERE stage_version_id=%s AND project_id=%s
            """,
            (version_id, project_id)
        ).fetchall()

        linked = {item["input_version_id"] for item in linked_rows}

        if linked != set(expected):
            raise HTTPException(
                409,
                "The version's linked inputs are incomplete or outdated"
            )

        conn.execute(
            """
            UPDATE stage_versions
            SET status='approved',
                approved_by=%s,
                approved_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (payload.researcher, version_id, project_id)
        )

        conn.execute(
            """
            INSERT INTO stage_approvals
            (stage_version_id, decision, researcher, comment)
            VALUES (%s, 'approved', %s, %s)
            """,
            (version_id, payload.researcher, payload.comment)
        )

        write_audit(
            conn,
            project_id,
            "stage_version",
            version_id,
            "approved",
            payload.researcher,
            {
                "comment": payload.comment,
                "stage_number": row["stage_number"],
                "scope_key": row["scope_key"]
            }
        )

        return {
            "status": "approved",
            "project_id": project_id,
            "version_id": version_id,
            "stage_number": row["stage_number"],
            "scope_key": row["scope_key"]
        }



# -------------------------
# Stage 1: Concept reviews
# -------------------------

def get_stage1_version(conn, project_id, version_id):
    row = conn.execute(
        """
        SELECT id, stage_number, scope_key, status
        FROM stage_versions
        WHERE id=%s AND project_id=%s
        """,
        (version_id, project_id)
    ).fetchone()

    if not row:
        raise HTTPException(404, "Stage version not found")

    if row["stage_number"] != 1:
        raise HTTPException(400, "Concept reviews are only for stage 1")

    if not row["scope_key"].startswith("interview:"):
        raise HTTPException(400, "Invalid stage 1 interview scope")

    try:
        interview_id = UUID(row["scope_key"].split(":", 1)[1])
    except ValueError:
        raise HTTPException(400, "Invalid interview scope")

    interview = conn.execute(
        """
        SELECT id FROM interviews
        WHERE id=%s AND project_id=%s
        """,
        (interview_id, project_id)
    ).fetchone()

    if not interview:
        raise HTTPException(404, "Interview not found")

    return row, interview_id


@app.post(
    "/projects/{project_id}/versions/{version_id}/concept-reviews/bulk"
)
def bulk_save_concept_reviews(
    project_id: UUID,
    version_id: UUID,
    payload: ConceptAssessmentBulk
):
    if not payload.assessments:
        raise HTTPException(400, "No assessments supplied")

    ids = [item.concept_id for item in payload.assessments]
    if len(ids) != len(set(ids)):
        raise HTTPException(400, "Duplicate concept IDs")

    allowed_statuses = {
        "pending", "acceptable", "needs_revision", "uncertain"
    }

    for item in payload.assessments:
        if item.ai_status not in allowed_statuses:
            raise HTTPException(400, "Invalid AI status")

    with get_db() as conn:
        require_project(conn, project_id, active=True)
        version, interview_id = get_stage1_version(
            conn, project_id, version_id
        )

        locked_version = conn.execute(
            """
            SELECT id, status
            FROM stage_versions
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (version_id, project_id)
        ).fetchone()
        if not locked_version:
            raise HTTPException(404, "Stage version not found")
        if locked_version["status"] != version["status"]:
            raise HTTPException(
                409,
                "Stage version status changed during review"
            )

        if locked_version["status"] not in ("draft", "under_review"):
            raise HTTPException(409, "Stage version is not editable")

        valid_ids = conn.execute(
            """
            SELECT id
            FROM meaningful_concepts
            WHERE project_id=%s
              AND interview_id=%s
              AND id = ANY(%s)
            """,
            (project_id, interview_id, ids)
        ).fetchall()

        if len(valid_ids) != len(ids):
            raise HTTPException(
                400, "One or more concepts do not belong to this interview"
            )

        concept_rows = conn.execute(
            """
            SELECT
                c.id,
                COALESCE((
                SELECT jsonb_agg(jsonb_build_object(
                    'passage_id', cel.passage_id,
                    'evidence_text', cel.evidence_text,
                    'passage_text', sp.passage_text
                ))
                    FROM concept_evidence_links cel
                JOIN source_passages sp
                  ON sp.id=cel.passage_id
                 AND sp.project_id=cel.project_id
                    WHERE cel.project_id=c.project_id
                      AND cel.concept_id=c.id
                ), '[]'::jsonb) AS evidence
            FROM meaningful_concepts c
            WHERE c.project_id=%s
              AND c.interview_id=%s
              AND c.id = ANY(%s)
            """,
            (project_id, interview_id, ids)
        ).fetchall()

        evidence_by_concept_id = {
            row["id"]: [
                evidence["evidence_text"]
                for evidence in (row["evidence"] or [])
                if evidence.get("evidence_text")
            ]
            for row in concept_rows
        }
        passages_by_concept_id = {
            row["id"]: {
                evidence["passage_id"]: evidence["passage_text"]
                for evidence in (row["evidence"] or [])
                if evidence.get("passage_id") and evidence.get("passage_text")
            }
            for row in concept_rows
        }

        try:
            validate_stage1_batch(
                {
                    "assessments": [
                        {
                            "concept_id": str(item.concept_id),
                            "ai_status": item.ai_status,
                            "ai_assessment":
                                item.ai_assessment.model_dump(mode="json")
                        }
                        for item in payload.assessments
                    ]
                },
                ids,
                evidence_by_concept_id,
                passages_by_concept_id
            )
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

        saved = 0
        protected = 0

        for item in payload.assessments:
            result = conn.execute(
                """
                INSERT INTO concept_reviews
                (project_id, stage_version_id, concept_id,
                 ai_assessment, ai_status)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (stage_version_id, concept_id)
                DO UPDATE SET
                    ai_assessment=EXCLUDED.ai_assessment,
                    ai_status=EXCLUDED.ai_status,
                    updated_at=NOW()
                WHERE concept_reviews.researcher_decision='pending'
                RETURNING id
                """,
                (
                    project_id,
                    version_id,
                    item.concept_id,
                    Jsonb(item.ai_assessment.model_dump(mode="json")),
                    item.ai_status
                )
            ).fetchone()

            if result:
                saved += 1
            else:
                protected += 1

        write_audit(
            conn,
            project_id,
            "concept_reviews",
            version_id,
            "ai_assessments_saved",
            payload.actor,
            {
                "saved": saved,
                "protected_researcher_decisions": protected
            }
        )

        return {
            "status": "ok",
            "saved": saved,
            "protected_researcher_decisions": protected,
            "total_received": len(ids)
        }


@app.get(
    "/projects/{project_id}/versions/{version_id}/concept-reviews"
)
def get_concept_reviews(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        _, interview_id = get_stage1_version(conn, project_id, version_id)

        return conn.execute(
            """
            SELECT
                cr.id AS review_id,
                c.id AS concept_id,
                COALESCE(cr.ai_assessment, '{}'::jsonb) AS ai_assessment,
                COALESCE(cr.ai_status, 'pending') AS ai_status,
                cr.ai_formulation_status,
                cr.ai_formulation_suggestion,
                cr.ai_formulation_reasoning,
                cr.ai_paradigm_status,
                cr.ai_paradigm_suggestion,
                cr.ai_paradigm_reasoning,
                cr.evidence_passage_id,
                cr.evidence_quote,
                cr.evidence_assessment,
                cr.evidence_reasoning,
                COALESCE(
                    cr.original_paradigm_categories,
                    (
                        SELECT COALESCE(jsonb_agg(
                            jsonb_build_object('id', ic.id, 'category', ic.code_text)
                            ORDER BY ic.code_text
                        ), '[]'::jsonb)
                        FROM concept_code_links ccl
                        JOIN initial_codes ic
                          ON ic.id=ccl.code_id
                         AND ic.project_id=ccl.project_id
                        WHERE ccl.project_id=c.project_id
                          AND ccl.concept_id=c.id
                    )
                ) AS original_paradigm_categories,
                COALESCE(cr.formulation_decision, 'pending') AS formulation_decision,
                COALESCE(cr.paradigm_decision, 'pending') AS paradigm_decision,
                cr.approved_paradigm_category,
                cr.formulation_researcher_comment,
                cr.paradigm_researcher_comment,
                cr.formulation_reviewed_by,
                cr.formulation_reviewed_at,
                cr.paradigm_reviewed_by,
                cr.paradigm_reviewed_at,
                CASE
                    WHEN cr.ai_formulation_status IS NULL
                      OR NULLIF(BTRIM(cr.ai_formulation_reasoning), '') IS NULL
                      OR (
                          cr.ai_formulation_status='needs_revision'
                          AND NULLIF(BTRIM(cr.ai_formulation_suggestion), '') IS NULL
                      )
                      OR (
                          cr.ai_formulation_status IN (
                              'approved_unchanged', 'researcher_review_required'
                          )
                          AND cr.ai_formulation_suggestion IS NOT NULL
                      )
                      OR cr.ai_paradigm_status IS NULL
                      OR NULLIF(BTRIM(cr.ai_paradigm_reasoning), '') IS NULL
                      OR (
                          cr.ai_paradigm_status='needs_revision'
                          AND NULLIF(BTRIM(cr.ai_paradigm_suggestion), '') IS NULL
                      )
                      OR (
                          cr.ai_paradigm_status IN (
                              'approved_unchanged', 'researcher_review_required'
                          )
                          AND cr.ai_paradigm_suggestion IS NOT NULL
                      )
                    THEN 'pending'
                    WHEN cr.evidence_assessment IS DISTINCT FROM 'sufficient'
                      OR cr.evidence_passage_id IS NULL
                      OR NULLIF(BTRIM(cr.evidence_quote), '') IS NULL
                    THEN 'researcher_review_required'
                    WHEN cr.formulation_decision IN (
                        'approved_original', 'accepted_suggestion',
                        'modified', 'rejected_suggestion'
                    ) AND cr.paradigm_decision IN (
                        'approved_original', 'accepted_suggestion',
                        'modified', 'rejected_suggestion'
                    ) THEN 'researcher_approved'
                    WHEN cr.formulation_decision='researcher_review_required'
                      OR cr.paradigm_decision='researcher_review_required'
                    THEN 'researcher_review_required'
                    ELSE 'pending'
                END AS overall_review_status,
                COALESCE(cr.researcher_decision, 'pending') AS researcher_decision,
                cr.approved_concept_text,
                cr.approved_code_id,
                cr.researcher_comment,
                cr.reviewed_by,
                cr.reviewed_at,
                c.interview_id,
                c.source_key,
                c.sequence_no,
                c.concept_text AS original_concept_text,

                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'id', ic.id,
                            'code_text', ic.code_text,
                            'description', ic.description
                        )
                    )
                    FROM concept_code_links ccl
                    JOIN initial_codes ic
                      ON ic.id = ccl.code_id
                     AND ic.project_id = ccl.project_id
                    WHERE ccl.concept_id = c.id
                      AND ccl.project_id = c.project_id
                ), '[]'::jsonb) AS original_codes,

                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'passage_id', sp.id,
                            'source_key', sp.source_key,
                            'passage_text', sp.passage_text,
                            'evidence_text', cel.evidence_text
                        )
                        ORDER BY sp.sequence_no
                    )
                    FROM concept_evidence_links cel
                    JOIN source_passages sp
                      ON sp.id = cel.passage_id
                     AND sp.project_id = cel.project_id
                    WHERE cel.concept_id = c.id
                      AND cel.project_id = c.project_id
                ), '[]'::jsonb) AS evidence

            FROM meaningful_concepts c
            JOIN stage_versions sv
              ON sv.id=%s
             AND sv.project_id=c.project_id
            LEFT JOIN concept_reviews cr
              ON cr.project_id=c.project_id
             AND cr.stage_version_id=sv.id
             AND cr.concept_id=c.id
            WHERE c.project_id=%s
              AND c.interview_id=%s
            ORDER BY c.sequence_no, c.source_key
            """,
            (version_id, project_id, interview_id)
        ).fetchall()


@app.patch("/projects/{project_id}/concept-reviews/{review_id}")
def decide_concept_review(
    project_id: UUID,
    review_id: UUID,
    payload: ConceptReviewDecision
):
    allowed_decisions = {
        "accepted_original",
        "accepted_ai_suggestion",
        "modified",
        "needs_discussion",
        "rejected",
        "confirmed",
        "edited",
    }

    if payload.dimension is None and payload.decision not in allowed_decisions:
        raise HTTPException(400, "Invalid researcher decision")

    with get_db() as conn:
        require_project(conn, project_id, active=True)

        if payload.dimension is not None:
            review = conn.execute(
                """
                SELECT cr.*, c.concept_text AS original_concept_text,
                       sv.status AS version_status
                FROM concept_reviews cr
                JOIN meaningful_concepts c
                  ON c.id=cr.concept_id AND c.project_id=cr.project_id
                JOIN stage_versions sv
                  ON sv.id=cr.stage_version_id AND sv.project_id=cr.project_id
                WHERE cr.id=%s AND cr.project_id=%s
                FOR UPDATE OF cr, sv
                """,
                (review_id, project_id),
            ).fetchone()
            if not review:
                raise HTTPException(404, "Concept review not found")
            if review["version_status"] not in ("draft", "under_review"):
                raise HTTPException(409, "Stage version is not editable")

            decision = payload.decision
            approved_text = None
            approved_category = None
            if payload.dimension == "formulation":
                if decision not in {
                    "approved_original", "accepted_suggestion",
                    "modified", "rejected_suggestion",
                    "researcher_review_required",
                }:
                    raise HTTPException(400, "Invalid formulation decision")
                if decision == "researcher_review_required":
                    approved_text = None
                elif decision in {"approved_original", "rejected_suggestion"}:
                    if (
                        decision == "rejected_suggestion"
                        and not review["ai_formulation_suggestion"]
                    ):
                        raise HTTPException(
                            409, "There is no AI formulation suggestion to reject"
                        )
                    approved_text = review["original_concept_text"]
                elif decision == "accepted_suggestion":
                    approved_text = review["ai_formulation_suggestion"]
                    if not approved_text:
                        raise HTTPException(
                            409, "There is no AI formulation suggestion to accept"
                        )
                else:
                    approved_text = payload.approved_concept_text
                    if not approved_text or not approved_text.strip():
                        raise HTTPException(400, "Approved concept text is required")
            else:
                if decision not in {
                    "approved_original", "accepted_suggestion",
                    "modified", "rejected_suggestion",
                    "researcher_review_required",
                }:
                    raise HTTPException(400, "Invalid paradigm decision")
                if decision in {"approved_original", "rejected_suggestion"}:
                    if (
                        decision == "rejected_suggestion"
                        and not review["ai_paradigm_suggestion"]
                    ):
                        raise HTTPException(
                            409, "There is no AI paradigm suggestion to reject"
                        )
                    approved_category = original_paradigm_category(
                        review["original_paradigm_categories"]
                    )
                    if approved_category is None:
                        raise HTTPException(
                            409,
                            "The original category cannot be safely normalized; "
                            "select one of the five paradigm categories",
                        )
                elif decision == "accepted_suggestion":
                    approved_category = review["ai_paradigm_suggestion"]
                    if not approved_category:
                        raise HTTPException(
                            409, "There is no AI paradigm suggestion to accept"
                        )
                elif decision == "modified":
                    approved_category = canonical_paradigm_category(
                        payload.approved_paradigm_category
                    )
                    if approved_category is None:
                        raise HTTPException(
                            400, "Select one of the five paradigm categories"
                        )

            if payload.dimension == "formulation":
                conn.execute(
                    """
                    UPDATE concept_reviews
                    SET formulation_decision=%s,
                        approved_concept_text=%s,
                        formulation_researcher_comment=%s,
                        formulation_reviewed_by=%s,
                        formulation_reviewed_at=NOW(),
                        researcher_comment=%s,
                        reviewed_by=%s,
                        reviewed_at=NOW(),
                        updated_at=NOW()
                    WHERE id=%s AND project_id=%s
                    """,
                    (
                        decision, approved_text, payload.comment,
                        payload.researcher, payload.comment,
                        payload.researcher, review_id, project_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    UPDATE concept_reviews
                    SET paradigm_decision=%s,
                        approved_paradigm_category=%s,
                        paradigm_researcher_comment=%s,
                        paradigm_reviewed_by=%s,
                        paradigm_reviewed_at=NOW(),
                        researcher_comment=%s,
                        reviewed_by=%s,
                        reviewed_at=NOW(),
                        updated_at=NOW()
                    WHERE id=%s AND project_id=%s
                    """,
                    (
                        decision,
                        approved_category,
                        payload.comment,
                        payload.researcher,
                        payload.comment,
                        payload.researcher,
                        review_id,
                        project_id,
                    ),
                )

            conn.execute(
                """
                INSERT INTO concept_review_events
                    (project_id, concept_review_id, decision,
                     approved_concept_text, approved_code_id, comment, actor,
                     assessment_type, approved_paradigm_category,
                     decision_snapshot)
                VALUES (%s,%s,%s,%s,NULL,%s,%s,%s,%s,%s)
                """,
                (
                    project_id,
                    review_id,
                    decision,
                    approved_text,
                    payload.comment,
                    payload.researcher,
                    payload.dimension,
                    approved_category,
                    Jsonb({
                        "dimension": payload.dimension,
                        "decision": decision,
                        "approved_concept_text": approved_text,
                        "approved_paradigm_category": approved_category,
                    }),
                ),
            )
            write_audit(
                conn,
                project_id,
                "concept_review",
                review_id,
                f"{payload.dimension}_decision",
                payload.researcher,
                {"decision": decision},
            )
            return {
                "status": "saved",
                "review_id": review_id,
                "dimension": payload.dimension,
                "decision": decision,
                "approved_concept_text": approved_text,
                "approved_paradigm_category": approved_category,
            }

        review = conn.execute(
            """
            SELECT
                cr.*,
                c.concept_text AS original_concept_text
            FROM concept_reviews cr
            JOIN meaningful_concepts c
              ON c.id=cr.concept_id
             AND c.project_id=cr.project_id
            JOIN stage_versions sv
              ON sv.id=cr.stage_version_id
             AND sv.project_id=cr.project_id
            WHERE cr.id=%s
              AND cr.project_id=%s
              AND sv.status IN ('draft', 'under_review')
            FOR UPDATE OF cr
            """,
            (review_id, project_id)
        ).fetchone()

        if not review:
            raise HTTPException(
                404, "Editable concept review not found"
            )

        decision = payload.decision
        researcher_action = decision
        approved_text = payload.approved_concept_text
        approved_code_id = payload.approved_code_id
        formulation_decision = None
        paradigm_decision = None
        approved_category = payload.approved_paradigm_category

        if decision == "confirmed":
            if (
                review["ai_formulation_status"] is None
                or review["ai_paradigm_status"] is None
                or review["ai_formulation_status"] == "researcher_review_required"
                or review["ai_paradigm_status"] == "researcher_review_required"
                or not review_has_valid_evidence(conn, project_id, review)
            ):
                raise HTTPException(
                    409,
                    "AI recommendations can only be confirmed when both assessments "
                    "are decisive and the linked source evidence is valid",
                )

            formulation_decision = (
                "accepted_suggestion"
                if review["ai_formulation_status"] == "needs_revision"
                else "approved_original"
            )
            approved_text = (
                review["ai_formulation_suggestion"]
                if formulation_decision == "accepted_suggestion"
                else review["original_concept_text"]
            )

            paradigm_decision = (
                "accepted_suggestion"
                if review["ai_paradigm_status"] == "needs_revision"
                else "approved_original"
            )
            approved_category = (
                review["ai_paradigm_suggestion"]
                if paradigm_decision == "accepted_suggestion"
                else original_paradigm_category(
                    review["original_paradigm_categories"]
                )
            )
            if approved_category is None:
                raise HTTPException(
                    409,
                    "The original paradigm code cannot be normalized; edit the final code",
                )
            approved_category = canonical_paradigm_category(approved_category)
            if approved_category is None:
                raise HTTPException(
                    400,
                    "Select one of the five paradigm categories",
                )

            original_codes = conn.execute(
                """
                SELECT code_id
                FROM concept_code_links
                WHERE concept_id=%s AND project_id=%s
                """,
                (review["concept_id"], project_id),
            ).fetchall()
            if approved_code_id is None and len(original_codes) == 1:
                approved_code_id = original_codes[0]["code_id"]

            decision = "accepted_ai_suggestion" if (
                review["ai_formulation_status"] == "needs_revision"
                or review["ai_paradigm_status"] == "needs_revision"
            ) else "accepted_original"

        elif decision == "edited":
            if (
                review["ai_formulation_status"] is None
                or review["ai_paradigm_status"] is None
                or not review_has_valid_evidence(conn, project_id, review)
            ):
                raise HTTPException(
                    409,
                    "Researcher edits require completed assessments and valid linked evidence",
                )
            approved_text = payload.approved_concept_text
            approved_category = canonical_paradigm_category(
                payload.approved_paradigm_category
            )
            if not approved_text or not approved_text.strip():
                raise HTTPException(
                    400,
                    "The final meaningful concept is required",
                )
            if approved_category is None:
                raise HTTPException(
                    400,
                    "The final paradigm code is required",
                )
            formulation_decision = "modified"
            paradigm_decision = "modified"
            if approved_code_id is None:
                original_codes = conn.execute(
                    """
                    SELECT code_id
                    FROM concept_code_links
                    WHERE concept_id=%s AND project_id=%s
                    """,
                    (review["concept_id"], project_id),
                ).fetchall()
                if len(original_codes) == 1:
                    approved_code_id = original_codes[0]["code_id"]

        elif decision == "accepted_original":
            approved_text = review["original_concept_text"]

            if approved_code_id is None:
                original_codes = conn.execute(
                    """
                    SELECT code_id
                    FROM concept_code_links
                    WHERE concept_id=%s AND project_id=%s
                    """,
                    (review["concept_id"], project_id)
                ).fetchall()

                if len(original_codes) == 1:
                    approved_code_id = original_codes[0]["code_id"]

        elif decision in ("accepted_ai_suggestion", "modified"):
            if not approved_text or not approved_text.strip():
                raise HTTPException(
                    400, "Approved concept text is required"
                )

        elif decision in ("needs_discussion", "rejected"):
            approved_text = None
            approved_code_id = None

        persisted_researcher_decision = (
            "modified" if researcher_action == "edited" else decision
        )

        if approved_code_id is not None:
            code = conn.execute(
                """
                SELECT id FROM initial_codes
                WHERE id=%s AND project_id=%s
                """,
                (approved_code_id, project_id)
            ).fetchone()

            if not code:
                raise HTTPException(
                    400, "Selected code does not belong to this project"
                )

        conn.execute(
            """
            UPDATE concept_reviews
            SET researcher_decision=%s,
                approved_concept_text=%s,
                approved_code_id=%s,
                approved_paradigm_category=%s,
                formulation_decision=COALESCE(%s, formulation_decision),
                paradigm_decision=COALESCE(%s, paradigm_decision),
                formulation_reviewed_by=CASE WHEN %s::text IS NULL THEN formulation_reviewed_by ELSE %s END,
                formulation_reviewed_at=CASE WHEN %s::text IS NULL THEN formulation_reviewed_at ELSE NOW() END,
                paradigm_reviewed_by=CASE WHEN %s::text IS NULL THEN paradigm_reviewed_by ELSE %s END,
                paradigm_reviewed_at=CASE WHEN %s::text IS NULL THEN paradigm_reviewed_at ELSE NOW() END,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                persisted_researcher_decision,
                approved_text,
                approved_code_id,
                approved_category,
                formulation_decision,
                paradigm_decision,
                formulation_decision,
                payload.researcher,
                formulation_decision,
                paradigm_decision,
                payload.researcher,
                paradigm_decision,
                payload.comment,
                payload.researcher,
                review_id,
                project_id
            )
        )

        if formulation_decision is not None:
            conn.execute(
                """
                INSERT INTO concept_review_events
                    (project_id, concept_review_id, decision,
                     approved_concept_text, approved_code_id, comment, actor,
                     assessment_type, approved_paradigm_category,
                     decision_snapshot)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    project_id,
                    review_id,
                    formulation_decision,
                    approved_text,
                    approved_code_id,
                    payload.comment,
                    payload.researcher,
                    "formulation",
                    approved_category,
                    Jsonb({
                        "decision": formulation_decision,
                        "approved_concept_text": approved_text,
                        "researcher_action": researcher_action,
                    }),
                ),
            )
            write_audit(
                conn,
                project_id,
                "concept_review",
                review_id,
                "formulation_decision",
                payload.researcher,
                {
                    "decision": formulation_decision,
                    "approved_concept_text": approved_text,
                    "researcher_action": researcher_action,
                },
            )
        if paradigm_decision is not None:
            conn.execute(
                """
                INSERT INTO concept_review_events
                    (project_id, concept_review_id, decision,
                     approved_concept_text, approved_code_id, comment, actor,
                     assessment_type, approved_paradigm_category,
                     decision_snapshot)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    project_id,
                    review_id,
                    paradigm_decision,
                    approved_text,
                    approved_code_id,
                    payload.comment,
                    payload.researcher,
                    "paradigm",
                    approved_category,
                    Jsonb({
                        "decision": paradigm_decision,
                        "approved_paradigm_category": approved_category,
                        "researcher_action": researcher_action,
                    }),
                ),
            )
            write_audit(
                conn,
                project_id,
                "concept_review",
                review_id,
                "paradigm_decision",
                payload.researcher,
                {
                    "decision": paradigm_decision,
                    "approved_paradigm_category": approved_category,
                    "researcher_action": researcher_action,
                },
            )
        if formulation_decision is None and paradigm_decision is None:
            conn.execute(
                """
                INSERT INTO concept_review_events
                (project_id, concept_review_id, decision,
                 approved_concept_text, approved_code_id, comment, actor)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    project_id,
                    review_id,
                    decision,
                    approved_text,
                    approved_code_id,
                    payload.comment,
                    payload.researcher,
                ),
            )
            write_audit(
                conn,
                project_id,
                "concept_review",
                review_id,
                "researcher_decision",
                payload.researcher,
                {"decision": decision},
            )

        return {
            "status": "saved",
            "review_id": review_id,
            "decision": decision,
            "researcher_action": researcher_action,
            "approved_concept_text": approved_text,
            "approved_code_id": approved_code_id,
            "approved_paradigm_category": approved_category,
        }


# -------------------------
# Interview analysis input
# -------------------------

@app.get("/projects/{project_id}/interviews/{interview_id}/analysis-input")
def get_interview_analysis_input(
    project_id: UUID,
    interview_id: UUID
):
    with get_db() as conn:
        require_project(conn, project_id)

        interview = conn.execute(
            """
            SELECT id, interview_code, title, metadata, created_at
            FROM interviews
            WHERE id = %s AND project_id = %s
            """,
            (interview_id, project_id)
        ).fetchone()

        if not interview:
            raise HTTPException(
                404,
                "Interview not found in this project"
            )

        passages = conn.execute(
            """
            SELECT id, source_key, passage_text,
                   sequence_no, metadata
            FROM source_passages
            WHERE project_id = %s
              AND interview_id = %s
            ORDER BY sequence_no
            """,
            (project_id, interview_id)
        ).fetchall()

        concepts = conn.execute(
            """
            SELECT
                c.id,
                c.source_key,
                c.concept_text,
                c.sequence_no,

                COALESCE(
                    (
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'id', ic.id,
                                'code_text', ic.code_text,
                                'description', ic.description
                            )
                            ORDER BY ic.code_text
                        )
                        FROM concept_code_links ccl
                        JOIN initial_codes ic
                          ON ic.id = ccl.code_id
                         AND ic.project_id = ccl.project_id
                        WHERE ccl.concept_id = c.id
                          AND ccl.project_id = c.project_id
                    ),
                    '[]'::jsonb
                ) AS codes,

                COALESCE(
                    (
                        SELECT jsonb_agg(
                            jsonb_build_object(
                                'passage_id', sp.id,
                                'passage_source_key', sp.source_key,
                                'passage_sequence_no', sp.sequence_no,
                                'passage_text', sp.passage_text,
                                'evidence_text', cel.evidence_text
                            )
                            ORDER BY sp.sequence_no
                        )
                        FROM concept_evidence_links cel
                        JOIN source_passages sp
                          ON sp.id = cel.passage_id
                         AND sp.project_id = cel.project_id
                        WHERE cel.concept_id = c.id
                          AND cel.project_id = c.project_id
                    ),
                    '[]'::jsonb
                ) AS evidence

            FROM meaningful_concepts c
            WHERE c.project_id = %s
              AND c.interview_id = %s
            ORDER BY c.sequence_no, c.source_key
            """,
            (project_id, interview_id)
        ).fetchall()

        table_rows = {}

        for passage in passages:
            metadata = passage.get("metadata") or {}
            try:
                word_row = int(metadata.get("start_word_row"))
            except (TypeError, ValueError):
                continue
            table_rows.setdefault(word_row, {
                "word_row": word_row,
                "interview_text": passage["passage_text"],
                "concept_text": None,
                "codes": [],
                "source_passage_id": passage["id"],
                "source_passage_key": passage["source_key"],
            })

        for concept in concepts:
            source_row = None
            source_key = str(concept["source_key"])
            if "-R" in source_key:
                try:
                    source_row = int(source_key.rsplit("-R", 1)[1])
                except ValueError:
                    source_row = None
            if source_row is None:
                try:
                    source_row = int(concept["sequence_no"]) + 1
                except (TypeError, ValueError):
                    continue

            evidence = concept.get("evidence") or []
            primary_evidence = evidence[0] if evidence else None
            row = table_rows.setdefault(source_row, {
                "word_row": source_row,
                "interview_text": None,
                "concept_text": concept["concept_text"],
                "codes": [],
                "source_passage_id": (
                    primary_evidence.get("passage_id")
                    if primary_evidence else None
                ),
                "source_passage_key": (
                    primary_evidence.get("passage_source_key")
                    if primary_evidence else None
                ),
            })
            if row["concept_text"] is None:
                row["concept_text"] = concept["concept_text"]
            if row["concept_text"] != concept["concept_text"]:
                existing = str(row["concept_text"])
                row["concept_text"] = (
                    f"{existing}\n{concept['concept_text']}"
                    if existing else concept["concept_text"]
                )

            for code in concept.get("codes") or []:
                code_text = code["code_text"]
                if code_text not in row["codes"]:
                    row["codes"].append(code_text)

        return {
            "project_id": project_id,
            "interview": interview,
            "summary": {
                "passages_count": len(passages),
                "concepts_count": len(concepts),
                "concepts_without_codes": sum(
                    1 for c in concepts if not c["codes"]
                ),
                "concepts_without_evidence": sum(
                    1 for c in concepts if not c["evidence"]
                )
            },
            "passages": passages,
            "concepts": concepts,
            "table_rows": [
                table_rows[row_number]
                for row_number in sorted(table_rows)
            ]
        }


@app.post(
    "/projects/{project_id}/versions/{version_id}/stage1-review-bundles"
)
def create_stage1_review_bundles(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        version, interview_id = get_stage1_version(conn, project_id, version_id)
        if version["status"] not in ("draft", "under_review"):
            raise HTTPException(409, "Stage version is not editable")

        interview = conn.execute(
            """
            SELECT id, interview_code, title
            FROM interviews
            WHERE id=%s AND project_id=%s
            """,
            (interview_id, project_id),
        ).fetchone()
        passages = conn.execute(
            """
            SELECT id, source_key, passage_text, sequence_no
            FROM source_passages
            WHERE project_id=%s AND interview_id=%s
            ORDER BY sequence_no
            """,
            (project_id, interview_id),
        ).fetchall()
        concepts = conn.execute(
            """
            SELECT
                c.id,
                c.source_key,
                c.concept_text,
                c.sequence_no,
                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'id', ic.id,
                            'code_text', ic.code_text,
                            'description', ic.description
                        )
                        ORDER BY ic.code_text
                    )
                    FROM concept_code_links ccl
                    JOIN initial_codes ic
                      ON ic.id=ccl.code_id
                     AND ic.project_id=ccl.project_id
                    WHERE ccl.project_id=c.project_id
                      AND ccl.concept_id=c.id
                ), '[]'::jsonb) AS codes,
                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'passage_id', sp.id,
                            'passage_source_key', sp.source_key,
                            'passage_sequence_no', sp.sequence_no,
                            'passage_text', sp.passage_text,
                            'evidence_text', cel.evidence_text
                        )
                        ORDER BY sp.sequence_no
                    )
                    FROM concept_evidence_links cel
                    JOIN source_passages sp
                      ON sp.id=cel.passage_id
                     AND sp.project_id=cel.project_id
                    WHERE cel.project_id=c.project_id
                      AND cel.concept_id=c.id
                ), '[]'::jsonb) AS evidence
            FROM meaningful_concepts c
            WHERE c.project_id=%s AND c.interview_id=%s
            ORDER BY c.sequence_no, c.source_key
            """,
            (project_id, interview_id),
        ).fetchall()

        if not concepts:
            raise HTTPException(409, "This interview has no concepts")

        data = build_stage1_review_data(interview, passages, concepts)
        packages = package_review_data(data)
        prompt_path = Path("prompts/stage1/v2.txt")
        prompt_template = prompt_path.read_text(encoding="utf-8")
        if "{{DATA}}" not in prompt_template:
            raise HTTPException(500, "Stage 1 prompt template is missing {{DATA}}")

        created_at = datetime.now(timezone.utc).isoformat()
        bundles = []
        for package in packages:
            passage_sections = []
            for passage in package["passages"]:
                section_lines = [
                    f"## {passage['source_key']}",
                    f"متن: {passage['text']}" if passage["text"] else "متن: نامشخص",
                ]
                for concept in passage["concepts"]:
                    section_lines.append(
                        f"{concept['number']} | {concept['position']} | {concept['concept']}"
                        + (
                            f"\nشواهد: {concept['evidence_text']}"
                            if concept["evidence_text"]
                            else ""
                        )
                    )
                section_lines.append("")
                passage_sections.append("\n".join(section_lines))

            data_text = "\n".join(
                [
                    f"مصاحبه: {interview['interview_code']}",
                    f"شماره بسته: {package['bundle_index']}",
                    f"شماره مفاهیم: {', '.join(str(n) for n in package['concept_numbers'])}",
                    f"زمان ایجاد بسته: {created_at}",
                    "",
                    "\n".join(passage_sections),
                ]
            )
            complete_prompt = prompt_template.replace("{{DATA}}", data_text)
            prompt_hash = sha256(complete_prompt.encode("utf-8")).hexdigest()
            oversized = package["estimated_tokens"] > 8000

            row = conn.execute(
                """
                INSERT INTO stage1_review_bundles (
                    project_id, stage_version_id, interview_id, bundle_index,
                    prompt_version, concept_numbers, concept_ids, data_snapshot,
                    complete_prompt, complete_prompt_sha256, estimated_tokens, oversized
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (stage_version_id, bundle_index)
                DO UPDATE SET
                    prompt_version=EXCLUDED.prompt_version,
                    concept_numbers=EXCLUDED.concept_numbers,
                    concept_ids=EXCLUDED.concept_ids,
                    data_snapshot=EXCLUDED.data_snapshot,
                    complete_prompt=EXCLUDED.complete_prompt,
                    complete_prompt_sha256=EXCLUDED.complete_prompt_sha256,
                    estimated_tokens=EXCLUDED.estimated_tokens,
                    oversized=EXCLUDED.oversized,
                    created_at=NOW()
                RETURNING id, bundle_index, prompt_version, concept_numbers,
                          estimated_tokens, oversized, complete_prompt,
                          complete_prompt_sha256, created_at
                """,
                (
                    project_id,
                    version_id,
                    interview_id,
                    package["bundle_index"],
                    PROMPT_VERSION,
                    Jsonb(package["concept_numbers"]),
                    package["concept_ids"],
                    Jsonb({
                        "interview_id": str(interview_id),
                        "passages": package["passages"],
                    }),
                    complete_prompt,
                    prompt_hash,
                    package["estimated_tokens"],
                    oversized,
                ),
            ).fetchone()
            bundles.append({
                "id": str(row["id"]),
                "bundle_index": row["bundle_index"],
                "prompt_version": row["prompt_version"],
                "concept_numbers": row["concept_numbers"],
                "concept_count": len(package["concept_ids"]),
                "estimated_tokens": row["estimated_tokens"],
                "oversized": row["oversized"],
                "complete_prompt": row["complete_prompt"],
                "complete_prompt_sha256": row["complete_prompt_sha256"],
                "created_at": row["created_at"],
            })

        return {
            "prompt_version": PROMPT_VERSION,
            "interview_id": str(interview_id),
            "stage_version_id": str(version_id),
            "bundles": bundles,
        }


@app.get("/stage1/paradigm-mapping")
def get_stage1_paradigm_mapping():
    return {
        "positions": [
            {
                "standard": standard,
                "persian": persian,
            }
            for standard, persian in PARADIGM_POSITIONS.items()
        ],
        "unknown": "UNKNOWN",
    }


# -------------------------
@app.post("/projects/{project_id}/versions/{version_id}/stage1-pastes")
def save_stage1_manual_paste(
    project_id: UUID,
    version_id: UUID,
    payload: Stage1ManualPaste,
):
    if not payload.raw_text.strip():
        raise HTTPException(400, "Paste text cannot be empty")

    raw_hash = sha256(payload.raw_text.encode("utf-8")).hexdigest()
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        version, interview_id = get_stage1_version(conn, project_id, version_id)
        if payload.interview_id != interview_id:
            raise HTTPException(400, "Paste interview does not match the Stage 1 version")
        if version["status"] not in ("draft", "under_review"):
            raise HTTPException(409, "Locked or approved Stage 1 versions cannot receive paste")

        existing_duplicate = conn.execute(
            """
            SELECT id
            FROM stage1_model_pastes
            WHERE project_id=%s AND interview_id=%s
              AND bundle_index IS NOT DISTINCT FROM %s
              AND raw_sha256=%s
            LIMIT 1
            """,
            (project_id, interview_id, payload.bundle_index, raw_hash),
        ).fetchone()
        if existing_duplicate:
            paste_id = existing_duplicate["id"]
        else:
            bundle = None
            bundle_index = payload.bundle_index
            if payload.bundle_id:
                bundle = conn.execute(
                    """
                    SELECT id, bundle_index, concept_numbers
                    FROM stage1_review_bundles
                    WHERE id=%s AND project_id=%s AND stage_version_id=%s
                    """,
                    (payload.bundle_id, project_id, version_id),
                ).fetchone()
                if not bundle:
                    raise HTTPException(404, "Review bundle not found")
                bundle_index = bundle["bundle_index"]

            if bundle:
                input_numbers = [
                    int(number) for number in (bundle["concept_numbers"] or [])
                ]
            else:
                input_numbers = [
                    int(row["sequence_no"])
                    for row in conn.execute(
                        """
                        SELECT sequence_no
                        FROM meaningful_concepts
                        WHERE project_id=%s AND interview_id=%s
                        ORDER BY sequence_no
                        """,
                        (project_id, interview_id),
                    ).fetchall()
                    if row["sequence_no"] is not None
                ]

            normalized, repair_log = normalize_output(payload.raw_text)
            parsed = parse_output(
                normalized,
                input_numbers,
                require_code_status=payload.prompt_version == "stage1/v2",
            )
            status = "needs_review" if parsed["invalid_values"] or parsed["missing_numbers"] else "parsed"

            row = conn.execute(
                """
                INSERT INTO stage1_model_pastes (
                    project_id, stage_version_id, interview_id, bundle_id,
                    bundle_index, attempt_no, prompt_version, raw_text,
                    normalized_text, raw_sha256, repair_log, parsed_payload,
                    validation_report, status
                )
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                RETURNING id
                """,
                (
                    project_id,
                    version_id,
                    interview_id,
                    payload.bundle_id,
                    bundle_index,
                    payload.attempt_no,
                    payload.prompt_version,
                    payload.raw_text,
                    normalized,
                    raw_hash,
                    Jsonb(repair_log),
                    Jsonb(parsed),
                    Jsonb({
                        "input_numbers": input_numbers,
                        "missing_numbers": parsed["missing_numbers"],
                        "fabricated_numbers": parsed["fabricated_numbers"],
                        "duplicate_numbers": parsed["duplicate_numbers"],
                        "invalid_values": parsed["invalid_values"],
                        "probable_incomplete": parsed["probable_incomplete"],
                    }),
                    status,
                ),
            ).fetchone()
            paste_id = row["id"]

        paste = conn.execute(
            """
            SELECT *
            FROM stage1_model_pastes
            WHERE id=%s AND project_id=%s
            """,
            (paste_id, project_id),
        ).fetchone()

        return {
            "paste_id": str(paste["id"]),
            "duplicate": bool(existing_duplicate),
            "raw_text": paste["raw_text"],
            "normalized_text": paste["normalized_text"],
            "repair_log": paste["repair_log"],
            "parsed_payload": paste["parsed_payload"],
            "validation_report": paste["validation_report"],
            "status": paste["status"],
            "created_at": paste["created_at"],
        }


@app.post("/projects/{project_id}/versions/{version_id}/stage1-pastes/{paste_id}/confirm")
def confirm_stage1_manual_paste(
    project_id: UUID,
    version_id: UUID,
    paste_id: UUID,
    payload: Stage1PasteConfirm,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        version, interview_id = get_stage1_version(conn, project_id, version_id)
        if version["status"] not in ("draft", "under_review"):
            raise HTTPException(409, "Approved or locked Stage 1 versions cannot be changed")

        paste = conn.execute(
            """
            SELECT *
            FROM stage1_model_pastes
            WHERE id=%s AND project_id=%s
              AND stage_version_id=%s AND interview_id=%s
            """,
            (paste_id, project_id, version_id, interview_id),
        ).fetchone()
        if not paste:
            raise HTTPException(404, "Paste not found")

        concepts = conn.execute(
            """
            SELECT
                c.id, c.sequence_no, c.concept_text,
                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'category', ic.code_text
                        )
                        ORDER BY ic.code_text
                    )
                    FROM concept_code_links ccl
                    JOIN initial_codes ic
                      ON ic.id=ccl.code_id
                     AND ic.project_id=ccl.project_id
                    WHERE ccl.project_id=c.project_id
                      AND ccl.concept_id=c.id
                ), '[]'::jsonb) AS original_categories
            FROM meaningful_concepts c
            WHERE c.project_id=%s AND c.interview_id=%s
            ORDER BY c.sequence_no
            """,
            (project_id, interview_id),
        ).fetchall()

        block_map = {
            int(block["number"]): block
            for block in (paste["parsed_payload"].get("blocks") or [])
        }
        replaced_count = 0
        skipped_conflicts = []

        bundle_numbers = None
        if paste["bundle_id"]:
            bundle_row = conn.execute(
                """
                SELECT concept_numbers
                FROM stage1_review_bundles
                WHERE id=%s AND project_id=%s
                """,
                (paste["bundle_id"], project_id),
            ).fetchone()
            if bundle_row:
                bundle_numbers = {
                    int(number)
                    for number in (bundle_row["concept_numbers"] or [])
                }

        for concept in concepts:
            number = int(concept["sequence_no"]) if concept["sequence_no"] is not None else None
            if bundle_numbers is not None and number not in bundle_numbers:
                continue
            if not number or number not in block_map:
                model_status = "not_reviewed"
                proposed_text = None
                proposed_category = None
                reason = "این مفهوم در خروجی بررسی نشده یا پاسخ ناقص است."
                unknown = False
            else:
                block = block_map[number]
                code = block["code"]
                text = block["concept"]
                if code == "UNSURE":
                    model_status = "unsure"
                    proposed_category = None
                    unknown = False
                elif code == "UNKNOWN" or block["needs_review"]:
                    model_status = "needs_review"
                    proposed_category = None
                    unknown = True
                elif code == "SAME":
                    model_status = "unchanged"
                    proposed_category = canonical_paradigm_category(
                        concept["original_categories"][0].get("category")
                    ) if concept["original_categories"] else None
                    unknown = proposed_category is None
                else:
                    proposed_category = canonical_paradigm_category(code)
                    unknown = proposed_category is None
                    model_status = "suggested" if (
                        proposed_category
                        and proposed_category != canonical_paradigm_category(
                            concept["original_categories"][0].get("category")
                        )
                        or text not in (None, "SAME", "بدون تغییر")
                        and text != concept["concept_text"]
                    ) else "unchanged"

                proposed_text = (
                    concept["concept_text"]
                    if text in (None, "SAME", "بدون تغییر")
                    else text
                )
                reason = block["reason"] or "دلیل پیشنهاد در خروجی ثبت نشده است."

            original_category = (
                canonical_paradigm_category(
                    concept["original_categories"][0].get("category")
                )
                if concept["original_categories"]
                else None
            )

            existing = conn.execute(
                """
                SELECT id, updated_at
                FROM stage1_review_results
                WHERE project_id=%s AND stage_version_id=%s AND concept_id=%s
                """,
                (project_id, version_id, concept["id"]),
            ).fetchone()
            if existing and not payload.replacement_confirmed:
                skipped_conflicts.append(str(concept["id"]))
                continue

            conn.execute(
                """
                INSERT INTO stage1_review_results (
                    project_id, stage_version_id, interview_id, concept_id,
                    paste_id, bundle_id, concept_number,
                    original_concept_text, original_paradigm_category,
                    proposed_concept_text, proposed_paradigm_category,
                    proposal_reason, model_status, is_unknown, is_replaced,
                    replacement_source_paste_id, if_version
                )
                VALUES (
                    %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                )
                ON CONFLICT (stage_version_id, concept_id)
                DO UPDATE SET
                    paste_id=EXCLUDED.paste_id,
                    bundle_id=EXCLUDED.bundle_id,
                    proposed_concept_text=EXCLUDED.proposed_concept_text,
                    proposed_paradigm_category=EXCLUDED.proposed_paradigm_category,
                    proposal_reason=EXCLUDED.proposal_reason,
                    model_status=EXCLUDED.model_status,
                    is_unknown=EXCLUDED.is_unknown,
                    is_replaced=TRUE,
                    replacement_source_paste_id=EXCLUDED.paste_id,
                    researcher_decision='pending',
                    final_concept_text=NULL,
                    final_paradigm_category=NULL,
                    researcher_comment=NULL,
                    reviewed_by=NULL,
                    reviewed_at=NULL,
                    updated_at=NOW()
                """,
                (
                    project_id,
                    version_id,
                    interview_id,
                    concept["id"],
                    paste_id,
                    paste["bundle_id"],
                    number,
                    concept["concept_text"],
                    original_category,
                    proposed_text,
                    proposed_category,
                    reason,
                    model_status,
                    unknown,
                    False,
                    paste_id,
                    paste["id"],
                ),
            )
            if existing:
                replaced_count += 1

        write_audit(
            conn,
            project_id,
            "stage1_model_pastes",
            paste_id,
            "confirmed" if not skipped_conflicts else "confirmed_with_existing_results",
            payload.actor,
            {
                "replacement_confirmed": payload.replacement_confirmed,
                "replaced_count": replaced_count,
                "skipped_existing_result_ids": skipped_conflicts,
            },
        )
        return {
            "paste_id": str(paste_id),
            "replaced_count": replaced_count,
            "skipped_existing_result_ids": skipped_conflicts,
        }


@app.get("/projects/{project_id}/versions/{version_id}/stage1-review-results")
def get_stage1_manual_results(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        version, interview_id = get_stage1_version(conn, project_id, version_id)
        results = conn.execute(
            """
            SELECT r.*
            FROM stage1_review_results r
            WHERE r.project_id=%s
              AND r.stage_version_id=%s
              AND r.interview_id=%s
            ORDER BY r.concept_number
            """,
            (project_id, version_id, interview_id),
        ).fetchall()
        lock = conn.execute(
            """
            SELECT *
            FROM stage1_interview_locks
            WHERE project_id=%s AND stage_version_id=%s AND interview_id=%s
            """,
            (project_id, version_id, interview_id),
        ).fetchone()
        concepts = conn.execute(
            """
            SELECT id
            FROM meaningful_concepts
            WHERE project_id=%s AND interview_id=%s
            """,
            (project_id, interview_id),
        ).fetchall()
        result_by_id = {str(row["concept_id"]): row for row in results}
        complete = len(concepts) > 0
        for concept in concepts:
            row = result_by_id.get(str(concept["id"]))
            if not row:
                complete = False
                break
            if row["model_status"] in ("not_reviewed", "needs_review", "unsure"):
                complete = False
                break
            if row["researcher_decision"] == "pending":
                complete = False
                break
            if row["is_unknown"] or canonical_paradigm_category(
                row["final_paradigm_category"]
            ) is None:
                complete = False
                break
        return {
            "results": results,
            "lock": lock,
            "can_finalize": complete and (lock is None or lock["status"] != "locked"),
        }


@app.patch("/projects/{project_id}/stage1-review-results/{result_id}")
def decide_stage1_manual_result(
    project_id: UUID,
    result_id: UUID,
    payload: Stage1ResultDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        row = conn.execute(
            """
            SELECT r.*, sv.status AS version_status
            FROM stage1_review_results r
            JOIN stage_versions sv
              ON sv.id=r.stage_version_id AND sv.project_id=r.project_id
            WHERE r.id=%s AND r.project_id=%s
            """,
            (result_id, project_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Stage 1 review result not found")
        lock = conn.execute(
            """
            SELECT status
            FROM stage1_interview_locks
            WHERE project_id=%s AND stage_version_id=%s AND interview_id=%s
            """,
            (project_id, row["stage_version_id"], row["interview_id"]),
        ).fetchone()
        if lock and lock["status"] == "locked":
            raise HTTPException(409, "The interview is locked")
        if row["version_status"] not in ("draft", "under_review"):
            raise HTTPException(409, "Stage 1 is not editable")
        if payload.if_version is not None and payload.if_version != row["if_version"]:
            raise HTTPException(
                409,
                "Conflict detected; the review result changed while the form was open.",
            )

        final_text = row["original_concept_text"]
        final_category = canonical_paradigm_category(row["original_paradigm_category"])
        if payload.decision == "accepted_ai":
            if row["model_status"] in ("not_reviewed", "needs_review", "unsure"):
                raise HTTPException(400, "This result cannot accept an AI proposal")
            if row["is_unknown"]:
                raise HTTPException(400, "UNKNOWN code cannot be accepted")
            final_text = row["proposed_concept_text"] or row["original_concept_text"]
            final_category = canonical_paradigm_category(
                row["proposed_paradigm_category"]
            )
        elif payload.decision == "modified":
            if not payload.final_concept_text or not payload.final_concept_text.strip():
                raise HTTPException(400, "Final concept text cannot be empty")
            final_category = canonical_paradigm_category(
                payload.final_paradigm_category
            )
            if final_category is None:
                raise HTTPException(400, "Select one of the six valid paradigm positions")
            final_text = payload.final_concept_text.strip()
        elif payload.decision == "kept_original":
            final_category = canonical_paradigm_category(
                row["original_paradigm_category"]
            )
            if final_category is None:
                raise HTTPException(400, "Original category cannot be safely normalized")
        if final_category is None:
            raise HTTPException(400, "A valid final code is required")

        conn.execute(
            """
            UPDATE stage1_review_results
            SET researcher_decision=%s,
                final_concept_text=%s,
                final_paradigm_category=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                final_text,
                final_category,
                payload.comment,
                payload.researcher,
                result_id,
                project_id,
            ),
        )
        write_audit(
            conn,
            project_id,
            "stage1_review_results",
            result_id,
            f"researcher_decision_{payload.decision}",
            payload.researcher,
            {
                "final_concept_text": final_text,
                "final_paradigm_category": final_category,
                "comment": payload.comment,
            },
        )
        return {
            "id": str(result_id),
            "researcher_decision": payload.decision,
            "final_concept_text": final_text,
            "final_paradigm_category": final_category,
        }


@app.post("/projects/{project_id}/versions/{version_id}/stage1-lock")
def lock_stage1_interview(
    project_id: UUID,
    version_id: UUID,
    payload: Stage1UnlockRequest,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        version, interview_id = get_stage1_version(conn, project_id, version_id)
        if version["status"] not in ("draft", "under_review"):
            raise HTTPException(409, "Only editable Stage 1 versions can be finalized")
        concepts = conn.execute(
            """
            SELECT id
            FROM meaningful_concepts
            WHERE project_id=%s AND interview_id=%s
            """,
            (project_id, interview_id),
        ).fetchall()
        for concept in concepts:
            row = conn.execute(
                """
                SELECT *
                FROM stage1_review_results
                WHERE project_id=%s AND stage_version_id=%s
                  AND concept_id=%s
                """,
                (project_id, version_id, concept["id"]),
            ).fetchone()
            if not row:
                raise HTTPException(409, "Every concept must have a final decision")
            if row["model_status"] in ("not_reviewed", "needs_review", "unsure"):
                raise HTTPException(409, "Unreviewed or unresolved concepts cannot be finalized")
            if row["researcher_decision"] == "pending":
                raise HTTPException(409, "Every concept must have a researcher decision")
            if row["is_unknown"] or canonical_paradigm_category(
                row["final_paradigm_category"]
            ) is None:
                raise HTTPException(409, "A final UNKNOWN code cannot be locked")

        rows = conn.execute(
            """
            SELECT *
            FROM stage1_review_results
            WHERE project_id=%s AND stage_version_id=%s AND interview_id=%s
            ORDER BY concept_number
            """,
            (project_id, version_id, interview_id),
        ).fetchall()
        final_output = {
            "project_id": str(project_id),
            "stage_version_id": str(version_id),
            "interview_id": str(interview_id),
            "concept_results": [
                {
                    "concept_id": str(row["concept_id"]),
                    "concept_number": row["concept_number"],
                    "final_concept_text": row["final_concept_text"],
                    "final_paradigm_category": row["final_paradigm_category"],
                }
                for row in rows
            ],
        }
        final_hash = sha256(
            json.dumps(final_output, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()
        lock = conn.execute(
            """
            INSERT INTO stage1_interview_locks (
                project_id, stage_version_id, interview_id, status,
                locked_by, locked_at, final_output_hash, final_output
            )
            VALUES (%s,%s,%s,'locked',%s,NOW(),%s,%s)
            ON CONFLICT (stage_version_id, interview_id)
            DO UPDATE SET
                status='locked',
                locked_by=EXCLUDED.locked_by,
                locked_at=NOW(),
                final_output_hash=EXCLUDED.final_output_hash,
                final_output=EXCLUDED.final_output,
                updated_at=NOW()
            RETURNING *
            """,
            (
                project_id,
                version_id,
                interview_id,
                payload.researcher,
                final_hash,
                Jsonb(final_output),
            ),
        ).fetchone()
        conn.execute(
            """
            UPDATE stage_versions
            SET status='approved', approved_by=%s, approved_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (payload.researcher, version_id, project_id),
        )
        write_audit(
            conn,
            project_id,
            "stage1_interview_locks",
            lock["id"],
            "locked",
            payload.researcher,
            {"final_output_hash": final_hash},
        )
        return {
            "status": "locked",
            "stage_version_id": str(version_id),
            "interview_id": str(interview_id),
            "final_output_hash": final_hash,
        }


@app.post("/projects/{project_id}/versions/{version_id}/stage1-unlock")
def unlock_stage1_interview(
    project_id: UUID,
    version_id: UUID,
    payload: Stage1UnlockRequest,
):
    if not payload.reason.strip():
        raise HTTPException(400, "Unlock reason is required")
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        version, interview_id = get_stage1_version(conn, project_id, version_id)
        lock = conn.execute(
            """
            SELECT *
            FROM stage1_interview_locks
            WHERE project_id=%s AND stage_version_id=%s
              AND interview_id=%s AND status='locked'
            """,
            (project_id, version_id, interview_id),
        ).fetchone()
        if not lock:
            raise HTTPException(409, "Interview is not locked")
        conn.execute(
            """
            UPDATE stage1_interview_locks
            SET status='unlocked',
                unlock_reason=%s,
                unlocked_by=%s,
                unlocked_at=NOW(),
                previous_lock_hash=COALESCE(final_output_hash, previous_lock_hash),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (payload.reason, payload.researcher, lock["id"], project_id),
        )
        conn.execute(
            """
            UPDATE stage_versions
            SET status='under_review'
            WHERE id=%s AND project_id=%s
            """,
            (version_id, project_id),
        )
        write_audit(
            conn,
            project_id,
            "stage1_interview_locks",
            lock["id"],
            "unlocked",
            payload.researcher,
            {
                "reason": payload.reason,
                "previous_lock_hash": lock["final_output_hash"],
            },
        )
        return {
            "status": "unlocked",
            "stage_version_id": str(version_id),
            "interview_id": str(interview_id),
        }
# -------------------------

def get_ai_fernet():
    key = os.getenv("AI_ENCRYPTION_KEY")
    if not key:
        raise HTTPException(
            500,
            "کلید رمزنگاری هوش مصنوعی (AI_ENCRYPTION_KEY) در backend تنظیم نشده است.",
        )
    try:
        return Fernet(key.encode())
    except ValueError:
        raise HTTPException(
            500,
            "پیکربندی رمزنگاری هوش مصنوعی معتبر نیست.",
        )


def provider_error_message(error):
    messages = {
        "authentication": "کلید API معتبر نیست یا دسترسی لازم را ندارد.",
        "model": "مدل انتخاب‌شده معتبر نیست یا برای این حساب در دسترس نیست.",
        "quota": "سهمیه یا اعتبار حساب ارائه‌دهنده کافی نیست.",
        "rate_limit": "محدودیت نرخ درخواست ارائه‌دهنده اعمال شده است؛ بعداً دوباره تلاش کنید.",
        "provider_unavailable": "سرویس ارائه‌دهنده موقتاً در دسترس نیست.",
        "network": "ارتباط شبکه با ارائه‌دهنده برقرار نشد.",
        "invalid_response": "پاسخ ارائه‌دهنده قابل پردازش نبود.",
        "missing_api_key": "کلید API وارد یا ذخیره نشده است.",
        "unsupported_provider": "ارائه‌دهنده انتخاب‌شده پشتیبانی نمی‌شود.",
        "provider_rejected": "ارائه‌دهنده درخواست را نپذیرفت؛ مدل و تنظیمات را بررسی کنید.",
    }
    return messages.get(error.category, "آزمون اتصال ناموفق بود.")


@app.get("/settings/ai")
def get_ai_settings():
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT provider, model, updated_at
            FROM ai_settings
            WHERE id = 1
            """
        ).fetchone()

    if not row:
        return {
            "configured": False,
            "provider": None,
            "model": None,
            "has_api_key": False
        }

    return {
        "configured": True,
        "provider": row["provider"],
        "model": row["model"],
        "has_api_key": True,
        "updated_at": row["updated_at"]
    }


@app.put("/settings/ai")
def save_ai_settings(payload: AISettingsPayload):
    provider = payload.provider.strip().lower()
    model = payload.model.strip()

    if provider not in PROVIDERS:
        raise HTTPException(400, "ارائه‌دهنده انتخاب‌شده پشتیبانی نمی‌شود.")
    if provider not in {"groq", "openai"}:
        raise HTTPException(400, "فقط Groq و OpenAI قابل تنظیم هستند.")

    if not model:
        raise HTTPException(400, "شناسه مدل را وارد کنید.")

    supplied_key = (
        payload.api_key.get_secret_value().strip()
        if payload.api_key else ""
    )
    with get_db() as conn:
        existing = conn.execute(
            "SELECT encrypted_api_key FROM ai_settings WHERE id = 1"
        ).fetchone()

        if supplied_key:
            encrypted_key = get_ai_fernet().encrypt(
                supplied_key.encode()
            ).decode()
        elif existing:
            encrypted_key = existing["encrypted_api_key"]
        else:
            raise HTTPException(400, "برای راه‌اندازی اولیه، کلید API الزامی است.")

        conn.execute(
            """
            INSERT INTO ai_settings
                (id, provider, model, encrypted_api_key, updated_at)
            VALUES (1, %s, %s, %s, NOW())
            ON CONFLICT (id) DO UPDATE SET
                provider = EXCLUDED.provider,
                model = EXCLUDED.model,
                encrypted_api_key = EXCLUDED.encrypted_api_key,
                updated_at = NOW()
            """,
            (provider, model, encrypted_key)
        )

    return {
        "saved": True,
        "provider": provider,
        "model": model,
        "has_api_key": True
    }


@app.post("/settings/ai/test")
def test_ai_settings(payload: AISettingsTestPayload | None = None):
    payload = payload or AISettingsTestPayload()
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT provider, model, encrypted_api_key
            FROM ai_settings
            WHERE id = 1
            """
        ).fetchone()

    try:
        supplied_key = (
            payload.api_key.get_secret_value().strip()
            if payload.api_key else ""
        )
        if supplied_key:
            api_key = supplied_key
        elif row:
            api_key = get_ai_fernet().decrypt(
                row["encrypted_api_key"].encode()
            ).decode()
        else:
            raise HTTPException(400, "کلید API را وارد و ذخیره کنید یا برای آزمون وارد نمایید.")

        provider = (
            payload.provider or (row["provider"] if row else "")
        ).strip().lower()
        model = (payload.model or (row["model"] if row else "")).strip()
        if provider not in {"groq", "openai"}:
            raise HTTPException(400, "ارائه‌دهنده باید Groq یا OpenAI باشد.")
        if not model:
            raise HTTPException(400, "شناسه مدل را وارد کنید.")

        chat(
            provider=provider,
            model=model,
            api_key=api_key,
            messages=[
                {
                    "role": "user",
                    "content": "Reply with the single word OK.",
                }
            ],
            temperature=0,
        )

        return {
            "success": True,
            "provider": provider,
            "model": model,
        }

    except InvalidToken:
        raise HTTPException(
            500,
            "کلید ذخیره‌شده قابل رمزگشایی نیست؛ پیکربندی رمزنگاری را بررسی کنید.",
        )
    except HTTPException:
        raise
    except ProviderError as error:
        raise HTTPException(502, provider_error_message(error)) from None


@app.delete("/settings/ai")
def delete_ai_settings():
    with get_db() as conn:
        conn.execute("DELETE FROM ai_settings WHERE id = 1")
    return {"deleted": True, "configured": False, "has_api_key": False}


# -------------------------
# Stage 2: Axial coding proposals
# -------------------------


@app.get("/projects/{project_id}/versions/{version_id}/axial-coding")
def get_axial_coding(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        proposal = conn.execute(
            """
            SELECT
                p.*,
                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'category_id', c.id,
                            'item_type', c.item_type,
                            'parent_item_id', c.parent_item_id,
                            'category_type', c.category_type,
                            'approved_category_type', c.approved_category_type,
                            'proposed_text', c.proposed_text,
                            'description', c.description,
                            'abstraction_level', c.abstraction_level,
                            'source_concept_ids', c.source_concept_ids,
                            'source_code_ids', c.source_code_ids,
                            'source_code_links', c.source_code_links,
                            'evidence_links', c.evidence_links,
                            'ai_assessment', c.ai_assessment,
                            'ai_status', c.ai_status,
                            'paradigm_ai_status', c.paradigm_ai_status,
                            'paradigm_ai_assessment', c.paradigm_ai_assessment,
                            'paradigm_decision', c.paradigm_decision,
                            'paradigm_researcher_comment', c.paradigm_researcher_comment,
                            'paradigm_reviewed_by', c.paradigm_reviewed_by,
                            'paradigm_reviewed_at', c.paradigm_reviewed_at,
                            'researcher_decision', c.researcher_decision,
                            'approved_text', c.approved_text,
                            'researcher_comment', c.researcher_comment,
                            'reviewed_by', c.reviewed_by,
                            'reviewed_at', c.reviewed_at
                        )
                        ORDER BY c.abstraction_level, c.item_type, c.proposed_text
                    )
                    FROM axial_coding_categories c
                    WHERE c.project_id=p.project_id
                      AND c.proposal_id=p.id
                ), '[]'::jsonb) AS categories
                ,
                COALESCE((
                    SELECT jsonb_agg(
                        jsonb_build_object(
                            'id', u.id,
                            'concept_id', u.concept_id,
                            'source_code_ids', u.source_code_ids,
                            'reason', u.reason,
                            'evidence_links', u.evidence_links,
                            'ai_status', u.ai_status,
                            'researcher_decision', u.researcher_decision,
                            'researcher_comment', u.researcher_comment,
                            'reviewed_by', u.reviewed_by,
                            'reviewed_at', u.reviewed_at
                        )
                        ORDER BY u.concept_id
                    )
                    FROM axial_coding_unassigned_inputs u
                    WHERE u.project_id=p.project_id
                      AND u.proposal_id=p.id
                ), '[]'::jsonb) AS unassigned_inputs,
                (
                    SELECT jsonb_build_object(
                        'category_count', COUNT(*) FILTER (
                            WHERE c.item_type='category'
                        ),
                        'subcategory_count', COUNT(*) FILTER (
                            WHERE c.item_type='subcategory'
                        ),
                        'property_count', COUNT(*) FILTER (
                            WHERE c.item_type='property'
                        ),
                        'dimension_count', COUNT(*) FILTER (
                            WHERE c.item_type='dimension'
                        ),
                        'pending_item_decisions', COUNT(*) FILTER (
                            WHERE c.researcher_decision='pending'
                        ),
                        'pending_paradigm_decisions', COUNT(*) FILTER (
                            WHERE c.item_type='category'
                              AND c.paradigm_decision='pending'
                        )
                    )
                    FROM axial_coding_categories c
                    WHERE c.project_id=p.project_id
                      AND c.proposal_id=p.id
                ) AS item_summary,
                (
                    SELECT jsonb_build_object(
                        'unassigned_count', COUNT(*),
                        'pending_unassigned_decisions', COUNT(*) FILTER (
                            WHERE u.researcher_decision='pending'
                        )
                    )
                    FROM axial_coding_unassigned_inputs u
                    WHERE u.project_id=p.project_id
                      AND u.proposal_id=p.id
                ) AS unassigned_summary
            FROM axial_coding_proposals p
            WHERE p.project_id=%s
              AND p.stage_version_id=%s
            """,
            (project_id, version_id),
        ).fetchone()
        if not proposal:
            raise HTTPException(404, "Stage 2 axial coding proposal not found")
        proposal["summary"] = {
            **(proposal.pop("item_summary") or {}),
            **(proposal.pop("unassigned_summary") or {}),
        }
        return proposal


@app.patch(
    "/projects/{project_id}/axial-coding/{proposal_id}/decision"
)
def decide_axial_proposal(
    project_id: UUID,
    proposal_id: UUID,
    payload: AxialProposalDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        proposal = conn.execute(
            """
            SELECT p.*, sv.status AS version_status
            FROM axial_coding_proposals p
            JOIN stage_versions sv
              ON sv.id=p.stage_version_id
             AND sv.project_id=p.project_id
            WHERE p.id=%s
              AND p.project_id=%s
            FOR UPDATE OF p, sv
            """,
            (proposal_id, project_id),
        ).fetchone()
        if not proposal:
            raise HTTPException(404, "Axial coding proposal not found")
        if proposal["version_status"] == "approved":
            raise HTTPException(409, "Approved Stage 2 versions cannot be changed")

        approved = payload.approved_central_phenomenon
        if payload.decision == "modified" and (
            not approved or not approved.strip()
        ):
            raise HTTPException(
                400,
                "Approved central phenomenon is required for modified decisions",
            )
        if payload.decision == "accepted":
            approved = proposal["central_phenomenon"]
        if payload.decision in ("needs_discussion", "rejected"):
            approved = None

        conn.execute(
            """
            UPDATE axial_coding_proposals
            SET researcher_decision=%s,
                approved_central_phenomenon=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                approved,
                payload.comment,
                payload.researcher,
                proposal_id,
                project_id,
            ),
        )
        write_audit(
            conn,
            project_id,
            "axial_coding_proposal",
            proposal_id,
            "central_phenomenon_decision",
            payload.researcher,
            {
                "decision": payload.decision,
                "approved_central_phenomenon": approved,
                "comment": payload.comment,
            },
        )
        return {
            "status": "saved",
            "proposal_id": proposal_id,
            "decision": payload.decision,
            "approved_central_phenomenon": approved,
        }


@app.patch(
    "/projects/{project_id}/axial-coding/categories/{category_id}/decision"
)
def decide_axial_category(
    project_id: UUID,
    category_id: UUID,
    payload: AxialCategoryDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        category = conn.execute(
            """
            SELECT c.*, sv.status AS version_status
            FROM axial_coding_categories c
            JOIN axial_coding_proposals p
              ON p.id=c.proposal_id
             AND p.project_id=c.project_id
            JOIN stage_versions sv
              ON sv.id=p.stage_version_id
             AND sv.project_id=p.project_id
            WHERE c.id=%s
              AND c.project_id=%s
            FOR UPDATE OF c, sv
            """,
            (category_id, project_id),
        ).fetchone()
        if not category:
            raise HTTPException(404, "Axial coding category not found")
        if category["version_status"] == "approved":
            raise HTTPException(409, "Approved Stage 2 versions cannot be changed")

        approved = payload.approved_text
        if payload.decision == "accepted":
            approved = category["proposed_text"]
        if payload.decision == "modified" and (
            not approved or not approved.strip()
        ):
            raise HTTPException(
                400,
                "Approved text is required for modified decisions",
            )
        if payload.decision in ("needs_discussion", "rejected"):
            approved = None

        conn.execute(
            """
            UPDATE axial_coding_categories
            SET researcher_decision=%s,
                approved_text=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                approved,
                payload.comment,
                payload.researcher,
                category_id,
                project_id,
            ),
        )
        write_audit(
            conn,
            project_id,
            "axial_coding_item",
            category_id,
            "item_text_decision",
            payload.researcher,
            {
                "decision": payload.decision,
                "approved_text": approved,
                "comment": payload.comment,
            },
        )
        return {
            "status": "saved",
            "category_id": category_id,
            "decision": payload.decision,
            "approved_text": approved,
        }


@app.patch(
    "/projects/{project_id}/axial-coding/items/{item_id}/classification"
)
def decide_axial_paradigm_classification(
    project_id: UUID,
    item_id: UUID,
    payload: AxialParadigmDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        item = conn.execute(
            """
            SELECT c.*, sv.status AS version_status
            FROM axial_coding_categories c
            JOIN axial_coding_proposals p
              ON p.id=c.proposal_id
             AND p.project_id=c.project_id
            JOIN stage_versions sv
              ON sv.id=p.stage_version_id
             AND sv.project_id=p.project_id
            WHERE c.id=%s
              AND c.project_id=%s
              AND c.item_type='category'
            FOR UPDATE OF c, sv
            """,
            (item_id, project_id),
        ).fetchone()
        if not item:
            raise HTTPException(404, "Axial category not found")
        if item["version_status"] == "approved":
            raise HTTPException(409, "Approved Stage 2 versions cannot be changed")

        approved_category_type = payload.approved_category_type
        if payload.decision == "accepted":
            approved_category_type = item["category_type"]
            if approved_category_type is None:
                raise HTTPException(
                    400,
                    "A proposed paradigm category is required before accepting it",
                )
        elif payload.decision == "modified" and approved_category_type is None:
            raise HTTPException(
                400,
                "An approved paradigm category is required for modified decisions",
            )
        elif payload.decision in ("needs_discussion", "rejected"):
            approved_category_type = None

        conn.execute(
            """
            UPDATE axial_coding_categories
            SET paradigm_decision=%s,
                approved_category_type=%s,
                paradigm_researcher_comment=%s,
                paradigm_reviewed_by=%s,
                paradigm_reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                approved_category_type,
                payload.comment,
                payload.researcher,
                item_id,
                project_id,
            ),
        )
        write_audit(
            conn,
            project_id,
            "axial_coding_item",
            item_id,
            "paradigm_classification_decision",
            payload.researcher,
            {
                "decision": payload.decision,
                "proposed_category_type": item["category_type"],
                "approved_category_type": approved_category_type,
                "comment": payload.comment,
            },
        )
        return {
            "status": "saved",
            "item_id": item_id,
            "decision": payload.decision,
            "approved_category_type": approved_category_type,
        }


@app.patch(
    "/projects/{project_id}/axial-coding/unassigned/{unassigned_id}/decision"
)
def decide_axial_unassigned_input(
    project_id: UUID,
    unassigned_id: UUID,
    payload: AxialUnassignedDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        unassigned = conn.execute(
            """
            SELECT u.*, sv.status AS version_status
            FROM axial_coding_unassigned_inputs u
            JOIN axial_coding_proposals p
              ON p.id=u.proposal_id
             AND p.project_id=u.project_id
            JOIN stage_versions sv
              ON sv.id=p.stage_version_id
             AND sv.project_id=p.project_id
            WHERE u.id=%s AND u.project_id=%s
            FOR UPDATE OF u, sv
            """,
            (unassigned_id, project_id),
        ).fetchone()
        if not unassigned:
            raise HTTPException(404, "Unassigned input not found")
        if unassigned["version_status"] == "approved":
            raise HTTPException(409, "Approved Stage 2 versions cannot be changed")

        conn.execute(
            """
            UPDATE axial_coding_unassigned_inputs
            SET researcher_decision=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                payload.comment,
                payload.researcher,
                unassigned_id,
                project_id,
            ),
        )
        write_audit(
            conn,
            project_id,
            "axial_coding_unassigned_input",
            unassigned_id,
            "unassigned_input_decision",
            payload.researcher,
            {
                "decision": payload.decision,
                "reason": unassigned["reason"],
                "comment": payload.comment,
            },
        )
        return {
            "status": "saved",
            "unassigned_id": unassigned_id,
            "decision": payload.decision,
        }


PARADIGM_CATEGORY_TYPES = {
    "causal-conditions": "causal_conditions",
    "contextual-conditions": "context",
    "intervening-conditions": "intervening_conditions",
    "action-interaction-strategies": "action_interaction",
    "consequences": "consequences",
}


def get_paradigm_repository(
    conn,
    project_id: UUID,
    category_type: str,
    version_id: UUID | None = None,
):
    sql = """
        SELECT
            r.category_id,
            r.category_type,
            r.repository_text,
            r.proposal_id,
            r.interview_id,
            r.stage_version_id,
            r.source_concept_ids,
            r.evidence_links,
            r.category_decision,
            r.proposal_decision,
            r.approved_central_phenomenon
        FROM paradigm_repository_items r
        WHERE r.project_id=%s
          AND r.category_type=%s
    """
    params = [project_id, category_type]
    if version_id is not None:
        sql += " AND r.stage_version_id=%s"
        params.append(version_id)
    sql += """
        ORDER BY r.interview_id::text, r.category_id::text
    """
    return conn.execute(sql, tuple(params)).fetchall()


@app.get("/projects/{project_id}/paradigm-repositories")
def get_paradigm_repositories(
    project_id: UUID,
    version_id: UUID | None = None,
):
    with get_db() as conn:
        require_project(conn, project_id)
        if version_id is not None:
            version = conn.execute(
                """
                SELECT id
                FROM stage_versions
                WHERE id=%s AND project_id=%s AND stage_number=2
                """,
                (version_id, project_id),
            ).fetchone()
            if not version:
                raise HTTPException(
                    404,
                    "Stage 2 version not found",
                )

        repositories = {}
        for public_name, category_type in PARADIGM_CATEGORY_TYPES.items():
            repositories[public_name] = get_paradigm_repository(
                conn,
                project_id,
                category_type,
                version_id,
            )
        return {
            "project_id": project_id,
            "version_id": version_id,
            "repositories": repositories,
        }


@app.get(
    "/projects/{project_id}/paradigm-repositories/{repository_name}"
)
def get_paradigm_repository_endpoint(
    project_id: UUID,
    repository_name: str,
    version_id: UUID | None = None,
):
    category_type = PARADIGM_CATEGORY_TYPES.get(repository_name)
    if not category_type:
        raise HTTPException(404, "Paradigm repository not found")

    with get_db() as conn:
        require_project(conn, project_id)
        if version_id is not None:
            version = conn.execute(
                """
                SELECT id
                FROM stage_versions
                WHERE id=%s AND project_id=%s AND stage_number=2
                """,
                (version_id, project_id),
            ).fetchone()
            if not version:
                raise HTTPException(404, "Stage 2 version not found")

        return {
            "project_id": project_id,
            "version_id": version_id,
            "repository": repository_name,
            "category_type": category_type,
            "items": get_paradigm_repository(
                conn,
                project_id,
                category_type,
                version_id,
            ),
        }


# -------------------------
# Phase 4: Category development
# -------------------------


@app.get("/projects/{project_id}/versions/{version_id}/categories")
def get_category_development(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        items = conn.execute(
            """
            SELECT *
            FROM category_development_items
            WHERE project_id=%s AND stage_version_id=%s
            ORDER BY item_type, abstraction_level, name
            """,
            (project_id, version_id),
        ).fetchall()
        return {"project_id": project_id, "version_id": version_id, "items": items}


@app.get("/projects/{project_id}/versions/{version_id}/categories/{item_id}")
def get_category_detail(project_id: UUID, version_id: UUID, item_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        item = conn.execute(
            """
            SELECT *
            FROM category_development_items
            WHERE id=%s AND project_id=%s AND stage_version_id=%s
            """,
            (item_id, project_id, version_id),
        ).fetchone()
        if not item:
            raise HTTPException(404, "Category development item not found")
        return item


@app.patch("/projects/{project_id}/categories/{item_id}/decision")
def decide_category_item(project_id: UUID, item_id: UUID, payload: CategoryDecision):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        item = conn.execute(
            """
            SELECT c.*, sv.status AS version_status
            FROM category_development_items c
            JOIN stage_versions sv
              ON sv.id=c.stage_version_id AND sv.project_id=c.project_id
            WHERE c.id=%s AND c.project_id=%s
            FOR UPDATE OF c, sv
            """,
            (item_id, project_id),
        ).fetchone()
        if not item:
            raise HTTPException(404, "Category development item not found")
        if item["version_status"] == "approved":
            raise HTTPException(409, "Approved Phase 4 versions cannot be changed")
        if payload.decision == "modified" and (
            not payload.approved_name or not payload.approved_name.strip()
        ):
            raise HTTPException(400, "Approved name is required for modified decisions")
        approved_name = payload.approved_name if payload.decision == "modified" else (
            item["name"] if payload.decision == "accepted" else None
        )
        approved_description = payload.approved_description if payload.decision == "modified" else (
            item["description"] if payload.decision == "accepted" else None
        )
        conn.execute(
            """
            UPDATE category_development_items
            SET researcher_decision=%s, approved_name=%s,
                approved_description=%s, researcher_comment=%s,
                reviewed_by=%s, reviewed_at=NOW(), updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision, approved_name, approved_description,
                payload.comment, payload.researcher, item_id, project_id,
            ),
        )
        return {"status": "saved", "item_id": item_id, "decision": payload.decision}


@app.get("/projects/{project_id}/versions/{version_id}/merge-proposals")
def get_merge_proposals(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        rows = conn.execute(
            """
            SELECT *
            FROM category_merge_proposals
            WHERE project_id=%s AND stage_version_id=%s
            ORDER BY created_at, id
            """,
            (project_id, version_id),
        ).fetchall()
        return {"project_id": project_id, "version_id": version_id, "items": rows}


@app.get("/projects/{project_id}/versions/{version_id}/merge-history")
def get_merge_history(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        rows = conn.execute(
            """
            SELECT *
            FROM category_merge_history
            WHERE project_id=%s AND stage_version_id=%s
            ORDER BY created_at, id
            """,
            (project_id, version_id),
        ).fetchall()
        return {"project_id": project_id, "version_id": version_id, "items": rows}


@app.patch("/projects/{project_id}/merge-proposals/{proposal_id}/decision")
def decide_merge_proposal(project_id: UUID, proposal_id: UUID, payload: MergeDecision):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        proposal = conn.execute(
            """
            SELECT m.*, sv.status AS version_status
            FROM category_merge_proposals m
            JOIN stage_versions sv
              ON sv.id=m.stage_version_id AND sv.project_id=m.project_id
            WHERE m.id=%s AND m.project_id=%s
            FOR UPDATE OF m, sv
            """,
            (proposal_id, project_id),
        ).fetchone()
        if not proposal:
            raise HTTPException(404, "Merge proposal not found")
        if proposal["version_status"] == "approved":
            raise HTTPException(409, "Approved Phase 4 versions cannot be changed")
        if proposal["researcher_decision"] != "pending":
            raise HTTPException(409, "Merge proposal has already been reviewed")

        result_category_id = None
        if payload.decision == "approved":
            existing_outcome = conn.execute(
                """
                SELECT id
                FROM category_merge_outcomes
                WHERE proposal_id=%s
                """,
                (proposal_id,),
            ).fetchone()
            if existing_outcome:
                raise HTTPException(409, "Approved merge outcome already exists")

            requested_source_ids = list(dict.fromkeys(
                str(item) for item in proposal["source_category_ids"]
            ))
            if len(requested_source_ids) != len(proposal["source_category_ids"]):
                raise HTTPException(409, "Merge proposal contains duplicate source categories")
            source_categories = conn.execute(
                """
                SELECT
                    c.id AS category_id,
                    c.source_concept_ids,
                    c.evidence_links,
                    c.researcher_decision AS category_decision,
                    p.id AS source_proposal_id,
                    p.stage_version_id AS source_phase2_version_id,
                    p.interview_id,
                    p.researcher_decision AS proposal_decision
                FROM axial_coding_categories c
                JOIN axial_coding_proposals p
                  ON p.id=c.proposal_id
                 AND p.project_id=c.project_id
                WHERE c.project_id=%s
                  AND c.id = ANY(%s)
                  AND c.researcher_decision IN ('accepted','modified')
                  AND p.researcher_decision IN ('accepted','modified')
                FOR UPDATE OF c, p
                """,
                (
                    project_id,
                    requested_source_ids,
                ),
            ).fetchall()
            if (
                len(source_categories) != len(requested_source_ids)
                or len({str(row["source_phase2_version_id"]) for row in source_categories}) != 1
                or len({str(row["interview_id"]) for row in source_categories}) != 1
            ):
                raise HTTPException(
                    409,
                    "Merge requires all source categories approved in the same Phase 2 version",
                )
            source_concept_ids = list(dict.fromkeys(
                str(concept_id)
                for row in source_categories
                for concept_id in (row["source_concept_ids"] or [])
            ))
            evidence_references = [
                {
                    "source_category_id": str(row["category_id"]),
                    "source_phase2_version_id": str(row["source_phase2_version_id"]),
                    "source_proposal_id": str(row["source_proposal_id"]),
                    "interview_id": str(row["interview_id"]),
                    "evidence_links": row["evidence_links"],
                }
                for row in source_categories
            ]
            result_row = conn.execute(
                """
                INSERT INTO category_development_items
                    (project_id, stage_version_id, item_type,
                     name, description, source_concept_ids,
                     source_category_ids, source_evidence,
                     ai_status, researcher_decision,
                     approved_name, approved_description,
                     reviewed_by, researcher_comment, reviewed_at)
                VALUES (
                    %s,%s,'category',%s,%s,%s,%s,%s,
                    'pending','accepted',%s,%s,%s,%s,NOW()
                )
                ON CONFLICT (stage_version_id, item_type, name)
                DO UPDATE SET updated_at=NOW()
                WHERE category_development_items.researcher_decision='accepted'
                RETURNING id
                """,
                (
                    project_id,
                    proposal["stage_version_id"],
                    f"Merged category proposal {proposal_id}",
                    proposal["rationale"],
                    source_concept_ids,
                    [str(item) for item in proposal["source_category_ids"]],
                    Jsonb(evidence_references),
                    f"Merged category proposal {proposal_id}",
                    proposal["rationale"],
                    payload.researcher,
                    payload.comment,
                ),
            ).fetchone()
            if not result_row:
                raise HTTPException(
                    409,
                    "Approved merge outcome already exists",
                )
            result_category_id = result_row["id"]
            conn.execute(
                """
                UPDATE category_merge_proposals
                SET result_category_id=%s
                WHERE id=%s AND project_id=%s
                """,
                (result_category_id, proposal_id, project_id),
            )
            conn.execute(
                """
                INSERT INTO category_merge_outcomes
                    (project_id, stage_version_id, proposal_id,
                     result_category_id, source_category_ids,
                     source_concept_ids, evidence_references,
                     interview_id, source_phase2_version_ids,
                     source_proposal_ids, source_category_evidence)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    project_id,
                    proposal["stage_version_id"],
                    proposal_id,
                    result_category_id,
                    [str(item) for item in proposal["source_category_ids"]],
                    source_concept_ids,
                    Jsonb(evidence_references),
                    (
                        str(source_categories[0]["interview_id"])
                        if len({str(row["interview_id"]) for row in source_categories}) == 1
                        else None
                    ),
                    list(dict.fromkeys(
                        str(row["source_phase2_version_id"])
                        for row in source_categories
                    )),
                    list(dict.fromkeys(
                        str(row["source_proposal_id"])
                        for row in source_categories
                    )),
                    Jsonb(evidence_references),
                ),
            )
        conn.execute(
            """
            UPDATE category_merge_proposals
            SET researcher_decision=%s, reviewed_by=%s,
                researcher_comment=%s, reviewed_at=NOW(), updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                payload.researcher,
                payload.comment,
                proposal_id,
                project_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO category_merge_history
                (project_id, stage_version_id, proposal_id, action,
                 source_category_ids, result_category_id, actor, comment)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                project_id, proposal["stage_version_id"], proposal_id,
                payload.decision, proposal["source_category_ids"],
                result_category_id, payload.researcher, payload.comment,
            ),
        )
        return {"status": "saved", "proposal_id": proposal_id, "decision": payload.decision}


# -------------------------
# Phase 5: Theoretical integration
# -------------------------


def validate_phase5_relationship_evidence(
    conn,
    project_id,
    proposal,
    evidence_items,
):
    if not evidence_items:
        raise HTTPException(
            409,
            "A relationship requires valid supporting evidence",
        )

    endpoint_category_ids = [
        proposal["source_category_id"],
        proposal["target_category_id"],
    ]
    categories = conn.execute(
        """
        SELECT id, stage_version_id, source_concept_ids, source_evidence
        FROM category_development_items
        WHERE project_id=%s
          AND id = ANY(%s)
          AND researcher_decision IN ('accepted','modified')
        """,
        (project_id, [str(item) for item in endpoint_category_ids]),
    ).fetchall()
    if len(categories) != 2:
        raise HTTPException(
            409,
            "Relationship endpoints are missing or not approved",
        )
    if len({
        str(row["stage_version_id"])
        for row in categories
    }) != 1 or categories[0]["stage_version_id"] != proposal["source_phase4_version_id"]:
        raise HTTPException(
            409,
            "Relationship endpoints do not belong to the exact Phase 4 version",
        )

    for evidence in evidence_items:
        evidence_id = evidence if isinstance(evidence, dict) else evidence.model_dump(mode="json")
        concept_id = evidence_id.get("concept_id")
        passage_id = evidence_id.get("passage_id")
        quote = evidence_id.get("evidence_quote")
        interview_id = evidence_id.get("interview_id")
        if not concept_id or not passage_id or not quote:
            raise HTTPException(409, "Evidence reference is incomplete")

        valid = conn.execute(
            """
            SELECT 1
            FROM concept_evidence_links cel
            JOIN source_passages sp
              ON sp.id=cel.passage_id
             AND sp.project_id=cel.project_id
            WHERE cel.project_id=%s
              AND cel.concept_id=%s
              AND cel.passage_id=%s
              AND sp.passage_text LIKE %s
              AND (%s::uuid IS NULL OR sp.interview_id=%s::uuid)
            """,
            (
                project_id,
                concept_id,
                passage_id,
                f"%{quote}%",
                interview_id,
                interview_id,
            ),
        ).fetchone()
        if not valid:
            raise HTTPException(
                409,
                "Evidence reference is missing or unrelated to the endpoint categories",
            )


def run_phase5_coherence_checks(conn, project_id, model):
    categories = conn.execute(
        """
        SELECT id, name, source_concept_ids
        FROM category_development_items
        WHERE project_id=%s
          AND stage_version_id=%s
          AND item_type='category'
          AND researcher_decision IN ('accepted','modified')
        """,
        (project_id, model["source_phase4_version_id"]),
    ).fetchall()
    relationships = conn.execute(
        """
        SELECT *
        FROM theoretical_model_relationships
        WHERE project_id=%s AND model_id=%s
        """,
        (project_id, model["id"]),
    ).fetchall()

    findings = []
    if not model["core_category_id"]:
        findings.append({
            "finding_type": "missing_core_category",
            "severity": "error",
            "title": "Missing core category",
            "description": "The model has no approved core category.",
        })

    connected = set()
    for relationship in relationships:
        source = str(relationship["source_category_id"])
        target = str(relationship["target_category_id"])
        connected.add(source)
        connected.add(target)
        if not relationship["supporting_evidence"]:
            findings.append({
                "finding_type": "unsupported_relationship",
                "severity": "error",
                "title": f"Unsupported relationship {relationship['id']}",
                "description": "The relationship has no supporting evidence.",
            })
        if relationship["contradicting_evidence"]:
            findings.append({
                "finding_type": "contradictory_relationship",
                "severity": "warning",
                "title": f"Contradictory evidence {relationship['id']}",
                "description": "The relationship has contradictory evidence requiring review.",
            })

    for category in categories:
        if str(category["id"]) not in connected:
            findings.append({
                "finding_type": "disconnected_category",
                "severity": "warning",
                "title": f"Disconnected category {category['name']}",
                "description": "The approved category is not connected by an approved relationship.",
            })
        if not category["source_concept_ids"]:
            findings.append({
                "finding_type": "missing_category_evidence",
                "severity": "error",
                "title": f"Missing evidence {category['name']}",
                "description": "The category has no source concepts.",
            })

    if not categories:
        findings.append({
            "finding_type": "missing_paradigm_categories",
            "severity": "error",
            "title": "Missing paradigm categories",
            "description": "The model has no approved Phase 4 categories.",
        })

    return findings


@app.get("/projects/{project_id}/versions/{version_id}/theoretical-proposals")
def get_theoretical_proposals(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        relationships = conn.execute(
            """
            SELECT *
            FROM theoretical_relationship_proposals
            WHERE project_id=%s
              AND theoretical_model_version_id IN (
                  SELECT id FROM theoretical_models
                  WHERE project_id=%s AND stage_version_id=%s
              )
            ORDER BY created_at, id
            """,
            (project_id, project_id, version_id),
        ).fetchall()
        core_categories = conn.execute(
            """
            SELECT *
            FROM core_category_proposals
            WHERE project_id=%s
              AND theoretical_model_version_id IN (
                  SELECT id FROM theoretical_models
                  WHERE project_id=%s AND stage_version_id=%s
              )
            ORDER BY created_at, id
            """,
            (project_id, project_id, version_id),
        ).fetchall()
        return {
            "project_id": project_id,
            "version_id": version_id,
            "relationships": relationships,
            "core_categories": core_categories,
        }


@app.patch(
    "/projects/{project_id}/theoretical-relationships/{proposal_id}/decision"
)
def decide_theoretical_relationship(
    project_id: UUID,
    proposal_id: UUID,
    payload: RelationshipDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        proposal = conn.execute(
            """
            SELECT r.*, m.status AS model_status
            FROM theoretical_relationship_proposals r
            JOIN theoretical_models m
              ON m.id=r.theoretical_model_version_id
             AND m.project_id=r.project_id
            WHERE r.id=%s AND r.project_id=%s
            FOR UPDATE OF r, m
            """,
            (proposal_id, project_id),
        ).fetchone()
        if not proposal:
            raise HTTPException(404, "Relationship proposal not found")
        if proposal["model_status"] == "approved":
            raise HTTPException(409, "Approved theoretical models cannot be changed")
        if proposal["researcher_decision"] != "pending":
            raise HTTPException(409, "Relationship proposal has already been reviewed")

        if payload.decision in ("accepted", "modified"):
            validate_phase5_relationship_evidence(
                conn,
                project_id,
                proposal,
                proposal["supporting_evidence"] or [],
            )

        conn.execute(
            """
            UPDATE theoretical_relationship_proposals
            SET researcher_decision=%s,
                approved_relationship_type=%s,
                approved_direction=%s,
                approved_rationale=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                payload.approved_relationship_type,
                payload.approved_direction,
                payload.approved_rationale,
                payload.comment,
                payload.researcher,
                proposal_id,
                project_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO theoretical_relationship_decision_events
                (project_id, proposal_id, decision,
                 approved_relationship_type, approved_direction,
                 approved_rationale, comment, actor)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                project_id,
                proposal_id,
                payload.decision,
                payload.approved_relationship_type,
                payload.approved_direction,
                payload.approved_rationale,
                payload.comment,
                payload.researcher,
            ),
        )
        return {"status": "saved", "proposal_id": proposal_id, "decision": payload.decision}


@app.patch(
    "/projects/{project_id}/theoretical-core-categories/{proposal_id}/decision"
)
def decide_core_category(
    project_id: UUID,
    proposal_id: UUID,
    payload: CoreCategoryDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        proposal = conn.execute(
            """
            SELECT c.*, m.status AS model_status
            FROM core_category_proposals c
            JOIN theoretical_models m
              ON m.id=c.theoretical_model_version_id
             AND m.project_id=c.project_id
            WHERE c.id=%s AND c.project_id=%s
            FOR UPDATE OF c, m
            """,
            (proposal_id, project_id),
        ).fetchone()
        if not proposal:
            raise HTTPException(404, "Core category proposal not found")
        if proposal["model_status"] == "approved":
            raise HTTPException(409, "Approved theoretical models cannot be changed")
        if proposal["researcher_decision"] != "pending":
            raise HTTPException(409, "Core category proposal has already been reviewed")
        if payload.decision == "replaced":
            if not payload.replacement_category_id:
                raise HTTPException(400, "Replacement category ID is required")
            replacement = conn.execute(
                """
                SELECT id
                FROM category_development_items
                WHERE id=%s
                  AND project_id=%s
                  AND stage_version_id=%s
                  AND item_type='category'
                  AND researcher_decision IN ('accepted','modified')
                """,
                (
                    payload.replacement_category_id,
                    project_id,
                    proposal["source_phase4_version_id"],
                ),
            ).fetchone()
            if not replacement:
                raise HTTPException(409, "Replacement category is not approved")

        conn.execute(
            """
            UPDATE core_category_proposals
            SET researcher_decision=%s,
                replacement_category_id=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                payload.replacement_category_id,
                payload.comment,
                payload.researcher,
                proposal_id,
                project_id,
            ),
        )
        selected_category_id = (
            payload.replacement_category_id
            if payload.decision == "replaced"
            else proposal["category_id"]
            if payload.decision == "accepted"
            else None
        )
        if selected_category_id:
            conn.execute(
                """
                UPDATE theoretical_models
                SET core_category_id=%s,
                    updated_at=NOW()
                WHERE id=%s
                  AND project_id=%s
                  AND status <> 'approved'
                """,
                (
                    selected_category_id,
                    proposal["theoretical_model_version_id"],
                    project_id,
                ),
            )
        conn.execute(
            """
            INSERT INTO core_category_decision_events
                (project_id, proposal_id, decision,
                 category_id, replacement_category_id, comment, actor)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                project_id,
                proposal_id,
                payload.decision,
                proposal["category_id"],
                payload.replacement_category_id,
                payload.comment,
                payload.researcher,
            ),
        )
        return {"status": "saved", "proposal_id": proposal_id, "decision": payload.decision}


@app.post(
    "/projects/{project_id}/versions/{version_id}/theoretical-models",
    status_code=201,
)
def create_theoretical_model(
    project_id: UUID,
    version_id: UUID,
    payload: ModelCreate,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        stage5 = conn.execute(
            """
            SELECT id, status, scope_key
            FROM stage_versions
            WHERE id=%s AND project_id=%s AND stage_number=5
            FOR UPDATE
            """,
            (version_id, project_id),
        ).fetchone()
        if not stage5:
            raise HTTPException(404, "Phase 5 stage version not found")
        if stage5["status"] == "approved":
            raise HTTPException(409, "Approved theoretical model versions cannot be changed")
        phase4 = conn.execute(
            """
            SELECT id
            FROM stage_versions
            WHERE id=%s AND project_id=%s
              AND stage_number=4 AND status='approved'
            """,
            (payload.source_phase4_version_id, project_id),
        ).fetchone()
        if not phase4:
            raise HTTPException(409, "Approved Phase 4 version is required")
        if payload.core_category_id:
            core = conn.execute(
                """
                SELECT id
                FROM category_development_items
                WHERE id=%s AND project_id=%s
                  AND stage_version_id=%s AND item_type='category'
                  AND researcher_decision IN ('accepted','modified')
                """,
                (payload.core_category_id, project_id, payload.source_phase4_version_id),
            ).fetchone()
            if not core:
                raise HTTPException(409, "Core category is not approved")
            core_proposal = conn.execute(
                """
                SELECT id
                FROM core_category_proposals
                WHERE project_id=%s
                  AND source_phase4_version_id=%s
                  AND category_id=%s
                  AND researcher_decision='accepted'
                LIMIT 1
                """,
                (
                    project_id,
                    payload.source_phase4_version_id,
                    payload.core_category_id,
                ),
            ).fetchone()
            if not core_proposal:
                replacement = conn.execute(
                    """
                    SELECT id
                    FROM core_category_proposals
                    WHERE project_id=%s
                      AND source_phase4_version_id=%s
                      AND researcher_decision='replaced'
                      AND replacement_category_id=%s
                    LIMIT 1
                    """,
                    (
                        project_id,
                        payload.source_phase4_version_id,
                        payload.core_category_id,
                    ),
                ).fetchone()
                if not replacement:
                    raise HTTPException(
                        409,
                        "Core category has not been explicitly approved",
                    )

        next_number = conn.execute(
            """
            SELECT COALESCE(MAX(version_number),0)+1 AS next_number
            FROM theoretical_models
            WHERE project_id=%s AND stage_version_id=%s
            """,
            (project_id, version_id),
        ).fetchone()["next_number"]

        categories = conn.execute(
            """
            SELECT id, name, description, source_concept_ids,
                   source_category_ids, source_evidence
            FROM category_development_items
            WHERE project_id=%s
              AND stage_version_id=%s
              AND item_type='category'
              AND researcher_decision IN ('accepted','modified')
            ORDER BY name
            """,
            (project_id, payload.source_phase4_version_id),
        ).fetchall()

        relationships = conn.execute(
            """
            SELECT id, source_category_id, target_category_id,
                   researcher_decision,
                   source_phase4_version_id,
                   approved_relationship_type, relationship_type,
                   approved_direction, direction,
                   approved_rationale, rationale,
                   supporting_evidence, contradicting_evidence, confidence
            FROM theoretical_relationship_proposals
            WHERE project_id=%s
              AND source_phase4_version_id=%s
              AND researcher_decision IN ('accepted','modified')
            ORDER BY created_at, id
            """,
            (project_id, payload.source_phase4_version_id),
        ).fetchall()

        model_categories = [
            {
                "category_id": str(row["id"]),
                "name": row["name"],
                "description": row["description"],
                "source_concept_ids": [str(item) for item in row["source_concept_ids"]],
                "source_category_ids": [str(item) for item in row["source_category_ids"]],
                "source_evidence": row["source_evidence"],
            }
            for row in categories
        ]
        for row in relationships:
            if row["source_phase4_version_id"] != payload.source_phase4_version_id:
                raise HTTPException(
                    409,
                    "A relationship belongs to a different Phase 4 version",
                )
            if not row["supporting_evidence"]:
                raise HTTPException(
                    409,
                    "A relationship has missing supporting evidence",
                )
        model_relationships = [
            {
                "relationship_id": str(row["id"]),
                "source_category_id": str(row["source_category_id"]),
                "target_category_id": str(row["target_category_id"]),
                "relationship_type": row["approved_relationship_type"] or row["relationship_type"],
                "direction": row["approved_direction"] or row["direction"],
                "rationale": row["approved_rationale"] or row["rationale"],
                "supporting_evidence": row["supporting_evidence"],
                "contradicting_evidence": row["contradicting_evidence"],
                "confidence": float(row["confidence"]),
            }
            for row in relationships
        ]
        model_json = {
            "project_id": str(project_id),
            "stage_version_id": str(version_id),
            "source_phase4_version_id": str(payload.source_phase4_version_id),
            "core_category_id": str(payload.core_category_id) if payload.core_category_id else None,
            "categories": model_categories,
            "relationships": model_relationships,
        }

        mermaid_lines = ["flowchart TD"]
        for category in model_categories:
            safe_name = str(category["category_id"]).replace("-", "_")
            mermaid_lines.append(
                f'    {safe_name}["{category["name"].replace("\"", "")}"]'
            )
        for relationship in model_relationships:
            source = str(relationship["source_category_id"]).replace("-", "_")
            target = str(relationship["target_category_id"]).replace("-", "_")
            label = str(relationship["relationship_type"]).replace("\"", "")
            mermaid_lines.append(f"    {source} -->|{label}| {target}")

        model = conn.execute(
            """
            INSERT INTO theoretical_models
                (project_id, stage_version_id, source_phase4_version_id,
                 version_number, status, model_json, mermaid_source,
                 core_category_id, created_by)
            VALUES (%s,%s,%s,%s,'draft',%s,%s,%s,%s)
            RETURNING id, version_number, status
            """,
            (
                project_id,
                version_id,
                payload.source_phase4_version_id,
                next_number,
                Jsonb(model_json),
                "\n".join(mermaid_lines),
                payload.core_category_id,
                payload.created_by,
            ),
        ).fetchone()

        for relationship in relationships:
            conn.execute(
                """
                INSERT INTO theoretical_model_relationships
                    (project_id, model_id, relationship_proposal_id,
                     source_category_id, target_category_id,
                     relationship_type, direction, rationale,
                     supporting_evidence, contradicting_evidence, confidence)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (model_id, relationship_proposal_id)
                DO NOTHING
                """,
                (
                    project_id,
                    model["id"],
                    relationship["id"],
                    relationship["source_category_id"],
                    relationship["target_category_id"],
                    relationship["approved_relationship_type"] or relationship["relationship_type"],
                    relationship["approved_direction"] or relationship["direction"],
                    relationship["approved_rationale"] or relationship["rationale"],
                    relationship["supporting_evidence"],
                    relationship["contradicting_evidence"],
                    relationship["confidence"],
                ),
            )

        conn.execute(
            """
            INSERT INTO theoretical_model_events
                (project_id, model_id, action, actor, details)
            VALUES (%s,%s,'created',%s,%s)
            """,
            (
                project_id,
                model["id"],
                payload.created_by,
                Jsonb({"source_phase4_version_id": str(payload.source_phase4_version_id)}),
            ),
        )
        return {
            "model_id": model["id"],
            "version_number": model["version_number"],
            "status": model["status"],
            "model_json": model_json,
            "mermaid_source": "\n".join(mermaid_lines),
        }


@app.get("/projects/{project_id}/theoretical-models")
def list_theoretical_models(project_id: UUID, version_id: UUID | None = None):
    with get_db() as conn:
        require_project(conn, project_id)
        sql = """
            SELECT *
            FROM theoretical_models
            WHERE project_id=%s
        """
        params = [project_id]
        if version_id is not None:
            sql += " AND stage_version_id=%s"
            params.append(version_id)
        sql += " ORDER BY version_number DESC"
        return conn.execute(sql, tuple(params)).fetchall()


@app.get("/projects/{project_id}/theoretical-models/{model_id}")
def get_theoretical_model(project_id: UUID, model_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        model = conn.execute(
            """
            SELECT *
            FROM theoretical_models
            WHERE id=%s AND project_id=%s
            """,
            (model_id, project_id),
        ).fetchone()
        if not model:
            raise HTTPException(404, "Theoretical model not found")
        relationships = conn.execute(
            """
            SELECT *
            FROM theoretical_model_relationships
            WHERE model_id=%s AND project_id=%s
            ORDER BY created_at, id
            """,
            (model_id, project_id),
        ).fetchall()
        findings = conn.execute(
            """
            SELECT *
            FROM theoretical_coherence_findings
            WHERE model_id=%s AND project_id=%s
            ORDER BY severity, title
            """,
            (model_id, project_id),
        ).fetchall()
        model["relationships"] = relationships
        model["coherence_findings"] = findings
        return model


@app.get("/projects/{project_id}/theoretical-models/{model_id}/json")
def get_theoretical_model_json(project_id: UUID, model_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        model = conn.execute(
            """
            SELECT model_json
            FROM theoretical_models
            WHERE id=%s AND project_id=%s
              AND status='approved'
            """,
            (model_id, project_id),
        ).fetchone()
        if not model:
            raise HTTPException(404, "Approved theoretical model JSON not found")
        return model["model_json"]


@app.get("/projects/{project_id}/theoretical-models/{model_id}/mermaid")
def get_theoretical_model_mermaid(project_id: UUID, model_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        model = conn.execute(
            """
            SELECT mermaid_source
            FROM theoretical_models
            WHERE id=%s AND project_id=%s
              AND status='approved'
            """,
            (model_id, project_id),
        ).fetchone()
        if not model:
            raise HTTPException(404, "Approved theoretical Mermaid model not found")
        return {"mermaid": model["mermaid_source"]}


def run_phase5_coherence_checks(conn, project_id, model):
    findings = []

    if not model["core_category_id"]:
        findings.append({
            "finding_type": "missing_core_category",
            "severity": "error",
            "title": "Missing core category",
            "description": "The model has no approved core category.",
        })
    else:
        core = conn.execute(
            """
            SELECT id, researcher_decision
            FROM category_development_items
            WHERE id=%s AND project_id=%s
              AND stage_version_id=%s
              AND item_type='category'
            """,
            (
                model["core_category_id"],
                project_id,
                model["source_phase4_version_id"],
            ),
        ).fetchone()
        if not core or core["researcher_decision"] not in ("accepted", "modified"):
            findings.append({
                "finding_type": "invalid_core_category",
                "severity": "error",
                "title": "Invalid core category",
                "description": "The core category is missing or not approved.",
            })

    categories = conn.execute(
        """
        SELECT id, name, source_concept_ids
        FROM category_development_items
        WHERE project_id=%s
          AND stage_version_id=%s
          AND item_type='category'
          AND researcher_decision IN ('accepted','modified')
        """,
        (project_id, model["source_phase4_version_id"]),
    ).fetchall()
    relationships = conn.execute(
        """
        SELECT *
        FROM theoretical_model_relationships
        WHERE project_id=%s AND model_id=%s
        """,
        (project_id, model["id"]),
    ).fetchall()

    connected = set()
    for relationship in relationships:
        source = str(relationship["source_category_id"])
        target = str(relationship["target_category_id"])
        connected.add(source)
        connected.add(target)
        if not relationship["supporting_evidence"]:
            findings.append({
                "finding_type": "unsupported_relationship",
                "severity": "error",
                "title": f"Unsupported relationship {relationship['id']}",
                "description": "The relationship has no supporting evidence.",
            })
        if relationship["contradicting_evidence"]:
            findings.append({
                "finding_type": "contradictory_relationship",
                "severity": "warning",
                "title": f"Contradictory evidence {relationship['id']}",
                "description": "Contradictory evidence requires researcher review.",
            })

    for category in categories:
        if str(category["id"]) not in connected:
            findings.append({
                "finding_type": "disconnected_category",
                "severity": "warning",
                "title": f"Disconnected category {category['name']}",
                "description": "The approved category is not connected by a relationship.",
            })
        if not category["source_concept_ids"]:
            findings.append({
                "finding_type": "missing_category_evidence",
                "severity": "error",
                "title": f"Missing evidence {category['name']}",
                "description": "The category has no source concepts.",
            })

    if not categories:
        findings.append({
            "finding_type": "missing_paradigm_categories",
            "severity": "error",
            "title": "Missing paradigm categories",
            "description": "The model has no approved Phase 4 categories.",
        })

    return findings


def persist_phase5_coherence_findings(conn, project_id, model):
    findings = run_phase5_coherence_checks(conn, project_id, model)
    for finding in findings:
        conn.execute(
            """
            INSERT INTO theoretical_coherence_findings
                (project_id, model_id, finding_type, severity,
                 title, description, evidence_references)
            VALUES (%s,%s,%s,%s,%s,%s,'[]'::jsonb)
            ON CONFLICT (model_id, finding_type, title)
            DO UPDATE SET
                severity=EXCLUDED.severity,
                description=EXCLUDED.description,
                updated_at=NOW()
            WHERE theoretical_coherence_findings.researcher_decision='pending'
            """,
            (
                project_id,
                model["id"],
                finding["finding_type"],
                finding["severity"],
                finding["title"],
                finding["description"],
            ),
        )
    return findings


@app.patch("/projects/{project_id}/theoretical-models/{model_id}/decision")
def decide_theoretical_model(
    project_id: UUID,
    model_id: UUID,
    payload: Phase5ModelDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        model = conn.execute(
            """
            SELECT *
            FROM theoretical_models
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (model_id, project_id),
        ).fetchone()
        if not model:
            raise HTTPException(404, "Theoretical model not found")
        if model["status"] == "approved":
            raise HTTPException(409, "The theoretical model is already approved")

        if payload.decision == "approved":
            findings = persist_phase5_coherence_findings(conn, project_id, model)
            blocking = [
                finding
                for finding in findings
                if finding["severity"] == "error"
            ]
            unresolved_contradictions = conn.execute(
                """
                SELECT id
                FROM theoretical_coherence_findings
                WHERE model_id=%s
                  AND project_id=%s
                  AND finding_type='contradictory_relationship'
                  AND researcher_decision='pending'
                LIMIT 1
                """,
                (model_id, project_id),
            ).fetchone()
            if unresolved_contradictions:
                blocking.append({
                    "finding_type": "contradictory_relationship",
                    "severity": "warning",
                })
            if blocking:
                raise HTTPException(
                    409,
                    "Theoretical model approval is blocked by coherence findings",
                )

        conn.execute(
            """
            UPDATE theoretical_models
            SET status=%s,
                approved_by=CASE WHEN %s='approved' THEN %s ELSE approved_by END,
                approved_at=CASE WHEN %s='approved' THEN NOW() ELSE approved_at END,
                rejected_by=CASE WHEN %s='rejected' THEN %s ELSE rejected_by END,
                rejected_at=CASE WHEN %s='rejected' THEN NOW() ELSE rejected_at END,
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                payload.decision,
                payload.researcher,
                payload.decision,
                payload.decision,
                payload.researcher,
                payload.decision,
                model_id,
                project_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO theoretical_model_events
                (project_id, model_id, action, actor, details)
            VALUES (%s,%s,%s,%s,%s)
            """,
            (
                project_id,
                model_id,
                payload.decision,
                payload.researcher,
                Jsonb({"comment": payload.comment}),
            ),
        )
        return {"status": payload.decision, "model_id": model_id}


@app.patch(
    "/projects/{project_id}/theoretical-coherence-findings/{finding_id}/decision"
)
def decide_coherence_finding(
    project_id: UUID,
    finding_id: UUID,
    payload: CoherenceDecision,
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)
        finding = conn.execute(
            """
            SELECT f.*, m.status AS model_status
            FROM theoretical_coherence_findings f
            JOIN theoretical_models m
              ON m.id=f.model_id AND m.project_id=f.project_id
            WHERE f.id=%s AND f.project_id=%s
            FOR UPDATE OF f, m
            """,
            (finding_id, project_id),
        ).fetchone()
        if not finding:
            raise HTTPException(404, "Coherence finding not found")
        if finding["model_status"] == "approved":
            raise HTTPException(409, "Approved theoretical models cannot be changed")
        conn.execute(
            """
            UPDATE theoretical_coherence_findings
            SET researcher_decision=%s,
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                payload.decision,
                payload.comment,
                payload.researcher,
                finding_id,
                project_id,
            ),
        )
        return {"status": "saved", "finding_id": finding_id, "decision": payload.decision}


# -------------------------
# Analysis Job Engine - Initial API
# -------------------------

def load_stage2_preflight(conn, project_id, stage_version_id, interview_id):
    version = conn.execute(
        """
        SELECT id, scope_key, status
        FROM stage_versions
        WHERE id=%s
          AND project_id=%s
          AND stage_number=2
        """,
        (stage_version_id, project_id),
    ).fetchone()
    if not version:
        raise HTTPException(404, "Stage 2 version not found")
    if version["scope_key"] != f"interview:{interview_id}":
        raise HTTPException(400, "Interview ID does not match the Stage 2 version")
    if version["status"] not in ("draft", "under_review"):
        raise HTTPException(409, "Only draft or under-review versions can be processed")

    stage1_version = conn.execute(
        """
        SELECT id
        FROM stage_versions
        WHERE project_id=%s
          AND stage_number=1
          AND scope_key=%s
          AND status='approved'
        ORDER BY version_number DESC
        LIMIT 1
        """,
        (project_id, f"interview:{interview_id}"),
    ).fetchone()
    if not stage1_version:
        raise HTTPException(
            409,
            "Stage 1 must be approved for this interview before Stage 2",
        )

    try:
        concepts = load_stage2_concepts(
            conn,
            project_id,
            interview_id,
            stage1_version["id"],
        )
    except ValueError as error:
        raise HTTPException(409, str(error)) from error

    interview = conn.execute(
        """
        SELECT id, interview_code, title
        FROM interviews
        WHERE id=%s AND project_id=%s
        """,
        (interview_id, project_id),
    ).fetchone()
    if not interview:
        raise HTTPException(404, "Interview not found in this project")

    passages = conn.execute(
        """
        SELECT id, source_key, passage_text, sequence_no
        FROM source_passages
        WHERE project_id=%s AND interview_id=%s
        ORDER BY sequence_no, id
        """,
        (project_id, interview_id),
    ).fetchall()
    if not passages:
        raise HTTPException(409, "Interview transcript passages are missing")

    codes_by_id = {}
    for concept in concepts:
        for code in concept.get("codes") or []:
            code_id = str(code["id"])
            entry = codes_by_id.setdefault(
                code_id,
                {
                    "id": code_id,
                    "code_text": code["code_text"],
                    "description": code.get("description"),
                    "concept_ids": [],
                    "concept_source_keys": [],
                },
            )
            entry["concept_ids"].append(str(concept["id"]))
            entry["concept_source_keys"].append(concept["source_key"])

    return {
        "stage1_version_id": stage1_version["id"],
        "interview": interview,
        "passages": passages,
        "concepts": concepts,
        "codes": list(codes_by_id.values()),
    }


@app.get("/projects/{project_id}/versions/{version_id}/stage2-input")
def get_stage2_input_preview(
    project_id: UUID,
    version_id: UUID,
    interview_id: UUID,
):
    with get_db() as conn:
        require_project(conn, project_id)
        preflight = load_stage2_preflight(
            conn,
            project_id,
            version_id,
            interview_id,
        )
        return {
            "project_id": project_id,
            "stage_version_id": version_id,
            "stage1_version_id": preflight["stage1_version_id"],
            "interview_id": interview_id,
            "passage_count": len(preflight["passages"]),
            "concept_count": len(preflight["concepts"]),
            "code_count": len(preflight["codes"]),
            "codes": preflight["codes"],
        }


@app.post("/projects/{project_id}/analysis-jobs", status_code=201)
def create_analysis_job(project_id: UUID, payload: Stage1JobCreate):
    with get_db() as conn:
        require_project(conn, project_id, active=True)

        version = conn.execute(
            """
            SELECT id, stage_number, scope_key, status
            FROM stage_versions
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (payload.stage_version_id, project_id)
        ).fetchone()

        if not version:
            raise HTTPException(404, "Stage version not found")

        if version["stage_number"] not in (1, 2, 4, 5):
            raise HTTPException(400, "Only Stage 1, 2, 4 and 5 jobs are enabled")

        expected_scope = (
            "project"
            if version["stage_number"] in (4, 5)
            else f"interview:{payload.interview_id}"
        )

        if version["scope_key"] != expected_scope:
            raise HTTPException(
                400, "Interview ID does not match the stage version scope"
            )

        if version["status"] not in ("draft", "under_review"):
            raise HTTPException(
                409, "Only draft or under-review versions can be processed"
            )

        active_job = conn.execute(
            """
            SELECT id FROM analysis_jobs
            WHERE project_id=%s
              AND stage_version_id=%s
              AND status IN ('queued', 'running', 'paused')
            LIMIT 1
            """,
            (project_id, payload.stage_version_id)
        ).fetchone()

        if active_job:
            raise HTTPException(
                409, f"An active job already exists: {active_job['id']}"
            )

        ai_settings = conn.execute(
            """
            SELECT provider, model
            FROM ai_settings
            WHERE id=1
            """
        ).fetchone()

        if not ai_settings:
            raise HTTPException(409, "AI provider is not configured")

        stage2_preflight = None
        if version["stage_number"] == 1:
            concepts = conn.execute(
            """
            SELECT id
            FROM meaningful_concepts
            WHERE project_id=%s AND interview_id=%s
            ORDER BY sequence_no, id
            """,
            (project_id, payload.interview_id)
        ).fetchall()

            if not concepts:
                raise HTTPException(409, "This interview has no concepts")
            concept_ids = [str(row["id"]) for row in concepts]
        elif version["stage_number"] == 2:
            stage2_preflight = load_stage2_preflight(
                conn,
                project_id,
                payload.stage_version_id,
                payload.interview_id,
            )
            eligible_code_ids = {
                UUID(str(code["id"]))
                for code in stage2_preflight["codes"]
            }
            if len(payload.approved_code_ids) != len(set(payload.approved_code_ids)):
                raise HTTPException(400, "Confirmed code IDs must be unique")
            if not set(payload.approved_code_ids).issubset(eligible_code_ids):
                raise HTTPException(
                    400,
                    "Confirmed codes must be linked to approved Stage 1 concepts",
                )
            concept_ids = [
                str(concept["id"])
                for concept in stage2_preflight["concepts"]
            ]
        elif version["stage_number"] == 4:
            repository_items = conn.execute(
                """
                SELECT category_id, source_concept_ids
                FROM paradigm_repository_items
                WHERE project_id=%s
                ORDER BY category_id
                """,
                (project_id,),
            ).fetchall()
            if not repository_items:
                raise HTTPException(
                    409,
                    "Phase 4 requires approved Phase 3 repository items",
                )
            concept_ids = []
            for repository_item in repository_items:
                concept_ids.extend(
                    str(concept_id)
                    for concept_id in (repository_item["source_concept_ids"] or [])
                )
            concept_ids = list(dict.fromkeys(concept_ids))
        else:
            phase4_version = conn.execute(
                """
                SELECT id
                FROM stage_versions
                WHERE project_id=%s
                  AND stage_number=4
                  AND scope_key='project'
                  AND status='approved'
                ORDER BY version_number DESC
                LIMIT 1
                """,
                (project_id,),
            ).fetchone()
            if not phase4_version:
                raise HTTPException(
                    409,
                    "Phase 4 must be approved before Phase 5",
                )
            categories = conn.execute(
                """
                SELECT id
                FROM category_development_items
                WHERE project_id=%s
                  AND stage_version_id=%s
                  AND item_type='category'
                  AND researcher_decision IN ('accepted','modified')
                ORDER BY id
                """,
                (project_id, phase4_version["id"]),
            ).fetchall()
            if not categories:
                raise HTTPException(
                    409,
                    "Phase 5 requires approved Phase 4 categories",
                )
            concept_ids = [str(row["id"]) for row in categories]

        batch_size = payload.batch_size

        batches = (
            [concept_ids]
            if version["stage_number"] == 2
            else [
                concept_ids[i:i + batch_size]
                for i in range(0, len(concept_ids), batch_size)
            ]
        )

        job = conn.execute(
            """
            INSERT INTO analysis_jobs
            (
                project_id, stage_version_id, stage_number,
                interview_id, status, run_mode,
                provider, model_name, prompt_version,
                parameters, total_batches
            )
            VALUES (
                %s, %s, %s, %s, 'queued', 'test',
                %s, %s, %s, %s, %s
            )
            RETURNING id, status, total_batches, provider, model_name
            """,
            (
                project_id,
                payload.stage_version_id,
                version["stage_number"],
                payload.interview_id if version["stage_number"] in (1, 2) else None,
                ai_settings["provider"],
                ai_settings["model"],
                (
                    "stage4-1.0"
                    if version["stage_number"] == 4
                    else "stage5-1.0"
                    if version["stage_number"] == 5
                    else "stage2-2.0"
                    if version["stage_number"] == 2
                    else "stage1-2.0"
                ),
                Jsonb({
                    "batch_size": batch_size,
                    "concept_count": len(concept_ids),
                    "stage_number": version["stage_number"],
                    "code_count": (
                        len(payload.approved_code_ids)
                        if version["stage_number"] == 2
                        else None
                    ),
                }),
                len(batches)
            )
        ).fetchone()

        if stage2_preflight is not None:
            selected_code_ids = {
                str(code_id) for code_id in payload.approved_code_ids
            }
            selected_concepts = []
            for concept in stage2_preflight["concepts"]:
                selected_concepts.append({
                    **concept,
                    "codes": [
                        code
                        for code in (concept.get("codes") or [])
                        if str(code["id"]) in selected_code_ids
                    ],
                })
            passages = [
                {
                    "id": str(passage["id"]),
                    "source_key": passage["source_key"],
                    "passage_text": passage["passage_text"],
                    "sequence_no": passage["sequence_no"],
                }
                for passage in stage2_preflight["passages"]
            ]
            input_snapshot = {
                "interview": {
                    "id": str(stage2_preflight["interview"]["id"]),
                    "interview_code": stage2_preflight["interview"]["interview_code"],
                    "title": stage2_preflight["interview"]["title"],
                },
                "stage1_version_id": str(stage2_preflight["stage1_version_id"]),
                "interview_text": "\n".join(
                    f"[{passage['source_key']}] {passage['passage_text']}"
                    for passage in passages
                ),
                "passages": passages,
                "concepts": selected_concepts,
                "approved_code_ids": sorted(selected_code_ids),
            }
            conn.execute(
                """
                INSERT INTO stage2_analysis_input_snapshots
                    (analysis_job_id, project_id, stage1_version_id,
                     interview_id, confirmed_by, source_concept_ids,
                     source_code_ids, source_passage_ids, input_snapshot)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    job["id"],
                    project_id,
                    stage2_preflight["stage1_version_id"],
                    payload.interview_id,
                    payload.actor,
                    [str(concept["id"]) for concept in selected_concepts],
                    sorted(selected_code_ids),
                    [str(passage["id"]) for passage in passages],
                    Jsonb(json.loads(json.dumps(input_snapshot, default=str))),
                ),
            )

        for index, batch_concept_ids in enumerate(batches, start=1):
            conn.execute(
                """
                INSERT INTO analysis_batches
                (
                    job_id, batch_index, status,
                    input_payload, provider, model_name,
                    prompt_version
                )
                VALUES (%s, %s, 'queued', %s, %s, %s, %s)
                """,
                (
                    job["id"],
                    index,
                    Jsonb({"concept_ids": batch_concept_ids}),
                    ai_settings["provider"],
                    ai_settings["model"],
                    (
                        "stage4-1.0"
                        if version["stage_number"] == 4
                        else "stage5-1.0"
                        if version["stage_number"] == 5
                        else "stage2-2.0"
                        if version["stage_number"] == 2
                        else "stage1-2.0"
                    )
                )
            )

        write_audit(
            conn,
            project_id,
            "analysis_job",
            job["id"],
            "created",
            payload.actor,
            {
                "stage_number": version["stage_number"],
                "interview_id": str(payload.interview_id),
                "concept_count": len(concept_ids),
                "batch_count": len(batches),
                "confirmed_code_ids": (
                    sorted(str(code_id) for code_id in payload.approved_code_ids)
                    if version["stage_number"] == 2
                    else []
                ),
            }
        )

        return {
            "job_id": job["id"],
            "status": job["status"],
            "run_mode": "TEST",
            "stage_number": version["stage_number"],
            "interview_id": payload.interview_id,
            "concept_count": len(concept_ids),
            "code_count": (
                len(payload.approved_code_ids)
                if version["stage_number"] == 2
                else None
            ),
            "total_batches": job["total_batches"],
            "batch_size": batch_size,
            "provider": job["provider"],
            "model": job["model_name"]
        }


def analysis_job_payload(conn, project_id: UUID, job_id: UUID):
    job = conn.execute(
        """
        SELECT *
        FROM analysis_jobs
        WHERE id=%s AND project_id=%s
        """,
        (job_id, project_id)
    ).fetchone()
    if not job:
        raise HTTPException(404, "Analysis job not found")

    batches = conn.execute(
        """
        SELECT
            id, batch_index, status, attempt_count,
            max_attempts, input_payload, parsed_response, error_message,
            next_retry_at, started_at, finished_at
        FROM analysis_batches
        WHERE job_id=%s
        ORDER BY batch_index
        """,
        (job_id,)
    ).fetchall()
    batch_counts = {
        "queued": sum(1 for batch in batches if batch["status"] == "queued"),
        "running": sum(1 for batch in batches if batch["status"] == "running"),
        "completed": sum(1 for batch in batches if batch["status"] == "completed"),
        "failed": sum(1 for batch in batches if batch["status"] == "failed"),
    }
    return {
        "job": job,
        "batches": batches,
        "progress": {
            "total": len(batches),
            **batch_counts,
            "percent": (
                round(batch_counts["completed"] * 100 / len(batches), 2)
                if batches else 100.0
            )
        }
    }


@app.get("/projects/{project_id}/versions/{version_id}/active-analysis-job")
def get_active_analysis_job(project_id: UUID, version_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        version = conn.execute(
            """
            SELECT id FROM stage_versions
            WHERE id=%s AND project_id=%s
            """,
            (version_id, project_id),
        ).fetchone()
        if not version:
            raise HTTPException(404, "Stage version not found")

        active_job = conn.execute(
            """
            SELECT id
            FROM analysis_jobs
            WHERE project_id=%s
              AND stage_version_id=%s
              AND status IN ('queued', 'running', 'paused')
            ORDER BY updated_at DESC
            LIMIT 1
            """,
            (project_id, version_id),
        ).fetchone()
        if not active_job:
            return None
        return analysis_job_payload(conn, project_id, active_job["id"])


@app.get("/projects/{project_id}/analysis-jobs/{job_id}")
def get_analysis_job(project_id: UUID, job_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)
        return analysis_job_payload(conn, project_id, job_id)


# -------------------------
# Analysis Job Execution
# TEST mode only
# -------------------------

@app.post("/projects/{project_id}/analysis-jobs/{job_id}/run")
def start_analysis_job(
    project_id: UUID,
    job_id: UUID,
    background_tasks: BackgroundTasks
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)

        job = conn.execute(
            """
            SELECT id, status, run_mode
            FROM analysis_jobs
            WHERE id=%s AND project_id=%s
            """,
            (job_id, project_id)
        ).fetchone()

        if not job:
            raise HTTPException(404, "Analysis job not found")

        if job["run_mode"] != "test":
            raise HTTPException(409, "Only TEST jobs can be executed")

        if job["status"] != "queued":
            raise HTTPException(
                409, f"Job must be queued before execution; current status: {job['status']}"
            )

    background_tasks.add_task(run_job, get_db, job_id)

    return {
        "job_id": str(job_id),
        "status": "started",
        "run_mode": "TEST",
        "message": "Test execution started in the background"
    }


@app.post("/projects/{project_id}/analysis-jobs/{job_id}/resume")
def resume_analysis_job(
    project_id: UUID,
    job_id: UUID,
    background_tasks: BackgroundTasks
):
    with get_db() as conn:
        require_project(conn, project_id, active=True)

        job = conn.execute(
            """
            SELECT id, status, run_mode
            FROM analysis_jobs
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (job_id, project_id)
        ).fetchone()

        if not job:
            raise HTTPException(404, "Analysis job not found")

        if job["run_mode"] != "test":
            raise HTTPException(409, "Only TEST jobs can be resumed")

        if job["status"] not in ("paused", "failed"):
            raise HTTPException(
                409,
                f"Only paused or failed jobs can be resumed; "
                f"current status: {job['status']}"
            )

        conn.execute(
            """
            UPDATE analysis_batches
            SET status='queued',
                next_retry_at=NULL,
                error_message=NULL,
                locked_at=NULL,
                worker_owner_id=NULL,
                lease_expires_at=NULL,
                finished_at=NULL,
                updated_at=NOW()
            WHERE job_id=%s
              AND status='failed'
              AND attempt_count < max_attempts
            """,
            (job_id,)
        )

        conn.execute(
            """
            UPDATE analysis_batches
            SET status='queued',
                next_retry_at=NULL,
                error_message='Recovered expired worker lease',
                locked_at=NULL,
                worker_owner_id=NULL,
                lease_expires_at=NULL,
                finished_at=NULL,
                updated_at=NOW()
            WHERE job_id=%s
              AND status='running'
              AND (lease_expires_at IS NULL OR lease_expires_at < NOW())
            """,
            (job_id,)
        )

        remaining = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM analysis_batches
            WHERE job_id=%s
              AND status IN ('queued', 'running')
            """,
            (job_id,)
        ).fetchone()["count"]

        if remaining == 0:
            raise HTTPException(
                409,
                "No retryable batches remain; maximum attempts reached"
            )

        conn.execute(
            """
            UPDATE analysis_jobs
            SET status='queued', finished_at=NULL,
                error_message=NULL, updated_at=NOW()
            WHERE id=%s
            """,
            (job_id,)
        )

    background_tasks.add_task(run_job, get_db, job_id)

    return {
        "job_id": str(job_id),
        "status": "resumed",
        "run_mode": "TEST"
    }


@app.post("/projects/{project_id}/analysis-jobs/{job_id}/cancel")
def cancel_analysis_job(project_id: UUID, job_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id, active=True)

        job = conn.execute(
            """
            SELECT id, status, run_mode
            FROM analysis_jobs
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (job_id, project_id)
        ).fetchone()

        if not job:
            raise HTTPException(404, "Analysis job not found")

        if job["run_mode"] != "test":
            raise HTTPException(409, "Only TEST jobs can be cancelled")

        if job["status"] in ("completed", "failed", "cancelled"):
            raise HTTPException(
                409,
                f"Job cannot be cancelled in status {job['status']}"
            )

        conn.execute(
            """
            UPDATE analysis_jobs
            SET status='cancelled',
                finished_at=NOW(),
                error_message='Cancelled by researcher',
                updated_at=NOW()
            WHERE id=%s
            """,
            (job_id,)
        )

        conn.execute(
            """
            UPDATE analysis_batches
            SET status='failed',
                error_message='Cancelled by researcher',
                locked_at=NULL,
                next_retry_at=NULL,
                worker_owner_id=NULL,
                lease_expires_at=NULL,
                finished_at=NOW(),
                updated_at=NOW()
            WHERE job_id=%s
              AND status IN ('queued', 'running')
            """,
            (job_id,)
        )

    return {
        "job_id": str(job_id),
        "status": "cancelled",
        "run_mode": "TEST"
    }


@app.post("/projects/{project_id}/analysis-jobs/{job_id}/pause")
def pause_analysis_job(project_id: UUID, job_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id, active=True)

        job = conn.execute(
            """
            SELECT id, status, run_mode
            FROM analysis_jobs
            WHERE id=%s AND project_id=%s
            FOR UPDATE
            """,
            (job_id, project_id)
        ).fetchone()

        if not job:
            raise HTTPException(404, "Analysis job not found")

        if job["run_mode"] != "test":
            raise HTTPException(409, "Only TEST jobs can be paused")

        if job["status"] not in ("queued", "running"):
            raise HTTPException(
                409,
                f"Job cannot be paused in status {job['status']}"
            )

        conn.execute(
            """
            UPDATE analysis_jobs
            SET status='paused',
                error_message='Paused by researcher',
                updated_at=NOW()
            WHERE id=%s
            """,
            (job_id,)
        )

    return {
        "job_id": str(job_id),
        "status": "paused",
        "run_mode": "TEST"
    }
