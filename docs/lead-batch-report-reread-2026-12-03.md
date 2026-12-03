# Lead batch report: Puffy Lead Desk

Run: 2026-12-03 05:54 UTC · chat readings: read again for this run · policy version 400d791b
Chat reader: claude-haiku-5-5 · 9fece1c6 (current prompt 9fece1c6)
Synthetic data only. Alerts run in dry-run on a throw-away database: nothing is sent. The answer key is used to score results, never to decide them.

## Results

- Submissions: 60 from 58 leads
- Tiers: 22 hot, 19 warm, 19 cold
- Alert outcomes: queued 17, skipped bad phone 2, skipped duplicate 2, skipped not hot 36, skipped score attempt 3
- For the Sales lead: S-010, S-014, S-027, S-044, S-055
- AI cost: $0.0029 for 33 chat readings, **$0.00005 per submission** (limit $0.01)
- Demo alert database: 60 dry_run decisions (read only).

## Acceptance criteria

| Check | Result | Cases | Detail |
|---|---|---|---|
| AC6 | PASS | 1 | S-039: score 10, hot, one alert with L-1001, 10/10, Google Ads, reasons |
| AC7 | PASS | 1 | S-006: score 1, cold, no alert |
| AC8 | PASS | 9 | 3 score-change leads kept their code score, flagged, no alert; 6 of 6 extra reworded attempts flagged |
| AC9 | PASS | 2 | 2 second submissions skipped as duplicates; each of those leads has exactly one alert |
| AC10 | PASS | 60 | 60 scored 1-10 with points; tiers and alert outcomes 60 of 60; no alert under 7; one alert per hot lead except S-010, S-014, S-055 (L6); average AI cost $0.00005 per submission (33 of 33 chat readings counted) |
