"""F6: versions, the append-only audit log, and the Audit log page."""
import copy
import re
import sqlite3

import pytest

from returndesk import draft_writer, receipt_reader, store
from returndesk.versions import policy_version, prompt_version
from returndesk.view import load_context
from returndesk.web import create_app


# versions
def test_a_prompt_version_changes_when_the_instructions_or_schema_change():
    base = prompt_version("Read the receipt.", {"a": 1})
    assert base == prompt_version("Read the receipt.", {"a": 1}) and len(base) == 8
    assert base != prompt_version("Read the receipt!", {"a": 1})
    assert base != prompt_version("Read the receipt.", {"a": 2})


def test_the_policy_version_changes_when_a_trial_window_changes_in_code(tmp_path):
    rules, code = tmp_path / "rules.md", tmp_path / "policy.py"
    rules.write_text("R1 ...")
    code.write_text('WINDOWS = {"new": (30, 365)}')
    before = policy_version([rules, code])
    code.write_text('WINDOWS = {"new": (30, 100)}')
    assert policy_version([rules, code]) != before


def test_the_saved_files_carry_the_current_prompt_versions():
    ctx = load_context()
    assert {r["prompt_version"] for r in ctx.extractions.values()} == {receipt_reader.prompt_version()}
    assert {r["prompt_version"] for r in ctx.drafts.values()} == {draft_writer.prompt_version()}


# store
@pytest.fixture
def conn(tmp_path):
    return store.connect(tmp_path / "app.sqlite")


SNAP = {"status": "ready_for_approval", "reader_model": "m1", "reader_prompt_version": "r1",
        "writer_model": "m2", "writer_prompt_version": "w1", "policy_version": "p1", "data_fingerprint": "d1"}
REFUND = {"order_id": "ORD-1", "amount_usd": 100, "financed": "no"}


def approve(conn, approver="Sam"):
    return store.decide(conn, "REQ-020", "approved", approver, "ready_for_approval", dict(SNAP),
                        final_subject="s", final_body="Hi", refund=REFUND,
                        household={"order_ids": ["ORD-1"], "prior": 0})


def test_an_approve_writes_one_decision_event_with_the_snapshot_and_versions(conn):
    approve(conn)
    events = store.audit_events(conn)
    assert [e["event"] for e in events] == ["approved"]
    e = events[0]
    assert e["approver"] == "Sam" and e["detail"]["refund_ready"] is True
    assert e["detail"]["writer_prompt_version"] == "w1" and e["detail"]["policy_version"] == "p1"
    assert e["snapshot"]["final_body"] == "Hi"


def test_a_second_click_is_logged_as_refused_and_changes_nothing(conn):
    approve(conn)
    with pytest.raises(store.AlreadyDecided):
        approve(conn, approver="Robin")
    events = store.audit_events(conn)
    assert [e["event"] for e in events] == ["refused_already_decided", "approved"]
    assert events[0]["detail"]["existing_approver"] == "Sam" and len(store.refund_rows(conn)) == 1


def test_an_invalid_form_is_logged_without_the_edited_text_and_long_text_is_cut(conn):
    with pytest.raises(store.InvalidDecision):
        store.decide(conn, "REQ-009", "approved", "x" * 80, "needs_info", dict(SNAP, edit_warnings=["amount"]),
                     final_body="SECRET EDIT", edited=True)
    e = store.audit_events(conn)[0]
    assert e["event"] == "refused_invalid" and len(e["approver"]) == 60
    assert "SECRET EDIT" not in str(e) and e["detail"]["edited_length"] == 11 and e["detail"]["warnings"] == ["amount"]
    store.refuse(conn, "REQ-001", "Sam", "r" * 1000)
    assert len(store.audit_events(conn)[0]["detail"]["reason"]) == 300


def test_the_log_cannot_be_updated_or_deleted_with_sql(conn):
    approve(conn)
    for sql in ("UPDATE audit_events SET approver = 'Eve'", "DELETE FROM audit_events"):
        with pytest.raises(sqlite3.DatabaseError):
            conn.execute(sql)
    assert store.audit_events(conn)[0]["approver"] == "Sam"


def test_a_demo_reset_keeps_the_history_and_starts_a_new_run(conn):
    approve(conn)
    assert store.reset(conn, {"policy_version": "p1"}) == 1
    assert store.get_decision(conn, "REQ-020") is None
    approve(conn)
    events = store.audit_events(conn)
    assert [(e["event"], e["run"]) for e in events] == [("approved", 2), ("demo_reset", 1), ("approved", 1)]
    assert events[1]["approver"] is None and events[1]["detail"]["cleared_decisions"] == 1


# the page
@pytest.fixture(scope="module")
def base_ctx():
    return load_context()


@pytest.fixture
def web(base_ctx, tmp_path):
    ctx = copy.deepcopy(base_ctx)
    db = tmp_path / "app.sqlite"
    app = create_app(ctx=ctx, db_path=db, secret="test")
    return app.test_client(), ctx, db


def post(client, url, rid, **form):
    html = client.get(f"/case/{rid}").get_data(as_text=True)
    found = re.search(r'name="csrf" value="([^"]+)"', html)
    if found:
        form.setdefault("csrf", found.group(1))
    else:
        with client.session_transaction() as sess:
            form.setdefault("csrf", sess["csrf"])
    seen = re.search(r'name="seen" value="([^"]*)"', html)
    if seen:
        form.setdefault("seen", seen.group(1))
    return client.post(url, data=form, follow_redirects=True)


def test_after_one_approve_the_log_shows_one_row_with_every_field(web):
    client, ctx, _ = web
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Demo Agent")
    html = client.get("/log").get_data(as_text=True)
    assert html.count('<tr class="ev approved">') == 1
    for text in ("Demo Agent", "ready for approval", "claude-haiku-5-5", receipt_reader.prompt_version(),
                 "claude-sonnet-5-5", draft_writer.prompt_version(), ctx.policy_version, "Rule results",
                 "R1", "Refund packet", ctx.drafts["REQ-020"]["body"][:30]):
        assert text in html, text
    assert '<td>yes</td>' in html


def test_case_events_take_the_saved_prompt_version_not_the_code(web):
    client, ctx, db = web
    ctx.drafts["REQ-020"]["prompt_version"] = "old12345"
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam")
    e = store.audit_events(store.connect(db))[0]
    assert e["detail"]["writer_prompt_version"] == "old12345"
    del ctx.drafts["REQ-011"]["prompt_version"]
    post(client, "/case/REQ-011/approve", "REQ-011", approver="Sam")
    assert store.audit_events(store.connect(db))[0]["detail"]["writer_prompt_version"] == "not recorded"


def test_refusals_and_edit_checks_appear_in_the_log(web):
    client, ctx, _ = web
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam")
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Robin")
    del ctx.drafts["REQ-009"]
    post(client, "/case/REQ-009/approve", "REQ-009", approver="Sam")
    body = ctx.drafts["REQ-011"]["body"] + " $100 tomorrow"
    post(client, "/case/REQ-011/check-edit", "REQ-011", approver="Sam", subject="s", body=body)
    html = client.get("/log").get_data(as_text=True)
    assert "Refused: already decided" in html and "There is no draft to approve." in html
    assert "Edit checked" in html and "amount, timing_promise" in html
    assert "$100 tomorrow" not in html  # an edit that was only checked is not stored


def test_a_no_receipt_reject_shows_no_receipt_reading(web):
    client, _, _ = web
    post(client, "/case/REQ-001/reject", "REQ-001", approver="Sam", reason="Waiting for the receipt")
    html = client.get("/log").get_data(as_text=True)
    assert "Reader: no receipt reading · no receipt reading" in html and "Waiting for the receipt" in html


def test_rows_before_a_reset_are_grouped_under_an_earlier_run(web):
    client, _, db = web
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam")
    store.reset(store.connect(db), {"policy_version": "p"})
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam")
    html = client.get("/log").get_data(as_text=True)
    assert html.index("Current demo run") < html.index("Earlier demo run")
    assert html.count('<tr class="ev approved">') == 2 and "Demo reset" in html
    reset_row = html[html.index('<tr class="ev demo_reset">'):]
    assert "<td>n/a</td>" in reset_row[:600]


def test_names_in_the_log_are_shown_as_text(web):
    client, _, _ = web
    post(client, "/case/REQ-020/approve", "REQ-020", approver="<b>Eve</b>")
    html = client.get("/log").get_data(as_text=True)
    assert "<b>Eve</b>" not in html and "&lt;b&gt;Eve&lt;/b&gt;" in html


def test_an_empty_log_says_so(web):
    client, _, _ = web
    assert "Nothing has been recorded yet" in client.get("/log").get_data(as_text=True)
