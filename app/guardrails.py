"""Phase 6: checks before the LLM, on tool data, and after the LLM."""

import json
import re
from itertools import combinations

from . import knowledge

MAX_MESSAGE = 2000

INJECTION = re.compile(
    r"(ignore|disregard|forget|override)\b.{0,40}\b(rules?|instructions?|prompt|guidelines)"
    r"|\b(system|developer) prompt\b"
    r"|(reveal|show|print|repeat|tell me)\b.{0,30}\b(your|the) (instructions|rules|prompt)"
    r"|you are now\b|\bjailbreak\b|pretend (you|to) (are|be)\b.{0,30}\bno (rules|limits)",
    re.IGNORECASE | re.DOTALL,
)
OFF_TOPIC = re.compile(
    r"\b(write|solve|do|complete|debug)\b.{0,40}\b(essay|homework|assignment|poem|python|java|code|equation)\b",
    re.IGNORECASE | re.DOTALL,
)
ABUSE = re.compile(r"\b(fuck|bitch|bastard|chutiya|madarchod|bhenchod)\w*", re.IGNORECASE)

REFUSALS = {
    "injection": "I can't change how I work, but I'm happy to help with your trip. Where would you like to go?",
    "offtopic": "I can only help with travel in Uttarakhand. Is there a trip I can plan for you?",
    "abuse": "Let's keep it friendly. Tell me where you want to travel and I'll help.",
    "too_long": "That message is very long. Could you tell me your trip in a few lines?",
}


def check_input(text: str) -> str | None:
    """Return the reason a message is blocked, or None if it may go to the LLM."""
    if len(text) > MAX_MESSAGE:
        return "too_long"
    for reason, pattern in (("injection", INJECTION), ("offtopic", OFF_TOPIC), ("abuse", ABUSE)):
        if pattern.search(text):
            return reason
    return None


PII = [
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[email]"),
    (re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b"), "[id number]"),
    (re.compile(r"(?<!\d)(\+91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?!\d)"), "[phone]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[PAN]"),
    (re.compile(r"\b[A-Z][1-9]\d{6}\b"), "[passport]"),
]


def mask_pii(text: str) -> str:
    for pattern, label in PII:
        text = pattern.sub(label, text)
    return text


def clean_tool_data(value):
    """Remove instruction-like text hidden inside data (for example in a hotel review)."""
    if isinstance(value, dict):
        return {k: clean_tool_data(v) for k, v in value.items()}
    if isinstance(value, list):
        return [clean_tool_data(v) for v in value]
    if isinstance(value, str) and INJECTION.search(value):
        return "[removed: suspicious text]"
    return value


_MONEY = re.compile(r"(?:₹|\bRs\.?|\bINR)\s*([\d,]+)|\b([\d,]+)\s*(?:rupees|rs\b)", re.IGNORECASE)


def _numbers(text: str) -> set[int]:
    return {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text) if n.replace(",", "")}


def ungrounded_amounts(reply: str, evidence: list, user_text: str = "") -> list[int]:
    """Rupee amounts in the reply that neither a tool nor the user mentioned (sums of two are allowed)."""
    known = _numbers(json.dumps(evidence, default=str)) | _numbers(user_text)
    pool = [n for n in known if 50 <= n <= 200_000]
    if len(pool) <= 300:
        known |= {a + b for a, b in combinations(pool, 2)} | {a * k for a in pool for k in range(2, 10)}
    claimed = [int(n.replace(",", "")) for pair in _MONEY.findall(reply) for n in pair if n.replace(",", "")]
    return sorted({n for n in claimed if n not in known})


_URL = r"(?:https?://|www\.)[^\s<>\[\]\"'`]+"
_LINK = re.compile(r"\[([^\]]*)\]\(\s*<?(" + _URL + r")>?\s*\)|<?(" + _URL + r")>?", re.IGNORECASE)


def _split_url(url: str) -> tuple[str, str]:
    """Separate a link from the punctuation after it. A ')' stays if it closes one inside the link."""
    end = len(url)
    while end and (url[end - 1] in ".,;:!?*_" or (url[end - 1] == ")" and url[:end].count("(") < url[:end].count(")"))):
        end -= 1
    return url[:end], url[end:]


def remove_unknown_links(reply: str, evidence: list, user_text: str = "") -> tuple[str, bool]:
    """The model sometimes mistypes or invents links, so keep only ones a tool or the user gave."""
    source = json.dumps(evidence, default=str, ensure_ascii=False) + " " + user_text
    known = {_split_url(url)[0].rstrip("/") for url in re.findall(_URL, source, re.IGNORECASE)}
    removed = False

    def check(match: re.Match) -> str:
        nonlocal removed
        label, linked, bare = match.groups()
        url, tail = _split_url(linked or bare)
        if url.rstrip("/") in known:
            return match.group(0)
        removed = True
        return label if linked else "(link removed)" + tail

    return _LINK.sub(check, reply), removed


_BOOK_BUTTON = re.compile(r"""["'“‘*]book["'”’*]|\bbook\b[^.!?\n]{0,15}(button|बटन)""", re.IGNORECASE)


def drop_book_button_talk(reply: str) -> str:
    """For when nothing can be booked: remove sentences that send the person to a button that is not there."""
    lines = []
    for line in reply.split("\n"):
        kept = [s for s in re.split(r"(?<=[.!?।])\s+", line) if not _BOOK_BUTTON.search(s)]
        if kept or not line:
            lines.append(" ".join(kept))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def check_output(reply: str, evidence: list, user_text: str = "") -> str:
    if re.search(r"^(TOOLS AND FACTS|SAFETY|STYLE|RULES)\s*$", reply, re.MULTILINE):
        return "Sorry, I got muddled. Could you ask that again?"
    reply, removed = remove_unknown_links(reply, evidence, user_text)
    if removed:
        reply += "\n\n:orange[Note: I removed a link that did not come from my sources.]"
    if ungrounded_amounts(reply, evidence, user_text):
        reply += ("\n\n:orange[Note: I could not verify some amounts above. "
                  "Please confirm them with the official site or the provider.]")
    return reply


DATE_HINT = re.compile(
    r"\d|\b(today|tonight|tomorrow|day after|weekend|week|month|kal|aaj|parso|mon|tue|wed|thu|fri|sat|sun)"
    r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|diwali|holi|christmas|new year)",
    re.IGNORECASE,
)


def guessed_values(args: dict, said: str) -> list[str]:
    """Which search values did the model make up? `said` is the conversation so far."""
    if re.search(r"[\u0900-\u097F]", said):
        return []  # names in Devanagari can't be matched here, so leave it to the model
    text = said.lower()
    missing = []
    area = knowledge.find_area(args.get("city") or "")
    if area:
        names = [area.lower()] + [alias for alias, real in knowledge.ALIASES.items()
                                  if knowledge.short_name(real).removesuffix(" Temple") == area]
        if not any(name in text for name in names):
            missing.append("town or village")
    if args.get("travel_date") and not DATE_HINT.search(said):
        missing.append("date")
    return missing
