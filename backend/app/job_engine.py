
import json
import time
import logging
import re
import math
from uuid import UUID

from psycopg.types.json import Jsonb

from .ai_service import chat
from .schemas import validate_stage1_batch


logger = logging.getLogger("hooshyar.job_engine")

PROMPT_VERSION = "stage1-1.1"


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
        "reasoning": "دلیل ارزیابی همراه با عبارت دقیق پشتیبان از متن",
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


def claim_batch(db_factory, job_id):
    with db_factory() as conn:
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

        conn.execute(
            """
            UPDATE analysis_batches
            SET status = 'running',
                attempt_count = attempt_count + 1,
                locked_at = NOW(),
                started_at = COALESCE(started_at, NOW()),
                updated_at = NOW()
            WHERE id = %s
            """,
            (batch["id"],)
        )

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
        return batch


def update_job_status(conn, job_id):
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


def process_batch(db_factory, batch, api_key):
    project_id = batch["project_id"]
    interview_id = batch["interview_id"]
    job_id = batch["id"]  # replaced below by caller context
    raw_response = None
    response_metadata = {}

    try:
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

        cleaned = raw_response.strip()

        if cleaned.startswith("```"):
            cleaned = cleaned.split("\n", 1)[1]
            cleaned = cleaned.rsplit("```", 1)[0].strip()

        parsed = json.loads(cleaned)

        validated = validate_stage1_batch(parsed, concept_ids)

        with db_factory() as conn:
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
                        Jsonb(item.ai_assessment),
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
                    finished_at = NOW(),
                    updated_at = NOW()
                WHERE id = %s
                """,
                (
                    raw_response,
                    Jsonb(validated.model_dump(mode="json")),
                    Jsonb({"response_metadata": response_metadata}),
                    batch["batch_id"]
                )
            )

            update_job_status(conn, batch["job_id"])

        return {"success": True, "batch_index": batch["batch_index"]}

    except Exception as error:
        error_text = str(error)
        is_rate_limit = (
            "429" in error_text or
            "rate_limit_exceeded" in error_text
        )

        if is_rate_limit:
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
            final_failure = False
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
                    attempt_count = CASE
                        WHEN %s THEN GREATEST(attempt_count - 1, 0)
                        ELSE attempt_count
                    END,
                    error_message = %s,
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
                    is_rate_limit,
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



def recover_orphaned_jobs(db_factory):
    with db_factory() as conn:
        conn.execute(
            """
            UPDATE analysis_batches
            SET status = 'queued',
                locked_at = NULL,
                next_retry_at = NULL,
                error_message = 'Recovered after backend restart',
                updated_at = NOW()
            WHERE status = 'running'
            """
        )

        conn.execute(
            """
            UPDATE analysis_jobs
            SET status = 'queued',
                updated_at = NOW()
            WHERE status = 'running'
            """
        )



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
