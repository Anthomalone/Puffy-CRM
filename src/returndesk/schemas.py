"""What the receipt reader must return. The model fills this in; code checks it before anything uses it.

Every field can be null ("not on the receipt") and carries a confidence from 0 to 1.
"""
from datetime import date
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class TextField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Optional[str]
    confidence: float = Field(ge=0, le=1)


class BoolField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: Optional[bool]
    confidence: float = Field(ge=0, le=1)


class ReceiptExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    organisation: TextField
    receipt_date: TextField  # ISO date, YYYY-MM-DD, or null
    donor_name: TextField
    address: TextField
    item_brand: TextField
    item_model: TextField
    item_size: TextField
    letterhead_present: BoolField
    signature_present: BoolField
    legible: BoolField

    @field_validator("receipt_date")
    @classmethod
    def date_must_be_iso(cls, field: TextField) -> TextField:
        if field.value is not None:
            date.fromisoformat(field.value)  # raises ValueError -> validation error
        return field


TEXT_FIELDS = ["organisation", "receipt_date", "donor_name", "address", "item_brand", "item_model",
               "item_size"]
BOOL_FIELDS = ["letterhead_present", "signature_present", "legible"]


def json_schema() -> dict:
    """The hand-written schema sent to the API (flat and simple, so every provider accepts it)."""
    def field(kind):
        return {"type": "object", "additionalProperties": False, "required": ["value", "confidence"],
                "properties": {"value": {"anyOf": [{"type": kind}, {"type": "null"}]},
                               "confidence": {"type": "number"}}}

    props = {n: field("string") for n in TEXT_FIELDS}
    props.update({n: field("boolean") for n in BOOL_FIELDS})
    return {"type": "object", "additionalProperties": False, "required": list(props),
            "properties": props}
