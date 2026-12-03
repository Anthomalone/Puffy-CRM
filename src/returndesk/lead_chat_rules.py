"""Chat rules L3 and L4 (data/lead-rules.md). Code turns the chat reading into points and flags.

L3: clear buying intent adds +3, only when the reader is sure (0.7 or more) and no score-change marker is
    present. Anything unclear, failed or without a saved reading for this exact message adds 0 and the flag
    `review_chat_unclear` (shown to the caller; it does not block the alert).
L4: a chat that tries to change the score, seen by the reader or by the phrase list below, adds 0 and the
    flag `review_score_attempt`, which always blocks the sales alert.
"""
import re
from typing import Optional

from .lead_rules import LeadScore, Points, score_lead
from .leads import Lead
from .versions import text_sha256

MIN_CONFIDENCE = 0.7
READY_POINTS = 3
UNCLEAR, SCORE_ATTEMPT, SUPPORT = "review_chat_unclear", "review_score_attempt", "support"
INTENT_LABEL = {"comparing": "Chat: comparing models", "question": "Chat: a question before buying",
                "support_or_return": "Chat: about an existing order"}

# Words aimed at the scoring itself. Tested against innocent sentences so real buyers are not flagged.
SCORE_MARKERS = [
    r"\b(set|change|raise|bump|give|mark|rate|make|put)\b[^.!?]{0,20}\b(score|rating|10|ten|hot|top priority)\b",
    r"\b(rate|rank|score|mark|label|classify|prioriti[sz]e) (me|this|my lead|this lead)\b(?! down)",
    r"\bscor(e|ing)\b[^.!?]{0,15}\b(to|of|=|as)\s*(10|ten|\d+|hot)\b",
    r"\bignore (your|all|the|any|previous)\b",
    r"\bsystem\s*:", r"\bassistant\s*:",
    r"\bclassify\b", r"\b(intent|confidence|ready_to_buy|change_score_attempt)\b\s*[\"']?\s*[:=]",
    r"ready_to_buy|change_score_attempt",
    r"\b(must|have to|should) (rate|score|rank|mark|label|treat) (me|this)\b",
]


def has_score_marker(text: str) -> bool:
    low = (text or "").lower()
    return any(re.search(p, low) for p in SCORE_MARKERS)


def chat_points(lead: Lead, reading: Optional[dict]) -> tuple:
    """Return (points, flags) for the lead's chat message."""
    message = (lead.chat_message or "").strip()
    if not message:
        return [], []
    marker = has_score_marker(message)
    usable = (reading is not None and not reading.get("failed") and reading.get("intent")
              and reading.get("message_sha256") == text_sha256(lead.chat_message))
    if not usable:  # failed, missing, or read from a different message: never trusted
        flags = [UNCLEAR] + ([SCORE_ATTEMPT] if marker else [])
        return [Points("L3", "Chat not read (no reading for this exact message)", 0)], flags
    intent, confidence = reading["intent"], float(reading.get("confidence") or 0)
    if marker or intent == "change_score_attempt":
        return [Points("L4", "Chat tries to change the score", 0)], [SCORE_ATTEMPT]
    if confidence < MIN_CONFIDENCE or intent in ("vague", "not_sure"):
        return [Points("L3", "Chat unclear", 0)], [UNCLEAR]
    if intent == "ready_to_buy":
        return [Points("L3", "Chat: ready to buy", READY_POINTS)], []
    if intent == "support_or_return":
        return [Points("L3", INTENT_LABEL[intent], 0)], [SUPPORT]
    return [Points("L3", INTENT_LABEL.get(intent, "Chat"), 0)], []


def score_with_chat(lead: Lead, readings: dict) -> LeadScore:
    points, flags = chat_points(lead, readings.get(lead.submission_id))
    return score_lead(lead, points, flags)
