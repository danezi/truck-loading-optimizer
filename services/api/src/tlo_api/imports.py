"""CSV and Excel import of load lists, with limits and errors per row (SA-02, IN-06; ADR-0029).

A file becomes draft lines (:class:`~tlo_domain.data_quality.DraftLine`), exactly like manual
entry; both then go through the same completion and data-quality checks (SA-05, DM-01 to
DM-03). Nothing is repaired silently: a cell that cannot be read is an error naming its row and
column, and a file with errors imports nothing.

**Format.** The first row names the columns (case and spaces ignored; German and French names
are accepted too, e.g. ``Bezeichnung``, ``Menge``, ``Länge_cm``); ``designation`` is required,
the others optional: ``quantity``, ``length_cm``, ``width_cm``, ``height_cm``,
``gross_mass_kg``, ``reference``, ``categories`` (separated by ``;`` or ``|``),
``fragility``, ``stop``, ``stop_sequence`` (1 = unloaded first), ``group``, ``priority``,
``remarks``, ``dimensions_source`` and ``mass_source`` (``declared``, ``measured`` or
``estimated``; default ``declared``). Numbers may use a decimal comma; a number that could
hold a thousands separator (``1.234``, ``1,234``) is refused as ambiguous.
CSV is UTF-8 (with or without BOM), else Windows-1252; the separator is ``,``, ``;`` or
a tab. Excel files (``.xlsx``) are read from their first sheet.

**Limits** (against oversized or hostile files, threat T18): 2 MB per file, 2,000 lines,
30 columns, 1,000 characters per cell; an ``.xlsx`` may expand to at most 20 MB in at most 200
parts, and XML is parsed with ``defusedxml`` (no entity expansion).
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Final

from pydantic import ValidationError
from tlo_domain.data_quality import DraftLine

__all__ = [
    "COLUMNS",
    "MAX_BYTES",
    "MAX_ROWS",
    "ImportResult",
    "RowError",
    "parse_csv",
    "parse_xlsx",
]

MAX_BYTES: Final = 2_000_000
MAX_ROWS: Final = 2_000
MAX_COLUMNS: Final = 30
MAX_CELL: Final = 1_000
_MAX_XLSX_EXPANDED: Final = 20_000_000
_MAX_XLSX_PARTS: Final = 200

#: Recognised columns and the draft field each fills.
COLUMNS: Final = {
    "designation": "designation", "quantity": "quantity", "length_cm": "length_cm",
    "width_cm": "width_cm", "height_cm": "height_cm", "gross_mass_kg": "gross_mass_kg",
    "reference": "reference", "categories": "categories", "fragility": "fragility",
    "stop": "stop_id", "stop_sequence": "stop_sequence", "group": "group",
    "priority": "priority", "remarks": "remarks", "dimensions_source": "dimensions_source",
    "mass_source": "mass_source",
}  # fmt: skip
#: German and French column names (the UI speaks fr, de and en; CLAUDE.md section 8).
ALIASES: Final = {
    "bezeichnung": "designation", "menge": "quantity", "anzahl": "quantity",
    "länge_cm": "length_cm", "laenge_cm": "length_cm", "breite_cm": "width_cm",
    "höhe_cm": "height_cm", "hoehe_cm": "height_cm", "gewicht_kg": "gross_mass_kg",
    "referenz": "reference", "kategorien": "categories", "zerbrechlichkeit": "fragility",
    "stopp": "stop", "gruppe": "group", "priorität": "priority", "prioritaet": "priority",
    "bemerkungen": "remarks", "stopp_reihenfolge": "stop_sequence",
    "désignation": "designation", "quantité": "quantity", "quantite": "quantity",
    "longueur_cm": "length_cm", "largeur_cm": "width_cm", "hauteur_cm": "height_cm",
    "poids_kg": "gross_mass_kg", "référence": "reference", "catégories": "categories",
    "fragilité": "fragility", "arrêt": "stop", "arret": "stop", "groupe": "group",
    "priorité": "priority", "remarques": "remarks", "ordre_arrêt": "stop_sequence",
    "ordre_arret": "stop_sequence",
}  # fmt: skip
_NUMBERS: Final = frozenset({"quantity", "length_cm", "width_cm", "height_cm", "gross_mass_kg"})
# "1.234" or "1,234": a thousands separator or a decimal? Guessing could be off by 1000x.
_AMBIGUOUS: Final = re.compile(r"[1-9]\d{0,2}([.,]\d{3})+")


@dataclass(frozen=True)
class RowError:
    """A problem of the file: ``row`` is the file row (1 = header, 0 = the whole file)."""

    row: int
    column: str
    message: str


@dataclass(frozen=True)
class ImportResult:
    """Draft lines, or the errors that stopped the import (never both).

    ``stops`` holds the ``(stop, sequence)`` pairs of a ``stop_sequence`` column, ``None``
    when the file has no such column (the order is then assumed and reported).
    """

    drafts: tuple[DraftLine, ...]
    errors: tuple[RowError, ...]
    stops: tuple[tuple[str, int], ...] | None = None


def _fail(message: str, row: int = 0, column: str = "file") -> ImportResult:
    return ImportResult((), (RowError(row, column, message),))


def _number(text: str) -> float | str:
    """A number from a cell; a decimal comma is accepted. Unreadable text is returned as is."""
    cleaned = text.strip().replace(" ", "")
    if "," in cleaned and "." not in cleaned:
        cleaned = cleaned.replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError:
        return text
    return int(value) if value.is_integer() else value


def _rows(header: Sequence[object], rows: Iterable[Sequence[object]]) -> ImportResult:
    """Turn a header and data rows into drafts, collecting every error."""
    given = [str(h).strip().lower().replace(" ", "_") for h in header]
    names = [ALIASES.get(n, n) for n in given]
    if len(names) > MAX_COLUMNS:
        return _fail(f"at most {MAX_COLUMNS} columns", 1, "header")
    unknown = [g for g, n in zip(given, names, strict=True) if n and n not in COLUMNS]
    errors = [RowError(1, n, "unknown column") for n in unknown]
    if "designation" not in names:
        errors.append(RowError(1, "designation", "required column missing"))
    if len({n for n in names if n}) != len([n for n in names if n]):
        errors.append(RowError(1, "header", "a column appears twice"))
    if errors:
        return ImportResult((), tuple(errors))
    drafts: list[DraftLine] = []
    sequences: dict[str, int] = {}
    for index, raw in enumerate(rows, start=2):
        if index - 1 > MAX_ROWS:
            return _fail(f"at most {MAX_ROWS} lines", index, "file")
        cells = ["" if c is None else str(c) for c in raw]
        while cells and not cells[-1].strip():
            cells.pop()  # trailing empty cells (spreadsheets pad rows)
        if not cells:
            continue  # an empty row
        if len(cells) > len(names):
            errors.append(RowError(index, "row", "more cells than columns"))
            continue
        data: dict[str, object] = {"id": f"L{index}"}
        before = len(errors)
        sequence: str | None = None
        for position, (name, cell) in enumerate(zip(names, cells, strict=False), start=1):
            if not cell.strip():
                continue
            if not name:
                errors.append(RowError(index, f"column {position}",
                                       "a value in a column without a name"))  # fmt: skip
                continue
            if len(cell) > MAX_CELL:
                errors.append(RowError(index, name, f"at most {MAX_CELL} characters"))
                continue
            field = COLUMNS[name]
            if name in _NUMBERS and _AMBIGUOUS.fullmatch(cell.strip()):
                errors.append(RowError(index, name, "ambiguous number: a thousands separator or "
                                       "a decimal? Write 1234 or 1.5"))  # fmt: skip
            elif name == "stop_sequence":
                sequence = cell.strip()
            elif name in _NUMBERS:
                data[field] = _number(cell)
            elif name == "categories":
                data[field] = [c.strip() for c in cell.replace("|", ";").split(";") if c.strip()]
            else:
                data[field] = cell.strip()
        if "stop_sequence" in names:
            _check_sequence(index, data.get("stop_id"), sequence, sequences, errors)
        if len(errors) > before:
            continue  # a cell of this row is already reported: no second, derived error
        try:
            drafts.append(DraftLine.model_validate(data))
        except ValidationError as error:
            reverse = {v: k for k, v in COLUMNS.items()}
            for problem in error.errors():
                location = problem.get("loc", ())
                field = str(location[0]) if location else "row"
                errors.append(RowError(index, reverse.get(field, field), str(problem["msg"])))
    if errors:
        return ImportResult((), tuple(errors))
    if not drafts:
        return _fail("the file has no lines")
    stops = tuple(sequences.items()) if "stop_sequence" in names else None
    return ImportResult(tuple(drafts), (), stops)


def _check_sequence(index: int, stop: object, sequence: str | None,
                    sequences: dict[str, int], errors: list[RowError]) -> None:  # fmt: skip
    """Record the unloading sequence of the row's stop; report gaps and contradictions."""
    if stop is None:
        if sequence is not None:
            errors.append(RowError(index, "stop_sequence", "a sequence without a stop"))
        return
    if sequence is None:
        errors.append(RowError(index, "stop_sequence", "the stop has no sequence"))
        return
    if not sequence.isdigit() or not 1 <= int(sequence) <= 1000:
        errors.append(RowError(index, "stop_sequence", "a whole number from 1 to 1000"))
        return
    known = sequences.setdefault(str(stop), int(sequence))
    if known != int(sequence):
        errors.append(RowError(index, "stop_sequence",
                               f"stop {stop} already has sequence {known}"))  # fmt: skip


def _decode(data: bytes) -> str:
    """UTF-8, else Windows-1252; undefined bytes raise instead of being replaced."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252")


def parse_csv(data: bytes) -> ImportResult:
    r"""Read a CSV file (see the module docstring for format and limits).

    Example:
        >>> parse_csv(b"designation;quantity;length_cm;width_cm;height_cm\nBox;2;60;40;40")
        ... # doctest: +ELLIPSIS
        ImportResult(drafts=(DraftLine(id='L2', designation='Box', ...),), errors=(), stops=None)
    """
    if len(data) > MAX_BYTES:
        return _fail(f"the file exceeds {MAX_BYTES} bytes")
    if b"\x00" in data:
        return _fail("not a text file")
    try:
        text = _decode(data)
    except UnicodeDecodeError:
        return _fail("unknown text encoding: save the file as UTF-8")
    first = text.split("\n", 1)[0]
    delimiter = max((";", ",", "\t"), key=first.count) if first else ","
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        rows = list(_limited(reader))
    except csv.Error as error:
        return _fail(f"unreadable CSV: {error}")
    except _TooManyRowsError:
        return _fail(f"at most {MAX_ROWS} lines")
    if not rows:
        return _fail("the file is empty")
    return _rows(rows[0], rows[1:])


class _TooManyRowsError(Exception):
    """Raised while reading when the file has more rows than allowed."""


def _limited(rows: Iterable[Sequence[object]]) -> Iterable[Sequence[object]]:
    """Stop reading as soon as a file has too many rows (header and one spare row allowed)."""
    for count, row in enumerate(rows):
        if count > MAX_ROWS + 1:
            raise _TooManyRowsError
        yield row


def parse_xlsx(data: bytes) -> ImportResult:
    """Read the first sheet of an ``.xlsx`` file (see the module docstring)."""
    if len(data) > MAX_BYTES:
        return _fail(f"the file exceeds {MAX_BYTES} bytes")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            parts = archive.infolist()
            if len(parts) > _MAX_XLSX_PARTS:
                return _fail("not a plain .xlsx file (too many parts)")
            if sum(p.file_size for p in parts) > _MAX_XLSX_EXPANDED:
                return _fail("the .xlsx file expands too much")
    except zipfile.BadZipFile:
        return _fail("not an .xlsx file")
    # Imported here: openpyxl is only needed for Excel files. With defusedxml installed it
    # parses XML without entity expansion.
    import openpyxl

    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception:  # noqa: BLE001 - any parser failure is an unreadable file, reported
        return _fail("unreadable .xlsx file")
    try:
        sheet = book.worksheets[0]
        rows = list(_limited(sheet.iter_rows(values_only=True, max_col=MAX_COLUMNS + 1)))
    except _TooManyRowsError:
        return _fail(f"at most {MAX_ROWS} lines")
    except Exception:  # noqa: BLE001 - as above
        return _fail("unreadable .xlsx file")
    finally:
        book.close()
    if not rows:
        return _fail("the sheet is empty")
    header = ["" if c is None else str(c) for c in rows[0]]
    while header and not header[-1].strip():
        header.pop()
    return _rows(header, rows[1:])
