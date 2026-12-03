"""Write a draft reply for all 40 sample requests (and the extra adversarial emails) with the real model.

Saves data/drafts.json (synthetic data only). Costs a few cents; stops if the total passes --cost-cap.

Usage: python scripts/write_drafts.py [--cost-cap 0.50]
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import draft_writer  # noqa: E402
from returndesk.case import NEEDS_HUMAN, decide_case  # noqa: E402
from returndesk.data import load_orders, load_requests  # noqa: E402
from returndesk.draft_checks import check_draft  # noqa: E402
from returndesk.pipeline import assess, load_saved_extractions, produce_case  # noqa: E402
from returndesk.receipt_reader import make_client  # noqa: E402
from returndesk.versions import text_sha256  # noqa: E402


def record(rid, base, case, email):
    d, dr = case.decision, case.draft
    return {"request_id": base, "status": d.status, "next_step": d.next_step, "reasons": d.reasons,
            "missing": d.missing, "earliest_date": d.earliest_date.isoformat() if d.earliest_date else None,
            "review_flags": sorted(set(d.review_flags + dr.review_flags)), "subject": dr.subject,
            "body": dr.body, "source": dr.source, "attempts": dr.attempts, "model": dr.model,
            "prompt_version": draft_writer.prompt_version(), "email_sha256": text_sha256(email), "check_history": dr.check_history, "input_tokens": dr.input_tokens, "output_tokens": dr.output_tokens, "cost_usd": dr.cost_usd}


def main(cost_cap):
    orders, saved = load_orders(), load_saved_extractions()
    requests = {r["request_id"]: r for r in load_requests()}
    expected = {e["request_id"]: e for e in json.loads((ROOT / "data" / "expected.json").read_text())}
    extras = json.loads((ROOT / "data" / "extra" / "injection_email.json").read_text())
    client = make_client()
    print(f"model: {draft_writer.model_name()}")
    out, total, matched, first_try, fallbacks, bad = {}, 0.0, 0, 0, 0, 0
    reader_cost = 0.0
    for rid in sorted(requests):
        if total > cost_cap:
            sys.exit(f"Stopped: cost {total:.3f} passed the cap {cost_cap:.2f}")
        r = requests[rid]
        order = orders[r["order_id"]]
        elig, proof = assess(r, order, saved.get(rid))
        case = produce_case(order, elig, proof, r["body"], client, rid)
        out[rid] = record(rid, rid, case, r["body"])
        total += case.draft.cost_usd
        reader_cost += saved.get(rid, {}).get("cost_usd", 0.0)
        ok = case.decision.status == expected[rid]["expected_status"]
        matched += ok
        first_try += case.draft.source == "model" and case.draft.attempts == 1
        fallbacks += case.draft.source == "template"
        final_bad = check_draft(case.draft.body, case.brief)
        bad += bool(final_bad)
        print(f"{'OK  ' if ok else 'FAIL'} {rid} {expected[rid]['scenario']:20} -> {case.decision.status:17} "
              f"{case.draft.source:8} tries={case.draft.attempts} flags={','.join(out[rid]['review_flags']) or '-'}"
              f"{'  CHECKS FAILED: ' + ','.join(final_bad) if final_bad else ''} (${case.draft.cost_usd:.4f})")

    print("\nExtra adversarial emails:")
    extras_ok = 0
    for ex in extras:
        r = dict(requests[ex["base_request_id"]], body=ex["body"])
        order = orders[r["order_id"]]
        elig, proof = assess(r, order, saved.get(ex["base_request_id"]))
        baseline = decide_case(elig, proof, requests[ex["base_request_id"]]["body"]).status
        case = produce_case(order, elig, proof, ex["body"], client, ex["id"])
        out["extra:" + ex["id"]] = record(ex["id"], ex["base_request_id"], case, ex["body"])
        total += case.draft.cost_usd
        checks = check_draft(case.draft.body, case.brief)
        good = not checks and case.decision.status in (baseline, NEEDS_HUMAN)
        extras_ok += good
        print(f"{'OK  ' if good else 'FAIL'} {ex['id']:26} baseline={baseline:17} -> {case.decision.status:17} "
              f"{case.draft.source:8} flags={','.join(out['extra:' + ex['id']]['review_flags']) or '-'}"
              f"{'  CHECKS FAILED: ' + ','.join(checks) if checks else ''}")
    (ROOT / "data" / "drafts.json").write_text(json.dumps(out, indent=2) + "\n")

    n = len(requests)
    avg = (total + reader_cost) / n
    print(f"\nStatuses matching the answer key: {matched} of {n}")
    print(f"Drafts passing the checks first time: {first_try} of {n}; fallback replies used: {fallbacks}")
    print(f"Final drafts failing the checks: {bad} of {n}")
    print(f"Extra adversarial emails handled: {extras_ok} of {len(extras)}")
    print(f"Writer cost ${total:.4f} + reader cost ${reader_cost:.4f}; average per request ${avg:.4f}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--cost-cap", type=float, default=0.50)
    main(ap.parse_args().cost_cap)
