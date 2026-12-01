"""Validate the English requirements index and render ``docs/requirements.md`` (plan step P0.13).

``docs/requirements/requirements.yaml`` gives every requirement of the French specification
(``docs/SPECIFICATION_FR.md``, authoritative) a short English title, its MoSCoW priority and the
plan phase that delivers it. This script checks that the index agrees with its two sources and
renders it as a Markdown page for the documentation site:

- every requirement ID of the specification is in the index exactly once, and no other ID is;
- the priority equals the one in the specification; requirements that the specification gives a
  measurable target instead of a priority (OP, NF) carry a target and the reason for their
  derived priority;
- the phase is the first plan phase (1 to 3) whose steps reference the requirement in
  ``docs/plan/plan.yaml``; phase 0 counts only when no later step references it.

The output is deterministic. Usage:
    make requirements
    uv run python tools/requirements/build_requirements.py [--check]

``--check`` writes nothing and fails when ``docs/requirements.md`` is out of date.

Exit codes: 0 ok, 1 inconsistent index or outdated page, 2 usage or I/O error.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INDEX = REPO_ROOT / "docs" / "requirements" / "requirements.yaml"
DEFAULT_SPEC = REPO_ROOT / "docs" / "SPECIFICATION_FR.md"
DEFAULT_PLAN = REPO_ROOT / "docs" / "plan" / "plan.yaml"
DEFAULT_OUT = REPO_ROOT / "docs" / "requirements.md"

ID_PATTERN = re.compile(r"^[A-Z]{2}-\d{2}$")
PRIORITIES = ("M", "S", "C")
PRIORITY_LABELS = {"M": "Must", "S": "Should", "C": "Could"}
PHASES = (0, 1, 2, 3)
FIELDS = {"id", "section", "title", "priority", "priority_basis", "target", "phase"}
REQUIRED_FIELDS = {"id", "section", "title", "priority", "phase"}

# English titles of the specification sections that contain requirements.
SECTION_TITLES: Mapping[str, str] = {
    "3.1": "Fleet master data (FL)",
    "3.2": "Goods master data (MA)",
    "3.3": "Order entry and preparation (SA)",
    "3.4": "Plan computation (CA)",
    "3.5": "Simulation and guidance (SI)",
    "3.6": "Documents and traceability (DO)",
    "3.7": "Loading list (LI)",
    "3.8": "Final check and free spaces (CF)",
    "3.9": "Filling the remaining space (RP)",
    "3.10": "'Does it fit?' mode for rentals (LO)",
    "4.2": "Strength of cardboard packaging (EM)",
    "4.3": "Content and protection rules (CO)",
    "4.4": "Temperature and cold chain (TE)",
    "4.5": "Missing data (DM)",
    "5.1": "Legal weights and dimensions (RG)",
    "5.2": "Axle load distribution (RE)",
    "5.3": "Load securing (AR)",
    "5.4": "Dangerous goods, ADR (AD)",
    "5.5": "Static stability and handling (ST)",
    "6.4": "Performance and quality of the optimizer (OP)",
    "7.1": "Vision: dimensions, content, condition (VI)",
    "7.2": "Conversational assistant (AS)",
    "7.3": "Learning from expert know-how (AP)",
    "8": "Integration with information systems (IN)",
    "9.1": "Performance and availability (NF)",
    "9.2": "Security (SE)",
    "9.3": "Data protection, GDPR (PD)",
    "9.4": "EU AI Act (IA)",
    "9.5": "Ergonomics and accessibility (ER)",
    "9.6": "Software quality (QL)",
}

_HEADING = re.compile(r"^#{2,3} (\d+(?:\.\d+)?)\b")
_TABLE_ROW = re.compile(r"^\| ([A-Z]{2}-\d{2}) \|.*\| ([^|]+) \|$")
_BULLET = re.compile(r"^- \*\*([A-Z]{2}-\d{2}) \(([MSCW])\)\*\*")
_ANY_ID = re.compile(r"\b[A-Z]{2}-\d{2}\b")


class RequirementsError(Exception):
    """The index is malformed or disagrees with the specification or the plan."""


@dataclass(frozen=True)
class Requirement:
    """One entry of the requirements index.

    Attributes:
        id: Requirement ID as in the specification, e.g. ``EM-03``.
        section: Section of the specification, e.g. ``4.2``.
        title: Short English title.
        priority: ``M``, ``S`` or ``C``.
        phase: Plan phase (0 to 3) that delivers the requirement.
        target: Measurable target, for requirements that have one instead of a priority.
        priority_basis: Why the priority was derived, when the specification gives none.
    """

    id: str
    section: str
    title: str
    priority: str
    phase: int
    target: str | None = None
    priority_basis: str | None = None


@dataclass(frozen=True)
class SpecEntry:
    """A requirement as written in the specification.

    Attributes:
        section: Section of the specification.
        priority: ``M``, ``S`` or ``C``, or ``None`` when the requirement has a target instead.
    """

    section: str
    priority: str | None


def parse_index(data: Any) -> list[Requirement]:
    """Validate the loaded YAML of the index and return its entries in file order.

    Raises:
        RequirementsError: On a schema error: missing or unknown field, malformed ID, duplicate
            ID, unknown priority, section or phase, or a target without a priority basis.
    """
    if not isinstance(data, dict) or not isinstance(data.get("requirements"), list):
        raise RequirementsError("the index must be a mapping with a 'requirements' list")
    errors: list[str] = []
    result: list[Requirement] = []
    seen: set[str] = set()
    for position, raw in enumerate(data["requirements"], start=1):
        where = f"entry {position}"
        if not isinstance(raw, dict):
            errors.append(f"{where}: must be a mapping")
            continue
        rid = raw.get("id")
        where = f"{rid}" if isinstance(rid, str) else where
        missing = REQUIRED_FIELDS - raw.keys()
        unknown = raw.keys() - FIELDS
        if missing:
            errors.append(f"{where}: missing fields {sorted(missing)}")
            continue
        if unknown:
            errors.append(f"{where}: unknown fields {sorted(unknown)}")
        if not isinstance(rid, str) or not ID_PATTERN.match(rid):
            errors.append(f"{where}: ID must look like EM-03")
            continue
        if rid in seen:
            errors.append(f"{rid}: listed more than once")
        seen.add(rid)
        if raw["priority"] not in PRIORITIES:
            errors.append(f"{rid}: priority must be one of {', '.join(PRIORITIES)}")
        phase = raw["phase"]
        if isinstance(phase, bool) or phase not in PHASES:
            errors.append(f"{rid}: phase must be one of {PHASES}")
        if str(raw["section"]) not in SECTION_TITLES:
            errors.append(f"{rid}: unknown section {raw['section']!r}")
        if not isinstance(raw["title"], str) or not raw["title"].strip():
            errors.append(f"{rid}: title must be a non-empty string")
        if ("target" in raw) != ("priority_basis" in raw):
            errors.append(f"{rid}: a target and its priority_basis go together")
        result.append(
            Requirement(
                id=rid,
                section=str(raw["section"]),
                title=str(raw["title"]),
                priority=str(raw["priority"]),
                phase=int(phase) if isinstance(phase, int) else -1,
                target=None if raw.get("target") is None else str(raw["target"]),
                priority_basis=raw.get("priority_basis"),
            )
        )
    if errors:
        raise RequirementsError("\n".join(errors))
    return result


def parse_spec(text: str) -> dict[str, SpecEntry]:
    """Extract the requirements defined in the specification.

    Requirements are defined either as a table row ``| FL-01 | ... | M |`` or as a bullet
    ``- **EM-01 (M)** : ...``. Table rows whose last cell is not a priority (OP and NF tables)
    have a measurable target instead; their priority is ``None``.

    Raises:
        RequirementsError: If an ID is defined twice, or if an ID appears in the text without
            being defined (a reference to a requirement that does not exist).
    """
    found: dict[str, SpecEntry] = {}
    section = ""
    for line in text.splitlines():
        heading = _HEADING.match(line)
        if heading:
            section = heading.group(1)
            continue
        rid: str | None = None
        priority: str | None = None
        bullet = _BULLET.match(line)
        row = _TABLE_ROW.match(line)
        if bullet:
            rid, priority = bullet.group(1), bullet.group(2)
        elif row:
            rid, last = row.group(1), row.group(2).strip()
            priority = last if last in PRIORITIES else None
        if rid is None:
            continue
        if rid in found:
            raise RequirementsError(f"{rid} is defined twice in the specification")
        found[rid] = SpecEntry(section=section, priority=priority)
    undefined = sorted(set(_ANY_ID.findall(text)) - found.keys())
    if undefined:
        raise RequirementsError(f"IDs mentioned but not defined in the specification: {undefined}")
    return found


def delivery_phases(plan: Any) -> dict[str, int]:
    """Return, for every requirement referenced in the plan, the phase that delivers it.

    That is the first phase from 1 to 3 among the steps that reference it, or phase 0 when only
    phase 0 steps (preparation: design, ADRs, threat model) reference it.
    """
    referenced: dict[str, list[int]] = {}
    for step in plan["steps"]:
        for rid in step.get("requirement_ids") or []:
            referenced.setdefault(rid, []).append(int(step["phase"]))
    result: dict[str, int] = {}
    for rid, phases in referenced.items():
        later = [phase for phase in phases if phase >= 1]
        result[rid] = min(later) if later else min(phases)
    return result


def check_consistency(
    index: Sequence[Requirement], spec: Mapping[str, SpecEntry], phases: Mapping[str, int]
) -> list[str]:
    """Compare the index with the specification and the plan.

    Returns:
        One message per disagreement; empty when the index is consistent.
    """
    errors: list[str] = []
    by_id = {req.id: req for req in index}
    errors += [
        f"{rid}: in the specification but not in the index" for rid in spec.keys() - by_id.keys()
    ]
    errors += [
        f"{rid}: in the index but not in the specification" for rid in by_id.keys() - spec.keys()
    ]
    for rid in sorted(by_id.keys() & spec.keys()):
        req, source = by_id[rid], spec[rid]
        if req.section != source.section:
            errors.append(f"{rid}: section {req.section} but {source.section} in the specification")
        if source.priority is None and req.target is None:
            errors.append(f"{rid}: the specification gives a target, so the index needs one")
        if source.priority is not None and req.priority != source.priority:
            errors.append(
                f"{rid}: priority {req.priority} but {source.priority} in the specification"
            )
        if source.priority is not None and req.target is not None:
            errors.append(f"{rid}: has a priority in the specification, so no derived priority")
        if rid not in phases:
            errors.append(f"{rid}: no step of the plan references it")
        elif req.phase != phases[rid]:
            errors.append(
                f"{rid}: phase {req.phase} but the plan delivers it in phase {phases[rid]}"
            )
    return sorted(errors)


def _cell(text: str) -> str:
    return text.replace("|", "\\|")


def render_markdown(index: Iterable[Requirement]) -> str:
    """Render the index as the Markdown page ``docs/requirements.md``."""
    reqs = list(index)
    counts = Counter((req.priority, req.phase) for req in reqs)
    lines = [
        "# Requirements",
        "",
        "<!-- Generated by tools/requirements/build_requirements.py from",
        "     docs/requirements/requirements.yaml. Do not edit; run `make requirements`. -->",
        "",
        "English index of the requirements of the [specification](SPECIFICATION_FR.md). The",
        "French specification is authoritative; the titles here are short summaries. Priorities",
        "follow MoSCoW: **M** must, **S** should, **C** could. The phase is the plan phase that",
        "delivers the requirement (Phase 1: MVP, Phase 2: integration and AI, Phase 3:",
        "expertise). Tests that cover a requirement carry its ID, e.g.",
        '`@pytest.mark.req("EM-03")`.',
        "",
        "## Summary",
        "",
        "| Priority | " + " | ".join(f"Phase {p}" for p in PHASES) + " | Total |",
        "| --- | " + " | ".join("---:" for _ in PHASES) + " | ---: |",
    ]
    for priority in PRIORITIES:
        row = [counts[(priority, phase)] for phase in PHASES]
        label = f"{priority} ({PRIORITY_LABELS[priority]})"
        lines.append(f"| {label} | " + " | ".join(map(str, row)) + f" | {sum(row)} |")
    totals = [sum(counts[(p, phase)] for p in PRIORITIES) for phase in PHASES]
    lines.append("| **Total** | " + " | ".join(map(str, totals)) + f" | **{len(reqs)}** |")

    derived = [req for req in reqs if req.priority_basis]
    order = list(SECTION_TITLES)
    for section in sorted({req.section for req in reqs}, key=order.index):
        lines += [
            "",
            f"## {section} {SECTION_TITLES[section]}",
            "",
            "| ID | Requirement | Priority | Phase |",
            "| --- | --- | :---: | :---: |",
        ]
        for req in (r for r in reqs if r.section == section):
            title = req.title + (f" (target: {req.target})" if req.target else "")
            mark = "*" if req.priority_basis else ""
            lines.append(f"| {req.id} | {_cell(title)} | {req.priority}{mark} | {req.phase} |")

    if derived:
        lines += [
            "",
            "## Derived priorities",
            "",
            "\\* The specification gives these requirements a measurable target instead of a",
            "priority. Their priority is derived as follows:",
            "",
            "| ID | Priority | Basis |",
            "| --- | :---: | --- |",
        ]
        lines += [f"| {r.id} | {r.priority} | {_cell(r.priority_basis or '')} |" for r in derived]
    return "\n".join(lines) + "\n"


def build(index_path: Path, spec_path: Path, plan_path: Path) -> str:
    """Load and cross-check the three sources, then return the rendered page.

    Raises:
        RequirementsError: If the index is malformed or inconsistent with its sources.
    """
    index = parse_index(yaml.safe_load(index_path.read_text(encoding="utf-8")))
    spec = parse_spec(spec_path.read_text(encoding="utf-8"))
    plan = yaml.safe_load(plan_path.read_text(encoding="utf-8"))
    errors = check_consistency(index, spec, delivery_phases(plan))
    if errors:
        raise RequirementsError("\n".join(errors))
    return render_markdown(index)


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point used by ``make requirements``."""
    parser = argparse.ArgumentParser(description="Render docs/requirements.md (see docstring).")
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    parser.add_argument("--spec", type=Path, default=DEFAULT_SPEC)
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", action="store_true", help="fail if the page is out of date")
    args = parser.parse_args(argv)
    try:
        page = build(args.index, args.spec, args.plan)
        if args.check:
            current = args.out.read_text(encoding="utf-8") if args.out.exists() else ""
            if current != page:
                print(f"{args.out} is out of date; run `make requirements`.", file=sys.stderr)
                return 1
            print(f"{args.out} is up to date.")
            return 0
        args.out.write_text(page, encoding="utf-8", newline="\n")
    except RequirementsError as exc:
        print(f"Requirements index is inconsistent:\n{exc}", file=sys.stderr)
        return 1
    except OSError as exc:
        print(f"I/O error: {exc}", file=sys.stderr)
        return 2
    print(f"Wrote {args.out}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
