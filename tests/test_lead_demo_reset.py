"""The lead demo reset and the template text in code."""
import importlib.util

import pytest
from pathlib import Path

from returndesk import store, whatsapp_360
from returndesk.lead_desk import process_leads
from returndesk.leads import Lead

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("reset_lead_demo", ROOT / "scripts" / "reset_lead_demo.py")
reset = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reset)

HOT = Lead.from_row({"submission_id": "S-1", "lead_id": "L-1", "received_at": "2026-12-01T10:00:00Z",
                     "phone": "+1 (212) 555-0101", "source": "google_ads", "quiz_completed": "yes",
                     "cart_added": "yes", "product_page_views": "4", "first_name": "Kai"})


def test_the_reset_clears_a_dry_run_demo(tmp_path):
    db = tmp_path / "leads.sqlite"
    process_leads(store.connect(db), [HOT], {}, "dry_run", lambda p: [{"result": "dry_run"}])
    assert reset.main(db) == 0 and not db.exists()


def test_the_reset_refuses_when_a_live_alert_exists(tmp_path):
    db = tmp_path / "leads.sqlite"
    process_leads(store.connect(db), [HOT], {}, "live", lambda p: [{"result": "sent", "message_id": "wamid.X"}])
    assert reset.main(db) == 1 and db.exists()


def test_the_reset_with_nothing_to_reset(tmp_path):
    assert reset.main(tmp_path / "none.sqlite") == 0


def test_the_template_in_code_matches_the_document():
    doc = (ROOT / "docs" / "whatsapp-template.md").read_text()
    assert "> " + whatsapp_360.TEMPLATE_BODY in doc


def test_the_filled_template_has_no_empty_slot():
    text = whatsapp_360.fill_template(["Kai", "L-1", "10", "Google Ads", "Cart +3", "+12125550101", "none"])
    assert "{{" not in text and text.startswith("Hot lead alert from Puffy Lead Desk: Kai, lead number L-1")


def test_codex_l8_a_file_that_cannot_be_checked_is_never_deleted(tmp_path):
    db = tmp_path / "leads.sqlite"
    db.write_bytes(b"this is not a database")
    assert reset.main(db) == 1 and db.exists()


def test_codex_l8_the_live_file_is_never_touched(tmp_path, monkeypatch):
    live = tmp_path / "leads-live.sqlite"
    process_leads(store.connect(live), [HOT], {}, "live", lambda p: [{"result": "sent", "message_id": "wamid.X"}])
    dry = tmp_path / "leads.sqlite"
    process_leads(store.connect(dry), [HOT], {}, "dry_run", lambda p: [{"result": "dry_run"}])
    assert reset.main(dry) == 0 and not dry.exists() and live.exists()


def test_codex_l2_live_runs_cannot_choose_their_database():
    import subprocess
    import sys
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "run_lead_alerts.py"), "--live", "--db", "/tmp/x.sqlite"],
                          capture_output=True, text=True)
    assert done.returncode != 0 and "--db cannot be used with --live" in done.stderr


def test_codex_l2_the_page_shows_live_alerts_from_the_live_file(tmp_path):
    import json
    from returndesk.data import DATA_DIR
    from returndesk.lead_views import overview
    from returndesk.leads import load_leads
    readings = json.loads((DATA_DIR / "lead_chats.json").read_text())
    live = store.connect(tmp_path / "leads-live.sqlite")
    process_leads(live, load_leads(), readings, "live", lambda p: [{"result": "send_unknown", "error": "timeout"}])
    view = overview(DATA_DIR, store.connect(tmp_path / "leads.sqlite"), live_conn=live)
    assert view["mode"] == "live"
    assert sum(r["status"] == "Delivery unknown: check 360dialog" for r in view["rows"]) == 17
    assert sum(r["reason"] == "Delivery unknown: check 360dialog" for r in view["review"]) == 17


def test_codex2_l6_a_return_desk_file_in_its_place_is_never_deleted(tmp_path):
    db = tmp_path / "leads.sqlite"
    conn = store.connect(db)
    store.decide(conn, "REQ-020", "approved", "Sam", "needs_info", {}, final_body="Hi")
    conn.close()
    assert reset.main(db) == 1 and db.exists()


def test_codex2_l6_a_file_without_lead_tables_is_never_deleted(tmp_path):
    import sqlite3
    db = tmp_path / "leads.sqlite"
    sqlite3.connect(db).execute("CREATE TABLE notes (x)").connection.commit()
    assert reset.main(db) == 1 and db.exists()


def test_codex2_l6_live_rows_only_in_the_log_still_block_the_reset(tmp_path):
    db = tmp_path / "leads.sqlite"
    conn = store.connect(db)
    process_leads(conn, [HOT], {}, "dry_run", lambda p: [{"result": "dry_run"}])
    conn.execute("INSERT INTO lead_alert_log (at, mode, submission_id, lead_id, event, detail) "
                 "VALUES ('now', 'live', 'S-9', 'L-9', 'sent', '{}')")
    conn.commit()
    assert reset.main(db) == 1 and db.exists()


@pytest.mark.parametrize("out", ["data/leads-live.sqlite", "data/app.sqlite", "/tmp/lead_chats.json",
                                 "data/orders.csv"])
def test_codex2_l7_chat_readings_can_only_be_written_to_a_readings_file(out):
    import subprocess
    import sys
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "read_lead_chats.py"), "--out", out],
                          capture_output=True, text=True, cwd=ROOT)
    assert done.returncode != 0 and "Refused" in done.stderr
