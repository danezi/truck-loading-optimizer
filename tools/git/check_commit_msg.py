#!/usr/bin/env python3
"""Reject commit messages that contain AI attribution or co-author trailers.

Used as a pre-commit ``commit-msg`` hook. The repository owner is the only author of this
project (see CLAUDE.md, section 6.0), so any co-author trailer or AI signature is refused.

Usage:
    python tools/git/check_commit_msg.py <path-to-commit-message-file>

Exit codes:
    0: message accepted.
    1: message contains a forbidden pattern (details printed on stderr).
    2: wrong usage.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

# Patterns are case-insensitive. Keep them specific to avoid false positives in normal text.
FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Co-authored-by trailer", re.compile(r"^\s*co-authored-by\s*:", re.IGNORECASE | re.MULTILINE)),
    ("'Generated with' AI footer", re.compile(r"generated\s+(with|by)\s+\[?claude", re.IGNORECASE)),
    ("Claude Code mention", re.compile(r"claude[\s_-]*code", re.IGNORECASE)),
    ("Anthropic noreply address", re.compile(r"noreply@anthropic\.com", re.IGNORECASE)),
    ("Claude session link", re.compile(r"claude\.(ai|com)/(code|chat)", re.IGNORECASE)),
    ("Robot emoji signature", re.compile("\N{ROBOT FACE}")),
)


def find_violations(message: str) -> list[str]:
    """Return the names of all forbidden patterns found in ``message``.

    Lines starting with ``#`` are git comments and are ignored.
    """
    content = "\n".join(line for line in message.splitlines() if not line.startswith("#"))
    return [name for name, pattern in FORBIDDEN_PATTERNS if pattern.search(content)]


def main(argv: list[str]) -> int:
    """Entry point for the commit-msg hook."""
    if len(argv) != 2:
        print("usage: check_commit_msg.py <commit-message-file>", file=sys.stderr)
        return 2
    message = Path(argv[1]).read_text(encoding="utf-8")
    violations = find_violations(message)
    if violations:
        print("Commit rejected: forbidden content in the commit message:", file=sys.stderr)
        for name in violations:
            print(f"  - {name}", file=sys.stderr)
        print("The repository owner is the only author (CLAUDE.md, section 6.0).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
