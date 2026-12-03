"""The Leads pages with Flask's test client (no server, no model call, nothing sent)."""
import copy
import re

import pytest

from returndesk import store
from returndesk.lead_store import alerts
from returndesk.view import load_context
from returndesk.web import create_app


@pytest.fixture(scope="module")
def base_ctx():
    return load_context()


@pytest.fixture
def setup(base_ctx, tmp_path):
    app = create_app(ctx=copy.deepcopy(base_ctx), db_path=tmp_path / "app.sqlite", secret="t",
                     leads_db_path=tmp_path / "leads.sqlite")
    return app.test_client(), tmp_path / "leads.sqlite"


def csrf(client):
    html = client.get("/leads").get_data(as_text=True)
    return re.search(r'name="csrf" value="([^"]+)"', html).group(1)


def test_the_leads_page_lists_60_ranked_and_not_checked_yet(setup):
    client, _ = setup
    html = client.get("/leads").get_data(as_text=True)
    assert html.count('href="/leads/S-') >= 60 and html.count("Not checked yet") == 60
    assert "60</b> submissions from <b>58</b> leads" in html and "For the Sales lead" in html
    assert "Showing dry-run alerts: nothing was sent." in html


def test_the_run_button_needs_the_token_and_runs_a_dry_run_once(setup):
    client, db = setup
    assert client.post("/leads/run-alerts", data={"csrf": "wrong"}).status_code == 400
    token = csrf(client)
    html = client.post("/leads/run-alerts", data={"csrf": token}, follow_redirects=True).get_data(as_text=True)
    assert "17 alerts queued" in html and html.count("Alert queued (dry-run)") == 17
    html = client.post("/leads/run-alerts", data={"csrf": token}, follow_redirects=True).get_data(as_text=True)
    assert "0 new" in html and len(alerts(store.connect(db))) == 60
    assert {a["mode"] for a in alerts(store.connect(db))} == {"dry_run"}


def test_the_lead_detail_pages(setup):
    client, _ = setup
    client.post("/leads/run-alerts", data={"csrf": csrf(client)})
    ac6 = client.get("/leads/S-039").get_data(as_text=True)
    assert "Chat: ready to buy" in ac6 and "Hot lead alert from Puffy Lead Desk: " in ac6
    assert "template submitted, not yet approved by Meta" in ac6
    attempt = client.get("/leads/S-055").get_data(as_text=True)
    assert "Score attempt: no alert" in attempt and "score attempt" in attempt
    assert client.get("/leads/S-999").status_code == 404 and client.get("/leads/..%2Fx").status_code == 404


def test_the_chat_message_is_shown_as_text(base_ctx, tmp_path):
    import shutil
    from returndesk.data import DATA_DIR
    data = tmp_path / "data"
    shutil.copytree(DATA_DIR, data, ignore=shutil.ignore_patterns("*.sqlite", "runs", "receipts"))
    text = (data / "leads.csv").read_text().replace("hmm maybe", "<script>alert(1)</script>")
    (data / "leads.csv").write_text(text)
    client = create_app(data_dir=data, db_path=tmp_path / "a.sqlite", secret="t",
                        leads_db_path=tmp_path / "l.sqlite").test_client()
    sid = next(l.split(",")[0] for l in text.splitlines() if "<script>" in l)
    html = client.get(f"/leads/{sid}").get_data(as_text=True)
    assert "<script>alert" not in html and "&lt;script&gt;" in html


def test_there_is_no_way_to_send_live_from_the_page(setup):
    client, _ = setup
    rules = {str(r) for r in client.application.url_map.iter_rules()}
    assert not any("live" in r or "resend" in r for r in rules)


def test_the_header_links_to_leads(setup):
    client, _ = setup
    assert 'href="/leads">Leads</a>' in client.get("/").get_data(as_text=True)
