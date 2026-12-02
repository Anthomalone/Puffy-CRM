"""Decisions and the refund queue, in a local SQLite file.

One decision per request: the first click wins, enforced by the database. A refund row can only exist
next to an approved decision on a case that was ready for approval (a trigger refuses anything else).
Nothing here sends an email or calls a payment system.
"""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

MAX_NAME = 60
MAX_REASON = 300

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
  request_id TEXT PRIMARY KEY,
  action TEXT NOT NULL CHECK (action IN ('approved', 'rejected')),
  approver TEXT NOT NULL CHECK (length(trim(approver)) BETWEEN 1 AND 60),
  reason TEXT,
  edited INTEGER NOT NULL DEFAULT 0,
  final_subject TEXT,
  final_body TEXT,
  status_at_decision TEXT NOT NULL,
  refund_ready INTEGER NOT NULL DEFAULT 0,
  snapshot TEXT NOT NULL,
  decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS refund_queue (
  request_id TEXT PRIMARY KEY REFERENCES decisions(request_id),
  order_id TEXT NOT NULL,
  amount_usd INTEGER NOT NULL,
  financed TEXT NOT NULL,
  queued_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS refund_needs_approved_ready_decision
BEFORE INSERT ON refund_queue
BEGIN
  SELECT RAISE(ABORT, 'refund without an approved ready decision')
  WHERE NOT EXISTS (SELECT 1 FROM decisions WHERE request_id = NEW.request_id
                    AND action = 'approved' AND status_at_decision = 'ready_for_approval');
END;
"""


class AlreadyDecided(Exception):
    def __init__(self, existing: dict):
        super().__init__(f"already decided by {existing['approver']} at {existing['decided_at']}")
        self.existing = existing


class InvalidDecision(ValueError):
    pass


def connect(path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def get_decision(conn, request_id: str):
    row = conn.execute("SELECT * FROM decisions WHERE request_id = ?", (request_id,)).fetchone()
    if row is None:
        return None
    out = dict(row)
    out["snapshot"] = json.loads(out["snapshot"])
    return out


def all_decisions(conn) -> dict:
    rows = conn.execute("SELECT request_id, action, approver, refund_ready, decided_at FROM decisions")
    return {r["request_id"]: dict(r) for r in rows}


def refund_rows(conn) -> list:
    return [dict(r) for r in conn.execute("SELECT * FROM refund_queue ORDER BY request_id")]


def decide(conn, request_id: str, action: str, approver: str, status: str, snapshot: dict, *,
           final_subject=None, final_body=None, edited=False, reason=None, refund=None) -> dict:
    """Save the one decision for a request, and the refund row when it is an approved ready case.

    `status` must be computed by the server, never taken from a form. `refund` is
    {"order_id", "amount_usd", "financed"} and is only used for an approved ready case.
    """
    approver = (approver or "").strip()
    if not 1 <= len(approver) <= MAX_NAME:
        raise InvalidDecision("Please type your name (1 to 60 characters).")
    if action not in ("approved", "rejected"):
        raise InvalidDecision("Unknown action.")
    if action == "rejected":
        reason = (reason or "").strip()
        if not 1 <= len(reason) <= MAX_REASON:
            raise InvalidDecision("Please give a reason for rejecting (1 to 300 characters).")
    if action == "approved" and not (final_body or "").strip():
        raise InvalidDecision("There is no reply to approve.")
    refund_ready = action == "approved" and status == "ready_for_approval" and refund is not None
    now = _now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = get_decision(conn, request_id)
        if existing:
            conn.execute("ROLLBACK")
            raise AlreadyDecided(existing)
        conn.execute(
            "INSERT INTO decisions (request_id, action, approver, reason, edited, final_subject, final_body,"
            " status_at_decision, refund_ready, snapshot, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (request_id, action, approver, reason, int(bool(edited)), final_subject, final_body, status,
             int(refund_ready), json.dumps(snapshot, default=str), now))
        if refund_ready:
            conn.execute("INSERT INTO refund_queue (request_id, order_id, amount_usd, financed, queued_at)"
                         " VALUES (?,?,?,?,?)", (request_id, refund["order_id"], int(refund["amount_usd"]),
                                                 refund["financed"], now))
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        existing = get_decision(conn, request_id)
        if existing:
            raise AlreadyDecided(existing)
        raise
    return get_decision(conn, request_id)


def reset(conn) -> None:
    """Clear decisions and the refund queue (demo reset; never touches the sample data)."""
    conn.execute("BEGIN IMMEDIATE")
    conn.execute("DELETE FROM refund_queue")
    conn.execute("DELETE FROM decisions")
    conn.execute("COMMIT")
