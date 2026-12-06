from pathlib import Path
from zipfile import ZipFile
from collections import defaultdict
from hashlib import sha256
import xml.etree.ElementTree as ET
import json
import re
import sys

FOLDER = Path("/opt/hooshyar/data/interviews")
OUTPUT = Path("/opt/hooshyar/data/outputs/dry_run_import.json")

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
NS = {"w": W[1:-1]}


def cell_text(cell):
    return "".join(
        node.text or ""
        for node in cell.findall(".//w:t", NS)
    )


def merge_status(cell):
    node = cell.find("./w:tcPr/w:vMerge", NS)
    if node is None:
        return "-"
    return node.get(W + "val", "continue")


def interview_number(path):
    match = re.search(r"مصاحبه\s*شماره\s*(\d+)", path.stem)
    return int(match.group(1)) if match else None


def file_hash(path):
    digest = sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def extract_file(path):
    number = interview_number(path)

    if number is None:
        raise ValueError("شماره مصاحبه از نام فایل قابل استخراج نیست")

    with ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))

    body = root.find("./w:body", NS)
    tables = body.findall("./w:tbl", NS)

    candidates = []

    for table_index, table in enumerate(tables, 1):
        rows = table.findall("./w:tr", NS)
        if not rows:
            continue

        headers = [
            cell_text(cell).strip()
            for cell in rows[0].findall("./w:tc", NS)
        ]

        if headers in (["متن مصاحبه", "مفاهیم معنادار", "کد"], ["متن مصاحبه", "مفاهیم معنادار", "کد گذاری"]):
            candidates.append((table_index, rows))

    if len(candidates) != 1:
        raise ValueError(
            f"تعداد جدول‌های اصلی شناسایی‌شده: {len(candidates)}"
        )

    table_index, rows = candidates[0]

    interview_code = f"INT-{number:03d}"
    passages = []
    concepts = []
    codes = {}
    concept_code_links = []
    concept_evidence_links = []
    audit_rows = []
    warnings = []

    active_passage = None
    passage_counter = 0

    for word_row, row in enumerate(rows[1:], 2):
        cells = row.findall("./w:tc", NS)

        if len(cells) != 3:
            audit_rows.append({
                "word_row": word_row,
                "issue": "COLUMN_COUNT",
                "actual": len(cells)
            })
            warnings.append(
                f"ردیف {word_row}: تعداد ستون‌ها سه نیست."
            )
            active_passage = None
            continue

        passage_text = cell_text(cells[0])
        concept_text = cell_text(cells[1])
        code_text = cell_text(cells[2])
        merge = merge_status(cells[0])

        passage = None

        if merge == "restart":
            active_passage = None

            if passage_text.strip():
                passage_counter += 1
                passage = {
                    "source_key": (
                        f"I{number:02d}-P{passage_counter:04d}"
                    ),
                    "passage_text": passage_text,
                    "sequence_no": passage_counter,
                    "metadata": {
                        "filename": path.name,
                        "word_table": table_index,
                        "start_word_row": word_row
                    }
                }
                passages.append(passage)
                active_passage = passage

        elif merge == "continue":
            passage = active_passage

            if passage_text.strip():
                warnings.append(
                    f"ردیف {word_row}: سلول ادامه ادغام دارای متن است."
                )

        elif passage_text.strip():
            passage_counter += 1
            passage = {
                "source_key": (
                    f"I{number:02d}-P{passage_counter:04d}"
                ),
                "passage_text": passage_text,
                "sequence_no": passage_counter,
                "metadata": {
                    "filename": path.name,
                    "word_table": table_index,
                    "start_word_row": word_row
                }
            }
            passages.append(passage)
            active_passage = passage

        else:
            active_passage = None

        if not any(
            value.strip()
            for value in [passage_text, concept_text, code_text]
        ):
            audit_rows.append({
                "word_row": word_row,
                "issue": "FULLY_EMPTY_ROW",
                "merged_passage_key": (
                    passage["source_key"] if passage else None
                )
            })
            continue

        concept = None

        if concept_text.strip():
            concept = {
                "source_key": f"I{number:02d}-R{word_row:04d}",
                "concept_text": concept_text,
                "sequence_no": word_row - 1,
                "source_passage_key": (
                    passage["source_key"] if passage else None
                ),
                "original_word_row": word_row
            }
            concepts.append(concept)

            if passage:
                concept_evidence_links.append({
                    "concept_source_key": concept["source_key"],
                    "passage_source_key": passage["source_key"],
                    "evidence_text": passage["passage_text"]
                })
            else:
                warnings.append(
                    f"ردیف {word_row}: مفهوم بدون متن منبع."
                )

        code = None

        if code_text.strip():
            normalized_code = code_text.strip()

            if normalized_code not in codes:
                codes[normalized_code] = {
                    "code_text": normalized_code,
                    "description": None,
                    "source_rows": [],
                    "raw_values": []
                }

            code = codes[normalized_code]
            code["source_rows"].append(word_row)

            if code_text not in code["raw_values"]:
                code["raw_values"].append(code_text)

        if concept and code:
            concept_code_links.append({
                "concept_source_key": concept["source_key"],
                "code_text": code["code_text"]
            })

        elif code and not concept:
            warnings.append(
                f"ردیف {word_row}: کد بدون مفهوم."
            )

        if concept_text.strip() and not code_text.strip():
            audit_rows.append({
                "word_row": word_row,
                "issue": "EMPTY_CODE"
            })

        if code_text.strip() and not concept_text.strip():
            audit_rows.append({
                "word_row": word_row,
                "issue": "EMPTY_CONCEPT"
            })

    return {
        "interview": {
            "interview_code": interview_code,
            "title": path.stem,
            "filename": path.name,
            "sha256": file_hash(path)
        },
        "passages": passages,
        "concepts": concepts,
        "codes": list(codes.values()),
        "concept_code_links": concept_code_links,
        "concept_evidence_links": concept_evidence_links,
        "audit_rows": audit_rows,
        "warnings": warnings
    }


def main():
    files = sorted(
        FOLDER.glob("*.docx"),
        key=lambda p: (
            interview_number(p) is None,
            interview_number(p) or 0,
            p.name
        )
    )

    report = {
        "mode": "DRY_RUN_ONLY",
        "database_modified": False,
        "interviews": [],
        "errors": []
    }

    seen_numbers = set()

    for path in files:
        number = interview_number(path)

        try:
            if number is None:
                raise ValueError("شماره مصاحبه در نام فایل وجود ندارد")

            if number in seen_numbers:
                raise ValueError(
                    f"شماره مصاحبه {number} تکراری است"
                )

            seen_numbers.add(number)
            result = extract_file(path)
            report["interviews"].append(result)

            print(
                f"OK | {path.name} | "
                f"Passages: {len(result['passages'])} | "
                f"Concepts: {len(result['concepts'])} | "
                f"Codes: {len(result['codes'])} | "
                f"Warnings: {len(result['warnings'])}"
            )

        except Exception as error:
            report["errors"].append({
                "filename": path.name,
                "error": str(error)
            })
            print(f"ERROR | {path.name} | {error}")

    all_interviews = report["interviews"]

    report["summary"] = {
        "files_found": len(files),
        "interviews_processed": len(all_interviews),
        "passages": sum(
            len(item["passages"]) for item in all_interviews
        ),
        "concepts": sum(
            len(item["concepts"]) for item in all_interviews
        ),
        "unique_codes": len({
            code["code_text"]
            for item in all_interviews
            for code in item["codes"]
        }),
        "concept_code_links": sum(
            len(item["concept_code_links"])
            for item in all_interviews
        ),
        "concept_evidence_links": sum(
            len(item["concept_evidence_links"])
            for item in all_interviews
        ),
        "audit_rows": sum(
            len(item["audit_rows"]) for item in all_interviews
        ),
        "errors": len(report["errors"]),
        "warnings": sum(
            len(item["warnings"]) for item in all_interviews
        )
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    print("\n========== DRY RUN SUMMARY ==========")
    print(json.dumps(
        report["summary"],
        ensure_ascii=False,
        indent=2
    ))
    print(f"\nJSON OUTPUT: {OUTPUT}")
    print("DATABASE MODIFIED: NO")


if __name__ == "__main__":
    main()
