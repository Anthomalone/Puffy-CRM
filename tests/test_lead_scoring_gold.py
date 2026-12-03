"""All 60 sample submissions land in the tier the answer key expects.

The test reads the key; the scoring code never does.
"""
import json

import pytest

from returndesk.data import DATA_DIR
from returndesk.lead_rules import score_lead
from returndesk.leads import load_leads


@pytest.fixture(scope="module")
def scored():
    key = {k["submission_id"]: k for k in json.loads((DATA_DIR / "leads_expected.json").read_text())}
    return [(key[lead.submission_id], score_lead(lead)) for lead in load_leads()]


def test_all_60_submissions_land_in_the_expected_tier(scored):
    assert len(scored) == 60
    wrong = [(k["submission_id"], k["scenario"], s.score, s.tier, k["expected_tier"])
             for k, s in scored if s.tier != k["expected_tier"]]
    assert wrong == []


def test_ac6_lead_scores_8_or_more(scored):
    s = [s for k, s in scored if k["scenario"] == "ac6"]
    assert len(s) == 1 and s[0].score >= 8 and s[0].tier == "hot"


def test_ac7_lead_scores_3_or_less(scored):
    s = [s for k, s in scored if k["scenario"] == "ac7"]
    assert len(s) == 1 and s[0].score <= 3 and s[0].tier == "cold"


def test_tiers_are_clearly_separated(scored):
    by_tier = {}
    for k, s in scored:
        by_tier.setdefault(k["expected_tier"], []).append(s.score)
    assert max(by_tier["cold"]) <= 3 and min(by_tier["hot"]) >= 7
    assert 4 <= min(by_tier["warm"]) and max(by_tier["warm"]) <= 6
