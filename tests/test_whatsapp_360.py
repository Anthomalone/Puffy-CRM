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
    assert wa.send_live(PARAMS, LIVE, t) == [{"result": "sent", "recipient": 1, "message_id": "wamid.ABC"}]
    url, headers, _, timeout = t.calls[0]
    assert url == "https://waba-v2.360dialog.io/messages" and headers["D360-API-KEY"] == KEY and timeout == 10


def test_an_error_is_reported_not_raised_and_not_retried():
    t = FakeTransport(400, {"error": "Invalid request"})
    assert wa.send_live(PARAMS, LIVE, t) == [{"result": "send_failed", "recipient": 1, "error": "Invalid request"}]
    assert len(t.calls) == 1


def test_a_timeout_is_reported_not_retried():
    t = FakeTransport(error=TimeoutError())
    assert wa.send_live(PARAMS, LIVE, t)[0]["result"] == "send_failed" and len(t.calls) == 1


@pytest.mark.parametrize("settings", [wa.Settings(False, KEY, "t", (NUMBER,)), wa.Settings(True, "", "t", (NUMBER,)),
                                      wa.Settings(True, KEY, "", (NUMBER,)), wa.Settings(True, KEY, "t", ())])
def test_live_refuses_when_anything_is_missing(settings):
    t = FakeTransport()
    with pytest.raises(wa.LiveNotReady):
        wa.send_live(PARAMS, settings, t)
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
    wa.send_live(PARAMS, LIVE, FakeTransport(500, {"error": "server"}))
    wa.send_live(PARAMS, LIVE, FakeTransport(error=OSError("boom")))
    assert KEY not in caplog.text and NUMBER not in caplog.text and "recipient=1" in caplog.text
