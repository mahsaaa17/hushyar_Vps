from pathlib import Path

path = Path("backend/app/main.py")
source = path.read_text(encoding="utf-8")

if "class ConceptAssessmentItem" in source:
    raise SystemExit("پچ قبلاً اضافه شده است؛ تغییری انجام نشد.")

model_marker = "def get_db():"
route_marker = "# -------------------------\n# Interview analysis input"

if model_marker not in source or route_marker not in source:
    raise SystemExit("محل درج پیدا نشد؛ فایل بدون تغییر باقی ماند.")

models = '''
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


'''

routes = r'''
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


'''

source = source.replace(model_marker, models + model_marker, 1)
source = source.replace(route_marker, routes + route_marker, 1)

path.write_text(source, encoding="utf-8")
print("Patch added successfully.")
