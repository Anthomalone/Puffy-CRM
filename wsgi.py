"""Entry point for the hosted demo (F8): gunicorn wsgi:app

create_app runs the hosted checks when HOSTED=1: no password or secret, or any live or AI key, and it refuses to
start. The code lives under src/ and is not installed as a package, so src is added to the import path here.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from returndesk import hosting  # noqa: E402
from returndesk.web import create_app  # noqa: E402

if not hosting.is_hosted():  # codex #2: the public entry point never runs without the password gate
    raise SystemExit("wsgi.py is the hosted demo entry point: set HOSTED=1 (and DEMO_PASSWORD, APP_SECRET). "
                     "For this computer, run scripts/run_server.py instead.")

app = create_app()
