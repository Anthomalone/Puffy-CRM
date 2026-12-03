"""Run the sample leads through scoring and the sales alerts. Dry-run unless --live (nothing is sent).

--live sends real WhatsApp messages through 360dialog and refuses unless LEAD_ALERTS_LIVE=yes, D360_API_KEY,
D360_TEMPLATE_NAME and SALES_WHATSAPP_TO are all set in .env.local. --resend S-xxx sends a failed alert again.

Usage: python scripts/run_lead_alerts.py [--live] [--resend S-xxx]
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import store, whatsapp_360  # noqa: E402
from returndesk.data import DATA_DIR  # noqa: E402
from returndesk.lead_chat_rules import load_readings  # noqa: E402
from returndesk.lead_desk import process_leads, resend  # noqa: E402
from returndesk.leads import load_leads  # noqa: E402


def sender(live):
    if not live:
        settings = whatsapp_360.Settings.from_env()
        return "dry_run", lambda params: whatsapp_360.dry_run(params, settings)
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env.local")
    settings = whatsapp_360.Settings.from_env()
    if settings.missing():
        sys.exit("Live sending is off. Nothing was sent. Missing in .env.local: " + ", ".join(settings.missing()))
    return "live", whatsapp_360.live_sender(settings)


LIVE_DB = DATA_DIR / "leads-live.sqlite"  # the one record of real sends; never chosen on the command line
DRY_RUN_DB = DATA_DIR / "leads.sqlite"


def store_refusal(conn, mode, submission_id):
    from returndesk.lead_store import _log, setup
    setup(conn)
    conn.execute("BEGIN IMMEDIATE")
    _log(conn, mode, str(submission_id)[:40], "(unknown)", "resend_refused", {"reason": "no such submission"})
    conn.execute("COMMIT")


def main(live, resend_id, db_path):
    if live and db_path is not None:
        sys.exit("--db cannot be used with --live: real sends are always recorded in data/leads-live.sqlite.")
    mode, send = sender(live)
    conn = store.connect(LIVE_DB if live else (db_path or DRY_RUN_DB))
    path = DATA_DIR / "lead_chats.json"
    readings, problem = load_readings(path)
    if problem:
        print(f"Note: {problem}; chats count as not read, and hot leads with a chat are held for review.")
    if resend_id:
        lead = next((x for x in load_leads() if x.submission_id == resend_id), None)
        if lead is None:
            store_refusal(conn, mode, resend_id)
            sys.exit(f"No submission called {resend_id}.")
        try:
            print(f"{resend_id}: {resend(conn, lead, readings, mode, send)['result']}")
        except ValueError as err:
            sys.exit(f"Not sent: {err}")
        return
    results = process_leads(conn, load_leads(), readings, mode, send)
    print(f"mode: {mode}")
    for decision, is_new, result in results:
        sent = f" -> {result['result']}" if result else ""
        old = "" if is_new else " (already decided)"
        flags = f" [{', '.join(decision.flags)}]" if decision.flags else ""
        print(f"{decision.submission_id} {decision.lead_id} {decision.score:>2} {decision.outcome:<22}{sent}{old}{flags}")
    counts = Counter(d.outcome for d, _, _ in results)
    new = sum(1 for _, is_new, _ in results if is_new)
    print(f"\n{len(results)} submissions, {new} new this run: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
    review = [d for d, _, r in results if d.outcome in ("skipped_score_attempt", "skipped_bad_phone",
                                                         "skipped_chat_only", "skipped_bad_data")
              or (r and r["result"] in ("send_failed", "send_unknown", "sent_partial"))]
    if review:
        print("For the Sales lead to review: " + ", ".join(f"{d.submission_id} ({d.outcome})" for d in review))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--resend")
    ap.add_argument("--db", help="dry-run only: another database file")
    a = ap.parse_args()
    main(a.live, a.resend, Path(a.db) if a.db else None)
