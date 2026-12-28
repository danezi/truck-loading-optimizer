"""The engine's lookup of a dangerous-goods declaration in ADR table A (AD-01, ADR-0059).

Requirements: AD-01, AD-02, AD-03, AD-04, MA-07.

The validator has its own implementation of the same rules (``tlo_validator.table_a``,
ADR-0004); only the data and the result types are shared (``tlo_domain.adr_table_a``).

The rows of the UN number are filtered by the declared class, then classification code, then
packing group; a field the shipper did not declare does not filter. Several remaining rows are
merged to their most severe values. The declaration is then checked field by field. While the
table is not verified, its data may only make a rule stricter.
"""

from __future__ import annotations

from collections.abc import Sequence

from tlo_domain.adr_table_a import (
    AdrTableA,
    ResolvedGoods,
    ResolveStatus,
    TableACitation,
    TableAFinding,
    TableAFindingCode,
    TableARow,
)
from tlo_domain.article import DangerousGoods, PackingGroup, TunnelCode
from tlo_domain.plan import Severity

__all__ = ["resolve"]

_ERROR, _WARNING = Severity.ERROR, Severity.WARNING
_F = TableAFindingCode

#: Packing groups from the most to the least severe.
_PG_SEVERITY = (PackingGroup.I, PackingGroup.II, PackingGroup.III)

#: Tunnel codes from the most to the least restrictive (secondary source; domain review).
_TUNNEL_SEVERITY = tuple(TunnelCode)


def _citation(table: AdrTableA, rows: Sequence[TableARow]) -> TableACitation:
    pages = tuple(sorted({row.page for row in rows}))
    return TableACitation(table_id=table.id, edition=table.edition, version=table.version,
                          verified=table.verified, pages=pages)  # fmt: skip


def _finding(code: TableAFindingCode, severity: Severity, field: str | None = None,
             declared: str | None = None, table: str | None = None) -> TableAFinding:  # fmt: skip
    return TableAFinding(code=code, severity=severity, field=field, declared=declared or None,
                         table=table or None)  # fmt: skip


def _unique(values: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(values))


def _strictest_tunnel(codes: Sequence[TunnelCode | None]) -> TunnelCode | None:
    present = [c for c in codes if c is not None and c is not TunnelCode.NONE]
    if not present:
        return TunnelCode.NONE if TunnelCode.NONE in codes else None
    return min(present, key=_TUNNEL_SEVERITY.index)


def _most_severe_pg(groups: Sequence[PackingGroup | None]) -> PackingGroup | None:
    present = [g for g in groups if g is not None]
    return min(present, key=_PG_SEVERITY.index) if present else None


def _covers(declared: Sequence[str], label: str) -> bool:
    # Table A prints "7X" for class 7: one of 7A, 7B or 7C, whichever the package shows.
    if label.startswith("7"):
        return any(d.startswith("7") for d in declared)
    return label in declared


def _candidates(goods: DangerousGoods, rows: Sequence[TableARow],
                ) -> tuple[list[TableARow], TableAFinding | None]:  # fmt: skip
    steps: list[tuple[str, TableAFindingCode, object]] = [
        ("adr_class", _F.CLASS_MISMATCH, goods.adr_class),
        ("classification_code", _F.CLASSIFICATION_CODE_MISMATCH, goods.classification_code),
        ("packing_group", _F.PACKING_GROUP_MISMATCH, goods.packing_group),
    ]
    remaining = list(rows)
    for field, code, declared in steps:
        if declared is None:
            continue
        kept = [row for row in remaining if getattr(row, field) == declared]
        if not kept:
            table = ", ".join(sorted({str(getattr(r, field) or "none") for r in remaining}))
            return [], _finding(code, _ERROR, field, str(declared), table)
        remaining = kept
    return remaining, None


def resolve(goods: DangerousGoods, table: AdrTableA | None, *,
            fallback_food_toxic: bool) -> ResolvedGoods:  # fmt: skip
    """The effective dangerous-goods data of a declaration after the table A lookup.

    Args:
        goods: The shipper's declaration.
        table: Table A of the edition in use, or ``None`` when none is loaded.
        fallback_food_toxic: The conservative 7.5.4 rule of ADR-0016 for this declaration (class
            or label 6.1 or 6.2, class 9 of the 7.5.4 list); used without a matching row and,
            while the table is not verified, added to the table's CV28.

    Returns:
        The resolution; an ``error`` finding means the unit must not travel as declared.

    Example:
        >>> from tlo_domain.article import AdrClass
        >>> goods = DangerousGoods(un_number="9999", adr_class=AdrClass.CLASS_3, labels=("3",))
        >>> resolve(goods, None, fallback_food_toxic=False).status.value
        'no_table'
    """
    declared = tuple(goods.labels)
    fallback = ResolvedGoods(status=ResolveStatus.NO_TABLE, labels=declared,
                             packing_group=goods.packing_group, tunnel_code=goods.tunnel_code,
                             food_toxic=fallback_food_toxic)  # fmt: skip
    if table is None:
        return fallback.model_copy(
            update={"findings": (_finding(_F.NO_TABLE, _WARNING, "un_number", goods.un_number),)}
        )
    rows = table.rows_for(goods.un_number)
    if not rows:
        return fallback.model_copy(update={
            "status": ResolveStatus.UNKNOWN_UN, "citation": _citation(table, ()),
            # U1 of ADR-0059: keep the conservative fallback and flag the unknown number.
            "findings": (_finding(_F.UNKNOWN_UN, _WARNING, "un_number",
                                  goods.un_number),)})  # fmt: skip
    candidates, mismatch = _candidates(goods, rows)
    if mismatch is not None:
        return fallback.model_copy(update={
            "status": ResolveStatus.CONTRADICTED, "citation": _citation(table, rows),
            "findings": (mismatch,)})  # fmt: skip
    return _checked(goods, table, candidates, fallback_food_toxic)


def _checked(goods: DangerousGoods, table: AdrTableA, rows: list[TableARow],
             fallback_food_toxic: bool) -> ResolvedGoods:  # fmt: skip
    errors: list[TableAFinding] = []
    warnings: list[TableAFinding] = []
    if len(rows) > 1:
        warnings.append(_finding(_F.SEVERAL_ROWS_MERGED, _WARNING, None, None,
                                 ", ".join(f"page {r.page}" for r in rows)))  # fmt: skip
    if any(r.carriage_prohibited for r in rows):
        errors.append(_finding(_F.CARRIAGE_PROHIBITED, _ERROR))
    if any(r.not_subject_to_adr for r in rows):
        warnings.append(_finding(_F.NOT_SUBJECT_TO_ADR, _WARNING))

    table_labels = _unique([label for r in rows for label in r.labels])
    declared = tuple(goods.labels)
    derived = False
    if not declared:
        derived = bool(table_labels)
        labels = table_labels
        if derived:
            # Unverified data never let an unlabelled unit travel (ADR-0059, rule 5).
            finding = _finding(_F.LABEL_DERIVED, _WARNING if table.verified else _ERROR,
                               "labels", None, ", ".join(table_labels))  # fmt: skip
            (warnings if table.verified else errors).append(finding)
    else:
        missing = [label for label in table_labels if not _covers(declared, label)]
        extra = [label for label in declared
                 if label not in table_labels and not (label.startswith("7") and any(
                     t.startswith("7") for t in table_labels))]  # fmt: skip
        if missing:
            errors.append(_finding(_F.LABEL_MISSING, _ERROR, "labels", ", ".join(declared),
                                   ", ".join(table_labels)))  # fmt: skip
        if extra:
            warnings.append(_finding(_F.LABEL_EXTRA, _WARNING, "labels", ", ".join(extra),
                                     ", ".join(table_labels)))  # fmt: skip
        labels = _unique([*declared, *missing])

    if goods.limited_quantity and not all(r.limited_quantity.allowed for r in rows):
        errors.append(_finding(_F.LIMITED_QUANTITY_NOT_ALLOWED, _ERROR, "limited_quantity",
                               "yes", "0"))  # fmt: skip
    if goods.excepted_quantity and any(r.excepted_quantity == "E0" for r in rows):
        errors.append(_finding(_F.EXCEPTED_QUANTITY_NOT_ALLOWED, _ERROR, "excepted_quantity",
                               "yes", "E0"))  # fmt: skip

    table_tunnel = _strictest_tunnel([r.tunnel_code for r in rows])
    tunnel = _strictest_tunnel([goods.tunnel_code, table_tunnel])
    if goods.tunnel_code is None and table_tunnel is not None:
        warnings.append(_finding(_F.FIELD_DERIVED, _WARNING, "tunnel_code", None,
                                 table_tunnel.value))  # fmt: skip
    elif goods.tunnel_code is not None and tunnel is not goods.tunnel_code:
        warnings.append(_finding(_F.TUNNEL_CODE_STRICTER, _WARNING, "tunnel_code",
                                 goods.tunnel_code.value,
                                 table_tunnel.value if table_tunnel else None))  # fmt: skip

    packing_group = goods.packing_group
    if packing_group is None:
        packing_group = _most_severe_pg([r.packing_group for r in rows])
        if packing_group is not None:
            warnings.append(_finding(_F.FIELD_DERIVED, _WARNING, "packing_group", None,
                                     packing_group.value))  # fmt: skip

    categories = [r.transport_category for r in rows if r.transport_category is not None]
    cv28 = any("CV28" in r.stowage_codes for r in rows)
    food_toxic = cv28 if table.verified else cv28 or fallback_food_toxic
    return ResolvedGoods(
        status=ResolveStatus.MERGED if len(rows) > 1 else ResolveStatus.MATCHED,
        labels=labels,
        labels_derived=derived,
        packing_group=packing_group,
        tunnel_code=tunnel,
        transport_category=min(categories) if categories else None,
        stowage_codes=tuple(sorted({c for r in rows for c in r.stowage_codes})),
        vehicle_codes=tuple(sorted({c for r in rows for c in r.vehicle_codes})),
        food_toxic=food_toxic,
        findings=(*errors, *warnings),
        citation=_citation(table, rows),
    )
