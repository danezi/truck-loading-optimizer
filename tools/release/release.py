"""Create a release of the Truck Loading Optimizer from the owner's machine (CLAUDE.md 6.0).

Releases are made locally by the owner, never by a bot, and ``main`` is protected, so a release
takes two pull-request-friendly steps:

1. ``prepare VERSION``: on an up-to-date, clean ``main``, create the branch
   ``chore/release-vVERSION``, regenerate ``CHANGELOG.md`` with git-cliff, commit, push and open
   a pull request. Merge it like any other pull request.
2. ``publish VERSION``: on the up-to-date, clean ``main`` that contains the merged changelog,
   create the annotated tag ``vVERSION``, push it and create the GitHub release with the
   changelog section as notes. The tag triggers ``release.yml``, which publishes the API image.

``dry-run VERSION`` prints the changelog section the release would get, and changes nothing.

Usage:
    uv run python tools/release/release.py {dry-run|prepare|publish} VERSION

Exit codes: 0 ok, 1 a precondition is not met (nothing was changed), 2 usage error.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
MAIN = "main"
REMOTE = "origin"
CHANGELOG = Path("CHANGELOG.md")

Runner = Callable[[Sequence[str]], str]


class ReleaseError(Exception):
    """A precondition of the release is not met; nothing has been changed."""


def run(args: Sequence[str]) -> str:
    """Run a command (no shell) and return its stripped stdout.

    Raises:
        ReleaseError: If the command is missing or exits with an error.
    """
    try:
        result = subprocess.run(list(args), check=True, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise ReleaseError(f"command not found: {args[0]}") from exc
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or exc.stdout or "").strip()
        raise ReleaseError(f"{' '.join(args)} failed: {detail}") from exc
    return result.stdout.strip()


def parse_version(raw: str) -> str:
    """Return ``raw`` without a leading ``v`` if it is a plain semantic version ``X.Y.Z``.

    Raises:
        ReleaseError: If the version is not of the form ``X.Y.Z``.

    Example:
        >>> parse_version("v1.2.3")
        '1.2.3'
    """
    version = raw.removeprefix("v")
    if not SEMVER.match(version):
        raise ReleaseError(f"version must look like 1.2.3, got {raw!r}")
    return version


def ensure_on_main(git: Runner) -> None:
    """Refuse to release from any branch other than ``main``."""
    branch = git(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if branch != MAIN:
        raise ReleaseError(f"releases are made from {MAIN}, current branch is {branch!r}")


def ensure_clean(git: Runner) -> None:
    """Refuse to release with uncommitted or untracked changes."""
    status = git(["git", "status", "--porcelain"])
    if status:
        raise ReleaseError("the working tree is not clean:\n" + status)


def ensure_synced(git: Runner) -> None:
    """Refuse to release unless local ``main`` equals ``origin/main``."""
    git(["git", "fetch", "--quiet", REMOTE, MAIN])
    local = git(["git", "rev-parse", "HEAD"])
    remote = git(["git", "rev-parse", f"{REMOTE}/{MAIN}"])
    if local != remote:
        raise ReleaseError(f"local {MAIN} differs from {REMOTE}/{MAIN}; pull or push first")


def ensure_tag_free(git: Runner, tag: str) -> None:
    """Refuse to reuse a tag that exists locally or on the remote."""
    if git(["git", "tag", "--list", tag]):
        raise ReleaseError(f"tag {tag} already exists locally")
    if git(["git", "ls-remote", "--tags", REMOTE, f"refs/tags/{tag}"]):
        raise ReleaseError(f"tag {tag} already exists on {REMOTE}")


def normalise_markdown(text: str) -> str:
    """Strip trailing spaces and end with exactly one newline (as the pre-commit hooks expect)."""
    lines = [line.rstrip() for line in text.splitlines()]
    return "\n".join(lines).strip("\n") + "\n"


def changelog_section(text: str, version: str) -> str:
    """Return the body of the ``## [version]`` section of a changelog.

    Raises:
        ReleaseError: If the section is missing or empty.
    """
    match = re.search(
        rf"^## \[{re.escape(version)}\][^\n]*\n(.*?)(?=^## \[|\Z)", text, re.MULTILINE | re.DOTALL
    )
    if not match or not match.group(1).strip():
        raise ReleaseError(f"CHANGELOG.md has no entry for {version}; run prepare first")
    return match.group(1).strip() + "\n"


def cliff(*args: str) -> list[str]:
    """Build a git-cliff command line (the binary comes from the locked uv environment)."""
    binary = shutil.which("git-cliff")
    if binary is None:
        raise ReleaseError("git-cliff not found; run `make setup`")
    return [binary, *args]


def dry_run(version: str, git: Runner = run) -> str:
    """Return the changelog the release ``version`` would get, without changing anything."""
    return git(cliff("--unreleased", "--tag", f"v{version}", "--strip", "header"))


def prepare(version: str, git: Runner = run) -> str:
    """Create the release branch with the regenerated changelog and open its pull request.

    Returns:
        The URL of the pull request.
    """
    tag = f"v{version}"
    ensure_on_main(git)
    ensure_clean(git)
    ensure_synced(git)
    ensure_tag_free(git, tag)
    branch = f"chore/release-{tag}"
    git(["git", "switch", "--create", branch])
    git(cliff("--tag", tag, "--output", str(CHANGELOG)))
    CHANGELOG.write_text(
        normalise_markdown(CHANGELOG.read_text(encoding="utf-8")), encoding="utf-8", newline="\n"
    )
    changelog_section(CHANGELOG.read_text(encoding="utf-8"), version)
    git(["git", "add", str(CHANGELOG)])
    message = f"chore(release): prepare {tag}\n\nUpdate CHANGELOG.md for {tag}."
    git(["git", "commit", "--quiet", "--message", message])
    git(["git", "push", "--quiet", "--set-upstream", REMOTE, branch])
    title = f"chore(release): prepare {tag}"
    body = f"Changelog for {tag}. After merging, run `make release VERSION={version}` on main."
    return git(["gh", "pr", "create", "--base", MAIN, "--title", title, "--body", body])


def publish(version: str, git: Runner = run) -> str:
    """Tag ``main`` and create the GitHub release; the tag push triggers the image publication.

    Returns:
        The URL of the GitHub release.
    """
    tag = f"v{version}"
    ensure_on_main(git)
    ensure_clean(git)
    ensure_synced(git)
    ensure_tag_free(git, tag)
    notes = changelog_section(CHANGELOG.read_text(encoding="utf-8"), version)
    git(["git", "tag", "--annotate", tag, "--message", f"Release {tag}"])
    git(["git", "push", "--quiet", REMOTE, f"refs/tags/{tag}"])
    with tempfile.TemporaryDirectory() as tmp:
        notes_file = Path(tmp) / "notes.md"
        notes_file.write_text(notes, encoding="utf-8")
        return git(
            [
                "gh", "release", "create", tag, "--verify-tag",
                "--title", tag, "--notes-file", str(notes_file),
            ]
        )  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point used by the ``release-*`` make targets."""
    parser = argparse.ArgumentParser(description="Create a release (see module docstring).")
    parser.add_argument("command", choices=["dry-run", "prepare", "publish"])
    parser.add_argument("version", help="semantic version, e.g. 0.1.0")
    args = parser.parse_args(argv)
    try:
        version = parse_version(args.version)
        if args.command == "dry-run":
            print(dry_run(version))
        elif args.command == "prepare":
            print(f"Release pull request: {prepare(version)}")
        else:
            print(f"Release published: {publish(version)}")
    except ReleaseError as exc:
        print(f"Release refused: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
