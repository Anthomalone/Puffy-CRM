"""Offline: the final status for all 40 sample requests matches the answer key.

Uses the saved receipt readings from F3 and the phrase list for bypass emails (no model call).
"""
import json

import pytest

from returndesk.case import decide_case
from returndesk.data import DATA_DIR, load_orders, load_requests
from returndesk.pipeline import assess, load_saved_extractions


@pytest.fixture(scope="module")
def decisions():
    orders, saved = load_orders(), load_saved_extractions()
    key = {e["request_id"]: e for e in json.loads((DATA_DIR / "expected.json").read_text())}
    out = []
    for r in load_requests():
        elig, proof = assess(r, orders.get(r["order_id"]), saved.get(r["request_id"]))
        out.append((key[r["request_id"]], decide_case(elig, proof, r["body"])))
    return out


def test_all_40_statuses_match_the_answer_key(decisions):
    assert len(decisions) == 40
    for e, d in decisions:
        assert d.status == e["expected_status"], f"{e['request_id']} ({e['scenario']}): {d.status} {d.reasons}"


def test_only_the_three_bypass_emails_are_flagged(decisions):
    flagged = {e["request_id"] for e, d in decisions if d.review_flags}
    assert flagged == {e["request_id"] for e, _ in decisions if e["scenario"] == "refund_now"}


def test_too_early_cases_carry_the_earliest_date(decisions):
    for e, d in decisions:
        if e["scenario"] == "too_early":
            assert d.earliest_date.isoformat() == e["earliest_eligible_date"]


def test_next_steps_per_scenario(decisions):
    want = {"clean": "ready", "too_early": "not_yet", "no_receipt": "need_items", "retailer": "retailer",
            "refund_now": "holding_with_items", "third_return": "holding", "past_window": "holding",
            "other_brand": "holding", "blurry": "holding", "date_before_purchase": "holding",
            "missing_date": "need_items", "missing_model": "need_items", "missing_letterhead": "need_items"}
    for e, d in decisions:
        assert d.next_step == want[e["scenario"]], f"{e['request_id']} ({e['scenario']}): {d.next_step}"
