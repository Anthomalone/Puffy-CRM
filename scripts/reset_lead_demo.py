"""Clear the lead alert demo so "Not checked yet, then run" can be shown again.

Deletes data/leads.sqlite, which only ever holds lead alert decisions and their log. It refuses if the file
holds any live alert: real sends are history and are never wiped. The Return Desk data is not touched.

Usage: python scripts/reset_lead_demo.py
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "leads.sqlite"


def main(db=DB):
    if not db.exists():
        print("Nothing to reset: no lead alerts yet.")
        return 0
    conn = sqlite3.connect(db)
    try:
        live = conn.execute("SELECT COUNT(*) FROM lead_alerts WHERE mode = 'live'").fetchone()[0]
    except sqlite3.OperationalError:
        live = 0
    finally:
        conn.close()
    if live:
        print(f"Refused: {live} live alert(s) are recorded. Real sends are history and are not wiped.")
        return 1
    db.unlink()
    print("Lead alert demo reset: every lead shows 'Not checked yet' again.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
