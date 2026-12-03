"""Load the sample leads. Missing or odd values become "not done", never an error."""
import csv
from dataclasses import dataclass
from pathlib import Path

from .data import DATA_DIR

ACTIONS = ["quiz_completed", "cart_added", "checkout_started", "callback_requested", "comparison_viewed",
           "financing_viewed"]


@dataclass(frozen=True)
class Lead:
    submission_id: str
    lead_id: str
    received_at: str
    first_name: str
    phone: str
    source: str
    quiz_completed: bool
    cart_added: bool
    checkout_started: bool
    callback_requested: bool
    product_page_views: int
    comparison_viewed: bool
    financing_viewed: bool
    product_interest: str
    chat_message: str

    @classmethod
    def from_row(cls, row: dict) -> "Lead":
        def flag(name):
            return (row.get(name) or "").strip().lower() == "yes"

        try:
            views = max(0, int(row.get("product_page_views") or 0))
        except (TypeError, ValueError):
            views = 0
        return cls(row.get("submission_id", ""), row.get("lead_id", ""), row.get("received_at", ""),
                   row.get("first_name", ""), row.get("phone", ""), (row.get("source") or "").strip().lower(),
                   *[flag(a) for a in ACTIONS[:4]], views, *[flag(a) for a in ACTIONS[4:]],
                   row.get("product_interest", ""), row.get("chat_message", ""))


def load_leads(data_dir: Path = DATA_DIR) -> list:
    with open(data_dir / "leads.csv", newline="") as f:
        return [Lead.from_row(r) for r in csv.DictReader(f)]
