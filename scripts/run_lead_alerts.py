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
    return "live", lambda params: whatsapp_360.send_live(params, settings)


def main(live, resend_id, db_path):
    mode, send = sender(live)
    conn = store.connect(db_path)
    if resend_id:
        print(f"{resend_id}: {resend(conn, resend_id, mode, send)['result']}")
        return
    path = DATA_DIR / "lead_chats.json"
    readings = json.loads(path.read_text()) if path.exists() else {}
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
    review = [d for d, _, r in results if d.outcome in ("skipped_score_attempt", "skipped_bad_phone")
              or (r and r["result"] == "send_failed")]
    if review:
        print("For the Sales lead to review: " + ", ".join(f"{d.submission_id} ({d.outcome})" for d in review))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--resend")
    ap.add_argument("--db", default=str(DATA_DIR / "leads.sqlite"))
    a = ap.parse_args()
    main(a.live, a.resend, Path(a.db))
