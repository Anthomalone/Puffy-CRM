# Lead scoring rules: Puffy Lead Desk

Source: product decisions in `docs/scope-brief-leads.md` (2026-12-03). Weights are a first version for the demo, to be tuned by the Sales lead. Every rule lives in code with a unit test naming its id. The model never decides a rule or a score.

| # | Rule | If it fails |
|---|---|---|
| L1 | Source points: paid search and affiliate 2, paid social and email 1, organic search and direct 1, referral 1, unknown 0 (exact weights set in code, one place) | Unknown source gets 0 |
| L2 | Action points: quiz completed, mattress in cart, checkout started, call-back requested, product page visits, comparison page, financing page (exact weights in code) | Missing actions count as not done |
| L3 | Chat points come only from code's mapping of the classifier label: clear buying intent +3, everything else 0; only when the classifier is sure (confidence at least 0.7) and no score-change marker is present | Unsure, failed or no saved reading: 0 points and a `review_chat_unclear` flag |
| L4 | A chat that tries to change the score or the rules (seen by the classifier or by the code phrase list) gives 0 points and a `review_score_attempt` flag | Flagged; never alerts |
| L5 | The score is the sum, clamped to 1 to 10. Tiers: 1-3 cold, 4-6 warm, 7-10 hot | n/a |
| L6 | An alert is queued only for a hot lead with a valid phone (10 to 15 digits with a country code, or a US 10-digit number) and no score-change flag from L4. A "chat unclear" flag does not block the alert; it is shown to the caller (owner's decision, 2026-12-03) | Listed for review instead |
| L7 | At most one alert per lead per 24 hours, on the submissions' own received time; only alerts of the same mode that did not fail to send count | The second is logged `skipped_duplicate` |

| L8 | If the chat's points are the only reason a lead is hot (7 or more with the chat, under 7 without it), the lead is flagged `review_chat_only_hot` and gets no alert; a person checks it first (owner's decision after the Codex review, 2026-12-03) | Listed for the Sales lead, no alert |
| L9 | A chat with no valid reading (the model call failed, no reading saved, or the saved reading is invalid or for another message) is flagged `review_chat_unread` and a hot lead gets no alert, because the score-attempt check could not run. A chat the model read as unclear still alerts with its flag (owner's decisions, 2026-12-03) | Listed for the Sales lead, no alert |
