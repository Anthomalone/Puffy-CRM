"""The lead demo reset and the template text in code."""
import importlib.util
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
