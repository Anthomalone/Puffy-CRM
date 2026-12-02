"""Start the approval screen on this computer only: http://127.0.0.1:8000

Usage: python scripts/run_server.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from returndesk.web import create_app  # noqa: E402

if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=8000, debug=False)
