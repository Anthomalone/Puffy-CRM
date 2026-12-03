# Codex review: Puffy Return Desk (all work on main, `3d24e06..HEAD`)

The project has no GitHub remote yet, so the review covered everything after the first docs commit instead of a branch. Reviewer: Codex (`codex exec --profile ci --sandbox read-only`), with the course's correctness, security and agent checks.

## Round 1: FINDINGS(12)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | MAJOR | Edited reply could be approved without the warnings step, and on a case with no draft | Fixed: only the exact checked text can be approved; no-draft rule applies to edits |
| 2 | MAJOR | Model subject unchecked; promises without "$" passed | Fixed: subject written by code; amount and credit wording caught |
| 3 | MAJOR | Saved draft reused when only the next-step label matched | Fixed: reused only if its facts match today and it passes today's checks |
| 4 | MAJOR | A swapped receipt image kept the old reading | Fixed: each reading is tied to a fingerprint of its image |
| 5 | MAJOR | Text on a forged receipt could mislead the reader model | Dismissed: no refund is ever queued without a named person's approval (database trigger); the live injection receipt was caught. Known limit |
| 6 | MAJOR | Bad or negative return counts became 0; household counted per order | Fixed: bad counts go to a person; household checked again at queue time |
| 7 | MAJOR | Missing or bad order amount became a $0 refund | Fixed: no refund packet; the case goes to a person; the store refuses it too |
| 8 | MAJOR | Fallback reasons lost; no complaint path | Fixed: failure history kept. Dismissed: complaint handling is outside this version; every reply is approved by a person |
| 9 | MAJOR | One broken reading or image could crash the queue page | Fixed: the error stays on its case, which goes to a person |
| 10 | MAJOR | Anyone with a shared link could approve | Dismissed for now: the server listens on 127.0.0.1 only; the password is F8 |
| 11 | MINOR | Free text in the audit log may hold personal data | Partly fixed: hints on the name and reason fields; reply text kept because the audit must show what was approved |
| 12 | MINOR | An oddly encoded form token caused a server error | Fixed: safe comparison, refusal logged |

## Round 2: FINDINGS(11)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | MAJOR | Two simultaneous approvals could pass the household limit | Fixed: count and insert in one locked database step |
| 2 | MAJOR | "Full reimbursement automatically" passed; harmless "today" flagged | Partly fixed: more promise wording caught, harmless "today" allowed. Known limit: word patterns; a person reads every reply |
| 3 | MAJOR | Edited subject unchecked; approval not bound to the reviewed case state | Fixed |
| 4 | MAJOR | A failed writer left a ready case able to queue a refund | Dismissed: refund eligibility is decided by code, not by the reply; the fallback is fixed safe text and flagged; a named click is required |
| 5 | MAJOR | Stale data in the running server; approval across a demo reset | Fixed: data reloaded when files change; approval refused if the case or demo run changed |
| 6 | MAJOR | Attachment paths outside the receipt folders could be read | Fixed: one resolver for serving, fingerprinting and model input |
| 7 | MAJOR | Fingerprint taken after the model call | Fixed: fingerprint of the exact bytes sent |
| 8 | MAJOR | Blank fields could match; 0.85 rule on organisation and signature | Fixed blanks. Dismissed the organisation and signature part (no rule uses them; would bring back the REQ-016 problem); plan wording corrected |
| 9 | MINOR | Text confidence or unreadable image could break a page | Fixed |
| 10 | MINOR | Free text kept in the audit; script printed receipt values | Partly fixed: script prints field names only |
| 11 | MINOR | Saved model flag could outlive its email; phrase over-matching | Partly fixed: flag and draft tied to the exact email. Over-matching kept (only moves a case to a person) |

## Round 3: FINDINGS(10)

Decisions pending with the owner (see the session for the triage).
