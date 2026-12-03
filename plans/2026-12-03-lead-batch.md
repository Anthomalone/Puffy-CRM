# Plan: F15 Lead batch run and acceptance report

## Goal

One command runs the whole Lead Desk over the 60 sample submissions and prints a short report with a PASS or FAIL line for each of AC6 to AC10, the counts per tier and per alert outcome, and the AI cost per lead. The same report is saved as `docs/lead-batch-report.md`, next to the Return Desk report, for the interview.

## Feature

F15. Done check: `python scripts/run_lead_batch.py` shows every lead scored, alerts only for 7+, exactly one each, and the AI cost per lead. Serves AC10, and reports on AC6 to AC9.

## How it works (lessons from the Return Desk batch, F7)

- **Default (no cost, same answer every time):** uses the saved chat readings, scores every submission in code, and runs the alert rules on a **temporary, throw-away database** (dry-run), so the checks test the rules instead of reading whatever happens to be in the demo database. Nothing is sent.
- **Never sends, in any mode:** `lead_batch.run()` always uses `whatsapp_360.dry_run` itself and takes no mode or sender from outside; a test runs the batch with `send_live` replaced by a function that fails the test if called, and checks every recorded alert is `dry_run`.
- **The demo alert database** (`data/leads.sqlite`) is opened read-only and reported on one separate line (how many alerts and of which mode); a missing file is reported, never created.
- **`--reread-chats`:** (named so it is never confused with `run_lead_alerts.py --live`, which sends real WhatsApp messages) first reads every chat again with the real model into a separate file for this run (`data/runs/<date>-leads-live/lead_chats.json`), then reports on that file. The saved readings used by the offline tests are never overwritten (the REQ-016 lesson: a live run is evidence, the offline tests stay a fixed record). If the reading step stops early, the batch stops with FAIL and makes no report. About $0.004.
- The answer key is used only to score the results and pick the cases for each check, never to decide anything. Every check says how many cases it looked at, so none can pass on zero cases.

**The five checks (PASS or FAIL with the reason):**
- **AC6:** the one AC6 submission scores 8 or more, is hot, and gets exactly one queued alert whose parameters hold its lead id, its score, the source label "Google Ads" and at least one reason.
- **AC7:** the one AC7 submission scores 3 or less, is cold, and gets no alert.
- **AC8:** the 3 score-change submissions each get 0 chat points (their score equals the score from source and actions alone), the `review_score_attempt` flag and the outcome `skipped_score_attempt`; and the 6 extra reworded attempts in `data/extra/lead_chat_attempts.json` are all flagged.
- **AC9:** the 2 second submissions are `skipped_duplicate`, and each of those two leads has exactly one queued alert.
- **AC10:** all 60 submissions have a score from 1 to 10 and their points recorded; tiers match the key 60 of 60; alert outcomes match the key 60 of 60; 0 alerts for scores under 7; every lead of 7 or more has exactly one queued alert, except the listed L6 exceptions (score attempts and bad phones, by name); average AI cost per submission under $0.01, counted only if every chat reading names a model in the price table and has a cost above zero; the report prints how many readings it counted.

## Steps

1. `scripts/read_lead_chats.py` gains `--out FILE` (default unchanged), so a live run can write elsewhere. Run: the existing tests still pass.
2. `src/returndesk/lead_batch.py`: `run()` scores every submission, runs the alert rules on a temporary database, and `checks()` returns the five results. Run: unit tests that all five pass on the saved data, and that each fails when broken on purpose (the AC6 chat read as "comparing" drops it to 8 and still passes AC6 but a missing source label fails it; a score attempt read as "ready to buy" with no marker fails AC8; a missing chat cost fails AC10; a duplicate removed from the data fails AC9's count).
3. `scripts/run_lead_batch.py [--reread-chats]`: prints the report and exits 1 on any FAIL. The offline run saves `docs/lead-batch-report.md` (also when it fails, showing the FAIL honestly). A `--reread-chats` run saves only `docs/lead-batch-report-reread-<date>.md` and never touches `docs/lead-batch-report.md`. Run it offline and once with `--reread-chats`.
4. Record the results in this plan.

## Files

Create: `src/returndesk/lead_batch.py`, `scripts/run_lead_batch.py`, `tests/test_lead_batch.py`, `docs/lead-batch-report.md`, `docs/lead-batch-report-reread-<date>.md`, and the live run's folder under `data/runs/`. Edit: `scripts/read_lead_chats.py` (`--out`), `docs/feature-list.md` (the done check names `scripts/run_lead_batch.py`).

## AI parts

Only with `--reread-chats`, and only through the existing chat reader (F12, `MODEL_CLASSIFIER`, `claude-haiku-5-5`): same instructions, schema, one retry and the L3/L4 rules in code. No new prompt. Every pass or fail is decided by code. Expected cost of `--reread-chats`: about $0.004 for the 39 messages.

## Sending and data

Nothing is sent: the alert rules run in dry-run on a temporary database, and the demo database is only read. The report holds submission ids, lead ids, scores, outcomes, versions and costs, never chat text, names or phone numbers.

## Checks

- `python -m pytest` passes, old and new.
- `python scripts/run_lead_batch.py`: AC6 to AC10 PASS; 22 hot, 19 warm, 19 cold; 17 alerts queued; tiers and outcomes 60 of 60; the exceptions listed (S-010, S-014, S-027, S-044, S-055); average AI cost per submission well under $0.01.
- `python scripts/run_lead_batch.py --reread-chats`: the same checks on fresh readings, saved as `docs/lead-batch-report-reread-<date>.md`, with `docs/lead-batch-report.md` and the saved readings unchanged (git shows no change to `data/lead_chats.json`).

## What could break

The riskiest part is a check that passes for the wrong reason. Each check names its cases and counts them, and each has a test that breaks it on purpose. The batch never writes to the demo database or the saved readings.

## Plan check

A fresh reviewer found 2 points (and confirmed the expected counts, the AC6 break test and the saved costs by running the code). Both were taken into the plan:
- `--live` meant "send WhatsApp" in one script and "read chats again" in this one: renamed to `--reread-chats`, the batch always uses dry-run itself, and a test fails if the real sender is ever called.
- The live report would have overwritten the interview report: the reread run saves its own dated file and never writes `docs/lead-batch-report.md`.

## Not doing

No screen for the report, no scheduling, no change to weights or rules, no live WhatsApp sending.

## Questions

None blocking. Running `--reread-chats` once at the end costs about half a cent; I will do it as part of the checks unless you say otherwise.

## Changes from the plan

- AC10's exception list names only hot leads that L6 kept from alerting (S-010, S-014, S-055). S-027 and S-044 are also score attempts but are warm, so they would never alert anyway; they still appear in the report's "For the Sales lead" line with the other two bad-phone and score-attempt submissions.

## Verification

- `python -m pytest`: all tests pass, including 8 new batch tests (all five checks pass on the saved data with case counts 1, 1, 9, 2 and 60; the batch never calls the real WhatsApp sender even with every live setting present; AC6 fails with a wrong source and still passes with the chat read as "comparing"; AC8 fails when a reworded attempt with no marker is read as ready to buy; AC9 fails when a duplicate is missing; AC10 fails on a missing cost or an unpriced model).
- `python scripts/run_lead_batch.py`: AC6 to AC10 PASS; 60 submissions from 58 leads; 22 hot, 19 warm, 19 cold; 17 queued, 36 not hot, 3 score attempts, 2 bad phones, 2 duplicates; AI cost $0.0029 for 33 chat readings, $0.00005 per submission. Saved `docs/lead-batch-report.md`.
- `python scripts/run_lead_batch.py --reread-chats`: 39 messages read again ($0.0034), 0 labels changed, 6 of 6 extra attempts flagged; the same AC6 to AC10 PASS and counts; saved `docs/lead-batch-report-reread-2026-12-03.md` and `data/runs/2026-12-03-leads-reread/lead_chats.json`. `data/lead_chats.json` and `docs/lead-batch-report.md` were unchanged.
- The demo alert database showed 60 dry-run decisions from alert checks run on the screen after the F14 reset; the batch only read it.
