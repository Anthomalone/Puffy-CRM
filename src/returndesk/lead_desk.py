"""Run leads through scoring (F11, F12) and the sales alerts (F13), in the order they arrived."""
from .lead_alerts import QUEUED, data_problem, decide_alert
from .lead_chat_rules import score_with_chat
from .lead_store import (_log, last_counted_alert, last_result, record_bad_data, record_decision, record_send_result,
                         received_order, reserve_send, setup)


def combine(results: list) -> dict:
    """One result for the alert, keeping each recipient's own result. A dry-run keeps no message copy."""
    kinds = [r["result"] for r in results]
    if kinds and all(k == "dry_run" for k in kinds):
        return {"result": "dry_run", "details": [{"result": "dry_run"}]}
    if kinds and all(k == "sent" for k in kinds):
        kind = "sent"
    elif "send_unknown" in kinds:
        kind = "send_unknown"
    elif "sent" in kinds:
        kind = "sent_partial"
    else:
        kind = "send_failed"
    return {"result": kind, "details": [{k: v for k, v in r.items() if k != "message"} for r in results]}


def process_leads(conn, leads, readings: dict, mode: str, send_fn) -> list:
    """Decide every submission once (a second run adds nothing) and send each new queued alert once."""
    setup(conn)
    out, valid, seen = [], [], set()
    for lead in leads:
        problem = data_problem(lead, seen)
        seen.add(lead.submission_id)
        if problem:  # flagged and logged; the valid rows still run
            out.append((record_bad_data(conn, lead, problem, mode), True, None))
        else:
            valid.append(lead)
    for lead in received_order(valid):
        score = score_with_chat(lead, readings)
        decision, is_new = record_decision(conn, lead, score, mode)
        result = None
        if is_new and decision.outcome == QUEUED:
            if mode == "live":
                reserve_send(conn, decision, mode)
            result = combine(send_fn(decision.params))
            record_send_result(conn, decision, mode, result)
        out.append((decision, is_new, result))
    return out


def resend(conn, lead, readings: dict, mode: str, send_fn) -> dict:
    """Send a queued alert again by hand, only after a confirmed failed send, and only if the rules still allow
    it today (score, phone, flags, and no other alert for this lead within 24 hours). The check and the
    reservation happen in one locked step, so two resends cannot both go out."""
    setup(conn)
    sid = lead.submission_id
    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT outcome FROM lead_alerts WHERE submission_id = ? AND mode = ?", (sid, mode)).fetchone()
        problem = None
        if row is None or row[0] != QUEUED:
            problem = f"{sid} has no queued alert in {mode} mode."
        elif last_result(conn, sid, mode) != "send_failed":
            problem = f"{sid} was not a confirmed failed send, so it is not sent again."
        else:
            decision = decide_alert(lead, score_with_chat(lead, readings), last_counted_alert(conn, lead, mode))
            if decision.outcome != QUEUED:
                problem = f"{sid} is not sent again: today it would be {decision.outcome}."
        if problem:
            _log(conn, mode, sid, lead.lead_id, "resend_refused", {"reason": problem})
            conn.execute("COMMIT")
            raise ValueError(problem)
        _log(conn, mode, sid, lead.lead_id, "send_started", {"resend": True})
        conn.execute("COMMIT")
    except ValueError:
        raise
    except Exception:
        conn.execute("ROLLBACK")
        raise
    result = combine(send_fn(decision.params))
    record_send_result(conn, decision, mode, dict(result, resend=True))
    return result
