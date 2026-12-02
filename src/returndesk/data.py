"""Load the sample CSV files."""
import csv
from datetime import date
from pathlib import Path

from .rules import Order

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"


def load_orders(data_dir: Path = DATA_DIR) -> dict:
    with open(data_dir / "orders.csv", newline="") as f:
        return {row["order_id"]: Order.from_row(row) for row in csv.DictReader(f)}


def load_requests(data_dir: Path = DATA_DIR) -> list:
    with open(data_dir / "requests.csv", newline="") as f:
        return list(csv.DictReader(f))


def request_date(request: dict):
    try:
        return date.fromisoformat(request["request_date"])
    except (KeyError, ValueError):
        return None
