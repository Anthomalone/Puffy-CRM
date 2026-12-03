"""Run leads through scoring (F11, F12) and the sales alerts (F13), in the order they arrived."""
from .lead_alerts import QUEUED, AlertDecision, data_problem
from .lead_chat_rules import score_with_chat
from .lead_store import (alerts, last_result, record_bad_data, record_decision, record_send_result, received_order,
                         setup)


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
            result = combine(send_fn(decision.params))
            record_send_result(conn, decision, mode, result)
        out.append((decision, is_new, result))
    return out


def resend(conn, submission_id: str, mode: str, send_fn) -> dict:
    """Send a queued alert again by hand, only if its last send failed."""
    setup(conn)
    row = next((a for a in alerts(conn, mode) if a["submission_id"] == submission_id), None)
    if row is None or row["outcome"] != QUEUED:
        raise ValueError(f"{submission_id} has no queued alert in {mode} mode.")
    if last_result(conn, submission_id, mode) != "send_failed":
        raise ValueError(f"{submission_id} was not a failed send, so it is not sent again.")
    decision = AlertDecision(submission_id, row["lead_id"], QUEUED, row["score"], row["tier"],
                             row["detail"].get("reasons", []), row["detail"].get("flags", []), row["received_at"],
                             row["detail"].get("params"))
    result = combine(send_fn(decision.params))
    record_send_result(conn, decision, mode, dict(result, resend=True))
    return result
