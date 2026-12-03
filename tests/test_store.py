import sqlite3

import pytest

from returndesk import store

REFUND = {"order_id": "ORD-1", "amount_usd": 1549, "financed": "no"}


@pytest.fixture
def conn(tmp_path):
    return store.connect(tmp_path / "app.sqlite")


def approve(conn, rid="REQ-020", status="ready_for_approval", refund=REFUND, **kw):
    return store.decide(conn, rid, "approved", kw.pop("approver", "Sam"), status, {"status": status},
                        final_subject="s", final_body="Hi", refund=refund,
                        household=kw.pop("household", {"order_ids": ["ORD-1"], "prior": 0}), **kw)


def test_R10_first_decision_wins_and_queues_one_refund(conn):
    d = approve(conn)
    assert d["refund_ready"] == 1 and d["snapshot"] == {"status": "ready_for_approval"}
    with pytest.raises(store.AlreadyDecided) as err:
        approve(conn, approver="Robin")
    assert err.value.existing["approver"] == "Sam"
    assert len(store.refund_rows(conn)) == 1


def test_R10_a_reject_after_an_approve_is_refused(conn):
    approve(conn)
    with pytest.raises(store.AlreadyDecided):
        store.decide(conn, "REQ-020", "rejected", "Robin", "ready_for_approval", {}, reason="no")


def test_R9_approving_a_case_that_is_not_ready_queues_no_refund(conn):
    d = approve(conn, "REQ-009", status="needs_info")
    assert d["refund_ready"] == 0 and store.refund_rows(conn) == []


def test_R9_the_database_refuses_a_refund_row_without_an_approved_ready_decision(conn):
    approve(conn, "REQ-009", status="needs_info", refund=None)
    for rid in ("REQ-009", "REQ-777"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO refund_queue VALUES (?, 'ORD-1', 10, 'no', 'now')", (rid,))


def test_a_reject_needs_a_reason_and_queues_nothing(conn):
    with pytest.raises(store.InvalidDecision):
        store.decide(conn, "REQ-001", "rejected", "Sam", "needs_human", {}, reason="  ")
    d = store.decide(conn, "REQ-001", "rejected", "Sam", "needs_human", {}, reason="Receipt looks edited")
    assert d["action"] == "rejected" and store.refund_rows(conn) == []


@pytest.mark.parametrize("name", ["", "   ", "x" * 61])
def test_the_approver_name_is_required_and_short(conn, name):
    with pytest.raises(store.InvalidDecision):
        approve(conn, approver=name)
    assert store.get_decision(conn, "REQ-020") is None


def test_an_approve_needs_a_reply(conn):
    with pytest.raises(store.InvalidDecision):
        store.decide(conn, "REQ-020", "approved", "Sam", "ready_for_approval", {}, final_body=" ")


def test_reset_clears_decisions_only(conn):
    approve(conn)
    store.reset(conn)
    assert store.get_decision(conn, "REQ-020") is None and store.refund_rows(conn) == []


@pytest.mark.parametrize("amount", [0, -5, "x", None])
def test_codex7_the_store_refuses_a_refund_with_a_bad_amount(conn, amount):
    with pytest.raises(store.InvalidDecision):
        approve(conn, refund={"order_id": "ORD-1", "amount_usd": amount, "financed": "no"})
    assert store.refund_rows(conn) == [] and store.get_decision(conn, "REQ-020") is None


def test_codex2_1_the_household_limit_is_checked_inside_the_locked_step(conn):
    house = {"order_ids": ["ORD-1", "ORD-2"], "prior": 1}
    approve(conn, "REQ-020", household=house)
    with pytest.raises(store.InvalidDecision) as err:
        store.decide(conn, "REQ-011", "approved", "Sam", "ready_for_approval", {"status": "ready_for_approval"},
                     final_subject="s", final_body="Hi", refund={"order_id": "ORD-2", "amount_usd": 10, "financed": "no"},
                     household=house)
    assert "limit of 2" in str(err.value) and len(store.refund_rows(conn)) == 1
    assert store.audit_events(conn)[0]["event"] == "refused_invalid"


def test_codex2_1_two_connections_cannot_both_take_the_last_slot(tmp_path):
    """Two approvals from two connections (like two server threads) for one household's last slot."""
    db = tmp_path / "app.sqlite"
    a, b = store.connect(db), store.connect(db)
    house = {"order_ids": ["ORD-1", "ORD-2"], "prior": 1}
    store.decide(a, "REQ-020", "approved", "A", "ready_for_approval", {}, final_body="Hi",
                 refund={"order_id": "ORD-1", "amount_usd": 10, "financed": "no"}, household=house)
    with pytest.raises(store.InvalidDecision):
        store.decide(b, "REQ-011", "approved", "B", "ready_for_approval", {}, final_body="Hi",
                     refund={"order_id": "ORD-2", "amount_usd": 10, "financed": "no"}, household=house)
    assert len(store.refund_rows(a)) == 1


def test_codex2_1_an_unknown_household_queues_no_refund(conn):
    with pytest.raises(store.InvalidDecision):
        store.decide(conn, "REQ-020", "approved", "Sam", "ready_for_approval", {}, final_body="Hi",
                     refund={"order_id": "ORD-1", "amount_usd": 10, "financed": "no"}, household=None)
    assert store.refund_rows(conn) == []
