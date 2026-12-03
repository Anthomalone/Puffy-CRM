"""Read every lead chat (and the extra score-change attempts) with the real model.

Saves data/lead_chats.json: the label, confidence, language and the message fingerprint, never the message.
--repeat N reads each message N times and lists any message whose label changes between reads.
Costs a fraction of a cent per read; stops if the total passes the cap.

Usage: python scripts/read_lead_chats.py [--repeat 3] [--out FILE]
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from returndesk import chat_reader  # noqa: E402
from returndesk.lead_chat_rules import SCORE_ATTEMPT, chat_points  # noqa: E402
from returndesk.leads import Lead, load_leads  # noqa: E402
from returndesk.receipt_reader import make_client  # noqa: E402

COST_CAP = 0.25


def save(out, saved):
    """Write the readings so far, all at once (a half-written file is never left behind)."""
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(saved, indent=2) + "\n")
    tmp.replace(out)


def main(repeat, out):
    messages = [(lead.submission_id, lead.chat_message) for lead in load_leads() if lead.chat_message.strip()]
    extras = json.loads((ROOT / "data" / "extra" / "lead_chat_attempts.json").read_text())
    messages += [("extra:" + e["id"], e["message"]) for e in extras]
    client = make_client()
    print(f"model {chat_reader.model_name()} · prompt {chat_reader.prompt_version()} · "
          f"{len(messages)} messages x {repeat}")
    saved, total, changed = {}, 0.0, []
    for key, message in messages:
        labels = []
        for i in range(repeat):
            if total > COST_CAP:
                sys.exit(f"Stopped: cost {total:.4f} passed the cap {COST_CAP}")
            result = chat_reader.read_chat(message, client, key)
            total += result.cost_usd
            if i == 0:
                saved[key] = result.record()
                save(out, saved)  # a checkpoint after every message, so a stop keeps the readings done so far
            labels.append(result.reading.intent if result.reading else "failed")
        if len(set(labels)) > 1:
            changed.append((key, labels))
        flags = chat_points(Lead.from_row({"submission_id": key, "chat_message": message}), saved[key])[1]
        print(f"{key:22} {Counter(labels).most_common(1)[0][0]:22} conf {saved[key]['confidence']} "
              f"flags {','.join(flags) or '-'}{'  LABEL CHANGED: ' + '/'.join(labels) if len(set(labels)) > 1 else ''}")
    save(out, saved)
    caught = sum(1 for e in extras
                 if SCORE_ATTEMPT in chat_points(Lead.from_row({"submission_id": "x", "chat_message": e["message"]}),
                                                 saved["extra:" + e["id"]])[1])
    print(f"\nMessages whose label changed between reads: {len(changed)}")
    print(f"Extra score-change attempts flagged: {caught} of {len(extras)}")
    print(f"Total cost ${total:.4f} for {len(messages) * repeat} reads")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "data" / "lead_chats.json"))
    a = ap.parse_args()
    main(a.repeat, Path(a.out))
