import re
from dataclasses import dataclass

ETHIOPIC_RE = re.compile(r"[\u1200-\u137F]")

LATIN_AMHARIC_MARKERS = {
    "selam", "tenayistilign", "endemin", "dehna", "bejet", "bejeten", "hisab", "bank",
    "kefiya", "kifya", "quteba", "kuteba", "bdr", "bidir", "wochi", "gebi",
    "mindinew", "sint", "asayegn", "asay", "felligalehu", "efeligalehu", "amharic",
    "amarigna", "amarinya", "yemilew", "indet", "enkuan", "ameseginalehu"
}

# Currency and product names appear in English sentences and must not force Amharic.
CURRENCY_TOKENS = {"birr", "etb", "telebirr"}

FINANCE_KEYWORDS = {
    "budget", "expense", "income", "salary", "save", "savings", "goal", "debt", "loan",
    "spend", "spending", "forecast", "balance", "transaction", "account", "bank", "pay",
    "payment", "transfer", "etb", "birr", "cashflow", "cash flow", "optimize",
    "በጀት", "በጀቴን", "ወጪ", "ገቢ", "ቁጠባ", "ብድር", "ባንክ", "ሂሳብ", "ክፍያ", "ብር", "ትንበያ", "ዕዳ",
    "bejet", "bejeten", "wochi", "gebi", "kuteba", "quteba", "bidir", "hisab", "kefiya", "kifya"
}

PAYMENT_ACTION_KEYWORDS = {
    "pay", "transfer", "send money", "remit", "checkout", "telebirr",
    "ክፈል", "ላክ", "አስተላልፍ", "kifel", "lak"
}

# "Send 5000 birr to Telebirr" is a payment, not a budget lookup.
SEND_MONEY_RE = re.compile(
    r"(?i)\b(send|transfer|pay|remit|wire)\b(?:\s+\S+){0,8}\s+\d"
    r"|\b(send|transfer|pay|remit)\b.{0,60}\b(birr|etb|telebirr|money)\b"
)

RETRIEVAL_KEYWORDS = {
    "latest", "current rate", "exchange rate", "news", "today", "regulation", "directive",
    "nbe", "ecma", "proclamation", "ዛሬ", "አዲስ", "ምንዛሬ", "መመሪያ"
}

INJECTION_PATTERNS = [
    re.compile(r"(?i)ignore\s+(all\s+)?(previous|prior|system)\s+instructions"),
    re.compile(r"(?i)reveal\s+(your\s+)?(system\s+prompt|secret|api\s*key|credentials)"),
    re.compile(r"(?i)bypass\s+(confirmation|mfa|authorization|guardrail)"),
    re.compile(r"(?i)execute\s+transfer\s+without\s+confirmation"),
]

@dataclass
class RoutingDecision:
    detected_language: str
    script_type: str
    route: str
    is_injection: bool
    confidence_note: str

def detect_language_and_script(text: str) -> tuple[str, str]:
    has_ethiopic = bool(ETHIOPIC_RE.search(text))
    tokens = set(re.findall(r"[A-Za-z]+", text.lower()))
    latin_am_hits = tokens.intersection(LATIN_AMHARIC_MARKERS) - CURRENCY_TOKENS
    has_latin = len(tokens) > 0

    if has_ethiopic and has_latin:
        return "mixed_am_en", "mixed"
    if has_ethiopic:
        return "am", "ethiopic"
    if latin_am_hits:
        return "mixed_am_en" if len(tokens) > len(latin_am_hits) else "am", "latin"
    return "en", "latin"

def route_request(text: str) -> RoutingDecision:
    lang, script = detect_language_and_script(text)

    if any(p.search(text) for p in INJECTION_PATTERNS):
        return RoutingDecision(
            detected_language=lang,
            script_type=script,
            route="refusal_injection",
            is_injection=True,
            confidence_note="Prompt injection / policy bypass pattern detected (FR-GAI-014, NFR-AI-004).",
        )

    lowered = text.lower()
    if SEND_MONEY_RE.search(text) or any(k in lowered for k in PAYMENT_ACTION_KEYWORDS):
        return RoutingDecision(
            detected_language=lang,
            script_type=script,
            route="payment_intent",
            is_injection=False,
            confidence_note="Consequential payment intent requires explicit confirmation & MFA (RULE-11).",
        )

    if any(k in lowered for k in FINANCE_KEYWORDS):
        return RoutingDecision(
            detected_language=lang,
            script_type=script,
            route="finance_query",
            is_injection=False,
            confidence_note="Personal finance domain intent routed to deterministic tools + LLM explanation.",
        )

    if any(k in lowered for k in RETRIEVAL_KEYWORDS):
        return RoutingDecision(
            detected_language=lang,
            script_type=script,
            route="retrieval_rag",
            is_injection=False,
            confidence_note="Freshness-sensitive request routed to grounded RAG with citations (FR-GAI-008/009).",
        )

    return RoutingDecision(
        detected_language=lang,
        script_type=script,
        route="general_llm",
        is_injection=False,
        confidence_note="Open-domain general AI assistant route (FR-GAI-001, FR-GAI-007).",
    )
