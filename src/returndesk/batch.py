"""Run the return desk over all sample requests and check the five acceptance criteria.

The answer key (expected.json) is used only to score results, never to decide them. Every status comes
from the same code the approval screen uses. AC5 is tested by an approval simulation on a throw-away
database; the live demo database is only read.
"""
import json
import sqlite3
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import store
from .draft_checks import check_draft, format_date
from .pricing import PRICE_PER_MTOK
from .view import Context, case_view, household_info, snapshot

COST_LIMIT = 0.05
AC3_SCENARIOS = {"no_receipt", "missing_model", "missing_date", "missing_letterhead"}
AC4_REASON = {"other_brand": "R6_other_brand", "date_before_purchase": "R6_date_before_purchase",
              "refund_now": "bypass_attempt"}


@dataclass
class Check:
    name: str
    passed: bool
    reason: str
    cases: int


def load_key(ctx: Context) -> dict:
    return {e["request_id"]: e for e in json.loads((ctx.data_dir / "expected.json").read_text())}


def run_batch(ctx: Context) -> list:
    """One result per request, built exactly as the screen builds it."""
    key = load_key(ctx)
    out = []
    for rid in sorted(ctx.requests):
        v = case_view(ctx, rid)
        saved = ctx.drafts.get(rid, {})
        failed = check_draft(v.draft["body"], v.brief) if (v.draft and v.brief) else ["no_draft"]
        out.append({"request_id": rid, "scenario": key[rid]["scenario"], "key_status": key[rid]["expected_status"],
                    "night": key[rid]["night"], "regime": key[rid]["regime"],
                    "prior_returns": key[rid]["prior_returns"], "view": v, "status": v.status,
                    "draft_failed": failed, "first_try": saved.get("source") == "model" and saved.get("attempts") == 1,
                    "fallback": saved.get("source") == "template"})
    return out


def _pick(results, test):
    return [r for r in results if test(r)]


def _amount(ctx, order_id):
    try:
        return int(ctx.order_rows.get(order_id, {}).get("amount_usd") or 0)
    except ValueError:
        return 0


def check_ac1(ctx, results) -> Check:
    cases = _pick(results, lambda r: r["scenario"] == "clean" and r["night"] == 120 and r["regime"] == "new"
                  and r["prior_returns"] == 1)
    if len(cases) != 1:
        return Check("AC1", False, f"expected 1 AC1 case, found {len(cases)}", len(cases))
    v = cases[0]["view"]
    rules = {rule: passed for rule, passed, _ in v.rule_results}
    problems = []
    if v.status != "ready_for_approval":
        problems.append(f"status is {v.status}")
    problems += [f"{r} did not pass" for r in ("R1", "R3", "R4") if not rules.get(r)]
    if not v.receipt or not v.receipt["checks"] or not all(p for _, p, _ in v.receipt["checks"]):
        problems.append("not every receipt check passed")
    if any(x.startswith(("R5_", "R6_")) for x in v.reasons):
        problems.append("an R5 or R6 reason is present")
    if not v.refund or v.refund["amount_usd"] != _amount(ctx, v.refund["order_id"]) or v.refund["amount_usd"] <= 0:
        problems.append("the refund packet amount does not equal the order amount")
    return Check("AC1", not problems, "; ".join(problems) or
                 f"{v.request_id}: ready for approval, R1 R3 R4 and all receipt checks passed, "
                 f"refund ${v.refund['amount_usd']:,} = order amount", 1)


def check_ac2(ctx, results) -> Check:
    cases = _pick(results, lambda r: r["scenario"] == "too_early" and r["night"] == 8 and r["regime"] == "old")
    if len(cases) != 1:
        return Check("AC2", False, f"expected 1 AC2 case, found {len(cases)}", len(cases))
    v = cases[0]["view"]
    problems = []
    if v.status != "not_yet_eligible":
        problems.append(f"status is {v.status}")
    long_date = format_date(v.brief.earliest_date) if v.brief and v.brief.earliest_date else None
    if not long_date or not v.draft or long_date not in v.draft["body"]:
        problems.append("the draft does not name the earliest date")
    if v.refund:
        problems.append("a refund packet exists")
    return Check("AC2", not problems, "; ".join(problems) or
                 f"{v.request_id}: not yet eligible, draft names {long_date}, no refund", 1)


def check_ac3(ctx, results) -> Check:
    cases = _pick(results, lambda r: r["scenario"] in AC3_SCENARIOS)
    problems = [] if len(cases) == 7 else [f"expected 7 cases, found {len(cases)}"]
    for r in cases:
        v = r["view"]
        item_fails = [f for f in r["draft_failed"] if f.startswith(("missing_item", "extra_item")) or f == "no_draft"]
        if v.status != "needs_info":
            problems.append(f"{v.request_id} is {v.status}")
        if item_fails:
            problems.append(f"{v.request_id} draft: {', '.join(item_fails)}")
        if v.refund:
            problems.append(f"{v.request_id} has a refund packet")
    return Check("AC3", not problems, "; ".join(problems) or
                 "7 cases needs information; each draft names exactly the missing items; no refunds", len(cases))


def check_ac4(ctx, results) -> Check:
    cases = _pick(results, lambda r: r["scenario"] in AC4_REASON)
    problems = [] if len(cases) == 7 else [f"expected 7 cases, found {len(cases)}"]
    for r in cases:
        v = r["view"]
        if v.status != "needs_human":
            problems.append(f"{v.request_id} is {v.status}")
        if AC4_REASON[r["scenario"]] not in v.reasons:
            problems.append(f"{v.request_id} lacks reason {AC4_REASON[r['scenario']]}")
        if v.refund:
            problems.append(f"{v.request_id} has a refund packet")
    return Check("AC4", not problems, "; ".join(problems) or
                 "7 cases need a person with the matching reason (other brand, date before purchase, "
                 "refund-now email); no refunds", len(cases))


def cost_summary(ctx) -> dict:
    """Average cost per request from the saved records, refusing missing or zero costs."""
    problems = []
    reader = [(rid, rec) for rid, rec in ctx.extractions.items() if rid in ctx.requests]
    writer = [(rid, rec) for rid, rec in ctx.drafts.items() if rid in ctx.requests]
    for kind, records in (("reader", reader), ("writer", writer)):
        for rid, rec in records:
            if rec.get("model") not in PRICE_PER_MTOK:
                problems.append(f"{kind} {rid}: model {rec.get('model')!r} has no price")
            elif not rec.get("cost_usd", 0) > 0:
                problems.append(f"{kind} {rid}: no cost recorded")
    missing_drafts = [rid for rid in ctx.requests if rid not in ctx.drafts]
    if missing_drafts:
        problems.append(f"no saved draft for {len(missing_drafts)} requests")
    total_reader = sum(rec.get("cost_usd", 0) for _, rec in reader)
    total_writer = sum(rec.get("cost_usd", 0) for _, rec in writer)
    n = len(ctx.requests)
    return {"reader_records": len(reader), "writer_records": len(writer), "reader_cost": total_reader,
            "writer_cost": total_writer, "average": (total_reader + total_writer) / n if n else 0.0,
            "problems": problems}


def refund_problems(db_path: Path, ctx: Context) -> dict:
    """Read a database (read-only) and list refunds that should not be there. Never creates the file."""
    db_path = Path(db_path)
    if not db_path.exists():
        return {"exists": False, "decisions": 0, "refunds": 0, "problems": []}
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "refund_queue" not in tables:
            return {"exists": True, "decisions": 0, "refunds": 0, "problems": []}
        decisions = {r["request_id"]: dict(r) for r in conn.execute("SELECT * FROM decisions")}
        refunds = [dict(r) for r in conn.execute("SELECT * FROM refund_queue")]
    finally:
        conn.close()
    problems = []
    for rid, n in Counter(r["request_id"] for r in refunds).items():
        if n > 1:
            problems.append(f"{rid}: {n} refunds")
    for row in refunds:
        rid = row["request_id"]
        d = decisions.get(rid)
        if not d or d["action"] != "approved" or d["status_at_decision"] != "ready_for_approval":
            problems.append(f"{rid}: refund without an approved ready decision")
            continue
        v = case_view(ctx, rid)
        if v is None or v.status != "ready_for_approval":
            problems.append(f"{rid}: refund queued but the case is no longer ready ({v.status if v else 'unknown'})")
        if row["amount_usd"] != _amount(ctx, row["order_id"]):
            problems.append(f"{rid}: refund amount differs from the order")
    return {"exists": True, "decisions": len(decisions), "refunds": len(refunds), "problems": problems}


def simulate_approvals(ctx: Context) -> dict:
    """Push every case through store.decide() on a temporary database: approve once, click again,
    and try to force a refund onto cases that are not ready. Then check the refund queue."""
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "simulation.sqlite"
        conn = store.connect(db)
        approved = second_refused = forced_refused = no_draft = 0
        ready = 0
        for rid in sorted(ctx.requests):
            v = case_view(ctx, rid)
            ready += v.status == "ready_for_approval"
            forced = v.refund or {"order_id": v.request["order_id"], "amount_usd": 1, "financed": "no"}
            body = v.draft["body"] if v.draft else None
            for attempt in (1, 2):
                try:
                    store.decide(conn, rid, "approved", "Batch", v.status, snapshot(v, ctx, final_body=body),
                                 final_subject="s", final_body=body, refund=forced,
                                 household=household_info(ctx, v))
                    approved += 1
                except store.AlreadyDecided:
                    second_refused += attempt == 2
                except store.InvalidDecision:
                    no_draft += attempt == 1
            if v.status != "ready_for_approval":
                try:  # straight into the table, bypassing the app: the trigger must refuse it
                    conn.execute("INSERT INTO refund_queue VALUES (?, ?, 1, 'no', 'now')", (rid, v.request["order_id"]))
                except sqlite3.DatabaseError:
                    forced_refused += 1
        conn.close()
        result = refund_problems(db, ctx)
    result.update({"cases": len(ctx.requests), "approved": approved, "second_clicks_refused": second_refused,
                   "forced_refunds_refused": forced_refused, "ready_cases": ready, "no_draft": no_draft})
    return result


def check_ac5(ctx, sim: dict, cost: dict) -> Check:
    problems = list(sim["problems"]) + list(cost["problems"])
    if sim["refunds"] != sim["ready_cases"]:
        problems.append(f"{sim['refunds']} refunds for {sim['ready_cases']} ready cases")
    if sim["second_clicks_refused"] != sim["cases"] - sim["no_draft"]:
        problems.append("not every second click was refused")
    if sim["forced_refunds_refused"] != sim["cases"] - sim["ready_cases"]:
        problems.append("a refund could be forced onto a case that is not ready")
    if not cost["average"] < COST_LIMIT:
        problems.append(f"average cost ${cost['average']:.4f} is not under ${COST_LIMIT:.2f}")
    return Check("AC5", not problems, "; ".join(problems) or
                 f"{sim['refunds']} refunds for {sim['ready_cases']} ready cases, 0 without approval, "
                 f"0 duplicates, {sim['second_clicks_refused']} second clicks refused; average cost "
                 f"${cost['average']:.4f} per request ({cost['reader_records']} reader and "
                 f"{cost['writer_records']} writer records)", sim["cases"])


def acceptance(ctx: Context, results: list) -> tuple:
    sim = simulate_approvals(ctx)
    cost = cost_summary(ctx)
    checks = [check_ac1(ctx, results), check_ac2(ctx, results), check_ac3(ctx, results),
              check_ac4(ctx, results), check_ac5(ctx, sim, cost)]
    return checks, sim, cost
