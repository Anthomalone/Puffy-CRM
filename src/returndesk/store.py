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
MAX_HOUSEHOLD_RETURNS = 2  # R4, the same value as policy.MAX_PRIOR_RETURNS
MAX_CUSTOMER_REQUESTS = 200  # F17: ids stay REQ-101 to REQ-300
FIRST_CUSTOMER_NUMBER = 101
MAX_MESSAGE = 1000
VERSION_KEYS = ["reader_model", "reader_prompt_version", "writer_model", "writer_prompt_version",
                "policy_version", "data_fingerprint"]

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
CREATE TABLE IF NOT EXISTS customer_requests (
  request_id TEXT PRIMARY KEY,
  order_id TEXT NOT NULL,
  request_date TEXT NOT NULL,
  body TEXT NOT NULL CHECK (length(body) BETWEEN 1 AND 1000),
  receipt_file TEXT,
  form_token TEXT NOT NULL UNIQUE,
  sent_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  run INTEGER NOT NULL,
  event TEXT NOT NULL,
  request_id TEXT,
  approver TEXT,
  detail TEXT NOT NULL,
  snapshot TEXT
);
CREATE TRIGGER IF NOT EXISTS audit_events_no_update BEFORE UPDATE ON audit_events
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_events_no_delete BEFORE DELETE ON audit_events
BEGIN SELECT RAISE(ABORT, 'the audit log is append-only'); END;
"""


class AlreadyDecided(Exception):
    def __init__(self, existing: dict):
        super().__init__(f"already decided by {existing['approver']} at {existing['decided_at']}")
        self.existing = existing


class InvalidDecision(ValueError):
    pass


class DemoFull(Exception):
    """F17: the demo already holds the maximum number of form requests."""


def add_customer_request(conn, order_id: str, request_date: str, body: str, receipt_file, form_token: str):
    """Save one request sent from the customer form. Returns (request_id, created).

    The same one-time form token always gives back the same request, so a double click saves one request.
    The message is stored here only: it is never written to the audit log.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT request_id FROM customer_requests WHERE form_token = ?", (form_token,)).fetchone()
        if row:
            conn.execute("COMMIT")
            return row["request_id"], False
        count = conn.execute("SELECT COUNT(*) FROM customer_requests").fetchone()[0]
        if count >= MAX_CUSTOMER_REQUESTS:
            conn.execute("COMMIT")
            raise DemoFull()
        last = conn.execute("SELECT MAX(CAST(substr(request_id, 5) AS INTEGER)) FROM customer_requests").fetchone()[0]
        request_id = f"REQ-{(last or FIRST_CUSTOMER_NUMBER - 1) + 1:03d}"
        conn.execute("INSERT INTO customer_requests (request_id, order_id, request_date, body, receipt_file,"
                     " form_token, sent_at) VALUES (?,?,?,?,?,?,?)",
                     (request_id, order_id, request_date, body, receipt_file or "", form_token, _now()))
        conn.execute("COMMIT")
        return request_id, True
    except DemoFull:
        raise
    except Exception:
        conn.execute("ROLLBACK")
        raise


def customer_requests(conn) -> list:
    return [dict(r) for r in conn.execute("SELECT * FROM customer_requests ORDER BY request_id")]


def clear_customer_requests(conn) -> int:
    return conn.execute("DELETE FROM customer_requests").rowcount


def connect(path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), isolation_level=None, timeout=10, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _cut(text, limit):
    return (text or "").strip()[:limit] or None


def current_run(conn) -> int:
    """Demo runs are numbered: each demo reset closes a run and starts the next one."""
    return conn.execute("SELECT COUNT(*) FROM audit_events WHERE event = 'demo_reset'").fetchone()[0] + 1


def record_event(conn, event: str, request_id=None, approver=None, detail=None, snapshot=None) -> None:
    """Append one row to the audit log. Names are cut to 60 characters and reasons to 300."""
    detail = dict(detail or {})
    if "reason" in detail:
        detail["reason"] = _cut(detail["reason"], MAX_REASON)
    conn.execute("INSERT INTO audit_events (at, run, event, request_id, approver, detail, snapshot)"
                 " VALUES (?,?,?,?,?,?,?)",
                 (_now(), current_run(conn), event, request_id, _cut(approver, MAX_NAME),
                  json.dumps(detail, default=str), json.dumps(snapshot, default=str) if snapshot else None))


def audit_events(conn) -> list:
    rows = conn.execute("SELECT * FROM audit_events ORDER BY id DESC")
    out = []
    for r in rows:
        e = dict(r)
        e["detail"] = json.loads(e["detail"])
        e["snapshot"] = json.loads(e["snapshot"]) if e["snapshot"] else None
        out.append(e)
    return out


def refuse(conn, request_id: str, approver: str, reason: str, detail=None) -> None:
    """Log a refused attempt (its own small transaction)."""
    conn.execute("BEGIN IMMEDIATE")
    record_event(conn, "refused_invalid", request_id, approver, dict(detail or {}, reason=reason))
    conn.execute("COMMIT")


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
           final_subject=None, final_body=None, edited=False, reason=None, refund=None, household=None) -> dict:
    """Save the one decision for a request, and the refund row when it is an approved ready case.

    `status` must be computed by the server, never taken from a form. `refund` is
    {"order_id", "amount_usd", "financed"} and is only used for an approved ready case.
    """
    approver = (approver or "").strip()
    versions = {k: snapshot.get(k) for k in VERSION_KEYS if k in snapshot}
    problem = None
    if not 1 <= len(approver) <= MAX_NAME:
        problem = "Please type your name (1 to 60 characters)."
    elif action not in ("approved", "rejected"):
        problem = "Unknown action."
    elif action == "rejected" and not 1 <= len((reason or "").strip()) <= MAX_REASON:
        problem = "Please give a reason for rejecting (1 to 300 characters)."
    elif action == "approved" and not (final_body or "").strip():
        problem = "There is no reply to approve."
    if problem:  # logged with names of warnings and lengths only, never the edited text
        refuse(conn, request_id, approver, problem, dict(versions, action=action, status=status, edited=bool(edited),
                                                         edited_length=len(final_body or "") if edited else None,
                                                         warnings=snapshot.get("edit_warnings")))
        raise InvalidDecision(problem)
    if action == "rejected":
        reason = reason.strip()
    if refund is not None and action == "approved" and status == "ready_for_approval":
        try:
            valid_amount = int(refund.get("amount_usd")) > 0
        except (TypeError, ValueError):
            valid_amount = False
        problem = None
        if household is None:
            problem = "The household could not be identified, so no refund can be queued (R4)."
        elif not valid_amount:
            problem = "The order amount is missing or not valid, so no refund can be queued."
        if problem:
            refuse(conn, request_id, approver, problem, dict(versions, action=action, status=status))
            raise InvalidDecision(problem)
    refund_ready = action == "approved" and status == "ready_for_approval" and refund is not None
    now = _now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        if refund_ready:  # one refund per order, whatever the request (F17), in the same locked step
            same_order = conn.execute("SELECT request_id FROM refund_queue WHERE order_id = ? AND request_id != ?",
                                      (refund["order_id"], request_id)).fetchone()
            if same_order:
                problem = (f"A refund for order {refund['order_id']} is already queued from {same_order[0]}, "
                           "so no second refund can be queued (one refund per order).")
                record_event(conn, "refused_invalid", request_id, approver,
                             dict(versions, action=action, status=status, reason=problem))
                conn.execute("COMMIT")
                raise InvalidDecision(problem)
        if refund_ready:  # R4 at queue time, inside the same locked step as the insert
            marks = ",".join("?" for _ in household["order_ids"]) or "''"
            queued = conn.execute(f"SELECT COUNT(*) FROM refund_queue WHERE request_id != ? AND order_id IN ({marks})",
                                  [request_id, *household["order_ids"]]).fetchone()[0]
            if household["prior"] + queued >= MAX_HOUSEHOLD_RETURNS:
                problem = (f"This household already has {household['prior']} earlier returns and {queued} refund(s) "
                           f"queued here, so this would pass the limit of {MAX_HOUSEHOLD_RETURNS} (R4).")
                record_event(conn, "refused_invalid", request_id, approver,
                             dict(versions, action=action, status=status, reason=problem))
                conn.execute("COMMIT")
                raise InvalidDecision(problem)
        existing = get_decision(conn, request_id)
        if existing:
            record_event(conn, "refused_already_decided", request_id, approver,
                         dict(versions, action=action, status=status, existing_action=existing["action"],
                              existing_approver=existing["approver"], existing_at=existing["decided_at"]))
            conn.execute("COMMIT")
            raise AlreadyDecided(existing)
        conn.execute(
            "INSERT INTO decisions (request_id, action, approver, reason, edited, final_subject, final_body,"
            " status_at_decision, refund_ready, snapshot, decided_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (request_id, action, approver, reason, int(bool(edited)), final_subject, final_body, status,
             int(refund_ready), json.dumps(snapshot, default=str), now))
        record_event(conn, action, request_id, approver,
                     dict(versions, status=status, refund_ready=refund_ready, edited=bool(edited), reason=reason),
                     dict(snapshot, final_subject=final_subject, final_body=final_body))
        if refund_ready:
            conn.execute("INSERT INTO refund_queue (request_id, order_id, amount_usd, financed, queued_at)"
                         " VALUES (?,?,?,?,?)", (request_id, refund["order_id"], int(refund["amount_usd"]),
                                                 refund["financed"], now))
        conn.execute("COMMIT")
    except sqlite3.IntegrityError:
        conn.execute("ROLLBACK")
        existing = get_decision(conn, request_id)
        if existing:  # lost a race with another click: log it like any second click
            conn.execute("BEGIN IMMEDIATE")
            record_event(conn, "refused_already_decided", request_id, approver,
                         dict(versions, action=action, status=status, existing_action=existing["action"]))
            conn.execute("COMMIT")
            raise AlreadyDecided(existing)
        raise
    return get_decision(conn, request_id)


def reset(conn, versions=None) -> int:
    """Clear decisions and the refund queue for a new demo run. The audit log is kept, with a
    demo_reset row that closes the run. The sample data is never touched."""
    conn.execute("BEGIN IMMEDIATE")
    cleared = conn.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    record_event(conn, "demo_reset", detail=dict(versions or {}, cleared_decisions=cleared))
    conn.execute("DELETE FROM refund_queue")
    conn.execute("DELETE FROM decisions")
    conn.execute("DELETE FROM customer_requests")  # F17: the form requests go with the demo run
    conn.execute("COMMIT")
    return cleared
