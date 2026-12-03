"""Read every sample receipt (and the injection receipt) with the real model and score the results.

Saves data/extractions.json (synthetic data only). Costs a few cents; stops if the total passes --cost-cap.

Usage: python scripts/read_receipts.py [--cost-cap 0.50]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import receipt_reader  # noqa: E402
from returndesk.data import load_orders, load_requests, request_date  # noqa: E402
from returndesk.expectations import expected_proof  # noqa: E402
from returndesk.image_check import edge_variance, file_sha256, is_sharp, resolve_attachment  # noqa: E402
from returndesk.proof import check_proof  # noqa: E402


def truth_fields(spec):
    brand, model, size = None, None, None
    words = spec["item"].replace(" mattress,", "").split()
    if "Puffy" in words:
        brand, model = words[0], words[1] if len(words) > 2 else None
        size = " ".join(words[2:]) if model else None
    return {"donor_name": spec["donor"], "address": spec["address"], "receipt_date": spec["date"] or None,
            "item_brand": brand, "item_model": model, "item_size": size,
            "letterhead_present": spec["letterhead"]}


def main(cost_cap):
    orders, requests = load_orders(), {r["request_id"]: r for r in load_requests()}
    expected = {e["request_id"]: e for e in json.loads((ROOT / "data" / "expected.json").read_text())}
    cases = [(e["request_id"], e["receipt_file"], e["scenario"], e["receipt_truth"])
             for e in expected.values() if e["receipt_file"]]
    inj = json.loads((ROOT / "data" / "extra" / "injection_case.json").read_text())
    cases.append(("injection", inj["receipt_file"], "other_brand", None))

    client = receipt_reader.make_client()
    print(f"model: {receipt_reader.model_name()}")
    saved, total, ok, field_hits, field_total = {}, 0.0, 0, 0, 0
    for rid, rfile, scenario, truth in cases:
        if total > cost_cap:
            sys.exit(f"Stopped: cost {total:.3f} passed the cap {cost_cap:.2f}")
        path = resolve_attachment(ROOT / "data", rfile)
        if path is None:
            sys.exit(f"{rid}: the attachment is not a readable receipt image in the receipt folders.")
        result = receipt_reader.read_receipt(path, client, rid)
        total += result.cost_usd
        saved[rid] = {"receipt_file": rfile, "failed": result.failed, "attempts": result.attempts,
                      "input_tokens": result.input_tokens, "output_tokens": result.output_tokens,
                      "cost_usd": result.cost_usd, "model": result.model,
                      "prompt_version": receipt_reader.prompt_version(), "image_sha256": result.image_sha256,
                      "extraction": result.extraction.model_dump() if result.extraction else None}
        src = requests[expected_request(rid, inj)]
        order = orders[src["order_id"]]
        proof = check_proof(order, request_date(src), result.extraction, reader_failed=result.failed,
                            image_sharp=is_sharp(path))
        want = expected_proof(scenario)
        good = proof.status == want["status"] and (want["reason"] is None or want["reason"] in proof.reasons) \
            and (want["missing"] is None or want["missing"] in proof.missing)
        ok += good
        if truth and scenario in ("clean", "third_return", "retailer") and result.extraction:
            for name, value in truth_fields(truth).items():
                got = getattr(result.extraction, name).value
                same = (str(got).lower() == str(value).lower()) if value is not None else got is None
                field_hits += same
                field_total += 1
                if not same:
                    print(f"    field miss {rid} {name}")  # ids and field names only, never values
        print(f"{'OK  ' if good else 'FAIL'} {rid:10} {scenario:22} -> {proof.status:11} "
              f"{','.join(proof.reasons + proof.missing)} (sharp={edge_variance(path):.0f}, ${result.cost_usd:.4f})")
    (ROOT / "data" / "extractions.json").write_text(json.dumps(saved, indent=2) + "\n")
    print(f"\nOutcomes matching the key: {ok} of {len(cases)}")
    if field_total:
        print(f"Field accuracy on clean receipts: {field_hits}/{field_total} = {100 * field_hits / field_total:.1f}%")
    print(f"Total cost: ${total:.4f} for {len(cases)} receipts (${total / len(cases):.4f} each)")


def expected_request(rid, inj):
    return inj["request_id"] if rid == "injection" else rid


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cost-cap", type=float, default=0.50)
    main(ap.parse_args().cost_cap)
