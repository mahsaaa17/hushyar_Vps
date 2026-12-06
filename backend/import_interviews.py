import os
import json
import argparse
import psycopg

from pathlib import Path
from psycopg.types.json import Jsonb

PROJECT_ID = "15814898-4307-4539-b713-dda1c17be463"
JSON_PATH = "/tmp/dry_run_import.json"


def validate(data):
    if data.get("database_modified") is not False:
        raise ValueError("فایل ورودی، خروجی معتبر Dry Run نیست.")

    if data.get("errors") or data.get("summary", {}).get("errors", 0):
        raise ValueError("فایل دارای خطای استخراج است.")

    if data.get("summary", {}).get("warnings", 0):
        raise ValueError("فایل دارای هشدار حل‌نشده است.")

    interviews = data["interviews"]

    if len(interviews) != 13:
        raise ValueError("تعداد مصاحبه‌ها ۱۳ نیست.")

    codes = set()

    for item in interviews:
        if not item["interview"].get("sha256"):
            raise ValueError("SHA256 یک مصاحبه موجود نیست.")

        passage_keys = {p["source_key"] for p in item["passages"]}
        concept_keys = {c["source_key"] for c in item["concepts"]}

        if len(passage_keys) != len(item["passages"]):
            raise ValueError("source_key تکراری در متن‌های منبع.")

        if len(concept_keys) != len(item["concepts"]):
            raise ValueError("source_key تکراری در مفاهیم.")

        code_links = item["concept_code_links"]
        evidence_links = item["concept_evidence_links"]

        if len(code_links) != len(item["concepts"]):
            raise ValueError("تعداد ارتباط مفاهیم و کدها نادرست است.")

        if len(evidence_links) != len(item["concepts"]):
            raise ValueError("تعداد ارتباط مفاهیم و شواهد نادرست است.")

        for concept in item["concepts"]:
            if concept["source_passage_key"] not in passage_keys:
                raise ValueError("متن منبع یک مفهوم پیدا نشد.")

        for link in code_links:
            if link["concept_source_key"] not in concept_keys:
                raise ValueError("مفهوم یک ارتباط کد پیدا نشد.")

            if link["code_text"] != link["code_text"].strip():
                raise ValueError("کد نرمال‌سازی نشده است.")

            codes.add(link["code_text"])

        for link in evidence_links:
            if link["concept_source_key"] not in concept_keys:
                raise ValueError("مفهوم یک ارتباط شاهد پیدا نشد.")

            if link["passage_source_key"] not in passage_keys:
                raise ValueError("متن منبع یک ارتباط شاهد پیدا نشد.")

    summary = data["summary"]

    if len(codes) != summary["unique_codes"]:
        raise ValueError("تعداد کدهای یکتا با گزارش استخراج مطابقت ندارد.")

    print("JSON validation: OK")


def connect():
    return psycopg.connect(
        host=os.environ["DB_HOST"],
        port=os.environ.get("DB_PORT", "5432"),
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"]
    )


def project_counts(cur):
    tables = [
        "interviews",
        "source_passages",
        "meaningful_concepts",
        "initial_codes",
        "concept_code_links",
        "concept_evidence_links"
    ]

    result = {}

    for table in tables:
        cur.execute(
            f"SELECT COUNT(*) FROM {table} WHERE project_id = %s",
            (PROJECT_ID,)
        )
        result[table] = cur.fetchone()[0]

    return result


def import_data(cur, data):
    cur.execute(
        "SELECT id FROM research_projects WHERE id = %s",
        (PROJECT_ID,)
    )

    if not cur.fetchone():
        raise ValueError("پروژه مقصد در دیتابیس وجود ندارد.")

    for item in data["interviews"]:
        info = item["interview"]
        interview_code = info["interview_code"]
        sha256 = info["sha256"]

        cur.execute("""
            SELECT id, metadata->>'sha256'
            FROM interviews
            WHERE project_id = %s AND interview_code = %s
        """, (PROJECT_ID, interview_code))

        existing = cur.fetchone()

        if existing:
            interview_id, old_hash = existing

            if old_hash != sha256:
                raise ValueError(
                    f"{interview_code}: فایل موجود با فایل فعلی متفاوت است."
                )

            cur.execute("""
                SELECT
                    (SELECT COUNT(*) FROM source_passages
                     WHERE interview_id = %s),
                    (SELECT COUNT(*) FROM meaningful_concepts
                     WHERE interview_id = %s),
                    (SELECT COUNT(*) FROM concept_code_links l
                     JOIN meaningful_concepts c ON c.id = l.concept_id
                     WHERE c.interview_id = %s),
                    (SELECT COUNT(*) FROM concept_evidence_links l
                     JOIN meaningful_concepts c ON c.id = l.concept_id
                     WHERE c.interview_id = %s)
            """, (interview_id,) * 4)

            counts = cur.fetchone()
            expected = (
                len(item["passages"]),
                len(item["concepts"]),
                len(item["concept_code_links"]),
                len(item["concept_evidence_links"])
            )

            if counts != expected:
                raise ValueError(
                    f"{interview_code}: داده موجود ناقص است؛ ورود متوقف شد."
                )

            print(f"SKIP | {interview_code} | قبلاً کامل وارد شده")
            continue

        cur.execute("""
            INSERT INTO interviews
                (project_id, interview_code, title, metadata)
            VALUES (%s, %s, %s, %s)
            RETURNING id
        """, (
            PROJECT_ID,
            interview_code,
            info["title"],
            Jsonb({
                "filename": info["filename"],
                "sha256": sha256,
                "import_method": "docx_dry_run_import",
            })
        ))

        interview_id = cur.fetchone()[0]

        passage_ids = {}

        for passage in item["passages"]:
            cur.execute("""
                INSERT INTO source_passages
                    (project_id, interview_id, source_key,
                     passage_text, sequence_no, metadata)
                VALUES (%s, %s, %s, %s, %s, %s)
                RETURNING id
            """, (
                PROJECT_ID,
                interview_id,
                passage["source_key"],
                passage["passage_text"],
                passage["sequence_no"],
                Jsonb(passage.get("metadata") or {})
            ))

            passage_ids[passage["source_key"]] = cur.fetchone()[0]

        concept_ids = {}

        for concept in item["concepts"]:
            cur.execute("""
                INSERT INTO meaningful_concepts
                    (project_id, interview_id, source_key,
                     concept_text, sequence_no)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING id
            """, (
                PROJECT_ID,
                interview_id,
                concept["source_key"],
                concept["concept_text"],
                concept["sequence_no"]
            ))

            concept_ids[concept["source_key"]] = cur.fetchone()[0]

        code_ids = {}

        for code in item["codes"]:
            normalized = code["code_text"].strip()

            cur.execute("""
                INSERT INTO initial_codes
                    (project_id, code_text, description)
                VALUES (%s, %s, %s)
                ON CONFLICT (project_id, code_text)
                DO UPDATE SET code_text = EXCLUDED.code_text
                RETURNING id
            """, (
                PROJECT_ID,
                normalized,
                code.get("description")
            ))

            code_ids[normalized] = cur.fetchone()[0]

        for link in item["concept_code_links"]:
            concept_id = concept_ids[link["concept_source_key"]]
            code_id = code_ids[link["code_text"].strip()]

            cur.execute("""
                INSERT INTO concept_code_links
                    (project_id, concept_id, code_id)
                VALUES (%s, %s, %s)
            """, (PROJECT_ID, concept_id, code_id))

        for link in item["concept_evidence_links"]:
            concept_id = concept_ids[link["concept_source_key"]]
            passage_id = passage_ids[link["passage_source_key"]]

            cur.execute("""
                INSERT INTO concept_evidence_links
                    (project_id, concept_id, passage_id, evidence_text)
                VALUES (%s, %s, %s, %s)
            """, (
                PROJECT_ID,
                concept_id,
                passage_id,
                link["evidence_text"]
            ))

        raw_codes = {}

        for code in item["codes"]:
            raw_codes[code["code_text"]] = code.get("raw_values", [])

        cur.execute("""
            INSERT INTO research_audit_log
                (project_id, entity_type, entity_id, action, actor, details)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (
            PROJECT_ID,
            "interview",
            str(interview_id),
            "imported_from_docx",
            "hooshyar_importer",
            Jsonb({
                "filename": info["filename"],
                "sha256": sha256,
                "passages": len(item["passages"]),
                "concepts": len(item["concepts"]),
                "codes": len(item["codes"]),
                "raw_code_values": raw_codes,
                "audit_rows": item["audit_rows"]
            })
        ))

        print(
            f"INSERT | {interview_code} | "
            f"Passages: {len(passage_ids)} | "
            f"Concepts: {len(concept_ids)}"
        )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--commit",
        action="store_true",
        help="ثبت واقعی اطلاعات؛ بدون این گزینه فقط آزمایش انجام می‌شود."
    )
    args = parser.parse_args()

    data = json.loads(Path(JSON_PATH).read_text(encoding="utf-8"))
    validate(data)

    conn = connect()

    try:
        cur = conn.cursor()

        import_data(cur, data)

        actual = project_counts(cur)

        expected = {
            "interviews": 13,
            "source_passages": data["summary"]["passages"],
            "meaningful_concepts": data["summary"]["concepts"],
            "initial_codes": data["summary"]["unique_codes"],
            "concept_code_links": data["summary"]["concept_code_links"],
            "concept_evidence_links": data["summary"]["concept_evidence_links"]
        }

        print("\n========== DATABASE COUNTS ==========")

        for table, count in actual.items():
            print(f"{table}: {count} | Expected: {expected[table]}")

        if actual != expected:
            raise ValueError("تعداد رکوردهای دیتابیس با انتظار مطابقت ندارد.")

        if args.commit:
            conn.commit()
            print("\nCOMMIT: اطلاعات با موفقیت ثبت شدند.")
        else:
            conn.rollback()
            print("\nDRY RUN: تمام تغییرات آزمایشی ROLLBACK شدند.")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
