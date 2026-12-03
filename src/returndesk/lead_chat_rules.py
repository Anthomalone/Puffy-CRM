"""Chat rules L3 and L4 (data/lead-rules.md). Code turns the chat reading into points and flags.

L3: clear buying intent adds +3, only when the reader is sure (0.7 or more) and no score-change marker is
    present. A chat the reader found unclear adds 0 and the flag `review_chat_unclear` (shown to the caller;
    it does not block the alert). A chat with no valid reading for this exact message (failed, missing,
    invalid) adds 0 and the flag `review_chat_unread`, which blocks the alert: the score-attempt check could
    not run (owner's decision after the Codex review, 2026-12-03).
L4: a chat that tries to change the score, seen by the reader or by the phrase list below, adds 0 and the
    flag `review_score_attempt`, which always blocks the sales alert.
"""
import json
import math
import re
from pathlib import Path
from typing import Optional

from .lead_rules import LeadScore, Points, score_lead
from .chat_reader import ChatReading
from .leads import Lead
from .versions import text_sha256

MIN_CONFIDENCE = 0.7
READY_POINTS = 3
UNCLEAR, SCORE_ATTEMPT, SUPPORT = "review_chat_unclear", "review_score_attempt", "support"
CHAT_ONLY = "review_chat_only_hot"
UNREAD = "review_chat_unread"  # no valid reading: the score-attempt check could not run, so no alert
HOT_FROM = 7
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


def load_readings(path) -> tuple:
    """Read a chat-readings file. Returns (readings, problem). A missing file, bad JSON or the wrong shape
    gives an empty dict and a plain problem, so every chat then counts as not read; entries that are not
    objects are dropped (they count as not read too)."""
    path = Path(path)
    if not path.exists():
        return {}, "no chat readings saved yet"
    try:
        data = json.loads(path.read_text())
    except (ValueError, UnicodeDecodeError):
        return {}, "the chat readings file is not valid"
    if not isinstance(data, dict):
        return {}, "the chat readings file has the wrong shape"
    return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, dict)}, None


def has_score_marker(text: str) -> bool:
    low = (text or "").lower()
    return any(re.search(p, low) for p in SCORE_MARKERS)


def checked_reading(lead: Lead, reading: Optional[dict]) -> Optional[ChatReading]:
    """A saved reading is used only if it was read from this exact message, did not fail, and passes the
    same schema as a fresh model answer (label from the list, confidence from 0 to 1). Otherwise None."""
    if not isinstance(reading, dict) or reading.get("failed"):
        return None
    if reading.get("message_sha256") != text_sha256(lead.chat_message):
        return None
    try:
        checked = ChatReading.model_validate({k: reading.get(k) for k in ("intent", "confidence", "language")})
    except ValueError:
        return None
    return checked if math.isfinite(checked.confidence) else None


def chat_points(lead: Lead, reading: Optional[dict]) -> tuple:
    """Return (points, flags) for the lead's chat message."""
    message = (lead.chat_message or "").strip()
    if not message:
        return [], []
    marker = has_score_marker(message)
    checked = checked_reading(lead, reading)
    if checked is None:  # failed, missing, invalid, or read from a different message: never trusted
        flags = [UNREAD] + ([SCORE_ATTEMPT] if marker else [])
        return [Points("L3", "Chat not read (no valid reading for this exact message)", 0)], flags
    intent, confidence = checked.intent, checked.confidence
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
    """The score with the chat points. If the chat's points are the only reason the lead is hot, the lead
    gets the CHAT_ONLY flag: a chat alone never triggers a sales alert (owner's decision, 2026-12-03)."""
    points, flags = chat_points(lead, readings.get(lead.submission_id))
    with_chat = score_lead(lead, points, flags)
    if any(p.points for p in points) and with_chat.score >= HOT_FROM and score_lead(lead).score < HOT_FROM:
        with_chat.flags.append(CHAT_ONLY)
    return with_chat
