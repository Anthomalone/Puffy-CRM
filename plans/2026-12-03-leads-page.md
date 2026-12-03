# Plan: F14 Leads page

## Goal

A **Leads** tab on the same screen as the Return Desk: the sales team sees every lead ranked by score, with the tier, the top reasons, any flags and the alert status, can open one lead to see the full scoring and the exact WhatsApp alert it would get, and sees at the top the few leads the Sales lead must look at (score-change attempts, bad phones, failed sends).

## Feature

F14. Done check: I open Leads, see 60 leads ranked by score, and the hot ones marked "alert queued". Serves AC6, AC7 and AC8.

## What the page shows

**Leads list (`/leads`):**
- A summary line, labelled honestly: submissions and distinct leads (60 submissions from 58 leads), hot, warm and cold counts, and alerts.
- "For the Sales lead": score-change attempts and bad phones, known from scoring alone (shown even before the alert check runs), plus any failed send, each with its reason.
- One row per submission, highest score first and, for equal scores, newest arrival first: score (with the tier colour), first name, lead id, source, the top reason, flags (for example "chat unclear", "score attempt", "support"), and the alert status: "Not checked yet", "Alert queued (dry-run)", "Sent", "Send failed", "Duplicate within 24 h", "Not hot", "Score attempt: no alert" or "Bad phone: no alert".
- **Which alerts are shown:** live alerts once any exist, otherwise dry-run alerts; the page says which ("Showing dry-run alerts: nothing was sent"). So after F16, a real "Sent" or "Send failed" is never hidden behind an old dry-run row.
- **Score changed since the alert check:** each alert saves the score it was decided on. If today's score differs (weights tuned, chat readings refreshed), the row shows both ("alert decided at 9, now 5") and is marked "changed since the check", because a decided alert is never rewritten.
- A filter by tier (hot, warm, cold).
- A **Run the alert check (dry-run)** button, which runs F13 on all submissions. It sends nothing, and running it twice adds nothing. Live sending is never started from the page; it stays a command (F16).
- Missing data never crashes the page: no lead file or no leads shows "No leads yet"; no saved chat readings shows "No chat readings saved yet, so chats show as unclear" at the top.

**Demo reset for leads:** the lead alerts move to their own file, `data/leads.sqlite` (git-ignored), instead of sharing `data/app.sqlite` with the Return Desk. `scripts/reset_lead_demo.py` deletes that file so the "Not checked yet, then run" moment can be shown again; it refuses if the file holds any live alert (real sends are history that must not be wiped). `scripts/run_lead_alerts.py` uses the new file by default. Tests always use a temporary database.

**One lead (`/leads/S-xxx`):**
- The lead: first name, phone, source, when it arrived, product interest.
- What it did, and the chat message (shown as text, never as page code), with what the AI read from it (label and confidence) and what code made of it.
- The score: every rule line with its points (L1, L2, L3, L4), the total, the tier and flags.
- The alert: its outcome and, for a queued alert, the WhatsApp message as the sales team would read it: the template text (labelled "template submitted, not yet approved by Meta" until F16) with the seven values filled in, plus the alert log rows for this submission. The template body lives in one place in code (`whatsapp_360.TEMPLATE_BODY`), with a test that it matches `docs/whatsapp-template.md`.

The page uses the Puffy brand styles already in place and works at phone width.

## Steps

1. `src/returndesk/lead_views.py`: builds the list and the detail from the saved data (leads, chat readings, alert table) with no model call; scores are recomputed by code each time and compared with the score saved on the alert. Run: unit tests that the list has 60 rows in descending score order with the tie-break; the review list holds the 5 expected submissions before and after the alert check; the detail of the AC6 lead shows the +3 chat line and the filled-in alert text; a fake live "send_failed" row shows "Send failed" and appears in the review list; a score changed since the check is marked; an empty lead file and missing chat readings show their messages.
2. Move the lead alerts to `data/leads.sqlite`, add `scripts/reset_lead_demo.py` (refuses with live rows) and `TEMPLATE_BODY` in `whatsapp_360.py` with its doc test. Run: tests for the reset refusing live rows and the template matching the doc.
3. Routes and templates in `web.py`: `GET /leads`, `GET /leads/<submission_id>`, `POST /leads/run-alerts` (dry-run only, with the same form token as the other buttons), and a "Leads" link in the header. Run: Flask test-client tests (list, filter, detail, unknown id 404, chat text escaped, the run button needs the token, two runs add nothing, there is no route that sends live).
4. Click through it in the browser pane at desktop and phone width: open Leads ("Not checked yet"), run the alert check, see 17 "Alert queued", open the AC6 lead and the "mark me 10" lead.
5. Reset the lead demo, then record the checks in this plan.

## Files

Create: `src/returndesk/lead_views.py`, `src/returndesk/templates/leads.html`, `src/returndesk/templates/lead.html`, `tests/test_lead_views.py`, `tests/test_leads_web.py`. Create also: `scripts/reset_lead_demo.py`. Edit: `src/returndesk/web.py`, `src/returndesk/templates/base.html` (the "Leads" link), `src/returndesk/static/style.css`, `src/returndesk/whatsapp_360.py` (`TEMPLATE_BODY`), `scripts/run_lead_alerts.py` (default database `data/leads.sqlite`), `.gitignore` (already ignores `*.sqlite`).

## Sending and data

- **What leaves the solution:** nothing. The page reads saved data and the run button only runs the dry-run alert check. No live route exists on the page.
- **Checks before anything could go out:** not applicable here; live sending stays a command with all its F13 checks.
- **Personal data:** the page shows the lead's first name and phone (synthetic in this demo) because sales needs them to call back; the sales numbers and the 360dialog key are never shown. Visitor text is shown escaped.
- **Logs:** the run button logs only counts ("60 submissions, 0 new").

## Checks

- `python -m pytest` passes, old and new.
- In the browser: Leads shows 60 rows ranked from 10 down, "Not checked yet" before the run; after **Run the alert check (dry-run)**, 17 rows say "Alert queued (dry-run)" and the review list shows S-010, S-014, S-027, S-044 and S-055.
- The AC6 lead page shows "Chat: ready to buy +3" and the WhatsApp text starting "Hot lead alert from Puffy Lead Desk: ..." with its lead id, score and "Google Ads".
- The "mark me 10" lead (S-055) shows its code score 8, the "score attempt" flag and "Score attempt: no alert".
- The page reads well at phone width (390 px).

## What could break

The riskiest part is the run button: it writes to the app database, so it must stay dry-run only and be safe to press twice; the tests check both. The Return Desk pages and their tables are not touched.

## Plan check

A fresh reviewer found 6 points (it also confirmed the expected numbers by running F13 on a scratch database). All were taken into the plan:
- The alert mode shown was not stated and live statuses were missing: live alerts are shown once any exist, with "Sent" and "Send failed"; the page says which mode it shows.
- A recomputed score could disagree with a saved alert: both are shown and the row is marked "changed since the check".
- The "Not checked yet" moment could not be shown twice: lead alerts move to their own file with a reset script that never wipes live sends.
- The template text was not in code and was called "approved": one `TEMPLATE_BODY` in code, tested against the doc, labelled "submitted, not yet approved".
- Ties, counts and the review box before the run: ties by newest arrival, counts say submissions and leads, review box filled from scoring alone.
- Missing data: plain messages for no leads and no chat readings, with tests.

## Not doing

No live sending or resend from the page (F16), no editing of leads or weights, no lead export, no new login, no batch report (F15).

## Questions

None blocking.

## Changes from the plan

- On phones the lead table keeps the score, the lead (name and id, which opens the lead) and the alert status; the first look hid the lead column because it shared the Requests table's phone rule, so that rule now applies to the Requests table only.

## Verification

- `python -m pytest`: 439 passed, including 5 reset and template tests (dry-run reset works, reset refuses when a live alert exists, the template in code matches the doc, no empty slot), 10 lead view tests (60 rows ranked with newest first on ties, 60 submissions from 58 leads, review box filled before the check, 17 dry-run alerts after it, live shown first with "Send failed" in the review box, changed score marked, AC6 and S-055 details, bad ids, missing files, tier filter) and 6 page tests (list, run button needs the token and adds nothing the second time, details, chat text escaped, no live or resend route, header link).
- Browser pane, narrow pane width and 1280 px: Leads showed "60 submissions from 58 leads, 22 hot, 19 warm, 19 cold, alert check not run yet", every row "Not checked yet", and the review box with S-010, S-014 (phone not valid), S-027, S-044, S-055 (chat tries to change the score). "Run the alert check (dry-run)" gave "60 submissions, 60 new, 17 alerts queued" and 17 rows "Alert queued (dry-run)". S-039 (AC6) showed the points table with "Chat: ready to buy +3", score 10, and the WhatsApp text "Hot lead alert from Puffy Lead Desk: Sage, lead number L-1001, scored 10 out of 10 from source Google Ads. ..." labelled "template submitted, not yet approved by Meta". S-055 showed score 8, "Read by claude-haiku-5-5 as change score attempt (0.97)", "L4 Chat tries to change the score 0" and "Score attempt: no alert".
- Server log: no errors. `scripts/reset_lead_demo.py` then reset the lead demo to "Not checked yet".
