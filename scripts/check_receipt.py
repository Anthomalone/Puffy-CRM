"""Show one sample request's receipt result in plain words.

By default it uses the saved extractions (same answer every time, no cost). --live reads the receipt
again with the real model.

Usage: python scripts/check_receipt.py REQ-020 [--live]
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import receipt_reader  # noqa: E402
from returndesk.data import load_orders, load_requests, request_date  # noqa: E402
from returndesk.image_check import is_sharp, resolve_attachment  # noqa: E402
from returndesk.proof import check_proof  # noqa: E402
from returndesk.schemas import ReceiptExtraction  # noqa: E402

LABEL = {"proof_ok": "RECEIPT OK (matches order)", "needs_info": "NEEDS INFORMATION FROM THE CUSTOMER",
         "needs_human": "NEEDS A PERSON"}
SHOWN = [("Organisation", "organisation"), ("Date", "receipt_date"), ("Donor", "donor_name"),
         ("Address", "address"), ("Brand", "item_brand"), ("Model", "item_model"), ("Size", "item_size"),
         ("Letterhead", "letterhead_present"), ("Signature", "signature_present"), ("Legible", "legible")]


def main(request_id, live):
    request = next((r for r in load_requests() if r["request_id"] == request_id), None)
    if request is None:
        sys.exit(f"No request called {request_id}")
    order = load_orders()[request["order_id"]]
    rfile = request["receipt_file"]
    print(f"{request_id} (order {order.order_id}, requested {request['request_date']})")
    if not rfile:
        result = check_proof(order, request_date(request), None, receipt_attached=False)
        extraction, failed, sharp = None, False, True
    else:
        path = resolve_attachment(ROOT / "data", rfile)
        if path is None:
            sys.exit(f"{request_id}: the attachment is not a readable receipt image in the receipt folders.")
        sharp = is_sharp(path)
        if live:
            read = receipt_reader.read_receipt(path)
            extraction, failed = read.extraction, read.failed
            print(f"(live read: {read.input_tokens} in / {read.output_tokens} out tokens, ${read.cost_usd:.4f})")
        else:
            saved = json.loads((ROOT / "data" / "extractions.json").read_text())[request_id]
            failed = saved["failed"]
            extraction = ReceiptExtraction.model_validate(saved["extraction"]) if saved["extraction"] else None
        result = check_proof(order, request_date(request), extraction, reader_failed=failed, image_sharp=sharp)
    if extraction:
        print("Fields read from the receipt (confidence):")
        for label, name in SHOWN:
            f = getattr(extraction, name)
            print(f"  {label:13} {f.value if f.value is not None else '(not on the receipt)'}  ({f.confidence:.2f})")
    print(f"Result: {LABEL[result.status]}")
    if result.missing:
        print("Missing: " + ", ".join(result.missing))
    if result.reasons:
        print("Reasons: " + ", ".join(result.reasons))
    for c in result.checks:
        print(f"  {'pass' if c.passed else 'FAIL'}: {c.name} - {c.detail}")
    if result.match_score is not None:
        print(f"Match score: {result.match_score:.0%}")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--live"]
    if len(args) != 1:
        sys.exit("Usage: python scripts/check_receipt.py REQ-020 [--live]")
    main(args[0], "--live" in sys.argv)
