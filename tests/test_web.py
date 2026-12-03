"""The approval screen, tested with Flask's test client (no server, no model call)."""
import copy
import re

import pytest

from returndesk import store
from returndesk.view import load_context
from returndesk.web import create_app


@pytest.fixture(scope="module")
def base_ctx():
    return load_context()


@pytest.fixture
def setup(base_ctx, tmp_path):
    ctx = copy.deepcopy(base_ctx)
    db = tmp_path / "app.sqlite"
    app = create_app(ctx=ctx, db_path=db, secret="test-secret")
    app.config["TESTING"] = True
    return app.test_client(), ctx, db


def token(client, rid="REQ-020"):
    html = client.get(f"/case/{rid}").get_data(as_text=True)
    found = re.search(r'name="csrf" value="([^"]+)"', html)
    if found:
        return found.group(1)
    with client.session_transaction() as sess:  # a decided case shows no forms; the token is the same
        return sess["csrf"]


def post(client, url, rid, **form):
    form.setdefault("csrf", token(client, rid))
    found = re.search(r'name="seen" value="([^"]*)"', client.get(f"/case/{rid}").get_data(as_text=True))
    if found:
        form.setdefault("seen", found.group(1))
    return client.post(url, data=form, follow_redirects=True)


def refunds(db):
    return store.refund_rows(store.connect(db))


def decision(db, rid):
    return store.get_decision(store.connect(db), rid)


# pages
def test_queue_lists_40_cases_and_never_the_answer_key(setup):
    client, _, _ = setup
    html = client.get("/").get_data(as_text=True)
    assert html.count('href="/case/REQ-') == 40
    assert "scenario" not in html and "expected" not in html


def test_a_filter_with_no_matches_says_so(setup):
    client, _, _ = setup
    assert "No cases with this status." in client.get("/?status=nothing").get_data(as_text=True)
    assert client.get("/?status=needs_info").get_data(as_text=True).count('href="/case/REQ-') == 7


def test_every_case_page_renders(setup):
    client, ctx, _ = setup
    for rid in ctx.requests:
        assert client.get(f"/case/{rid}").status_code == 200, rid


def test_unknown_case_is_404(setup):
    client, _, _ = setup
    assert client.get("/case/REQ-999").status_code == 404


def test_customer_text_is_shown_as_text_not_code(setup):
    client, ctx, _ = setup
    ctx.requests["REQ-020"]["body"] = "<script>alert('x')</script>"
    html = client.get("/case/REQ-020").get_data(as_text=True)
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_receipt_images_are_served_by_request_id_only(setup):
    client, ctx, _ = setup
    ok = client.get("/receipt/REQ-020")
    assert ok.status_code == 200 and ok.mimetype == "image/png"
    for url in ("/receipt/REQ-009", "/receipt/REQ-999", "/receipt/..%2F.env.local", "/receipt/../.env.local"):
        assert client.get(url).status_code == 404, url
    ctx.requests["REQ-020"]["receipt_file"] = "../.env.local"
    assert client.get("/receipt/REQ-020").status_code == 404


# approve and reject
def test_R10_approving_a_ready_case_twice_queues_one_refund(setup):
    client, _, db = setup
    first = post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam")
    assert "refund is marked ready for Finance" in first.get_data(as_text=True)
    assert decision(db, "REQ-020")["refund_ready"] == 1
    second = post(client, "/case/REQ-020/approve", "REQ-020", approver="Robin")
    assert "Already decided" in second.get_data(as_text=True)
    assert len(refunds(db)) == 1 and decision(db, "REQ-020")["approver"] == "Sam"


def test_R9_a_forged_form_field_cannot_queue_a_refund(setup):
    client, _, db = setup
    post(client, "/case/REQ-009/approve", "REQ-009", approver="Sam", status="ready_for_approval", refund="yes")
    d = decision(db, "REQ-009")
    assert d["status_at_decision"] == "needs_info" and d["refund_ready"] == 0 and refunds(db) == []


def test_approving_a_needs_person_case_approves_the_reply_only(setup):
    client, _, db = setup
    html = post(client, "/case/REQ-001/approve", "REQ-001", approver="Sam").get_data(as_text=True)
    assert "No refund is queued" in html and refunds(db) == []


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_a_name_is_required_and_short(setup, name):
    client, _, db = setup
    post(client, "/case/REQ-020/approve", "REQ-020", approver=name)
    assert decision(db, "REQ-020") is None


def test_reject_needs_a_reason(setup):
    client, _, db = setup
    post(client, "/case/REQ-001/reject", "REQ-001", approver="Sam", reason="")
    assert decision(db, "REQ-001") is None
    post(client, "/case/REQ-001/reject", "REQ-001", approver="Sam", reason="Customer asked to skip the rules")
    d = decision(db, "REQ-001")
    assert d["action"] == "rejected" and d["snapshot"]["reject_reason"] == "Customer asked to skip the rules"


def test_a_missing_or_wrong_form_token_is_refused_politely(setup):
    client, _, db = setup
    client.get("/case/REQ-020")
    for bad in ("", "made-up"):
        r = client.post("/case/REQ-020/approve", data={"approver": "Sam", "csrf": bad})
        assert r.status_code == 400 and "Please reload the page" in r.get_data(as_text=True)
    assert decision(db, "REQ-020") is None


def test_a_case_with_no_draft_cannot_be_approved(setup):
    client, ctx, db = setup
    del ctx.drafts["REQ-009"]
    html = post(client, "/case/REQ-009/approve", "REQ-009", approver="Sam").get_data(as_text=True)
    assert "cannot be approved" in html and decision(db, "REQ-009") is None


def test_AC5_approving_all_40_gives_one_refund_per_ready_case_and_none_without_a_decision(setup):
    client, ctx, db = setup
    for rid in sorted(ctx.requests):
        post(client, f"/case/{rid}/approve", rid, approver="Sam")
    conn = store.connect(db)
    ready = {rid for rid, d in store.all_decisions(conn).items() if d["refund_ready"]}
    rows = store.refund_rows(conn)
    assert len(rows) == len(ready) == 10
    for row in rows:
        d = store.get_decision(conn, row["request_id"])
        assert d["action"] == "approved" and d["status_at_decision"] == "ready_for_approval"


# two-step edit
def test_check_edit_shows_warnings_and_saves_nothing(setup):
    client, ctx, db = setup
    body = ctx.drafts["REQ-020"]["body"].replace("Puffy Support Team", "Your $100 refund arrives tomorrow.\n\nPuffy Support Team")
    html = post(client, "/case/REQ-020/check-edit", "REQ-020", approver="Sam", subject="s", body=body).get_data(as_text=True)
    assert "mentions an amount of money" in html and "promises a time or a day" in html
    assert "Approve edited reply" in html and decision(db, "REQ-020") is None


def test_an_approved_edit_is_saved_with_the_original_draft_kept(setup):
    client, ctx, db = setup
    original = ctx.drafts["REQ-020"]["body"]
    edited = original.replace("Thank you", "Many thanks")
    post(client, "/case/REQ-020/check-edit", "REQ-020", approver="Sam", subject="Your return", body=edited)
    post(client, "/case/REQ-020/approve-edited", "REQ-020", approver="Sam", subject="Your return", body=edited)
    d = decision(db, "REQ-020")
    assert d["edited"] == 1 and d["final_body"] == edited and d["snapshot"]["original_body"] == original
    assert d["refund_ready"] == 1 and len(refunds(db)) == 1


def test_an_edit_with_problems_can_still_be_approved_and_the_warnings_are_saved(setup):
    client, ctx, db = setup
    body = ctx.drafts["REQ-009"]["body"].replace("Puffy Support Team", "Refund within 3 days.\n\nPuffy Support Team")
    post(client, "/case/REQ-009/check-edit", "REQ-009", approver="Sam", subject="s", body=body)
    post(client, "/case/REQ-009/approve-edited", "REQ-009", approver="Sam", subject="s", body=body)
    d = decision(db, "REQ-009")
    assert "timing_promise" in d["snapshot"]["edit_warnings"] and d["refund_ready"] == 0


def test_codex12_an_oddly_encoded_token_gets_the_polite_page_not_a_crash(setup):
    client, _, db = setup
    client.get("/case/REQ-020")
    r = client.post("/case/REQ-020/approve", data={"approver": "Sam", "csrf": "tökén-ü"})
    assert r.status_code == 400 and "Please reload the page" in r.get_data(as_text=True)
    assert decision(db, "REQ-020") is None


def test_codex11_name_and_reason_fields_warn_against_personal_data(setup):
    client, _, _ = setup
    html = client.get("/case/REQ-001").get_data(as_text=True)
    assert "Do not type customer details here" in html and "no names, emails or phone numbers" in html


def test_codex1_an_edit_must_be_checked_before_it_can_be_approved(setup):
    client, ctx, db = setup
    body = ctx.drafts["REQ-020"]["body"].replace("Puffy Support Team", "Your $100 refund arrives tomorrow.\n\nPuffy Support Team")
    html = post(client, "/case/REQ-020/approve-edited", "REQ-020", approver="Sam", subject="s", body=body).get_data(as_text=True)
    assert decision(db, "REQ-020") is None  # not saved: the text was never checked
    assert "changed since it was last checked" in html and "mentions an amount of money" in html
    post(client, "/case/REQ-020/approve-edited", "REQ-020", approver="Sam", subject="s", body=body)
    assert decision(db, "REQ-020")["edited"] == 1  # now it was checked, the person may approve it


def test_codex1_changing_the_text_after_the_check_needs_a_new_check(setup):
    client, ctx, db = setup
    body = ctx.drafts["REQ-020"]["body"]
    post(client, "/case/REQ-020/check-edit", "REQ-020", approver="Sam", subject="s", body=body)
    post(client, "/case/REQ-020/approve-edited", "REQ-020", approver="Sam", subject="s", body=body + " $5")
    assert decision(db, "REQ-020") is None


def test_codex1_an_edit_cannot_approve_a_case_without_a_draft(setup):
    client, ctx, db = setup
    del ctx.drafts["REQ-009"]
    post(client, "/case/REQ-009/check-edit", "REQ-009", approver="Sam", subject="s", body="Hi")
    post(client, "/case/REQ-009/approve-edited", "REQ-009", approver="Sam", subject="s", body="Hi")
    assert decision(db, "REQ-009") is None


def test_codex6_a_second_refund_for_the_same_household_is_refused_at_queue_time(setup):
    client, ctx, db = setup
    # put two ready cases in the same household, one of which already had one earlier return
    a, b = ctx.requests["REQ-020"]["order_id"], ctx.requests["REQ-011"]["order_id"]
    ctx.order_rows[b]["household_id"] = ctx.order_rows[a]["household_id"]
    post(client, "/case/REQ-011/approve", "REQ-011", approver="Sam")
    assert decision(db, "REQ-011")["refund_ready"] == 1
    html = post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam").get_data(as_text=True)
    assert "pass the limit of 2 (R4)" in html and decision(db, "REQ-020") is None and len(refunds(db)) == 1


def test_codex2_5_a_page_left_open_across_a_demo_reset_saves_nothing(setup):
    client, _, db = setup
    html = client.get("/case/REQ-020").get_data(as_text=True)
    seen = re.search(r'name="seen" value="([^"]*)"', html).group(1)
    store.reset(store.connect(db), {})
    r = post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam", seen=seen)
    assert "changed since you opened it" in r.get_data(as_text=True) and decision(db, "REQ-020") is None


def test_codex2_5_a_form_without_the_seen_marker_saves_nothing(setup):
    client, _, db = setup
    post(client, "/case/REQ-020/approve", "REQ-020", approver="Sam", seen="")
    assert decision(db, "REQ-020") is None


def test_codex2_5_the_server_sees_corrected_data_without_a_restart(tmp_path):
    import shutil
    from returndesk.data import DATA_DIR
    data = tmp_path / "data"
    shutil.copytree(DATA_DIR, data, ignore=shutil.ignore_patterns("app.sqlite", "runs"))
    app = create_app(data_dir=data, db_path=tmp_path / "app.sqlite", secret="t")
    client = app.test_client()
    seen_before = re.search(r'name="seen" value="([^"]*)"', client.get("/case/REQ-020").get_data(as_text=True)).group(1)
    import csv
    import io
    orders = (data / "orders.csv").read_text()
    order_id = next(l for l in (data / "requests.csv").read_text().splitlines() if l.startswith("REQ-020")).split(",")[1]
    rows = list(csv.DictReader(io.StringIO(orders)))
    for r in rows:
        if r["order_id"] == order_id:
            r["amount_usd"] = "0"
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader(); w.writerows(rows)
    (data / "orders.csv").write_text(out.getvalue())
    html = client.get("/case/REQ-020").get_data(as_text=True)
    assert "Refund packet" not in html  # the corrected amount is seen at once
    with client.session_transaction() as sess:
        csrf = sess["csrf"]
    client.post("/case/REQ-020/approve", data={"csrf": csrf, "seen": seen_before, "approver": "Sam"})
    assert store.get_decision(store.connect(tmp_path / "app.sqlite"), "REQ-020") is None


def test_codex2_3_an_edited_subject_with_a_promise_is_warned_about(setup):
    client, ctx, db = setup
    body = ctx.drafts["REQ-020"]["body"]
    html = post(client, "/case/REQ-020/check-edit", "REQ-020", approver="Sam",
                subject="Your $500 refund is approved", body=body).get_data(as_text=True)
    assert "the subject line mentions an amount of money" in html and "passes the checks" not in html
    post(client, "/case/REQ-020/approve-edited", "REQ-020", approver="Sam", subject="Your $500 refund is approved", body=body)
    d = decision(db, "REQ-020")
    assert "subject:amount" in d["snapshot"]["edit_warnings"]
