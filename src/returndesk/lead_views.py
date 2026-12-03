"""What the Leads page shows, built from the saved data with no model call.

Scores are recomputed by code each time and compared with the score saved on the alert, because a decided
alert is never rewritten. Live alerts are shown once any exist, otherwise dry-run alerts.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from .lead_alerts import QUEUED, clean_name, clean_phone
from .lead_chat_rules import CHAT_ONLY, SCORE_ATTEMPT, UNREAD, checked_reading, load_readings, score_with_chat
from .lead_rules import SOURCE_LABEL
from .lead_store import alert_log, alerts, setup
from .leads import load_leads
from .whatsapp_360 import TEMPLATE_STATUS, fill_template

SUBMISSION_ID = re.compile(r"^S-\d{3}$")
OUTCOME_LABEL = {"skipped_duplicate": "Duplicate within 24 h", "skipped_not_hot": "Not hot",
                 "skipped_chat_only": "Hot only from the chat: review first",
                 "skipped_chat_unread": "Chat not read: review first", "skipped_bad_data": "Bad data: not checked",
                 "skipped_score_attempt": "Score attempt: no alert", "skipped_bad_phone": "Bad phone: no alert"}
RESULT_LABEL = {"dry_run": "Alert queued (dry-run)", "sent": "Sent", "send_failed": "Send failed",
                "sent_partial": "Sent to some numbers only", "send_unknown": "Delivery unknown: check 360dialog",
                "send_started": "Sending, or interrupted", None: "Alert queued"}
REVIEW_RESULTS = {"send_failed": "WhatsApp send failed", "send_unknown": "Delivery unknown: check 360dialog",
                  "sent_partial": "Sent to some numbers only", "send_started": "Send interrupted or still running"}
FLAG_LABEL = {"review_chat_unclear": "chat unclear", "review_score_attempt": "score attempt", "support": "support",
              "review_chat_only_hot": "hot only from the chat", "review_chat_unread": "chat not read"}
ACTIONS = [("quiz_completed", "Completed the quiz"), ("cart_added", "Added a mattress to the cart"),
           ("checkout_started", "Started checkout"), ("callback_requested", "Asked for a call-back"),
           ("comparison_viewed", "Viewed the comparison page"), ("financing_viewed", "Viewed the financing page")]


def load(data_dir: Path) -> dict:
    """Leads and chat readings; missing files give empty data and a note, never an error."""
    notes = []
    try:
        leads = load_leads(data_dir)
    except FileNotFoundError:
        leads = []
    readings, problem = load_readings(data_dir / "lead_chats.json")
    if problem and any(lead.chat_message.strip() for lead in leads):
        notes.append(f"Chat readings: {problem}, so chats show as not read and hot leads with a chat are "
                     "held for review.")
    if not leads:
        notes.append("No leads yet.")
    return {"leads": leads, "readings": readings, "notes": notes}


def shown_mode(conn) -> str:
    return "live" if any(a["mode"] == "live" for a in alerts(conn)) else "dry_run"


def pick(dry_conn, live_conn):
    """Live alerts are shown once any exist (in the live file), otherwise the dry-run ones."""
    if live_conn is not None:
        setup(live_conn)
        if alerts(live_conn, "live"):
            return live_conn
    return dry_conn


def status(alert) -> str:
    if alert is None:
        return "Not checked yet"
    if alert["outcome"] == QUEUED:
        return RESULT_LABEL.get(alert["last_result"], "Alert queued")
    return OUTCOME_LABEL.get(alert["outcome"], alert["outcome"])


def review_reason(lead, score, alert):
    if SCORE_ATTEMPT in score.flags:
        return "Chat tries to change the score"
    if CHAT_ONLY in score.flags:
        return "Hot only because of the chat: check before calling"
    if UNREAD in score.flags and score.score >= 7:
        return "Chat could not be read: check it before calling"
    if clean_phone(lead.phone) is None:
        return "Phone number is not valid"
    if alert and alert["outcome"] == QUEUED and alert["last_result"] in REVIEW_RESULTS:
        return REVIEW_RESULTS[alert["last_result"]]
    if alert and alert["outcome"] == "skipped_bad_data":
        return "Data could not be checked: " + alert["detail"].get("reason", "")
    return None


def _when(lead):
    try:
        return datetime.strptime(lead.received_at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return datetime.min


def overview(data_dir: Path, conn, tier: str = "", live_conn=None) -> dict:
    setup(conn)
    conn = pick(conn, live_conn)
    data = load(data_dir)
    mode = shown_mode(conn)
    by_sid = {a["submission_id"]: a for a in alerts(conn, mode)}
    rows, review = [], []
    for lead in data["leads"]:
        score = score_with_chat(lead, data["readings"])
        alert = by_sid.get(lead.submission_id)
        saved = alert["score"] if alert else None
        row = {"submission_id": lead.submission_id, "lead_id": lead.lead_id, "first_name": lead.first_name or "-",
               "source": SOURCE_LABEL.get(lead.source, SOURCE_LABEL["unknown"]), "score": score.score,
               "tier": score.tier, "top_reason": score.reasons[0] if score.reasons else "no points",
               "flags": [FLAG_LABEL.get(f, f) for f in score.flags], "status": status(alert),
               "saved_score": saved, "changed": saved is not None and saved != score.score, "_when": _when(lead)}
        rows.append(row)
        reason = review_reason(lead, score, alert)
        if reason:
            review.append({"submission_id": lead.submission_id, "first_name": row["first_name"], "reason": reason})
    rows.sort(key=lambda r: r["_when"], reverse=True)
    rows.sort(key=lambda r: r["score"], reverse=True)  # stable: equal scores stay newest first
    counts = {"submissions": len(rows), "leads": len({r["lead_id"] for r in rows}),
              "hot": sum(r["tier"] == "hot" for r in rows), "warm": sum(r["tier"] == "warm" for r in rows),
              "cold": sum(r["tier"] == "cold" for r in rows),
              "alerts": sum(1 for a in by_sid.values() if a["outcome"] == QUEUED), "checked": len(by_sid)}
    shown = [r for r in rows if not tier or r["tier"] == tier]
    return {"rows": shown, "review": review, "counts": counts, "mode": mode, "notes": data["notes"], "tier": tier}


def detail(data_dir: Path, conn, submission_id: str, live_conn=None):
    if not SUBMISSION_ID.match(submission_id or ""):
        return None
    setup(conn)
    conn = pick(conn, live_conn)
    data = load(data_dir)
    lead = next((x for x in data["leads"] if x.submission_id == submission_id), None)
    if lead is None:
        return None
    score = score_with_chat(lead, data["readings"])
    mode = shown_mode(conn)
    alert = next((a for a in alerts(conn, mode) if a["submission_id"] == submission_id), None)
    checked = checked_reading(lead, data["readings"].get(submission_id))  # never show an unchecked reading
    reading = ({"intent": checked.intent, "confidence": checked.confidence,
                "model": data["readings"][submission_id].get("model", "")} if checked else None)
    params = list(alert["detail"].get("params") or []) if alert else None
    if params and len(params) == 7:  # the saved copy is masked: the preview takes name and phone from the lead
        params[0], params[5] = clean_name(lead.first_name), clean_phone(lead.phone) or "-"
    return {
        "lead": lead, "source": SOURCE_LABEL.get(lead.source, SOURCE_LABEL["unknown"]),
        "actions": [label for name, label in ACTIONS if getattr(lead, name)]
        + ([f"Viewed {lead.product_page_views} product pages"] if lead.product_page_views else []),
        "reading": reading, "score": score, "points": [(p.rule, p.label, p.points) for p in score.points],
        "flags": [FLAG_LABEL.get(f, f) for f in score.flags], "alert": alert, "status": status(alert),
        "changed": alert is not None and alert["score"] != score.score, "mode": mode,
        "message": fill_template(params) if params else None, "template_status": TEMPLATE_STATUS,
        "log": [e for e in alert_log(conn) if e["submission_id"] == submission_id and e["mode"] == mode],
        "review_reason": review_reason(lead, score, alert), "notes": data["notes"],
    }
