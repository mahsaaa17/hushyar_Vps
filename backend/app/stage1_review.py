from datetime import datetime, timezone
from typing import Any

from .paradigm import to_standard


PROMPT_VERSION = "stage1/v2"
MAX_CONCEPTS_PER_BUNDLE = 20
TARGET_TOKENS = 8000


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def build_stage1_review_data(
    interview: dict[str, Any],
    passages: list[dict[str, Any]],
    concepts: list[dict[str, Any]],
) -> dict[str, Any]:
    passage_order = {
        str(passage["id"]): passage
        for passage in sorted(passages, key=lambda item: item["sequence_no"] or 0)
    }
    formatted_passages = []
    used_concept_ids: set[str] = set()

    for passage in sorted(passages, key=lambda item: item["sequence_no"] or 0):
        source_key = passage.get("source_key") or "P"
        linked = []
        for concept in concepts:
            evidence_ids = {
                str(item["passage_id"])
                for item in (concept.get("evidence") or [])
                if item.get("passage_id")
            }
            if str(passage["id"]) not in evidence_ids:
                continue
            concept_number = concept.get("sequence_no")
            codes = concept.get("codes") or []
            code = to_standard(codes[0]["code_text"]) if len(codes) == 1 else (
                "UNKNOWN" if not codes else "UNKNOWN"
            )
            linked.append({
                "number": concept_number,
                "position": code,
                "concept": concept["concept_text"],
                "concept_id": str(concept["id"]),
                "evidence_text": next(
                    (
                        item.get("evidence_text")
                        for item in (concept.get("evidence") or [])
                        if str(item.get("passage_id")) == str(passage["id"])
                    ),
                    None,
                ),
            })
            used_concept_ids.add(str(concept["id"]))

        formatted_passages.append({
            "source_key": source_key,
            "text": passage["passage_text"],
            "concepts": sorted(
                linked,
                key=lambda item: (
                    item["number"] is None,
                    item["number"] if item["number"] is not None else 0,
                ),
            ),
        })

    for concept in concepts:
        if str(concept["id"]) in used_concept_ids:
            continue
        formatted_passages.append({
            "source_key": "UNLINKED",
            "text": "",
            "concepts": [{
                "number": concept.get("sequence_no"),
                "position": (
                    to_standard((concept.get("codes") or [{}])[0].get("code_text"))
                    if len(concept.get("codes") or []) == 1
                    else "UNKNOWN"
                ),
                "concept": concept["concept_text"],
                "concept_id": str(concept["id"]),
                "evidence_text": None,
            }],
        })

    return {
        "interview": {
            "id": str(interview["id"]),
            "code": interview["interview_code"],
            "title": interview.get("title"),
        },
        "passages": formatted_passages,
    }


def format_review_data(data: dict[str, Any]) -> str:
    lines = []
    for passage in data["passages"]:
        lines.append(f"## {passage['source_key']}")
        lines.append(f"متن: {passage['text']}" if passage["text"] else "متن: نامشخص")
        for concept in passage["concepts"]:
            number = concept["number"]
            lines.append(
                f"{number} | {concept['position']} | {concept['concept']}"
            )
            if concept["evidence_text"]:
                lines.append(f"شواهد: {concept['evidence_text']}")
        lines.append("")
    return "\n".join(lines).strip()


def package_review_data(
    data: dict[str, Any],
) -> list[dict[str, Any]]:
    packages: list[list[dict[str, Any]]] = []
    current_passages: list[dict[str, Any]] = []
    current_concepts = 0
    current_tokens = 0

    for passage in data["passages"]:
        passage_text = format_review_data({
            "passages": [passage],
        })
        passage_tokens = estimate_tokens(passage_text)
        passage_concepts = len(passage["concepts"])

        would_exceed_count = (
            current_concepts + passage_concepts > MAX_CONCEPTS_PER_BUNDLE
        )
        would_exceed_tokens = (
            passage_tokens <= TARGET_TOKENS
            and current_tokens + passage_tokens > TARGET_TOKENS
            and bool(current_passages)
        )

        if current_passages and (would_exceed_count or would_exceed_tokens):
            packages.append(current_passages)
            current_passages = []
            current_concepts = 0
            current_tokens = 0

        if passage_tokens > TARGET_TOKENS:
            if current_passages:
                packages.append(current_passages)
                current_passages = []
                current_concepts = 0
                current_tokens = 0
            packages.append([passage])
            continue

        current_passages.append(passage)
        current_concepts += passage_concepts
        current_tokens += passage_tokens

    if current_passages:
        packages.append(current_passages)

    return [
        {
            "bundle_index": index,
            "passages": passages,
            "concept_numbers": [
                concept["number"]
                for passage in passages
                for concept in passage["concepts"]
                if concept["number"] is not None
            ],
            "concept_ids": [
                concept["concept_id"]
                for passage in passages
                for concept in passage["concepts"]
            ],
            "estimated_tokens": estimate_tokens(format_review_data({
                "passages": passages,
            })),
        }
        for index, passages in enumerate(packages, start=1)
    ]
