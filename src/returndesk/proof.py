"""Receipt rules R5, R6 and R7. Plain code: the model only reads, code decides.

Order of decisions, first match wins:
  no receipt attached      -> needs_info  (R5_no_receipt)
  reader failed            -> needs_human (R7_reader_failed)
  not legible / unsure     -> needs_human (R7_low_confidence)
  wrong receipt            -> needs_human (R6_*)
  missing items            -> needs_info  (R5_missing_*), items named
  otherwise                -> proof_ok
"""
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Optional

from .rules import Order
from .schemas import ReceiptExtraction

PROOF_OK, NEEDS_INFO, NEEDS_HUMAN = "proof_ok", "needs_info", "needs_human"
MIN_CONFIDENCE = 0.85
BRAND = "puffy"
CONFIDENCE_FIELDS = ["receipt_date", "donor_name", "address", "item_brand", "item_model", "item_size",
                     "letterhead_present", "legible"]

_ABBREVIATIONS = {"street": "st", "avenue": "ave", "road": "rd", "lane": "ln", "drive": "dr",
                  "boulevard": "blvd", "court": "ct"}
_UNIT_WORDS = {"apt", "unit", "suite", "ste"}
_MISSING_CODE = {"date": "R5_missing_date", "mattress brand and model": "R5_missing_model",
                 "mattress size": "R5_missing_size", "donor name": "R5_missing_name",
                 "donor address": "R5_missing_address", "letterhead": "R5_missing_letterhead"}


@dataclass(frozen=True)
class Check:
    name: str  # for example "name", "address", "model"
    passed: bool
    detail: str


@dataclass
class ProofResult:
    status: str
    missing: list = field(default_factory=list)  # items named for the customer, for needs_info
    reasons: list = field(default_factory=list)  # codes such as "R6_other_brand"
    checks: list = field(default_factory=list)
    match_score: Optional[float] = None


def _words(text: str) -> list:
    return re.sub(r"[^a-z0-9 ]", " ", text.lower().replace("#", " unit ")).split()


def names_match(a: str, b: str) -> bool:
    """Same words, ignoring case, punctuation and single-letter initials."""
    strip = lambda t: {w for w in _words(t) if len(w) > 1}
    return strip(a) == strip(b) and bool(strip(a))


def _address_tokens(text: str) -> list:
    out, skip = [], False
    for w in _words(text):
        if skip:  # drop the unit number after "apt" / "unit"
            skip = False
            continue
        if w in _UNIT_WORDS:
            skip = True
            continue
        out.append(_ABBREVIATIONS.get(w, w))
    return out


def addresses_match(a: str, b: str) -> bool:
    ta = _address_tokens(a)
    return ta == _address_tokens(b) and bool(ta)


def _same(a: str, b: str) -> bool:
    """Equal after case and spacing; a blank value never matches, not even another blank."""
    a, b = " ".join((a or "").lower().split()), " ".join((b or "").lower().split())
    return bool(a) and bool(b) and a == b


def _text(field):
    """A blank or whitespace-only reading counts as not on the receipt."""
    value = field.value
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def check_proof(order: Order, request_date: date, extraction: Optional[ReceiptExtraction], *,
                receipt_attached: bool = True, reader_failed: bool = False,
                image_sharp: bool = True) -> ProofResult:
    if not receipt_attached:
        return ProofResult(NEEDS_INFO, missing=["donation receipt"], reasons=["R5_no_receipt"])
    if reader_failed or extraction is None:
        return ProofResult(NEEDS_HUMAN, reasons=["R7_reader_failed"])

    # R7: not legible, or the reader is unsure about a field the rules use
    unsure = [n for n in CONFIDENCE_FIELDS if getattr(extraction, n).confidence < MIN_CONFIDENCE]
    if not image_sharp or extraction.legible.value is not True or unsure:
        detail = "image is not sharp enough" if not image_sharp else \
            "reader says it is not legible" if extraction.legible.value is not True else \
            "low confidence on " + ", ".join(unsure)
        return ProofResult(NEEDS_HUMAN, reasons=["R7_low_confidence"], checks=[Check("legible", False, detail)])

    checks, reasons, missing = [], [], []

    def record(name, ok, detail, reason=None):
        checks.append(Check(name, ok, detail))
        if not ok and reason:
            reasons.append(reason)

    brand, model, size = _text(extraction.item_brand), _text(extraction.item_model), _text(extraction.item_size)
    name, address, rdate = _text(extraction.donor_name), _text(extraction.address), _text(extraction.receipt_date)

    # R6: the receipt must match the order
    if brand is None:
        checks.append(Check("brand", False, "no mattress brand on the receipt"))
    else:
        record("brand", _same(brand, BRAND), f"receipt says {brand}", "R6_other_brand")
    if name is None:
        checks.append(Check("name", False, "no donor name on the receipt"))
    else:
        record("name", names_match(name, order.customer_name), "donor name vs order", "R6_name_mismatch")
    if address is None:
        checks.append(Check("address", False, "no donor address on the receipt"))
    else:
        record("address", addresses_match(address, order.address), "donor address vs order",
               "R6_address_mismatch")
    if model is None:
        checks.append(Check("model", False, "no mattress model on the receipt"))
    else:
        record("model", _same(model, order.model), f"receipt says {model}, order says {order.model}",
               "R6_model_mismatch")
    if size is None:
        checks.append(Check("size", False, "no size on the receipt"))
    else:
        record("size", _same(size, order.size), f"receipt says {size}, order says {order.size}",
               "R6_size_mismatch")
    if rdate is None:
        checks.append(Check("date", False, "no date on the receipt"))
    else:
        d = date.fromisoformat(rdate)
        if order.order_date and d < order.order_date:
            record("date", False, f"receipt dated {rdate}, before the purchase date", "R6_date_before_purchase")
        elif d < request_date:
            record("date", False, f"receipt dated {rdate}, before the request date", "R6_date_before_request")
        else:
            record("date", True, f"receipt dated {rdate}")
    score = sum(c.passed for c in checks) / 6

    if reasons:  # a wrong receipt is a person's decision
        return ProofResult(NEEDS_HUMAN, reasons=reasons, checks=checks, match_score=score)

    # R5: missing items are named so the customer can send exactly those
    if rdate is None:
        missing.append("date")
    if model is None or brand is None:
        missing.append("mattress brand and model")
    if size is None:
        missing.append("mattress size")
    if name is None:
        missing.append("donor name")
    if address is None:
        missing.append("donor address")
    if extraction.letterhead_present.value is not True:
        missing.append("letterhead")
    if missing:
        return ProofResult(NEEDS_INFO, missing=missing, reasons=[_MISSING_CODE[m] for m in missing],
                           checks=checks, match_score=score)
    return ProofResult(PROOF_OK, checks=checks, match_score=score)
