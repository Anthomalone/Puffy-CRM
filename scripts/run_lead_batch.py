"""Run the Lead Desk over all sample submissions and print the AC6 to AC10 report. Never sends anything.

By default it uses the saved chat readings (no cost) and saves docs/lead-batch-report.md.
--reread-chats first reads every chat again with the model into data/runs/<date>-leads-reread/ (about half a
cent) and saves docs/lead-batch-report-reread-<date>.md instead; the saved readings and the main report stay.

Usage: python scripts/run_lead_batch.py [--reread-chats]
"""
import argparse
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import chat_reader  # noqa: E402
from returndesk.data import DATA_DIR  # noqa: E402
from returndesk.lead_batch import checks, counts, run  # noqa: E402
from returndesk.versions import policy_version  # noqa: E402


def demo_db_line() -> str:
    db = DATA_DIR / "leads.sqlite"
    if not db.exists():
        return "Demo alert database: not created yet (the alert check has not been run on the screen)."
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = conn.execute("SELECT mode, COUNT(*) FROM lead_alerts GROUP BY mode").fetchall()
    except sqlite3.OperationalError:
        rows = []
    finally:
        conn.close()
    return "Demo alert database: " + (", ".join(f"{n} {m} decisions" for m, n in rows) or "empty") + " (read only)."


def main(reread):
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    readings_path, report_path = DATA_DIR / "lead_chats.json", ROOT / "docs" / "lead-batch-report.md"
    if reread:
        readings_path = DATA_DIR / "runs" / f"{today}-leads-reread" / "lead_chats.json"
        report_path = ROOT / "docs" / f"lead-batch-report-reread-{today}.md"
        print("Reading every chat again with the model ...")
        done = subprocess.run([sys.executable, str(ROOT / "scripts" / "read_lead_chats.py"), "--out", str(readings_path)],
                              capture_output=True, text=True)
        print("  " + "\n  ".join([l for l in done.stdout.splitlines() if l.strip()][-4:]))
        if done.returncode != 0:
            print("FAIL: the chat reading stopped early. No report was made.")
            sys.exit(1)
    r = run(DATA_DIR, readings_path)
    cs, cost = checks(r)
    c = counts(r)
    models = sorted({f"{v.get('model')} · {v.get('prompt_version')}" for v in r["readings"].values()})
    review = [x["sid"] for x in r["rows"] if x["decision"].outcome in ("skipped_score_attempt", "skipped_bad_phone")]
    lines = [
        "# Lead batch report: Puffy Lead Desk", "",
        f"Run: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} · chat readings: "
        f"{'read again for this run' if reread else 'saved'} · policy version {policy_version()}",
        f"Chat reader: {', '.join(models) or 'none'} (current prompt {chat_reader.prompt_version()})",
        "Synthetic data only. Alerts run in dry-run on a throw-away database: nothing is sent. "
        "The answer key is used to score results, never to decide them.", "",
        "## Results", "",
        f"- Submissions: {c['submissions']} from {c['leads']} leads",
        f"- Tiers: {c['tiers']['hot']} hot, {c['tiers']['warm']} warm, {c['tiers']['cold']} cold",
        "- Alert outcomes: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in sorted(c["outcomes"].items())),
        f"- For the Sales lead: {', '.join(review) or 'none'}",
        f"- AI cost: ${cost['total']:.4f} for {cost['counted']} chat readings, **${cost['average']:.5f} per submission** "
        "(limit $0.01)",
        f"- {demo_db_line()}", "",
        "## Acceptance criteria", "",
        "| Check | Result | Cases | Detail |", "|---|---|---|---|",
    ] + [f"| {x.name} | {'PASS' if x.passed else 'FAIL'} | {x.cases} | {x.reason} |" for x in cs]
    report = "\n".join(lines) + "\n"
    report_path.write_text(report)
    print(report)
    print(f"Saved {report_path.relative_to(ROOT)}")
    sys.exit(0 if all(x.passed for x in cs) else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--reread-chats", action="store_true", help="read every chat again first (about half a cent)")
    main(ap.parse_args().reread_chats)
