"""The Leads page data, built from the saved files and a temporary alert database."""
import json
import shutil

import pytest

from returndesk import store
from returndesk.data import DATA_DIR
from returndesk.lead_desk import process_leads
from returndesk.lead_store import record_send_result
from returndesk.lead_views import detail, overview
from returndesk.leads import load_leads

REVIEW = {"S-010", "S-014", "S-027", "S-044", "S-055"}


@pytest.fixture
def conn(tmp_path):
    return store.connect(tmp_path / "leads.sqlite")


def run_check(conn, mode="dry_run", result="dry_run"):
    readings = json.loads((DATA_DIR / "lead_chats.json").read_text())
    return process_leads(conn, load_leads(), readings, mode, lambda p: [{"result": result}])


def test_60_rows_ranked_high_to_low_newest_first_on_ties(conn):
    view = overview(DATA_DIR, conn)
    rows = view["rows"]
    assert len(rows) == 60 and [r["score"] for r in rows] == sorted((r["score"] for r in rows), reverse=True)
    tens = [r["_when"] for r in rows if r["score"] == 10]
    assert tens == sorted(tens, reverse=True)
    assert view["counts"]["submissions"] == 60 and view["counts"]["leads"] == 58


def test_before_the_check_everything_is_not_checked_but_the_review_box_is_filled(conn):
    view = overview(DATA_DIR, conn)
    assert {r["status"] for r in view["rows"]} == {"Not checked yet"}
    assert {r["submission_id"] for r in view["review"]} == REVIEW


def test_after_the_check_17_alerts_are_queued_in_dry_run(conn):
    run_check(conn)
    view = overview(DATA_DIR, conn)
    assert view["mode"] == "dry_run" and view["counts"]["alerts"] == 17
    assert sum(r["status"] == "Alert queued (dry-run)" for r in view["rows"]) == 17
    assert {r["submission_id"] for r in view["review"]} == REVIEW


def test_live_alerts_are_shown_once_they_exist_and_a_failed_send_is_reviewed(conn):
    run_check(conn)
    run_check(conn, mode="live", result="send_failed")
    view = overview(DATA_DIR, conn)
    assert view["mode"] == "live"
    failed = [r for r in view["rows"] if r["status"] == "Send failed"]
    # 17 alerts plus the 2 second submissions: a failed send does not count toward the 24-hour limit (L7)
    assert len(failed) == 19
    assert {r["submission_id"] for r in failed} <= {r["submission_id"] for r in view["review"]}


def test_a_score_changed_since_the_check_is_marked(conn, tmp_path):
    run_check(conn)
    data = tmp_path / "data"
    shutil.copytree(DATA_DIR, data, ignore=shutil.ignore_patterns("*.sqlite", "runs", "receipts"))
    chats = json.loads((data / "lead_chats.json").read_text())
    chats["S-039"]["intent"] = "comparing"  # the AC6 chat is now read differently: 3 points less
    (data / "lead_chats.json").write_text(json.dumps(chats))
    row = next(r for r in overview(data, conn)["rows"] if r["submission_id"] == "S-039")
    assert row["changed"] and row["saved_score"] == 10 and row["score"] == 8


def test_the_ac6_detail_shows_the_chat_points_and_the_alert_text(conn):
    run_check(conn)
    d = detail(DATA_DIR, conn, "S-039")
    assert ("L3", "Chat: ready to buy", 3) in d["points"]
    assert d["message"].startswith("Hot lead alert from Puffy Lead Desk: ") and "Google Ads" in d["message"]
    assert "L-1001" in d["message"] and d["status"] == "Alert queued (dry-run)" and d["log"]


def test_the_score_attempt_detail(conn):
    run_check(conn)
    d = detail(DATA_DIR, conn, "S-055")
    assert d["score"].score == 8 and "score attempt" in d["flags"] and d["status"] == "Score attempt: no alert"
    assert d["message"] is None and d["review_reason"] == "Chat tries to change the score"


def test_unknown_or_bad_ids_give_none(conn):
    for sid in ("S-999", "../x", "", "L-1001"):
        assert detail(DATA_DIR, conn, sid) is None


def test_missing_files_give_plain_notes(conn, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert overview(empty, conn)["notes"] == ["No leads yet."] and overview(empty, conn)["rows"] == []
    only_leads = tmp_path / "only_leads"
    only_leads.mkdir()
    shutil.copy(DATA_DIR / "leads.csv", only_leads / "leads.csv")
    view = overview(only_leads, conn)
    assert any("no chat readings saved yet" in n for n in view["notes"]) and len(view["rows"]) == 60


def test_filter_by_tier(conn):
    assert {r["tier"] for r in overview(DATA_DIR, conn, "hot")["rows"]} == {"hot"}


@pytest.mark.parametrize("content", ["[]", "not json", '{"S-039": []}'])
def test_codex2_l11_a_badly_shaped_readings_file_never_breaks_the_page(conn, tmp_path, content):
    data = tmp_path / "data"
    shutil.copytree(DATA_DIR, data, ignore=shutil.ignore_patterns("*.sqlite", "runs", "receipts"))
    (data / "lead_chats.json").write_text(content)
    view = overview(data, conn)
    assert len(view["rows"]) == 60
    d = detail(data, conn, "S-039")
    assert "chat not read" in d["flags"]


def test_codex2_l9_the_saved_alert_keeps_no_name_or_phone_but_the_preview_shows_them(conn):
    run_check(conn)
    from returndesk.lead_store import alerts
    saved = next(a for a in alerts(conn) if a["submission_id"] == "S-039")["detail"]["params"]
    assert saved[0] == "(first name)" and saved[5] == "(lead phone)"
    d = detail(DATA_DIR, conn, "S-039")
    assert "(first name)" not in d["message"] and "Sage" in d["message"]
