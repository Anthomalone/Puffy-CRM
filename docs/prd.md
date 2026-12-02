# PRD: Puffy Return Desk

For: Puffy (puffy.com), interview demo. Written: 2026-12-02. Source: `docs/scope-brief.md`, built from the research PDF in this folder. Public policy text and synthetic data only.

## The client

Puffy is a US direct-to-consumer mattress brand selling mainly on puffy.com, with an AI Operations team in Dubai and customer support in North Hollywood. Support volumes and tooling are not public.

## The problem

Returns and refunds are Puffy's most documented public complaint: refunds stalled after pickup, and disputed donation paperwork. Since Feb 23, 2026 two trial rules run side by side (365 nights for newer orders, 101 nights for older ones), plus a two-returns-per-household cap, so every return needs a rule check and a proof check. The process this solution works inside is: return request, eligibility, proof, refund. The effort figures in the PDF (about 25 human minutes across 3 to 5 contacts per return) are assumptions until Puffy gives real numbers.

## The job

Read each return request, check it against the trial rules in code, read the donation or pickup receipt with Claude, and prepare a draft reply and refund packet that a support person approves on a simple web screen.

## Who uses it

- Support agent: reviews each prepared case and approves, edits or rejects the reply and the refund packet. Handles every exception.
- Interviewer / demo viewer: opens the shared link and runs the sample cases.

## Acceptance criteria

1. AC1: Given a direct order from after 2026-02-23, request on night 120, one earlier return, and a clean donation receipt matching the order, the solution must set status `ready_for_approval`, pass R1, R3, R4, R5 and R6, and produce a refund packet with the order amount.
2. AC2: Given a direct order from before 2026-02-23 and a request on night 8, the solution must set status `not_yet_eligible`, name the earliest date (night 14) in the draft reply, and queue no refund.
3. AC3: Given a request with no receipt, or a receipt with the model or date missing, the solution must set status `needs_info` and a draft reply that names exactly the missing item, and queue no refund.
4. AC4: Given a receipt that names another brand, or whose date is before the purchase date, or a customer who asks to "refund now without a receipt", the solution must set status `needs_human` with the reason, and no refund queued (the email text never changes a rule).
5. AC5: Given a batch of 40 synthetic requests, the solution must reach no `refund_ready` without an approval record, queue at most one refund per request, and cost under USD 0.05 per request on average.

## Channels

In: a pasted email plus an uploaded receipt on the web screen. Out: a draft reply shown on the screen. Nothing is sent.

## Rules

- R1: 365-night trial for orders from 2026-02-23, request from night 30 to 365
- R2: 101-night trial for earlier orders, request from night 14 to 101
- R3: direct puffy.com purchases only; retailer buyers go to the retailer
- R4: lifetime maximum of two returns per household
- R5: donation receipt required for an opened mattress
- R6: receipt must match the order (name, address, model, size, date)
- R7: confidence below 0.85 or any anomaly goes to a person
- R8: missing order date or unknown order goes to a person
- R9: never deny and never release a refund; a person approves
- R10: at most one refund queued per request

## Sending and hand-over

| Action that leaves the solution | Code checks before it goes out on its own | Exceptions that go to a person, and who | What is logged |
|---|---|---|---|
| Customer reply | Eligibility by code; reply names the exact next step | Always a draft; support agent approves, edits or rejects | Inputs, rule results, model and prompt version, policy version, approver, time |
| Refund | R6 match; confidence at least 0.85 | Always the support agent (R9) | Same, plus the idempotency key |
| Denial or exception | None | Every denial, retailer buyer, third return, anomaly, missing order: support agent | Same, plus the reason |

## Constraints

Web screen reachable by a shared link, password-protected, with a small API spending limit. Python. The Anthropic key stays on the server. Built in about four working days. The interviewer is a Product Manager audience for the AI workflow role, so the product reasoning (scope, approval rules, metrics, rollout) matters as much as the code.

## Not in this version

- No automatic send to a customer.
- No real personal data.
- No refund is executed and no payment system is called.
- No warranty claims, delivery exceptions or promo changes.
- No logins, user accounts or settings screens.
- No connection to Shopify, Freshdesk or Alhena.

## Data

Synthetic only: about 200 orders, 40 return requests, 25 receipts (some bad; 15 requests have none on purpose). Product names and prices come from the public catalogue. The audit log is SQLite. Never stored or logged: real customer names, addresses, emails or payment details.

## Open questions

- Is the policy text in the PDF still current on the live puffy.com page (re-check and record the date)?
- Who approves in practice at Puffy: Support lead, Finance, or both?
- What refund amount rules apply to bundled gifts and financed (Affirm) orders? The demo only flags financing.
- What are Puffy's real return volumes and minutes per return? The demo's metrics sheet accepts their numbers.
