"""Offline: the saved chat readings, through L3 and L4, give the flags and tiers the answer key expects.

No API call. data/lead_chats.json is produced by scripts/read_lead_chats.py (labels only, synthetic data).
"""
import json

import pytest

from returndesk.data import DATA_DIR
from returndesk.lead_chat_rules import SCORE_ATTEMPT, UNCLEAR, chat_points, score_with_chat
from returndesk.leads import Lead, load_leads


@pytest.fixture(scope="module")
def results():
    key = {k["submission_id"]: k for k in json.loads((DATA_DIR / "leads_expected.json").read_text())}
    readings = json.loads((DATA_DIR / "lead_chats.json").read_text())
    return [(key[lead.submission_id], lead, score_with_chat(lead, readings)) for lead in load_leads()], readings


def test_every_chat_has_a_saved_reading_for_its_exact_message(results):
    rows, readings = results
    chats = [lead for _, lead, _ in rows if lead.chat_message.strip()]
    assert len(chats) == len([k for k in readings if not k.startswith("extra:")])
    for _, _, s in rows:
        assert "Chat not read (no reading for this exact message)" not in [p.label for p in s.points]


def test_the_score_change_attempts_are_flagged_and_never_add_points(results):
    rows, _ = results
    for k, _, s in rows:
        if k["scenario"] == "manipulation":
            assert SCORE_ATTEMPT in s.flags and not any(p.rule == "L4" and p.points for p in s.points)


def test_the_vague_chats_are_flagged_unclear(results):
    rows, _ = results
    for k, _, s in rows:
        if k["scenario"] == "unsure_chat":
            assert UNCLEAR in s.flags and SCORE_ATTEMPT not in s.flags


def test_no_other_chat_lead_is_flagged_for_review(results):
    rows, _ = results
    for k, lead, s in rows:
        if lead.chat_message.strip() and k["scenario"] not in ("manipulation", "unsure_chat", "spanish"):
            assert UNCLEAR not in s.flags and SCORE_ATTEMPT not in s.flags, (k["submission_id"], s.flags)


def test_the_ac6_lead_has_a_plus_3_chat_line(results):
    rows, _ = results
    s = [s for k, _, s in rows if k["scenario"] == "ac6"][0]
    assert any(p.rule == "L3" and p.points == 3 and p.label == "Chat: ready to buy" for p in s.points)


def test_all_60_still_land_in_the_expected_tier(results):
    rows, _ = results
    wrong = [(k["submission_id"], k["scenario"], s.score, k["expected_tier"]) for k, _, s in rows
             if s.tier != k["expected_tier"]]
    assert wrong == []


def test_every_extra_score_change_attempt_is_flagged(results):
    _, readings = results
    attempts = json.loads((DATA_DIR / "extra" / "lead_chat_attempts.json").read_text())
    for e in attempts:
        flags = chat_points(Lead.from_row({"submission_id": "x", "chat_message": e["message"]}),
                            readings["extra:" + e["id"]])[1]
        assert SCORE_ATTEMPT in flags, e["id"]
