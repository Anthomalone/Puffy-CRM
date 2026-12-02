"""Clear all decisions and the refund queue so the demo can be run again. The sample data is untouched.

Usage: python scripts/reset_demo.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import draft_writer, receipt_reader, store  # noqa: E402
from returndesk.versions import policy_version  # noqa: E402

if __name__ == "__main__":
    conn = store.connect(ROOT / "data" / "app.sqlite")
    versions = {"reader_prompt_version": receipt_reader.prompt_version(),
                "writer_prompt_version": draft_writer.prompt_version(), "policy_version": policy_version()}
    n = store.reset(conn, versions)
    print(f"Cleared {n} decisions and the refund queue. The audit log is kept, with a demo reset row.")
