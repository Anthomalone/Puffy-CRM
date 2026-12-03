"""Send the sales alert through the 360dialog WhatsApp Cloud API, or pretend to (dry-run, the default).

Request format from docs.360dialog.com (read 2026-12-03): POST https://waba-v2.360dialog.io/messages with
the header D360-API-KEY and a template message body. Success returns messages[0].id ("wamid...").
No automatic retry: a retry after a timeout could send the same alert twice.
Secrets are read from the environment when sending and never logged or stored.
"""
import json
import logging
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

log = logging.getLogger("returndesk.whatsapp")

API_URL = "https://waba-v2.360dialog.io/messages"
TIMEOUT_SECONDS = 10
LANGUAGE = "en"


# The template body, in one place. It must match docs/whatsapp-template.md (a test checks it).
TEMPLATE_BODY = ("Hot lead alert from Puffy Lead Desk: {{1}}, lead number {{2}}, scored {{3}} out of 10 from source "
                 "{{4}}. Reasons: {{5}}. Please call them back on {{6}}. Note for the caller: {{7}}. This message was "
                 "sent automatically by Puffy Lead Desk.")
TEMPLATE_STATUS = "template submitted, not yet approved by Meta"


def fill_template(params: list) -> str:
    """The alert as the sales team would read it."""
    text = TEMPLATE_BODY
    for n, value in enumerate(params, 1):
        text = text.replace("{{%d}}" % n, str(value))
    return text


class LiveNotReady(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    live: bool
    api_key: str
    template: str
    recipients: tuple

    @classmethod
    def from_env(cls) -> "Settings":
        recipients = tuple(p.strip() for p in os.environ.get("SALES_WHATSAPP_TO", "").split(",") if p.strip())
        return cls(os.environ.get("LEAD_ALERTS_LIVE", "").strip().lower() == "yes",
                   os.environ.get("D360_API_KEY", "").strip(), os.environ.get("D360_TEMPLATE_NAME", "").strip(),
                   recipients)

    def missing(self) -> list:
        """Names (never values) of what live sending still needs."""
        return [name for name, ok in (("LEAD_ALERTS_LIVE=yes", self.live), ("D360_API_KEY", self.api_key),
                                      ("D360_TEMPLATE_NAME", self.template), ("SALES_WHATSAPP_TO", self.recipients))
                if not ok]


def build_body(to: str, template: str, params: list) -> dict:
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "template",
            "template": {"name": template, "language": {"code": LANGUAGE},
                         "components": [{"type": "body",
                                         "parameters": [{"type": "text", "text": p} for p in params]}]}}


def stored_message(template: str, params: list, recipients: int) -> dict:
    """What is kept for a dry-run: the template and parameters, never a phone number of the sales team."""
    return {"template": template or "hot_lead_alert", "parameters": params, "to": f"{recipients} recipient(s)"}


def urllib_transport(url: str, headers: dict, body: dict, timeout: int):
    """The real network call. Returns (status code, parsed JSON or {})."""
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.loads(err.read() or b"{}")
        except ValueError:
            return err.code, {}


def dry_run(params: list, settings: Settings) -> list:
    return [{"result": "dry_run", "message": stored_message(settings.template, params, len(settings.recipients) or 1)}]


def send_live(params: list, settings: Settings, transport=urllib_transport) -> list:
    """One try per recipient. Results never contain the key or the recipient's number."""
    if settings.missing():
        raise LiveNotReady("Live sending is off. Missing: " + ", ".join(settings.missing()))
    results = []
    headers = {"Content-Type": "application/json", "D360-API-KEY": settings.api_key}
    for n, to in enumerate(settings.recipients, 1):
        try:
            status, data = transport(API_URL, headers, build_body(to, settings.template, params), TIMEOUT_SECONDS)
        except Exception as err:  # timeout or network error: logged, not retried
            log.warning("whatsapp send failed recipient=%d error=%s", n, type(err).__name__)
            results.append({"result": "send_failed", "recipient": n, "error": type(err).__name__})
            continue
        message_id = ((data.get("messages") or [{}])[0] or {}).get("id") if isinstance(data, dict) else None
        if 200 <= status < 300 and message_id:
            results.append({"result": "sent", "recipient": n, "message_id": message_id})
        else:
            error = str(data.get("error") if isinstance(data, dict) else "") or f"HTTP {status}"
            log.warning("whatsapp send failed recipient=%d status=%s", n, status)
            results.append({"result": "send_failed", "recipient": n, "error": error[:200]})
    return results
