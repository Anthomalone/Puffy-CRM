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

## Round 3: FINDINGS(10), recorded as known limits (owner's decision, 2026-12-03)

The course stops after three rounds. The owner chose to record these as known limits rather than fix them now. None sends a message or pays money, and every refund still needs a named person's approval enforced by the database.

| # | Severity | Known limit |
|---|---|---|
| 1 | MAJOR | A data update landing between the steps of one click could pair an old reply or amount with a new data fingerprint; a demo reset between the run check and the save could put the approval in the new run. |
| 2 | MAJOR | If two orders of one household disagree about the earlier-return count, R4 can be passed. |
| 3 | MAJOR | A model draft can contain instructions that pass the word checks (for example a link or a request for a password). The approver reads every reply; links and passwords are not yet flagged. |
| 4 | MAJOR | If `data/receipts` or `data/extra` were replaced with a folder link pointing elsewhere, files from there could be served or read. |
| 5 | MAJOR | `scripts/check_receipt.py` (a diagnostic command) does not verify the image fingerprint, unlike the screen. |
| 6 | MAJOR | One bad case stops a whole `read_receipts.py` or `write_drafts.py` run; the old files stay on disk. |
| 7 | MINOR | A blank or mistyped purchase channel is treated as a retailer purchase (the case still goes to a person). |
| 8 | MINOR | Diagnostic commands print customer text; the audit keeps the original model draft. All data is synthetic. |
| 9 | MINOR | The batch report compares a queued refund's amount with the order on the queue row, not with the recomputed packet. |
| 10 | MINOR | The live draft script checks its spending cap only before each regular case, not before the five extra emails. |

Final verdict: FINDINGS(10), all recorded as known limits. 33 findings over three rounds: 22 fixed fully or in part, 4 dismissed with reasons, 10 recorded as known limits (some findings were split).
