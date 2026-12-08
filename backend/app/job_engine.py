
import json
import time
import logging
import re
import math
import threading
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from .ai_service import ProviderError, chat
from .schemas import (
    canonical_paradigm_category,
    original_paradigm_category,
    validate_stage1_batch,
    validate_stage1_audit_batch,
    validate_stage2_batch,
    validate_phase4_batch,
    validate_phase5_batch,
)


logger = logging.getLogger("hooshyar.job_engine")

PROMPT_VERSION = "stage1-2.0"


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


def build_messages(concepts, original_interview=None):
    user_data = {
        "task": "ممیزی مستقل صورت‌بندی مفهوم و طبقه‌بندی پارادایمی",
        "original_interview": original_interview or [],
        "concepts": concepts
    }

    return [
        {"role": "system", "content": STAGE1_AUDIT_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(user_data, ensure_ascii=False, default=str)
        }
    ]


STAGE1_AUDIT_SYSTEM_PROMPT = """
تو دستیار ممیزی علمی مفاهیم در پژوهش نظریه داده‌بنیاد اشتراوس و کوربین هستی.
برای هر concept_id ورودی دقیقاً یک ارزیابی مستقل تولید کن؛ مفهوم جدید نساز و
هیچ مفهومی را حذف، ادغام، تفکیک یا از نو استخراج نکن.

دو ارزیابی مستقل الزامی است:
1) formulation.outcome: approved_unchanged، needs_revision یا
researcher_review_required. فقط دقت،
وفاداری، وضوح و ایجاز عبارت مفهوم را بررسی کن. در صورت نیاز فقط یک عبارت
پیشنهادی دقیق بنویس.
2) paradigm.outcome: approved_unchanged، needs_revision یا
researcher_review_required. نقش مفهوم را در روایت بررسی کن، نه صرفاً واژگانش.
مقوله‌های مجاز برای proposed_category عبارت‌اند از causal_conditions،
context، intervening_conditions، action_interaction و consequences.
کدهای موجود را فقط ممیزی و اصلاح دسته‌بندی کن؛ کد یا مفهوم جدیدی تولید نکن
و پیشنهاد کد فقط به‌عنوان جایگزینی برای کد/دسته‌بندی موجود با یک مقدار مجاز باشد.
برای شواهد ناکافی حدس نزن و researcher_review_required برگردان.
هیچ مقوله مرکزی، رابطه یا مدل نظری تعیین نکن.

برای شواهد کافی، یک نقل‌قول کوتاه و عیناً موجود در passage_text و همان
passage_id را با حداکثر ۲۴۰ نویسه برگردان. دسته پیشنهادی را فقط وقتی
outcome برابر needs_revision است پر کن؛ برای approved_unchanged آن را null
قرار بده. در نبود منبع/شاهد کافی، passage_id و evidence_quote
را null، evidence_assessment را insufficient یا source_not_found، و outcome
هر دو ارزیابی را researcher_review_required قرار بده.
از متن کامل مصاحبه فقط برای فهم زمینه و نقش مفاهیم استفاده کن؛ نقل‌قول باید
از passage پیوندخورده به همان مفهوم باشد. از مصاحبه دیگر استفاده نکن.
همه شناسه‌ها باید عیناً از ورودی باشند.

خروجی فقط JSON معتبر با شکل زیر باشد:
{"assessments":[{"concept_id":"UUID","assessment":{
 "formulation":{"outcome":"approved_unchanged|needs_revision|researcher_review_required",
   "proposed_text":null,"reasoning":"..."},
 "paradigm":{"outcome":"approved_unchanged|needs_revision|researcher_review_required",
   "proposed_category":null,"reasoning":"..."},
 "evidence_passage_id":"UUID or null","evidence_quote":"exact quote or null",
 "evidence_assessment":"sufficient|insufficient|source_not_found",
 "evidence_reasoning":"..."}}]}
"""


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
                    jsonb_build_object('id', ic.id, 'category', ic.code_text)
                    ORDER BY ic.code_text
                )
                FROM concept_code_links ccl
                JOIN initial_codes ic
                  ON ic.id = ccl.code_id
                 AND ic.project_id = ccl.project_id
                WHERE ccl.concept_id = c.id
                  AND ccl.project_id = c.project_id
            ), '[]'::jsonb) AS original_paradigm_categories,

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
            ), '[]'::jsonb) AS evidence,
            COALESCE((
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'passage_id', context_passage.id,
                        'source_key', context_passage.source_key,
                        'passage_text', context_passage.passage_text
                    )
                    ORDER BY context_passage.sequence_no
                )
                FROM source_passages context_passage
                WHERE context_passage.project_id = c.project_id
                  AND context_passage.interview_id = c.interview_id
                  AND EXISTS (
                      SELECT 1
                      FROM concept_evidence_links linked_evidence
                      JOIN source_passages linked_passage
                        ON linked_passage.id = linked_evidence.passage_id
                       AND linked_passage.project_id = linked_evidence.project_id
                      WHERE linked_evidence.project_id = c.project_id
                        AND linked_evidence.concept_id = c.id
                        AND ABS(context_passage.sequence_no - linked_passage.sequence_no) <= 1
                  )
            ), '[]'::jsonb) AS surrounding_context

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
            c.concept_text AS original_concept_text,
            cr.approved_concept_text AS concept_text,
            cr.approved_paradigm_category AS paradigm_category,
            cr.original_paradigm_categories,
            cr.stage_version_id AS stage1_version_id,
            c.interview_id,
            cr.evidence_passage_id AS reviewed_evidence_passage_id,
            c.sequence_no,
            COALESCE((
                SELECT jsonb_agg(
                    jsonb_build_object(
                        'id', ic.id,
                        'code_text', ic.code_text,
                        'description', ic.description,
                        'concept_id', ccl.concept_id
                    )
                    ORDER BY ic.code_text, ic.id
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
        JOIN concept_reviews cr
          ON cr.project_id=c.project_id
         AND cr.concept_id=c.id
         AND cr.stage_version_id=%s
        WHERE c.project_id=%s
          AND c.interview_id=%s
          AND cr.formulation_decision IN (
              'approved_original', 'accepted_suggestion',
              'modified', 'rejected_suggestion'
          )
          AND cr.paradigm_decision IN (
              'approved_original', 'accepted_suggestion',
              'modified', 'rejected_suggestion'
          )
          AND cr.approved_concept_text IS NOT NULL
          AND cr.approved_paradigm_category IS NOT NULL
          AND cr.ai_formulation_status IS NOT NULL
          AND NULLIF(BTRIM(cr.ai_formulation_reasoning), '') IS NOT NULL
          AND (
              (cr.ai_formulation_status='needs_revision'
               AND NULLIF(BTRIM(cr.ai_formulation_suggestion), '') IS NOT NULL)
              OR (cr.ai_formulation_status IN (
                  'approved_unchanged', 'researcher_review_required'
              ) AND cr.ai_formulation_suggestion IS NULL)
          )
          AND cr.ai_paradigm_status IS NOT NULL
          AND NULLIF(BTRIM(cr.ai_paradigm_reasoning), '') IS NOT NULL
          AND (
              (cr.ai_paradigm_status='needs_revision'
               AND NULLIF(BTRIM(cr.ai_paradigm_suggestion), '') IS NOT NULL)
              OR (cr.ai_paradigm_status IN (
                  'approved_unchanged', 'researcher_review_required'
              ) AND cr.ai_paradigm_suggestion IS NULL)
          )
          AND cr.evidence_assessment='sufficient'
          AND cr.evidence_passage_id IS NOT NULL
          AND NULLIF(BTRIM(cr.evidence_quote), '') IS NOT NULL
          AND EXISTS (
              SELECT 1
              FROM concept_evidence_links cel
              JOIN source_passages sp
                ON sp.id=cel.passage_id
               AND sp.project_id=cel.project_id
              WHERE cel.project_id=cr.project_id
                AND cel.concept_id=cr.concept_id
                AND cel.passage_id=cr.evidence_passage_id
                AND POSITION(cr.evidence_quote IN sp.passage_text) > 0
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
You are an academic qualitative researcher using Strauss and Corbin grounded theory.
Analyze one complete interview using the supplied transcript and only researcher-approved
Stage 1 concepts and researcher-confirmed source codes. Preserve their original IDs.

Develop an open, evidence-grounded hierarchy of categories, subcategories, properties,
and dimensions. Do not force categories into the five paradigm roles. Independently
propose a paradigm role for each category using only:
causal_conditions, context, intervening_conditions, action_interaction, consequences.
Use a null category_type and an uncertain paradigm_ai_status when the evidence does not
support a role. Propose a central phenomenon separately.

Every item and the central phenomenon must cite concept IDs and exact verbatim quotes
from the corresponding linked passage. Never invent or paraphrase quotations. Include
every approved concept and confirmed code in an item, or put it in unassigned_inputs
with a specific evidence-based reason. Unassigned inputs may include a concept with no
codes, or a confirmed code linked to that concept.

Return JSON with this shape:
{
  "central_phenomenon": "string",
  "central_phenomenon_source_concept_ids": ["uuid"],
  "central_phenomenon_source_code_ids": ["uuid"],
  "central_phenomenon_source_code_links": [
    {"concept_id": "uuid", "code_id": "uuid"}
  ],
  "central_phenomenon_evidence_links": [
    {"concept_id": "uuid", "passage_id": "uuid", "code_id": "uuid or null",
     "evidence_quote": "exact quotation"}
  ],
  "ai_status": "acceptable | needs_revision | uncertain",
  "ai_assessment": {},
  "items": [{
    "item_key": "unique key",
    "parent_key": "parent item_key or null",
    "item_type": "category | subcategory | property | dimension",
    "name": "proposed name",
    "description": "explanation or null",
    "abstraction_level": 0,
    "category_type": "paradigm role or null",
    "paradigm_ai_status": "acceptable | needs_revision | uncertain or null for non-category items",
    "paradigm_ai_assessment": {"reasoning": "evidence-grounded rationale"},
    "source_concept_ids": ["uuid"],
    "source_code_ids": ["uuid"],
    "source_code_links": [{"concept_id": "uuid", "code_id": "uuid"}],
    "evidence_links": [
      {"concept_id": "uuid", "passage_id": "uuid", "code_id": "uuid or null",
       "evidence_quote": "exact quotation"}
    ],
    "ai_status": "acceptable | needs_revision | uncertain",
    "ai_assessment": {}
  }],
  "unassigned_inputs": [{
    "concept_id": "uuid",
    "source_code_ids": ["uuid"],
    "reason": "specific reason",
    "evidence_links": [
      {"concept_id": "uuid", "passage_id": "uuid", "code_id": "uuid or null",
       "evidence_quote": "exact quotation"}
    ],
    "ai_status": "acceptable | needs_revision | uncertain"
  }]
}

All output is a proposal requiring independent researcher decisions for item wording
and paradigm classification. Return only valid JSON, with no prose or markdown.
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
            snapshot_row = conn.execute(
                """
                SELECT input_snapshot, stage1_version_id, interview_id,
                       source_concept_ids, source_code_ids
                FROM stage2_analysis_input_snapshots
                WHERE analysis_job_id=%s
                """,
                (batch["job_id"],),
            ).fetchone()
            if not snapshot_row:
                raise ValueError(
                    "Stage 2 analysis input snapshot is missing"
                )
            input_snapshot = snapshot_row["input_snapshot"]
        concepts = input_snapshot["concepts"]
        approved_ids = [UUID(str(row["id"])) for row in concepts]
        code_concept_ids = {}
        for concept in concepts:
            for code in concept.get("codes", []):
                code_concept_ids.setdefault(UUID(str(code["id"])), set()).add(
                    UUID(str(concept["id"]))
                )
        approved_code_ids = list(code_concept_ids)
        batch_concept_ids = {
            UUID(str(concept_id))
            for concept_id in (batch.get("input_payload") or {}).get(
                "concept_ids", []
            )
        }
        snapshot_concept_ids = {
            UUID(str(concept_id))
            for concept_id in (snapshot_row["source_concept_ids"] or [])
        }
        snapshot_code_ids = {
            UUID(str(code_id))
            for code_id in (snapshot_row["source_code_ids"] or [])
        }
        if (
            UUID(str(snapshot_row["interview_id"])) != UUID(str(interview_id))
            or set(approved_ids) != snapshot_concept_ids
            or set(approved_code_ids) != snapshot_code_ids
            or batch_concept_ids != snapshot_concept_ids
        ):
            raise ValueError("Stage 2 input snapshot provenance is inconsistent")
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
                        "input_snapshot": input_snapshot,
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
            approved_code_ids,
            code_concept_ids,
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

            existing_proposal = conn.execute(
                """
                SELECT id
                FROM axial_coding_proposals
                WHERE project_id=%s
                  AND stage_version_id=%s
                  AND interview_id=%s
                  AND researcher_decision='pending'
                FOR UPDATE
                """,
                (project_id, stage_version_id, interview_id),
            ).fetchone()
            proposal_id = existing_proposal["id"] if existing_proposal else None
            if proposal_id:
                decisions = conn.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1 FROM axial_coding_categories
                        WHERE proposal_id=%s
                          AND (researcher_decision <> 'pending'
                               OR paradigm_decision NOT IN ('pending'))
                    ) OR EXISTS (
                        SELECT 1 FROM axial_coding_unassigned_inputs
                        WHERE proposal_id=%s
                          AND researcher_decision <> 'pending'
                    ) AS has_decisions
                    """,
                    (proposal_id, proposal_id),
                ).fetchone()
                if decisions["has_decisions"]:
                    raise ValueError(
                        "A researcher decision already exists for this Stage 2 proposal"
                    )
                conn.execute(
                    "DELETE FROM axial_coding_categories WHERE proposal_id=%s",
                    (proposal_id,),
                )
                conn.execute(
                    "DELETE FROM axial_coding_unassigned_inputs WHERE proposal_id=%s",
                    (proposal_id,),
                )
            proposal = conn.execute(
                """
                INSERT INTO axial_coding_proposals
                    (project_id, stage_version_id, interview_id,
                     central_phenomenon, ai_assessment, ai_status,
                     source_concept_ids, source_code_ids, source_code_links,
                     evidence_links, central_phenomenon_source_concept_ids,
                     central_phenomenon_source_code_ids,
                     central_phenomenon_source_code_links)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (stage_version_id, interview_id)
                DO UPDATE SET
                    central_phenomenon=EXCLUDED.central_phenomenon,
                    ai_assessment=EXCLUDED.ai_assessment,
                    ai_status=EXCLUDED.ai_status,
                    source_concept_ids=EXCLUDED.source_concept_ids,
                    source_code_ids=EXCLUDED.source_code_ids,
                    source_code_links=EXCLUDED.source_code_links,
                    evidence_links=EXCLUDED.evidence_links,
                    central_phenomenon_source_concept_ids=
                        EXCLUDED.central_phenomenon_source_concept_ids,
                    central_phenomenon_source_code_ids=
                        EXCLUDED.central_phenomenon_source_code_ids,
                    central_phenomenon_source_code_links=
                        EXCLUDED.central_phenomenon_source_code_links,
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
                    validated.ai_status,
                    [str(item) for item in approved_ids],
                    [str(item) for item in approved_code_ids],
                    Jsonb([
                        {
                            "concept_id": str(concept["id"]),
                            "code_id": str(code["id"]),
                        }
                        for concept in concepts
                        for code in concept.get("codes", [])
                    ]),
                    Jsonb([
                        item.model_dump(mode="json")
                        for item in validated.central_phenomenon_evidence_links
                    ]),
                    [str(item) for item in validated.central_phenomenon_source_concept_ids],
                    [str(item) for item in validated.central_phenomenon_source_code_ids],
                    Jsonb([
                        item.model_dump(mode="json")
                        for item in validated.central_phenomenon_source_code_links
                    ]),
                ),
            ).fetchone()
            if not proposal:
                raise ValueError(
                    "A researcher decision already exists for this Stage 2 proposal"
                )

            item_ids = {}
            pending_items = list(validated.items)
            while pending_items:
                remaining = []
                progressed = False
                for item in pending_items:
                    if item.parent_key and item.parent_key not in item_ids:
                        remaining.append(item)
                        continue
                    parent_item_id = (
                        item_ids[item.parent_key] if item.parent_key else None
                    )
                    inserted = conn.execute(
                        """
                        INSERT INTO axial_coding_categories
                            (project_id, proposal_id, category_type, item_type,
                             parent_item_id, proposed_text, description,
                             abstraction_level, source_concept_ids,
                             source_code_ids, source_code_links, evidence_links, ai_assessment,
                             ai_status, paradigm_ai_status, paradigm_ai_assessment,
                             paradigm_decision)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s,
                                %s, %s, %s, %s, %s, %s, %s, %s)
                        RETURNING id
                        """,
                        (
                            project_id,
                            proposal["id"],
                            item.category_type,
                            item.item_type,
                            parent_item_id,
                            item.name,
                            item.description,
                            item.abstraction_level,
                            [str(value) for value in item.source_concept_ids],
                            [str(value) for value in item.source_code_ids],
                            Jsonb([
                                link.model_dump(mode="json")
                                for link in item.source_code_links
                            ]),
                            Jsonb([
                                link.model_dump(mode="json")
                                for link in item.evidence_links
                            ]),
                            Jsonb(item.ai_assessment),
                            item.ai_status,
                            item.paradigm_ai_status,
                            Jsonb(item.paradigm_ai_assessment),
                            "pending" if item.item_type == "category" else None,
                        ),
                    ).fetchone()
                    item_ids[item.item_key] = inserted["id"]
                    progressed = True
                if not progressed:
                    raise ValueError("Stage 2 item hierarchy contains a cycle")
                pending_items = remaining

            for unassigned in validated.unassigned_inputs:
                conn.execute(
                    """
                    INSERT INTO axial_coding_unassigned_inputs
                        (project_id, proposal_id, concept_id, source_code_ids,
                         reason, evidence_links, ai_status)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        project_id,
                        proposal["id"],
                        unassigned.concept_id,
                        [str(value) for value in unassigned.source_code_ids],
                        unassigned.reason,
                        Jsonb([
                            link.model_dump(mode="json")
                            for link in unassigned.evidence_links
                        ]),
                        unassigned.ai_status,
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
            interview_passages = conn.execute(
                """
                SELECT id, source_key, passage_text
                FROM source_passages
                WHERE project_id=%s AND interview_id=%s
                ORDER BY sequence_no, id
                """,
                (project_id, interview_id),
            ).fetchall()

        messages = build_messages(concepts, interview_passages)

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

        passages_by_concept_id = {
            UUID(str(concept["id"])): {
                UUID(str(evidence["passage_id"])):
                    evidence["passage_text"]
                for evidence in (concept.get("evidence") or [])
                if evidence.get("passage_id") and evidence.get("passage_text")
            }
            for concept in concepts
        }

        validated = validate_stage1_audit_batch(
            parsed,
            concept_ids,
            passages_by_concept_id,
            {
                UUID(str(concept["id"])): concept["concept_text"]
                for concept in concepts
            },
            {
                UUID(str(concept["id"])):
                    concept.get("original_paradigm_categories") or []
                for concept in concepts
            },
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
                assessment = item.assessment
                formulation = assessment.formulation
                paradigm = assessment.paradigm
                legacy_status = (
                    "uncertain"
                    if (
                        formulation.outcome == "researcher_review_required"
                        or paradigm.outcome == "researcher_review_required"
                    )
                    else "needs_revision"
                    if (
                        formulation.outcome == "needs_revision"
                        or paradigm.outcome == "needs_revision"
                    )
                    else "acceptable"
                )
                concept = next(
                    concept for concept in concepts
                    if UUID(str(concept["id"])) == item.concept_id
                )
                conn.execute(
                    """
                    INSERT INTO concept_reviews
                    (project_id, stage_version_id, concept_id,
                     original_paradigm_categories, ai_assessment, ai_status,
                     ai_formulation_status, ai_formulation_suggestion,
                     ai_formulation_reasoning, ai_paradigm_status,
                     ai_paradigm_suggestion, ai_paradigm_reasoning,
                     evidence_passage_id, evidence_quote,
                     evidence_assessment, evidence_reasoning)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s)
                    ON CONFLICT (stage_version_id, concept_id)
                    DO UPDATE SET
                        ai_assessment = CASE
                            WHEN concept_reviews.formulation_decision='pending'
                             AND concept_reviews.paradigm_decision='pending'
                            THEN EXCLUDED.ai_assessment
                            ELSE concept_reviews.ai_assessment
                        END,
                        ai_status = CASE
                            WHEN concept_reviews.formulation_decision='pending'
                             AND concept_reviews.paradigm_decision='pending'
                            THEN EXCLUDED.ai_status
                            ELSE concept_reviews.ai_status
                        END,
                        ai_formulation_status = CASE
                            WHEN concept_reviews.formulation_decision='pending'
                            THEN EXCLUDED.ai_formulation_status
                            ELSE concept_reviews.ai_formulation_status
                        END,
                        ai_formulation_suggestion = CASE
                            WHEN concept_reviews.formulation_decision='pending'
                            THEN EXCLUDED.ai_formulation_suggestion
                            ELSE concept_reviews.ai_formulation_suggestion
                        END,
                        ai_formulation_reasoning = CASE
                            WHEN concept_reviews.formulation_decision='pending'
                            THEN EXCLUDED.ai_formulation_reasoning
                            ELSE concept_reviews.ai_formulation_reasoning
                        END,
                        ai_paradigm_status = CASE
                            WHEN concept_reviews.paradigm_decision IN
                                 ('pending','researcher_review_required')
                            THEN EXCLUDED.ai_paradigm_status
                            ELSE concept_reviews.ai_paradigm_status
                        END,
                        ai_paradigm_suggestion = CASE
                            WHEN concept_reviews.paradigm_decision IN
                                 ('pending','researcher_review_required')
                            THEN EXCLUDED.ai_paradigm_suggestion
                            ELSE concept_reviews.ai_paradigm_suggestion
                        END,
                        ai_paradigm_reasoning = CASE
                            WHEN concept_reviews.paradigm_decision IN
                                 ('pending','researcher_review_required')
                            THEN EXCLUDED.ai_paradigm_reasoning
                            ELSE concept_reviews.ai_paradigm_reasoning
                        END,
                        evidence_passage_id = EXCLUDED.evidence_passage_id,
                        evidence_quote = EXCLUDED.evidence_quote,
                        evidence_assessment = EXCLUDED.evidence_assessment,
                        evidence_reasoning = EXCLUDED.evidence_reasoning,
                        updated_at = NOW()
                    """,
                    (
                        batch["project_id"],
                        batch["stage_version_id"],
                        item.concept_id,
                        Jsonb(concept.get("original_paradigm_categories") or []),
                        Jsonb(assessment.model_dump(mode="json")),
                        legacy_status,
                        formulation.outcome,
                        formulation.proposed_text,
                        formulation.reasoning,
                        paradigm.outcome,
                        paradigm.proposed_category,
                        paradigm.reasoning,
                        assessment.evidence_passage_id,
                        assessment.evidence_quote,
                        assessment.evidence_assessment,
                        assessment.evidence_reasoning,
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
        provider_category = (
            error.category if isinstance(error, ProviderError) else None
        )
        fatal_provider_error = provider_category in {
            "authentication", "model", "missing_api_key", "quota",
            "unsupported_provider",
        }
        non_retryable = fatal_provider_error or (
            "Approved stage version cannot receive AI assessments"
            in error_text
        )
        is_rate_limit = (
            provider_category == "rate_limit" or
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
            "stop_job": provider_category == "quota",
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

            if result.get("stop_job"):
                with db_factory() as conn:
                    conn.execute(
                        """
                        UPDATE analysis_batches
                        SET status='failed',
                            error_message='Provider quota is unavailable',
                            next_retry_at=NULL,
                            finished_at=NOW(),
                            updated_at=NOW()
                        WHERE job_id=%s AND status='queued'
                        """,
                        (job_id,),
                    )
                    update_job_status(conn, job_id)
                return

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
