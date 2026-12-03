# Plan: F8 — hosted demo link with a password

## Goal

An interviewer opens one link on a laptop or phone, types a password, and uses both desks: opens return cases, approves or rejects drafts, looks at leads and runs the dry-run alert check. The link goes at the top of the README. The password never goes in GitHub.

## Feature

F8: "Shared link with a password, so the interviewer can open the demo". Done check: "I open the link on my phone, enter the password, and run one sample case." Serves AC1, because the interviewer can see REQ-020 reach *Ready for approval*. The PRD constraint also applies: "Web screen reachable by a shared link, password-protected… The Anthropic key stays on the server."

Host: Render, free web service, deployed from this GitHub repo. The owner chose "Host it online".

## Steps

1. **Hosted mode switch.** A `HOSTED=1` environment variable turns on hosted mode. In hosted mode the app **refuses to start** in three cases:
   - `DEMO_PASSWORD` is missing or shorter than 10 characters.
   - `APP_SECRET` is missing.
   - Any live or AI setting is present: `ANTHROPIC_API_KEY`, `D360_API_KEY`, `SALES_WHATSAPP_TO` or `LEAD_ALERTS_LIVE`.

   The error names the setting and never prints its value. These checks run **inside `create_app`** whenever `HOSTED` is set, so every way of starting the app gets them. Result: unit tests for each refusal.
2. **Password gate.** In hosted mode, every page and form asks for the password through the browser's own sign-in box (HTTP Basic auth). The check uses `hmac.compare_digest`. Any user name is accepted; only the password matters. A wrong password gets a 401 and a log line with no password. Session cookies are marked `Secure`. Locally, nothing changes. Result: tests show 401 without the password, 200 with it, and no gate when `HOSTED` is not set.
3. **Hosted banner and name field.** In hosted mode:
   - The top banner adds "Shared demo · resets on restart".
   - The approver field says "Use a nickname such as *Interviewer*."
   - The name is cut to 40 characters by **one helper that every route uses**: approve, reject, check-edit, approve-edited and the refused and stale paths.

   Result: a test checks the banner, and that a 60-character name is saved as 40 characters on approve, reject and check-edit.
4. **Fresh start every time, plus a reset button.** Render's free disk is wiped on every restart and deploy. The app builds `app.sqlite` and `leads.sqlite` from the committed synthetic data on first use, so each restart is a clean demo. No `leads-live.sqlite` can exist online, because live sending is command-line only and refused in step 1.

   One database is shared by every visitor, and each case can be decided only once. So hosted mode adds a **"Reset demo" button** on the audit log page. It is behind the password, checked with the CSRF token, and present only in hosted mode. It empties the two demo databases the same way `scripts/reset_demo.py` and `scripts/reset_lead_demo.py` do, so the interviewer can start clean.

   Result:
   - A test starts the app on an empty folder, opens `/` and `/leads`, and gets 200 for both.
   - A test approves a case, presses Reset, and sees the case waiting again.
   - A test shows that, without `HOSTED`, the reset route returns 404.
5. **Deploy files.**
   - Add `gunicorn` to `requirements.txt`.
   - Add `wsgi.py`. It adds `src` to the import path, as `scripts/run_server.py` does, then sets `app = create_app()`, which runs the hosted checks.
   - Add `render.yaml`, which sets the build command, `gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 1`, the Python version and `HOSTED=1`. It marks `DEMO_PASSWORD` as "set by hand" and has Render generate `APP_SECRET`.

   Result: `gunicorn wsgi:app` runs locally with test values and answers on its port.
6. **Owner sets up Render (owner's step).**
   - The owner signs up at render.com with GitHub, chooses **New → Blueprint**, and picks the `Puffy-CRM` repo.
   - The owner types their own `DEMO_PASSWORD` in Render's form.
   - I guide click by click and never see or type the password.

   Result: a `https://puffy-crm-….onrender.com` link.
7. **Check it live and add the link.**
   - I open the link in the browser pane, and the owner types the password.
   - Without the password, the page refuses (401).
   - With it, the owner runs REQ-020 through to approval and runs the leads dry-run.
   - The owner then presses **Reset demo**, and REQ-020 is waiting again for the interviewer.
   - I then add "Live demo: <link> (password on request)" to the top of the README.

## Files

- `src/returndesk/hosting.py` (new): the hosted checks and the password gate.
- `src/returndesk/web.py`: hook the gate, banner and name limit into `create_app`.
- `src/returndesk/templates/base.html` and `case.html`: the banner text and the field hint.
- `wsgi.py` and `render.yaml` (new); `requirements.txt` (gunicorn); `.env.example` (`HOSTED`, `DEMO_PASSWORD`).
- `tests/test_hosting.py` (new).
- `README.md`: the demo link; `docs/feature-list.md`: F8 done.

## Sending and data

- **What leaves the solution:** nothing. The hosted copy has no Anthropic key, no 360dialog key and no sales numbers. Step 1 refuses to start if any of them is present, so a WhatsApp send or a paid AI call cannot happen online. Alerts stay dry-run, and drafts and readings come from the committed saved files.
- **Secrets:**
  - `DEMO_PASSWORD` and `APP_SECRET` exist only in Render's settings, on the server.
  - Neither is in the repo, the README or the logs.
  - No `NEXT_PUBLIC_`-style client exposure: Flask renders on the server.
- **Personal data:** all shown data is synthetic. The one thing a visitor can type is the approver name and an edited draft. For these:
  - The field asks for a nickname.
  - The name is capped at 40 characters.
  - The audit log already stores no email text.
  - The whole database is wiped on every restart.

  Logs hold route, status and ids only, never the password or form text.
- **Exceptions to a person:** unchanged. The hosted app is the same approval screen; nothing goes out on its own.

## Checks

| # | Check | Expected |
|---|---|---|
| 1 | `pytest -q` | All tests pass (519 old plus the new hosting tests) |
| 2 | `HOSTED=1` without `DEMO_PASSWORD`, then with `ANTHROPIC_API_KEY=x` | The app refuses to start each time and names the setting, never its value |
| 3 | Locally with `HOSTED=1` and a test password: open `/` with no password, then with it | 401, then the queue page. The hosted form tests use an `https://` base URL, because the session cookie is `Secure`. The CSRF check is never loosened |
| 3b | Live link: approve REQ-020, then Reset demo | REQ-020 shows *Waiting* again and the audit log is empty |
| 4 | Run the app on an empty data copy | `/` and `/leads` load with 40 requests and 60 submissions |
| 5 | Live link on a phone, wrong password | The browser asks again and nothing loads |
| 6 | Live link, right password, REQ-020 → Approve as "Interviewer" | Status approved, one refund queued (simulated), one audit row |
| 7 | Live link, Leads → Run the alert check | "dry-run, nothing was sent" |
| 8 | README on GitHub | The demo link at the top, with no password anywhere |

## What could break

- **Riskiest step:** step 2, the gate wrapping every route. If the order is wrong, the existing CSRF check or the 400 and 404 pages could stop working. The 519 existing tests run without `HOSTED`, so they catch any local regression. Hosted-mode tests cover the forms with the password.
- **Free tier limits:** the free Render instance sleeps after about 15 minutes idle, so the first visit takes about a minute to wake. Before the interview, open the link once to wake it.

## Not doing

- No user accounts, no per-person passwords and no rate limiting.
- No live AI calls or WhatsApp online.
- No custom domain and no paid plan.
- No saved data across restarts, on purpose.
- No F16.

## Questions

1. Render's free tier sleeps when idle, so the first open takes about a minute. Is that fine for the interview, or do you want the paid "always on" plan (about $7 a month)? The plan assumes free.
2. You choose the password, at least 10 characters, and type it into Render yourself. You share it with the interviewer, not in the README. Is that okay?

## Plan check

A fresh reviewer found four issues. All four held up, and the plan was changed for each:

1. **Shared database, one decision per case.** If I rehearse or check the live link, I would use up REQ-020 before the interviewer gets to it. Added a "Reset demo" button that exists only in hosted mode and sits behind the password, with tests and Check 3b. The step 7 check now ends with a reset.
2. **Name cut in one place only.** The approver name reaches the audit log through several routes. The 40-character cut now lives in one helper that every route uses, and the test covers approve, reject and check-edit.
3. **Secure cookie on plain http.** A `Secure` cookie is never sent over plain http, so local form tests would fail the CSRF check. The hosted form tests now use an `https://` base URL, and the CSRF check stays as strict as it is.
4. **Startup checks and the import path.** The hosted startup checks moved into `create_app`, so every way of starting the app runs them. `wsgi.py` adds `src` to the import path.

## Changes from the plan

- Steps 1 to 4 landed in one commit. They share `create_app` and one test file, so they could not be tested apart.
- The reset keeps the audit log. It adds a "Demo reset" row, the same as `scripts/reset_demo.py`, because the log cannot be deleted by design. So Check 3b reads "REQ-020 shows *Waiting* again and the log shows a Demo reset row", not "the audit log is empty".
- The lead reset lives in `hosting.reset_lead_file`. It makes the same live-row check as `scripts/reset_lead_demo.py`, because scripts cannot be imported from `src`.
