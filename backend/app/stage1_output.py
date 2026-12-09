import re
import unicodedata
from typing import Any

from .paradigm import to_standard


SAME_LABELS = {
    "same", "بدون تغییر", "همان", "ندارد", "تغییری ندارد", "-", "s"
}


def normalize_output(text: str) -> tuple[str, list[dict[str, Any]]]:
    repair_log: list[dict[str, Any]] = []
    original = text

    normalized = unicodedata.normalize("NFKC", text)
    normalized = normalized.translate(str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789"))
    normalized = normalized.replace("\u200e", "").replace("\u200f", "")
    normalized = normalized.replace("\u202a", "").replace("\u202b", "")
    normalized = normalized.replace("\u202c", "").replace("\u202d", "").replace("\u202e", "")
    normalized = normalized.replace("ي", "ی").replace("ك", "ک")

    replacements = [
        ("```text", "```"),
        ("```json", "```"),
        ("```", ""),
        ("**", ""),
        ("__", ""),
        ("`", ""),
    ]
    for old, new in replacements:
        if old in normalized:
            repair_log.append({"repair": "markdown_formatting", "removed": old})
            normalized = normalized.replace(old, new)

    normalized = re.sub(r"(?m)^\\[ \t]*$", "", normalized)
    normalized = re.sub(r"(?m)^\\\n", "\n", normalized)

    normalized = re.sub(r"(?m)^\s*(?:[-*•▪◦]|>\s*)\s*", "", normalized)
    normalized = re.sub(r"[ \t]+([:：])", r"\1", normalized)
    normalized = re.sub(r"([:：])[ \t]+", r"\1 ", normalized)
    normalized = re.sub(r"[ \t]+\n", "\n", normalized)
    normalized = normalized.strip()

    if normalized != original:
        repair_log.insert(0, {
            "repair": "unicode_and_text_normalization",
            "details": "NFKC, digit conversion, directional marks and Persian letters normalized",
        })
    return normalized, repair_log


def parse_concept_numbers(text: str) -> list[int]:
    normalized = text.replace("،", ",")
    numbers: list[int] = []
    for part in normalized.split(","):
        part = part.strip()
        if not part:
            continue
        if re.fullmatch(r"\d+\s*[-–]\s*\d+", part):
            start, end = re.split(r"\s*[-–]\s*", part)
            numbers.extend(range(int(start), int(end) + 1))
        elif part.isdigit():
            numbers.append(int(part))
    return list(dict.fromkeys(numbers))


def parse_output(
    normalized_text: str,
    input_numbers: list[int],
    *,
    require_code_status: bool = False,
) -> dict[str, Any]:
    text = normalized_text.replace("：", ":")
    same_numbers: list[int] = []
    blocks: dict[int, dict[str, Any]] = {}
    warnings: list[str] = []

    same_match = re.search(
        r"(?ims)^(?:##\s*)?(?:SAME|بدون تغییر|همان|ندارد|تغییری ندارد)\s*:?\s*(.*)",
        text,
    )
    if same_match:
        same_section = same_match.group(1)
        same_section = re.split(r"\n\s*(?:##\s*(?!SAME)|END)\b", same_section, maxsplit=1)[0]
        same_numbers = parse_concept_numbers(same_section)

    heading_re = re.compile(
        r"(?im)^"
        r"(?:"
        r"##+\s*(?:مفهوم\s*)?"
        r"|###?\s*(?:بازبینی\s+مفهوم|مفهوم|concept)\s*"
        r"|(?:بازبینی\s+مفهوم|مفهوم|concept)\s*"
        r")"
        r"([0-9۰-۹]+)\b"
    )
    matches = list(heading_re.finditer(text))
    for index, match in enumerate(matches):
        number = int(match.group(1).translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
        block_text = text[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(text)]

        def field(label_pattern: str) -> str | None:
            field_match = re.search(
                rf"(?im)^\s*(?:{label_pattern})\s*[:：]\s*(.+?)\s*$",
                block_text,
            )
            return field_match.group(1).strip() if field_match else None

        registered_code = field(r"registered_code|کد ثبت‌شده پژوهشگر")
        code = field(
            r"code|کد|جایگاه|position|موقعیت|کد پیشنهادی|جایگاه پیشنهادی"
        )
        code_status_raw = field(r"code_status|وضعیت کد")
        concept = field(r"concept|مفهوم|مفهوم پیشنهادی|صورت‌بندی پیشنهادی")
        reason = field(
            r"why|دلیل|توضیح|reason|دلیل پیشنهاد|دلیل تصمیم با استناد به متن مصاحبه"
        )
        code_standard = None
        needs_review = False
        invalid_reason = None
        if code is not None:
            code_clean = code.strip()
            if code_clean.upper() == "SAME" or code_clean.lower() in SAME_LABELS:
                code_standard = "SAME"
            elif code_clean.upper() == "UNSURE":
                needs_review = True
                invalid_reason = "مدل اطمینان کافی به جایگاه ندارد؛ UNSURE"
                code_standard = "UNSURE"
            else:
                code_standard = to_standard(code_clean)
                if code_standard == "UNKNOWN":
                    needs_review = True
                    invalid_reason = f"مقدار کد نامعتبر است: {code_clean}"
        else:
            code_standard = "UNKNOWN"
            needs_review = True
            invalid_reason = "کد پیشنهادی در خروجی مشخص نشده است"

        code_status = None
        if code_status_raw is not None:
            status_value = code_status_raw.strip().upper()
            status_aliases = {
                "APPROVED": "APPROVED",
                "تأیید": "APPROVED",
                "تایید": "APPROVED",
                "NEEDS_REVISION": "NEEDS_REVISION",
                "نیازمند اصلاح": "NEEDS_REVISION",
                "UNSURE": "UNSURE",
                "نامطمئن": "UNSURE",
            }
            code_status = status_aliases.get(status_value)
            if code_status is None:
                needs_review = True
                invalid_reason = invalid_reason or (
                    f"وضعیت کد نامعتبر است: {code_status_raw}"
                )
        elif require_code_status:
            needs_review = True
            invalid_reason = invalid_reason or "وضعیت کد در خروجی مشخص نشده است"

        if require_code_status and registered_code is None:
            needs_review = True
            invalid_reason = invalid_reason or (
                "کد ثبت‌شده پژوهشگر در خروجی مشخص نشده است"
            )

        if code_status is not None:
            consistent_status = (
                (code_status == "APPROVED" and code_standard == "SAME")
                or (
                    code_status == "NEEDS_REVISION"
                    and code_standard not in ("SAME", "UNSURE", "UNKNOWN")
                )
                or (code_status == "UNSURE" and code_standard == "UNSURE")
            )
            if (
                code_status == "NEEDS_REVISION"
                and code_standard not in ("SAME", "UNSURE", "UNKNOWN")
                and registered_code is not None
                and to_standard(registered_code) == code_standard
            ):
                consistent_status = False
            if not consistent_status:
                needs_review = True
                invalid_reason = invalid_reason or (
                    "وضعیت کد با کد تأییدشده یا پیشنهادی هم‌خوان نیست"
                )

        if concept is not None:
            concept_clean = concept.strip()
            if concept_clean.lower() in SAME_LABELS:
                concept_clean = None

        if number in blocks:
            warnings.append(f"شماره تکراری حذف شد؛ فقط بلوک اول مفهوم {number} نگه داشته شد.")
            continue

        blocks[number] = {
            "number": number,
            "registered_code": registered_code,
            "code": code_standard,
            "code_status": code_status,
            "concept": concept,
            "reason": reason or "",
            "needs_review": needs_review,
            "invalid_reason": invalid_reason,
        }

    input_set = set(input_numbers)
    fabricated = sorted(set(blocks) - input_set)
    for number in fabricated:
        blocks.pop(number)
        warnings.append(f"شماره ساختگی {number} حذف شد.")

    for number in same_numbers:
        if number not in input_set:
            warnings.append(f"شماره ساختگی SAME حذف شد: {number}")
            continue
        if number not in blocks:
            blocks[number] = {
                "number": number,
                "registered_code": None,
                "code": "SAME",
                "code_status": "APPROVED",
                "concept": "SAME",
                "reason": "بدون تغییر",
                "needs_review": False,
                "invalid_reason": None,
            }

    missing = sorted(input_set - set(blocks))
    incomplete = not re.search(r"(?im)^\s*(?:##\s*)?END\s*$", text)
    if incomplete:
        warnings.append("احتمال بریدگی خروجی: نشانگر ## END در پاسخ یافت نشد.")

    return {
        "blocks": [blocks[number] for number in sorted(blocks)],
        "same_numbers": same_numbers,
        "missing_numbers": missing,
        "fabricated_numbers": fabricated,
        "duplicate_numbers": [
            warning for warning in warnings if "تکراری" in warning
        ],
        "invalid_values": [
            {
                "number": number,
                "reason": block["invalid_reason"],
            }
            for number, block in blocks.items()
            if block["needs_review"]
        ],
        "warnings": warnings,
        "probable_incomplete": incomplete,
    }
