# Codex review: Puffy Lead Desk (F10 to F15, `04aee17..HEAD`)

Reviewer: Codex (`codex exec --profile ci --sandbox read-only`), with the course's correctness, security and agent checks. Live WhatsApp sending was never switched on during these reviews; every send in tests used a fake transport.

## Round 1: FINDINGS(12), all fixed (owner approved)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | BLOCKER | Manual resend skipped L6 and L7 | Fixed: resend re-checks today's data and reserves the send in one locked step |
| 2 | BLOCKER | L7 only looked backwards; a live run could use a fresh database | Fixed: 24 hours either side; live always uses `data/leads-live.sqlite` |
| 3 | MAJOR | A fooled chat reading could make a lead hot | Fixed: new rule L8 (a chat alone never makes an alert, owner's decision); harder trick wordings read live, 12 of 12 caught |
| 4 | MAJOR | Saved readings bypassed the schema | Fixed: re-checked on load |
| 5 | MAJOR | Interrupted or ambiguous sends | Fixed: send reserved before the call; timeouts are "unknown" and never resent automatically; partial sends shown |
| 6 | MAJOR | Live settings only checked for presence | Fixed: numbers cleaned and de-duplicated, template name pinned |
| 7 | MAJOR | Provider text stored | Fixed: status, safe error category and a checked message id only |
| 8 | MAJOR | Reset could erase live history | Fixed: refuses on any error; live sends in their own file |
| 9 | MAJOR | Weak lead input checks | Fixed: stricter numbers; bad rows flagged while the rest run |
| 10 | MAJOR | Batch could pass with missing leads or failed readings | Fixed: full set required; readings counted by kind |
| 11 | MINOR | Extra copies of contact details | Fixed: dry-run log keeps no message copy; ranking prints ids |
| 12 | MINOR | One API failure stopped the reading job | Fixed: per-chat failure, checkpoints, a wrong key stops the run |

## Round 2: FINDINGS(11), all fixed (owner approved)

| # | Severity | Finding | Decision |
|---|---|---|---|
| 1 | MAJOR | An unread chat on a hot lead still alerted | Fixed: new rule L9 (unread chats held for review; unclear chats still alert, owner's decision) |
| 2 | MAJOR | The live sender could be called directly | Fixed in part: sender private behind `live_sender`, test that only the script reaches it |
| 3 | MAJOR | 5xx counted as failed | Fixed: 5xx and 408 are "unknown" |
| 4 | MAJOR | Redirects could carry the API key | Fixed: redirects refused |
| 5 | MAJOR | Numbers one digit short passed | Fixed: libphonenumber per country |
| 6 | MAJOR | Reset could delete a wrong file | Fixed: positive identification, live rows checked in both tables |
| 7 | MAJOR | `--out` could overwrite any file | Fixed: only `lead_chats.json` files in `data/` |
| 8 | MAJOR | A 61st submission could slip past AC10 | Fixed: every processed submission compared with the key |
| 9 | MINOR | Saved alerts kept name and phone | Fixed: masked; preview rebuilt from the lead |
| 10 | MINOR | Log lacked reasons; unknown resend not logged | Fixed |
| 11 | MINOR | Badly shaped readings file crashed the page | Fixed |

## Round 3: FINDINGS(9), decisions pending with the owner

See the session for the triage.
