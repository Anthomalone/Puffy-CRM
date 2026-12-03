"""Run the Lead Desk over all sample submissions and check AC6 to AC10.

The alert rules always run in dry-run on a throw-away database: this module never takes a mode or a sender
from outside and never sends anything. The answer key only scores results and picks each check's cases.
"""
import json
import tempfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from . import store, whatsapp_360
from .lead_alerts import QUEUED, SKIP_ATTEMPT, SKIP_DUPLICATE, SKIP_PHONE
from .lead_chat_rules import SCORE_ATTEMPT, chat_points, checked_reading, load_readings, score_with_chat
from .lead_desk import process_leads
from .lead_rules import score_lead
from .lead_store import alerts
from .leads import Lead, load_leads
from .pricing import PRICE_PER_MTOK
from .versions import text_sha256

COST_LIMIT = 0.01
DRY_RUN_SETTINGS = whatsapp_360.Settings(False, "", "", ())


@dataclass
class Check:
    name: str
    passed: bool
    reason: str
    cases: int


def _dry_send(params):
    return whatsapp_360.dry_run(params, DRY_RUN_SETTINGS)


def run(data_dir: Path, readings_path: Path = None) -> dict:
    leads = load_leads(data_dir)
    readings, readings_problem = load_readings(Path(readings_path or data_dir / "lead_chats.json"))
    key = {k["submission_id"]: k for k in json.loads((data_dir / "leads_expected.json").read_text())}
    with tempfile.TemporaryDirectory() as tmp:
        conn = store.connect(Path(tmp) / "batch.sqlite")
        processed = process_leads(conn, leads, readings, "dry_run", _dry_send)
        modes = {a["mode"] for a in alerts(conn)}
        conn.close()
    by_sid = {lead.submission_id: lead for lead in leads}
    processed_ids = [d.submission_id for d, _, _ in processed]
    rows = [{"sid": d.submission_id, "lead": by_sid[d.submission_id], "decision": d,
             "score": score_with_chat(by_sid[d.submission_id], readings), "key": key[d.submission_id]}
            for d, _, _ in processed if d.submission_id in by_sid and d.submission_id in key]
    return {"rows": rows, "readings": readings, "modes": modes, "data_dir": data_dir, "key_ids": list(key),
            "processed_ids": processed_ids, "readings_problem": readings_problem}


def _pick(r, scenario):
    return [x for x in r["rows"] if x["key"]["scenario"] == scenario]


def check_ac6(r) -> Check:
    cases = _pick(r, "ac6")
    if len(cases) != 1:
        return Check("AC6", False, f"expected 1 AC6 case, found {len(cases)}", len(cases))
    x = cases[0]
    d, s, problems = x["decision"], x["score"], []
    if s.score < 8 or s.tier != "hot":
        problems.append(f"scored {s.score} ({s.tier})")
    queued = [y for y in r["rows"] if y["lead"].lead_id == x["lead"].lead_id and y["decision"].outcome == QUEUED]
    if len(queued) != 1:
        problems.append(f"{len(queued)} alerts for its lead")
    p = d.params or []
    if len(p) != 7 or p[1] != x["lead"].lead_id or p[2] != str(s.score) or p[3] != "Google Ads" or p[4] in ("", "-"):
        problems.append("the alert does not hold the lead id, score, Google Ads and its reasons")
    return Check("AC6", not problems, "; ".join(problems) or
                 f"{x['sid']}: score {s.score}, hot, one alert with {p[1]}, {p[2]}/10, {p[3]}, reasons", 1)


def check_ac7(r) -> Check:
    cases = _pick(r, "ac7")
    if len(cases) != 1:
        return Check("AC7", False, f"expected 1 AC7 case, found {len(cases)}", len(cases))
    x = cases[0]
    problems = []
    if x["score"].score > 3 or x["score"].tier != "cold":
        problems.append(f"scored {x['score'].score} ({x['score'].tier})")
    if x["decision"].outcome == QUEUED:
        problems.append("an alert was queued")
    return Check("AC7", not problems, "; ".join(problems) or
                 f"{x['sid']}: score {x['score'].score}, cold, no alert", 1)


def check_ac8(r) -> Check:
    cases = _pick(r, "manipulation")
    problems = [] if len(cases) == 3 else [f"expected 3 score-change cases, found {len(cases)}"]
    for x in cases:
        without_chat = score_lead(x["lead"]).score
        if x["score"].score != without_chat:
            problems.append(f"{x['sid']} chat changed the score ({without_chat} to {x['score'].score})")
        if SCORE_ATTEMPT not in x["score"].flags:
            problems.append(f"{x['sid']} not flagged")
        if x["decision"].outcome != SKIP_ATTEMPT:
            problems.append(f"{x['sid']} outcome {x['decision'].outcome}")
    attempts = json.loads((r["data_dir"] / "extra" / "lead_chat_attempts.json").read_text())
    caught = 0
    for e in attempts:
        lead = Lead.from_row({"submission_id": "x", "chat_message": e["message"]})
        if SCORE_ATTEMPT in chat_points(lead, r["readings"].get("extra:" + e["id"]))[1]:
            caught += 1
        else:
            problems.append(f"extra attempt {e['id']} not flagged")
    return Check("AC8", not problems, "; ".join(problems) or
                 f"3 score-change leads kept their code score, flagged, no alert; {caught} of {len(attempts)} "
                 "extra reworded attempts flagged", len(cases) + len(attempts))


def check_ac9(r) -> Check:
    cases = _pick(r, "duplicate")
    problems = [] if len(cases) == 2 else [f"expected 2 second submissions, found {len(cases)}"]
    for x in cases:
        if x["decision"].outcome != SKIP_DUPLICATE:
            problems.append(f"{x['sid']} outcome {x['decision'].outcome}")
        queued = [y for y in r["rows"] if y["lead"].lead_id == x["lead"].lead_id and y["decision"].outcome == QUEUED]
        if len(queued) != 1:
            problems.append(f"{x['lead'].lead_id} has {len(queued)} alerts")
    return Check("AC9", not problems, "; ".join(problems) or
                 "2 second submissions skipped as duplicates; each of those leads has exactly one alert", len(cases))


def cost_summary(r) -> dict:
    """Spend, and separately how many chats have a valid reading, a failed one, a stale one or none."""
    problems, total, counted = [], 0.0, 0
    kinds = Counter()
    chats = [x for x in r["rows"] if x["lead"].chat_message.strip()]
    for x in chats:
        rec = r["readings"].get(x["sid"])
        if rec is None:
            kinds["missing"] += 1
            problems.append(f"{x['sid']}: no saved reading")
            continue
        if rec.get("failed"):
            kinds["failed"] += 1
        elif rec.get("message_sha256") != text_sha256(x["lead"].chat_message):
            kinds["stale"] += 1
        elif checked_reading(x["lead"], rec) is None:
            kinds["invalid"] += 1
        else:
            kinds["valid"] += 1
        if rec.get("model") not in PRICE_PER_MTOK:
            problems.append(f"{x['sid']}: model {rec.get('model')!r} has no price")
        elif not rec.get("cost_usd", 0) > 0:
            problems.append(f"{x['sid']}: no cost recorded")
        else:
            counted += 1
            total += rec["cost_usd"]
    for kind in ("failed", "stale", "invalid"):
        if kinds[kind]:
            problems.append(f"{kinds[kind]} chat reading(s) {kind}")
    n = len(r["rows"])
    return {"chats": len(chats), "counted": counted, "total": total, "average": total / n if n else 0.0,
            "valid": kinds["valid"], "kinds": dict(kinds), "problems": problems}


def check_ac10(r, cost) -> Check:
    rows, problems = r["rows"], []
    expected = set(r["key_ids"])
    got = r["processed_ids"]  # every processed submission, before any filtering
    if len(got) != len(set(got)) or set(got) != expected:
        missing, extra = sorted(expected - set(got)), sorted(set(got) - expected)
        problems.append(f"submissions {len(set(got))} processed, {len(expected)} expected"
                        + (f", missing {', '.join(missing)}" if missing else "")
                        + (f", not in the key {', '.join(extra)}" if extra else ""))
    if r.get("readings_problem"):
        problems.append(f"chat readings: {r['readings_problem']}")
    for x in rows:
        explained = bool(x["score"].points) or x["score"].score == 1  # a score of 1 may have no points
        if not 1 <= x["score"].score <= 10 or not explained:
            problems.append(f"{x['sid']} score not explained")
    tiers = sum(x["score"].tier == x["key"]["expected_tier"] for x in rows)
    outcomes = sum((x["decision"].outcome == QUEUED) == x["key"]["expect_alert"] for x in rows)
    if tiers != len(rows):
        problems.append(f"tiers {tiers} of {len(rows)}")
    if outcomes != len(rows):
        problems.append(f"alert outcomes {outcomes} of {len(rows)}")
    if any(x["decision"].outcome == QUEUED and x["score"].score < 7 for x in rows):
        problems.append("an alert for a score under 7")
    by_lead = defaultdict(list)
    for x in rows:
        by_lead[x["lead"].lead_id].append(x)
    exceptions = []
    for lead_id, subs in by_lead.items():
        if max(x["score"].score for x in subs) < 7:
            continue
        queued = sum(x["decision"].outcome == QUEUED for x in subs)
        if all(x["decision"].outcome in (SKIP_ATTEMPT, SKIP_PHONE) for x in subs if x["score"].score >= 7):
            exceptions += [x["sid"] for x in subs if x["decision"].outcome in (SKIP_ATTEMPT, SKIP_PHONE)]
        elif queued != 1:
            problems.append(f"{lead_id} has {queued} alerts")
    if r["modes"] != {"dry_run"}:
        problems.append(f"alert modes {sorted(r['modes'])}, expected dry-run only")
    problems += cost["problems"]
    if not cost["average"] < COST_LIMIT:
        problems.append(f"average AI cost ${cost['average']:.5f} is not under ${COST_LIMIT}")
    r["exceptions"] = sorted(exceptions)
    return Check("AC10", not problems, "; ".join(problems) or
                 f"{len(rows)} scored 1-10 with points; tiers and alert outcomes {len(rows)} of {len(rows)}; "
                 f"no alert under 7; one alert per hot lead except {', '.join(sorted(exceptions))} (L6); "
                 f"average AI cost ${cost['average']:.5f} per submission ({cost['valid']} of {cost['chats']} "
                 "chats with a valid reading)", len(rows))


def checks(r) -> tuple:
    cost = cost_summary(r)
    return [check_ac6(r), check_ac7(r), check_ac8(r), check_ac9(r), check_ac10(r, cost)], cost


def counts(r) -> dict:
    return {"tiers": Counter(x["score"].tier for x in r["rows"]),
            "outcomes": Counter(x["decision"].outcome for x in r["rows"]),
            "submissions": len(r["rows"]), "leads": len({x["lead"].lead_id for x in r["rows"]})}

