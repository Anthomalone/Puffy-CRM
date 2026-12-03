"""The approval screen: a queue page and a case page with Approve, Edit and Reject.

The server recomputes every status from the saved data; nothing from a form decides a status or a refund.
Nothing is sent and no payment system is called: Approve only records a decision.
"""
import hashlib
import hmac
import logging
import os
import secrets

from flask import Flask, abort, flash, redirect, render_template, request, send_file, session, url_for

from . import policy, store
from .data import DATA_DIR
from .draft_checks import check_draft
from .view import REQUEST_ID, STATUS_LABEL, case_view, load_context, queue_rows, snapshot

log = logging.getLogger("returndesk.web")

MAX_SUBJECT, MAX_BODY = 200, 5000
WARNING_LABEL = {
    "amount": "mentions an amount of money", "timing_promise": "promises a time or a day",
    "refund_promise": "promises or confirms a refund", "denial": "reads like a denial",
    "internal_code": "contains an internal code", "length": "is shorter than 30 or longer than 180 words",
    "signature": "does not end with the Puffy Support Team signature",
    "earliest_date": "does not give the earliest date", "retailer_pointer": "does not point to the retailer",
    "review_wording": "does not say the support team will review the request",
}


def warning_text(code: str) -> str:
    if code.startswith("missing_item:"):
        return f"does not ask for the {code.split(':', 1)[1]}"
    if code.startswith("extra_item:"):
        return f"asks for the {code.split(':', 1)[1]}, which is not missing"
    return WARNING_LABEL.get(code, code)


def create_app(data_dir=None, db_path=None, ctx=None, secret=None) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = secret or os.environ.get("APP_SECRET") or secrets.token_hex(32)
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    ctx = ctx or load_context(data_dir or DATA_DIR)
    db_file = db_path or ctx.data_dir / "app.sqlite"
    app.config["CTX"] = ctx

    def db():
        return store.connect(db_file)

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    def check_csrf():
        sent, good = request.form.get("csrf", ""), session.get("csrf")
        if not good or not hmac.compare_digest(sent.encode("utf-8"), good.encode("utf-8")):
            log.warning("refused form: bad or missing token route=%s", request.path)  # never the token or form
            abort(400)

    app.jinja_env.globals.update(csrf_token=csrf_token, status_label=STATUS_LABEL)

    @app.errorhandler(400)
    def expired(_):
        return render_template("message.html", title="Please reload the page",
                               text="This form has expired or was not sent from this page. "
                                    "Please go back, reload the page and try again. Nothing was saved."), 400

    @app.errorhandler(404)
    def not_found(_):
        return render_template("message.html", title="Not found", text="There is no such case or file."), 404

    def view_or_404(rid):
        v = case_view(ctx, rid)
        if v is None:
            abort(404)
        return v

    @app.get("/")
    def queue():
        wanted = request.args.get("status", "")
        conn = db()
        decisions = store.all_decisions(conn)
        conn.close()
        rows = queue_rows(ctx)
        counts = {s: sum(r["status"] == s for r in rows) for s in STATUS_LABEL}
        shown = [r for r in rows if not wanted or r["status"] == wanted]
        return render_template("queue.html", rows=shown, counts=counts, wanted=wanted, decisions=decisions,
                               total=len(rows))

    @app.get("/case/<rid>")
    def case(rid):
        v = view_or_404(rid)
        conn = db()
        decision = store.get_decision(conn, rid)
        conn.close()
        return render_template("case.html", v=v, decision=decision, edit=None,
                               approver=session.get("approver", ""))

    @app.get("/receipt/<rid>")
    def receipt(rid):
        if not REQUEST_ID.match(rid) or rid not in ctx.requests or not ctx.requests[rid].get("receipt_file"):
            abort(404)
        folder = (ctx.data_dir / "receipts").resolve()
        path = (ctx.data_dir / ctx.requests[rid]["receipt_file"]).resolve()
        if path.parent != folder or not path.is_file():
            abort(404)
        return send_file(path, mimetype="image/png")

    def save(rid, v, action, *, final_subject=None, final_body=None, edited=False, warnings=None, reason=None):
        approver = request.form.get("approver", "")
        session["approver"] = approver.strip()[:store.MAX_NAME]
        refund = v.refund if (action == "approved" and v.status == "ready_for_approval") else None
        if refund:
            over = household_over_limit(v)
            if over:  # R4 at queue time: count refunds already queued for the same household
                conn = db()
                store.refuse(conn, rid, approver, over, dict(_versions(v, ctx), action=action, status=v.status))
                conn.close()
                flash(over + " Nothing was queued. Reject it with a reason, or ask a lead.", "error")
                return redirect(url_for("case", rid=rid))
        snap = snapshot(v, ctx, final_subject=final_subject, final_body=final_body, edited=edited,
                        edit_warnings=warnings)
        if action == "rejected":
            snap["reject_reason"] = (reason or "").strip()
        conn = db()
        try:
            d = store.decide(conn, rid, action, approver, v.status, snap, final_subject=final_subject,
                             final_body=final_body, edited=edited, reason=reason, refund=refund)
            log.info("decision request=%s action=%s status=%s refund_ready=%s", rid, action, v.status,
                     d["refund_ready"])
            if d["refund_ready"]:
                flash("Approved. The refund is marked ready for Finance (nothing was paid or sent).", "ok")
            elif action == "approved":
                flash("Approved. The reply is approved to send (nothing was sent). No refund is queued.", "ok")
            else:
                flash("Rejected. Nothing is queued.", "ok")
        except store.AlreadyDecided as err:
            e = err.existing
            flash(f"Already decided ({e['action']}) by {e['approver']} at {e['decided_at']}. Nothing changed.", "warn")
        except store.InvalidDecision as err:
            flash(str(err), "error")
        finally:
            conn.close()
        return redirect(url_for("case", rid=rid))

    def household_over_limit(v):
        rows = ctx.order_rows
        household = rows.get(v.request["order_id"], {}).get("household_id")
        if not household or v.order is None or v.order.prior_returns is None:
            return "The household could not be identified (R4)."
        conn = db()
        queued = [r for r in store.refund_rows(conn)
                  if rows.get(r["order_id"], {}).get("household_id") == household and r["request_id"] != v.request_id]
        conn.close()
        if v.order.prior_returns + len(queued) >= policy.MAX_PRIOR_RETURNS:
            return (f"This household already has {v.order.prior_returns} earlier returns and {len(queued)} refund(s) "
                    f"queued here, so this would pass the limit of {policy.MAX_PRIOR_RETURNS} (R4).")
        return None

    @app.post("/case/<rid>/approve")
    def approve(rid):
        check_csrf()
        v = view_or_404(rid)
        if v.draft is None:
            return refuse_no_draft(v, rid)
        return save(rid, v, "approved", final_subject=v.draft["subject"], final_body=v.draft["body"])

    @app.post("/case/<rid>/reject")
    def reject(rid):
        check_csrf()
        v = view_or_404(rid)
        return save(rid, v, "rejected", reason=request.form.get("reason", ""))

    def edited_text():
        return (request.form.get("subject", "")[:MAX_SUBJECT], request.form.get("body", "")[:MAX_BODY])

    def text_key(rid, subject, body) -> str:
        return hashlib.sha256(f"{rid}\0{subject}\0{body}".encode("utf-8")).hexdigest()

    def refuse_no_draft(v, rid):
        conn = db()
        store.refuse(conn, rid, request.form.get("approver", ""), "There is no draft to approve.",
                     dict(_versions(v, ctx), action="approved", status=v.status))
        conn.close()
        flash("There is no draft for this case, so it cannot be approved. Reject it with a reason instead.", "error")
        return redirect(url_for("case", rid=rid))

    @app.post("/case/<rid>/check-edit")
    def check_edit(rid):
        """Step one of an edit: show the warnings. Saves nothing and leaves the decision open."""
        check_csrf()
        v = view_or_404(rid)
        subject, body = edited_text()
        codes = check_draft(body, v.brief) if v.brief else []
        warnings = [warning_text(c) for c in codes]
        conn = db()
        decision = store.get_decision(conn, rid)
        conn.execute("BEGIN IMMEDIATE")  # the warning names and length only, never the edited text
        store.record_event(conn, "edit_checked", rid, request.form.get("approver", ""),
                           dict(_versions(v, ctx), status=v.status, warnings=codes, edited_length=len(body)))
        conn.execute("COMMIT")
        conn.close()
        checked = dict(session.get("checked_edits", {}))
        checked[rid] = text_key(rid, subject, body)  # only this exact text can then be approved
        session["checked_edits"] = checked
        return render_template("case.html", v=v, decision=decision, approver=request.form.get("approver", ""),
                               edit={"subject": subject, "body": body, "warnings": warnings, "checked": True})

    @app.post("/case/<rid>/approve-edited")
    def approve_edited(rid):
        """Step two of an edit: the person has seen the warnings and approves the edited reply."""
        check_csrf()
        v = view_or_404(rid)
        if v.draft is None:  # the same rule as a plain Approve
            return refuse_no_draft(v, rid)
        subject, body = edited_text()
        if session.get("checked_edits", {}).get(rid) != text_key(rid, subject, body):
            # This exact text was not checked: show the warnings first, save nothing.
            flash("The reply changed since it was last checked. Review the warnings below, then approve.", "warn")
            return check_edit(rid)
        warnings = check_draft(body, v.brief) if v.brief else []
        result = save(rid, v, "approved", final_subject=subject, final_body=body, edited=True, warnings=warnings)
        session.get("checked_edits", {}).pop(rid, None)
        session.modified = True
        return result

    @app.get("/log")
    def audit_log():
        conn = db()
        events = store.audit_events(conn)
        run = store.current_run(conn)
        conn.close()
        runs = {}
        for e in events:
            runs.setdefault(e["run"], []).append(e)
        resets = {e["run"]: e["at"] for e in events if e["event"] == "demo_reset"}
        return render_template("log.html", runs=sorted(runs.items(), reverse=True), current=run, resets=resets,
                               labels=EVENT_LABEL, total=len(events))

    return app


EVENT_LABEL = {"approved": "Approved", "rejected": "Rejected", "refused_already_decided": "Refused: already decided",
               "refused_invalid": "Refused: invalid", "edit_checked": "Edit checked", "demo_reset": "Demo reset"}


def _versions(v, ctx) -> dict:
    """Versions for an event on a case: taken from the saved reading and draft, like the model names."""
    return {"reader_model": v.receipt["model"] if v.receipt else "no receipt reading",
            "reader_prompt_version": v.receipt["prompt_version"] if v.receipt else "no receipt reading",
            "writer_model": v.draft["model"] if v.draft else "no draft",
            "writer_prompt_version": v.draft["prompt_version"] if v.draft else "no draft",
            "policy_version": ctx.policy_version, "data_fingerprint": ctx.fingerprint}
