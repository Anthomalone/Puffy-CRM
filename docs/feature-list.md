# Feature list: Puffy Return Desk

Source: `docs/prd.md`. In build order: data, messages in, understand (model), decide (code), write the reply (model), check it (code), hand over to a person.

## Features

| ID | Feature (what a person can do or see) | Done check | AC | Version | Status |
|---|---|---|---|---|---|
| F1 | Sample data: 200 made-up orders and 40 return requests, with a receipt image for 25 of them (15 have none on purpose), including bad ones | I open the sample list and see 200 orders and 40 requests; none has a real name or address | AC5 | v1 | not started |
| F2 | Eligibility rules in code (R1 to R4, R8) | `pytest` shows one passing test per rule, each naming its rule id, and the night-8 case gives "not yet eligible, earliest date shown" | AC1, AC2 | v1 | not started |
| F3 | Receipt reading: Claude extracts fields from a receipt and the code checks them against the order (R5 to R7) | I upload a clean receipt and see the fields with confidence scores and "matches order"; a receipt for another brand shows "needs human" with the reason | AC1, AC3, AC4 | v1 | not started |
| F4 | Draft reply that names exactly what is missing or what happens next | For a request with no receipt, the draft asks for the receipt and nothing else; a "refund me now without a receipt" email changes nothing | AC3, AC4 | v1 | not started |
| F5 | Approval screen with the case, rule results, draft reply and refund packet, and Approve, Edit and Reject buttons | I pick a sample case, click Approve, and the status changes to `refund_ready`; a second click does not queue a second refund | AC1, AC5 | v1 | not started |
| F6 | Audit log: every decision with inputs, rule results, versions, approver and time | After approving a case, the log page shows one row with all those fields | AC5 | v1 | not started |
| F7 | Batch run of all 40 requests with a summary: counts per status, refunds without approval (must be 0) and average cost | `python scripts/run_batch.py` prints the summary: 0 refunds without approval, average cost under $0.05 | AC5 | v1 | not started |
| F8 | Shared link with a password, so the interviewer can open the demo | I open the link on my phone, enter the password, and run one sample case | AC1 | v1 | not started |
| F9 | Metrics sheet: before and after minutes per return, labelled as assumptions, ready for Puffy's real numbers | I open the sheet and see assumptions marked in a different colour | | later | not started |

## Later

- F9 above, the one-page rollout plan and the "what I'd do next" slide (policy change-control, then warranty intake). These belong in the interview material, not in the app.
