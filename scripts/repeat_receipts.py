"""Read receipts several times with the real model and check every outcome matches the answer key.

This is the repeat check for receipt reading: one lucky run is not enough. Costs about $0.0004 per read.
Exits with code 1 if any read gives the wrong receipt-stage outcome.

Usage: python scripts/repeat_receipts.py [--repeat 3] [--only REQ-016]
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import receipt_reader  # noqa: E402
from returndesk.data import load_orders, load_requests, request_date  # noqa: E402
from returndesk.expectations import expected_proof  # noqa: E402
from returndesk.image_check import is_sharp, resolve_attachment  # noqa: E402
from returndesk.proof import check_proof  # noqa: E402

COST_CAP = 0.50


def main(repeat, only):
    orders, requests = load_orders(), {r["request_id"]: r for r in load_requests()}
    key = json.loads((ROOT / "data" / "expected.json").read_text())
    cases = [e for e in key if e["receipt_file"] and (not only or e["request_id"] in only)]
    client = receipt_reader.make_client()
    print(f"model {receipt_reader.model_name()} · reader prompt {receipt_reader.prompt_version()} · "
          f"{len(cases)} receipts x {repeat}")
    wrong, total, lowest = 0, 0.0, defaultdict(lambda: 1.0)
    for e in cases:
        rid, path = e["request_id"], resolve_attachment(ROOT / "data", e["receipt_file"])
        if path is None:
            sys.exit(f"{rid}: the attachment is not a readable receipt image in the receipt folders.")
        order, req = orders[requests[rid]["order_id"]], requests[rid]
        want = expected_proof(e["scenario"])
        outcomes = []
        for _ in range(repeat):
            if total > COST_CAP:
                sys.exit(f"Stopped: cost {total:.3f} passed the cap {COST_CAP:.2f}")
            res = receipt_reader.read_receipt(path, client, rid)
            total += res.cost_usd
            proof = check_proof(order, request_date(req), res.extraction, reader_failed=res.failed,
                                image_sharp=is_sharp(path))
            good = proof.status == want["status"] and (want["reason"] is None or want["reason"] in proof.reasons) \
                and (want["missing"] is None or want["missing"] in proof.missing)
            wrong += not good
            outcomes.append("ok" if good else f"WRONG {proof.status} {','.join(proof.reasons)}")
            if res.extraction:
                for name, field in res.extraction:
                    lowest[name] = min(lowest[name], field.confidence)
        print(f"{rid} {e['scenario']:22} " + " | ".join(outcomes))
    print("\nLowest confidence seen per field: " + ", ".join(f"{k} {v:.2f}" for k, v in sorted(lowest.items())))
    print(f"Wrong outcomes: {wrong} of {len(cases) * repeat} reads · cost ${total:.4f}")
    sys.exit(1 if wrong else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=3)
    ap.add_argument("--only", nargs="*", default=None)
    args = ap.parse_args()
    main(args.repeat, set(args.only) if args.only else None)
