"""Eligibility rules R1, R2, R3, R4 and R8. Plain code: the model never decides a rule.

check_eligibility() returns one of three statuses:
  eligible          every rule passed
  not_yet_eligible  the customer is inside the minimum nights; earliest_date says when
  needs_human       a person must decide (retailer, third return, past the window, bad data)
"""
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from . import policy

ELIGIBLE, NOT_YET, NEEDS_HUMAN = "eligible", "not_yet_eligible", "needs_human"


@dataclass(frozen=True)
class Order:
    order_id: str
    channel: str  # "direct" or "retailer"
    order_date: Optional[date]
    delivery_date: Optional[date]
    prior_returns: Optional[int]  # None when the count is missing or not a number
    customer_name: str = ""  # used by the receipt checks (R6), not by the eligibility rules
    address: str = ""
    model: str = ""
    size: str = ""

    @classmethod
    def from_row(cls, row: dict) -> "Order":
        def to_date(text):
            try:
                return date.fromisoformat(text) if text else None
            except ValueError:
                return None

        try:
            prior = int(row.get("prior_returns", ""))
        except (TypeError, ValueError):
            prior = None  # never guess 0: R4 sends it to a person
        return cls(row["order_id"], row.get("channel", ""), to_date(row.get("order_date")),
                   to_date(row.get("delivery_date")), prior, row.get("customer_name", ""),
                   row.get("address", ""), row.get("model", ""), row.get("size", ""))


@dataclass(frozen=True)
class RuleResult:
    rule: str  # "R1", "R2", "R3", "R4" or "R8"
    passed: bool
    outcome: str  # what this rule asks for: ELIGIBLE, NOT_YET or NEEDS_HUMAN
    reason: str  # a code such as "R4_third_return" (empty when passed)
    detail: str  # plain words for the support agent


@dataclass(frozen=True)
class Eligibility:
    status: str
    earliest_date: Optional[date]
    rules: list = field(default_factory=list)

    @property
    def reasons(self) -> list:
        return [r.reason for r in self.rules if not r.passed]


def _ok(rule, detail):
    return RuleResult(rule, True, ELIGIBLE, "", detail)


def r8_data(order: Optional[Order], request_date: Optional[date]) -> RuleResult:
    """R8: a missing order, a missing date or impossible dates go to a person."""
    if order is None:
        return RuleResult("R8", False, NEEDS_HUMAN, "R8_unknown_order", "Order not found.")
    if order.order_date is None or order.delivery_date is None or request_date is None:
        return RuleResult("R8", False, NEEDS_HUMAN, "R8_missing_date",
                          "An order, delivery or request date is missing.")
    if order.delivery_date < order.order_date or request_date < order.delivery_date:
        return RuleResult("R8", False, NEEDS_HUMAN, "R8_impossible_dates",
                          "The dates are not in a possible order (order, delivery, request).")
    return _ok("R8", "Order and dates are present.")


def r3_channel(order: Order) -> RuleResult:
    """R3: only direct puffy.com purchases follow this trial."""
    if order.channel != "direct":
        return RuleResult("R3", False, NEEDS_HUMAN, "R3_retailer",
                          "Bought from a retailer: the retailer's policy applies, not Puffy's trial.")
    return _ok("R3", "Bought directly on puffy.com.")


def r4_household(order: Order) -> RuleResult:
    """R4: a household has a lifetime maximum of two returns."""
    if order.prior_returns is None or order.prior_returns < 0:
        return RuleResult("R4", False, NEEDS_HUMAN, "R4_bad_return_count",
                          "The household's earlier-return count is missing or not valid.")
    if order.prior_returns >= policy.MAX_PRIOR_RETURNS:
        return RuleResult("R4", False, NEEDS_HUMAN, "R4_third_return",
                          f"This household already has {order.prior_returns} returns (maximum 2).")
    return _ok("R4", f"This household has {order.prior_returns} earlier returns (maximum 2).")


def r1_r2_window(order: Order, request_date: date) -> RuleResult:
    """R1 (orders from 2026-02-23) and R2 (earlier orders): the request must fall inside the trial."""
    regime = policy.regime_for(order.order_date)
    rule = "R1" if regime == "new" else "R2"
    lowest, last = policy.WINDOWS[regime]
    night = (request_date - order.delivery_date).days
    if night < lowest:
        earliest = order.delivery_date + timedelta(days=lowest)
        return RuleResult(rule, False, NOT_YET, f"{rule}_too_early",
                          f"Night {night} after delivery; a return can be requested from night {lowest}, "
                          f"so from {earliest.isoformat()}.")
    if night > last:
        return RuleResult(rule, False, NEEDS_HUMAN, f"{rule}_past_window",
                          f"Night {night} after delivery; the trial ends at night {last}.")
    return _ok(rule, f"Night {night} is inside the trial (night {lowest} to {last}).")


def check_eligibility(order: Optional[Order], request_date: Optional[date]) -> Eligibility:
    data = r8_data(order, request_date)
    if not data.passed:  # nothing else can be judged without good data
        return Eligibility(NEEDS_HUMAN, None, [data])
    results = [data, r3_channel(order), r4_household(order), r1_r2_window(order, request_date)]
    outcomes = {r.outcome for r in results if not r.passed}
    status = NEEDS_HUMAN if NEEDS_HUMAN in outcomes else NOT_YET if NOT_YET in outcomes else ELIGIBLE
    earliest = None
    if status == NOT_YET:
        lowest = policy.WINDOWS[policy.regime_for(order.order_date)][0]
        earliest = order.delivery_date + timedelta(days=lowest)
    return Eligibility(status, earliest, results)
