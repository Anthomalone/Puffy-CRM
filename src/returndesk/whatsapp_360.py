"""Send the sales alert through the 360dialog WhatsApp Cloud API, or pretend to (dry-run, the default).

Request format from docs.360dialog.com (read 2026-12-03): POST https://waba-v2.360dialog.io/messages with
the header D360-API-KEY and a template message body. Success returns messages[0].id ("wamid...").
No automatic retry: a retry after a timeout could send the same alert twice.
Secrets are read from the environment when sending and never logged or stored.
"""
import json
import logging
import os
import re
import socket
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


TEMPLATE_NAME = "hot_lead_alert"  # the only template this alert may use (the reviewed one)
MESSAGE_ID = re.compile(r"^wamid\.[A-Za-z0-9_=+/\-]{1,300}$")
KNOWN_ERROR_CODES = {"insufficient_balance"}  # error codes stored as they are; any other text is never stored


@dataclass(frozen=True)
class Settings:
    live: bool
    api_key: str
    template: str
    recipients: tuple  # cleaned, unique numbers
    invalid_recipients: int = 0

    @classmethod
    def from_env(cls) -> "Settings":
        from .lead_alerts import clean_phone  # same rule as for leads' numbers
        raw = [p.strip() for p in os.environ.get("SALES_WHATSAPP_TO", "").split(",") if p.strip()]
        cleaned = [clean_phone(p) for p in raw]
        unique = tuple(dict.fromkeys(c for c in cleaned if c))
        return cls(os.environ.get("LEAD_ALERTS_LIVE", "").strip().lower() == "yes",
                   os.environ.get("D360_API_KEY", "").strip(), os.environ.get("D360_TEMPLATE_NAME", "").strip(),
                   unique, sum(1 for c in cleaned if c is None))

    def missing(self) -> list:
        """Names (never values) of what live sending still needs or got wrong."""
        out = [name for name, ok in (("LEAD_ALERTS_LIVE=yes", self.live), ("D360_API_KEY", self.api_key),
                                     ("SALES_WHATSAPP_TO", self.recipients)) if not ok]
        if self.template != TEMPLATE_NAME:
            out.append(f"D360_TEMPLATE_NAME (must be {TEMPLATE_NAME})")
        if self.invalid_recipients:
            out.append(f"SALES_WHATSAPP_TO ({self.invalid_recipients} number(s) not valid)")
        return out


def build_body(to: str, template: str, params: list) -> dict:
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, "type": "template",
            "template": {"name": template, "language": {"code": LANGUAGE},
                         "components": [{"type": "body",
                                         "parameters": [{"type": "text", "text": p} for p in params]}]}}


def stored_message(template: str, params: list, recipients: int) -> dict:
    """What a dry-run shows: the template and parameters, never a phone number of the sales team."""
    return {"template": TEMPLATE_NAME, "parameters": params, "to": f"{recipients} recipient(s)"}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it would carry the D360-API-KEY header to another address."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(url: str, headers: dict, body: dict, timeout: int):
    """The real network call, with redirects refused. Returns (status code, parsed JSON or {})."""
    request = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with _OPENER.open(request, timeout=timeout) as response:
            return response.status, json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.loads(err.read() or b"{}")
        except ValueError:
            return err.code, {}


def dry_run(params: list, settings: Settings) -> list:
    return [{"result": "dry_run", "message": stored_message(settings.template, params, len(settings.recipients) or 1)}]


def _error_category(status: int, data) -> str:
    """A short, safe description of a failure: never the provider's free text (it could echo a number or key)."""
    code = data.get("code") if isinstance(data, dict) else None
    return f"http_{status}" + (f"_{code}" if code in KNOWN_ERROR_CODES else "")


def live_sender(settings: Settings, transport=None):
    """The send function for lead_desk's checked, logged dispatch (process_leads and resend), which is the
    only way a real message should go out: it applies L6/L7, reserves the send and logs every result."""
    if settings.missing():
        raise LiveNotReady("Live sending is off. Missing: " + ", ".join(settings.missing()))
    return lambda params: _transmit(params, settings, transport or urllib_transport)


def _transmit(params: list, settings: Settings, transport=urllib_transport) -> list:
    """One try per recipient. Results are: sent (with a checked wamid id), send_failed (the provider said no),
    or send_unknown (a timeout or an unclear answer: it may have been delivered, so it is never resent
    automatically). Results never contain the key, a number or the provider's own text."""
    if settings.missing():
        raise LiveNotReady("Live sending is off. Missing: " + ", ".join(settings.missing()))
    results = []
    headers = {"Content-Type": "application/json", "D360-API-KEY": settings.api_key}
    for n, to in enumerate(settings.recipients, 1):
        try:
            status, data = transport(API_URL, headers, build_body(to, TEMPLATE_NAME, params), TIMEOUT_SECONDS)
        except urllib.error.URLError as err:
            reason = getattr(err, "reason", None)
            if isinstance(reason, (TimeoutError, socket.timeout)):
                results.append({"result": "send_unknown", "recipient": n, "error": "timeout"})
            else:  # the connection was never made: nothing was delivered
                results.append({"result": "send_failed", "recipient": n, "error": "network"})
            log.warning("whatsapp send problem recipient=%d error=%s", n, type(err).__name__)
            continue
        except (TimeoutError, socket.timeout):
            log.warning("whatsapp send timed out recipient=%d", n)
            results.append({"result": "send_unknown", "recipient": n, "error": "timeout"})
            continue
        except Exception as err:  # anything else: we cannot tell, so it is not resent automatically
            log.warning("whatsapp send problem recipient=%d error=%s", n, type(err).__name__)
            results.append({"result": "send_unknown", "recipient": n, "error": type(err).__name__})
            continue
        message_id = None
        if isinstance(data, dict) and isinstance(data.get("messages"), list) and data["messages"]:
            first = data["messages"][0]
            message_id = first.get("id") if isinstance(first, dict) else None
        if 200 <= status < 300 and isinstance(message_id, str) and MESSAGE_ID.match(message_id):
            results.append({"result": "sent", "recipient": n, "status": status, "message_id": message_id})
        elif 200 <= status < 300:  # accepted but without a usable id: delivery unknown
            log.warning("whatsapp send unclear recipient=%d status=%s", n, status)
            results.append({"result": "send_unknown", "recipient": n, "status": status, "error": "no_message_id"})
        elif status >= 500 or status == 408:  # the server may have accepted it before failing: unknown
            log.warning("whatsapp send unclear recipient=%d status=%s", n, status)
            results.append({"result": "send_unknown", "recipient": n, "status": status,
                            "error": _error_category(status, data)})
        elif 300 <= status < 400:  # a redirect was refused, so nothing was delivered
            log.warning("whatsapp send refused a redirect recipient=%d status=%s", n, status)
            results.append({"result": "send_failed", "recipient": n, "status": status, "error": "redirect_refused"})
        else:  # a clear rejection (4xx): nothing was delivered
            log.warning("whatsapp send failed recipient=%d status=%s", n, status)
            results.append({"result": "send_failed", "recipient": n, "status": status,
                            "error": _error_category(status, data)})
    return results
