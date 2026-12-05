"""Everything the screen shows for one case, built from the saved data and the rules. No model call.

The status is always recomputed here by code. A saved draft is only used if it was written for the same
next step; otherwise the case shows "no draft available" and cannot be approved.
"""
import hashlib
import logging
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import policy
from .case import READY, decide_case
from .data import DATA_DIR, load_orders, load_requests
from .draft_checks import Brief, check_draft, fallback_draft, subject_for
from .pipeline import assess, load_saved_extractions, make_brief
from .rules import Order
from .schemas import ReceiptExtraction
from .versions import policy_version, text_sha256

log = logging.getLogger("returndesk.view")
CUSTOMER_FORM = "customer_form"
FLAG_NOT_MODEL_CHECKED = "message_not_checked_by_AI"
FLAG_OTHER_REQUEST = "another_request_for_this_order"
REQUEST_ID = re.compile(r"^REQ-\d{3}$")
STATUS_LABEL = {"ready_for_approval": "Ready for approval", "not_yet_eligible": "Not yet eligible",
                "needs_info": "Needs information", "needs_human": "Needs a person"}
FIELDS = [("Organisation", "organisation"), ("Date", "receipt_date"), ("Donor", "donor_name"),
          ("Address", "address"), ("Brand", "item_brand"), ("Model", "item_model"), ("Size", "item_size"),
          ("Letterhead", "letterhead_present"), ("Signature", "signature_present"), ("Legible", "legible")]
DATA_FILES = ["orders.csv", "requests.csv", "extractions.json", "drafts.json"]


@dataclass
class Context:
    """The saved data the screen reads. Plain dicts, so tests can remove pieces."""
    data_dir: Path
    orders: dict
    requests: dict
    extractions: dict
    drafts: dict
    fingerprint: str
    order_rows: dict = field(default_factory=dict)  # raw CSV rows (amount, financed)
    policy_version: str = ""


def load_context(data_dir: Path = DATA_DIR) -> Context:
    drafts_path = data_dir / "drafts.json"
    digest = hashlib.sha256()
    for name in DATA_FILES:
        p = data_dir / name
        digest.update(p.read_bytes() if p.exists() else b"")
    import csv
    with open(data_dir / "orders.csv", newline="") as f:
        order_rows = {r["order_id"]: r for r in csv.DictReader(f)}
    return Context(data_dir, load_orders(data_dir), {r["request_id"]: r for r in load_requests(data_dir)},
                   load_saved_extractions(data_dir),
                   json.loads(drafts_path.read_text()) if drafts_path.exists() else {},
                   digest.hexdigest()[:12], order_rows, policy_version())


def receipt_reading_for(ctx: "Context", receipt_file: str) -> Optional[dict]:
    """F17: the saved, earlier reading of a sample receipt image, found by its file (never a new AI call)."""
    for saved in ctx.extractions.values():
        if receipt_file and isinstance(saved, dict) and saved.get("receipt_file") == receipt_file:
            return saved
    return None


def with_customer_requests(ctx: "Context", rows: list) -> "Context":
    """F17: the context plus the requests sent from the customer form. The data fingerprint is unchanged:
    it covers the sample files only. The sample requests are never changed."""
    if not rows:
        return ctx
    requests = dict(ctx.requests)
    for r in rows:
        requests[r["request_id"]] = {
            "request_id": r["request_id"], "order_id": r["order_id"], "request_date": r["request_date"],
            "from_email": ctx.order_rows.get(r["order_id"], {}).get("email", ""),  # the made-up order's email
            "subject": f"Return request {r['order_id']}", "body": r["body"],
            "receipt_file": r.get("receipt_file") or "", "source": CUSTOMER_FORM}
    return Context(ctx.data_dir, ctx.orders, requests, ctx.extractions, ctx.drafts, ctx.fingerprint,
                   ctx.order_rows, ctx.policy_version)


@dataclass
class CaseView:
    request_id: str
    request: dict
    order: Optional[Order]
    status: str
    status_label: str
    next_step: str
    reasons: list
    missing: list
    earliest_date: Optional[str]
    review_flags: list
    rule_results: list  # (rule, passed, detail)
    receipt: Optional[dict]  # fields, checks, match score; None when no receipt reading
    has_receipt_file: bool
    draft: Optional[dict]  # subject, body, source, model; None when not available
    brief: Optional[Brief]
    refund: Optional[dict]  # order_id, amount_usd, financed; only for ready cases
    order_facts: list = field(default_factory=list)
    first_name: str = ""
    product: str = ""


def case_view(ctx: Context, request_id: str) -> Optional[CaseView]:
    if not REQUEST_ID.match(request_id or "") or request_id not in ctx.requests:
        return None
    request = ctx.requests[request_id]
    order = ctx.orders.get(request["order_id"])
    from_form = request.get("source") == CUSTOMER_FORM
    saved_read = (receipt_reading_for(ctx, request.get("receipt_file", "")) if from_form
                  else ctx.extractions.get(request_id))
    eligibility, proof = assess(request, order, saved_read, ctx.data_dir)
    saved_draft = None if from_form else ctx.drafts.get(request_id)
    same_email = bool(saved_draft) and saved_draft.get("email_sha256") == text_sha256(request.get("body", ""))
    if not same_email:  # a draft or a judgement made for another email is never used
        saved_draft = None
    model_flag = bool(saved_draft and "bypass_flag" in saved_draft.get("review_flags", []))
    decision = decide_case(eligibility, proof, request.get("body", ""), model_flag=model_flag)

    rule_results = [(r.rule, r.passed, r.detail) for r in eligibility.rules]
    receipt = None
    checked = None
    if saved_read and saved_read.get("extraction") and "R7_reader_failed" not in proof.reasons:
        try:  # show the checked values, never the raw saved ones
            checked = ReceiptExtraction.model_validate(saved_read["extraction"])
        except ValueError:
            checked = None
    if checked is not None:
        receipt = {"fields": [(label, getattr(checked, name).value, getattr(checked, name).confidence)
                              for label, name in FIELDS],
                   "checks": [(c.name, c.passed, c.detail) for c in proof.checks],
                   "match_score": proof.match_score, "model": saved_read.get("model", ""),
                   "prompt_version": saved_read.get("prompt_version") or "not recorded"}
    proof_line = {"proof_ok": "Receipt matches the order", "needs_info": "Receipt is missing something",
                  "needs_human": "Receipt needs a person"}[proof.status]
    rule_results.append(("R5-R7", proof.status == "proof_ok",
                         proof_line + (": " + ", ".join(proof.missing + proof.reasons) if proof.reasons else "")))

    draft = brief = None
    if order is not None:
        brief = make_brief(order, decision)
        if _draft_still_fits(saved_draft, decision, brief):
            draft = {k: saved_draft.get(k) for k in ("subject", "body", "source", "model")}
            draft["subject"] = subject_for(brief)  # the saved model subject is never shown or approved
            draft["prompt_version"] = saved_draft.get("prompt_version") or "not recorded"
            draft["check_history"] = saved_draft.get("check_history", "not recorded")
        elif from_form:
            draft = _template_draft(brief)
    refund = None
    if decision.status == READY and order is not None:
        amount = _amount(order, ctx, request)
        if amount > 0:
            refund = {"order_id": order.order_id, "amount_usd": amount, "financed": _financed(ctx, request)}
        else:  # a missing, zero or negative order amount never becomes a refund packet: a person looks at it
            decision.status, decision.next_step = "needs_human", "holding"
            decision.reasons = list(decision.reasons) + ["R8_invalid_amount"]
            brief = make_brief(order, decision)
            draft = (_template_draft(brief) if from_form
                     else draft if _draft_still_fits(saved_draft, decision, brief) else None)

    facts = []
    if order is not None:
        regime = policy.regime_for(order.order_date) if order.order_date else None
        facts = [("Order", order.order_id), ("Product", f"{order.model} {order.size}"),
                 ("Ordered", order.order_date.isoformat() if order.order_date else "not available"),
                 ("Delivered", order.delivery_date.isoformat() if order.delivery_date else "not available"),
                 ("Bought", "puffy.com (direct)" if order.channel == "direct" else "through a retailer"),
                 ("Trial", "365 nights (from 30)" if regime == "new" else "101 nights (from 14)" if regime else "unknown"),
                 ("Earlier returns", str(order.prior_returns) if order.prior_returns is not None else "not available"), ("Financed", _financed(ctx, request)),
                 ("Request date", request.get("request_date", ""))]
    return CaseView(
        request_id=request_id, request=request, order=order, status=decision.status,
        status_label=STATUS_LABEL[decision.status], next_step=decision.next_step, reasons=decision.reasons,
        missing=decision.missing, earliest_date=decision.earliest_date.isoformat() if decision.earliest_date else None,
        review_flags=sorted(set(decision.review_flags + (saved_draft or {}).get("review_flags", [])
                                + _form_flags(ctx, request_id, request))),
        rule_results=rule_results, receipt=receipt, has_receipt_file=bool(request.get("receipt_file")),
        draft=draft, brief=brief, refund=refund, order_facts=facts,
        first_name=(order.customer_name.split()[0] if order and order.customer_name else "unknown"),
        product=f"{order.model} {order.size}" if order else "unknown order")


def _template_draft(brief) -> Optional[dict]:
    """F17: the fixed, code-written reply for a form request (no AI call), shown only if it passes the checks."""
    subject, body = fallback_draft(brief)
    if check_draft(body, brief):
        return None
    return {"subject": subject, "body": body, "source": "template", "model": "fixed template (no AI call)",
            "prompt_version": "template", "check_history": "passed the checks"}


def _form_flags(ctx, request_id, request) -> list:
    """F17: a form message is not checked by the model, and a second request on one order needs a look."""
    if request.get("source") != CUSTOMER_FORM:
        return []
    flags = [FLAG_NOT_MODEL_CHECKED]
    if any(rid != request_id and r.get("order_id") == request["order_id"] for rid, r in ctx.requests.items()):
        flags.append(FLAG_OTHER_REQUEST)
    return flags


def _draft_still_fits(saved: Optional[dict], decision, brief) -> bool:
    """A saved draft is used only if it was written for today's facts and still passes today's checks."""
    if not saved or not saved.get("body") or saved.get("next_step") != decision.next_step:
        return False
    today_date = decision.earliest_date.isoformat() if decision.earliest_date else None
    if saved.get("earliest_date") != today_date or list(saved.get("missing") or []) != list(decision.missing):
        return False
    return check_draft(saved["body"], brief) == []


def _amount(order, ctx, request) -> int:
    try:
        return int(ctx.order_rows.get(request["order_id"], {}).get("amount_usd") or 0)
    except ValueError:
        return 0


def _financed(ctx, request) -> str:
    return ctx.order_rows.get(request["order_id"], {}).get("financed") or "unknown"


def snapshot(view: CaseView, ctx: Context, *, final_subject=None, final_body=None, edited=False,
             edit_warnings=None) -> dict:
    """What the approver saw, saved with the decision so the audit log can show it later."""
    return {
        "status": view.status, "next_step": view.next_step, "reasons": view.reasons,
        "missing": view.missing, "earliest_date": view.earliest_date, "review_flags": view.review_flags,
        "rule_results": view.rule_results,
        "receipt_checks": view.receipt["checks"] if view.receipt else None,
        "match_score": view.receipt["match_score"] if view.receipt else None,
        "reader_model": view.receipt["model"] if view.receipt else "no receipt reading",
        "reader_prompt_version": view.receipt["prompt_version"] if view.receipt else "no receipt reading",
        "original_subject": view.draft["subject"] if view.draft else None,
        "original_body": view.draft["body"] if view.draft else None,
        "writer_model": view.draft["model"] if view.draft else "no draft",
        "writer_prompt_version": view.draft["prompt_version"] if view.draft else "no draft",
        "draft_source": view.draft["source"] if view.draft else None,
        "draft_check_history": view.draft["check_history"] if view.draft else None,
        "final_subject": final_subject, "final_body": final_body, "edited": edited,
        "edit_warnings": edit_warnings or [], "refund": view.refund,
        "data_fingerprint": ctx.fingerprint, "policy_source": policy.SOURCE,
        "policy_version": ctx.policy_version,
    }


def queue_rows(ctx: Context) -> list:
    rows = []
    form_first = sorted((r for r in ctx.requests if ctx.requests[r].get("source") == CUSTOMER_FORM), reverse=True)
    for rid in form_first + sorted(r for r in ctx.requests if r not in form_first):
        try:
            v = case_view(ctx, rid)
        except Exception as err:  # one broken case never takes down the queue
            log.warning("case could not be built request=%s error=%s", rid, type(err).__name__)
            rows.append({"request_id": rid, "first_name": "unknown", "product": "could not be loaded",
                         "status": "needs_human", "status_label": STATUS_LABEL["needs_human"],
                         "flags": ["case_error"]})
            continue
        rows.append({"request_id": rid, "first_name": v.first_name, "product": v.product,
                     "status": v.status, "status_label": v.status_label, "flags": v.review_flags,
                     "from_form": v.request.get("source") == CUSTOMER_FORM})
    return rows


def household_info(ctx: Context, view: "CaseView"):
    """For the R4 check at queue time: every order of this household and its earlier-return count."""
    household = ctx.order_rows.get(view.request["order_id"], {}).get("household_id")
    if not household or view.order is None or view.order.prior_returns is None:
        return None
    order_ids = [oid for oid, row in ctx.order_rows.items() if row.get("household_id") == household]
    return {"household_id": household, "order_ids": order_ids, "prior": view.order.prior_returns}
