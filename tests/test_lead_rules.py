"""Unit tests for the lead scoring rules. Each test name starts with the rule id it checks."""
import pytest

from returndesk.lead_rules import (Points, l1_source, l2_actions, l5_limit, l5_tier, score_lead)
from returndesk.leads import Lead


def lead(source="organic", views=0, **actions):
    row = {"submission_id": "S-1", "lead_id": "L-1", "source": source, "product_page_views": str(views)}
    row.update({k: "yes" if v else "no" for k, v in actions.items()})
    return Lead.from_row(row)


# L1: source points
@pytest.mark.parametrize("source,points", [("google_ads", 2), ("affiliate", 2), ("meta_ads", 1), ("email", 1),
                                           ("organic", 1), ("direct", 1), ("referral", 1), ("unknown", 0)])
def test_L1_source_points(source, points):
    assert l1_source(lead(source)).points == points


def test_L1_an_unexpected_source_counts_as_unknown():
    assert l1_source(lead("tiktok")).points == 0 and l1_source(lead("")).label == "Unknown source"


# L2: action points
@pytest.mark.parametrize("action,points", [("cart_added", 3), ("quiz_completed", 2), ("checkout_started", 2),
                                           ("callback_requested", 2), ("comparison_viewed", 1),
                                           ("financing_viewed", 1)])
def test_L2_each_action_gives_its_points(action, points):
    assert sum(p.points for p in l2_actions(lead(**{action: True}))) == points


@pytest.mark.parametrize("views,points", [(0, 0), (1, 0), (2, 1), (4, 1), (5, 2), (12, 2)])
def test_L2_product_page_views(views, points):
    assert sum(p.points for p in l2_actions(lead(views=views))) == points


def test_L2_odd_values_count_as_not_done():
    odd = Lead.from_row({"source": "organic", "product_page_views": "lots", "cart_added": "maybe"})
    assert l2_actions(odd) == []


# L5: limit and tiers
@pytest.mark.parametrize("total,score", [(-3, 1), (0, 1), (1, 1), (7, 7), (10, 10), (15, 10)])
def test_L5_the_score_stays_between_1_and_10(total, score):
    assert l5_limit(total) == score


@pytest.mark.parametrize("score,tier", [(1, "cold"), (3, "cold"), (4, "warm"), (6, "warm"), (7, "hot"), (10, "hot")])
def test_L5_tier_boundaries(score, tier):
    assert l5_tier(score) == tier


def test_L5_a_lead_with_nothing_scores_1_and_is_cold():
    s = score_lead(lead("unknown"))
    assert s.score == 1 and s.tier == "cold" and s.reasons == []


def test_reasons_are_plain_words_largest_first():
    s = score_lead(lead("google_ads", views=3, cart_added=True, quiz_completed=True))
    assert s.score == 8 and s.tier == "hot"
    assert s.reasons[0] == "Added a mattress to the cart +3"
    assert "Google Ads +2" in s.reasons and "Completed the quiz +2" in s.reasons


def test_chat_points_are_added_by_code_and_still_limited():
    s = score_lead(lead("google_ads", views=6, cart_added=True, quiz_completed=True, checkout_started=True),
                   chat_points=[Points("L3", "Chat: ready to buy", 3)])
    assert s.score == 10
