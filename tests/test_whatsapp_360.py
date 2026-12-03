"""The 360dialog sender, tested with a fake transport: nothing leaves the computer."""
import logging

import pytest

from returndesk import whatsapp_360 as wa

PARAMS = ["Kai", "L-1", "10", "Google Ads", "Added a mattress to the cart +3", "+12125550101", "none"]
KEY, NUMBER = "test-key-not-real", "+15555550199"
LIVE = wa.Settings(True, KEY, "hot_lead_alert", (NUMBER,))


class FakeTransport:
    def __init__(self, status=200, data=None, error=None):
        self.status, self.data, self.error, self.calls = status, data, error, []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, headers, body, timeout))
        if self.error:
            raise self.error
        return self.status, self.data


def test_the_body_follows_the_360dialog_template_format():
    body = wa.build_body(NUMBER, "hot_lead_alert", PARAMS)
    assert body["messaging_product"] == "whatsapp" and body["type"] == "template" and body["to"] == NUMBER
    assert body["template"]["name"] == "hot_lead_alert" and body["template"]["language"] == {"code": "en"}
    assert [p["text"] for p in body["template"]["components"][0]["parameters"]] == PARAMS


def test_a_success_returns_the_wamid_id_and_uses_the_key_header():
    t = FakeTransport(200, {"messaging_product": "whatsapp", "messages": [{"id": "wamid.ABC", "message_status": "accepted"}]})
    assert wa.live_sender(LIVE, t)(PARAMS) == [{"result": "sent", "recipient": 1, "status": 200,
                                              "message_id": "wamid.ABC"}]
    url, headers, _, timeout = t.calls[0]
    assert url == "https://waba-v2.360dialog.io/messages" and headers["D360-API-KEY"] == KEY and timeout == 10


def test_an_error_is_reported_not_raised_and_not_retried():
    t = FakeTransport(400, {"error": "Invalid request"})
    # only a safe category is kept, never the provider's own text (codex leads #7)
    assert wa.live_sender(LIVE, t)(PARAMS) == [{"result": "send_failed", "recipient": 1, "status": 400,
                                              "error": "http_400"}]
    assert len(t.calls) == 1


def test_a_timeout_is_unknown_not_failed_and_not_retried():
    # it may have been delivered, so it is never resent automatically (codex leads #5)
    t = FakeTransport(error=TimeoutError())
    assert wa.live_sender(LIVE, t)(PARAMS)[0]["result"] == "send_unknown" and len(t.calls) == 1


@pytest.mark.parametrize("settings", [wa.Settings(False, KEY, "t", (NUMBER,)), wa.Settings(True, "", "t", (NUMBER,)),
                                      wa.Settings(True, KEY, "", (NUMBER,)), wa.Settings(True, KEY, "t", ())])
def test_live_refuses_when_anything_is_missing(settings):
    t = FakeTransport()
    with pytest.raises(wa.LiveNotReady):
        wa.live_sender(settings, t)(PARAMS)
    assert t.calls == []


def test_missing_lists_names_never_values(monkeypatch):
    monkeypatch.setenv("D360_API_KEY", KEY)
    monkeypatch.delenv("SALES_WHATSAPP_TO", raising=False)
    missing = wa.Settings.from_env().missing()
    assert "SALES_WHATSAPP_TO" in missing and KEY not in str(missing)


def test_a_dry_run_never_stores_a_sales_number():
    result = wa.dry_run(PARAMS, LIVE)
    assert result[0]["result"] == "dry_run" and NUMBER not in str(result) and KEY not in str(result)
    assert result[0]["message"]["to"] == "1 recipient(s)"


def test_the_key_and_the_number_never_reach_the_log(caplog):
    caplog.set_level(logging.DEBUG)
    wa.live_sender(LIVE, FakeTransport(500, {"error": "server"}))(PARAMS)
    wa.live_sender(LIVE, FakeTransport(error=OSError("boom")))(PARAMS)
    assert KEY not in caplog.text and NUMBER not in caplog.text and "recipient=1" in caplog.text


def test_codex_l7_provider_text_that_echoes_a_number_or_key_is_never_kept():
    echo = {"error": f"bad recipient {NUMBER} with key {KEY}", "code": "something_else"}
    result = wa.live_sender(LIVE, FakeTransport(400, echo))(PARAMS)
    assert NUMBER not in str(result) and KEY not in str(result)
    balance = wa.live_sender(LIVE, FakeTransport(403, {"error": "x", "code": "insufficient_balance"}))(PARAMS)
    assert balance[0]["error"] == "http_403_insufficient_balance"


@pytest.mark.parametrize("data", [{"messages": [{"id": "not-a-wamid"}]}, {"messages": [{"id": 12345}]},
                                  {"messages": []}, {}, ["odd"]])
def test_codex_l7_a_success_without_a_valid_id_is_unknown(data):
    assert wa.live_sender(LIVE, FakeTransport(200, data))(PARAMS)[0]["result"] == "send_unknown"


def test_codex_l6_recipients_are_cleaned_and_deduplicated(monkeypatch):
    monkeypatch.setenv("SALES_WHATSAPP_TO", "+1 (212) 555-0101, 2125550101, +12125550101")
    monkeypatch.setenv("D360_TEMPLATE_NAME", "hot_lead_alert")
    s = wa.Settings.from_env()
    assert s.recipients == ("+12125550101",) and s.invalid_recipients == 0


def test_codex_l6_a_bad_number_or_another_template_blocks_live(monkeypatch):
    monkeypatch.setenv("SALES_WHATSAPP_TO", "+12125550101, 12")
    monkeypatch.setenv("D360_TEMPLATE_NAME", "marketing_blast")
    missing = wa.Settings.from_env().missing()
    assert "SALES_WHATSAPP_TO (1 number(s) not valid)" in missing
    assert "D360_TEMPLATE_NAME (must be hot_lead_alert)" in missing


def test_codex_l5_a_never_opened_connection_is_failed_not_unknown():
    import urllib.error
    t = FakeTransport(error=urllib.error.URLError(ConnectionRefusedError()))
    assert wa.live_sender(LIVE, t)(PARAMS)[0] == {"result": "send_failed", "recipient": 1, "error": "network"}


@pytest.mark.parametrize("status,result", [(500, "send_unknown"), (502, "send_unknown"), (504, "send_unknown"),
                                           (408, "send_unknown"), (400, "send_failed"), (401, "send_failed"),
                                           (429, "send_failed"), (302, "send_failed")])
def test_codex2_l3_only_clear_rejections_count_as_failed(status, result):
    assert wa.live_sender(LIVE, FakeTransport(status, {}))(PARAMS)[0]["result"] == result


def test_codex2_l4_redirects_are_never_followed():
    import urllib.request
    handler = wa._NoRedirect()
    req = urllib.request.Request("https://waba-v2.360dialog.io/messages", headers={"D360-API-KEY": KEY})
    assert handler.redirect_request(req, None, 302, "Found", {}, "https://elsewhere.example/") is None


def test_codex2_l2_only_lead_desk_and_the_script_reach_the_live_sender():
    import pathlib
    root = pathlib.Path(__file__).resolve().parent.parent
    users = [p.relative_to(root).as_posix() for folder in ("src", "scripts")
             for p in (root / folder).rglob("*.py") if "live_sender(" in p.read_text() or "_transmit(" in p.read_text()]
    assert sorted(users) == ["scripts/run_lead_alerts.py", "src/returndesk/whatsapp_360.py"]
