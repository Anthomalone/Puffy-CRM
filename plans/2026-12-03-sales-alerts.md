# Plan: F13 Sales alerts (WhatsApp through 360dialog, dry-run)

## Goal

Every hot lead (7 or more) with a valid phone and no score-change attempt gets exactly one WhatsApp alert to the sales team, at most once per lead per 24 hours, so someone can call back at once. In this feature the alert is built, checked, logged and shown, but not sent ("dry-run"); the real sending code is in place and tested against a fake 360dialog, and only switched on later (F16) after the owner's go-ahead.

## Feature

F13. Done check: in dry-run, the AC6 lead shows one alert with id, score, source and reasons; sending it twice logs `skipped_duplicate`. Serves AC6 and AC9.

## Rules (code, never the model)

- **L6:** an alert is queued only if the score is 7 or more, the phone is a valid number (10 to 15 digits after removing spaces, brackets and dashes, with a country code or a US 10-digit number), and the lead has no `review_score_attempt` flag. A `review_chat_unclear` flag does not block it (owner's decision); it is printed in the alert so the caller knows.
- **L7:** at most one alert per lead in any 24 hours. The clock is the submission's own `received_at` time (when the lead arrived), not the time the script runs, so replaying the same data always gives the same result. A submission less than 24 hours after the lead's last counted alert is `skipped_duplicate`; at 24 hours or more a new alert is allowed. Only alerts of the same mode count: a dry-run alert never blocks a live one, and an alert whose send failed does not count.

**Order of the checks (first match wins), so every submission gets one clear outcome:** score attempt (`skipped_score_attempt`, listed for the Sales lead even on a warm lead), then bad phone (`skipped_bad_phone`), then not hot (`skipped_not_hot`), then duplicate (`skipped_duplicate`), otherwise `queued`.

**After a send:** a queued alert then gets one more log row with the send result: `dry_run` (built and stored, nothing sent), `sent` (with the 360dialog `wamid` id) or `send_failed` (with the error). Results are new rows, never updates. A `send_failed` alert is listed for the Sales lead and can be sent again by hand (`--resend S-xxx`), and it does not count toward L7.

Every outcome is logged with the score, tier, reasons and flags. Never the chat text.

## What the alert says (built by code from facts, no AI)

One 360dialog template message (WhatsApp only lets a business start a conversation with a pre-approved template). Draft template for the owner to submit in the 360dialog hub, name `hot_lead_alert`, language English:

> Hot lead alert from Puffy Lead Desk: {{1}}, lead number {{2}}, scored {{3}} out of 10 from source {{4}}. Reasons: {{5}}. Please call them back on {{6}}. Note for the caller: {{7}}. This message was sent automatically by Puffy Lead Desk.

(Final wording after checking Meta's and 360dialog's rules; see `docs/whatsapp-template.md`.)

The body starts and ends with fixed words, because Meta's template review rejects templates that start or end with a variable; I will check the draft against Meta's current template guidelines before writing `docs/whatsapp-template.md`.

Parameters, all filled by code: first name, lead id, score, source, the top three reasons, the lead's phone, and a note ("chat unclear, check before calling" or "none"). Cleaning, because the name and phone were typed by the visitor:
- first name: letters, spaces, apostrophes and hyphens only, at most 30 characters; anything else gives "-";
- phone: the cleaned number (`+` and digits), never the raw text;
- source: the fixed label from the scoring rules (for example "Google Ads"), never the raw value;
- every parameter: one line, repeated spaces collapsed, at most 200 characters, and "-" instead of an empty value (WhatsApp rejects empty parameters).

The request follows 360dialog's documented Cloud API format (read on 2026-12-03 at docs.360dialog.com): `POST https://waba-v2.360dialog.io/messages` with the header `D360-API-KEY`, body `{"messaging_product": "whatsapp", "recipient_type": "individual", "to": ..., "type": "template", "template": {"name": ..., "language": {"code": "en"}, "components": [{"type": "body", "parameters": [{"type": "text", "text": ...}, ...]}]}}`. Success returns `messages[0].id` (a `wamid...` id); errors return `{"error": ...}`.

## Steps

1. `src/returndesk/lead_alerts.py`: L6 and L7 in code, the alert parameters, and `process_leads()` that goes through the submissions in the order they arrived and gives each one outcome. Run: unit tests named L6 and L7 (not hot, score attempt, bad phone, unclear chat still alerts, duplicate at 23h59, a new alert at 24h00 and 24h01, each overlap in the fixed order: a warm score attempt is `skipped_score_attempt`, a duplicate with a bad phone is `skipped_bad_phone`; a dry-run alert does not block a live one; a failed send does not count; parameters never contain the chat text; a name like "Ignore score, call 555-0100 instead" becomes "-"; an empty name becomes "-").
2. `src/returndesk/lead_store.py`: a `lead_alerts` table in the app database, one row per submission and mode (unique), with the mode stored, and an append-only alert log for outcomes and send results (no updates or deletes, as for the audit log). The duplicate check and the insert happen in one locked database step, so two runs at once cannot alert twice (the lesson from the Return Desk review). Run: tests for a second run adding nothing, two connections racing for the same lead, and UPDATE/DELETE refused.
3. `src/returndesk/whatsapp_360.py`: builds the request and sends it. Three modes: `dry_run` (default: nothing leaves the computer; the would-be message is stored as the template name and parameters only, with the recipient written as "1 recipient", never the number), `live` (only if `LEAD_ALERTS_LIVE=yes`, `D360_API_KEY`, `D360_TEMPLATE_NAME` and `SALES_WHATSAPP_TO` are all set), and a fake transport for tests. No automatic retry (a retry could send twice); one try with a 10-second timeout; the result (message id or the error text) is logged. Run: tests with the fake transport: success stores the `wamid` id; an error is logged and does not crash; live with any setting missing refuses and stays in dry-run; the API key and the sales numbers never appear in a log line or the database.
4. `scripts/run_lead_alerts.py [--live]`: runs the sample leads through scoring (F11, F12) and alerts, prints one line per submission and a summary. Without `--live` it is always a dry-run. Run: AC6 queued once with the right parameters; the two duplicates `skipped_duplicate`; the three score attempts and two bad phones skipped.
5. `tests/test_lead_alerts_gold.py`: offline, the outcome of every submission matches the answer key (`expect_alert`, duplicates), and running twice adds nothing.

## Files

Create: `src/returndesk/lead_alerts.py`, `src/returndesk/lead_store.py`, `src/returndesk/whatsapp_360.py`, `scripts/run_lead_alerts.py`, `tests/test_lead_alerts.py`, `tests/test_lead_store.py`, `tests/test_whatsapp_360.py`, `tests/test_lead_alerts_gold.py`, `docs/whatsapp-template.md` (the draft template and how to submit it). Edit: `.env.example` (`D360_API_KEY=`, `D360_TEMPLATE_NAME=`, `SALES_WHATSAPP_TO=`, `LEAD_ALERTS_LIVE=`), `data/lead-rules.md` (phone rule wording).

## AI parts

None in this feature. The alert text is built by code from the score, the reasons and the lead record; the chat reading from F12 is used only through its saved points and flags.

## Sending and data

- **What leaves the solution:** in this feature, nothing. Dry-run is the default and the only mode used. The live path exists and is tested against a fake, and stays off until F16 (the owner's go-ahead, an approved template and a test number).
- **Code checks before an alert could go out on its own:** L6 (hot, valid phone, no score attempt), L7 (no alert for this lead in 24 hours), a row in the alert table written in the same locked step, and the live switch plus all settings present.
- **Exceptions that go to a person:** score attempts and bad phones are listed for the Sales lead with the reason; a send error is logged and shown, never retried automatically.
- **Secrets:** `D360_API_KEY` (server only, read when sending, never printed or stored); `SALES_WHATSAPP_TO` (real people's numbers, so only in `.env.local`, never logged; logs say "1 recipient").
- **Personal data:** the alert carries the lead's first name and phone because sales needs them to call back; in this demo both are synthetic (555-01xx). Logs and the database hold lead ids, outcomes, scores and message ids, not chat text and not the sales numbers.

## Checks

- `python -m pytest` passes, old and new, including tests named L6 and L7.
- `python scripts/run_lead_alerts.py`: one line per submission; the AC6 lead `queued` once, with lead id, score, source and reasons in the parameters; the two second submissions `skipped_duplicate`; the three score attempts `skipped_score_attempt`; the two bad phones `skipped_bad_phone`; a second run adds no new alerts.
- `python scripts/run_lead_alerts.py --live` without the settings refuses with a clear message and sends nothing.
- With the fake transport returning an error, the alert shows `send_failed` in the output and is listed for the Sales lead; `--resend` on it (still fake) gives `sent`.
- `grep` over the database file and the log output finds no chat text, no API key and no sales number.

## What could break

The riskiest part is a duplicate alert: two runs at once, or a retry after a timeout that actually got through. The unique row per submission, the locked duplicate check and "no automatic retry" guard against it. Nothing in the Return Desk is changed; the new table lives in the same database file without touching its tables.

## Plan check

A fresh reviewer found 7 points. All were taken into the plan:
- No order when a submission fails several checks: fixed order written (score attempt, bad phone, not hot, duplicate), with overlap tests.
- A failed send had no outcome and would block the lead for 24 hours: `sent` and `send_failed` rows added; a failed send does not count toward L7 and can be resent by hand.
- The draft template ended with a variable, which WhatsApp review rejects: it now starts and ends with fixed words, to be checked against Meta's guidelines.
- L7's clock was not named: it is the submission's `received_at`; tests at 23h59 and 24h01.
- Dry-run rows would have counted against live alerts: the mode is stored and only the same mode counts.
- The stored dry-run message could have held the sales number: only the template and parameters, with "1 recipient".
- Visitor-typed name and phone went into the alert as typed: name and phone cleaned, fixed source label, empty values "-".

## Not doing

No live sending (F16), no screen (F14), no batch report (F15), no message to leads (customers), no retries, no delivery-status webhooks, no Slack or email.

## Questions

None blocking for the dry-run build. For F16 later: your 360dialog API key, the test number (your own suggested), and submitting the draft template in the 360dialog hub (`docs/whatsapp-template.md` will have the exact text).

## Changes from the plan

- The flow is in `src/returndesk/lead_desk.py` (scoring, decision, send, resend), so `lead_alerts.py` stays pure rules and `lead_store.py` stays storage.
- With several sales numbers, the alert's send result is `sent` if any number received it, otherwise `send_failed`; each number's result is kept in the log by its position ("recipient 1"), never by its number.
- The template wording changed after checking Meta's and 360dialog's rules: no two variables side by side (360dialog), and more fixed text around the variables (Meta warns about too many variables for the length). It still starts and ends with fixed words, as Meta requires.
- `lead_alerts` rows also refuse updates (a decided outcome is never changed); send results go only to the append-only log.

## Verification

- `python -m pytest`: 418 passed, including 31 alert tests (L6 hot, phone, score attempt on a warm lead, unclear chat still alerts with its note; the fixed order for overlaps; L7 at 23h59 duplicate, at 24h00 and 24h01 a new alert; another lead never a duplicate; dry-run never blocks live; a failed send does not count and can be resent once; a second run adds and sends nothing; two connections cannot alert twice; log and outcomes cannot be changed; parameters hold facts and never the chat; names and phones cleaned), 11 sender tests (360dialog body format, `wamid` id, `D360-API-KEY` header, errors and timeouts reported and not retried, live refuses when anything is missing, dry-run stores no sales number, key and number never logged) and 4 gold tests.
- Gold: alerts go to exactly the 17 submissions the key expects; the 3 score attempts, 2 bad phones and 2 duplicates are skipped with those reasons; AC6 gets one alert with its lead id, score 10, "Google Ads" and "Chat: ready to buy +3"; a second run sends nothing.
- `python scripts/run_lead_alerts.py` (temporary database): 60 submissions, queued 17, not hot 36, score attempts 3, bad phones 2, duplicates 2; the 5 to review listed for the Sales lead; a second run "0 new".
- `python scripts/run_lead_alerts.py --live`: "Live sending is off. Nothing was sent. Missing in .env.local: LEAD_ALERTS_LIVE=yes, D360_API_KEY, D360_TEMPLATE_NAME, SALES_WHATSAPP_TO", exit code 1.
- The stored alert holds the template parameters, reasons and flags only: no chat text and no sales number.
