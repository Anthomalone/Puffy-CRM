"""Show one sample request's final status and draft reply in plain words.

By default it shows the saved draft (same every time, no cost). --live writes the draft again with the
real model (a few cents at most).

Usage: python scripts/check_draft.py REQ-009 [--live]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk.data import load_orders, load_requests  # noqa: E402
from returndesk.pipeline import assess, load_saved_extractions, produce_case  # noqa: E402

LABEL = {"ready_for_approval": "READY FOR APPROVAL", "not_yet_eligible": "NOT YET ELIGIBLE",
         "needs_info": "NEEDS INFORMATION", "needs_human": "NEEDS A PERSON"}


def show(request, status, next_step, reasons, missing, earliest, flags, subject, body, extra=""):
    print(f"{request['request_id']} (order {request['order_id']}, requested {request['request_date']})")
    print(f"Customer wrote: {request['body']}")
    print(f"\nStatus: {LABEL[status]}   (next step: {next_step})")
    if reasons:
        print("Reasons: " + ", ".join(reasons))
    if missing:
        print("Missing: " + ", ".join(missing))
    if earliest:
        print("Earliest date: " + earliest)
    if flags:
        print("Review flags: " + ", ".join(flags))
    print(f"\nDRAFT REPLY (not sent){extra}\nSubject: {subject}\n\n{body}")


def main(request_id, live):
    request = next((r for r in load_requests() if r["request_id"] == request_id), None)
    if request is None:
        sys.exit(f"No request called {request_id}")
    if live:
        order = load_orders()[request["order_id"]]
        elig, proof = assess(request, order, load_saved_extractions().get(request_id))
        case = produce_case(order, elig, proof, request["body"], request_id=request_id)
        d, dr = case.decision, case.draft
        show(request, d.status, d.next_step, d.reasons, d.missing,
             d.earliest_date.isoformat() if d.earliest_date else None,
             sorted(set(d.review_flags + dr.review_flags)), dr.subject, dr.body,
             f"  [live: {dr.input_tokens} in / {dr.output_tokens} out tokens, ${dr.cost_usd:.4f}, model {dr.model}]")
    else:
        saved = json.loads((ROOT / "data" / "drafts.json").read_text()).get(request_id)
        if saved is None:
            sys.exit(f"No saved draft for {request_id}. Run scripts/write_drafts.py or use --live.")
        show(request, saved["status"], saved["next_step"], saved["reasons"], saved["missing"],
             saved["earliest_date"], saved["review_flags"], saved["subject"], saved["body"])


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--live"]
    if len(args) != 1:
        sys.exit("Usage: python scripts/check_draft.py REQ-009 [--live]")
    main(args[0], "--live" in sys.argv)
