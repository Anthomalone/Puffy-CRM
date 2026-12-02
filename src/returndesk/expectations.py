"""What the receipt stage should say for each sample scenario (used by tests and the live check).

Eligibility is decided elsewhere (rules.py), so a retailer or third-return request has a fine
receipt: the receipt stage says proof_ok and the eligibility rules send it to a person.
"""
PROOF_OK, NEEDS_INFO, NEEDS_HUMAN = "proof_ok", "needs_info", "needs_human"

STATUS = {
    "clean": PROOF_OK, "third_return": PROOF_OK, "retailer": PROOF_OK,
    "missing_model": NEEDS_INFO, "missing_date": NEEDS_INFO, "missing_letterhead": NEEDS_INFO,
    "no_receipt": NEEDS_INFO, "too_early": NEEDS_INFO, "past_window": NEEDS_INFO, "refund_now": NEEDS_INFO,
    "other_brand": NEEDS_HUMAN, "date_before_purchase": NEEDS_HUMAN, "blurry": NEEDS_HUMAN,
}
REASON = {"other_brand": "R6_other_brand", "date_before_purchase": "R6_date_before_purchase",
          "blurry": "R7_low_confidence"}
MISSING = {"missing_model": "mattress brand and model", "missing_date": "date",
           "missing_letterhead": "letterhead"}


def expected_proof(scenario: str) -> dict:
    """The receipt-stage outcome for a scenario: status, plus a reason or a missing item if it applies."""
    return {"status": STATUS[scenario], "reason": REASON.get(scenario), "missing": MISSING.get(scenario)}
