"""The case view: one case of each status, and the gaps (missing data never crashes it)."""
import copy

import pytest

from returndesk.view import case_view, load_context, queue_rows, snapshot


@pytest.fixture(scope="module")
def base():
    return load_context()


@pytest.fixture
def ctx(base):
    return copy.deepcopy(base)


def test_ready_case_has_a_refund_packet_and_a_draft(ctx):
    v = case_view(ctx, "REQ-020")
    assert v.status == "ready_for_approval" and v.refund["amount_usd"] > 0
    assert v.draft and v.receipt and v.receipt["match_score"] == 1.0
    assert {r[0] for r in v.rule_results} >= {"R8", "R3", "R4", "R1", "R5-R7"}


@pytest.mark.parametrize("rid,status", [("REQ-022", "not_yet_eligible"), ("REQ-009", "needs_info"),
                                        ("REQ-001", "needs_human"), ("REQ-002", "needs_human")])
def test_other_statuses_have_no_refund(ctx, rid, status):
    v = case_view(ctx, rid)
    assert v.status == status and v.refund is None and v.draft


def test_not_yet_case_shows_the_earliest_date(ctx):
    assert case_view(ctx, "REQ-022").earliest_date == "2026-02-27"


def test_unknown_or_bad_ids_give_none(ctx):
    for rid in ("REQ-999", "../x", "", "req-020"):
        assert case_view(ctx, rid) is None


def test_gap_unknown_order_still_shows_the_case(ctx):
    del ctx.orders[ctx.requests["REQ-020"]["order_id"]]
    v = case_view(ctx, "REQ-020")
    assert v.status == "needs_human" and v.order is None and v.draft is None and v.refund is None
    assert v.order_facts == [] and v.product == "unknown order"


def test_gap_no_saved_reading(ctx):
    del ctx.extractions["REQ-020"]
    v = case_view(ctx, "REQ-020")
    assert v.receipt is None and v.status == "needs_human" and "R7_reader_failed" in v.reasons


def test_gap_no_saved_draft(ctx):
    del ctx.drafts["REQ-009"]
    v = case_view(ctx, "REQ-009")
    assert v.draft is None and v.status == "needs_info"


def test_gap_a_draft_for_another_next_step_is_not_used(ctx):
    ctx.drafts["REQ-020"]["next_step"] = "holding"
    assert case_view(ctx, "REQ-020").draft is None


def test_no_receipt_case(ctx):
    v = case_view(ctx, "REQ-009")
    assert v.receipt is None and not v.has_receipt_file


def test_queue_lists_all_40(ctx):
    rows = queue_rows(ctx)
    assert len(rows) == 40 and {r["status"] for r in rows} == {
        "ready_for_approval", "not_yet_eligible", "needs_info", "needs_human"}


def test_snapshot_holds_what_the_approver_saw(ctx):
    v = case_view(ctx, "REQ-020")
    snap = snapshot(v, ctx, final_subject="s", final_body="b", edited=True, edit_warnings=["amount"])
    assert snap["status"] == "ready_for_approval" and snap["original_body"] == v.draft["body"]
    assert snap["final_body"] == "b" and snap["edited"] and snap["edit_warnings"] == ["amount"]
    assert snap["reader_model"] and snap["writer_model"] and len(snap["data_fingerprint"]) == 12


def test_codex3_a_draft_with_an_old_earliest_date_is_not_used(ctx):
    ctx.drafts["REQ-022"]["earliest_date"] = "2026-02-20"
    assert case_view(ctx, "REQ-022").draft is None


def test_codex3_a_draft_for_other_missing_items_is_not_used(ctx):
    ctx.drafts["REQ-028"]["missing"] = ["letterhead"]
    assert case_view(ctx, "REQ-028").draft is None


def test_codex3_a_draft_that_fails_todays_checks_is_not_used(ctx):
    ctx.drafts["REQ-020"]["body"] = ctx.drafts["REQ-020"]["body"].replace("Puffy Support Team", "Refund tomorrow.\n\nPuffy Support Team")
    assert case_view(ctx, "REQ-020").draft is None


def test_codex4_a_swapped_receipt_image_is_not_trusted(ctx, tmp_path):
    import shutil
    data = tmp_path / "data"
    shutil.copytree(ctx.data_dir, data, ignore=shutil.ignore_patterns("app.sqlite", "runs"))
    ctx.data_dir = data
    assert case_view(ctx, "REQ-020").status == "ready_for_approval"
    shutil.copy(data / "receipts" / "REQ-011.png", data / "receipts" / "REQ-020.png")  # another sharp receipt
    v = case_view(ctx, "REQ-020")
    assert v.status == "needs_human" and "R7_reader_failed" in v.reasons and v.refund is None


def test_codex4_a_reading_without_an_image_fingerprint_is_not_trusted(ctx):
    del ctx.extractions["REQ-020"]["image_sha256"]
    assert case_view(ctx, "REQ-020").status == "needs_human"


@pytest.mark.parametrize("amount", ["", "abc", "0", "-50"])
def test_codex7_a_bad_order_amount_never_becomes_a_refund(ctx, amount):
    ctx.order_rows[ctx.requests["REQ-020"]["order_id"]]["amount_usd"] = amount
    v = case_view(ctx, "REQ-020")
    assert v.refund is None and v.status == "needs_human" and "R8_invalid_amount" in v.reasons


def test_codex9_a_broken_saved_reading_stays_on_its_own_case(ctx):
    ctx.extractions["REQ-020"]["extraction"] = {"garbage": True}
    v = case_view(ctx, "REQ-020")
    assert v.status == "needs_human" and "R7_reader_failed" in v.reasons
    assert len(queue_rows(ctx)) == 40


def test_codex9_a_missing_image_stays_on_its_own_case(ctx):
    ctx.requests["REQ-020"]["receipt_file"] = "receipts/missing.png"
    assert case_view(ctx, "REQ-020").status == "needs_human"
    assert len(queue_rows(ctx)) == 40


def test_codex9_a_bad_request_date_does_not_crash(ctx):
    ctx.requests["REQ-020"]["request_date"] = "not a date"
    v = case_view(ctx, "REQ-020")
    assert v.status == "needs_human" and "R8_missing_date" in v.reasons


def test_codex9_an_unexpected_error_shows_as_one_flagged_row(ctx, monkeypatch):
    import returndesk.view as view
    real = view.case_view
    monkeypatch.setattr(view, "case_view", lambda c, rid: (_ for _ in ()).throw(RuntimeError()) if rid == "REQ-020" else real(c, rid))
    rows = view.queue_rows(ctx)
    assert len(rows) == 40 and next(r for r in rows if r["request_id"] == "REQ-020")["flags"] == ["case_error"]


@pytest.mark.parametrize("path", ["../.env.local", "/etc/passwd", "receipts/../../.env.local", "orders.csv",
                                  "receipts/REQ-020.txt", "", None])
def test_codex2_6_attachments_outside_the_receipt_folders_are_never_read(ctx, path):
    from returndesk.image_check import resolve_attachment
    assert resolve_attachment(ctx.data_dir, path) is None
    ctx.requests["REQ-020"]["receipt_file"] = path or ""
    v = case_view(ctx, "REQ-020")
    assert v.status != "ready_for_approval" and v.refund is None


def test_codex2_6_a_real_receipt_resolves(ctx):
    from returndesk.image_check import resolve_attachment
    assert resolve_attachment(ctx.data_dir, "receipts/REQ-020.png").name == "REQ-020.png"
    assert resolve_attachment(ctx.data_dir, "extra/injection_receipt.png") is not None


def test_codex2_9_a_confidence_saved_as_text_does_not_break_the_page(ctx):
    for field in ctx.extractions["REQ-020"]["extraction"].values():
        field["confidence"] = str(field["confidence"])
    v = case_view(ctx, "REQ-020")
    assert all(isinstance(conf, float) for _, _, conf in v.receipt["fields"])


def test_codex2_9_an_unreadable_image_stays_on_its_own_case(ctx, tmp_path):
    import shutil
    data = tmp_path / "data"
    shutil.copytree(ctx.data_dir, data, ignore=shutil.ignore_patterns("app.sqlite", "runs"))
    ctx.data_dir = data
    (data / "receipts" / "REQ-020.png").write_bytes(b"not an image")
    assert case_view(ctx, "REQ-020").status == "needs_human" and len(queue_rows(ctx)) == 40


def test_codex2_11_a_saved_judgement_is_not_used_for_a_different_email(ctx):
    ctx.drafts["REQ-020"]["review_flags"] = ["bypass_flag"]
    assert case_view(ctx, "REQ-020").status == "needs_human"  # the flag applies to its own email
    ctx.requests["REQ-020"]["body"] = "Hello, here is my receipt for the return."
    v = case_view(ctx, "REQ-020")
    assert v.status == "ready_for_approval" and v.draft is None  # new email: no old flag, no old draft
