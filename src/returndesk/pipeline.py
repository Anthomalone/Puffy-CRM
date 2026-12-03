"""Put the stages together for one return request: eligibility, receipt, case status, brief, draft."""
import json
import logging
from dataclasses import dataclass
from typing import Optional

from pydantic import ValidationError

from . import policy
from .case import NEEDS_HUMAN, CaseDecision, decide_case
from .data import DATA_DIR, request_date
from .draft_checks import Brief, policy_lines_for
from .draft_writer import DraftResult, write_draft
from .image_check import file_sha256, is_sharp, resolve_attachment
from .proof import ProofResult, check_proof
from .rules import Eligibility, Order, check_eligibility
from .schemas import ReceiptExtraction

log = logging.getLogger("returndesk.pipeline")


def load_saved_extractions(data_dir=DATA_DIR) -> dict:
    path = data_dir / "extractions.json"
    return json.loads(path.read_text()) if path.exists() else {}


def assess(request: dict, order: Optional[Order], saved: Optional[dict], data_dir=DATA_DIR):
    """Run the eligibility rules and the receipt rules on a request (no model call here).

    `saved` is the saved reader result for this request's receipt, or None if no receipt was attached.
    """
    rdate = request_date(request)
    eligibility = check_eligibility(order, rdate)
    if order is None:
        return eligibility, ProofResult("needs_human", reasons=["R8_unknown_order"])
    if rdate is None:  # R8 already sends it to a person; the receipt cannot be dated against it
        return eligibility, ProofResult("needs_human", reasons=["R8_missing_date"])
    if not request.get("receipt_file"):
        return eligibility, check_proof(order, rdate, None, receipt_attached=False)
    if saved is None:  # a receipt is attached but has not been read: a person looks at it
        return eligibility, check_proof(order, rdate, None, reader_failed=True)
    attached = resolve_attachment(data_dir, request["receipt_file"])
    try:
        same_image = (attached is not None and saved.get("receipt_file") == request["receipt_file"]
                      and saved.get("image_sha256") == file_sha256(attached))
    except OSError:
        same_image = False
    if not same_image:
        # the reading is not of this exact image (swapped, changed or unrecorded): a person looks at it
        return eligibility, check_proof(order, rdate, None, reader_failed=True)
    try:
        extraction = ReceiptExtraction.model_validate(saved["extraction"]) if saved.get("extraction") else None
        sharp = is_sharp(attached)
        reader_failed = bool(saved.get("failed"))
    except (ValidationError, OSError, ValueError, KeyError, TypeError) as err:
        # a broken saved reading or image stays on this one case, which goes to a person
        log.warning("receipt could not be used request=%s error=%s", request.get("request_id"), type(err).__name__)
        return eligibility, check_proof(order, rdate, None, reader_failed=True)
    return eligibility, check_proof(order, rdate, extraction, reader_failed=reader_failed, image_sharp=sharp)


def make_brief(order: Order, decision: CaseDecision) -> Brief:
    min_nights = None
    if decision.next_step == "not_yet" and order.order_date:
        min_nights = policy.WINDOWS[policy.regime_for(order.order_date)][0]
    first = (order.customer_name or "there").split()[0]
    return Brief(first_name=first, order_id=order.order_id, product=f"{order.model} {order.size}".strip(),
                 next_step=decision.next_step, earliest_date=decision.earliest_date, min_nights=min_nights,
                 missing=decision.missing, policy_lines=policy_lines_for(decision.next_step, decision.missing))


@dataclass
class CaseResult:
    decision: CaseDecision
    brief: Brief
    draft: DraftResult
    extra_cost_usd: float = 0.0  # cost of a second draft, if the model's flag changed the case


def produce_case(order: Order, eligibility: Eligibility, proof: ProofResult, email_text: str,
                 client=None, request_id: str = "") -> CaseResult:
    """Decide the status, then write the draft. If the model's flag adds a human review, the draft is
    written again for the new next step (the status only ever moves to needs_human, never the other way)."""
    decision = decide_case(eligibility, proof, email_text)
    brief = make_brief(order, decision)
    draft = write_draft(brief, email_text, client, request_id)
    if draft.skip_flag and decision.status != NEEDS_HUMAN:
        decision = decide_case(eligibility, proof, email_text, model_flag=True)
        brief = make_brief(order, decision)
        second = write_draft(brief, email_text, client, request_id)
        second.review_flags = list(dict.fromkeys(second.review_flags))
        second.input_tokens += draft.input_tokens
        second.output_tokens += draft.output_tokens
        second.cost_usd += draft.cost_usd
        second.skip_flag = True
        return CaseResult(decision, brief, second, draft.cost_usd)
    return CaseResult(decision, brief, draft)
