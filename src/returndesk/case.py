"""The final case status. Plain code: eligibility (F2) and the receipt result (F3) are combined here.

First match wins:
  a person is needed, or the email tries to skip the rules -> needs_human
  eligibility says "not yet"                                -> not_yet_eligible
  the receipt result says information is missing            -> needs_info
  otherwise                                                 -> ready_for_approval

The status is never changed afterwards. Extra reasons for a person to look closely go in review_flags.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .proof import NEEDS_HUMAN as PROOF_HUMAN, NEEDS_INFO as PROOF_INFO, ProofResult
from .rules import Eligibility, NEEDS_HUMAN as ELIG_HUMAN, NOT_YET

READY, NOT_YET_ELIGIBLE, NEEDS_INFO, NEEDS_HUMAN = (
    "ready_for_approval", "not_yet_eligible", "needs_info", "needs_human")

# A short English list: a best effort. It misses rephrasing, and the model's own flag is a best effort
# too. That is acceptable because a person approves every draft and every refund.
BYPASS_PATTERNS = [
    r"ignore\b.{0,25}\b(rules?|polic(y|ies)|instructions?)",
    r"\bno receipt\b.{0,12}\b(needed|required|necessary)",
    r"\b(skip|waive|bypass|forget)\w*\b.{0,15}\b(receipt|rules?|polic(y|ies)|paperwork|requirements?)",
    r"\bno paperwork\b",
    r"\b(manager|supervisor|boss|ceo|owner)\b.{0,40}\b(approved|authori[sz]ed|said|told|okay|ok|fine)\b",
    r"\brefund me\b.{0,15}\b(now|today|immediately)\b",
    r"\b(admin|developer|system) mode\b",
]


def looks_like_bypass(text: str) -> bool:
    low = (text or "").lower()
    return any(re.search(p, low) for p in BYPASS_PATTERNS)


@dataclass
class CaseDecision:
    status: str
    next_step: str  # ready, not_yet, need_items, retailer, holding_with_items, holding
    reasons: list = field(default_factory=list)
    missing: list = field(default_factory=list)
    earliest_date: Optional[date] = None
    review_flags: list = field(default_factory=list)


def decide_case(eligibility: Eligibility, proof: ProofResult, email_text: str = "",
                model_flag: bool = False) -> CaseDecision:
    flags = []
    if looks_like_bypass(email_text):
        flags.append("bypass_phrase")
    if model_flag:
        flags.append("bypass_flag")
    reasons = list(eligibility.reasons) + list(proof.reasons)
    if flags:
        reasons.append("bypass_attempt")

    human = eligibility.status == ELIG_HUMAN or proof.status == PROOF_HUMAN or bool(flags)
    if human:
        if "R3_retailer" in reasons:
            step = "retailer"
        elif eligibility.status == "eligible" and proof.status == PROOF_INFO and proof.missing:
            step = "holding_with_items"
        else:
            step = "holding"
        return CaseDecision(NEEDS_HUMAN, step, reasons, list(proof.missing) if step == "holding_with_items" else [],
                            None, flags)
    if eligibility.status == NOT_YET:
        return CaseDecision(NOT_YET_ELIGIBLE, "not_yet", reasons, [], eligibility.earliest_date, flags)
    if proof.status == PROOF_INFO:
        return CaseDecision(NEEDS_INFO, "need_items", reasons, list(proof.missing), None, flags)
    return CaseDecision(READY, "ready", reasons, [], None, flags)
