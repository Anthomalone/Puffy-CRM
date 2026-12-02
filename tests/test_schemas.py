import copy

import pytest
from pydantic import ValidationError

from returndesk.schemas import BOOL_FIELDS, TEXT_FIELDS, ReceiptExtraction, json_schema

GOOD = {n: {"value": "x", "confidence": 0.95} for n in TEXT_FIELDS}
GOOD.update({n: {"value": True, "confidence": 0.95} for n in BOOL_FIELDS})
GOOD["receipt_date"] = {"value": "2026-05-01", "confidence": 0.95}


def test_good_output_is_accepted():
    assert ReceiptExtraction.model_validate(GOOD).receipt_date.value == "2026-05-01"


def test_a_field_not_on_the_receipt_is_null_with_high_confidence():
    data = copy.deepcopy(GOOD)
    data["receipt_date"] = {"value": None, "confidence": 0.97}
    assert ReceiptExtraction.model_validate(data).receipt_date.value is None


def test_confidence_above_one_is_rejected():
    data = copy.deepcopy(GOOD)
    data["donor_name"]["confidence"] = 1.5
    with pytest.raises(ValidationError):
        ReceiptExtraction.model_validate(data)


def test_a_missing_field_is_rejected():
    data = copy.deepcopy(GOOD)
    del data["address"]
    with pytest.raises(ValidationError):
        ReceiptExtraction.model_validate(data)


def test_wrong_type_is_rejected():
    data = copy.deepcopy(GOOD)
    data["legible"]["value"] = "maybe"
    with pytest.raises(ValidationError):
        ReceiptExtraction.model_validate(data)


def test_a_date_that_is_not_iso_is_rejected():
    data = copy.deepcopy(GOOD)
    data["receipt_date"]["value"] = "March 3rd"
    with pytest.raises(ValidationError):
        ReceiptExtraction.model_validate(data)


def test_an_extra_field_is_rejected():
    data = copy.deepcopy(GOOD)
    data["notes"] = {"value": "hello", "confidence": 1}
    with pytest.raises(ValidationError):
        ReceiptExtraction.model_validate(data)


def test_api_schema_lists_every_field():
    schema = json_schema()
    assert set(schema["required"]) == set(TEXT_FIELDS + BOOL_FIELDS)
    assert schema["additionalProperties"] is False
