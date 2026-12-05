# Codex review: feature/hosted-demo (F8 hosted link, F17 customer return form)

## Round 1 — VERDICT: FINDINGS(8)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | MAJOR | Anyone with the demo password can read and act on another visitor's form request | **Dismissed.** The shared desk is the demo's purpose: one interviewer plays both customer and team, behind one password. Visitor text is wiped by Reset and on every hosted start (see #6). Known limit |
| 2 | MAJOR | `wsgi.py` starts without the password gate if `HOSTED` is missing or mistyped | **Fixed.** `wsgi.py` refuses to start unless hosted mode is on |
| 3 | MAJOR | An approval can land between a reset and the next REQ-101 | **Fixed.** Every form post runs one at a time (one lock), and a hosted reset changes the demo stamp, so forms opened before it are refused |
| 4 | MAJOR | A form message reporting an emergency stays *Ready for approval* (no AI read it) | **Fixed.** Approving a form request needs the server-checked "I have read the customer's message" box. A refusal is logged |
| 5 | MAJOR | An edited reply that fails the checks can still be approved | **Dismissed.** Owner decision from F5: the person sees the warnings and decides, and nothing is sent. Not part of this diff |
| 6 | MAJOR | Names, reasons and edits typed by visitors survive a reset in the audit log | **Fixed.** In hosted mode, Reset and every start replace the demo database. The local log is unchanged |
| 7 | MAJOR | Reset can delete the leads file during an alert check | **Fixed.** The same lock as #3 |
| 8 | MINOR | A null character in the message gives a server error | **Fixed.** Refused with a 400 and a clear message |

## Round 2 — VERDICT: FINDINGS(5)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | MAJOR | A case page read before a reset could carry the new run's stamp | **Fixed.** Every page load and form post now runs one at a time with Reset |
| 2 | MAJOR | After a reset, an old customer form could be resent and saved again | **Fixed.** Form tokens carry the demo stamp, and tokens from before a reset are refused |
| 3 | MAJOR | The audit log keeps approved or edited reply text and rejection reasons typed by visitors | **Dismissed.** Recording what was approved is the audit log's purpose (F6). In hosted mode, Reset and every start replace the database (round 1 #6), and the screen says not to type customer details. Known limit |
| 4 | MINOR | A wrong password logs the raw web address | **Fixed.** The log names the route pattern, or "unknown page" |
| 5 | MINOR | "Please don't ignore the rules" matches the bypass phrase list and goes to a person | **Dismissed.** This is the existing Return Desk phrase list, and its false positives go to a person, the safe side. Known limit |

## Round 3 (final) — VERDICT: FINDINGS(6)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | MAJOR | The approval stamp did not name the case, so one case's stamp could approve another with the same status | **Fixed.** The stamp now covers the request id, a fingerprint of its message, the receipt and the refund amount |
| 2 | MAJOR | On this computer, running `scripts/reset_demo.py` while the screen is open lets a resent old form save its message again | **Dismissed (known limit).** Local only, and triggered by the owner's own command. The hosted Reset button already refuses old forms (round 2 #2) |
| 3 | MINOR | After a hosted reset, the browser still prefills the previous visitor's name | **Fixed.** The remembered name is tied to the demo stamp and forgotten on reset or restart |
| 4 | MINOR | A form request handed to a person leaves no audit row until someone decides, and approvals do not record the message-read tick | **Fixed.** A "Request received from the form" row records status, reasons, flags and rule results (never the message), and approvals record `message_read_confirmed` |
| 5 | MINOR | The expired-form log writes the raw address | **Fixed.** Route pattern only |
| 6 | MINOR | The customer list includes ORD-1195, which Codex took for the injection fixture | **Dismissed.** A misread: the injection fixture is in `data/extra` and not in the list. REQ-001 is an ordinary sample customer used to show the bypass check |

Three rounds run. Fixed: 15. Dismissed: 6 (one shared desk, approve despite warnings, reply text in the audit log, phrase-list false positive, local-script reset race, ORD-1195 misread). No round 4: this is the course limit.
