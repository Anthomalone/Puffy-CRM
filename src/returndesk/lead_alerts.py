"""Sales alert rules L6 and L7 (data/lead-rules.md), and the alert text, built by code from facts.

Order of the checks, first match wins: score attempt, bad phone, not hot, hot only because of the chat,
duplicate, otherwise queued.
L7 counts 24 hours on the submissions' own received_at clock, and only alerts of the same mode that did
not fail to send.
"""
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Optional

from .lead_chat_rules import CHAT_ONLY, SCORE_ATTEMPT, UNCLEAR
from .lead_rules import SOURCE_LABEL, LeadScore
from .leads import Lead

HOT_FROM = 7
WINDOW = timedelta(hours=24)
MAX_PARAM = 200
QUEUED, SKIP_ATTEMPT, SKIP_PHONE, SKIP_NOT_HOT, SKIP_DUPLICATE = (
    "queued", "skipped_score_attempt", "skipped_bad_phone", "skipped_not_hot", "skipped_duplicate")
SKIP_CHAT_ONLY, SKIP_BAD_DATA = "skipped_chat_only", "skipped_bad_data"


def clean_phone(raw: str) -> Optional[str]:
    """A phone the sales team can dial: + and 10 to 15 digits. Anything else gives None."""
    text = (raw or "").strip()
    if not re.fullmatch(r"\+?[\d\s().\-]+", text):
        return None
    digits = re.sub(r"\D", "", text)
    if text.startswith("+"):
        return "+" + digits if 10 <= len(digits) <= 15 else None
    if len(digits) == 10:
        return "+1" + digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits
    return None


def clean_name(raw: str) -> str:
    """Letters, spaces, apostrophes and hyphens only, at most 30 characters; otherwise '-'."""
    name = " ".join((raw or "").split())
    return name if re.fullmatch(r"[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ' \-]{0,29}", name) else "-"


def clean_param(text: str) -> str:
    """One line, repeated spaces collapsed, at most 200 characters, '-' instead of empty."""
    value = " ".join(str(text or "").split())[:MAX_PARAM].strip()
    return value or "-"


def received(lead: Lead) -> datetime:
    return datetime.strptime(lead.received_at, "%Y-%m-%dT%H:%M:%SZ")


def alert_params(lead: Lead, score: LeadScore) -> list:
    """The seven template parameters, in order. Never the chat text."""
    source = SOURCE_LABEL.get(lead.source, SOURCE_LABEL["unknown"])
    note = "chat unclear, check before calling" if UNCLEAR in score.flags else "none"
    return [clean_param(x) for x in (clean_name(lead.first_name), lead.lead_id, score.score, source,
                                     "; ".join(score.reasons[:3]), clean_phone(lead.phone), note)]


@dataclass
class AlertDecision:
    submission_id: str
    lead_id: str
    outcome: str
    score: int
    tier: str
    reasons: list
    flags: list
    received_at: str
    params: Optional[list] = None
    detail: dict = field(default_factory=dict)


def decide_alert(lead: Lead, score: LeadScore, last_counted_alert: Optional[datetime]) -> AlertDecision:
    """L6 then L7, in the fixed order. `last_counted_alert` is the received_at of this lead's last alert
    of the same mode that did not fail to send, at or before this submission (None if there is none)."""
    def out(outcome, **detail):
        params = alert_params(lead, score) if outcome == QUEUED else None
        return AlertDecision(lead.submission_id, lead.lead_id, outcome, score.score, score.tier, score.reasons,
                             score.flags, lead.received_at, params, detail)

    if SCORE_ATTEMPT in score.flags:
        return out(SKIP_ATTEMPT)
    if clean_phone(lead.phone) is None:
        return out(SKIP_PHONE)
    if score.score < HOT_FROM:
        return out(SKIP_NOT_HOT)
    if CHAT_ONLY in score.flags:  # hot only because of the chat: a person looks first, no alert
        return out(SKIP_CHAT_ONLY)
    if last_counted_alert is not None and received(lead) - last_counted_alert < WINDOW:
        return out(SKIP_DUPLICATE, previous_alert_at=last_counted_alert.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out(QUEUED)
