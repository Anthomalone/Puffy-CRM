"""Clear the lead alert demo so "Not checked yet, then run" can be shown again.

Deletes data/leads.sqlite, the dry-run file. Real sends are kept in data/leads-live.sqlite, which this never
touches. It refuses if the dry-run file holds any live row or cannot be checked. The Return Desk data stays.

Usage: python scripts/reset_lead_demo.py
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "leads.sqlite"


def main(db=DB):
    """Deletes only the dry-run file. Real sends live in data/leads-live.sqlite, which this never touches.
    Any problem reading the file means: do not delete."""
    if not db.exists():
        print("Nothing to reset: no lead alerts yet.")
        return 0
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if not {"lead_alerts", "lead_alert_log"} <= tables:
                print("Refused: this file is not a Lead Desk alert file, so nothing was deleted.")
                return 1
            other = [t for t in ("decisions", "refund_queue", "audit_events") if t in tables
                     and conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]]
            if other:
                print("Refused: this file also holds Return Desk records, so nothing was deleted.")
                return 1
            live = (conn.execute("SELECT COUNT(*) FROM lead_alerts WHERE mode != 'dry_run'").fetchone()[0]
                    + conn.execute("SELECT COUNT(*) FROM lead_alert_log WHERE mode != 'dry_run'").fetchone()[0])
        finally:
            conn.close()
    except sqlite3.Error as err:
        print(f"Refused: the file could not be checked ({type(err).__name__}), so nothing was deleted.")
        return 1
    if live:
        print(f"Refused: {live} live alert(s) are recorded here. Real sends are history and are not wiped.")
        return 1
    db.unlink()
    print("Lead alert demo reset: every lead shows 'Not checked yet' again.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
