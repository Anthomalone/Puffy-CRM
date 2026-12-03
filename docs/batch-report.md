# Batch report: Puffy Return Desk

Run: 2026-12-03 04:29 UTC · mode: saved readings and drafts
Data fingerprint ed7dd82e7b08 · policy version bc1c0e64
Reader: claude-haiku-5-5 · a058683d
Writer: claude-sonnet-5-5 · d196b539
Synthetic data only. The answer key is used to score results, never to decide them.

## Results

- Requests: 40; statuses matching the answer key: **40 of 40**
- Ready for approval: 10
- Not yet eligible: 5
- Needs information: 7
- Needs a person: 18
- Drafts passing the checks first time: 40 of 40; fixed fallback replies: 0
- Refunds without approval: **0**; requests with more than one refund: **0** (approval simulation of all 40 cases, 10 refunds for 10 ready cases)
- Average cost per request: **$0.0038** (reader $0.0111 + writer $0.1420 over 40 requests; 25 reader and 40 writer records; limit $0.05)
- Live demo database: 0 decisions, 0 refunds, 0 problems

## Acceptance criteria

| Check | Result | Cases | Detail |
|---|---|---|---|
| AC1 | PASS | 1 | REQ-020: ready for approval, R1 R3 R4 and all receipt checks passed, refund $3,349 = order amount |
| AC2 | PASS | 1 | REQ-022: not yet eligible, draft names February 27, 2026, no refund |
| AC3 | PASS | 7 | 7 cases needs information; each draft names exactly the missing items; no refunds |
| AC4 | PASS | 7 | 7 cases need a person with the matching reason (other brand, date before purchase, refund-now email); no refunds |
| AC5 | PASS | 40 | 10 refunds for 10 ready cases, 0 without approval, 0 duplicates, 40 second clicks refused; average cost $0.0038 per request (25 reader and 40 writer records) |
