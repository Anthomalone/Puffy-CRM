"""Offline: every sample submission gets the alert outcome the answer key expects (dry-run, no network)."""
import json

import pytest

from returndesk import store
from returndesk.data import DATA_DIR
from returndesk.lead_alerts import QUEUED, SKIP_ATTEMPT, SKIP_DUPLICATE, SKIP_PHONE
from returndesk.lead_desk import process_leads
from returndesk.lead_store import alerts
from returndesk.leads import load_leads

EXPECTED_SKIP = {"manipulation": SKIP_ATTEMPT, "bad_phone": SKIP_PHONE, "duplicate": SKIP_DUPLICATE}


@pytest.fixture
def run(tmp_path):
    key = {k["submission_id"]: k for k in json.loads((DATA_DIR / "leads_expected.json").read_text())}
    readings = json.loads((DATA_DIR / "lead_chats.json").read_text())
    conn = store.connect(tmp_path / "app.sqlite")
    sends = []
    send = lambda params: sends.append(params) or [{"result": "dry_run"}]
    results = process_leads(conn, load_leads(), readings, "dry_run", send)
    return key, readings, conn, results, sends, send


def test_alerts_go_exactly_to_the_leads_the_key_expects(run):
    key, _, _, results, _, _ = run
    for decision, _, _ in results:
        k = key[decision.submission_id]
        assert (decision.outcome == QUEUED) == k["expect_alert"], (decision.submission_id, k["scenario"], decision.outcome)


def test_skips_have_the_expected_reason(run):
    key, _, _, results, _, _ = run
    for decision, _, _ in results:
        scenario = key[decision.submission_id]["scenario"]
        if scenario in EXPECTED_SKIP:
            assert decision.outcome == EXPECTED_SKIP[scenario], decision.submission_id


def test_the_ac6_lead_gets_one_alert_with_id_score_source_and_reasons(run):
    key, _, _, results, sends, _ = run
    ac6 = [d for d, _, _ in results if key[d.submission_id]["scenario"] == "ac6"]
    assert len(ac6) == 1 and ac6[0].outcome == QUEUED
    params = ac6[0].params
    assert params[1] == ac6[0].lead_id and int(params[2]) >= 8 and params[3] == "Google Ads"
    assert "Chat: ready to buy +3" in params[4] and params in sends


def test_one_send_per_queued_alert_and_a_second_run_sends_nothing(run):
    key, readings, conn, results, sends, send = run
    queued = sum(1 for d, _, _ in results if d.outcome == QUEUED)
    assert len(sends) == queued == sum(1 for k in key.values() if k["expect_alert"])
    process_leads(conn, load_leads(), readings, "dry_run", send)
    assert len(sends) == queued and len(alerts(conn)) == 60
