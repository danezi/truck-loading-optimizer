"""Render the project plan (``docs/plan/plan.yaml``) into a Word document.

The YAML file is the single source of truth for plan steps and their status (CLAUDE.md
section 5). This script validates it and renders ``docs/plan/PROJECT_PLAN.docx``: a title page,
a status legend, a progress summary, then one table per phase on landscape A4 pages with the
header row repeated on every page.

The output is deterministic: the same YAML always produces a byte-identical file. Document
metadata is fixed and every zip entry gets a constant timestamp, because python-docx would
otherwise stamp the current time into the archive.

It runs in the locked uv workspace environment (pinned Python and python-docx versions from
``uv.lock``), so every machine and CI produce the same bytes.

Usage:
    make plan
    uv run python tools/plan/build_plan_docx.py [--plan PATH] [--out PATH]

Exit codes: 0 ok, 1 invalid plan, 2 usage or I/O error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import io
import re
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.table import Table, _Cell

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PLAN = REPO_ROOT / "docs" / "plan" / "plan.yaml"
DEFAULT_OUT = REPO_ROOT / "docs" / "plan" / "PROJECT_PLAN.docx"

STATUS_SYMBOLS = {"todo": "☐", "in_progress": "◐", "done": "☑"}
STATUS_LABELS = {"todo": "To do", "in_progress": "In progress", "done": "Done"}

# Columns as defined in CLAUDE.md section 5, with widths summing to the usable landscape width.
COLUMNS: tuple[tuple[str, float], ...] = (
    ("ID", 1.4),
    ("Phase", 1.2),
    ("Step", 3.0),
    ("Description", 5.0),
    ("Deliverables", 4.4),
    ("Acceptance criteria", 5.6),
    ("Requirement IDs", 2.2),
    ("Status", 1.3),
    ("Completed on", 1.7),
    ("PR", 0.9),
)

REQUIRED_STEP_FIELDS = (
    "id",
    "phase",
    "title",
    "description",
    "deliverables",
    "acceptance_criteria",
    "requirement_ids",
    "depends_on",
    "status",
    "completed_on",
    "pr",
)
STEP_ID_RE = re.compile(r"^P(\d)\.\d{2}$")
REQ_ID_RE = re.compile(r"^[A-Z]{2}-\d{2}$")

# Placeholder shown in empty table cells.
EMPTY_CELL = "\N{EN DASH}"
FONT = "Calibri"
SYMBOL_FONT = "Segoe UI Symbol"
HEADER_FILL = "1F2937"
PHASE_FILL = "E5E7EB"
FIXED_TIMESTAMP = (1980, 1, 1, 0, 0, 0)  # earliest date a zip entry can hold


class PlanError(ValueError):
    """Raised when ``plan.yaml`` does not follow the plan schema."""


@dataclass(frozen=True)
class Step:
    """One plan step, as validated from the YAML file."""

    id: str
    phase: int
    title: str
    description: str
    deliverables: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    requirement_ids: tuple[str, ...]
    depends_on: tuple[str, ...]
    status: str
    completed_on: str | None
    pr: int | None
    level: str


@dataclass(frozen=True)
class Phase:
    """One project phase."""

    id: int
    name: str
    goal: str


@dataclass(frozen=True)
class Plan:
    """The validated project plan."""

    title: str
    subtitle: str
    version: str
    last_updated: str
    phases: tuple[Phase, ...]
    steps: tuple[Step, ...]

    def steps_of(self, phase_id: int) -> list[Step]:
        """Return the steps of one phase in file order."""
        return [s for s in self.steps if s.phase == phase_id]


# ---------------------------------------------------------------------------------------------
# Loading and validation
# ---------------------------------------------------------------------------------------------


def _str_list(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise PlanError(f"{where}: expected a list of strings")
    return tuple(v.strip() for v in value)


def _date_str(value: Any, where: str) -> str:
    # PyYAML turns unquoted dates into datetime.date; accept both forms.
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, str):
        try:
            dt.date.fromisoformat(value)
        except ValueError as exc:
            raise PlanError(f"{where}: invalid date {value!r}, expected YYYY-MM-DD") from exc
        return value
    raise PlanError(f"{where}: expected a date YYYY-MM-DD")


def _parse_step(raw: Any, phase_ids: set[int]) -> Step:
    if not isinstance(raw, dict):
        raise PlanError("every step must be a mapping")
    sid = raw.get("id", "<missing id>")
    missing = [f for f in REQUIRED_STEP_FIELDS if f not in raw]
    if missing:
        raise PlanError(f"step {sid}: missing field(s) {', '.join(missing)}")
    if not isinstance(sid, str) or not (m := STEP_ID_RE.match(sid)):
        raise PlanError(f"step {sid!r}: id must look like P0.01")
    phase = raw["phase"]
    if phase not in phase_ids:
        raise PlanError(f"step {sid}: unknown phase {phase!r}")
    if int(m.group(1)) != phase:
        raise PlanError(f"step {sid}: id prefix does not match phase {phase}")
    for key in ("title", "description"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise PlanError(f"step {sid}: {key} must be a non-empty string")
    status = raw["status"]
    if status not in STATUS_SYMBOLS:
        raise PlanError(f"step {sid}: status must be one of {', '.join(STATUS_SYMBOLS)}")
    req_ids = _str_list(raw["requirement_ids"], f"step {sid} requirement_ids")
    bad = [r for r in req_ids if not REQ_ID_RE.match(r)]
    if bad:
        raise PlanError(f"step {sid}: invalid requirement ID(s) {', '.join(bad)}")
    completed_on = raw["completed_on"]
    pr = raw["pr"]
    if status == "done":
        if completed_on is None or pr is None:
            raise PlanError(f"step {sid}: a done step needs completed_on and pr")
    elif completed_on is not None:
        raise PlanError(f"step {sid}: completed_on is only allowed on done steps")
    if pr is not None and (not isinstance(pr, int) or isinstance(pr, bool) or pr <= 0):
        raise PlanError(f"step {sid}: pr must be a positive integer or null")
    level = raw.get("level", "step")
    if level not in ("step", "epic"):
        raise PlanError(f"step {sid}: level must be 'step' or 'epic'")
    return Step(
        id=sid,
        phase=phase,
        title=raw["title"].strip(),
        description=" ".join(raw["description"].split()),
        deliverables=_str_list(raw["deliverables"], f"step {sid} deliverables"),
        acceptance_criteria=_str_list(
            raw["acceptance_criteria"], f"step {sid} acceptance_criteria"
        ),
        requirement_ids=req_ids,
        depends_on=_str_list(raw["depends_on"], f"step {sid} depends_on"),
        status=status,
        completed_on=None if completed_on is None else _date_str(completed_on, f"step {sid}"),
        pr=pr,
        level=level,
    )


def _check_dependencies(steps: tuple[Step, ...]) -> None:
    known = {s.id for s in steps}
    by_id = {s.id: s for s in steps}
    for step in steps:
        for dep in step.depends_on:
            if dep not in known:
                raise PlanError(f"step {step.id}: unknown dependency {dep}")
            if dep == step.id:
                raise PlanError(f"step {step.id}: depends on itself")
        if step.status != "todo":
            open_deps = [d for d in step.depends_on if by_id[d].status != "done"]
            if open_deps:
                raise PlanError(
                    f"step {step.id} is {step.status} but depends on unfinished "
                    f"{', '.join(open_deps)}"
                )
    # Detect cycles with a depth-first search (white/grey/black colouring).
    state: dict[str, int] = {}

    def visit(sid: str, path: list[str]) -> None:
        if state.get(sid) == 2:
            return
        if state.get(sid) == 1:
            raise PlanError("dependency cycle: " + " -> ".join([*path, sid]))
        state[sid] = 1
        for dep in by_id[sid].depends_on:
            visit(dep, [*path, sid])
        state[sid] = 2

    for step in steps:
        visit(step.id, [])


def parse_plan(data: Any) -> Plan:
    """Validate raw YAML data and return a :class:`Plan`.

    Raises:
        PlanError: if the data does not follow the plan schema.
    """
    if not isinstance(data, dict):
        raise PlanError("plan must be a mapping with meta, phases and steps")
    for key in ("meta", "phases", "steps"):
        if key not in data:
            raise PlanError(f"plan: missing top-level key {key!r}")
    meta = data["meta"]
    if not isinstance(meta, dict):
        raise PlanError("meta must be a mapping")
    for key in ("title", "subtitle", "version", "last_updated"):
        if key not in meta:
            raise PlanError(f"meta: missing {key!r}")
    phases = []
    for raw in data["phases"]:
        if not isinstance(raw, dict) or not {"id", "name", "goal"} <= raw.keys():
            raise PlanError("every phase needs id, name and goal")
        phases.append(
            Phase(id=raw["id"], name=str(raw["name"]), goal=" ".join(str(raw["goal"]).split()))
        )
    phase_ids = {p.id for p in phases}
    if len(phase_ids) != len(phases):
        raise PlanError("duplicate phase id")
    if not isinstance(data["steps"], list):
        raise PlanError("steps must be a list")
    steps = tuple(_parse_step(raw, phase_ids) for raw in data["steps"])
    seen: set[str] = set()
    for step in steps:
        if step.id in seen:
            raise PlanError(f"duplicate step id {step.id}")
        seen.add(step.id)
    _check_dependencies(steps)
    return Plan(
        title=str(meta["title"]),
        subtitle=str(meta["subtitle"]),
        version=str(meta["version"]),
        last_updated=_date_str(meta["last_updated"], "meta.last_updated"),
        phases=tuple(phases),
        steps=steps,
    )


def load_plan(path: Path) -> Plan:
    """Read and validate a plan YAML file."""
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return parse_plan(data)


# ---------------------------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------------------------


def _set_cell_fill(cell: _Cell, hex_fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def _repeat_as_header(table: Table) -> None:
    # w:tblHeader makes Word repeat the first row at the top of every page.
    tr_pr = table.rows[0]._tr.get_or_add_trPr()
    header = OxmlElement("w:tblHeader")
    header.set(qn("w:val"), "true")
    tr_pr.append(header)


def _write_cell(
    cell: _Cell,
    lines: list[str] | str,
    *,
    bold: bool = False,
    size: float = 8,
    color: RGBColor | None = None,
    bullets: bool = False,
    font: str = FONT,
    align: WD_ALIGN_PARAGRAPH | None = None,
) -> None:
    items = [lines] if isinstance(lines, str) else lines
    if not items:
        items = [EMPTY_CELL]
    cell.text = ""
    for idx, text in enumerate(items):
        para = cell.paragraphs[0] if idx == 0 else cell.add_paragraph()
        para.paragraph_format.space_after = Pt(1)
        para.paragraph_format.space_before = Pt(0)
        if align is not None:
            para.alignment = align
        run = para.add_run(f"• {text}" if bullets and len(items) > 1 else text)
        run.bold = bold
        run.font.size = Pt(size)
        run.font.name = font
        if color is not None:
            run.font.color.rgb = color


def _setup_document() -> Any:
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Cm(29.7)
    section.page_height = Cm(21.0)
    for side in ("left_margin", "right_margin"):
        setattr(section, side, Cm(1.5))
    section.top_margin = Cm(1.5)
    section.bottom_margin = Cm(1.5)
    normal = doc.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10)
    # Fixed metadata so the output does not depend on the clock or the machine.
    fixed = dt.datetime(2000, 1, 1, tzinfo=dt.UTC)
    props = doc.core_properties
    props.author = ""
    props.last_modified_by = ""
    props.created = fixed
    props.modified = fixed
    props.last_printed = fixed
    props.revision = 1
    props.comments = ""
    props.keywords = ""
    props.title = ""
    props.subject = ""
    return doc


def _progress(steps: list[Step]) -> tuple[int, int, int]:
    done = sum(1 for s in steps if s.status == "done")
    in_progress = sum(1 for s in steps if s.status == "in_progress")
    return done, in_progress, len(steps)


def _title_page(doc: Any, plan: Plan) -> None:
    for _ in range(5):
        doc.add_paragraph()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run(plan.title)
    run.bold = True
    run.font.size = Pt(36)
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = sub.add_run(plan.subtitle)
    run.font.size = Pt(20)
    info = doc.add_paragraph()
    info.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = info.add_run(f"Version {plan.version} · last updated {plan.last_updated}")
    run.font.size = Pt(12)
    note = doc.add_paragraph()
    note.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = note.add_run("Generated from docs/plan/plan.yaml with make plan. Do not edit by hand.")
    run.italic = True
    run.font.size = Pt(10)
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _legend_and_summary(doc: Any, plan: Plan) -> None:
    doc.add_heading("Legend", level=1)
    legend = doc.add_table(rows=1, cols=2)
    legend.style = "Table Grid"
    _write_cell(legend.rows[0].cells[0], "Symbol", bold=True, size=10)
    _write_cell(legend.rows[0].cells[1], "Status", bold=True, size=10)
    for status, symbol in STATUS_SYMBOLS.items():
        row = legend.add_row()
        _write_cell(
            row.cells[0], symbol, size=12, font=SYMBOL_FONT, align=WD_ALIGN_PARAGRAPH.CENTER
        )
        _write_cell(row.cells[1], f"{STATUS_LABELS[status]} ({status})", size=10)
    for row in legend.rows:
        row.cells[0].width = Cm(2.0)
        row.cells[1].width = Cm(5.0)

    doc.add_heading("Progress summary", level=1)
    summary = doc.add_table(rows=1, cols=5)
    summary.style = "Table Grid"
    headers = ("Phase", "Done", "In progress", "Total", "Progress")
    for cell, text in zip(summary.rows[0].cells, headers, strict=True):
        _write_cell(cell, text, bold=True, size=10)
    total_done = total_all = total_wip = 0
    for phase in plan.phases:
        done, wip, total = _progress(plan.steps_of(phase.id))
        total_done += done
        total_wip += wip
        total_all += total
        pct = f"{(100 * done // total) if total else 0} %"
        values = (phase.name, str(done), str(wip), str(total), pct)
        row = summary.add_row()
        for cell, text in zip(row.cells, values, strict=True):
            _write_cell(cell, text, size=10)
    pct_all = f"{(100 * total_done // total_all) if total_all else 0} %"
    row = summary.add_row()
    for cell, text in zip(
        row.cells,
        ("All phases", str(total_done), str(total_wip), str(total_all), pct_all),
        strict=True,
    ):
        _write_cell(cell, text, bold=True, size=10)
    note = doc.add_paragraph()
    note.add_run(
        "Phases 0 to 2 are detailed into steps of one pull request each; a Phase 2 epic is closed "
        "when its steps are done. Phase 3 is at epic level and will be detailed when it starts."
    ).font.size = Pt(9)


def _phase_table(doc: Any, plan: Plan, phase: Phase) -> None:
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
    doc.add_heading(phase.name, level=1)
    steps = plan.steps_of(phase.id)
    done, wip, total = _progress(steps)
    para = doc.add_paragraph()
    para.add_run(f"Progress: {done} / {total} done, {wip} in progress. ").bold = True
    para.add_run(phase.goal)

    table = doc.add_table(rows=1, cols=len(COLUMNS))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    white = RGBColor(0xFF, 0xFF, 0xFF)
    for cell, (name, _) in zip(table.rows[0].cells, COLUMNS, strict=True):
        _write_cell(cell, name, bold=True, size=8, color=white)
        _set_cell_fill(cell, HEADER_FILL)
    _repeat_as_header(table)

    for step in steps:
        row = table.add_row()
        cells = row.cells
        title = f"[Epic] {step.title}" if step.level == "epic" else step.title
        _write_cell(cells[0], step.id, bold=True)
        _write_cell(cells[1], str(step.phase))
        _write_cell(cells[2], title, bold=True)
        _write_cell(cells[3], step.description)
        _write_cell(cells[4], list(step.deliverables), bullets=True)
        _write_cell(cells[5], list(step.acceptance_criteria), bullets=True)
        _write_cell(cells[6], ", ".join(step.requirement_ids) or EMPTY_CELL)
        _write_cell(
            cells[7],
            f"{STATUS_SYMBOLS[step.status]}",
            size=12,
            font=SYMBOL_FONT,
            align=WD_ALIGN_PARAGRAPH.CENTER,
        )
        _write_cell(cells[8], step.completed_on or EMPTY_CELL)
        _write_cell(cells[9], f"#{step.pr}" if step.pr else EMPTY_CELL)
        if step.status == "done":
            for cell in cells:
                _set_cell_fill(cell, PHASE_FILL)

    for row in table.rows:
        for cell, (_, width) in zip(row.cells, COLUMNS, strict=True):
            cell.width = Cm(width)


def _normalise_zip(raw: bytes) -> bytes:
    """Rewrite the docx archive with fixed timestamps and attributes for byte-identical output.

    Entries are stored uncompressed: deflate output depends on the zlib build, so compressed
    archives differ between Python versions and operating systems (Windows versus CI on Linux).
    """
    src = zipfile.ZipFile(io.BytesIO(raw))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_STORED) as dst:
        for info in src.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=FIXED_TIMESTAMP)
            fixed.compress_type = zipfile.ZIP_STORED
            fixed.create_system = 0
            fixed.external_attr = 0
            dst.writestr(fixed, src.read(info.filename))
    return out.getvalue()


def render_plan(plan: Plan) -> bytes:
    """Render a validated plan to the bytes of a deterministic .docx file."""
    doc = _setup_document()
    _title_page(doc, plan)
    _legend_and_summary(doc, plan)
    for phase in plan.phases:
        _phase_table(doc, plan, phase)
    buffer = io.BytesIO()
    doc.save(buffer)
    return _normalise_zip(buffer.getvalue())


def main(argv: list[str] | None = None) -> int:
    """Command-line entry point used by ``make plan``."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=DEFAULT_PLAN, help="plan YAML file")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output .docx file")
    args = parser.parse_args(argv)
    try:
        plan = load_plan(args.plan)
    except PlanError as exc:
        print(f"Invalid plan {args.plan}: {exc}", file=sys.stderr)
        return 1
    except (OSError, yaml.YAMLError) as exc:
        print(f"Cannot read {args.plan}: {exc}", file=sys.stderr)
        return 2
    data = render_plan(plan)
    try:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(data)
    except OSError as exc:
        print(f"Cannot write {args.out}: {exc}", file=sys.stderr)
        return 2
    done = sum(1 for s in plan.steps if s.status == "done")
    print(f"Wrote {args.out} ({done}/{len(plan.steps)} steps done).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
