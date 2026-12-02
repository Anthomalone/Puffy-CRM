# Plan: F2 Eligibility rules

## Goal

Given an order and a request date, the code says one of three things: eligible, not yet eligible (with the earliest date), or needs a person (with the reasons). It follows Puffy's two trial rules, the direct-purchase rule and the two-returns cap. No AI is involved, so the answer is always the same for the same input.

## Feature

F2. Done check: `pytest` shows one passing test per rule, each naming its rule id, and the night-8 case gives "not yet eligible, earliest date shown". Serves AC1 and AC2.

## Steps

1. Package skeleton: `src/returndesk/` and a `pytest.ini` so tests can import it. Run: `python -m pytest` still passes the 10 existing tests.
2. `src/returndesk/policy.py`: the policy facts in one place (cutoff date 2026-02-23, 30 to 365 nights for newer orders, 14 to 101 for older ones, at most 2 earlier returns, source line pointing to `data/rules.md`). Run: import it and print the values.
3. `src/returndesk/rules.py`: one small function per rule (R8 data check, R3 channel, R4 household cap, R1 and R2 trial window) and one `check_eligibility(order, request_date)` that runs all of them and returns the result: `eligible`, `not_yet_eligible` (with `earliest_date`) or `needs_human`, plus a list of every rule with passed or failed and a plain reason. A person is needed if any rule asks for one; otherwise "not yet" beats "eligible". Run: call it on one sample order and see the result.
4. `tests/test_rules.py`: unit tests named by rule id, including the edges: night 29 too early and night 30 fine; night 365 fine and 366 past the window; night 13 too early, 14 fine, 101 fine, 102 past; an order on 2026-02-22 (old rules) and on 2026-02-23 (new rules); two earlier returns means a person; a retailer order means a person; a missing or impossible date means a person. Run: `python -m pytest tests/test_rules.py` shows all passing.
5. `tests/test_rules_gold.py`: run the rules over all 40 sample requests and compare with the answer key in `data/expected.json` (the test reads the key, the rules never do). Run: all 40 match, including the AC1 case (REQ-020, eligible) and the AC2 case (REQ-022, not yet eligible with the earliest date).
6. `scripts/check_request.py`: prints the result for one sample request in plain words. Run: `python scripts/check_request.py REQ-022` shows "not yet eligible, earliest date ...".

## Files

Create: `pytest.ini`, `src/returndesk/__init__.py`, `src/returndesk/policy.py`, `src/returndesk/rules.py`, `tests/test_rules.py`, `tests/test_rules_gold.py`, `scripts/check_request.py`. Edit only the plan's own Verification section afterwards. The data files do not change.

## AI parts

None. The model never decides a rule.

## Sending and data

Nothing is sent or stored. Only the synthetic sample data is used.

## Checks

- `python -m pytest` passes everything, old and new.
- `python -m pytest -v` lists a test for each of R1, R2, R3, R4 and R8 with the id in its name.
- `python scripts/check_request.py REQ-022` prints "not yet eligible" with the earliest eligible date; `REQ-020` prints "eligible".
- The gold test shows 40 of 40 requests match the answer key.

## What could break

The riskiest part is the edge counting: whether night 30 is allowed, and which date picks the trial (order date or delivery date). A mistake of one day would flip a customer's result. The edge tests and the live policy wording ("no later than the 365th day following delivery", "minimum of 30 nights", "purchases made on or after February 23, 2026") guard this. Nothing built earlier is touched.

## Not doing

No receipt checks (R5 to R7), no replies, no screen, no database, no refund amounts. The rules read plain order data only; they never call a model.

## Questions

None blocking. Two assumptions, from the live policy page: night 30 and night 365 are both allowed ("minimum of 30 nights", "no later than the 365th day"), and the trial regime follows the order date, while the night count runs from delivery.

## Changes from the plan

- Added `src/returndesk/data.py` (loads the sample CSV files), used by the check script and the gold test.
- The AC1 and AC2 cases are REQ-020 and REQ-022. The ids I quoted earlier (REQ-040, REQ-007) came from before the data was regenerated in F1. The gold test now finds those cases by their properties, not by id.

## Verification

- `python -m pytest`: 34 passed (10 data tests, 20 rule tests, 4 gold tests).
- One test each for R1, R2, R3, R4 and R8 with the id in its name, including the edge nights (29/30, 365/366, 13/14, 101/102) and the Feb 22 / Feb 23 order dates.
- Gold test: all 40 sample requests match the answer key; the 5 "too early" requests name the right earliest date.
- `python scripts/check_request.py REQ-022` prints NOT YET ELIGIBLE with earliest date 2026-02-27; `REQ-020` prints ELIGIBLE.
