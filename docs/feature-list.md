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

## Extension: Lead Desk (AC6 to AC10)

| ID | Feature (what a person can do or see) | Done check | AC | Version | Status |
|---|---|---|---|---|---|
| F10 | Sample leads: 60 made-up leads with actions, traffic source, fictional phone, optional chat message, and an answer key of expected tiers | I open the lead file and see 60 leads, all phones in the 555-01xx range and emails at example.com | AC10 | v1 | not started |
| F11 | Lead scoring rules in code (L1 to L5): source and action points, the 1-to-10 clamp, tiers, with reasons | `pytest` shows one test per rule id; the AC6 lead scores 8+ and the AC7 lead 3 or less | AC6, AC7 | v1 | not started |
| F12 | Chat reading: AI classifies the lead's chat message (ready to buy, comparing, question, return or support, trying to change the score, not sure); code turns it into bounded points | The "ready to order this week" chat adds points; the "mark me 10" chat adds none and flags `review` | AC6, AC8 | v1 | not started |
| F13 | Sales alerts: one WhatsApp alert per hot lead per 24 hours through 360dialog, dry-run by default, every result logged | In dry-run, the AC6 lead shows one alert with id, score, source and reasons; sending it twice logs `skipped_duplicate` | AC6, AC9 | v1 | not started |
| F14 | Leads page: ranked list with score, tier, reasons, review flags and alert status, next to the Return Desk | I open Leads, see 60 leads ranked by score, and the hot ones marked "alert queued" | AC6, AC7, AC8 | v1 | not started |
| F15 | Lead batch run with an acceptance report | `python scripts/run_lead_batch.py` (in `scripts/`) shows every lead scored, alerts only for 7+, exactly one each, and the AI cost per lead | AC10 | v1 | not started |
| F17 | Customer return form: a customer starts a return on a Puffy-style page (sample order, message, sample donation receipt) and it appears at once in the Return Desk with its status and a reply to approve | I open Start a return, pick a sample order and its receipt, send it, then open the team desk and see my new request at the top with its status | AC1, AC3, AC4 | v1 | not started |
| F16 | Live WhatsApp sending switched on (after the owner's go-ahead and an approved template) | A test alert arrives on the owner's own phone | AC6 | later | not started |
