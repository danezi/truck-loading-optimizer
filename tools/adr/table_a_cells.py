"""Parse the cells of ADR table A as printed in the PDF (plan step P2.31, ADR-0059).

Requirements: AD-01.

Each function takes the raw text of one cell and returns the value for
``tlo_domain.adr_table_a.TableARow``, or raises :class:`CellError` with the text it could not
read. Nothing is guessed: a cell the import cannot read stops the import (with page and row),
so that no row is stored with a silently wrong value. Only cells that ADR itself prints as a
reference elsewhere (column 7a "see SP 251", for example) are stored conservatively (not
allowed) with a note for review.
"""

from __future__ import annotations

import re
from typing import Final

__all__ = [
    "CellError",
    "codes",
    "excepted_quantity",
    "hazard_id",
    "labels",
    "limited_quantity",
    "special_provisions",
    "transport",
    "un_number",
]

#: Empty cells: nothing, a hyphen, an em dash or an en dash (escaped: ruff RUF001).
_EMPTY: Final = {"", "-", "\u2014", "\u2013"}
_LABEL: Final = re.compile(r"^(1(\.[4-6])?|2\.[1-3]|3|4\.[1-3]|5\.[12]|6\.[12]|7[ABCEX]|8|9A?)$")
_TUNNEL: Final = frozenset(
    {"B", "B1000C", "B/D", "B/E", "C", "C/D", "C/E", "C5000D", "D", "D/E", "E", "-"}
)
_LQ: Final = re.compile(r"^(\d+(?:[.,]\d+)?)\s*(ml|l|g|kg)$", re.IGNORECASE)


class CellError(ValueError):
    """Raised when a cell of table A cannot be read."""


def _clean(text: str) -> str:
    return " ".join(text.replace("\u00a0", " ").split())


def un_number(text: str) -> str:
    """Column 1: four digits, leading zeros kept (class 1 numbers start with 0).

    Example:
        >>> un_number(" 0336 ")
        '0336'
    """
    value = _clean(text)
    if not re.fullmatch(r"\d{4}", value):
        raise CellError(f"UN number {text!r}")
    return value


def labels(text: str) -> tuple[str, ...]:
    """Column 5: danger labels, primary first; ``7X`` means 7A, 7B or 7C.

    Example:
        >>> labels("3+6.1"), labels("7X"), labels("")
        (('3', '6.1'), ('7A', '7B', '7C'), ())
    """
    value = _clean(text).replace(" ", "")
    if value in _EMPTY or value.lower() == "none":
        return ()
    result: list[str] = []
    for part in value.split("+"):
        if not _LABEL.fullmatch(part):
            raise CellError(f"label {part!r} in {text!r}")
        result.extend(("7A", "7B", "7C") if part == "7X" else (part,))
    if len(set(result)) != len(result):
        raise CellError(f"repeated label in {text!r}")
    return tuple(result)


def special_provisions(text: str) -> tuple[str, ...]:
    """Column 6: special provision numbers such as ``274`` or ``640C``.

    Example:
        >>> special_provisions("274 601 640C")
        ('274', '601', '640C')
    """
    value = _clean(text)
    if value in _EMPTY:
        return ()
    parts = tuple(value.split())
    for part in parts:
        if not re.fullmatch(r"\d{1,3}[A-Z]?", part):
            raise CellError(f"special provision {part!r} in {text!r}")
    return parts


def codes(text: str, prefix: str) -> tuple[str, ...]:
    """Columns 16, 18 and 19: codes with a prefix (``V``, ``CV`` or ``S``).

    Example:
        >>> codes("CV13 CV28", "CV"), codes("S2 S20", "S"), codes("", "V")
        (('CV13', 'CV28'), ('S2', 'S20'), ())
    """
    value = _clean(text)
    if value in _EMPTY:
        return ()
    parts = tuple(value.split())
    for part in parts:
        if not re.fullmatch(rf"{prefix}\d{{1,2}}", part):
            raise CellError(f"{prefix} code {part!r} in {text!r}")
    return parts


def limited_quantity(text: str) -> tuple[dict[str, object], str | None]:
    """Column 7a: the limited quantity, with a note when it refers elsewhere.

    Returns the ``LimitedQuantity`` values and a note, or ``None``. A reference to a special
    provision (e.g. "see SP 251") is stored as "not allowed" with the note, for review.

    Example:
        >>> limited_quantity("5 L"), limited_quantity("0")
        (({'value': 5.0, 'unit': 'l'}, None), ({'value': 0.0}, None))
    """
    value = _clean(text)
    if value == "0":
        return {"value": 0.0}, None
    match = _LQ.fullmatch(value)
    if match:
        return {"value": float(match.group(1).replace(",", ".")),
                "unit": match.group(2).lower()}, None  # fmt: skip
    if re.search(r"\b(SP|DS|SV)\s*\d{3}\b", value):
        return {"value": 0.0}, f"7a: {value}"
    raise CellError(f"limited quantity {text!r}")


def excepted_quantity(text: str) -> str:
    """Column 7b: ``E0`` to ``E5``.

    Example:
        >>> excepted_quantity("E2")
        'E2'
    """
    value = _clean(text)
    if not re.fullmatch(r"E[0-5]", value):
        raise CellError(f"excepted quantity {text!r}")
    return value


def transport(text: str) -> tuple[int | None, str | None]:
    """Column 15: the transport category and, in brackets, the tunnel restriction code.

    Returns ``(category, tunnel)``: category ``None`` for ``-``; tunnel ``-`` for ``(-)`` and
    ``None`` when no code is printed.

    Example:
        >>> transport("2 (D/E)"), transport("1 (B1000C)"), transport("- (-)"), transport("4")
        ((2, 'D/E'), (1, 'B1000C'), (None, '-'), (4, None))
    """
    value = _clean(text)
    match = re.fullmatch(r"([0-4]|-)\s*(?:\(\s*([A-E0-9/\- ]+?)\s*\))?", value)
    if not match:
        raise CellError(f"transport category {text!r}")
    category = None if match.group(1) == "-" else int(match.group(1))
    tunnel = match.group(2)
    if tunnel is not None:
        tunnel = tunnel.replace(" ", "")
        if tunnel not in _TUNNEL:
            raise CellError(f"tunnel code {tunnel!r} in {text!r}")
    return category, tunnel


def hazard_id(text: str) -> str | None:
    """Column 20: the hazard identification number, e.g. ``33`` or ``X423``; ``None`` if empty.

    Example:
        >>> hazard_id("X423"), hazard_id("")
        ('X423', None)
    """
    value = _clean(text).replace(" ", "")
    if value in _EMPTY:
        return None
    if not re.fullmatch(r"X?\d{2,4}", value):
        raise CellError(f"hazard identification number {text!r}")
    return value
