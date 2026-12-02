# Plan: F5 Approval screen

## Goal

A support agent opens a simple web screen, sees the list of return requests with their status, opens one, sees everything the system found (the customer's email, the order, the rule results, the receipt with what Claude read from it, the draft reply and the refund packet), and then approves, edits or rejects it. Approving a "ready" case marks the refund as ready for Finance and does nothing else; a second click never queues it twice.

## Feature

F5. Done check (from the feature list): I pick a sample case, click Approve, and the status changes to `refund_ready`; a second click does not queue a second refund. Serves AC1 and AC5.

## What the screen shows and does

**Queue page (`/`):** one row per sample request: request id, customer first name, product, status (words, plus a colour), review flags, and the decision so far (waiting, approved, rejected). A filter by status. The answer key is never shown.

**Case page (`/case/REQ-xxx`):**
- The customer's email, the order facts (product, order and delivery dates, direct or retailer, earlier returns, financed or not).
- "Why this status": the rule results (R8, R3, R4, R1 or R2, and the receipt checks R5, R6, R7), pass or fail, in plain words, with the earliest date if it is too early.
- The receipt image and the fields Claude read from it, each with its confidence, and the match score.
- The draft reply (not sent), with any review flags (bypass phrase, fallback used) shown at the top.
- The refund packet, only for `ready_for_approval` cases: the order amount, whether the order was financed (Finance reconciles with the lender), and the note that the policy does not say how refunds are paid, so Finance chooses. Bundled gifts are not modelled.
- Buttons: **Approve**, **Edit**, **Reject**. The approver types a name (no logins). Reject needs a reason.

**What Approve means (decided by code on the server, never by the form):**
- A `ready_for_approval` case: the reply is approved to send and the refund is marked `refund_ready` for Finance. Nothing is sent and no payment system is called.
- Any other status (needs information, not yet, needs a person): only the reply is approved to send. No refund is ever queued for these, whatever the form says.
- A person can edit the reply before approving, in two steps. **Edit** opens the text; **Check edit** runs the same draft checks and shows any warnings (amounts, timings, promises, denials) before anything is saved. Only then can the person click **Approve edited reply** (or go back and change it). Edit and Check save nothing and do not use up the case's one decision. The person decides (an agent has the authority, the model does not); the edited text is what is saved.
- Reject saves the reason and queues nothing.

**One decision per case:** the first click wins. A second Approve or Reject on the same case shows "already decided by <name> at <time>" and changes nothing. This is enforced by the database (one row per request), not only by the screen, so two quick clicks or two browser tabs cannot queue a refund twice.

**What is saved with each decision (a snapshot):** the approver name, time, action, reject reason, the status and next step the server computed, the rule and receipt results, the review flags, the original draft and the final (possibly edited) text, the model names used for reading and drafting, and a fingerprint (hash) of the data files the case was built from. The audit log page in F6 shows these; saving them now means the log still shows what the approver saw even if the drafts are regenerated later.

**Missing data never crashes the page:** an unknown order, a case with no receipt, or a request with no saved reading or draft shows "not available" in that panel, and the case can still be rejected (it cannot be approved without a draft).

## Steps

1. Add Flask to `requirements.txt` and write `src/returndesk/store.py`: a SQLite file (`data/app.sqlite`, already git-ignored) with a `decisions` table (one row per request, including the snapshot as JSON) and a `refund_queue` table that can only be filled together with an approved decision; `decide()` does it in one transaction. Run: unit tests show the first decision wins, a second is refused, a refund row cannot exist without an approved decision, and the snapshot is saved.
2. `src/returndesk/view.py`: gathers everything for one case from the saved data and the rules (no model call): email, order, rule results, receipt fields, status, draft, flags, refund packet, snapshot. Run: unit tests for one case of each status, plus the gaps: unknown order, no receipt, no saved reading, no saved draft.
3. `src/returndesk/web.py`, `templates/` and `static/style.css`: the queue page, the case page and the receipt image route. The image is served only by request id (`/receipt/REQ-020`), looked up from `requests.csv` inside the receipts folder, never from a path in the URL. All text is escaped. Run: Flask test-client tests that the queue lists 40 cases, a filter with no matches shows "no cases", each case page renders, an email containing `<script>` is shown as text, and an unknown id or a path trick gets a 404.
4. Approve and Reject: a name field (required, at most 60 characters), a CSRF token on every form (an expired or missing token gives a friendly "please reload" page, never a crash), and the server recomputing the status itself. Run: tests that approving a ready case gives `refund_ready` and exactly one refund row; a second click and a second tab add nothing; a forged form field claiming "ready" on a needs-info case queues no refund; an empty or too-long name and a Reject without a reason are refused; a bad token is refused; and after approving all 40 cases there is one refund row per approved ready case and none without a decision (the AC5 rule).
5. Edit in two steps: Edit, Check edit (warnings shown, nothing saved), then Approve edited reply. Run: tests that Check saves nothing and leaves the decision open, that an edit with "$100 refund tomorrow" shows the amount and timing warnings, and that the approved edit is saved with the original draft in the snapshot.
6. `scripts/reset_demo.py` (command line only, no button on the page) that clears the decisions so the demo can be run again, and `scripts/run_server.py`, which listens only on this computer (127.0.0.1, port 8000). Run the server and click through it in the browser pane at desktop and phone width: open REQ-020 (ready), approve it, click again; open REQ-009 (needs information), approve the reply; open REQ-001 (needs a person), reject with a reason.
7. Record the checks in this plan and add `APP_SECRET=` to `.env.example` (name only).

## Files

Create: `src/returndesk/store.py` (with the snapshot), `src/returndesk/view.py`, `src/returndesk/web.py`, `src/returndesk/templates/base.html`, `queue.html`, `case.html`, `src/returndesk/static/style.css`, `scripts/run_server.py`, `scripts/reset_demo.py`, `tests/test_store.py`, `tests/test_view.py`, `tests/test_web.py`. Edit: `requirements.txt`, `.env.example`. The F1 to F4 data files do not change.

## AI parts

None in this feature. The screen never calls a model: it reads the saved readings and drafts from F3 and F4, and every rule and status comes from code.

## Sending and data

- **What leaves the solution:** nothing. "Approve" records a decision in a local file; it sends no email and calls no payment system. The refund queue is a list of "ready for Finance" entries only.
- **Checks before a refund is marked ready:** the server recomputes the case status from the saved data, requires `ready_for_approval`, requires an approver name, and requires the case to have no earlier decision. All of it happens in one database transaction.
- **Exceptions that go to a person:** every case. The screen has no automatic path: nothing is approved without a click by a named person.
- **Secrets:** `APP_SECRET` (signs the session cookie for the CSRF token), read on the server from the environment, with a random value made at start-up when it is not set (fine for local use). No API key is used here.
- **Personal data:** the approver types a name; for the demo, use a nickname. All customer data is synthetic. Logs hold request id, action and status only, never email text, names or drafts. The saved decisions file holds the approver name, the reject reason and the final reply text.

## Checks

- `python -m pytest` passes everything, old and new.
- `python scripts/run_server.py`, then in the browser pane: the queue shows 40 rows, with statuses matching what F4 printed.
- Open REQ-020, type a name, click Approve: the page shows `refund_ready` and the refund packet with the order amount; click Approve again: it says "already decided" and the refund queue still has one entry for it.
- Open REQ-009 (needs information), click Approve: the reply is approved, the page shows no refund and no `refund_ready`.
- Open REQ-001 (needs a person), click Reject without a reason: refused; with a reason: saved.
- Edit a draft, add "$100 refund tomorrow", click Check edit: the page warns about the amount and the timing and nothing is saved yet; Approve edited reply then saves the edit, with the original draft kept in the snapshot.
- Open a case and stop the server, restart it, then submit the open form: a friendly "please reload" page appears.
- The page looks right and usable at phone width (about 390 px) and on desktop.

## What could break

The riskiest part is double clicks and two tabs queuing a refund twice, or the screen trusting a value from the form. That is why the database allows one decision per request and the server recomputes the status. It does not touch the earlier data, rules, readings or drafts.

## Plan check

A fresh reviewer found 6 points. All were fixed:
- The "Reset demo" button could wipe decisions and let a refund be queued twice: dropped; reset is a command-line script only.
- Edit warnings came too late: Edit is now two steps (Check edit shows warnings and saves nothing, then Approve edited reply).
- Decisions saved too little for the audit log: each decision now saves a snapshot (status, rule results, original and final draft, models, data fingerprint).
- Receipt route and server exposure: images are served by request id only, and the server listens on 127.0.0.1.
- Missing-data cases: added "not available" panels and tests for unknown order, no receipt, no reading, no draft, empty filter, bad name, expired form.
- Step 4 was too big: split into Approve/Reject (step 4) and Edit (step 5).

## Not doing

No logins or accounts (the shared password comes in F8), no audit log page (F6), no batch run (F7), no sending of emails, no payment call, no overrides (a person cannot turn a "needs a person" case into a refund here), no refund amount calculation beyond the order amount, no dark mode, no settings page, no analytics, no live model calls from the screen.

## Questions

Three choices to confirm, because they shape the demo:
1. Approve on a case that is not ready approves only the reply (no refund), as described above.
2. The approver types a name instead of logging in (no accounts in this version).
3. An edited reply is allowed even if it fails the draft checks: the screen warns first, then the person decides.
Resetting the demo is a command I run (`scripts/reset_demo.py`), not a button, so a visitor cannot wipe the decisions.

## Changes from the plan

- Steps 3 to 5 (pages, Approve/Reject, Edit) were built in one file (`web.py`) and committed together, with their tests, instead of three commits.
- A receipt that is attached but has not been read now gives `needs_human` (`R7_reader_failed`) instead of asking the customer for it again (`pipeline.assess`).
- Added `templates/message.html` (the "please reload" and "not found" pages) and `.claude/launch.json` (starts the screen in the browser pane).
- Phone width: the queue hides the customer and product columns and keeps request, status and decision, after the first look showed the decision column cut off.

## Verification

- `python -m pytest`: 188 passed, including 10 store tests (one decision per case, refund only with an approved ready decision, enforced by a database trigger), 14 view tests (each status and the missing-data cases) and 19 screen tests (escaping, image route, double click, forged form field, bad token, name and reason rules, no-draft case, two-step edit, and approving all 40 gives exactly 10 refund rows).
- In the browser pane (desktop): the queue shows 40 cases (10 ready, 5 not yet, 7 needs information, 18 needs a person). REQ-020: approved, the page shows "refund_ready for Finance", the refund packet ($3,349, financed) and no more buttons. REQ-009: approved, "Reply approved to send. No refund queued". REQ-011: an edit adding "Your $100 refund arrives tomorrow" showed "mentions an amount of money" and "promises a time or a day" before anything was saved.
- At phone width (375 px): the queue and the REQ-001 case page are readable; REQ-001 was rejected with a reason.
- Server log: no errors. The demo decisions were then cleared with `scripts/reset_demo.py`.
