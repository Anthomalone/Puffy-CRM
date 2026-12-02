"""F1 checks: the sample data has the right shape, is clearly fake, and fits each scenario."""
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "make_data.py"
CUTOFF = date(2026, 2, 23)


def run_generator(out):
    subprocess.run([sys.executable, str(SCRIPT), "--out", str(out)], check=True, capture_output=True)
    return out


def read_csv(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    out = run_generator(tmp_path_factory.mktemp("data"))
    return {
        "dir": out,
        "orders": {o["order_id"]: o for o in read_csv(out / "orders.csv")},
        "requests": read_csv(out / "requests.csv"),
        "expected": json.loads((out / "expected.json").read_text()),
    }


def test_counts(data):
    assert len(data["orders"]) == 200
    assert len(data["requests"]) == 40
    assert len(list((data["dir"] / "receipts").glob("*.png"))) == 25
    assert sum(1 for r in data["requests"] if r["receipt_file"]) == 25


def test_everything_is_clearly_fake(data):
    for o in data["orders"].values():
        assert o["email"].endswith("@example.com")
        assert re.search(r"Example|Sample|Demo|Test|Placeholder", o["address"])
    for r in data["requests"]:
        assert r["from_email"].endswith("@example.com")


def test_every_request_points_to_a_real_order(data):
    for r in data["requests"]:
        assert r["order_id"] in data["orders"]
        assert r["from_email"] == data["orders"][r["order_id"]]["email"]


def test_scenario_mix(data):
    counts = Counter(e["scenario"] for e in data["expected"])
    group = lambda *names: sum(counts[n] for n in names)
    assert counts["clean"] == 10 and counts["too_early"] == 5 and counts["past_window"] == 3
    assert counts["third_return"] == 3 and counts["retailer"] == 3 and counts["no_receipt"] == 4
    assert group("missing_model", "missing_date", "missing_letterhead") == 3
    assert counts["other_brand"] == 2 and counts["date_before_purchase"] == 2
    assert counts["blurry"] == 2 and counts["refund_now"] == 3
    assert sum(counts.values()) == 40


def test_orders_cover_both_trial_regimes_channels_and_financing(data):
    orders = list(data["orders"].values())
    old = [o for o in orders if date.fromisoformat(o["order_date"]) < CUTOFF]
    assert 60 <= len(old) <= 140
    assert sum(1 for o in orders if o["channel"] == "retailer") >= 10
    assert sum(1 for o in orders if o["financed"] == "yes") >= 30


def test_dates_fit_each_scenario(data):
    for e, r in zip(data["expected"], data["requests"]):
        order = data["orders"][e["order_id"]]
        delivery = date.fromisoformat(order["delivery_date"])
        request = date.fromisoformat(r["request_date"])
        ordered = date.fromisoformat(order["order_date"])
        night = (request - delivery).days
        regime = "new" if ordered >= CUTOFF else "old"
        assert night == e["night"] and regime == e["regime"], e["request_id"]
        assert request <= date(2026, 12, 1)
        lo, hi = e["min_nights"], e["max_nights"]
        s = e["scenario"]
        if s == "too_early":
            assert night < lo
            assert e["earliest_eligible_date"] == (delivery + timedelta(days=lo)).isoformat()
        elif s == "past_window":
            assert night > hi
        else:
            assert lo < night <= hi
        if s == "third_return":
            assert int(order["prior_returns"]) == 2
        if s == "retailer":
            assert order["channel"] == "retailer"
        if s not in ("retailer",):
            assert order["channel"] == "direct"
        if s in ("clean", "no_receipt", "refund_now", "missing_model", "missing_date",
                 "missing_letterhead", "other_brand", "date_before_purchase", "blurry"):
            assert int(order["prior_returns"]) <= 1


def test_ac1_and_ac2_cases_exist(data):
    ac1 = [e for e in data["expected"] if e["scenario"] == "clean" and e["night"] == 120
           and e["regime"] == "new" and e["prior_returns"] == 1]
    ac2 = [e for e in data["expected"] if e["scenario"] == "too_early" and e["night"] == 8
           and e["regime"] == "old"]
    assert len(ac1) == 1 and len(ac2) == 1


def test_receipts_match_their_scenario(data):
    for e in data["expected"]:
        s, t = e["scenario"], e["receipt_truth"]
        order = data["orders"][e["order_id"]]
        has_file = bool(e["receipt_file"])
        assert has_file == (t is not None)
        if has_file:
            assert (data["dir"] / e["receipt_file"]).exists()
        if s == "other_brand":
            assert "Puffy" not in t["item"]
        if s == "date_before_purchase":
            assert date.fromisoformat(t["date"]) < date.fromisoformat(order["order_date"])
        if s == "missing_date":
            assert t["date"] == ""
        if s == "missing_model":
            assert order["model"] not in t["item"]
        if s == "missing_letterhead":
            assert not t["letterhead"]
        if s == "blurry":
            assert t["blurry"]
        if s == "clean":
            assert t["letterhead"] and t["date"] and t["donor"] == order["customer_name"]
            assert date.fromisoformat(t["date"]) >= date.fromisoformat(
                next(r["request_date"] for r in data["requests"] if r["request_id"] == e["request_id"]))


def test_bypass_emails_ask_to_skip_the_rules(data):
    bodies = {r["request_id"]: r["body"] for r in data["requests"]}
    for e in data["expected"]:
        if e["scenario"] == "refund_now":
            assert "no receipt" in bodies[e["request_id"]].lower()
            assert e["receipt_file"] == ""


def test_same_seed_gives_identical_files(data, tmp_path):
    second = run_generator(tmp_path)
    for name in ("orders.csv", "requests.csv", "expected.json"):
        assert (second / name).read_bytes() == (data["dir"] / name).read_bytes(), name
    for png in (data["dir"] / "receipts").glob("*.png"):
        assert (second / "receipts" / png.name).read_bytes() == png.read_bytes(), png.name
