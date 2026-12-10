PARADIGM_POSITIONS = {
    "CAUSAL": "شرایط علّی",
    "CONTEXT": "شرایط زمینه‌ای",
    "INTERVENING": "شرایط مداخله‌گر",
    "STRATEGY": "راهبردهای کنش و تعامل",
    "CONSEQUENCE": "پیامدها",
    "CENTRAL": "پدیده محوری",
}

PERSIAN_TO_STANDARD = {
    persian: standard
    for standard, persian in PARADIGM_POSITIONS.items()
}

_LEGACY_ALIASES = {
    "causal_conditions": "CAUSAL",
    "causal condition": "CAUSAL",
    "شرایط علی": "CAUSAL",
    "شرایط علّی": "CAUSAL",
    "context": "CONTEXT",
    "contextual condition": "CONTEXT",
    "contextual conditions": "CONTEXT",
    "شرایط زمینه‌ای": "CONTEXT",
    "intervening_conditions": "INTERVENING",
    "intervening condition": "INTERVENING",
    "شرایط مداخله‌گر": "INTERVENING",
    "action_interaction": "STRATEGY",
    "action/interaction": "STRATEGY",
    "action/interaction strategies": "STRATEGY",
    "راهبردهای کنش و تعامل": "STRATEGY",
    "راهبردهای کنش/تعامل": "STRATEGY",
    "consequences": "CONSEQUENCE",
    "consequence": "CONSEQUENCE",
    "پیامدها": "CONSEQUENCE",
    "پیامد": "CONSEQUENCE",
    "central": "CENTRAL",
    "central phenomenon": "CENTRAL",
    "پدیده محوری": "CENTRAL",
}


def to_standard(value: object) -> str:
    if not isinstance(value, str):
        return "UNKNOWN"
    normalized = " ".join(value.strip().lower().split())
    direct = str(value).strip()
    if direct in PARADIGM_POSITIONS:
        return direct
    if normalized in _LEGACY_ALIASES:
        return _LEGACY_ALIASES[normalized]
    if direct in PERSIAN_TO_STANDARD:
        return PERSIAN_TO_STANDARD[direct]
    return "UNKNOWN"


def to_persian(value: object) -> str:
    if not isinstance(value, str):
        return "نامشخص"
    standard = to_standard(value)
    return PARADIGM_POSITIONS.get(standard, "نامشخص")
