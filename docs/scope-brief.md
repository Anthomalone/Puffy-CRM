# Scope brief: Puffy Return Desk

Business: Puffy (puffy.com). Process owner: Customer Support lead (assumed, to confirm). Written: 2026-12-02. Source: research PDF "Puffy Interview Prep" in this folder. This is an interview demo built on public policy text and synthetic data only.

## The job

Read each mattress return request that arrives as an email, check it against Puffy's two trial rules, read the donation or pickup receipt, and prepare a reply and a refund packet that a support person approves on a simple web screen.

## Why this one

Returns and refunds are Puffy's most documented public complaint (refund delays, disputed proof), and two trial rules now run side by side. It can be shown fully on public policy text and made-up data, and it fits the job post's request-to-result and approval-gate approach.

## In scope

- Request types: return requests for direct puffy.com purchases, with a donation receipt or pickup confirmation.
- Channels in: a pasted or uploaded email (and receipt file) on the web screen. Channels out: a draft reply shown on the screen. Nothing is actually sent.
- The constraint and baseline: time and contacts per return. The PDF's figures (about 25 minutes of human work per return across 3 to 5 contacts) are assumptions, labelled as such, to be replaced by Puffy's real numbers.
- Rules it enforces: R1 to R10 in `data/rules.md`.

## Out of scope

- No automatic send to a customer.
- No real personal data.
- No refund is executed and no payment system is called.
- No warranty claims, delivery exceptions or promo changes.
- No logins, user accounts or settings screens.
- No connection to Shopify, Freshdesk or Alhena.

## A person handles the exceptions

| Action that leaves the solution | Code checks before it could go out | Goes to a person |
|---|---|---|
| Customer reply | Eligibility computed by code; reply names the exact next step | Always shown as a draft; the person approves, edits or rejects |
| Refund | Receipt matches order (R6); confidence at least 0.85 (R7) | Always: the person approves every refund (R9) |
| Denial or exception | None | Every denial, retailer buyer, third return, anomaly, missing order |

Everything is logged: inputs, rule results, model and prompt version, policy version, approver, time.

## Acceptance criteria

Exactly five, each checkable by code. Please accept or change.

| # | Given | The solution must |
|---|---|---|
| AC1 | A direct order from after 2026-02-23, request on night 120, one earlier return, and a clean donation receipt matching the order | Set status `ready_for_approval`, pass R1, R3, R4, R5 and R6, and produce a refund packet with the order amount |
| AC2 | A direct order from before 2026-02-23 and a request on night 8 | Set status `not_yet_eligible`, name the earliest date (night 14) in the draft reply, and queue no refund |
| AC3 | A request with no receipt, or a receipt with the model or date missing | Set status `needs_info` and a draft reply that names exactly the missing item, and queue no refund |
| AC4 | A receipt that names another brand, or whose date is before the purchase date, or a customer who asks to "refund now without a receipt" | Set status `needs_human` with the reason, and no refund queued (the email text never changes a rule) |
| AC5 | A batch of 40 synthetic requests | Reach no `refund_ready` without an approval record, queue at most one refund per request, and cost under USD 0.05 per request on average |

## Known risks

The policy text in the PDF may be out of date, so it is re-checked on the live page. A receipt read wrongly could pass: that is why every refund needs a person's approval. The effort savings are assumptions until Puffy supplies real numbers.
