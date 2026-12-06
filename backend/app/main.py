import os
from uuid import UUID
from typing import Any

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from psycopg import connect
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg.errors import UniqueViolation
from cryptography.fernet import Fernet, InvalidToken
from .ai_service import PROVIDERS, chat
from .job_engine import run_job, recover_orphaned_jobs


app = FastAPI(
    title="HOOSHYAR API",
    version="2.0.0",
    description="Multi-Project Grounded Theory Research Platform"
)


@app.on_event("startup")
def recover_interrupted_analysis_jobs():
    recover_orphaned_jobs(get_db)


# -------------------------
# Database connection
# -------------------------


class ConceptAssessmentItem(BaseModel):
    concept_id: UUID
    ai_assessment: dict[str, Any] = Field(default_factory=dict)
    ai_status: str = "uncertain"


class ConceptAssessmentBulk(BaseModel):
    assessments: list[ConceptAssessmentItem]
    actor: str = "ai"


class ConceptReviewDecision(BaseModel):
    decision: str
    approved_concept_text: str | None = None
    approved_code_id: UUID | None = None
    comment: str | None = None
    researcher: str = "researcher"


def get_db():
    return connect(
        host=os.getenv("DB_HOST", "postgres"),
        dbname=os.getenv("DB_NAME", "hooshyar_app"),
        user=os.getenv("DB_USER", "hooshyar_app"),
        password=os.environ["DB_PASSWORD"],
        row_factory=dict_row
    )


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


class ApprovalPayload(BaseModel):
    researcher: str = "researcher"
    comment: str | None = None


class AISettingsPayload(BaseModel):
    provider: str
    model: str
    api_key: str | None = None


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
             output_data, status, created_by)
            VALUES (%s, %s, %s, %s, %s, 'draft', %s)
            RETURNING *
            """,
            (
                project_id,
                stage_number,
                payload.scope_key,
                next_version,
                Jsonb(payload.output_data),
                payload.created_by
            )
        ).fetchone()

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
                  AND researcher_decision IN (
                      'accepted_original',
                      'accepted_ai_suggestion',
                      'modified'
                  )
                """,
                (project_id, version_id)
            ).fetchone()["total"]

            if resolved_count != concept_count:
                raise HTTPException(
                    409,
                    f"Stage 1 review incomplete: "
                    f"{resolved_count} of {concept_count} concepts resolved"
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

        if version["status"] not in ("draft", "under_review"):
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
                    Jsonb(item.ai_assessment),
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
        get_stage1_version(conn, project_id, version_id)

        return conn.execute(
            """
            SELECT
                cr.id AS review_id,
                cr.concept_id,
                cr.ai_assessment,
                cr.ai_status,
                cr.researcher_decision,
                cr.approved_concept_text,
                cr.approved_code_id,
                cr.researcher_comment,
                cr.reviewed_by,
                cr.reviewed_at,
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

            FROM concept_reviews cr
            JOIN meaningful_concepts c
              ON c.id = cr.concept_id
             AND c.project_id = cr.project_id
            WHERE cr.project_id=%s
              AND cr.stage_version_id=%s
            ORDER BY c.sequence_no, c.source_key
            """,
            (project_id, version_id)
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
        "needs_discussion"
    }

    if payload.decision not in allowed_decisions:
        raise HTTPException(400, "Invalid researcher decision")

    with get_db() as conn:
        require_project(conn, project_id, active=True)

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
        approved_text = payload.approved_concept_text
        approved_code_id = payload.approved_code_id

        if decision == "accepted_original":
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

        elif decision == "needs_discussion":
            approved_text = None
            approved_code_id = None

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
                researcher_comment=%s,
                reviewed_by=%s,
                reviewed_at=NOW(),
                updated_at=NOW()
            WHERE id=%s AND project_id=%s
            """,
            (
                decision,
                approved_text,
                approved_code_id,
                payload.comment,
                payload.researcher,
                review_id,
                project_id
            )
        )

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
                payload.researcher
            )
        )

        write_audit(
            conn,
            project_id,
            "concept_review",
            review_id,
            "researcher_decision",
            payload.researcher,
            {"decision": decision}
        )

        return {
            "status": "saved",
            "review_id": review_id,
            "decision": decision,
            "approved_concept_text": approved_text,
            "approved_code_id": approved_code_id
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
            "concepts": concepts
        }


# -------------------------
# Shared AI settings
# -------------------------

def get_ai_fernet():
    key = os.getenv("AI_ENCRYPTION_KEY")
    if not key:
        raise HTTPException(500, "AI encryption key is not configured")
    try:
        return Fernet(key.encode())
    except Exception:
        raise HTTPException(500, "AI encryption configuration is invalid")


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
        raise HTTPException(400, "Unsupported AI provider")

    if not model:
        raise HTTPException(400, "Model name is required")

    with get_db() as conn:
        existing = conn.execute(
            "SELECT encrypted_api_key FROM ai_settings WHERE id = 1"
        ).fetchone()

        if payload.api_key and payload.api_key.strip():
            encrypted_key = get_ai_fernet().encrypt(
                payload.api_key.strip().encode()
            ).decode()
        elif existing:
            encrypted_key = existing["encrypted_api_key"]
        else:
            raise HTTPException(400, "API key is required for first setup")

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
def test_ai_settings():
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT provider, model, encrypted_api_key
            FROM ai_settings
            WHERE id = 1
            """
        ).fetchone()

    if not row:
        raise HTTPException(400, "AI settings have not been configured")

    try:
        api_key = get_ai_fernet().decrypt(
            row["encrypted_api_key"].encode()
        ).decode()

        answer = chat(
            provider=row["provider"],
            model=row["model"],
            api_key=api_key,
            messages=[
                {
                    "role": "user",
                    "content": "در یک جمله کوتاه بگو نظریه داده‌بنیاد چیست."
                }
            ],
            temperature=0
        )

        return {
            "success": True,
            "provider": row["provider"],
            "model": row["model"],
            "response": answer
        }

    except InvalidToken:
        raise HTTPException(500, "Stored API key could not be decrypted")
    except Exception as error:
        raise HTTPException(502, f"AI provider test failed: {str(error)[:1000]}")


# -------------------------
# Analysis Job Engine - Initial API
# -------------------------

class Stage1JobCreate(BaseModel):
    stage_version_id: UUID
    interview_id: UUID
    batch_size: int = Field(default=10, ge=1, le=20)
    actor: str = "researcher"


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

        if version["stage_number"] != 1:
            raise HTTPException(400, "Only Stage 1 jobs are enabled currently")

        expected_scope = f"interview:{payload.interview_id}"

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
        batch_size = payload.batch_size

        batches = [
            concept_ids[i:i + batch_size]
            for i in range(0, len(concept_ids), batch_size)
        ]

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
                %s, %s, 1, %s, 'queued', 'test',
                %s, %s, 'stage1-1.1', %s, %s
            )
            RETURNING id, status, total_batches, provider, model_name
            """,
            (
                project_id,
                payload.stage_version_id,
                payload.interview_id,
                ai_settings["provider"],
                ai_settings["model"],
                Jsonb({
                    "batch_size": batch_size,
                    "concept_count": len(concept_ids)
                }),
                len(batches)
            )
        ).fetchone()

        for index, batch_concept_ids in enumerate(batches, start=1):
            conn.execute(
                """
                INSERT INTO analysis_batches
                (
                    job_id, batch_index, status,
                    input_payload, provider, model_name,
                    prompt_version
                )
                VALUES (%s, %s, 'queued', %s, %s, %s, 'stage1-1.1')
                """,
                (
                    job["id"],
                    index,
                    Jsonb({"concept_ids": batch_concept_ids}),
                    ai_settings["provider"],
                    ai_settings["model"]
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
                "stage_number": 1,
                "interview_id": str(payload.interview_id),
                "concept_count": len(concept_ids),
                "batch_count": len(batches)
            }
        )

        return {
            "job_id": job["id"],
            "status": job["status"],
            "run_mode": "TEST",
            "stage_number": 1,
            "interview_id": payload.interview_id,
            "concept_count": len(concept_ids),
            "total_batches": job["total_batches"],
            "batch_size": batch_size,
            "provider": job["provider"],
            "model": job["model_name"]
        }


@app.get("/projects/{project_id}/analysis-jobs/{job_id}")
def get_analysis_job(project_id: UUID, job_id: UUID):
    with get_db() as conn:
        require_project(conn, project_id)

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

        return {
            "job": job,
            "batches": batches
        }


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

        if job["status"] != "paused":
            raise HTTPException(
                409, f"Only paused jobs can be resumed; current status: {job['status']}"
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
