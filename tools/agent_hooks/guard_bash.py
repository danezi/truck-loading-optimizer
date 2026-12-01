"""Pre-command hook: block destructive shell commands before the coding agent runs them.

Registered in ``.claude/settings.json`` as a ``PreToolUse`` hook for the ``Bash`` tool (plan step
P0.18). The hook receives the tool call as JSON on stdin and exits with code 2 to block it; the
message on stderr tells the agent why. It complements the static ``deny`` rules of the settings,
which only match command prefixes, by looking inside compound commands (``a && b; c | d``) and at
the current branch.

Blocked:

- ``rm`` with recursive and force flags on the filesystem root, the home directory, a drive root,
  ``*`` at those places, or with ``--no-preserve-root``;
- force pushes (``--force``, ``-f``, ``--force-with-lease``, ``+refspec``) that target ``main``
  or that name no branch while ``main`` is checked out;
- ``git reset --hard`` while ``main`` is checked out (local work on main would be lost);
- ``--no-verify`` on ``git commit`` or ``git push`` (hooks must never be bypassed);
- changing the git identity (``git config user.name`` / ``user.email``);
- deleting ``main`` (locally or on the remote).

The guard fails closed: if it cannot parse its input, the command is blocked. It uses only the
standard library so that it runs with any Python 3 on the PATH.

Exit codes: 0 allow, 2 block.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

MAIN = "main"
BLOCK = 2
ALLOW = 0

_SEPARATORS = re.compile(r"&&|\|\||[;|&\n]")
# Compared in lower case.
_DANGEROUS_RM_TARGETS = frozenset(
    {
        "/", "/*", "~", "~/", "~/*", "$home", "${home}", "$home/", "$home/*", "*", ".", "./",
        "..", "/c", "/c/", "/d", "/d/", "c:", "c:/", "c:\\", "d:", "d:/", "d:\\",
    }
)  # fmt: skip

BranchLookup = Callable[[str | None], str | None]


def current_branch(cwd: str | None) -> str | None:
    """Return the checked-out branch in ``cwd``, or ``None`` outside a repository."""
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    branch = result.stdout.strip()
    return branch if result.returncode == 0 and branch else None


_HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def strip_heredocs(command: str) -> str:
    """Remove the bodies of here-documents: they are data passed to a command, not commands."""
    lines = command.split("\n")
    kept: list[str] = []
    terminators: list[str] = []
    for line in lines:
        if terminators:
            if line.strip() == terminators[0]:
                terminators.pop(0)
            continue
        kept.append(line)
        terminators.extend(match.group(2) for match in _HEREDOC.finditer(line))
    return "\n".join(kept)


_OPERATORS = {";", "&", "&&", "|", "||", "\n", "(", ")"}


def _tokenise(command: str) -> list[str]:
    """Split a command line into words and operators, respecting quotes.

    Operators (``;``, ``&&``, ``|``, newlines, ...) inside quoted strings stay part of the word,
    so a commit message that mentions a dangerous option is not mistaken for a command.

    Raises:
        ValueError: If the quoting is unbalanced.
    """
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|()\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    return list(lexer)


def _coarse_parts(command: str) -> list[list[str]]:
    """Fallback for unbalanced quoting: split on operators, then on whitespace.

    It can only make a dangerous word more visible, never hide one, so the checks stay safe.
    """
    return [part.split() for part in _SEPARATORS.split(command)]


def split_commands(command: str) -> list[list[str]]:
    """Split a shell command line into simple commands, each as a list of words."""
    text = strip_heredocs(command)
    try:
        tokens = _tokenise(text)
    except ValueError:
        parts = _coarse_parts(text)
    else:
        parts = []
        current: list[str] = []
        for token in tokens:
            if token in _OPERATORS:
                parts.append(current)
                current = []
            else:
                current.append(token)
        parts.append(current)
    commands: list[list[str]] = []
    for words in parts:
        # Drop leading environment assignments and wrappers such as `sudo` or `command`.
        while words and (re.match(r"^\w+=", words[0]) or words[0] in {"sudo", "command", "env"}):
            words = words[1:]
        if words:
            commands.append(words)
    return commands


def _git_args(words: Sequence[str]) -> list[str] | None:
    """Return the arguments after ``git`` and its global options, or ``None`` if not git."""
    if not words or Path(words[0]).name not in {"git", "git.exe"}:
        return None
    args = list(words[1:])
    while args and args[0].startswith("-"):
        takes_value = args[0] in {"-C", "-c", "--git-dir", "--work-tree"}
        args = args[2:] if takes_value else args[1:]
    return args


def _check_rm(words: Sequence[str]) -> str | None:
    if not words or Path(words[0]).name not in {"rm", "rm.exe"}:
        return None
    flags = "".join(w.lstrip("-") for w in words[1:] if re.match(r"^-[a-zA-Z]+$", w))
    long_flags = {w for w in words[1:] if w.startswith("--")}
    recursive = "r" in flags.lower() or "--recursive" in long_flags
    force = "f" in flags or "--force" in long_flags
    if "--no-preserve-root" in long_flags:
        return "rm --no-preserve-root is never allowed"
    targets = [w for w in words[1:] if not w.startswith("-")]
    dangerous = [t for t in targets if t.rstrip().lower() in _DANGEROUS_RM_TARGETS]
    if recursive and force and dangerous:
        return f"rm -rf on {', '.join(dangerous)} would delete far more than intended"
    return None


def _check_git(args: Sequence[str], branch: str | None) -> str | None:
    if not args:
        return None
    sub, rest = args[0], list(args[1:])
    reads = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin"}
    if sub == "config" and any(a in {"user.name", "user.email"} for a in rest):
        if reads & set(rest):
            return None
        return "the git identity is fixed by the owner (CLAUDE.md 6.0)"
    if sub in {"commit", "push"} and "--no-verify" in rest:
        return "--no-verify bypasses the authorship and secret-scanning hooks (CLAUDE.md 6.0)"
    if sub == "commit" and any(re.match(r"^-[a-zA-Z]*n[a-zA-Z]*$", a) for a in rest):
        return "git commit -n bypasses the hooks (CLAUDE.md 6.0)"
    if sub == "reset" and "--hard" in rest and branch == MAIN:
        return "git reset --hard on main would discard work; use a branch"
    if sub == "branch" and any(a in {"-D", "-d", "--delete"} for a in rest) and MAIN in rest:
        return "main must never be deleted"
    if sub == "push":
        refs = [a for a in rest if not a.startswith("-")]
        targets = refs[1:]  # the first word is the remote
        if "--delete" in rest and any(
            t.split(":")[-1] in {MAIN, f"refs/heads/{MAIN}"} for t in targets
        ):
            return "main must never be deleted on the remote"
        if any(t in {f":{MAIN}", f":refs/heads/{MAIN}"} for t in targets):
            return "main must never be deleted on the remote"
        forced = any(
            a in {"--force", "-f", "--force-with-lease", "--force-if-includes"}
            or a.startswith("--force-with-lease=")
            or (re.match(r"^-[a-zA-Z]+$", a) is not None and "f" in a)
            for a in rest
        ) or any(t.startswith("+") for t in targets)
        hits_main = any(
            t.lstrip("+").split(":")[-1] in {MAIN, f"refs/heads/{MAIN}"} for t in targets
        )
        implicit_main = not targets and branch == MAIN
        if forced and (hits_main or implicit_main or "--all" in rest or "--mirror" in rest):
            return "force pushes to main are forbidden (protected branch, CLAUDE.md 6.1)"
    return None


def check_command(
    command: str, cwd: str | None, branch_of: BranchLookup = current_branch
) -> str | None:
    """Return why ``command`` must be blocked, or ``None`` when it may run.

    Args:
        command: The shell command line the agent wants to run.
        cwd: Working directory of the command (used to find the current branch).
        branch_of: Function returning the checked-out branch for a directory (injected in tests).
    """
    branch = branch_of(cwd)
    for words in split_commands(command):
        git = _git_args(words)
        if git is not None and git[:1] in (["switch"], ["checkout"]):
            names = [a for a in git[1:] if not a.startswith("-")]
            if names:
                branch = names[-1]
        reason = _check_rm(words) or (_check_git(git, branch) if git is not None else None)
        if reason:
            return reason
    return None


def main(stdin_text: str, branch_of: BranchLookup = current_branch) -> int:
    """Evaluate one hook call; print the reason on stderr and return the exit code."""
    try:
        payload = json.loads(stdin_text)
        tool_input = payload.get("tool_input") or {}
        command = tool_input.get("command", "")
        cwd = payload.get("cwd")
        if not isinstance(command, str):
            raise TypeError("command must be a string")
    except (ValueError, TypeError, AttributeError) as exc:
        print(f"Blocked: the command guard could not read its input ({exc}).", file=sys.stderr)
        return BLOCK
    reason = check_command(command, cwd if isinstance(cwd, str) else None, branch_of)
    if reason:
        print(f"Blocked by the project command guard: {reason}.", file=sys.stderr)
        return BLOCK
    return ALLOW


if __name__ == "__main__":
    sys.exit(main(sys.stdin.read()))
