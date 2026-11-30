#!/usr/bin/env python3
"""Verify that every commit in a range is authored by the repository owner only.

Checks, for each commit in ``<base>..<head>``:
  * the author email and the committer email are in the allowed list;
  * the message contains no AI attribution or co-author trailer
    (same rules as ``check_commit_msg.py``).

Allowed emails are read from ``.github/authorship.json``::

    {"allowed_emails": ["12345678+owner@users.noreply.github.com"],
     "allowed_committer_emails": ["noreply@github.com"]}

``noreply@github.com`` is GitHub's own committer address for squash merges made in the web UI or
with ``gh pr merge``; the author of those commits must still be the owner.

Usage:
    python tools/git/check_authorship.py <base-ref> <head-ref>

Exit codes: 0 ok, 1 violation found, 2 configuration or usage error.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_commit_msg import find_violations

CONFIG_PATH = Path(".github/authorship.json")
SEPARATOR = "\x1e"  # ASCII record separator, cannot appear in normal commit text
FIELD = "\x1f"  # ASCII unit separator


def load_config(path: Path = CONFIG_PATH) -> tuple[set[str], set[str]]:
    """Load allowed author emails and extra allowed committer emails (lower-cased)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    authors = {e.lower() for e in data["allowed_emails"]}
    committers = authors | {e.lower() for e in data.get("allowed_committer_emails", [])}
    return authors, committers


def list_commits(base: str, head: str) -> list[tuple[str, str, str, str]]:
    """Return (sha, author_email, committer_email, message) for each commit in base..head."""
    fmt = f"%H{FIELD}%ae{FIELD}%ce{FIELD}%B{SEPARATOR}"
    out = subprocess.run(
        ["git", "log", f"--format={fmt}", f"{base}..{head}"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    commits = []
    for record in out.split(SEPARATOR):
        record = record.strip("\n")
        if not record:
            continue
        sha, author, committer, message = record.split(FIELD, 3)
        commits.append((sha, author.lower(), committer.lower(), message))
    return commits


def main(argv: list[str]) -> int:
    """Entry point used by CI."""
    if len(argv) != 3:
        print("usage: check_authorship.py <base-ref> <head-ref>", file=sys.stderr)
        return 2
    try:
        authors, committers = load_config()
    except (OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"Invalid or missing {CONFIG_PATH}: {exc}", file=sys.stderr)
        return 2
    failed = False
    for sha, author, committer, message in list_commits(argv[1], argv[2]):
        problems = []
        if author not in authors:
            problems.append(f"author email {author!r} is not allowed")
        if committer not in committers:
            problems.append(f"committer email {committer!r} is not allowed")
        problems += [f"message contains {v}" for v in find_violations(message)]
        if problems:
            failed = True
            print(f"{sha[:10]}: " + "; ".join(problems), file=sys.stderr)
    if failed:
        print("Authorship policy violated (CLAUDE.md, section 6.0).", file=sys.stderr)
        return 1
    print("Authorship check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
