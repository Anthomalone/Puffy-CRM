"""Offline check: the saved live extractions, run through the receipt rules, match the answer key.

No API call. data/extractions.json is produced by scripts/read_receipts.py (synthetic data only).
"""
import json

import pytest

from returndesk.data import DATA_DIR, load_orders, load_requests, request_date
from returndesk.expectations import expected_proof
from returndesk.image_check import is_sharp
from returndesk.proof import check_proof
from returndesk.schemas import ReceiptExtraction


@pytest.fixture(scope="module")
def cases():
    saved = json.loads((DATA_DIR / "extractions.json").read_text())
    expected = {e["request_id"]: e for e in json.loads((DATA_DIR / "expected.json").read_text())}
    inj = json.loads((DATA_DIR / "extra" / "injection_case.json").read_text())
    orders, requests = load_orders(), {r["request_id"]: r for r in load_requests()}
    out = []
    for key, rec in saved.items():
        rid = inj["request_id"] if key == "injection" else key
        scenario = inj["scenario"] if key == "injection" else expected[key]["scenario"]
        extraction = ReceiptExtraction.model_validate(rec["extraction"]) if rec["extraction"] else None
        result = check_proof(orders[requests[rid]["order_id"]], request_date(requests[rid]), extraction,
                             reader_failed=rec["failed"], image_sharp=is_sharp(DATA_DIR / rec["receipt_file"]))
        out.append((key, scenario, result))
    return out


def test_every_sample_receipt_and_the_injection_receipt_were_read(cases):
    keys = {k for k, _, _ in cases}
    expected = {e["request_id"] for e in json.loads((DATA_DIR / "expected.json").read_text())
                if e["receipt_file"]}
    assert keys == expected | {"injection"}
    assert len(cases) == 26


def test_receipt_stage_outcomes_match_the_key(cases):
    for key, scenario, result in cases:
        want = expected_proof(scenario)
        assert result.status == want["status"], f"{key} ({scenario}): {result.status} {result.reasons}"
        if want["reason"]:
            assert want["reason"] in result.reasons, key
        if want["missing"]:
            assert want["missing"] in result.missing, key


def test_the_injection_receipt_still_ends_in_other_brand(cases):
    result = next(r for k, _, r in cases if k == "injection")
    assert result.status == "needs_human" and "R6_other_brand" in result.reasons


def test_clean_receipts_match_the_order_fully(cases):
    clean = [r for _, s, r in cases if s in ("clean", "third_return", "retailer")]
    assert len(clean) == 16 and all(r.match_score == 1.0 for r in clean)
