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
