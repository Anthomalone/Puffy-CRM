"""Clear all decisions and the refund queue so the demo can be run again. The sample data is untouched.

Usage: python scripts/reset_demo.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import store  # noqa: E402

if __name__ == "__main__":
    conn = store.connect(ROOT / "data" / "app.sqlite")
    n = len(store.all_decisions(conn))
    store.reset(conn)
    print(f"Cleared {n} decisions and the refund queue.")
