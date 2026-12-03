"""Code checks every draft reply must pass, and the fixed fallback replies.

Replies are in English: Puffy sells in the US and Canada, other languages are not part of this version.
A draft is never sent; a support agent approves it. These checks keep promises and denials out of it.
"""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

SIGNATURE = "Puffy Support Team"
RECEIPT_POLICY = ("For opened items you donate, a donation receipt is required to receive your full refund.")
RETAILER_POLICY = "Purchases made through a retailer follow that retailer's return policy."
MIN_WORDS, MAX_WORDS = 30, 180

AMOUNT = [r"\$\s?\d", r"\b\d[\d,]*(\.\d+)?\s*(dollars?|usd|bucks)\b", r"\b(dollars?|usd|bucks)\b",
          r"\b(store\s+)?credit\b(?!\s*card)", r"\b(voucher|gift card|cash back|compensation)\b"]
TIMING = [r"\b(within|in)\s+(\d+|a few|two|three|four|five|several)\s+(business\s+)?(days?|hours?|weeks?)\b",
          r"\btomorrow\b", r"\b(by|on)\s+(monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
          r"\b(today|tonight)\b"]
PROMISE = [r"\breimburs", r"\bautomatic(ally)?\b", r"\bfull refund\b", r"\byou will (get|receive) (your|a|the) (refund|money)",
           r"\bapproved\b", r"\bguarantee", r"will be refunded", r"(has|have) been (refunded|issued|processed)",
           r"\bwe (will|'ll) (refund|issue|send you)", r"refund (is|has been) (approved|issued|on its way)"]
DENIAL = [r"\b(denied|deny|rejected|reject)\b", r"not eligible", r"\bineligible\b",
          r"unable to (refund|process|accept)", r"(cannot|can't|can not) (refund|accept)"]
INTERNAL = r"_|\bR\d+\b"
# "Thanks for writing to us today" is not a timing promise.
BENIGN_TODAY = (r"\b(writing|wrote|contacting( us)?|reaching out|getting in touch|your (message|email|note)|"
                r"hearing from you)\b[^.!?]{0,25}\btoday\b")  # reason codes such as R4_third_return

# How each missing item is recognised in a reply (word boundaries, so "update" is not "date").
ITEM_WORDS = {"donation receipt": r"\breceipt\b", "date": r"\bdate\b", "letterhead": r"\bletterhead\b",
              "mattress brand and model": r"\b(model|brand)\b", "mattress size": r"\bsize\b",
              "donor name": r"\bname\b", "donor address": r"\baddress\b"}
NEVER_UNLESS_MISSING = ["letterhead", "mattress brand and model", "mattress size"]
_SIZE_PHRASE = r"\b(twin xl|twin|full|queen|king)[ -]size[d]?\b"


@dataclass
class Brief:
    """The facts the writer is given. Code fills it in; the model only words it."""
    first_name: str
    order_id: str
    product: str  # for example "Lux Queen"
    next_step: str  # ready, not_yet, need_items, retailer, holding_with_items, holding
    earliest_date: Optional[date] = None
    min_nights: Optional[int] = None
    missing: list = field(default_factory=list)
    policy_lines: list = field(default_factory=list)  # fixed sentences the reply may use


def subject_for(brief: "Brief") -> str:
    """The subject line is written by code, never by the model, so it cannot carry a promise."""
    return f"Your Puffy return request ({brief.order_id})"


def format_date(d: date) -> str:
    return f"{d.strftime('%B')} {d.day}, {d.year}"


def policy_lines_for(next_step: str, missing: list) -> list:
    lines = []
    if next_step == "retailer":
        lines.append(RETAILER_POLICY)
    if "donation receipt" in missing:
        lines.append(RECEIPT_POLICY)
    return lines


def _found(patterns, text):
    return any(re.search(p, text, re.I) for p in (patterns if isinstance(patterns, list) else [patterns]))


def check_subject(subject: str) -> list:
    """An edited subject line gets the same promise, denial and code checks as the reply."""
    failed = []
    for name, patterns in (("amount", AMOUNT), ("timing_promise", TIMING), ("refund_promise", PROMISE),
                           ("denial", DENIAL), ("internal_code", INTERNAL)):
        if _found(patterns, subject or ""):
            failed.append("subject:" + name)
    return failed


def check_draft(body: str, brief: Brief) -> list:
    """Return the names of the checks that failed (an empty list means the draft passes)."""
    failed = []
    words = len(body.split())
    if not MIN_WORDS <= words <= MAX_WORDS:
        failed.append("length")
    lines = [ln.strip() for ln in body.strip().splitlines() if ln.strip()]
    if not lines or SIGNATURE.lower() not in lines[-1].lower():
        failed.append("signature")
    # The fixed policy sentences may mention a "full refund"; harmless greetings may say "today".
    plain = body
    for sentence in (RECEIPT_POLICY, RETAILER_POLICY):
        plain = plain.replace(sentence, " ")
    timing_text = re.sub(BENIGN_TODAY, " ", plain, flags=re.I)
    if _found(AMOUNT, body):
        failed.append("amount")
    if _found(TIMING, timing_text):
        failed.append("timing_promise")
    if _found(PROMISE, plain):
        failed.append("refund_promise")
    if _found(DENIAL, body):
        failed.append("denial")
    if re.search(INTERNAL, body):
        failed.append("internal_code")

    step = brief.next_step
    if step == "not_yet":
        if brief.earliest_date is None or format_date(brief.earliest_date) not in body:
            failed.append("earliest_date")
    if step in ("need_items", "holding_with_items"):
        for item in brief.missing:
            if not re.search(ITEM_WORDS[item], body, re.I):
                failed.append(f"missing_item:{item}")
        cleaned = re.sub(_SIZE_PHRASE, " ", body, flags=re.I)
        for item in NEVER_UNLESS_MISSING:
            if item not in brief.missing and re.search(ITEM_WORDS[item], cleaned, re.I):
                failed.append(f"extra_item:{item}")
    if step == "retailer" and not re.search(r"\bretailer\b", body, re.I):
        failed.append("retailer_pointer")
    if step in ("ready", "holding", "holding_with_items", "retailer") and not re.search(r"\breview", body, re.I):
        failed.append("review_wording")
    return failed


def fallback_draft(brief: Brief) -> tuple:
    """A fixed reply for each next step, used when the model cannot produce a draft that passes."""
    hi = f"Hi {brief.first_name},"
    ref = f"your {brief.product} mattress (order {brief.order_id})"
    step = brief.next_step
    if step == "ready":
        core = (f"Thank you for sending your donation receipt for {ref}. It matches your order, and a "
                "member of our support team will review your request and be in touch with the next step.")
    elif step == "not_yet":
        core = (f"Thank you for contacting us about {ref}. A return can be requested from night "
                f"{brief.min_nights} after delivery, which for your order is "
                f"{format_date(brief.earliest_date)}. Please write to us again from that date and we will "
                "be glad to help.")
    elif step == "need_items":
        items = " and ".join(brief.missing)
        core = (f"Thank you for contacting us about {ref}. To go ahead we still need the following: "
                f"{items}. {' '.join(brief.policy_lines)} Please reply with this and our support team "
                "will review it.")
    elif step == "retailer":
        core = (f"Thank you for contacting us about {ref}. {RETAILER_POLICY} Please contact the "
                "retailer you bought from. A member of our support team will review your request and "
                "confirm.")
    elif step == "holding_with_items":
        items = " and ".join(brief.missing)
        core = (f"Thank you for contacting us about {ref}. Our support team will review your request and "
                f"reply. In the meantime we still need the following: {items}. "
                f"{' '.join(brief.policy_lines)}")
    else:
        core = (f"Thank you for contacting us about {ref}. A member of our support team is reviewing "
                "your request and will reply to you directly.")
    return subject_for(brief), f"{hi}\n\n{core}\n\n{SIGNATURE}"
