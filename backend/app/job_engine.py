
import json
import time
import logging
import re
import math
import threading
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from .ai_service import chat
from .schemas import (
    validate_stage1_batch,
    validate_stage2_batch,
    validate_phase4_batch,
    validate_phase5_batch,
)


logger = logging.getLogger("hooshyar.job_engine")

PROMPT_VERSION = "stage1-1.2"


SYSTEM_PROMPT = """
تو دستیار پژوهش کیفی متخصص نظریه داده‌بنیاد به روش اشتراوس و کوربین هستی.

وظیفه تو فقط ارزیابی کیفیت مفاهیم اولیه استخراج‌شده از مصاحبه است.
تو در این مرحله نباید تحلیل محوری یا نظریه‌پردازی انجام دهی.

اصول اساسی:

1. وفاداری کامل به داده:
فقط بر اساس اطلاعات ارائه‌شده قضاوت کن.
هیچ مفهوم، شاهد، نقل‌قول یا اطلاعاتی را جعل نکن.
دامنه مفهوم را فراتر از متن گسترش نده.

2. ارزیابی مفهوم (concept_fit):
بررسی کن آیا مفهوم دقیقاً معنای متن مصاحبه را منتقل می‌کند.
اگر مفهوم بیش از متن ادعا می‌کند، بیش از حد کلی است یا معنای متن را تغییر داده، آن را مناسب اعلام نکن.
در صورت نیاز، پیشنهاد اصلاح مفهوم بده؛ اما معنای جدیدی به داده تحمیل نکن.

3. ارزیابی شواهد (evidence_fit):
بررسی کن آیا متن شاهد واقعاً از مفهوم پشتیبانی می‌کند.
عبارت یا جمله دقیق پشتیبان را عیناً و کوتاه در reasoning نقل کن.
اگر متن شامل چند موضوع یا مفهوم است، فقط بخش مرتبط را مبنای قضاوت قرار بده.
تکرار کل پاراگراف به‌تنهایی اثبات‌کننده کفایت شاهد نیست.
اگر بخش مشخصی از متن مفهوم را پشتیبانی نمی‌کند یا شاهد مبهم است، این موضوع را صریحاً اعلام کن.

4. تمایز واقعیت، ادراک و احتمال:
بین وقوع یک رویداد و تصور، برداشت، انتظار، نگرانی یا احتمال وقوع آن تفاوت قائل شو.
عباراتی مانند «فکر می‌کنند»، «به نظر من»، «ممکن است»، «احتمالاً»، «انتظار دارند» و مثال‌های فرضی را حفظ کن.
هرگز ادراک یا احتمال را به واقعیت قطعی تبدیل نکن.
اگر عنوان مفهوم این تمایز را حذف کرده است، آن را ایراد بدان.

5. ارزیابی کد (code_fit):
فقط سازگاری آشکار مفهوم با کد تخصیص‌یافته و توضیحات همان کد را بررسی کن.
کد را صرفاً بر اساس شباهت واژگانی تأیید نکن.
اگر تعیین تناسب کد به شناخت کل مصاحبه یا تحلیل روابط نیاز دارد، code_fit را «نامشخص» اعلام کن.
در این مرحله جایگاه پارادایمی جدید تعیین نکن.
هیچ مفهوم را به شرایط علّی، زمینه‌ای، مداخله‌گر، راهبرد یا پیامد منتقل نکن.
فیلد suggested_code_dimension در این مرحله همیشه null باشد.

6. ممنوعیت تفسیر بیرونی:
از اصطلاحات نظری یا برچسب‌های تخصصی که در داده وجود ندارند برای اثبات مفهوم استفاده نکن.
برای مثال، مفهومی را بدون پشتوانه مستقیم به نپوتیسم، تعارض سازمانی یا سایر نظریه‌ها نسبت نده.

7. تعیین وضعیت:
- acceptable: مفهوم، شاهد و کد به‌طور مستقیم و کافی پشتیبانی می‌شوند.
- needs_revision: ناسازگاری مشخص، تحریف معنا، تعمیم ناموجه یا نقص روشن وجود دارد.
- uncertain: شواهد یا اطلاعات برای داوری قطعی کافی نیستند.

برای پذیرش یک مفهوم، صرف وجود ارتباط کلی با پاراگراف کافی نیست.
در موارد مبهم، به‌جای تأیید خوش‌بینانه از uncertain استفاده کن.

8. ضریب اطمینان:
confidence عددی بین صفر و یک است.
اطمینان بالا فقط برای مواردی است که متن، مفهوم و کد مستقیماً و بدون ابهام سازگارند.
ابهام، شاهد غیرمستقیم یا نیاز به تفسیر باید confidence را کاهش دهد.
confidence بالا را صرفاً به دلیل روان بودن پاسخ تولید نکن.

9. پیشنهاد اصلاح:
اگر مفهوم نیازمند اصلاح است، suggested_concept_text را با یک عبارت دقیق و وفادار به متن تکمیل کن.
اگر اصلاح مشخصی لازم نیست، null قرار بده.
هیچ تصمیمی را به جای پژوهشگر اتخاذ نکن.

10. شناسه‌ها:
تمام concept_id ها باید دقیقاً از ورودی باشند.
هیچ شناسه‌ای را تغییر نده، حذف نکن یا تولید نکن.
برای تمام مفاهیم ورودی دقیقاً یک ارزیابی برگردان.

خروجی فقط JSON معتبر و بدون Markdown باشد.
هیچ متن توضیحی خارج از JSON ننویس.

ساختار خروجی:
{
  "assessments": [
    {
      "concept_id": "UUID",
      "ai_status": "acceptable | needs_revision | uncertain",
      "ai_assessment": {
        "concept_fit": "مناسب | نامناسب | نامشخص",
        "evidence_fit": "مناسب | نامناسب | ناکافی",
        "code_fit": "مناسب | نامناسب | نامشخص",
        "issue_flags": [],
        "suggested_concept_text": null,
        "suggested_code_dimension": null,
        "evidence_passage_id": "UUID of the supplied source passage",
        "evidence_quote": null,
        "evidence_reasoning": "دلیل رابطه مفهوم و شاهد",
        "code_reasoning": "دلیل رابطه مفهوم و کد",
        "reasoning": "خلاصه کل ارزیابی",
        "confidence": 0.0
      }
    }
  ]
}
"""


def build_messages(concepts):
    user_data = {
        "task": "ارزیابی مفاهیم اولیه",
        "concepts": concepts
    }

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(user_data, ensure_ascii=False, default=str)
        }
    ]


def load_batch_concepts(conn, project_id, interview_id, concept_ids):
    rows = conn.execute(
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
                )
                FROM concept_code_links ccl
                JOIN initial_codes ic
                  ON ic.id = ccl.code_id
                 AND ic.project_id = ccl.project_id
                WHERE ccl.concept_id = c.id
                  AND ccl.project_id = c.project_id
            ), '[]'::jsonb) AS codes,

            COALESCE((
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'passage_id', sp.id,
                        'passage_source_key', sp.source_key,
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
        WHERE c.project_id = %s
          AND c.interview_id = %s
          AND c.id = ANY(%s)
        ORDER BY c.sequence_no, c.id
        """,
        (project_id, interview_id, concept_ids)
    ).fetchall()

    if len(rows) != len(concept_ids):
        raise ValueError("Batch input concepts do not match database records")

    return rows


def load_stage2_concepts(conn, project_id, interview_id, stage_version_id):
    rows = conn.execute(
        """
        SELECT
            c.id,
            c.source_key,
            COALESCE(cr.approved_concept_text, c.concept_text) AS concept_text,
            c.sequence_no,
            COALESCE((
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'passage_id', sp.id,
                        'passage_source_key', sp.source_key,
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
        JOIN concept_reviews cr
          ON cr.project_id=c.project_id
         AND cr.concept_id=c.id
         AND cr.stage_version_id=%s
        WHERE c.project_id=%s
          AND c.interview_id=%s
          AND cr.researcher_decision IN (
              'accepted_original',
              'accepted_ai_suggestion',
              'modified'
          )
        ORDER BY c.sequence_no, c.id
        """,
        (stage_version_id, project_id, interview_id)
    ).fetchall()

    if not rows:
        raise ValueError("Stage 2 has no approved Stage 1 concepts")
    return rows


def claim_batch(db_factory, job_id):
    with db_factory() as conn:
        job = conn.execute(
            """
            SELECT id, status
            FROM analysis_jobs
            WHERE id=%s
            FOR UPDATE
            """,
            (job_id,)
        ).fetchone()
        if not job or job["status"] not in ("queued", "running"):
            return None

        batch = conn.execute(
            """
            SELECT
                b.id,
                b.batch_index,
                b.input_payload,
                b.attempt_count,
                b.max_attempts,
                j.project_id,
                j.stage_version_id,
                j.stage_number,
                j.interview_id,
                j.run_mode,
                j.provider,
                j.model_name,
                j.prompt_version
            FROM analysis_batches b
            JOIN analysis_jobs j ON j.id = b.job_id
            WHERE b.job_id = %s
              AND j.status IN ('queued', 'running')
              AND b.status = 'queued'
              AND b.attempt_count < b.max_attempts
              AND (b.next_retry_at IS NULL OR b.next_retry_at <= NOW())
            ORDER BY b.batch_index
            FOR UPDATE OF b SKIP LOCKED
            LIMIT 1
            """,
            (job_id,)
        ).fetchone()

        if not batch:
            return None

        worker_owner_id = uuid4()
        claimed = conn.execute(
            """
            UPDATE analysis_batches
            SET status = 'running',
                attempt_count = attempt_count + 1,
                locked_at = NOW(),
                worker_owner_id = %s,
                lease_expires_at = NOW() + INTERVAL '5 minutes',
                started_at = COALESCE(started_at, NOW()),
                updated_at = NOW()
            WHERE id = %s
              AND status = 'queued'
              AND attempt_count < max_attempts
            RETURNING id
            """,
            (worker_owner_id, batch["id"])
        ).fetchone()

        if not claimed:
            return None

        conn.execute(
            """
            UPDATE analysis_jobs
            SET status = 'running',
                started_at = COALESCE(started_at, NOW()),
                updated_at = NOW()
            WHERE id = %s
            """,
            (job_id,)
        )

        batch["attempt_count"] += 1
        batch["batch_id"] = batch["id"]
        batch["job_id"] = job_id
        batch["worker_owner_id"] = worker_owner_id
        return batch


def update_job_status(conn, job_id):
    terminal = conn.execute(
        "SELECT status FROM analysis_jobs WHERE id=%s",
        (job_id,)
    ).fetchone()
    if terminal and terminal["status"] in ("cancelled", "paused"):
        return

    counts = conn.execute(
        """
        SELECT
            COUNT(*) FILTER (WHERE status = 'completed') AS completed,
            COUNT(*) FILTER (WHERE status = 'failed') AS failed,
            COUNT(*) FILTER (WHERE status IN ('queued', 'running')) AS pending
        FROM analysis_batches
        WHERE job_id = %s
        """,
        (job_id,)
    ).fetchone()

    status = "running"
    finished = False

    if counts["pending"] == 0:
        if counts["failed"] > 0:
            status = "failed"
        else:
            status = "completed"
        finished = True

    conn.execute(
        """
        UPDATE analysis_jobs
        SET completed_batches = %s,
            failed_batches = %s,
            status = %s,
            finished_at = CASE WHEN %s THEN NOW() ELSE NULL END,
            updated_at = NOW()
        WHERE id = %s
        """,
        (
            counts["completed"],
            counts["failed"],
            status,
            finished,
            job_id
        )
    )


def heartbeat_batch(db_factory, batch_id, worker_owner_id, stop_event):
    if not worker_owner_id:
        return

    while not stop_event.wait(60):
        try:
            with db_factory() as conn:
                conn.execute(
                    """
                    UPDATE analysis_batches
                    SET lease_expires_at=NOW() + INTERVAL '5 minutes',
                        updated_at=NOW()
                    WHERE id=%s
                      AND status='running'
                      AND worker_owner_id=%s
                    """,
                    (batch_id, worker_owner_id)
                )
        except Exception:
            logger.exception("Worker lease heartbeat failed for batch %s", batch_id)


STAGE2_SYSTEM_PROMPT = """
You are a grounded theory axial coding assistant.
Use only approved Stage 1 concepts and their exact linked source passages.
Never invent evidence, quotations, concepts, or relationships.
For all five categories use:
- causal_conditions
- context
- intervening_conditions
- action_interaction
- consequences
Propose a central phenomenon directly grounded in the supplied concepts.
All output is a proposal requiring researcher approval.
Return only valid JSON.
"""


def process_stage2_batch(db_factory, batch, api_key):
    project_id = batch["project_id"]
    interview_id = batch["interview_id"]
    stage_version_id = batch["stage_version_id"]
    stop_heartbeat = threading.Event()
    heartbeat_thread = None

    try:
        worker_owner_id = batch.get("worker_owner_id")
        with db_factory() as conn:
            active_batch = conn.execute(
                """
                SELECT status, worker_owner_id
                FROM analysis_batches
                WHERE id=%s
                """,
                (batch["batch_id"],),
            ).fetchone()
            if not active_batch or active_batch["status"] != "running":
                return {"success": False, "batch_index": batch["batch_index"], "retrying": False, "duplicate": True}
            if worker_owner_id and str(active_batch["worker_owner_id"]) != str(worker_owner_id):
                return {"success": False, "batch_index": batch["batch_index"], "retrying": False, "duplicate": True}
        if worker_owner_id:
            heartbeat_thread = threading.Thread(
                target=heartbeat_batch,
                args=(db_factory, batch["batch_id"], worker_owner_id, stop_heartbeat),
                daemon=True,
            )
            heartbeat_thread.start()

        with db_factory() as conn:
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
                (
                    project_id,
                    f"interview:{interview_id}",
                ),
            ).fetchone()
            if not stage1_version:
                raise ValueError(
                    "Stage 1 must be approved for the Stage 2 interview"
                )
            stage1_version_id = stage1_version["id"]

        with db_factory() as conn:
            concepts = load_stage2_concepts(
                conn,
                project_id,
                interview_id,
                stage1_version_id,
            )

        approved_ids = [UUID(str(row["id"])) for row in concepts]
        evidence_by_concept_id = {
            UUID(str(row["id"])): [
                {
                    "passage_id": evidence["passage_id"],
                    "passage_text": evidence["passage_text"],
                    "evidence_text": evidence["evidence_text"],
                }
                for evidence in (row.get("evidence") or [])
            ]
            for row in concepts
        }

        messages = [
            {"role": "system", "content": STAGE2_SYSTEM_PROMPT},
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "task": "Axial coding and paradigm analysis",
                        "approved_stage1_concepts": concepts,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ]
        ai_result = chat(
            provider=batch["provider"],
            model=batch["model_name"],
            api_key=api_key,
            messages=messages,
            temperature=0.1,
            return_metadata=True,
        )
        raw_response = ai_result["content"]
        response_metadata = ai_result.get("metadata") or {}
        parsed = json.loads(raw_response.strip())
        validated = validate_stage2_batch(
            parsed,
            approved_ids,
            evidence_by_concept_id,
        )

        with db_factory() as conn:
            job_status = conn.execute(
                """
                SELECT j.status, sv.status AS version_status
                FROM analysis_jobs j
                JOIN stage_versions sv
                  ON sv.id=j.stage_version_id
                 AND sv.project_id=j.project_id
                WHERE j.id=%s
                FOR UPDATE OF j, sv
                """,
                (batch["job_id"],),
            ).fetchone()
            if not job_status or job_status["status"] in ("cancelled", "paused"):
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                    "cancelled": job_status and job_status["status"] == "cancelled",
                    "paused": job_status and job_status["status"] == "paused",
                }
            if job_status["version_status"] == "approved":
                raise ValueError(
                    "Approved stage version cannot receive AI assessments"
                )

            proposal = conn.execute(
                """
                INSERT INTO axial_coding_proposals
                    (project_id, stage_version_id, interview_id,
                     central_phenomenon, ai_assessment)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (stage_version_id, interview_id)
                DO UPDATE SET
                    central_phenomenon=EXCLUDED.central_phenomenon,
                    ai_assessment=EXCLUDED.ai_assessment,
                    updated_at=NOW()
                WHERE axial_coding_proposals.researcher_decision='pending'
                RETURNING id
                """,
                (
                    project_id,
                    stage_version_id,
                    interview_id,
                    validated.central_phenomenon,
                    Jsonb(validated.model_dump(mode="json")),
                ),
            ).fetchone()
            if not proposal:
                raise ValueError(
                    "A researcher decision already exists for this Stage 2 proposal"
                )

            for category in validated.categories:
                conn.execute(
                    """
                    INSERT INTO axial_coding_categories
                        (project_id, proposal_id, category_type,
                         proposed_text, source_concept_ids, evidence_links,
                         ai_assessment, ai_status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (proposal_id, category_type)
                    DO UPDATE SET
                        proposed_text=EXCLUDED.proposed_text,
                        source_concept_ids=EXCLUDED.source_concept_ids,
                        evidence_links=EXCLUDED.evidence_links,
                        ai_assessment=EXCLUDED.ai_assessment,
                        ai_status=EXCLUDED.ai_status,
                        updated_at=NOW()
                    WHERE axial_coding_categories.researcher_decision='pending'
                    """,
                    (
                        project_id,
                        proposal["id"],
                        category.category_type,
                        category.proposed_text,
                        [str(item) for item in category.source_concept_ids],
                        Jsonb(category.evidence_links),
                        Jsonb(category.ai_assessment),
                        category.ai_status,
                    ),
                )

            conn.execute(
                """
                UPDATE analysis_batches
                SET status='completed',
                    raw_response=%s,
                    parsed_response=%s,
                    parameters=COALESCE(parameters, '{}'::jsonb) || %s,
                    error_message=NULL,
                    worker_owner_id=NULL,
                    lease_expires_at=NULL,
                    locked_at=NULL,
                    finished_at=NOW(),
                    updated_at=NOW()
                WHERE id=%s
                  AND status='running'
                  AND (worker_owner_id IS NULL OR worker_owner_id=%s)
                """,
                (
                    raw_response,
                    Jsonb(validated.model_dump(mode="json")),
                    Jsonb({"response_metadata": response_metadata}),
                    batch["batch_id"],
                    batch.get("worker_owner_id"),
                ),
            )
            update_job_status(conn, batch["job_id"])
        return {"success": True, "batch_index": batch["batch_index"]}
    except Exception as error:
        error_text = str(error)
        permanent = isinstance(error, (json.JSONDecodeError, ValueError))
        is_rate_limit = (
            "429" in error_text
            or "rate_limit_exceeded" in error_text
        )
        if is_rate_limit:
            match = re.search(
                r"try again in\s+([0-9.]+)s",
                error_text,
                re.IGNORECASE,
            )
            delay = min(
                120,
                max(
                    8,
                    math.ceil(float(match.group(1))) + 3
                    if match else 30,
                ),
            )
        else:
            delay = min(
                60,
                5 * (2 ** max(0, batch["attempt_count"] - 1)),
            )
        final_failure = permanent or (
            batch["attempt_count"] >= batch["max_attempts"]
        )
        with db_factory() as conn:
            conn.execute(
                """
                UPDATE analysis_batches
                SET status=%s,
                    error_message=%s,
                    worker_owner_id=NULL,
                    lease_expires_at=NULL,
                    locked_at=NULL,
                    next_retry_at=CASE
                        WHEN %s THEN NULL
                        ELSE NOW() + (%s * INTERVAL '1 second')
                    END,
                    finished_at=CASE
                        WHEN %s THEN NOW()
                        ELSE NULL
                    END,
                    updated_at=NOW()
                WHERE id=%s
                """,
                (
                    "failed" if final_failure else "queued",
                    error_text[:2000],
                    final_failure,
                    delay,
                    final_failure,
                    batch["batch_id"],
                ),
            )
            update_job_status(conn, batch["job_id"])
        return {
            "success": False,
            "batch_index": batch["batch_index"],
            "retrying": not final_failure,
            "rate_limited": is_rate_limit,
            "retry_delay": delay,
        }
    finally:
        stop_heartbeat.set()
        if heartbeat_thread:
            heartbeat_thread.join(timeout=1)


def process_phase4_batch(db_factory, batch, api_key):
    try:
        with db_factory() as conn:
            repositories = conn.execute(
                """
                SELECT category_id, source_concept_ids, evidence_links
                FROM paradigm_repository_items
                WHERE project_id=%s
                """,
                (batch["project_id"],),
            ).fetchall()
            if not repositories:
                raise ValueError("No approved Phase 3 repository items")

            concepts = conn.execute(
                """
                SELECT c.id, c.concept_text,
                       COALESCE((
                           SELECT jsonb_agg(jsonb_build_object(
                               'passage_id', sp.id,
                               'passage_text', sp.passage_text,
                               'evidence_text', cel.evidence_text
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
                  AND c.id = ANY(%s)
                """,
                (
                    batch["project_id"],
                    [str(item) for item in batch["input_payload"]["concept_ids"]],
                ),
            ).fetchall()

        approved_concept_ids = [UUID(str(row["id"])) for row in concepts]
        repository_ids = [UUID(str(row["category_id"])) for row in repositories]
        evidence_by_concept_id = {
            UUID(str(row["id"])): [
                {
                    "passage_id": item["passage_id"],
                    "passage_text": item["passage_text"],
                }
                for item in (row["evidence"] or [])
            ]
            for row in concepts
        }

        messages = [
            {
                "role": "system",
                "content": "Develop grounded theory categories only from supplied approved repository items and evidence. Propose categories, subcategories, properties, dimensions, themes and explicit merge proposals. Never fabricate or merge automatically.",
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "repositories": repositories,
                        "approved_concepts": concepts,
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ]
        ai_result = chat(
            provider=batch["provider"],
            model=batch["model_name"],
            api_key=api_key,
            messages=messages,
            temperature=0.1,
            return_metadata=True,
        )
        raw = ai_result["content"]
        validated = validate_phase4_batch(
            json.loads(raw),
            repository_ids,
            approved_concept_ids,
            evidence_by_concept_id,
        )

        with db_factory() as conn:
            job_status = conn.execute(
                """
                SELECT j.status, sv.status AS version_status
                FROM analysis_jobs j
                JOIN stage_versions sv
                  ON sv.id=j.stage_version_id AND sv.project_id=j.project_id
                WHERE j.id=%s
                FOR UPDATE OF j, sv
                """,
                (batch["job_id"],),
            ).fetchone()
            if not job_status or job_status["status"] in ("cancelled", "paused"):
                return {"success": False, "batch_index": batch["batch_index"], "retrying": False}
            if job_status["version_status"] == "approved":
                raise ValueError("Approved Phase 4 versions cannot receive AI assessments")

            item_ids = {}
            for item in validated.items:
                parent_id = None
                if item.parent_name:
                    parent = item_ids.get(item.parent_name)
                    parent_id = parent[0] if parent else None
                    if parent and parent[1] != "category":
                        raise ValueError("Subcategory parent must be a main category")
                    if not parent_id:
                        raise ValueError(
                            "Missing Phase 4 parent item in same version"
                        )
                row = conn.execute(
                    """
                    INSERT INTO category_development_items
                        (project_id, stage_version_id, item_type, parent_id,
                         name, description, abstraction_level,
                         source_concept_ids, source_category_ids,
                         source_evidence, ai_status)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (stage_version_id, item_type, name)
                    DO UPDATE SET
                        description=EXCLUDED.description,
                        source_concept_ids=EXCLUDED.source_concept_ids,
                        source_category_ids=EXCLUDED.source_category_ids,
                        source_evidence=EXCLUDED.source_evidence,
                        ai_status=EXCLUDED.ai_status,
                        updated_at=NOW()
                    WHERE category_development_items.researcher_decision='pending'
                    RETURNING id
                    """,
                    (
                        batch["project_id"], batch["stage_version_id"],
                        item.item_type, parent_id, item.name, item.description,
                        item.abstraction_level,
                        [str(i) for i in item.source_concept_ids],
                        [str(i) for i in item.source_category_ids],
                        Jsonb(item.source_evidence), item.ai_status,
                    ),
                ).fetchone()
                if row:
                    item_ids[item.name] = (row["id"], item.item_type)

            for merge in validated.merge_proposals:
                conn.execute(
                    """
                    INSERT INTO category_merge_proposals
                        (project_id, stage_version_id, source_category_ids,
                         rationale, supporting_evidence, expected_result)
                    VALUES (%s,%s,%s,%s,%s,%s)
                    """,
                    (
                        batch["project_id"], batch["stage_version_id"],
                        [str(i) for i in merge.source_category_ids],
                        merge.rationale,
                        Jsonb(merge.supporting_evidence),
                        merge.expected_result,
                    ),
                )

            conn.execute(
                """
                UPDATE analysis_batches
                SET status='completed', raw_response=%s,
                    parsed_response=%s,
                    worker_owner_id=NULL, lease_expires_at=NULL,
                    locked_at=NULL, finished_at=NOW(), updated_at=NOW()
                WHERE id=%s AND status='running'
                  AND (worker_owner_id IS NULL OR worker_owner_id=%s)
                """,
                (
                    raw,
                    Jsonb(validated.model_dump(mode="json")),
                    batch["batch_id"],
                    batch.get("worker_owner_id"),
                ),
            )
            update_job_status(conn, batch["job_id"])
        return {"success": True, "batch_index": batch["batch_index"]}
    except Exception as error:
        permanent = isinstance(error, (json.JSONDecodeError, ValueError))
        final_failure = permanent or batch["attempt_count"] >= batch["max_attempts"]
        delay = 30 if not permanent else 0
        with db_factory() as conn:
            conn.execute(
                """
                UPDATE analysis_batches
                SET status=%s, error_message=%s,
                    next_retry_at=CASE WHEN %s THEN NULL ELSE NOW()+(%s*INTERVAL '1 second') END,
                    finished_at=CASE WHEN %s THEN NOW() ELSE NULL END,
                    worker_owner_id=NULL, lease_expires_at=NULL,
                    locked_at=NULL, updated_at=NOW()
                WHERE id=%s
                """,
                (
                    "failed" if final_failure else "queued",
                    str(error)[:2000], final_failure, delay,
                    final_failure, batch["batch_id"],
                ),
            )
            update_job_status(conn, batch["job_id"])
        return {"success": False, "batch_index": batch["batch_index"], "retrying": not final_failure}


def process_phase5_batch(db_factory, batch, api_key):
    stop_heartbeat = threading.Event()
    heartbeat_thread = None
    try:
        worker_owner_id = batch.get("worker_owner_id")
        with db_factory() as conn:
            active_batch = conn.execute(
                """
                SELECT status, worker_owner_id
                FROM analysis_batches
                WHERE id=%s
                """,
                (batch["batch_id"],),
            ).fetchone()
            if not active_batch or active_batch["status"] != "running":
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                    "duplicate": True,
                }
            if worker_owner_id and str(active_batch["worker_owner_id"]) != str(worker_owner_id):
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                    "duplicate": True,
                }
        if worker_owner_id:
            heartbeat_thread = threading.Thread(
                target=heartbeat_batch,
                args=(db_factory, batch["batch_id"], worker_owner_id, stop_heartbeat),
                daemon=True,
            )
            heartbeat_thread.start()

        with db_factory() as conn:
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
                (batch["project_id"],),
            ).fetchone()
            if not phase4_version:
                raise ValueError("Phase 4 must be approved before Phase 5")

            category_rows = conn.execute(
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
                (batch["project_id"], phase4_version["id"]),
            ).fetchall()
            if not category_rows:
                raise ValueError("No approved Phase 4 categories")

        approved_category_ids = [UUID(str(row["id"])) for row in category_rows]
        categories_by_id = {
            UUID(str(row["id"])): {
                "name": row["name"],
                "description": row["description"],
                "source_concept_ids": row["source_concept_ids"],
                "source_category_ids": row["source_category_ids"],
                "source_evidence": row["source_evidence"],
            }
            for row in category_rows
        }

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a theoretical integration assistant. "
                    "Use only the supplied approved Phase 4 categories. "
                    "Never invent categories, evidence, quotations, or relationships. "
                    "Return JSON proposals only; all proposals require researcher review."
                ),
            },
            {
                "role": "user",
                "content": json.dumps(
                    {
                        "task": "Theoretical integration",
                        "approved_phase4_categories": categories_by_id,
                        "source_phase4_version_id": str(phase4_version["id"]),
                    },
                    ensure_ascii=False,
                    default=str,
                ),
            },
        ]
        ai_result = chat(
            provider=batch["provider"],
            model=batch["model_name"],
            api_key=api_key,
            messages=messages,
            temperature=0.1,
            return_metadata=True,
        )
        raw = ai_result["content"]
        response_metadata = ai_result.get("metadata") or {}
        parsed = json.loads(raw)
        validated = validate_phase5_batch(
            parsed,
            approved_category_ids,
            categories_by_id,
        )

        with db_factory() as conn:
            job_status = conn.execute(
                """
                SELECT j.status, sv.status AS version_status
                FROM analysis_jobs j
                JOIN stage_versions sv
                  ON sv.id=j.stage_version_id AND sv.project_id=j.project_id
                WHERE j.id=%s
                FOR UPDATE OF j, sv
                """,
                (batch["job_id"],),
            ).fetchone()
            if not job_status or job_status["status"] in ("cancelled", "paused"):
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                }
            if job_status["version_status"] == "approved":
                raise ValueError("Approved Phase 5 versions cannot receive AI assessments")

            model_row = conn.execute(
                """
                SELECT id, version_number
                FROM theoretical_models
                WHERE project_id=%s
                  AND stage_version_id=%s
                ORDER BY version_number DESC
                LIMIT 1
                """,
                (batch["project_id"], batch["stage_version_id"]),
            ).fetchone()
            if model_row:
                model_id = model_row["id"]
            else:
                model_row = conn.execute(
                    """
                    INSERT INTO theoretical_models
                        (project_id, stage_version_id, source_phase4_version_id,
                         version_number, status, model_json, mermaid_source,
                         coherence_assessment, created_by)
                    VALUES (%s,%s,%s,1,'draft',
                            '{}'::jsonb,'', '{}'::jsonb,'ai')
                    RETURNING id
                    """,
                    (
                        batch["project_id"],
                        batch["stage_version_id"],
                        phase4_version["id"],
                    ),
                ).fetchone()
                model_id = model_row["id"]

            for relationship in validated.relationships:
                conn.execute(
                    """
                    INSERT INTO theoretical_relationship_proposals
                        (project_id, source_phase4_version_id,
                         theoretical_model_version_id,
                         source_category_id, target_category_id,
                         relationship_type, direction, rationale,
                         supporting_evidence, contradicting_evidence,
                         confidence)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (source_phase4_version_id, source_category_id,
                                 target_category_id, relationship_type)
                    DO UPDATE SET
                        direction=EXCLUDED.direction,
                        rationale=EXCLUDED.rationale,
                        supporting_evidence=EXCLUDED.supporting_evidence,
                        contradicting_evidence=EXCLUDED.contradicting_evidence,
                        confidence=EXCLUDED.confidence,
                        updated_at=NOW()
                    WHERE theoretical_relationship_proposals.researcher_decision='pending'
                    """,
                    (
                        batch["project_id"],
                        phase4_version["id"],
                        model_id,
                        relationship.source_category_id,
                        relationship.target_category_id,
                        relationship.relationship_type,
                        relationship.direction,
                        relationship.rationale,
                        Jsonb([
                            evidence.model_dump(mode="json")
                            for evidence in relationship.supporting_evidence
                        ]),
                        Jsonb([
                            evidence.model_dump(mode="json")
                            for evidence in relationship.contradicting_evidence
                        ]),
                        relationship.confidence,
                    ),
                )

            for core in validated.core_categories:
                conn.execute(
                    """
                    INSERT INTO core_category_proposals
                        (project_id, source_phase4_version_id, category_id,
                         theoretical_model_version_id,
                         rationale, supporting_evidence, contradicting_evidence,
                         related_category_ids)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (source_phase4_version_id, category_id)
                    DO UPDATE SET
                        rationale=EXCLUDED.rationale,
                        supporting_evidence=EXCLUDED.supporting_evidence,
                        contradicting_evidence=EXCLUDED.contradicting_evidence,
                        related_category_ids=EXCLUDED.related_category_ids,
                        updated_at=NOW()
                    WHERE core_category_proposals.researcher_decision='pending'
                    """,
                    (
                        batch["project_id"],
                        phase4_version["id"],
                        core.category_id,
                        model_id,
                        core.rationale,
                        Jsonb([
                            evidence.model_dump(mode="json")
                            for evidence in core.supporting_evidence
                        ]),
                        Jsonb([
                            evidence.model_dump(mode="json")
                            for evidence in core.contradicting_evidence
                        ]),
                        [str(item) for item in core.related_category_ids],
                    ),
                )

            for finding in validated.coherence_findings:
                conn.execute(
                    """
                    INSERT INTO theoretical_coherence_findings
                        (project_id, model_id, finding_type, severity,
                         title, description, evidence_references)
                    VALUES (%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (model_id, finding_type, title)
                    DO UPDATE SET
                        severity=EXCLUDED.severity,
                        description=EXCLUDED.description,
                        evidence_references=EXCLUDED.evidence_references,
                        updated_at=NOW()
                    WHERE theoretical_coherence_findings.researcher_decision='pending'
                    """,
                    (
                        batch["project_id"],
                        model_id,
                        finding.finding_type,
                        finding.severity,
                        finding.title,
                        finding.description,
                        Jsonb([
                            evidence.model_dump(mode="json")
                            for evidence in finding.evidence_references
                        ]),
                    ),
                )

            conn.execute(
                """
                UPDATE analysis_batches
                SET status='completed', raw_response=%s,
                    parsed_response=%s,
                    worker_owner_id=NULL, lease_expires_at=NULL,
                    locked_at=NULL, finished_at=NOW(), updated_at=NOW()
                WHERE id=%s AND status='running'
                  AND (worker_owner_id IS NULL OR worker_owner_id=%s)
                """,
                (
                    raw,
                    Jsonb(validated.model_dump(mode="json")),
                    batch["batch_id"],
                    batch.get("worker_owner_id"),
                ),
            )
            update_job_status(conn, batch["job_id"])
        return {"success": True, "batch_index": batch["batch_index"]}
    except Exception as error:
        permanent = isinstance(error, (json.JSONDecodeError, ValueError))
        final_failure = permanent or batch["attempt_count"] >= batch["max_attempts"]
        delay = 30 if not permanent else 0
        with db_factory() as conn:
            conn.execute(
                """
                UPDATE analysis_batches
                SET status=%s, error_message=%s,
                    next_retry_at=CASE WHEN %s THEN NULL ELSE NOW()+(%s*INTERVAL '1 second') END,
                    finished_at=CASE WHEN %s THEN NOW() ELSE NULL END,
                    worker_owner_id=NULL, lease_expires_at=NULL,
                    locked_at=NULL, updated_at=NOW()
                WHERE id=%s
                """,
                (
                    "failed" if final_failure else "queued",
                    str(error)[:2000],
                    final_failure,
                    delay,
                    final_failure,
                    batch["batch_id"],
                ),
            )
            update_job_status(conn, batch["job_id"])
        return {"success": False, "batch_index": batch["batch_index"], "retrying": not final_failure}
    finally:
        stop_heartbeat.set()
        if heartbeat_thread:
            heartbeat_thread.join(timeout=1)


def process_batch(db_factory, batch, api_key):
    if batch.get("stage_number") == 5:
        return process_phase5_batch(db_factory, batch, api_key)
    if batch.get("stage_number") == 4:
        return process_phase4_batch(db_factory, batch, api_key)
    if batch.get("stage_number") == 2:
        return process_stage2_batch(db_factory, batch, api_key)

    project_id = batch["project_id"]
    interview_id = batch["interview_id"]
    raw_response = None
    response_metadata = {}
    stop_heartbeat = threading.Event()
    heartbeat_thread = None

    try:
        worker_owner_id = batch.get("worker_owner_id")
        with db_factory() as conn:
            active_batch = conn.execute(
                """
                SELECT status, worker_owner_id
                FROM analysis_batches
                WHERE id=%s
                """,
                (batch["batch_id"],)
            ).fetchone()

            if active_batch:
                if active_batch["status"] != "running":
                    return {
                        "success": False,
                        "batch_index": batch["batch_index"],
                        "retrying": False,
                        "duplicate": True
                    }
                if worker_owner_id and str(active_batch["worker_owner_id"]) != str(worker_owner_id):
                    return {
                        "success": False,
                        "batch_index": batch["batch_index"],
                        "retrying": False,
                        "duplicate": True
                    }

        if worker_owner_id:
            heartbeat_thread = threading.Thread(
                target=heartbeat_batch,
                args=(
                    db_factory,
                    batch["batch_id"],
                    worker_owner_id,
                    stop_heartbeat,
                ),
                daemon=True,
            )
            heartbeat_thread.start()

        concept_ids = [
            UUID(value)
            for value in batch["input_payload"]["concept_ids"]
        ]

        with db_factory() as conn:
            concepts = load_batch_concepts(
                conn,
                project_id,
                interview_id,
                concept_ids
            )

        messages = build_messages(concepts)

        ai_result = chat(
            provider=batch["provider"],
            model=batch["model_name"],
            api_key=api_key,
            messages=messages,
            temperature=0.1,
            return_metadata=True
        )

        raw_response = ai_result["content"]
        response_metadata = ai_result.get("metadata") or {}
        finish_reason = response_metadata.get("finish_reason")
        if finish_reason in ("length", "MAX_TOKENS"):
            raise ValueError(
                "AI response was truncated; no assessments were persisted"
            )

        cleaned = raw_response.strip()

        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1]
            cleaned = cleaned.rsplit("```", 1)[0].strip()

        parsed = json.loads(cleaned)

        evidence_by_concept_id = {
            UUID(str(concept["id"])): [
                evidence["evidence_text"]
                for evidence in (concept.get("evidence") or [])
                if evidence.get("evidence_text")
            ]
            for concept in concepts
        }
        passages_by_concept_id = {
            UUID(str(concept["id"])): {
                UUID(str(evidence["passage_id"])):
                    evidence["passage_text"]
                for evidence in (concept.get("evidence") or [])
                if evidence.get("passage_id") and evidence.get("passage_text")
            }
            for concept in concepts
        }

        validated = validate_stage1_batch(
            parsed,
            concept_ids,
            evidence_by_concept_id,
            passages_by_concept_id,
        )

        with db_factory() as conn:
            job_status = conn.execute(
                """
                SELECT j.status, sv.status AS version_status
                FROM analysis_jobs j
                JOIN stage_versions sv
                  ON sv.id=j.stage_version_id
                 AND sv.project_id=j.project_id
                WHERE j.id=%s
                FOR UPDATE OF j, sv
                """,
                (batch["job_id"],)
            ).fetchone()
            if job_status and job_status["status"] == "cancelled":
                conn.execute(
                    """
                    UPDATE analysis_batches
                    SET status='failed',
                        error_message='Cancelled before assessment persistence',
                        locked_at=NULL,
                        worker_owner_id=NULL,
                        lease_expires_at=NULL,
                        finished_at=NOW(),
                        updated_at=NOW()
                    WHERE id=%s
                    """,
                    (batch["batch_id"],)
                )
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                    "cancelled": True
                }
            if job_status and job_status["status"] == "paused":
                conn.execute(
                    """
                    UPDATE analysis_batches
                    SET status='queued',
                        error_message='Paused after provider call completed',
                        locked_at=NULL,
                        worker_owner_id=NULL,
                        lease_expires_at=NULL,
                        finished_at=NULL,
                        updated_at=NOW()
                    WHERE id=%s
                      AND status='running'
                      AND (worker_owner_id IS NULL OR worker_owner_id=%s)
                    """,
                    (batch["batch_id"], batch.get("worker_owner_id"))
                )
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                    "paused": True
                }
            if job_status and job_status["version_status"] == "approved":
                raise ValueError(
                    "Approved stage version cannot receive AI assessments"
                )

            batch_owner_id = batch.get("worker_owner_id")
            batch_params = [batch["batch_id"]]
            batch_owner_clause = ""
            if batch_owner_id:
                batch_params.append(batch_owner_id)
                batch_owner_clause = " AND worker_owner_id=%s"
            active_batch = conn.execute(
                """
                SELECT status
                FROM analysis_batches
                WHERE id=%s
                """ + batch_owner_clause + " FOR UPDATE",
                tuple(batch_params)
            ).fetchone()
            if not active_batch or active_batch["status"] != "running":
                return {
                    "success": False,
                    "batch_index": batch["batch_index"],
                    "retrying": False,
                    "duplicate": True
                }

            for item in validated.assessments:
                conn.execute(
                    """
                    INSERT INTO concept_reviews
                    (project_id, stage_version_id, concept_id,
                     ai_assessment, ai_status)
                    VALUES (%s, %s, %s, %s, %s)
                    ON CONFLICT (stage_version_id, concept_id)
                    DO UPDATE SET
                        ai_assessment = EXCLUDED.ai_assessment,
                        ai_status = EXCLUDED.ai_status,
                        updated_at = NOW()
                    WHERE concept_reviews.researcher_decision = 'pending'
                    """,
                    (
                        batch["project_id"],
                        batch["stage_version_id"],
                        item.concept_id,
                        Jsonb(item.ai_assessment.model_dump(mode="json")),
                        item.ai_status
                    )
                )

            conn.execute(
                """
                UPDATE analysis_batches
                SET status = 'completed',
                    raw_response = %s,
                    parsed_response = %s,
                    parameters = COALESCE(parameters, '{}'::jsonb) || %s,
                    error_message = NULL,
                    locked_at = NULL,
                    worker_owner_id = NULL,
                    lease_expires_at = NULL,
                    finished_at = NOW(),
                    updated_at = NOW()
                WHERE id = %s
                  AND status = 'running'
                  AND (worker_owner_id IS NULL OR worker_owner_id=%s)
                """,
                (
                    raw_response,
                    Jsonb(validated.model_dump(mode="json")),
                    Jsonb({"response_metadata": response_metadata}),
                    batch["batch_id"],
                    batch.get("worker_owner_id")
                )
            )

            update_job_status(conn, batch["job_id"])

        return {"success": True, "batch_index": batch["batch_index"]}

    except Exception as error:
        error_text = str(error)
        non_retryable = (
            "Approved stage version cannot receive AI assessments"
            in error_text
        )
        is_rate_limit = (
            "429" in error_text or
            "rate_limit_exceeded" in error_text
        )

        if non_retryable:
            delay = 0
            final_failure = True
        elif is_rate_limit:
            match = re.search(
                r"try again in\s+([0-9.]+)s",
                error_text,
                re.IGNORECASE
            )
            delay = min(
                120,
                max(8, math.ceil(float(match.group(1))) + 3)
                if match else 30
            )
            final_failure = (
                batch["attempt_count"] >= batch["max_attempts"]
            )
        else:
            delay = min(
                60,
                5 * (2 ** max(0, batch["attempt_count"] - 1))
            )
            final_failure = (
                batch["attempt_count"] >= batch["max_attempts"]
            )

        with db_factory() as conn:
            conn.execute(
                """
                UPDATE analysis_batches
                SET status = %s,
                    raw_response = COALESCE(%s, raw_response),
                    parameters = COALESCE(parameters, '{}'::jsonb) || %s,
                    error_message = %s,
                    worker_owner_id = NULL,
                    lease_expires_at = NULL,
                    next_retry_at = CASE
                        WHEN %s THEN NULL
                        ELSE NOW() + (%s * INTERVAL '1 second')
                    END,
                    locked_at = NULL,
                    finished_at = CASE
                        WHEN %s THEN NOW()
                        ELSE NULL
                    END,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (
                    "failed" if final_failure else "queued",
                    raw_response,
                    Jsonb({"response_metadata": response_metadata}),
                    error_text[:2000],
                    final_failure,
                    delay,
                    final_failure,
                    batch["batch_id"]
                )
            )

            update_job_status(conn, batch["job_id"])

        logger.exception("Batch %s failed", batch["batch_index"])
        return {
            "success": False,
            "batch_index": batch["batch_index"],
            "retrying": not final_failure,
            "rate_limited": is_rate_limit,
            "retry_delay": delay
        }
    finally:
        stop_heartbeat.set()
        if heartbeat_thread:
            heartbeat_thread.join(timeout=1)



def recover_orphaned_jobs(db_factory):
    with db_factory() as conn:
        conn.execute(
            """
            UPDATE analysis_batches
            SET status = 'queued',
                locked_at = NULL,
                next_retry_at = NULL,
                worker_owner_id = NULL,
                lease_expires_at = NULL,
                error_message = 'Recovered after backend restart',
                updated_at = NOW()
            WHERE status = 'running'
              AND (lease_expires_at IS NULL OR lease_expires_at < NOW())
            """
        )

        recovered = conn.execute(
            """
            UPDATE analysis_jobs
            SET status = 'queued',
                updated_at = NOW()
            WHERE status = 'running'
              AND run_mode = 'test'
              AND NOT EXISTS (
                  SELECT 1
                  FROM analysis_batches
                  WHERE analysis_batches.job_id = analysis_jobs.id
                    AND analysis_batches.status = 'running'
                    AND analysis_batches.lease_expires_at >= NOW()
              )
            RETURNING id
            """
        ).fetchall()

        return [row["id"] for row in recovered]



def run_job(db_factory, job_id):
    import os
    from cryptography.fernet import Fernet

    # فقط اجرای آزمایشی مجاز است.
    with db_factory() as conn:
        job = conn.execute(
            "SELECT status, run_mode FROM analysis_jobs WHERE id=%s",
            (job_id,)
        ).fetchone()

        if not job or job["run_mode"] != "test":
            raise ValueError("Only TEST jobs can run")

        if job["status"] not in ("queued", "running"):
            return

        settings = conn.execute(
            "SELECT encrypted_api_key FROM ai_settings WHERE id=1"
        ).fetchone()

    if not settings or not settings["encrypted_api_key"]:
        raise ValueError("AI API key is not configured")

    encryption_key = os.environ.get("AI_ENCRYPTION_KEY")
    if not encryption_key:
        raise ValueError("AI_ENCRYPTION_KEY is missing")

    api_key = Fernet(encryption_key.encode()).decrypt(
        settings["encrypted_api_key"].encode()
    ).decode()

    while True:
        with db_factory() as conn:
            current = conn.execute(
                "SELECT status FROM analysis_jobs WHERE id=%s",
                (job_id,)
            ).fetchone()

            if not current or current["status"] not in ("queued", "running"):
                return

        batch = claim_batch(db_factory, job_id)

        if batch:
            batch["batch_id"] = batch["id"]
            batch["job_id"] = job_id

            result = process_batch(db_factory, batch, api_key)

            # Groq TPM protection: keep at least 65 seconds between requests.
            if result["success"] or result.get("retrying"):
                time.sleep(65)

            continue

        with db_factory() as conn:
            counts = conn.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE status='queued') AS queued,
                    COUNT(*) FILTER (WHERE status='running') AS running,
                    COUNT(*) FILTER (WHERE status='failed') AS failed,
                    MIN(next_retry_at) FILTER (WHERE status='queued') AS retry_at
                FROM analysis_batches
                WHERE job_id=%s
                """,
                (job_id,)
            ).fetchone()

            if counts["running"]:
                wait_seconds = 2
            elif counts["queued"] and counts["retry_at"]:
                wait_seconds = max(
                    1,
                    min(15, (counts["retry_at"] - __import__("datetime").datetime.now(
                        counts["retry_at"].tzinfo
                    )).total_seconds())
                )
            elif counts["queued"]:
                conn.execute(
                    """
                    UPDATE analysis_batches
                    SET status='failed',
                        error_message='Maximum attempts reached',
                        finished_at=NOW(),
                        updated_at=NOW()
                    WHERE job_id=%s AND status='queued'
                      AND attempt_count >= max_attempts
                    """,
                    (job_id,)
                )
                update_job_status(conn, job_id)
                return
            else:
                update_job_status(conn, job_id)
                return

        time.sleep(wait_seconds)
