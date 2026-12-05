"""The approval screen: a queue page and a case page with Approve, Edit and Reject.

The server recomputes every status from the saved data; nothing from a form decides a status or a refund.
Nothing is sent and no payment system is called: Approve only records a decision.
"""
import hashlib
import hmac
import logging
import os
import re
import secrets
import threading
from pathlib import Path
from functools import wraps

from flask import Flask, Response, abort, flash, redirect, render_template, request, send_file, session, url_for

from . import hosting, lead_views, store, whatsapp_360
from .lead_desk import process_leads
from .data import DATA_DIR
from .draft_checks import check_draft, check_subject
from .image_check import ATTACHMENT_TYPES, resolve_attachment
from .view import (CUSTOMER_FORM, DATA_FILES, REQUEST_ID, STATUS_LABEL, case_view, household_info, load_context,
                   queue_rows, snapshot, with_customer_requests)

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
    if code.startswith("subject:"):
        return "the subject line " + warning_text(code.split(":", 1)[1])
    if code.startswith("missing_item:"):
        return f"does not ask for the {code.split(':', 1)[1]}"
    if code.startswith("extra_item:"):
        return f"asks for the {code.split(':', 1)[1]}, which is not missing"
    return WARNING_LABEL.get(code, code)


def create_app(data_dir=None, db_path=None, ctx=None, secret=None, leads_db_path=None) -> Flask:
    app = Flask(__name__)
    hosted = hosting.is_hosted()
    demo_password = hosting.check_settings() if hosted else None  # refuses to start when unsafe (F8)
    app.config["SECRET_KEY"] = secret or os.environ.get("APP_SECRET") or secrets.token_hex(32)
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = hosted  # the hosted link is https only
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    injected = ctx is not None
    state = {"ctx": ctx or load_context(data_dir or DATA_DIR), "signature": None,
             "epoch": secrets.token_hex(8)}  # changes whenever the hosted demo database is replaced
    db_file = db_path or state["ctx"].data_dir / "app.sqlite"
    leads_db_file = leads_db_path or state["ctx"].data_dir / "leads.sqlite"

    def leads_db():
        return store.connect(leads_db_file)

    def live_leads_db():
        """The live file, read only when it exists (real sends are made from the command line only)."""
        live_file = leads_db_file.parent / "leads-live.sqlite"
        return store.connect(live_file) if live_file.exists() else None

    def current_ctx():
        """The saved sample data plus the requests sent from the customer form (F17)."""
        conn = db()
        rows = store.customer_requests(conn)
        conn.close()
        return with_customer_requests(file_ctx(), rows)

    def file_ctx():
        """The saved data as it is on disk now: reloaded whenever a data file changes."""
        if injected:
            return state["ctx"]
        base = state["ctx"].data_dir
        signature = tuple((n, (base / n).stat().st_mtime_ns if (base / n).exists() else 0) for n in DATA_FILES)
        if signature != state["signature"]:
            state["ctx"], state["signature"] = load_context(base), signature
        return state["ctx"]

    def seen_token(v, run) -> str:
        """What the person saw: this case and its exact message and receipt (round 3 #1), the data version,
        the case status and next step, the refund amount, and the demo run."""
        c = current_ctx()
        shown = "|".join([v.request_id, hashlib.sha256((v.request.get("body") or "").encode("utf-8")).hexdigest(),
                          v.request.get("receipt_file") or "", str((v.refund or {}).get("amount_usd", ""))])
        return hashlib.sha256(f"{shown}|{c.fingerprint}|{v.status}|{v.next_step}|{run}|{state['epoch']}".encode()
                              ).hexdigest()[:16]

    def db():
        return store.connect(db_file)

    def fresh_demo_database():
        """Hosted only (codex #6): replace the demo database, so nothing a visitor typed (messages, names,
        reasons, edited replies) outlives a reset or a restart. This computer's own log is never touched."""
        for suffix in ("", "-wal", "-shm", "-journal"):
            Path(str(db_file) + suffix).unlink(missing_ok=True)
        state["epoch"] = secrets.token_hex(8)  # forms opened before the reset no longer match

    if hosted:
        fresh_demo_database()

    def csrf_token() -> str:
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return session["csrf"]

    def check_csrf():
        sent, good = request.form.get("csrf", ""), session.get("csrf")
        if not good or not hmac.compare_digest(sent.encode("utf-8"), good.encode("utf-8")):
            log.warning("refused form: bad or missing token route=%s",  # round 3 #5: route pattern only
                        request.url_rule.rule if request.url_rule else "unknown page")
            abort(400)

    def remembered_name() -> str:
        """The name typed earlier in this browser, forgotten once the demo is reset or restarted (round 3 #3)."""
        return session.get("approver", "") if session.get("approver_epoch") == state["epoch"] else ""

    def approver_name() -> str:
        """The approver name from the form. Hosted: one 40-character cut used by every route."""
        raw = request.form.get("approver", "")
        return hosting.approver_name(raw) if hosted else raw

    app.jinja_env.globals.update(csrf_token=csrf_token, status_label=STATUS_LABEL, hosted=hosted,
                                 name_limit=hosting.NAME_LIMIT if hosted else store.MAX_NAME)

    @app.before_request
    def password_gate():
        """Hosted only: every page, form and file sits behind the browser's password box."""
        if hosted and not hosting.password_ok(request.headers.get("Authorization", ""), demo_password):
            if request.headers.get("Authorization"):
                # round 2 #4: the route pattern only (for example /case/<rid>), never the raw address or password
                log.warning("refused: wrong demo password route=%s",
                            request.url_rule.rule if request.url_rule else "unknown page")
            return Response("Password required.", 401, {"WWW-Authenticate": 'Basic realm="Puffy demo"'})
        return None

    @app.errorhandler(400)
    def expired(_):
        return render_template("message.html", title="Please reload the page",
                               text="This form has expired or was not sent from this page. "
                                    "Please go back, reload the page and try again. Nothing was saved."), 400

    @app.errorhandler(404)
    def not_found(_):
        return render_template("message.html", title="Not found", text="There is no such case or file."), 404

    def view_or_404(rid):
        v = case_view(current_ctx(), rid)
        if v is None:
            abort(404)
        return v

    @app.get("/")
    def queue():
        wanted = request.args.get("status", "")
        conn = db()
        decisions = store.all_decisions(conn)
        conn.close()
        rows = queue_rows(current_ctx())
        counts = {s: sum(r["status"] == s for r in rows) for s in STATUS_LABEL}
        shown = [r for r in rows if not wanted or r["status"] == wanted]
        return render_template("queue.html", rows=shown, counts=counts, wanted=wanted, decisions=decisions,
                               total=len(rows))

    @app.get("/case/<rid>")
    def case(rid):
        v = view_or_404(rid)
        conn = db()
        decision = store.get_decision(conn, rid)
        run = store.current_run(conn)
        conn.close()
        return render_template("case.html", v=v, decision=decision, edit=None,
                               approver=remembered_name(), seen=seen_token(v, run))

    @app.get("/receipt/<rid>")
    def receipt(rid):
        c = current_ctx()
        if not REQUEST_ID.match(rid) or rid not in c.requests:
            abort(404)
        path = resolve_attachment(c.data_dir, c.requests[rid].get("receipt_file"))
        if path is None:
            abort(404)
        return send_file(path, mimetype=ATTACHMENT_TYPES[path.suffix.lower()])

    def stale(rid, v):
        """True when the case changed since the person opened it (data updated or demo reset).
        A case that is already decided is left to the store, which reports who decided it."""
        conn = db()
        decided = store.get_decision(conn, rid) is not None
        run = store.current_run(conn)
        if not decided and request.form.get("seen", "") != seen_token(v, run):
            store.refuse(conn, rid, approver_name(),
                         "The case changed since it was opened (data updated or demo reset).",
                         dict(_versions(v, current_ctx()), status=v.status))
            conn.close()
            flash("This case changed since you opened it (the data was updated or the demo was reset). "
                  "Nothing was saved. Please review it again.", "warn")
            return True
        conn.close()
        return False

    def save(rid, v, action, *, final_subject=None, final_body=None, edited=False, warnings=None, reason=None):
        ctx = current_ctx()
        approver = approver_name()
        if (action == "approved" and v.request.get("source") == CUSTOMER_FORM
                and request.form.get("read_message") != "yes"):
            # codex #4: no AI read this message, so a person confirms reading it before any approval
            conn = db()
            store.refuse(conn, rid, approver, "The customer's message was not confirmed as read.",
                         dict(_versions(v, current_ctx()), action=action, status=v.status))
            conn.close()
            flash("Please tick \"I have read the customer's message\" first. Nothing was saved.", "error")
            return redirect(url_for("case", rid=rid))
        session["approver"] = approver.strip()[:store.MAX_NAME]
        session["approver_epoch"] = state["epoch"]
        if stale(rid, v):
            return redirect(url_for("case", rid=rid))
        refund = v.refund if (action == "approved" and v.status == "ready_for_approval") else None
        snap = snapshot(v, ctx, final_subject=final_subject, final_body=final_body, edited=edited,
                        edit_warnings=warnings)
        if action == "rejected":
            snap["reject_reason"] = (reason or "").strip()
        if v.request.get("source") == CUSTOMER_FORM and action == "approved":
            snap["message_read_confirmed"] = True  # round 3 #4: the tick is part of the audit record
        conn = db()
        try:
            d = store.decide(conn, rid, action, approver, v.status, snap, final_subject=final_subject,
                             final_body=final_body, edited=edited, reason=reason, refund=refund,
                             household=household_info(ctx, v) if refund else None)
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
        """The exact subject and reply, on the exact case state the person reviewed."""
        seen = request.form.get("seen", "")
        return hashlib.sha256(f"{rid}\0{seen}\0{subject}\0{body}".encode("utf-8")).hexdigest()

    def refuse_no_draft(v, rid):
        conn = db()
        store.refuse(conn, rid, approver_name(), "There is no draft to approve.",
                     dict(_versions(v, current_ctx()), action="approved", status=v.status))
        conn.close()
        flash("There is no draft for this case, so it cannot be approved. Reject it with a reason instead.", "error")
        return redirect(url_for("case", rid=rid))

    @app.post("/case/<rid>/check-edit")
    def check_edit(rid):
        """Step one of an edit: show the warnings. Saves nothing and leaves the decision open."""
        check_csrf()
        v = view_or_404(rid)
        if stale(rid, v):
            return redirect(url_for("case", rid=rid))
        subject, body = edited_text()
        codes = check_subject(subject) + (check_draft(body, v.brief) if v.brief else [])
        warnings = [warning_text(c) for c in codes]
        conn = db()
        decision = store.get_decision(conn, rid)
        conn.execute("BEGIN IMMEDIATE")  # the warning names and length only, never the edited text
        store.record_event(conn, "edit_checked", rid, approver_name(),
                           dict(_versions(v, current_ctx()), status=v.status, warnings=codes, edited_length=len(body)))
        conn.execute("COMMIT")
        conn.close()
        checked = dict(session.get("checked_edits", {}))
        checked[rid] = text_key(rid, subject, body)  # only this exact text can then be approved
        session["checked_edits"] = checked
        return render_template("case.html", v=v, decision=decision, approver=approver_name(),
                               seen=request.form.get("seen", ""),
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
        warnings = check_subject(subject) + (check_draft(body, v.brief) if v.brief else [])
        result = save(rid, v, "approved", final_subject=subject, final_body=body, edited=True, warnings=warnings)
        session.get("checked_edits", {}).pop(rid, None)
        session.modified = True
        return result

    def sample_customers():
        """F17: one entry per order that has a sample request: its demo date and its own receipt, if any."""
        c = file_ctx()
        customers = {}
        for rid in sorted(c.requests):
            r = c.requests[rid]
            order = c.orders.get(r["order_id"])
            if order is None or r["order_id"] in customers or not r.get("request_date"):
                continue
            customers[r["order_id"]] = {"order_id": r["order_id"], "request_date": r["request_date"],
                                        "first_name": order.customer_name.split()[0] if order.customer_name else "",
                                        "product": f"{order.model} {order.size}",
                                        "receipt_file": r.get("receipt_file") or ""}
        return customers

    def return_form(error=None, form=None, status=200):
        customers = sample_customers()
        receipts = [(c["order_id"], c["receipt_file"]) for c in customers.values() if c["receipt_file"]]
        return render_template("return_form.html", customers=list(customers.values()), receipts=receipts,
                               error=error, form=form or {},
                               form_token=f"{state['epoch']}-{secrets.token_urlsafe(18)}",
                               max_message=store.MAX_MESSAGE), status

    @app.get("/return")
    def start_return():
        return return_form()

    @app.post("/return")
    def send_return():
        """F17: a customer starts a return. Every field is checked here; nothing from the form decides a status."""
        check_csrf()
        form = {k: request.form.get(k, "") for k in ("order_id", "receipt", "receipt_other", "message", "form_token")}
        customers = sample_customers()
        customer = customers.get(form["order_id"])
        message = form["message"].strip()
        receipt_file = None
        if form["receipt"] == "own" and customer and customer["receipt_file"]:
            receipt_file = customer["receipt_file"]
        elif form["receipt"] == "other" and form["receipt_other"] in customers:
            receipt_file = customers[form["receipt_other"]]["receipt_file"] or None
        if customer is None:
            return return_form("Please choose one of the sample customers.", form, 400)
        if form["receipt"] != "none" and not receipt_file:
            return return_form("Please choose a receipt from the list, or No receipt.", form, 400)
        if "\x00" in form["message"]:  # codex #8: refused here, never a server error from the database
            return return_form("Your message contains a character we cannot accept. Please retype it.", None, 400)
        if not 1 <= len(message) <= store.MAX_MESSAGE:
            return return_form(f"Please write a message (1 to {store.MAX_MESSAGE} characters).", form, 400)
        if (not re.fullmatch(r"[A-Za-z0-9_-]{16,64}", form["form_token"])
                or not form["form_token"].startswith(state["epoch"] + "-")):  # round 2 #2: from before a reset
            return return_form("This form has expired. Please try again.", None, 400)
        conn = db()
        try:
            rid, created = store.add_customer_request(conn, customer["order_id"], customer["request_date"], message,
                                                      receipt_file, form["form_token"])
        except store.DemoFull:
            return return_form("The demo is full. Please ask the team to reset it.", form, 503)
        finally:
            conn.close()
        log.info("customer request saved request=%s order=%s new=%s", rid, customer["order_id"], created)
        if created:  # round 3 #4: every form request and its routing is logged with its checks, never the message
            v = case_view(current_ctx(), rid)
            conn = db()
            conn.execute("BEGIN IMMEDIATE")
            store.record_event(conn, "form_received", rid, None, dict(
                _versions(v, current_ctx()), status=v.status, next_step=v.next_step, reasons=v.reasons,
                missing=v.missing, review_flags=v.review_flags,
                handed_to_person=v.status == "needs_human",
                rule_results=[[r, ok] for r, ok, _ in v.rule_results]))
            conn.execute("COMMIT")
            conn.close()
        return redirect(url_for("return_sent", rid=rid))

    @app.get("/return/sent/<rid>")
    def return_sent(rid):
        c = current_ctx()
        r = c.requests.get(rid)
        if r is None or r.get("source") != CUSTOMER_FORM:
            abort(404)
        first = c.orders[r["order_id"]].customer_name.split()[0] if r["order_id"] in c.orders else ""
        return render_template("return_sent.html", rid=rid, first_name=first, order_id=r["order_id"])

    @app.get("/leads")
    def leads():
        tier = request.args.get("tier", "")
        tier = tier if tier in ("hot", "warm", "cold") else ""
        conn = leads_db()
        live = live_leads_db()
        view = lead_views.overview(file_ctx().data_dir, conn, tier, live)
        conn.close()
        if live:
            live.close()
        return render_template("leads.html", v=view)

    @app.get("/leads/<sid>")
    def lead(sid):
        conn = leads_db()
        live = live_leads_db()
        d = lead_views.detail(file_ctx().data_dir, conn, sid, live)
        conn.close()
        if live:
            live.close()
        if d is None:
            abort(404)
        return render_template("lead.html", d=d)

    @app.post("/leads/run-alerts")
    def run_alerts():
        """The dry-run alert check only: nothing is ever sent from the page."""
        check_csrf()
        data = lead_views.load(file_ctx().data_dir)
        settings = whatsapp_360.Settings.from_env()
        conn = leads_db()
        results = process_leads(conn, data["leads"], data["readings"], "dry_run",
                                lambda params: whatsapp_360.dry_run(params, settings))
        conn.close()
        new = sum(1 for _, is_new, _ in results if is_new)
        queued = sum(1 for d, is_new, _ in results if is_new and d.outcome == "queued")
        log.info("lead alert check (dry-run): submissions=%d new=%d queued=%d", len(results), new, queued)
        flash(f"Alert check done (dry-run, nothing sent): {len(results)} submissions, {new} new, "
              f"{queued} alerts queued.", "ok")
        return redirect(url_for("leads"))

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

    @app.post("/demo/reset")
    def demo_reset():
        """Hosted only: clear every decision and the dry-run lead alerts so the next visitor starts clean."""
        if not hosted:
            abort(404)
        check_csrf()
        conn = db()
        cleared = len(store.all_decisions(conn))
        conn.close()
        fresh_demo_database()
        leads_cleared = hosting.reset_lead_file(leads_db_file)
        log.info("hosted demo reset: decisions=%d leads_cleared=%s", cleared, leads_cleared)
        flash(f"Demo reset: {cleared} decision(s) cleared"
              + (" and the lead alerts cleared." if leads_cleared else ". The lead alerts could not be cleared."),
              "ok" if leads_cleared else "warn")
        return redirect(url_for("audit_log"))

    # codex #3 and #7, round 2 #1: every page and form post runs one at a time, so a reset can never fall
    # between reading a case and stamping its form, between a check and its write, or delete a file in use.
    demo_lock = threading.RLock()
    for rule in app.url_map.iter_rules():
        if rule.endpoint != "static":
            view = app.view_functions[rule.endpoint]

            @wraps(view)
            def locked(*args, _view=view, **kwargs):
                with demo_lock:
                    return _view(*args, **kwargs)
            locked.demo_locked = True
            app.view_functions[rule.endpoint] = locked
    return app


EVENT_LABEL = {"approved": "Approved", "rejected": "Rejected", "refused_already_decided": "Refused: already decided",
               "refused_invalid": "Refused: invalid", "edit_checked": "Edit checked", "demo_reset": "Demo reset",
               "form_received": "Request received from the form"}


def _versions(v, ctx) -> dict:
    """Versions for an event on a case: taken from the saved reading and draft, like the model names."""
    return {"reader_model": v.receipt["model"] if v.receipt else "no receipt reading",
            "reader_prompt_version": v.receipt["prompt_version"] if v.receipt else "no receipt reading",
            "writer_model": v.draft["model"] if v.draft else "no draft",
            "writer_prompt_version": v.draft["prompt_version"] if v.draft else "no draft",
            "policy_version": ctx.policy_version, "data_fingerprint": ctx.fingerprint}
