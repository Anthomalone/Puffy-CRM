"""Print the sample leads ranked by score, with tier and top reasons (no AI, no cost).

Usage: python scripts/score_leads.py
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from returndesk.data import DATA_DIR  # noqa: E402
from returndesk.lead_chat_rules import score_with_chat  # noqa: E402
from returndesk.leads import load_leads  # noqa: E402

if __name__ == "__main__":
    path = DATA_DIR / "lead_chats.json"
    readings = json.loads(path.read_text()) if path.exists() else {}
    scored = sorted(((score_with_chat(lead, readings), lead) for lead in load_leads()),
                    key=lambda x: (-x[0].score, x[1].received_at))
    for s, lead in scored:
        print(f"{s.score:>2}  {s.tier:<4}  {lead.lead_id}  {lead.submission_id}  {lead.first_name:<8}  "
              f"{', '.join(s.reasons[:3]) or 'no points'}{'  [' + ', '.join(s.flags) + ']' if s.flags else ''}")
    counts = {t: sum(1 for s, _ in scored if s.tier == t) for t in ("hot", "warm", "cold")}
    print(f"\n{len(scored)} submissions: {counts['hot']} hot, {counts['warm']} warm, {counts['cold']} cold")
