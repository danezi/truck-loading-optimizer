"""The load plan as a PDF (DO-01, SI-03, DO-03, AR-07; ADR-0032).

Lays out a :class:`~tlo_api.documents.content.PlanDocument` on A4 landscape pages:

1. title, status, summary and the decision-support notice in a frame;
2. a top view and a side view of the cargo space with each unit's step number;
3. the loading steps in order (position, orientation, support, securing and data notes);
4. the units not loaded, the estimated or missing data, the securing hints and the
   validator's warnings.

Every page repeats the notice in its footer (AR-07). The output is byte-identical for the
same document: reportlab's invariant mode removes the creation date and the random file
identifier (QL-03). The standard Helvetica font covers Western European text (cp1252); other
characters are shown as ``?``.
"""

from __future__ import annotations

import io
from typing import Any, Final
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Drawing, Rect, String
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

from tlo_api.documents.content import Box2, PlanDocument, number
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
    return KeepTogether([Paragraph(_safe(title), style), drawing, Spacer(1, 4 * mm)])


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
    story.append(p(t["securing.straps"], s["small"]))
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
