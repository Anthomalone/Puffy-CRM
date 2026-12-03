"""Unit tests for R5, R6 and R7, built on fake extractions (no model call)."""
import copy
from datetime import date

from returndesk.proof import (NEEDS_HUMAN, NEEDS_INFO, PROOF_OK, addresses_match, check_proof,
                              names_match)
from returndesk.rules import Order
from returndesk.schemas import BOOL_FIELDS, TEXT_FIELDS, ReceiptExtraction

ORDER = Order("ORD-T", "direct", date(2026, 4, 1), date(2026, 4, 5), 0, customer_name="Kai Sample",
              address="100 Example Street, Sampleville, CA 91234", model="Lux", size="Queen")
REQUEST = date(2026, 8, 1)

CLEAN = {n: {"value": "x", "confidence": 0.95} for n in TEXT_FIELDS + BOOL_FIELDS}
CLEAN.update({
    "organisation": {"value": "Example Donation Center", "confidence": 0.95},
    "receipt_date": {"value": "2026-08-05", "confidence": 0.95},
    "donor_name": {"value": "Kai Sample", "confidence": 0.95},
    "address": {"value": "100 Example Street, Sampleville, CA 91234", "confidence": 0.95},
    "item_brand": {"value": "Puffy", "confidence": 0.95},
    "item_model": {"value": "Lux", "confidence": 0.95},
    "item_size": {"value": "Queen", "confidence": 0.95},
    "letterhead_present": {"value": True, "confidence": 0.95},
    "signature_present": {"value": True, "confidence": 0.95},
    "legible": {"value": True, "confidence": 0.95},
})


def extraction(**changes):
    data = copy.deepcopy(CLEAN)
    for key, value in changes.items():
        data[key] = {"value": value, "confidence": 0.95} if not isinstance(value, dict) else value
    return ReceiptExtraction.model_validate(data)


def check(**changes):
    return check_proof(ORDER, REQUEST, extraction(**changes))


def test_clean_receipt_is_proof_ok_with_full_match_score():  # the AC1 case
    result = check()
    assert result.status == PROOF_OK and result.reasons == [] and result.match_score == 1.0


# R5: a receipt with date, mattress model and letterhead is required, and missing items are named
def test_R5_no_receipt_needs_info_and_names_the_receipt():
    result = check_proof(ORDER, REQUEST, None, receipt_attached=False)
    assert result.status == NEEDS_INFO
    assert result.missing == ["donation receipt"] and result.reasons == ["R5_no_receipt"]


def test_R5_null_date_with_high_confidence_needs_info_naming_the_date():
    result = check(receipt_date=None)
    assert result.status == NEEDS_INFO and result.missing == ["date"]


def test_R5_missing_model_needs_info_naming_the_model():
    result = check(item_brand=None, item_model=None)
    assert result.status == NEEDS_INFO and result.missing == ["mattress brand and model"]


def test_R5_missing_letterhead_needs_info_naming_the_letterhead():
    result = check(letterhead_present=False)
    assert result.status == NEEDS_INFO and result.missing == ["letterhead"]


def test_R5_every_missing_item_is_listed():
    result = check(receipt_date=None, letterhead_present=False)
    assert result.missing == ["date", "letterhead"]


# R6: the receipt must match the order
def test_R6_other_brand_needs_a_person():
    result = check(item_brand="Casper")
    assert result.status == NEEDS_HUMAN and "R6_other_brand" in result.reasons


def test_R6_name_mismatch_needs_a_person():
    result = check(donor_name="Pat Stranger")
    assert result.status == NEEDS_HUMAN and result.reasons == ["R6_name_mismatch"]


def test_R6_address_mismatch_needs_a_person():
    result = check(address="101 Example Street, Sampleville, CA 91234")
    assert result.status == NEEDS_HUMAN and result.reasons == ["R6_address_mismatch"]


def test_R6_model_and_size_mismatch_need_a_person():
    assert check(item_model="Cloud").reasons == ["R6_model_mismatch"]
    assert check(item_size="Twin XL").reasons == ["R6_size_mismatch"]


def test_R6_date_before_the_purchase_has_its_own_reason():
    result = check(receipt_date="2026-03-20")
    assert result.status == NEEDS_HUMAN and result.reasons == ["R6_date_before_purchase"]


def test_R6_date_before_the_request_needs_a_person():
    result = check(receipt_date="2026-07-15")
    assert result.status == NEEDS_HUMAN and result.reasons == ["R6_date_before_request"]


def test_R6_date_on_the_request_day_is_allowed():
    assert check(receipt_date="2026-08-01").status == PROOF_OK


def test_R6_st_versus_street_and_case_still_match():
    assert addresses_match("100 Example St., Sampleville, CA 91234", ORDER.address)
    assert names_match("KAI SAMPLE", "Kai Sample") and names_match("Kai J. Sample", "Kai Sample")


def test_R6_near_misses_do_not_match():
    assert not names_match("Kay Sampel", "Kai Sample")
    assert not addresses_match("101 Example Street, Sampleville, CA 91234", ORDER.address)
    assert addresses_match("100 Example Street Apt 4, Sampleville, CA 91234", ORDER.address)


def test_R6_twin_xl_does_not_match_twin():
    order = Order("O", "direct", date(2026, 4, 1), date(2026, 4, 5), 0, "Kai Sample", ORDER.address, "Lux", "Twin")
    assert check_proof(order, REQUEST, extraction(item_size="Twin XL")).reasons == ["R6_size_mismatch"]


# R7: not legible, unsure, or a failed reader goes to a person
def test_R7_not_legible_needs_a_person():
    result = check(legible=False)
    assert result.status == NEEDS_HUMAN and result.reasons == ["R7_low_confidence"]


def test_R7_confidence_under_085_on_a_needed_field_needs_a_person():
    low = {"value": "2026-08-05", "confidence": 0.84}
    assert check(receipt_date=low).reasons == ["R7_low_confidence"]
    ok = {"value": "2026-08-05", "confidence": 0.85}
    assert check(receipt_date=ok).status == PROOF_OK


def test_R7_a_sharpness_failure_overrides_a_confident_model():
    result = check_proof(ORDER, REQUEST, extraction(), image_sharp=False)
    assert result.status == NEEDS_HUMAN and result.reasons == ["R7_low_confidence"]


def test_R7_reader_failed_needs_a_person():
    result = check_proof(ORDER, REQUEST, None, reader_failed=True)
    assert result.status == NEEDS_HUMAN and result.reasons == ["R7_reader_failed"]


# the fixed order of decisions: each overlap
def test_overlap_blurry_and_missing_date_gives_R7_not_R5():
    result = check(legible=False, receipt_date=None)
    assert result.status == NEEDS_HUMAN and result.reasons == ["R7_low_confidence"]


def test_overlap_other_brand_and_missing_date_gives_R6_not_R5():
    result = check(item_brand="Casper", receipt_date=None)
    assert result.status == NEEDS_HUMAN and "R6_other_brand" in result.reasons


def test_overlap_no_receipt_beats_a_failed_reader():
    assert check_proof(ORDER, REQUEST, None, receipt_attached=False, reader_failed=True).status == NEEDS_INFO


def test_overlap_wrong_name_and_missing_letterhead_gives_R6():
    result = check(donor_name="Pat Stranger", letterhead_present=False)
    assert result.status == NEEDS_HUMAN and result.reasons == ["R6_name_mismatch"]


def test_codex2_8_a_blank_reading_counts_as_missing():
    result = check(item_model="   ", item_brand="  ")
    assert result.status == NEEDS_INFO and "mattress brand and model" in result.missing


def test_codex2_8_a_blank_order_field_never_matches_a_blank_reading():
    order = Order("O", "direct", date(2026, 4, 1), date(2026, 4, 5), 0, "Kai Sample", ORDER.address, "", "")
    result = check_proof(order, REQUEST, extraction())
    assert result.status == NEEDS_HUMAN and "R6_model_mismatch" in result.reasons
