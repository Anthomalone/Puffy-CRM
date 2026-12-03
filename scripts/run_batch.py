"""Run the return desk over all 40 sample requests and print the acceptance report.

Also saves the report as docs/batch-report.md. By default it uses the saved readings and drafts (no cost).
--live first reads every receipt and writes every draft again with the real models (about $0.20).

Usage: python scripts/run_batch.py [--live]
"""
import argparse
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk.batch import acceptance, refund_problems, run_batch  # noqa: E402
from returndesk.view import STATUS_LABEL, load_context  # noqa: E402


def live_step(script):
    print(f"Running {script} with the real model ...")
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / script)], capture_output=True, text=True)
    tail = [line for line in done.stdout.splitlines() if line.strip()][-6:]
    print("  " + "\n  ".join(tail))
    if done.returncode != 0:
        print(f"FAIL: {script} stopped early ({(done.stderr or done.stdout).strip().splitlines()[-1:]}). "
              "No report was made, so new and old results are never mixed.")
        sys.exit(1)


def versions(records):
    return ", ".join(sorted({f"{r.get('model')} · {r.get('prompt_version', 'not recorded')}" for r in records})) or "none"


def main(live):
    if live:
        live_step("read_receipts.py")
        live_step("write_drafts.py")
    ctx = load_context()
    results = run_batch(ctx)
    checks, sim, cost = acceptance(ctx, results)
    live_db = refund_problems(ctx.data_dir / "app.sqlite", ctx)
    n = len(results)
    matched = sum(r["status"] == r["key_status"] for r in results)
    counts = Counter(r["status"] for r in results)
    first = sum(r["first_try"] for r in results)
    fallbacks = sum(r["fallback"] for r in results)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    lines = [
        "# Batch report: Puffy Return Desk",
        "",
        f"Run: {now} · mode: {'live (receipts read and drafts written again)' if live else 'saved readings and drafts'}",
        f"Data fingerprint {ctx.fingerprint} · policy version {ctx.policy_version}",
        f"Reader: {versions(ctx.extractions.values())}",
        f"Writer: {versions(ctx.drafts.values())}",
        "Synthetic data only. The answer key is used to score results, never to decide them.",
        "",
        "## Results",
        "",
        f"- Requests: {n}; statuses matching the answer key: **{matched} of {n}**",
    ]
    lines += [f"- {STATUS_LABEL[s]}: {counts.get(s, 0)}" for s in STATUS_LABEL]
    lines += [
        f"- Drafts passing the checks first time: {first} of {n}; fixed fallback replies: {fallbacks}",
        f"- Refunds without approval: **{len([p for p in sim['problems'] if 'without' in p])}**; "
        f"requests with more than one refund: **{len([p for p in sim['problems'] if 'refunds' in p])}** "
        f"(approval simulation of all {sim['cases']} cases, {sim['refunds']} refunds for {sim['ready_cases']} ready cases)",
        f"- Average cost per request: **${cost['average']:.4f}** (reader ${cost['reader_cost']:.4f} + writer "
        f"${cost['writer_cost']:.4f} over {n} requests; {cost['reader_records']} reader and "
        f"{cost['writer_records']} writer records; limit $0.05)",
        f"- Live demo database: " + ("not created yet" if not live_db["exists"] else
                                    f"{live_db['decisions']} decisions, {live_db['refunds']} refunds, "
                                    f"{len(live_db['problems'])} problems" +
                                    (": " + "; ".join(live_db["problems"]) if live_db["problems"] else "")),
        "",
        "## Acceptance criteria",
        "",
        "| Check | Result | Cases | Detail |",
        "|---|---|---|---|",
    ]
    lines += [f"| {c.name} | {'PASS' if c.passed else 'FAIL'} | {c.cases} | {c.reason} |" for c in checks]
    mismatched = [r for r in results if r["status"] != r["key_status"]]
    if mismatched:
        lines += ["", "## Statuses that differ from the key", ""]
        lines += [f"- {r['request_id']} ({r['scenario']}): {r['status']}, expected {r['key_status']}" for r in mismatched]
    report = "\n".join(lines) + "\n"
    (ROOT / "docs" / "batch-report.md").write_text(report)
    print(report)
    print("Saved docs/batch-report.md")
    sys.exit(0 if all(c.passed for c in checks) and not mismatched else 1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="read receipts and write drafts again first (about $0.20)")
    main(ap.parse_args().live)
