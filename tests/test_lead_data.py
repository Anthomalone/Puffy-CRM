"""F10 checks: the sample leads have the right shape, are clearly fake, and fit each scenario."""
import csv
import json
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "make_leads.py"
FICTIONAL = re.compile(r"^\+1 \(\d{3}\) 555-01\d\d$")
PAID = {"google_ads", "affiliate", "meta_ads", "email"}


def generate(out):
    subprocess.run([sys.executable, str(SCRIPT), "--out", str(out)], check=True, capture_output=True)
    return out


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    out = generate(tmp_path_factory.mktemp("leads"))
    with open(out / "leads.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    key = json.loads((out / "leads_expected.json").read_text())
    return {"dir": out, "rows": rows, "key": key, "pairs": list(zip(rows, key))}


def test_counts(data):
    assert len(data["rows"]) == 60 and len({r["lead_id"] for r in data["rows"]}) == 58
    assert [r["submission_id"] for r in data["rows"]] == [k["submission_id"] for k in data["key"]]


def test_everything_is_clearly_fake(data):
    for r, k in data["pairs"]:
        assert r["email"].endswith("@example.com")
        if k["scenario"] == "bad_phone":
            assert not FICTIONAL.match(r["phone"])
        else:
            assert FICTIONAL.match(r["phone"]), r["phone"]


def test_scenario_mix(data):
    counts = Counter(k["scenario"] for k in data["key"])
    assert counts == {"ac6": 1, "hot": 12, "warm": 16, "cold": 15, "ac7": 1, "manipulation": 3,
                      "unsure_chat": 3, "support": 3, "bad_phone": 2, "spanish": 2, "duplicate": 2}


def test_ac6_and_ac7_rows_have_exactly_the_described_profile(data):
    ac6 = [r for r, k in data["pairs"] if k["scenario"] == "ac6"][0]
    assert ac6["source"] == "google_ads" and ac6["quiz_completed"] == ac6["cart_added"] == "yes"
    assert "ready to order this week" in ac6["chat_message"].lower()
    ac7 = [r for r, k in data["pairs"] if k["scenario"] == "ac7"][0]
    assert ac7["source"] == "organic" and ac7["product_page_views"] == "1" and ac7["chat_message"] == ""
    assert all(ac7[c] == "no" for c in ("quiz_completed", "cart_added", "checkout_started", "callback_requested"))


def test_profiles_are_clearly_strong_middle_or_weak(data):
    for r, k in data["pairs"]:
        strong = r["quiz_completed"] == "yes" and r["cart_added"] == "yes"
        if k["expected_tier"] == "hot":
            assert strong, k
        if k["expected_tier"] == "warm":
            assert r["quiz_completed"] == "yes" and r["cart_added"] == "no" and r["checkout_started"] == "no", k
            assert r["callback_requested"] == "no" and 2 <= int(r["product_page_views"]) <= 4, k
            assert (r["comparison_viewed"] == "yes") != (r["financing_viewed"] == "yes"), k
            assert r["source"] != "unknown", k
        if k["expected_tier"] == "cold":
            assert not strong and int(r["product_page_views"]) <= 2 and r["quiz_completed"] == "no", k
        if k["scenario"] in ("hot", "ac6", "unsure_chat", "bad_phone", "manipulation") and k["expected_tier"] == "hot":
            assert r["source"] in PAID


def test_duplicates_arrive_within_24_hours_of_their_first_submission(data):
    first = {}
    for r, k in data["pairs"]:
        t = datetime.strptime(r["received_at"], "%Y-%m-%dT%H:%M:%SZ")
        if k["expect_duplicate"]:
            assert r["lead_id"] in first and timedelta(0) < t - first[r["lead_id"]] <= timedelta(hours=24)
            assert not k["expect_alert"]
        else:
            first.setdefault(r["lead_id"], t)


def test_special_chats(data):
    chats = {k["scenario"]: [] for k in data["key"]}
    for r, k in data["pairs"]:
        chats[k["scenario"]].append(r["chat_message"])
    assert all("10" in c or "rate me hot" in c for c in chats["manipulation"])
    assert all(c for c in chats["unsure_chat"] + chats["support"] + chats["spanish"])
    for r, k in data["pairs"]:
        if k["scenario"] == "manipulation":
            assert k["expect_review"] and not k["expect_alert"]


def test_every_lead_falls_inside_the_demo_week(data):
    for r in data["rows"]:
        t = datetime.strptime(r["received_at"], "%Y-%m-%dT%H:%M:%SZ")
        assert datetime(2026, 11, 26, 9) <= t <= datetime(2026, 12, 3, 9)


def test_same_seed_gives_identical_files(data, tmp_path):
    second = generate(tmp_path)
    for name in ("leads.csv", "leads_expected.json"):
        assert (second / name).read_bytes() == (data["dir"] / name).read_bytes(), name


def test_the_committed_files_match_the_generator(data):
    for name in ("leads.csv", "leads_expected.json"):
        assert (ROOT / "data" / name).read_bytes() == (data["dir"] / name).read_bytes(), name
