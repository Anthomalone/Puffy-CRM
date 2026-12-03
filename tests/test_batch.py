"""F7: the batch run and the five acceptance checks, including checks broken on purpose."""
import copy

import pytest

from returndesk import store
from returndesk.batch import acceptance, cost_summary, refund_problems, run_batch
from returndesk.view import case_view, household_info, load_context, snapshot


@pytest.fixture(scope="module")
def base():
    return load_context()


@pytest.fixture
def ctx(base):
    return copy.deepcopy(base)


def checks_for(ctx):
    checks, _, _ = acceptance(ctx, run_batch(ctx))
    return {c.name: c for c in checks}


def test_all_40_statuses_match_and_all_five_checks_pass(ctx):
    results = run_batch(ctx)
    assert len(results) == 40 and all(r["status"] == r["key_status"] for r in results)
    checks = checks_for(ctx)
    assert all(c.passed for c in checks.values()), [c.reason for c in checks.values() if not c.passed]
    assert [checks[n].cases for n in ("AC1", "AC2", "AC3", "AC4", "AC5")] == [1, 1, 7, 7, 40]


def test_AC2_fails_when_the_draft_does_not_name_the_earliest_date(ctx):
    ctx.drafts["REQ-022"]["body"] = ctx.drafts["REQ-022"]["body"].replace("February 27, 2026", "soon")
    c = checks_for(ctx)["AC2"]
    assert not c.passed and "earliest date" in c.reason


def test_AC3_fails_when_a_draft_asks_for_something_that_is_not_missing(ctx):
    ctx.drafts["REQ-028"]["body"] = ctx.drafts["REQ-028"]["body"].replace("Puffy Support Team",
                                                                          "Please also send the letterhead.\n\nPuffy Support Team")
    c = checks_for(ctx)["AC3"]
    assert not c.passed and "REQ-028" in c.reason


def test_AC4_fails_when_a_bypass_email_is_no_longer_caught(ctx):
    ctx.requests["REQ-001"]["body"] = "Hello, please return my mattress."
    c = checks_for(ctx)["AC4"]
    assert not c.passed and "REQ-001" in c.reason


def test_AC1_fails_when_the_receipt_no_longer_matches(ctx):
    ctx.extractions["REQ-020"]["extraction"]["item_size"]["value"] = "King"
    c = checks_for(ctx)["AC1"]
    assert not c.passed


def test_AC5_fails_when_a_cost_is_missing(ctx):
    ctx.drafts["REQ-009"]["cost_usd"] = 0
    assert any("no cost" in p for p in cost_summary(ctx)["problems"])
    assert not checks_for(ctx)["AC5"].passed


def test_AC5_fails_when_a_model_has_no_price(ctx):
    ctx.extractions["REQ-020"]["model"] = "some-new-model"
    assert not checks_for(ctx)["AC5"].passed


def test_a_refund_without_an_approved_decision_is_found(ctx, tmp_path):
    db = tmp_path / "app.sqlite"
    conn = store.connect(db)
    conn.execute("DROP TRIGGER refund_needs_approved_ready_decision")  # simulate a broken database
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute("INSERT INTO refund_queue VALUES ('REQ-009', 'ORD-1180', 10, 'no', 'now')")
    conn.close()
    report = refund_problems(db, ctx)
    assert report["refunds"] == 1 and any("without an approved ready decision" in p for p in report["problems"])


def test_a_refund_whose_case_is_no_longer_ready_is_found(ctx, tmp_path):
    db = tmp_path / "app.sqlite"
    conn = store.connect(db)
    v = case_view(ctx, "REQ-020")
    store.decide(conn, "REQ-020", "approved", "Sam", v.status, snapshot(v, ctx), final_subject="s",
                 final_body="Hi", refund=v.refund, household=household_info(ctx, v))
    conn.close()
    assert refund_problems(db, ctx)["problems"] == []
    del ctx.extractions["REQ-020"]  # the receipt reading is gone: the case now needs a person
    assert any("no longer ready" in p for p in refund_problems(db, ctx)["problems"])


def test_a_missing_live_database_is_reported_and_not_created(ctx, tmp_path):
    db = tmp_path / "nothing.sqlite"
    assert refund_problems(db, ctx)["exists"] is False and not db.exists()


def test_the_live_database_is_only_read(ctx, tmp_path):
    db = tmp_path / "app.sqlite"
    store.connect(db).close()
    before = db.read_bytes()
    refund_problems(db, ctx)
    assert db.read_bytes() == before
