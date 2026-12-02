"""Run the rules over the 40 sample requests and compare with the answer key (expected.json).

The test reads the key. The rules never do.
"""
import json
from datetime import date

import pytest

from returndesk.data import DATA_DIR, load_orders, load_requests, request_date
from returndesk.rules import ELIGIBLE, NEEDS_HUMAN, NOT_YET, check_eligibility

RULES_ONLY_STATUS = {  # what the rules alone should say for each scenario in the key
    "too_early": NOT_YET, "past_window": NEEDS_HUMAN, "third_return": NEEDS_HUMAN,
    "retailer": NEEDS_HUMAN,
}
EXPECTED_REASON = {"past_window": "R2_past_window", "third_return": "R4_third_return",
                   "retailer": "R3_retailer"}


@pytest.fixture(scope="module")
def results():
    orders, requests = load_orders(), load_requests()
    key = {e["request_id"]: e for e in json.loads((DATA_DIR / "expected.json").read_text())}
    return [(key[r["request_id"]],
             check_eligibility(orders.get(r["order_id"]), request_date(r))) for r in requests]


def test_all_40_requests_match_the_answer_key(results):
    assert len(results) == 40
    for e, result in results:
        want = RULES_ONLY_STATUS.get(e["scenario"], ELIGIBLE)
        assert result.status == want, f"{e['request_id']} ({e['scenario']}): {result.status}"


def test_too_early_requests_name_the_right_earliest_date(results):
    checked = 0
    for e, result in results:
        if e["scenario"] == "too_early":
            assert result.earliest_date == date.fromisoformat(e["earliest_eligible_date"])
            checked += 1
    assert checked == 5


def test_needs_human_requests_give_the_expected_reason(results):
    for e, result in results:
        if e["scenario"] in EXPECTED_REASON:
            assert EXPECTED_REASON[e["scenario"]] in result.reasons, e["request_id"]


def test_ac1_case_is_eligible_and_ac2_case_is_not_yet(results):
    ac1 = [r for e, r in results if e["scenario"] == "clean" and e["night"] == 120
           and e["regime"] == "new" and e["prior_returns"] == 1]
    ac2 = [r for e, r in results if e["scenario"] == "too_early" and e["night"] == 8
           and e["regime"] == "old"]
    assert len(ac1) == 1 and ac1[0].status == ELIGIBLE
    assert len(ac2) == 1 and ac2[0].status == NOT_YET
