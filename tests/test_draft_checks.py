"""Tests for the draft checks and the fixed fallback replies."""
from datetime import date

import pytest

from returndesk.draft_checks import (Brief, check_draft, fallback_draft, format_date, policy_lines_for)

SIG = "\n\nPuffy Support Team"


def brief(step, **kw):
    base = dict(first_name="Kai", order_id="ORD-1140", product="Lux Queen", next_step=step)
    base.update(kw)
    return Brief(**base)


READY = ("Hi Kai,\n\nThank you for sending your donation receipt for your Lux Queen mattress, order "
         "ORD-1140. It matches your order, and a member of our support team will review your request and "
         "be in touch with the next step." + SIG)


def test_a_good_ready_reply_passes_and_order_id_and_product_are_allowed():
    assert check_draft(READY, brief("ready")) == []


def test_amounts_are_rejected():
    assert "amount" in check_draft(READY.replace("matches", "matches your $1,549 order and"), brief("ready"))


@pytest.mark.parametrize("phrase", ["within 5 days", "in a few days", "tomorrow", "by Friday", "today"])
def test_timing_promises_are_rejected(phrase):
    assert "timing_promise" in check_draft(READY.replace("will review", f"will review {phrase} and"), brief("ready"))


@pytest.mark.parametrize("phrase", ["Your refund is approved.", "We guarantee it.", "You will be refunded.",
                                    "Your refund has been issued."])
def test_refund_promises_are_rejected(phrase):
    assert "refund_promise" in check_draft(READY.replace("be in touch", f"be in touch. {phrase} Please", 1), brief("ready"))


@pytest.mark.parametrize("phrase", ["Your request is denied.", "You are not eligible.", "We cannot refund this.",
                                    "This is ineligible."])
def test_denials_are_rejected(phrase):
    assert "denial" in check_draft(READY.replace("be in touch", f"be in touch. {phrase} Please", 1), brief("ready"))


def test_internal_codes_are_rejected():
    assert "internal_code" in check_draft(READY.replace("Thank you", "Code R4_third_return. Thank you"), brief("ready"))


def test_length_and_signature_are_checked():
    assert "length" in check_draft("Hi Kai, thanks." + SIG, brief("holding"))
    assert "signature" in check_draft(READY.replace("Puffy Support Team", "Anna"), brief("ready"))


def test_a_not_yet_reply_needs_the_earliest_date_in_long_form():
    b = brief("not_yet", earliest_date=date(2026, 2, 27), min_nights=14)
    good, _ = None, None
    _, body = fallback_draft(b)
    assert check_draft(body, b) == []
    assert "February 27, 2026" in body
    assert "earliest_date" in check_draft(body.replace("February 27, 2026", "2026-02-27"), b)


def test_a_needs_info_reply_must_name_every_missing_item():
    b = brief("need_items", missing=["date", "letterhead"])
    _, body = fallback_draft(b)
    assert check_draft(body, b) == []
    assert "missing_item:date" in check_draft(body.replace("date", "thing"), b)


def test_a_needs_info_reply_must_not_ask_for_items_that_are_not_missing():
    b = brief("need_items", missing=["date"])
    body = ("Hi Kai,\n\nThank you for your message about your Lux Queen mattress (order ORD-1140). We still "
            "need the date shown on your donation receipt, and the letterhead of the donation center. Please "
            "reply with these." + SIG)
    assert "extra_item:letterhead" in check_draft(body, b)


def test_queen_size_is_not_mistaken_for_a_size_request():
    b = brief("need_items", missing=["date"])
    body = ("Hi Kai,\n\nThank you for your message about your queen size Lux mattress (order ORD-1140). We "
            "still need the date shown on your donation receipt. Please reply with it and our support team "
            "will review it." + SIG)
    assert check_draft(body, b) == []


def test_the_word_update_is_not_the_item_date():
    b = brief("need_items", missing=["donation receipt"])
    body = ("Hi Kai,\n\nThank you for your message about your Lux Queen mattress (order ORD-1140). Please "
            "send your donation receipt. We will update you once our support team has had a look." + SIG)
    assert check_draft(body, b) == []


def test_retailer_reply_must_point_to_the_retailer():
    b = brief("retailer")
    _, body = fallback_draft(b)
    assert check_draft(body, b) == []
    assert "retailer_pointer" in check_draft(READY, b)


def test_holding_reply_with_missing_receipt_names_the_receipt():
    b = brief("holding_with_items", missing=["donation receipt"], policy_lines=policy_lines_for("holding_with_items", ["donation receipt"]))
    _, body = fallback_draft(b)
    assert check_draft(body, b) == []
    assert "missing_item:donation receipt" in check_draft(READY.replace("receipt", "paper"), b)


@pytest.mark.parametrize("step,kw", [
    ("ready", {}), ("not_yet", dict(earliest_date=date(2026, 2, 27), min_nights=14)),
    ("need_items", dict(missing=["donation receipt"])), ("need_items", dict(missing=["date", "letterhead"])),
    ("retailer", {}), ("holding_with_items", dict(missing=["donation receipt"])), ("holding", {}),
])
def test_every_fallback_reply_passes_its_own_checks(step, kw):
    kw = dict(kw)
    kw["policy_lines"] = policy_lines_for(step, kw.get("missing", []))
    b = brief(step, **kw)
    subject, body = fallback_draft(b)
    assert subject and check_draft(body, b) == []


def test_format_date():
    assert format_date(date(2026, 2, 7)) == "February 7, 2026"


@pytest.mark.parametrize("phrase", ["Expect a credit of one hundred dollars.", "You will get 100 dollars back.",
                                    "A store credit is on its way.", "Here is a voucher for you."])
def test_codex2_promises_without_a_dollar_sign_are_rejected(phrase):
    assert "amount" in check_draft(READY.replace("be in touch", f"be in touch. {phrase} Please", 1), brief("ready"))


def test_codex2_credit_card_is_not_mistaken_for_store_credit():
    assert "amount" not in check_draft(READY.replace("matches your order", "matches your order and credit card"), brief("ready"))


def test_codex2_the_subject_is_written_by_code():
    subject, _ = fallback_draft(brief("ready"))
    assert subject == "Your Puffy return request (ORD-1140)"


@pytest.mark.parametrize("phrase", ["Expect a full reimbursement automatically after pickup.",
                                    "Your full refund is on the way.", "You will get your refund soon."])
def test_codex2_2_outcome_promises_without_amounts_are_rejected(phrase):
    assert "refund_promise" in check_draft(READY.replace("be in touch", f"be in touch. {phrase} Please", 1), brief("ready"))


def test_codex2_2_the_policy_sentence_about_a_full_refund_is_allowed():
    b = brief("need_items", missing=["donation receipt"], policy_lines=policy_lines_for("need_items", ["donation receipt"]))
    _, body = fallback_draft(b)
    assert "full refund" in body and check_draft(body, b) == []


def test_codex2_2_thanks_for_writing_today_is_not_a_timing_promise():
    body = READY.replace("Thank you for sending", "Thank you for writing to us today and for sending")
    assert "timing_promise" not in check_draft(body, brief("ready"))
    assert "timing_promise" in check_draft(READY.replace("will review", "will refund today and review"), brief("ready"))
