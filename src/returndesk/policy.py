"""Puffy's return-policy facts, in one place. The wording lives in data/rules.md.

Source: https://puffy.com/pages/return-policy, read 2026-12-02. Re-check before the demo.
"""
from datetime import date

CUTOFF = date(2026, 2, 23)  # purchases on or after this day get the 365-night trial
WINDOWS = {"new": (30, 365), "old": (14, 101)}  # regime -> (minimum night, last night), both allowed
MAX_PRIOR_RETURNS = 2  # lifetime maximum of two returns per household
SOURCE = "data/rules.md (puffy.com/pages/return-policy, read 2026-12-02)"


def regime_for(order_date: date) -> str:
    """The trial regime follows the purchase (order) date."""
    return "new" if order_date >= CUTOFF else "old"
