"""The load plan as a PDF (DO-01, SI-03, DO-03, AR-07; ADR-0032).

Lays out a :class:`~tlo_api.documents.content.PlanDocument` on A4 landscape pages:

1. title, status, summary and the decision-support notice in a frame;
2. a top view and a side view of the cargo space with each unit's step number;
2b. the load distribution plan (DO-02): the admissible payload along the cargo space, the axles
   and the load's centre of gravity in full and after each stop, flagged when outside;
3. the loading steps in order (position, orientation, support, securing and data notes);
4. the units not loaded, the estimated or missing data, the securing hints, the listed
   top-over straps with how to apply them (ADR-0079 section 5) and the validator's warnings.

Every page repeats the notice in its footer (AR-07). The output is byte-identical for the
same document: reportlab's invariant mode removes the creation date and the random file
identifier (QL-03). The standard Helvetica font covers Western European text (cp1252); other
characters are shown as ``?``.
"""

from __future__ import annotations

import io
from math import ceil, floor, log10
from typing import Any, Final, Literal
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Group, Line, Polygon, PolyLine, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    KeepTogether,
    LayoutError,
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from tlo_validator.distribution import conservative_steps

from tlo_api.documents.content import Box2, Distribution, PlanDocument, StrapLine, number
from tlo_api.planning import PlanStatus

__all__ = ["DocumentLayoutError", "render_pdf"]

_PAGE: Final = landscape(A4)
_MARGIN: Final = 12 * mm
#: Usable width: the page less the margins and the frame's padding (6 pt each side).
_WIDTH: Final = _PAGE[0] - 2 * _MARGIN - 12
_INK: Final = colors.HexColor("#1f2933")
_MUTED: Final = colors.HexColor("#616e7c")
_LINE: Final = colors.HexColor("#cbd2d9")
_FILL: Final = colors.HexColor("#d9e2ec")
_ESTIMATED: Final = colors.HexColor("#fce8b2")
_WARN: Final = colors.HexColor("#b44d12")
#: Draw a step number in a box only when the box is at least this wide and high (points).
_LABEL_MIN: Final = 9.0
#: Longest text of one table cell: a table row cannot break across pages. The notes of a step
#: are listed in full again under the securing hints.
_CELL_MAX: Final = 600


class DocumentLayoutError(ValueError):
    """The document cannot be laid out on pages (its message carries no customer text)."""


def _cut(text: str) -> str:
    return text if len(text) <= _CELL_MAX else text[: _CELL_MAX - 1] + "…"


def _plain(text: str) -> str:
    """The text in the font's encoding (cp1252), other characters as ``?``."""
    return text.encode("cp1252", errors="replace").decode("cp1252")


def _safe(text: str) -> str:
    """:func:`_plain`, XML-escaped: user text is never read as paragraph markup."""
    return escape(_plain(text))


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=base["BodyText"], fontName="Helvetica", fontSize=8,
                          leading=10, textColor=_INK)  # fmt: skip
    return {
        "title": ParagraphStyle("title", parent=body, fontName="Helvetica-Bold", fontSize=16,
                                leading=20, spaceAfter=4),
        "h2": ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11,
                             leading=14, spaceBefore=8, spaceAfter=4),
        "body": body,
        "small": ParagraphStyle("small", parent=body, fontSize=7, leading=9, textColor=_MUTED),
        "cell": ParagraphStyle("cell", parent=body, fontSize=7.5, leading=9),
        "head": ParagraphStyle("head", parent=body, fontName="Helvetica-Bold", fontSize=7.5,
                               leading=9),
        "notice": ParagraphStyle("notice", parent=body, fontName="Helvetica-Bold", fontSize=9,
                                 leading=12),
        "warn": ParagraphStyle("warn", parent=body, fontName="Helvetica-Bold", fontSize=10,
                               leading=13, textColor=_WARN),
        "warnCell": ParagraphStyle("warnCell", parent=body, fontName="Helvetica-Bold",
                                   fontSize=7.5, leading=9, textColor=_WARN),
    }  # fmt: skip


def _rect(x: float, y: float, w: float, h: float, stroke: colors.Color, width: float,
          fill: colors.Color) -> Rect:  # fmt: skip
    # Styled after construction: the reportlab stubs reject the style keyword arguments.
    rect = Rect(x, y, w, h)
    rect.strokeColor, rect.strokeWidth, rect.fillColor = stroke, width, fill
    return rect


def _view(doc: PlanDocument, boxes: list[Box2], axes: tuple[int, int], title: str,
          style: ParagraphStyle) -> KeepTogether:  # fmt: skip
    """One orthogonal view: x to the right, the other axis upwards, step numbers in boxes."""
    across = axes[1]
    length, other = doc.interior_cm[0], doc.interior_cm[across]
    scale = min((_WIDTH - 2) / length, 62 * mm / other)
    drawing = Drawing(length * scale + 2, other * scale + 2)
    drawing.add(_rect(1, 1, length * scale, other * scale, _INK, 1.0, colors.white))
    for box in boxes:
        x, y = box.low[0] * scale + 1, box.low[across] * scale + 1
        w = (box.high[0] - box.low[0]) * scale
        h = (box.high[across] - box.low[across]) * scale
        drawing.add(_rect(x, y, w, h, _MUTED, 0.4, _ESTIMATED if box.estimated else _FILL))
        if w >= _LABEL_MIN and h >= _LABEL_MIN:
            drawing.add(String(x + w / 2, y + h / 2 - 2.5, str(box.rank), fontName="Helvetica",
                               fontSize=6, fillColor=_INK, textAnchor="middle"))  # fmt: skip
    if axes == (0, 1):  # the top view: each strap across the load, numbered at its left point
        for strap in doc.straps:
            drawing.add(_strap_line(strap, scale, other))
    return KeepTogether([Paragraph(_safe(title), style), drawing, Spacer(1, 4 * mm)])


def _strap_line(strap: StrapLine, scale: float, width_cm: float) -> Group:
    """A strap in the top view: its lashing points joined across the load, with its number.

    The points are drawn where they are, clipped to the cargo space (a point on the wall's
    outside is drawn on the wall).
    """
    group = Group()
    left_y = min(max(strap.left_y_cm, 0.0), width_cm)
    right_y = min(max(strap.right_y_cm, 0.0), width_cm)
    line = Line(strap.left_x_cm * scale + 1, left_y * scale + 1, strap.right_x_cm * scale + 1,
                right_y * scale + 1)  # fmt: skip
    line.strokeColor, line.strokeWidth, line.strokeDashArray = _WARN, 1.2, [3, 2]
    group.add(line)
    group.add(String(strap.left_x_cm * scale + 3, left_y * scale + 3, f"#{strap.number}",
                     fontName="Helvetica-Bold", fontSize=6, fillColor=_WARN))  # fmt: skip
    return group


def _straps(doc: PlanDocument, t: dict[str, str], s: dict[str, ParagraphStyle]) -> list[Any]:
    """The listed straps: where, after which step, the tension, and how to apply them."""
    cell, head = s["cell"], s["head"]

    def p(text: str, style: ParagraphStyle = cell) -> Paragraph:
        return Paragraph(_safe(text), style)

    rows: list[list[Any]] = [[p(t[k], head) for k in (
        "col.strap", "col.after", "col.where", "col.tension", "col.strapCheck")]]  # fmt: skip
    for strap in doc.straps:
        x, left, right = number(strap.x_cm), number(strap.left_x_cm), number(strap.right_x_cm)
        points = {"lp": strap.left_point, "rp": strap.right_point}
        where = (t["strap.opposite"].format(x=x, **points) if left == right
                 else t["strap.where"].format(x=x, left=left, right=right, **points))  # fmt: skip
        tension = _tension(strap, t)
        check = ("-" if strap.problem is None
                 else t["strap.problem"].format(problem=strap.problem.rstrip(".")))  # fmt: skip
        rows.append([p(f"#{strap.number}"), p(str(strap.after_step)), p(where), p(tension),
                     p(_cut(check), cell if strap.problem is None else s["warnCell"])])  # fmt: skip
    widths = [14 * mm, 18 * mm, 100 * mm, 80 * mm]
    guide = [t[f"strap.guide.{key}"] for key in ("ratchet", "edges", "tension", "doors",
                                                  "retension")]  # fmt: skip
    # Which straps, from the rule set: the plan assumes this LC and STF (ADR-0079 rule 9).
    first = doc.straps[0]
    if first.lc_dan is not None and first.stf_dan is not None:
        guide.insert(0, t["strap.guide.kind"].format(lc=number(_up(first.lc_dan)),
                                                     stf=number(_up(first.stf_dan))))  # fmt: skip
    # How precisely the strapped units stand (ADR-0081): the margin and that it is an
    # unverified project assumption, or "exactly" without one. First, before how to strap.
    guide.insert(0, t["strap.guide.noTolerance"] if not doc.strap_tolerance_cm
                 else t["strap.guide.tolerance"].format(
                     tolerance=number(floor(doc.strap_tolerance_cm * 10) / 10)))  # fmt: skip
    return [
        p(t["straps"], s["h2"]),
        p(t["straps.legend"], s["body"]),
        Spacer(1, 2 * mm),
        _table(rows, [*widths, _WIDTH - sum(widths)]),
        Spacer(1, 2 * mm),
        *[p(f"- {line}", s["body"]) for line in guide],
    ]


def _tension(strap: StrapLine, t: dict[str, str]) -> str:
    """The range on the far-side indicator, or the one exact value when the two meet."""
    if strap.stf_dan is None or strap.max_dan is None:
        return t["strap.unknown"]
    low, high = _up(strap.stf_dan), _down(strap.max_dan)
    if high <= low:  # never an inverted range: the ceiling is the STF itself
        return t["strap.tensionExact"].format(stf=number(high))
    return t["strap.tension"].format(stf=number(low), max=number(high))


def _up(value: float) -> float:
    """A minimum to print: rounded up to 0.1, never stated below the real value."""
    return ceil(value * 10 - 1e-9) / 10


def _down(value: float) -> float:
    """A maximum to print: rounded down to 0.1, never stated above the real value."""
    return floor(value * 10 + 1e-9) / 10


_Anchor = Literal["start", "middle", "end"]


def _tick(top: float, count: int = 8) -> float:
    """A round step (1, 2 or 5 times a power of ten) giving at most ``count`` intervals."""
    raw = top / count
    magnitude = 10.0 ** floor(log10(raw))
    return next(f * magnitude for f in (1.0, 2.0, 5.0, 10.0) if f * magnitude >= raw)


def _chart(dist: Distribution, t: dict[str, str]) -> Drawing:
    """The admissible area, the axles and the load's centre of gravity (DO-02)."""
    width, height = _WIDTH, 70 * mm
    left, bottom, right, top = 44.0, 30.0, 10.0, 16.0
    xs = [0.0, dist.length_cm, *(x for _, x in dist.supports), *(p.x_cm for p in dist.states)]
    x0, x1 = min(xs), max(xs)
    highest = max([dist.payload_kg, *(p.mass_kg for p in dist.states)])
    y_step = _tick(highest * 1.05)
    y1 = y_step * -(-highest * 1.05 // y_step)

    def px(x: float) -> float:
        return left + (x - x0) / (x1 - x0) * (width - left - right)

    def py(kg: float) -> float:
        return bottom + kg / y1 * (height - bottom - top)

    def text(x: float, y: float, value: str, anchor: _Anchor = "middle", size: float = 6,
             color: colors.Color = _MUTED) -> String:  # fmt: skip
        return String(x, y, _plain(value), fontName="Helvetica", fontSize=size,
                      fillColor=color, textAnchor=anchor)  # fmt: skip

    drawing = Drawing(width, height)
    kg = 0.0
    while kg <= y1 + 1e-9:
        drawing.add(Line(px(x0), py(kg), px(x1), py(kg), strokeColor=_LINE, strokeWidth=0.3))
        drawing.add(text(left - 3, py(kg) - 2, number(kg), "end"))
        kg += y_step
    x_step = _tick(x1 - x0, 12)
    x = x_step * -(-x0 // x_step)
    while x <= x1 + 1e-9:
        drawing.add(Line(px(x), py(0), px(x), py(0) - 2, strokeColor=_MUTED, strokeWidth=0.5))
        drawing.add(text(px(x), py(0) - 9, number(x)))
        x += x_step
    for edge in (0.0, dist.length_cm):  # the cargo space
        drawing.add(Line(px(edge), py(0), px(edge), py(y1), strokeColor=_MUTED,
                         strokeWidth=0.5, strokeDashArray=[2, 2]))  # fmt: skip
    # The admissible area in conservative steps (never above the limit between samples), one
    # staircase polygon per run of adjacent segments.
    runs: list[list[tuple[float, float, float, float]]] = []
    for step in conservative_steps(dist.points):
        if runs and runs[-1][-1][1] == step[0]:
            runs[-1].append(step)
        else:
            runs.append([step])
    for run in runs:
        upper = [c for start, end, _, high in run for c in (px(start), py(high), px(end), py(high))]
        lower = [c for start, end, low, _ in reversed(run)
                 for c in (px(end), py(low), px(start), py(low))]  # fmt: skip
        drawing.add(Polygon(upper + lower, fillColor=_FILL, strokeColor=None, strokeWidth=0))
        drawing.add(PolyLine(upper, strokeColor=_INK, strokeWidth=1.2))
        if any(low > 0 for _, _, low, _ in run):
            drawing.add(PolyLine(lower, strokeColor=_INK, strokeWidth=0.8,
                                 strokeDashArray=[3, 2]))  # fmt: skip
    drawing.add(Line(px(x0), py(0), px(x1), py(0), strokeColor=_INK, strokeWidth=0.8))
    drawing.add(Line(px(x0), py(0), px(x0), py(y1), strokeColor=_INK, strokeWidth=0.8))
    for label, x in dist.supports:
        drawing.add(Polygon([px(x), py(0), px(x) - 4, py(0) - 6, px(x) + 4, py(0) - 6],
                            fillColor=_INK, strokeColor=None, strokeWidth=0))  # fmt: skip
        drawing.add(text(px(x), py(0) - 17, label, color=_INK))
    for state in dist.states:
        color = _INK if state.inside else _WARN
        drawing.add(Circle(px(state.x_cm), py(state.mass_kg), 3.2, fillColor=color,
                           strokeColor=colors.white, strokeWidth=0.6))  # fmt: skip
        mark = str(state.number) + ("" if state.inside else " !")
        drawing.add(text(px(state.x_cm) + 5, py(state.mass_kg) + 3, mark, "start", 7, color))
    drawing.add(text(left, height - 8, t["distribution.y"], "start", 7, _INK))
    drawing.add(text(px((x0 + x1) / 2), 1, t["distribution.x"], size=7, color=_INK))
    return drawing


def _distribution(dist: Distribution, t: dict[str, str], s: dict[str, ParagraphStyle]
                  ) -> list[Any]:  # fmt: skip
    """The load distribution plan section (DO-02, RE-01)."""
    cell, head = s["cell"], s["head"]

    def p(text: str, style: ParagraphStyle = cell) -> Paragraph:
        return Paragraph(_safe(text), style)

    title = p(t["distribution"], s["h2"])
    if dist.reason is not None:
        return [title, p(t["distribution.none"].format(reason=dist.reason), s["body"])]
    notes = [p(t["distribution.legend"], s["small"])]
    if dist.lower:
        notes.append(p(t["distribution.min"].format(detail=dist.lower), s["small"]))
    notes += [p(f"- {c}", s["body"]) for c in dist.caveats]
    story: list[Any] = [KeepTogether([title, _chart(dist, t), Spacer(1, 2 * mm), *notes]),
                        Spacer(1, 2 * mm)]  # fmt: skip
    rows: list[list[Any]] = [
        [
            p(t[k], head)
            for k in ("col.step", "col.state", "col.mass", "col.cog", "col.admissible", "col.check")
        ]
    ]
    for state in dist.states:
        verdict = t["state.inside"] if state.inside else t["state.outside"]
        rows.append([p(str(state.number)), p(state.label), p(f"{number(state.mass_kg)} kg"),
                     p(f"{number(state.x_cm)} cm"), p(state.admissible),
                     p(verdict, cell if state.inside else s["warn"])])  # fmt: skip
    widths = [12 * mm, 60 * mm, 24 * mm, 28 * mm, 40 * mm]
    story.append(_table(rows, [*widths, _WIDTH - sum(widths)]))
    story.append(p(t["limits"], s["h2"]))
    rows = [[p(t["col.span"], head), p(t["col.limit"], head), p(t["col.example"], head)]]
    rows += [[p(f"{number(span.start_cm)} - {number(span.end_cm)} cm"), p(span.limit),
              p(_cut(span.example) or "-")] for span in dist.limits]  # fmt: skip
    story.append(_table(rows, [34 * mm, 70 * mm, _WIDTH - 104 * mm]))
    story.append(p(t["distribution.data"], s["h2"]))
    rows = [[p(t[k], head) for k in ("col.bearing", "col.x", "col.tare_load", "col.max_load",
                                     "col.min_load")]]  # fmt: skip
    rows += [[p(v) for v in row] for row in dist.data]
    if dist.data:
        story.append(_table(rows, [70 * mm, 30 * mm, 30 * mm, 30 * mm, _WIDTH - 160 * mm]))
    story.append(p(dist.weights, s["body"]))
    return story


def _table(rows: list[list[Any]], widths: list[float], *, header: bool = True) -> Table:
    table = LongTable(rows, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands: list[tuple[Any, ...]] = [
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, -1), 0.25, _LINE),
        ("LEFTPADDING", (0, 0), (-1, -1), 3),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        commands.append(("BACKGROUND", (0, 0), (-1, 0), _FILL))
    table.setStyle(TableStyle(commands))
    return table


def _list(items: tuple[str, ...], empty: str, style: ParagraphStyle) -> list[Paragraph]:
    return [Paragraph(f"- {_safe(t)}", style) for t in items] or [Paragraph(_safe(empty), style)]


def render_pdf(doc: PlanDocument) -> bytes:
    """The PDF of a load plan document (DO-01).

    Args:
        doc: The document content.

    Returns:
        The PDF bytes; the same document always gives the same bytes.

    Raises:
        DocumentLayoutError: If a part of the document does not fit on a page.
    """
    t, s = doc.texts, _styles()
    cell, head = s["cell"], s["head"]

    def p(text: str, style: ParagraphStyle = cell) -> Paragraph:
        return Paragraph(_safe(text), style)

    story: list[Any] = [p(f"{t['title']}: {doc.plan_name}", s["title"])]
    if doc.status is PlanStatus.INCOMPLETE:
        story.append(p(t["status.incomplete"], s["warn"]))
        story += [p(f"- {e}", s["body"]) for e in doc.errors]
    else:
        story.append(p(f"{t['status']}: {t['status.validated']}", s["body"]))
    notice = Table([[p(doc.notice, s["notice"])]], colWidths=[_WIDTH])
    notice.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 1, _INK),
                                ("BACKGROUND", (0, 0), (-1, -1), _ESTIMATED),
                                ("TOPPADDING", (0, 0), (-1, -1), 5),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]))  # fmt: skip
    story += [Spacer(1, 3 * mm), notice, Spacer(1, 3 * mm)]
    story.append(_table([[p(k, head), p(v)] for k, v in doc.summary], [60 * mm, 120 * mm],
                        header=False))  # fmt: skip
    # Views: units further from the viewer first, so that nearer ones are drawn over them.
    story.append(p(t["views"], s["h2"]))
    top = sorted(doc.boxes, key=lambda b: (b.high[2], b.rank))
    side = sorted(doc.boxes, key=lambda b: (-b.low[1], b.rank))
    story.append(_view(doc, top, (0, 1), t["view.top"], s["small"]))
    story.append(_view(doc, side, (0, 2), t["view.side"], s["small"]))
    story += _distribution(doc.distribution, t, s)
    # Loading steps (SI-03).
    story += [p(t["steps"], s["h2"]), p(t["steps.legend"], s["small"]), Spacer(1, 2 * mm)]
    rows: list[list[Any]] = [[p(t[k], head) for k in (
        "col.step", "col.unit", "col.item", "col.stop", "col.position", "col.orientation",
        "col.support", "col.notes")]]  # fmt: skip
    for step in doc.steps:
        x, y, z = (number(v) for v in step.position)
        rows.append([p(str(step.rank)), p(step.unit_id), p(step.item), p(step.stop or "-"),
                     p(f"{x} / {y} / {z}"), p(step.orientation), p(step.support),
                     p(_cut("; ".join(step.notes)) or "-")])  # fmt: skip
    widths = [12 * mm, 22 * mm, 42 * mm, 14 * mm, 28 * mm, 52 * mm, 24 * mm]
    story.append(_table(rows, [*widths, _WIDTH - sum(widths)]))
    # Not loaded, data flags, securing and warnings.
    if doc.unloaded:
        story.append(p(t["unplaced"], s["h2"]))
        rows = [[p(t["col.unit"], head), p(t["col.item"], head), p(t["col.reason"], head)]]
        rows += [[p(u.unit_id), p(u.item + (f" ({t['mandatory']})" if u.mandatory else "")),
                  p(_cut(u.reason))] for u in doc.unloaded]  # fmt: skip
        story.append(_table(rows, [30 * mm, 70 * mm, _WIDTH - 100 * mm]))
    story.append(p(t["flags"], s["h2"]))
    story += _list(doc.flags, t["flags.none"], s["body"])
    story.append(p(t["securing"], s["h2"]))
    story += _list(doc.securing, t["securing.none"], s["body"])
    # A plan that holds only with its straps says so in body text (ADR-0079 section 1).
    if doc.valid_only_with_straps:
        story.append(p(t["securing.strapsListed"], s["body"]))
    # Said only where a warning gives an indicative count, in either mode (ADR-0078).
    if doc.indicative_straps:
        story.append(p(t["securing.straps"], s["small"]))
    if doc.straps:
        story += _straps(doc, t, s)
    # Required actions, like the straps: the plan holds only with them (ADR-0082 rule 8).
    if doc.equipment or doc.locking_bars:
        story.append(p(t["equipment"], s["h2"]))
        story.append(p(t["equipment.legend"], s["body"]))
        story += [p("- " + t[f"equipment.{e.kind}.line"].format(
            unit=e.unit_id, step=e.step, length=number(e.length_cm),
            width=number(e.width_cm), straps=", ".join(f"#{n}" for n in e.straps),
            purpose=t[f"equipment.purpose.{e.purpose}"] if e.purpose else ""), s["body"])
            for e in doc.equipment]  # fmt: skip
        story += [p("- " + line, s["body"]) for line in doc.locking_bars]
    story.append(p(t["findings"], s["h2"]))
    story += _list(doc.findings, t["findings.none"], s["body"])

    def footer(canvas: Any, template: Any) -> None:
        # The whole notice on every page (AR-07): wrapped, never cut.
        canvas.saveState()
        note = p(doc.notice, s["small"])
        _, height = note.wrapOn(canvas, _WIDTH - 25 * mm, _MARGIN)
        note.drawOn(canvas, _MARGIN, 5 * mm)
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(_MUTED)
        canvas.drawRightString(
            _PAGE[0] - _MARGIN, 5 * mm + height - 7, f"{t['page']} {template.page}"
        )
        canvas.restoreState()

    buffer = io.BytesIO()
    pdf = SimpleDocTemplate(buffer, pagesize=_PAGE, leftMargin=_MARGIN, rightMargin=_MARGIN,
                            topMargin=_MARGIN, bottomMargin=_MARGIN + 8 * mm,
                            title=_plain(f"{t['title']}: {doc.plan_name}"),
                            author="Truck Loading Optimizer", creator="Truck Loading Optimizer",
                            producer="Truck Loading Optimizer", subject=t["title"],
                            invariant=1, lang=doc.language.value)  # fmt: skip
    try:
        pdf.build(story, onFirstPage=footer, onLaterPages=footer)
    except LayoutError:
        # reportlab's message quotes the flowable's text (customer content): not passed on.
        raise DocumentLayoutError("the plan cannot be laid out as a document") from None
    return buffer.getvalue()
