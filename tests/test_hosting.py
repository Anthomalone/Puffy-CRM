"""F8 hosted demo: start-up refusals, the password gate, the name cut and the reset button.

The hosted form tests use an https base URL, because the session cookie is Secure in hosted mode.
"""
import base64
import re
import shutil
from pathlib import Path

import pytest

from returndesk import hosting, store
from returndesk.web import create_app

PASSWORD = "test-demo-pass-not-real"
HTTPS = "https://demo.test"
DATA = Path(__file__).resolve().parent.parent / "data"


def auth(password=PASSWORD):
    return {"Authorization": "Basic " + base64.b64encode(f"any:{password}".encode()).decode()}


@pytest.fixture
def hosted_env(monkeypatch):
    for name in hosting.FORBIDDEN:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOSTED", "1")
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("APP_SECRET", "test-secret-not-real")
    return monkeypatch


@pytest.fixture
def fresh_data(tmp_path):
    """A copy of the committed synthetic data with no database files: what Render starts from."""
    data = tmp_path / "data"
    shutil.copytree(DATA, data, ignore=shutil.ignore_patterns("*.sqlite", "runs"))
    return data


@pytest.fixture
def hosted(hosted_env, fresh_data):
    app = create_app(data_dir=fresh_data)
    app.config["TESTING"] = True
    return app.test_client(), fresh_data


def get(client, url, **kw):
    return client.get(url, base_url=HTTPS, headers=auth(), **kw)


def form_fields(client, url):
    html = get(client, url).get_data(as_text=True)
    fields = {"csrf": re.search(r'name="csrf" value="([^"]+)"', html).group(1)}
    seen = re.search(r'name="seen" value="([^"]*)"', html)
    if seen:
        fields["seen"] = seen.group(1)
    return fields


def post(client, url, page, **form):
    data = dict(form_fields(client, page), **form)
    return client.post(url, base_url=HTTPS, headers=auth(), data=data, follow_redirects=True)


# step 1: start-up refusals
@pytest.mark.parametrize("change,named", [
    ({"DEMO_PASSWORD": None}, "DEMO_PASSWORD"),
    ({"DEMO_PASSWORD": "pw-9xq"}, "DEMO_PASSWORD"),
    ({"APP_SECRET": None}, "APP_SECRET"),
    ({"ANTHROPIC_API_KEY": "sk-test-value-not-real"}, "ANTHROPIC_API_KEY"),
    ({"D360_API_KEY": "d360-test-value"}, "D360_API_KEY"),
    ({"SALES_WHATSAPP_TO": "+12125550101"}, "SALES_WHATSAPP_TO"),
    ({"LEAD_ALERTS_LIVE": "1"}, "LEAD_ALERTS_LIVE"),
])
def test_f8_hosted_mode_refuses_to_start_and_names_the_setting_never_the_value(hosted_env, fresh_data, change, named):
    for key, value in change.items():
        if value is None:
            hosted_env.delenv(key)
        else:
            hosted_env.setenv(key, value)
    with pytest.raises(hosting.HostedSetupError) as err:
        create_app(data_dir=fresh_data)
    assert named in str(err.value)
    for value in change.values():
        if value:
            assert value not in str(err.value)
    assert PASSWORD not in str(err.value)


def test_f8_without_hosted_nothing_is_required(monkeypatch, fresh_data):
    monkeypatch.delenv("HOSTED", raising=False)
    monkeypatch.delenv("DEMO_PASSWORD", raising=False)
    client = create_app(data_dir=fresh_data, secret="t").test_client()
    assert client.get("/").status_code == 200


# step 2: the password gate
@pytest.mark.parametrize("url", ["/", "/leads", "/log", "/case/REQ-020", "/receipt/REQ-020", "/static/style.css"])
def test_f8_every_page_needs_the_password(hosted, url):
    client, _ = hosted
    assert client.get(url, base_url=HTTPS).status_code == 401
    assert client.get(url, base_url=HTTPS, headers=auth("wrong-password-x")).status_code == 401
    assert "Basic" in client.get(url, base_url=HTTPS).headers["WWW-Authenticate"]
    assert get(client, url).status_code == 200


def test_f8_a_form_without_the_password_saves_nothing(hosted):
    client, data = hosted
    fields = form_fields(client, "/case/REQ-020")
    r = client.post("/case/REQ-020/approve", base_url=HTTPS, data=dict(fields, approver="Interviewer"))
    assert r.status_code == 401
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-020") is None


def test_f8_a_wrong_password_is_logged_without_the_password(hosted, caplog):
    client, _ = hosted
    client.get("/", base_url=HTTPS, headers=auth("guess-guess-guess"))
    assert "wrong demo password" in caplog.text and "guess-guess-guess" not in caplog.text


def test_f8_the_session_cookie_is_secure_and_the_csrf_check_still_holds(hosted):
    client, data = hosted
    get(client, "/case/REQ-020")
    r = client.post("/case/REQ-020/approve", base_url=HTTPS, headers=auth(),
                    data={"csrf": "forged", "approver": "Interviewer"})
    assert r.status_code == 400
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-020") is None
    cookie = get(client, "/case/REQ-020").headers.get("Set-Cookie", "")
    assert not cookie or "Secure" in cookie


# step 3: banner and the 40-character name
def test_f8_the_banner_and_the_nickname_hint_show_in_hosted_mode(hosted):
    client, _ = hosted
    html = get(client, "/case/REQ-020").get_data(as_text=True)
    assert "shared demo, resets on restart" in html and "<i>Interviewer</i>" in html
    assert 'maxlength="40"' in html and 'maxlength="60"' not in html


LONG = "N" * 60


def test_f8_the_name_is_cut_to_40_on_approve(hosted):
    client, data = hosted
    post(client, "/case/REQ-020/approve", "/case/REQ-020", approver=LONG)
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-020")["approver"] == "N" * 40


def test_f8_the_name_is_cut_to_40_on_reject(hosted):
    client, data = hosted
    post(client, "/case/REQ-022/reject", "/case/REQ-022", approver=LONG, reason="Test reason")
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-022")["approver"] == "N" * 40


def test_f8_the_name_is_cut_to_40_on_check_edit(hosted):
    client, data = hosted
    post(client, "/case/REQ-020/check-edit", "/case/REQ-020", approver=LONG, subject="Hi", body="Hello")
    events = [e for e in store.audit_events(store.connect(data / "app.sqlite")) if e["event"] == "edit_checked"]
    assert events and events[0]["approver"] == "N" * 40


# step 4: fresh start and the reset button
def test_f8_a_fresh_start_on_empty_data_shows_both_desks(hosted):
    client, data = hosted
    conn = store.connect(data / "app.sqlite")  # F17: hosted start wipes form requests, which creates the file
    assert store.all_decisions(conn) == {} and store.customer_requests(conn) == []
    assert get(client, "/").get_data(as_text=True).count('href="/case/REQ-') == 40
    assert "60</b> submissions" in get(client, "/leads").get_data(as_text=True)


def test_f8_reset_clears_decisions_and_lead_alerts(hosted):
    client, data = hosted
    post(client, "/case/REQ-020/approve", "/case/REQ-020", approver="Interviewer")
    post(client, "/leads/run-alerts", "/leads")
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-020") is not None
    assert (data / "leads.sqlite").exists()
    html = post(client, "/demo/reset", "/log").get_data(as_text=True)
    assert "Demo reset: 1 decision(s) cleared and the lead alerts cleared." in html
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-020") is None
    assert "Not checked yet" in get(client, "/leads/S-039").get_data(as_text=True)


def test_f8_reset_needs_the_csrf_token(hosted):
    client, _ = hosted
    get(client, "/log")
    assert client.post("/demo/reset", base_url=HTTPS, headers=auth(), data={"csrf": "x"}).status_code == 400


def test_f8_reset_does_not_exist_outside_hosted_mode(monkeypatch, fresh_data):
    monkeypatch.delenv("HOSTED", raising=False)
    client = create_app(data_dir=fresh_data, secret="t").test_client()
    assert client.post("/demo/reset").status_code == 404
    assert "Reset demo" not in client.get("/log").get_data(as_text=True)


def test_f8_reset_refuses_a_lead_file_with_live_rows(tmp_path):
    db = tmp_path / "leads.sqlite"
    import sqlite3
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE lead_alerts (mode TEXT)")
    conn.execute("INSERT INTO lead_alerts VALUES ('live')")
    conn.commit()
    conn.close()
    assert hosting.reset_lead_file(db) is False and db.exists()


def test_codex_2_the_hosted_entry_point_refuses_to_start_without_hosted_mode(monkeypatch):
    import runpy
    monkeypatch.delenv("HOSTED", raising=False)
    with pytest.raises(SystemExit) as err:
        runpy.run_path(str(Path(__file__).resolve().parent.parent / "wsgi.py"))
    assert "HOSTED=1" in str(err.value)


def test_codex_2_a_mistyped_hosted_value_also_refuses(monkeypatch):
    import runpy
    monkeypatch.setenv("HOSTED", "on-ish")
    with pytest.raises(SystemExit):
        runpy.run_path(str(Path(__file__).resolve().parent.parent / "wsgi.py"))


def test_codex_3_7_every_form_post_runs_one_at_a_time(monkeypatch, fresh_data):
    monkeypatch.delenv("HOSTED", raising=False)
    app = create_app(data_dir=fresh_data, secret="t")
    posts = [r.endpoint for r in app.url_map.iter_rules() if "POST" in r.methods]
    assert {"approve", "reject", "check_edit", "approve_edited", "run_alerts", "demo_reset", "send_return"} <= set(posts)
    assert all(getattr(app.view_functions[e], "demo_locked", False) for e in posts)


def test_codex_3_an_approval_opened_before_a_reset_is_refused_after_it(hosted):
    client, data = hosted
    fields = form_fields(client, "/case/REQ-020")  # opened before the reset
    post(client, "/demo/reset", "/log")
    client.post("/case/REQ-020/approve", base_url=HTTPS, headers=auth(), data=dict(fields, approver="Interviewer"))
    assert store.get_decision(store.connect(data / "app.sqlite"), "REQ-020") is None


def test_codex_6_hosted_reset_leaves_nothing_a_visitor_typed(hosted):
    client, data = hosted
    post(client, "/case/REQ-022/reject", "/case/REQ-022", approver="Visitor Typed Name", reason="Visitor typed reason")
    post(client, "/demo/reset", "/log")
    conn = store.connect(data / "app.sqlite")
    assert store.audit_events(conn) == [] and store.all_decisions(conn) == {}
    assert "Visitor Typed Name" not in get(client, "/log").get_data(as_text=True)


def test_codex_r2_1_page_loads_also_take_turns_with_reset(monkeypatch, fresh_data):
    monkeypatch.delenv("HOSTED", raising=False)
    app = create_app(data_dir=fresh_data, secret="t")
    for endpoint in ("case", "queue", "leads", "lead", "audit_log", "start_return", "return_sent", "receipt"):
        assert getattr(app.view_functions[endpoint], "demo_locked", False), endpoint


def test_codex_r2_2_a_form_from_before_a_reset_is_refused(hosted):
    client, data = hosted
    old = dict(form_fields(client, "/return"), order_id="ORD-1140", receipt="own", message="Return please")
    client.post("/return", base_url=HTTPS, headers=auth(), data=old)
    post(client, "/demo/reset", "/log")
    old["csrf"] = form_fields(client, "/return")["csrf"]  # even with a fresh CSRF token
    assert client.post("/return", base_url=HTTPS, headers=auth(), data=old).status_code == 400
    assert store.customer_requests(store.connect(data / "app.sqlite")) == []


def test_codex_r2_4_a_wrong_password_logs_the_route_pattern_never_the_address(hosted, caplog):
    client, _ = hosted
    client.get("/case/REQ-020", base_url=HTTPS, headers=auth("guess-guess-guess"))
    client.get("/someone@example.com/555-0101", base_url=HTTPS, headers=auth("guess-guess-guess"))
    assert "route=/case/<rid>" in caplog.text and "route=unknown page" in caplog.text
    assert "someone@example.com" not in caplog.text and "REQ-020" not in caplog.text


def test_codex_r3_3_a_reset_forgets_the_remembered_approver_name(hosted):
    client, _ = hosted
    post(client, "/case/REQ-022/reject", "/case/REQ-022", approver="Earlier Visitor", reason="Test reason")
    assert 'value="Earlier Visitor"' in get(client, "/case/REQ-020").get_data(as_text=True)
    post(client, "/demo/reset", "/log")
    assert 'value="Earlier Visitor"' not in get(client, "/case/REQ-020").get_data(as_text=True)
