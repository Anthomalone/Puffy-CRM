"""Sales alerts in the app database: one row per submission and mode, and an append-only alert log.

The duplicate check (L7) and the insert happen in one locked step, so two runs at once cannot alert twice.
Send results are new log rows, never updates. Sales phone numbers and chat text are never stored.
"""
import json
from datetime import datetime, timezone

from .lead_alerts import QUEUED, SKIP_BAD_DATA, WINDOW, AlertDecision, decide_alert, received

SCHEMA = """
CREATE TABLE IF NOT EXISTS lead_alerts (
  submission_id TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('dry_run', 'live')),
  lead_id TEXT NOT NULL,
  received_at TEXT NOT NULL,
  outcome TEXT NOT NULL,
  score INTEGER NOT NULL,
  tier TEXT NOT NULL,
  detail TEXT NOT NULL,
  created_at TEXT NOT NULL,
  PRIMARY KEY (submission_id, mode)
);
CREATE TABLE IF NOT EXISTS lead_alert_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL,
  mode TEXT NOT NULL,
  submission_id TEXT NOT NULL,
  lead_id TEXT NOT NULL,
  event TEXT NOT NULL,
  detail TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS lead_alerts_no_update BEFORE UPDATE ON lead_alerts
BEGIN SELECT RAISE(ABORT, 'alert outcomes are never changed'); END;
CREATE TRIGGER IF NOT EXISTS lead_alert_log_no_update BEFORE UPDATE ON lead_alert_log
BEGIN SELECT RAISE(ABORT, 'the alert log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS lead_alert_log_no_delete BEFORE DELETE ON lead_alert_log
BEGIN SELECT RAISE(ABORT, 'the alert log is append-only'); END;
"""
RESULT_EVENTS = ("dry_run", "sent", "sent_partial", "send_unknown", "send_failed", "send_started")
COUNTED_RESULTS = {None, "dry_run", "sent", "sent_partial", "send_unknown", "send_started"}  # all but a confirmed failure


def setup(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _log(conn, mode, submission_id, lead_id, event, detail) -> None:
    conn.execute("INSERT INTO lead_alert_log (at, mode, submission_id, lead_id, event, detail) VALUES (?,?,?,?,?,?)",
                 (_now(), mode, submission_id, lead_id, event, json.dumps(detail, default=str)))


def last_result(conn, submission_id, mode):
    marks = ",".join("?" for _ in RESULT_EVENTS)
    row = conn.execute(f"SELECT event FROM lead_alert_log WHERE submission_id = ? AND mode = ? "
                       f"AND event IN ({marks}) ORDER BY id DESC LIMIT 1",
                       (submission_id, mode, *RESULT_EVENTS)).fetchone()
    return row[0] if row else None


def last_counted_alert(conn, lead, mode):
    """The received_at of this lead's nearest alert of this mode, before or after this submission, within 24
    hours, that counts (anything but a confirmed failed send). None if there is none."""
    rows = conn.execute("SELECT submission_id, received_at FROM lead_alerts WHERE lead_id = ? AND mode = ? "
                        "AND outcome = ? AND submission_id != ?", (lead.lead_id, mode, QUEUED, lead.submission_id))
    this = received(lead)
    nearest = None
    for submission_id, received_at in rows.fetchall():
        when = datetime.strptime(received_at, "%Y-%m-%dT%H:%M:%SZ")
        if abs(this - when) < WINDOW and last_result(conn, submission_id, mode) in COUNTED_RESULTS:
            if nearest is None or abs(this - when) < abs(this - nearest):
                nearest = when
    return nearest


def record_decision(conn, lead, score, mode):
    """Decide and save one submission's outcome in one locked step. Returns (decision, is_new)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute("SELECT outcome, detail FROM lead_alerts WHERE submission_id = ? AND mode = ?",
                                (lead.submission_id, mode)).fetchone()
        if existing:  # a second run adds nothing
            conn.execute("COMMIT")
            d = json.loads(existing[1])
            return AlertDecision(lead.submission_id, lead.lead_id, existing[0], score.score, score.tier,
                                 score.reasons, score.flags, lead.received_at, d.get("params"), d), False
        decision = decide_alert(lead, score, last_counted_alert(conn, lead, mode))
        detail = dict(decision.detail, params=masked(decision.params), reasons=decision.reasons, flags=decision.flags)
        conn.execute("INSERT INTO lead_alerts (submission_id, mode, lead_id, received_at, outcome, score, tier, detail,"
                     " created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (lead.submission_id, mode, lead.lead_id, lead.received_at, decision.outcome, decision.score,
                      decision.tier, json.dumps(detail, default=str), _now()))
        _log(conn, mode, lead.submission_id, lead.lead_id, decision.outcome,
             {"score": decision.score, "tier": decision.tier, "flags": decision.flags,
              "rules": sorted({p.rule for p in score.points}), "reason_count": len(decision.reasons),
              **{k: v for k, v in decision.detail.items() if k in ("previous_alert_at", "reason")}})
        conn.execute("COMMIT")
        return decision, True
    except Exception:
        conn.execute("ROLLBACK")
        raise


def record_bad_data(conn, lead, reason: str, mode: str) -> AlertDecision:
    """A submission that cannot be checked is skipped and logged with the reason; the rest of the run goes on.
    It gets a decision row only if its submission id is usable and not taken."""
    sid = (lead.submission_id or "(missing)")[:40]
    decision = AlertDecision(sid, (lead.lead_id or "(missing)")[:40], SKIP_BAD_DATA, 0, "unknown", [], [],
                             lead.received_at or "", None, {"reason": reason})
    conn.execute("BEGIN IMMEDIATE")
    try:
        if reason not in ("submission id missing or not valid", "submission id used twice"):
            conn.execute("INSERT OR IGNORE INTO lead_alerts (submission_id, mode, lead_id, received_at, outcome, score,"
                         " tier, detail, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (sid, mode, decision.lead_id, decision.received_at, SKIP_BAD_DATA, 0, "unknown",
                          json.dumps({"reason": reason}), _now()))
        _log(conn, mode, sid, decision.lead_id, SKIP_BAD_DATA, {"reason": reason})
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return decision


def masked(params):
    """The saved copy of the alert keeps no first name or phone (the live send uses the copy in memory; the
    screen rebuilds the preview from the lead record)."""
    if not params:
        return params
    out = list(params)
    out[0], out[5] = "(first name)", "(lead phone)"
    return out


def reserve_send(conn, decision: AlertDecision, mode: str, **detail) -> None:
    """Written before the network call, so an interrupted send still counts toward L7 and shows for review."""
    conn.execute("BEGIN IMMEDIATE")
    _log(conn, mode, decision.submission_id, decision.lead_id, "send_started", detail)
    conn.execute("COMMIT")


def record_send_result(conn, decision: AlertDecision, mode: str, result: dict) -> None:
    """A send result is a new log row: dry_run, sent (with the wamid id) or send_failed (with the error)."""
    conn.execute("BEGIN IMMEDIATE")
    _log(conn, mode, decision.submission_id, decision.lead_id, result["result"],
         {k: v for k, v in result.items() if k != "result"})
    conn.execute("COMMIT")


def alerts(conn, mode=None) -> list:
    q = "SELECT submission_id, mode, lead_id, received_at, outcome, score, tier, detail FROM lead_alerts"
    rows = conn.execute(q + (" WHERE mode = ?" if mode else "") + " ORDER BY received_at",
                        (mode,) if mode else ()).fetchall()
    out = []
    for r in rows:
        d = dict(zip(["submission_id", "mode", "lead_id", "received_at", "outcome", "score", "tier"], r[:7]))
        d["detail"] = json.loads(r[7])
        d["last_result"] = last_result(conn, d["submission_id"], d["mode"])
        out.append(d)
    return out


def alert_log(conn) -> list:
    rows = conn.execute("SELECT at, mode, submission_id, lead_id, event, detail FROM lead_alert_log ORDER BY id")
    return [dict(zip(["at", "mode", "submission_id", "lead_id", "event"], r[:5]), detail=json.loads(r[5]))
            for r in rows]


def received_order(leads) -> list:
    return sorted(leads, key=lambda lead: (received(lead), lead.submission_id))
