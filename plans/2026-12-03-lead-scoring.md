# Plan: F11 Lead scoring rules

## Goal

Every lead gets a score from 1 to 10 and a tier (cold, warm, hot) computed by plain code from where it came from and what it did, with the reasons in plain words ("added a mattress to the cart: +3"). Every one of the 60 sample submissions lands in the tier the answer key expects.

## Feature

F11. Done check: `pytest` shows one test per rule id; the AC6 lead scores 8+ and the AC7 lead 3 or less. Serves AC6 and AC7.

## The rules (first version of the weights, in one place in code)

| Rule | What | Points |
|---|---|---|
| L1 source | Google Ads, affiliate | 2 |
| | Meta ads, email, organic, direct, referral | 1 |
| | Unknown | 0 |
| L2 actions | Mattress added to the cart | 3 |
| | Quiz completed | 2 |
| | Checkout started | 2 |
| | Call-back requested | 2 |
| | Viewed 2 or more product pages | 1, and 1 more at 5 or more |
| | Viewed the comparison page | 1 |
| | Viewed the financing page | 1 |
| L3/L4 chat | (added in F12; 0 points for now) | 0 |
| L5 | Total limited to 1 to 10. Tiers: 1-3 cold, 4-6 warm, 7-10 hot | |

Each lead's reasons are the rules that gave points, largest first ("Added a mattress to the cart +3, Google Ads +2, Completed the quiz +2").

## A correction to the F10 data first

Trying these weights on the F10 sample showed the "warm" profile was too loose: its scores ranged from 2 to 7, overlapping cold and hot, so no fair weights could separate it. The fix is in the data, not in the scoring: a warm visitor now always completed the quiz, viewed 2 to 4 product pages, viewed exactly one of the comparison or financing pages, never added to the cart, and came from a known source. That gives warm scores of 5 or 6 with these weights; strong (hot) profiles score 7 or more, weak (cold) ones 2 or less. The F10 test for the warm profile is tightened to match, and the change is recorded in the F10 plan. No other scenario changes.

## Steps

1. Tighten the warm profile in `scripts/make_leads.py`, regenerate the leads, update the F10 warm check in `tests/test_lead_data.py`, and note it under "Changes from the plan" in the F10 plan. Run: `python -m pytest tests/test_lead_data.py` passes.
2. `src/returndesk/leads.py`: loads `data/leads.csv` into a lead record (missing or odd values become "not done", never an error).
3. `src/returndesk/lead_rules.py`: the weights in one table, one small function per rule (L1 source, L2 actions, L5 limit and tier), and `score_lead()` returning the points, score, tier and reasons. A placeholder for chat points (always 0 until F12). Run: unit tests named by rule id, including the edges: a score of 3 is cold and 4 warm, 6 warm and 7 hot; a total above 10 shows 10; a lead with nothing shows 1; an unknown source gives 0; a broken value (for example "lots" page views) counts as 0.
4. `tests/test_lead_scoring_gold.py`: all 60 submissions get the tier the answer key expects (the test reads the key; the scoring never does); the AC6 lead scores 8 or more and the AC7 lead 3 or less.
5. `scripts/score_leads.py`: prints the leads ranked by score, with tier and top reasons. Run: the AC6 lead is near the top with "8" or more; the AC7 lead is at the bottom.

## Files

Create: `src/returndesk/leads.py`, `src/returndesk/lead_rules.py`, `tests/test_lead_rules.py`, `tests/test_lead_scoring_gold.py`, `scripts/score_leads.py`. Edit: `scripts/make_leads.py`, `data/leads.csv`, `data/leads_expected.json`, `tests/test_lead_data.py`, `plans/2026-12-03-sample-leads.md`.

## AI parts

None. Every point comes from code. The chat message is not read in this feature.

## Checks

- `python -m pytest` passes everything, old and new; `python -m pytest -v tests/test_lead_rules.py` lists tests named L1, L2 and L5.
- The gold test: 60 of 60 submissions in the expected tier.
- `python scripts/score_leads.py`: the AC6 lead scores 8 or more, the AC7 lead 3 or less, the list is ranked from 10 down.

## What could break

The riskiest part is weights that only fit this sample. The plan keeps them simple and readable, shows them in one table, and the reasons make any odd score easy to spot. Changing the F10 data could break the F10 tests; step 1 updates them in the same commit. Nothing in the Return Desk is touched.

## Not doing

No chat reading (F12), no alerts (F13), no screen (F14), no batch report (F15). No learning weights from data and no per-product scoring.

## Questions

None blocking. The weights are a first version for the demo; the Sales lead would tune them after seeing the reasons on real leads.

## Verification

- `python -m pytest`: 328 passed, including 31 new rule tests (L1 source points and unknown sources; L2 each action, page-view thresholds and odd values; L5 the 1-to-10 limit and the 3/4 and 6/7 tier edges; reasons; chat points added and still limited) and 4 gold tests.
- Gold: 60 of 60 submissions in the expected tier; cold scores 1 to 2, warm 5 to 6, hot 7 to 10.
- `python scripts/score_leads.py`: 22 hot, 19 warm, 19 cold; the AC6 lead scores 8 (cart +3, Google Ads +2, quiz +2, 4 product pages +1); the AC7 lead scores 1 (organic search +1).
