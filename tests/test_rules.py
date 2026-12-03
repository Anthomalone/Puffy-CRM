import pytest
"""Unit tests for the eligibility rules. Each test name starts with the rule id it checks."""
from datetime import date, timedelta

from returndesk.rules import ELIGIBLE, NEEDS_HUMAN, NOT_YET, Order, check_eligibility

NEW_DELIVERY = date(2026, 4, 1)  # an order placed on the new (365-night) rules
OLD_DELIVERY = date(2026, 1, 10)  # an order placed on the old (101-night) rules


def order(delivery=NEW_DELIVERY, channel="direct", prior=0, order_date="auto"):
    if order_date == "auto":
        order_date = delivery - timedelta(days=3)
    return Order("ORD-TEST", channel, order_date, delivery, prior)


def on_night(o, night):
    return check_eligibility(o, o.delivery_date + timedelta(days=night))


def rules_by_id(result):
    return {r.rule: r for r in result.rules}


# R1: orders from 2026-02-23 have a 365-night trial, with a 30-night minimum
def test_R1_night_29_is_too_early_and_names_the_earliest_date():
    result = on_night(order(), 29)
    assert result.status == NOT_YET
    assert result.earliest_date == NEW_DELIVERY + timedelta(days=30)
    assert result.reasons == ["R1_too_early"]


def test_R1_night_30_and_night_365_are_allowed():
    assert on_night(order(), 30).status == ELIGIBLE
    assert on_night(order(), 365).status == ELIGIBLE


def test_R1_night_366_is_past_the_window_and_goes_to_a_person():
    result = on_night(order(), 366)
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R1_past_window"]


def test_R1_order_on_2026_02_23_uses_the_new_rules():
    o = order(delivery=date(2026, 3, 1), order_date=date(2026, 2, 23))
    assert on_night(o, 20).reasons == ["R1_too_early"]
    assert on_night(o, 200).status == ELIGIBLE


# R2: orders before 2026-02-23 keep the 101-night trial, with a 14-night minimum
def test_R2_night_13_is_too_early_and_names_the_earliest_date():
    result = on_night(order(OLD_DELIVERY), 13)
    assert result.status == NOT_YET
    assert result.earliest_date == OLD_DELIVERY + timedelta(days=14)
    assert result.reasons == ["R2_too_early"]


def test_R2_night_14_and_night_101_are_allowed():
    assert on_night(order(OLD_DELIVERY), 14).status == ELIGIBLE
    assert on_night(order(OLD_DELIVERY), 101).status == ELIGIBLE


def test_R2_night_102_is_past_the_window_and_goes_to_a_person():
    result = on_night(order(OLD_DELIVERY), 102)
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R2_past_window"]


def test_R2_order_on_2026_02_22_uses_the_old_rules():
    o = order(delivery=date(2026, 2, 26), order_date=date(2026, 2, 22))
    assert on_night(o, 102).reasons == ["R2_past_window"]
    assert on_night(o, 101).status == ELIGIBLE


def test_R2_night_8_gives_not_yet_with_earliest_date():  # the AC2 case
    result = on_night(order(OLD_DELIVERY), 8)
    assert result.status == NOT_YET
    assert result.earliest_date == date(2026, 1, 24)


# R3: only direct puffy.com purchases follow the trial
def test_R3_retailer_purchase_goes_to_a_person():
    result = on_night(order(channel="retailer"), 100)
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R3_retailer"]


def test_R3_direct_purchase_passes():
    assert rules_by_id(on_night(order(), 100))["R3"].passed


# R4: lifetime maximum of two returns per household
def test_R4_two_earlier_returns_means_a_third_goes_to_a_person():
    result = on_night(order(prior=2), 100)
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R4_third_return"]


def test_R4_one_earlier_return_is_still_allowed():  # the AC1 case has one earlier return
    assert on_night(order(prior=1), 120).status == ELIGIBLE


def test_R4_third_return_wins_over_too_early():
    assert on_night(order(prior=2), 5).status == NEEDS_HUMAN


# R8: unknown order, missing or impossible dates go to a person
def test_R8_unknown_order_goes_to_a_person():
    result = check_eligibility(None, date(2026, 6, 1))
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R8_unknown_order"]


def test_R8_missing_order_date_goes_to_a_person():
    o = order(order_date=None)
    result = check_eligibility(o, NEW_DELIVERY + timedelta(days=100))
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R8_missing_date"]


def test_R8_missing_request_date_goes_to_a_person():
    assert check_eligibility(order(), None).reasons == ["R8_missing_date"]


def test_R8_request_before_delivery_goes_to_a_person():
    result = on_night(order(), -1)
    assert result.status == NEEDS_HUMAN
    assert result.reasons == ["R8_impossible_dates"]


def test_R8_delivery_before_order_date_goes_to_a_person():
    o = order(delivery=date(2026, 4, 1), order_date=date(2026, 4, 5))
    assert check_eligibility(o, date(2026, 6, 1)).reasons == ["R8_impossible_dates"]


# the AC1 case: new rules, night 120, one earlier return, direct
def test_all_rules_pass_for_a_clean_request():
    result = on_night(order(prior=1), 120)
    assert result.status == ELIGIBLE
    assert result.earliest_date is None
    assert result.reasons == []
    assert {r.rule for r in result.rules} == {"R8", "R3", "R4", "R1"}


@pytest.mark.parametrize("value", ["", "two", "-1", None])
def test_R4_a_missing_or_bad_return_count_goes_to_a_person(value):
    row = {"order_id": "O", "channel": "direct", "order_date": "2026-04-01", "delivery_date": "2026-04-04",
           "prior_returns": value}
    result = on_night(Order.from_row(row), 100)
    assert result.status == NEEDS_HUMAN and "R4_bad_return_count" in result.reasons


def test_R4_a_negative_count_goes_to_a_person():
    assert on_night(order(prior=-1), 100).reasons == ["R4_bad_return_count"]
