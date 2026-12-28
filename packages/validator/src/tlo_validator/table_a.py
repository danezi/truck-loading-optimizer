"""The validator's own lookup of a dangerous-goods declaration in ADR table A (AD-01).

Requirements: AD-01, AD-02, AD-03, AD-04, MA-07 (ADR-0059).

This is the second, independent implementation of the matching rules of ADR-0059; the engine
has its own (ADR-0004). Both fill :class:`tlo_domain.adr_table_a.ResolvedGoods`, so tests can
compare them.

1. The rows of the UN number are narrowed by each declared field in turn (class, classification
   code, packing group); a field left empty does not narrow. If a field leaves no row, the
   declaration contradicts the table.
2. Several remaining rows are combined to their most severe values.
3. Labels, limited and excepted quantity, tunnel code and packing group are compared.
4. ADR 7.5.4 (CV28): the table decides once verified; before that the class-based rule of
   ADR-0016 still applies as well, so unverified data never relax a check.
"""

from __future__ import annotations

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

__all__ = ["lookup"]

#: Rank of severity: a lower number is more severe.
_PG_RANK = {PackingGroup.I: 0, PackingGroup.II: 1, PackingGroup.III: 2}
_TUNNEL_RANK = {code: rank for rank, code in enumerate(TunnelCode)}


def _cite(table: AdrTableA, rows: tuple[TableARow, ...] | list[TableARow]) -> TableACitation:
    return TableACitation(table_id=table.id, edition=table.edition, version=table.version,
                          verified=table.verified,
                          pages=tuple(sorted({r.page for r in rows})))  # fmt: skip


def _error(code: TableAFindingCode, field: str | None = None, declared: str | None = None,
           table: str | None = None) -> TableAFinding:  # fmt: skip
    return TableAFinding(code=code, severity=Severity.ERROR, field=field,
                         declared=declared or None, table=table or None)  # fmt: skip


def _warning(code: TableAFindingCode, field: str | None = None, declared: str | None = None,
             table: str | None = None) -> TableAFinding:  # fmt: skip
    return TableAFinding(code=code, severity=Severity.WARNING, field=field,
                         declared=declared or None, table=table or None)  # fmt: skip


def _radioactive(label: str) -> bool:
    return label[0] == "7"


def _label_present(label: str, declared: tuple[str, ...]) -> bool:
    """A table label is present; "7X" of table A is met by any of 7A, 7B or 7C."""
    if _radioactive(label):
        return any(_radioactive(d) for d in declared)
    return label in declared


def _narrow(goods: DangerousGoods, rows: tuple[TableARow, ...]
            ) -> list[TableARow] | TableAFinding:  # fmt: skip
    remaining = list(rows)
    if goods.adr_class is not None:
        same = [r for r in remaining if r.adr_class is goods.adr_class]
        if not same:
            return _error(TableAFindingCode.CLASS_MISMATCH, "adr_class", goods.adr_class.value,
                          ", ".join(sorted({r.adr_class.value for r in remaining})))  # fmt: skip
        remaining = same
    if goods.classification_code is not None:
        same = [r for r in remaining if r.classification_code == goods.classification_code]
        if not same:
            return _error(TableAFindingCode.CLASSIFICATION_CODE_MISMATCH, "classification_code",
                          goods.classification_code,
                          ", ".join(sorted({r.classification_code or "none"
                                            for r in remaining})))  # fmt: skip
        remaining = same
    if goods.packing_group is not None:
        same = [r for r in remaining if r.packing_group is goods.packing_group]
        if not same:
            return _error(TableAFindingCode.PACKING_GROUP_MISMATCH, "packing_group",
                          goods.packing_group.value,
                          ", ".join(sorted({r.packing_group.value if r.packing_group else "none"
                                            for r in remaining})))  # fmt: skip
        remaining = same
    return remaining


def _as_declared(
    goods: DangerousGoods,
    food_toxic: bool,
    status: ResolveStatus,
    citation: TableACitation | None,
    finding: TableAFinding,
) -> ResolvedGoods:
    """The declaration unchanged, with one finding (no row to complete it from)."""
    return ResolvedGoods(status=status, labels=tuple(goods.labels),
                         packing_group=goods.packing_group, tunnel_code=goods.tunnel_code,
                         food_toxic=food_toxic, findings=(finding,),
                         citation=citation)  # fmt: skip


def lookup(goods: DangerousGoods, table: AdrTableA | None, *,
           fallback_food_toxic: bool) -> ResolvedGoods:  # fmt: skip
    """Resolve a declaration against table A, independently of the engine.

    Args:
        goods: The shipper's declaration.
        table: Table A of the edition in use, or ``None``.
        fallback_food_toxic: The class-based 7.5.4 rule of ADR-0016 for this declaration.

    Returns:
        The effective data, the findings (errors first) and the citation of the table.
    """
    declared_labels = tuple(goods.labels)
    if table is None:
        return _as_declared(
            goods,
            fallback_food_toxic,
            ResolveStatus.NO_TABLE,
            None,
            _warning(TableAFindingCode.NO_TABLE, "un_number", goods.un_number),
        )
    rows = table.rows_for(goods.un_number)
    if len(rows) == 0:
        return _as_declared(
            goods,
            fallback_food_toxic,
            ResolveStatus.UNKNOWN_UN,
            _cite(table, ()),
            _warning(TableAFindingCode.UNKNOWN_UN, "un_number", goods.un_number),
        )
    narrowed = _narrow(goods, rows)
    if isinstance(narrowed, TableAFinding):
        return _as_declared(
            goods, fallback_food_toxic, ResolveStatus.CONTRADICTED, _cite(table, rows), narrowed
        )

    errors: list[TableAFinding] = []
    warnings: list[TableAFinding] = []
    merged = len(narrowed) > 1
    if merged:
        warnings.append(_warning(TableAFindingCode.SEVERAL_ROWS_MERGED,
                                 table=", ".join(f"page {r.page}" for r in narrowed)))  # fmt: skip

    for row in narrowed:
        if row.carriage_prohibited:
            errors.append(_error(TableAFindingCode.CARRIAGE_PROHIBITED))
            break
    for row in narrowed:
        if row.not_subject_to_adr:
            warnings.append(_warning(TableAFindingCode.NOT_SUBJECT_TO_ADR))
            break

    table_labels: list[str] = []
    for row in narrowed:
        for label in row.labels:
            if label not in table_labels:
                table_labels.append(label)
    shown = ", ".join(table_labels)
    labels_derived = False
    if declared_labels:
        absent = [label for label in table_labels if not _label_present(label, declared_labels)]
        surplus = [d for d in declared_labels if d not in table_labels
                   and not (_radioactive(d) and any(map(_radioactive, table_labels)))]  # fmt: skip
        if absent:
            errors.append(_error(TableAFindingCode.LABEL_MISSING, "labels",
                                 ", ".join(declared_labels), shown))  # fmt: skip
        if surplus:
            warnings.append(_warning(TableAFindingCode.LABEL_EXTRA, "labels", ", ".join(surplus),
                                     shown))  # fmt: skip
        labels = declared_labels + tuple(absent)
    else:
        labels = tuple(table_labels)
        labels_derived = bool(labels)
        if labels_derived and table.verified:
            warnings.append(_warning(TableAFindingCode.LABEL_DERIVED, "labels", table=shown))
        elif labels_derived:
            # Unverified data may not let an unlabelled unit travel (ADR-0059, rule 5).
            errors.append(_error(TableAFindingCode.LABEL_DERIVED, "labels", table=shown))

    if goods.limited_quantity and any(r.limited_quantity.value == 0 for r in narrowed):
        errors.append(_error(TableAFindingCode.LIMITED_QUANTITY_NOT_ALLOWED, "limited_quantity",
                             "yes", "0"))  # fmt: skip
    if goods.excepted_quantity and "E0" in {r.excepted_quantity for r in narrowed}:
        errors.append(_error(TableAFindingCode.EXCEPTED_QUANTITY_NOT_ALLOWED,
                             "excepted_quantity", "yes", "E0"))  # fmt: skip

    tunnels = [r.tunnel_code for r in narrowed if r.tunnel_code is not None]
    real = [t for t in tunnels if t is not TunnelCode.NONE]
    from_table: TunnelCode | None
    if real:
        from_table = sorted(real, key=_TUNNEL_RANK.__getitem__)[0]
    else:
        from_table = TunnelCode.NONE if tunnels else None
    tunnel = goods.tunnel_code
    if tunnel is None:
        tunnel = from_table
        if from_table is not None:
            warnings.append(_warning(TableAFindingCode.FIELD_DERIVED, "tunnel_code",
                                     table=from_table.value))  # fmt: skip
    elif from_table is not None and _TUNNEL_RANK[from_table] < _TUNNEL_RANK[tunnel]:
        # "-" (no restriction) ranks last, so any real table code is stricter than it.
        warnings.append(_warning(TableAFindingCode.TUNNEL_CODE_STRICTER, "tunnel_code",
                                 tunnel.value, from_table.value))  # fmt: skip
        tunnel = from_table

    packing_group = goods.packing_group
    if packing_group is None:
        groups = [r.packing_group for r in narrowed if r.packing_group is not None]
        if groups:
            packing_group = sorted(groups, key=_PG_RANK.__getitem__)[0]
            warnings.append(_warning(TableAFindingCode.FIELD_DERIVED, "packing_group",
                                     table=packing_group.value))  # fmt: skip

    stowage = sorted({code for r in narrowed for code in r.stowage_codes})
    categories = sorted(r.transport_category for r in narrowed
                        if r.transport_category is not None)  # fmt: skip
    in_table = "CV28" in stowage
    return ResolvedGoods(
        status=ResolveStatus.MERGED if merged else ResolveStatus.MATCHED,
        labels=labels,
        labels_derived=labels_derived,
        packing_group=packing_group,
        tunnel_code=tunnel,
        transport_category=categories[0] if categories else None,
        stowage_codes=tuple(stowage),
        vehicle_codes=tuple(sorted({code for r in narrowed for code in r.vehicle_codes})),
        food_toxic=in_table if table.verified else (in_table or fallback_food_toxic),
        findings=tuple(errors + warnings),
        citation=_cite(table, narrowed),
    )
