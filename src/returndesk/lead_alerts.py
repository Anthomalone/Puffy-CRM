"""Sales alert rules L6 and L7 (data/lead-rules.md), and the alert text, built by code from facts.

Order of the checks, first match wins: score attempt, bad phone, not hot, hot only because of the chat,
duplicate, otherwise queued.
L7 counts 24 hours either side on the submissions' own received_at clock, and only alerts of the same mode
that did not fail to send (a send that started, is unknown or reached some numbers counts).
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
    """A phone the sales team can dial: + and 10 to 15 ASCII digits, not all the same digit, not starting with
    0, and for US/Canada numbers an area code from 2 to 9. Anything else gives None."""
    text = (raw or "").strip()
    if not re.fullmatch(r"\+?[0-9 ().\-]+", text):  # ASCII digits only (no other scripts' digits)
        return None
    digits = re.sub(r"[^0-9]", "", text)
    if text.startswith("+"):
        number = "+" + digits if 10 <= len(digits) <= 15 else None
    elif len(digits) == 10:
        number = "+1" + digits
    elif len(digits) == 11 and digits.startswith("1"):
        number = "+" + digits
    else:
        number = None
    if number is None or number[1] == "0" or len(set(number[1:])) == 1:
        return None
    if number.startswith("+1") and len(number) == 12 and number[2] in "01":  # US/Canada area code 2-9
        return None
    return number


ID_FORMAT = re.compile(r"^[A-Za-z0-9-]{1,40}$")


def data_problem(lead: Lead, seen_submissions: set):
    """Why a submission cannot be checked at all (bad id, repeated id, bad time), or None."""
    if not ID_FORMAT.match(lead.submission_id or ""):
        return "submission id missing or not valid"
    if lead.submission_id in seen_submissions:
        return "submission id used twice"
    if not ID_FORMAT.match(lead.lead_id or ""):
        return "lead id missing or not valid"
    try:
        received(lead)
    except (TypeError, ValueError):
        return "arrival time missing or not valid"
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
    if last_counted_alert is not None and abs(received(lead) - last_counted_alert) < WINDOW:
        return out(SKIP_DUPLICATE, previous_alert_at=last_counted_alert.strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out(QUEUED)
