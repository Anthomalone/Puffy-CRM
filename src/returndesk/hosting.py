"""Hosted mode: the shared demo link (F8).

Turned on by HOSTED=1. The app then refuses to start unless it has a demo password and a session secret, and
refuses if any live or AI setting is present, so the hosted copy can never call the model or send a WhatsApp
message. Every page sits behind the browser's own password box. Errors name settings, never their values.
"""
import base64
import hmac
import logging
import os
import sqlite3
from pathlib import Path

log = logging.getLogger("returndesk.hosting")

MIN_PASSWORD = 10
NAME_LIMIT = 40
FORBIDDEN = ("ANTHROPIC_API_KEY", "D360_API_KEY", "SALES_WHATSAPP_TO", "LEAD_ALERTS_LIVE")


class HostedSetupError(RuntimeError):
    """The hosted app will not start: the message names the settings, never their values."""


def is_hosted(env=None) -> bool:
    env = os.environ if env is None else env
    return (env.get("HOSTED") or "").strip().lower() in ("1", "true", "yes")


def check_settings(env=None) -> str:
    """Returns the demo password when hosted mode may start; raises HostedSetupError otherwise."""
    env = os.environ if env is None else env
    problems = []
    password = env.get("DEMO_PASSWORD") or ""
    if len(password) < MIN_PASSWORD:
        problems.append(f"DEMO_PASSWORD (missing or shorter than {MIN_PASSWORD} characters)")
    if not (env.get("APP_SECRET") or "").strip():
        problems.append("APP_SECRET (missing)")
    present = [name for name in FORBIDDEN if (env.get(name) or "").strip()]
    if present:
        problems.append("must not be set on the hosted demo: " + ", ".join(present))
    if problems:
        raise HostedSetupError("Hosted demo refused to start. " + "; ".join(problems))
    return password


def password_ok(header: str, password: str) -> bool:
    """HTTP Basic auth: any user name, only the password counts. Compared in constant time."""
    if not header or not header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(header[6:], validate=True).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        return False
    _, sep, given = decoded.partition(":")
    return bool(sep) and hmac.compare_digest(given.encode("utf-8"), password.encode("utf-8"))


def approver_name(raw: str) -> str:
    """One cut for every route in hosted mode: a short nickname, never a full name and address."""
    return (raw or "").strip()[:NAME_LIMIT]


def reset_lead_file(db: Path) -> bool:
    """Delete the dry-run lead alert file. Refuses (returns False) if it holds any non-dry-run row."""
    if not db.exists():
        return True
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        live = sum(conn.execute(f"SELECT COUNT(*) FROM {t} WHERE mode != 'dry_run'").fetchone()[0]
                   for t in ("lead_alerts", "lead_alert_log") if t in tables)
    finally:
        conn.close()
    if live:
        log.warning("hosted reset refused: lead file holds live rows")
        return False
    db.unlink()
    return True
