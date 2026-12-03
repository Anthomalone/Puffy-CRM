"""Short fingerprints that say which prompt and which policy produced a result (for the audit log)."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
# The policy is the rules file plus the code that applies it: a change to either changes the version.
POLICY_FILES = [ROOT / "data" / "rules.md", ROOT / "src" / "returndesk" / "policy.py",
                ROOT / "src" / "returndesk" / "rules.py", ROOT / "src" / "returndesk" / "proof.py",
                ROOT / "src" / "returndesk" / "case.py"]


def short_hash(*parts) -> str:
    digest = hashlib.sha256()
    for part in parts:
        digest.update(part if isinstance(part, bytes) else str(part).encode())
        digest.update(b"\0")
    return digest.hexdigest()[:8]


def prompt_version(instructions: str, schema: dict) -> str:
    return short_hash(instructions, json.dumps(schema, sort_keys=True))


def policy_version(files=None) -> str:
    return short_hash(*[(Path(f).read_bytes() if Path(f).exists() else b"missing") for f in (files or POLICY_FILES)])


def text_sha256(text: str) -> str:
    """Fingerprint of a customer email, so a saved judgement is only used for that exact email."""
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()
