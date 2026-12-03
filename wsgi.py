"""Entry point for the hosted demo (F8): gunicorn wsgi:app

create_app runs the hosted checks when HOSTED=1: no password or secret, or any live or AI key, and it refuses to
start. The code lives under src/ and is not installed as a package, so src is added to the import path here.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from returndesk.web import create_app  # noqa: E402

app = create_app()
