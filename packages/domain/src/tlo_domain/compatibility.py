"""Content categories: default handling rules and the compatibility matrix.

Requirements: CO-01, CO-02, MA-02.

The contents of an item determine default handling rules (specification §4.3): glass stands
upright with nothing on top, liquids travel low and never above sensitive goods, food is kept
apart from chemicals, odorous and dirty goods. These defaults, and the compatibility between
contents, are versioned data with sources, like the rule sets (ADR-0010):

- :class:`CategoryDefaults` gives the handling defaults of one content category;
  :func:`effective_handling` combines the defaults of all the categories of an article with the
  article's own declarations, which take precedence (MA-02).
- :class:`CompatibilityData` holds the matrix between *tags* (content categories and content
  traits such as ``odorous`` or ``soiling``): ``forbidden``, ``separated`` (a minimum distance
  or a partition) or ``allowed`` (CO-01); plus "never above" (directional) and "never next to"
  (symmetric) rules (CO-02).

The words "above", "next to" and "separated" have one shared geometric definition for the
engine and the validator, in ``docs/algorithms.md`` ("Shared geometric definitions"). Rules
"never next to" are refused until their distance threshold is defined there.

Dangerous goods follow ADR 7.5.2 and 7.5.4, whose tables are versioned data in
:mod:`tlo_domain.adr` (P1.14); a plan with dangerous goods always carries a reminder that the
safety adviser validates it (AD-05). Whether
a plan respects these rules is checked by the engine and, independently, by the validator
(ADR-0004); this module only provides the data and the lookup.
"""

from __future__ import annotations

from enum import StrEnum
from importlib import resources
from typing import Annotated, Final, Self

from pydantic import Field, Strict, model_validator

from tlo_domain.article import (
    Article,
    ContentCategory,
    Fragility,
    Handling,
    IbcShape,
    PackagingType,
    PhysicalState,
)
from tlo_domain.base import DomainModel, Flag, Label, PositiveCm
from tlo_domain.rules import IsoDate

__all__ = [
    "CategoryDefaults",
    "CompatibilityData",
    "CompatibilityError",
    "EffectiveHandling",
    "PairCheck",
    "PairRule",
    "Relation",
    "Tag",
    "effective_handling",
    "load_default_compatibility",
    "parse_compatibility",
    "tags_of",
]

Text = Annotated[str, Strict(), Field(min_length=1, max_length=500)]


class CompatibilityError(ValueError):
    """Raised when compatibility data cannot be loaded or are inconsistent."""


class Tag(StrEnum):
    """What compatibility rules apply to: a content category or a content trait."""

    GENERAL = "general"
    GLASS = "glass"
    LIQUID = "liquid"
    ELECTRONICS = "electronics"
    FOOD = "food"
    ANIMAL_FEED = "animal_feed"
    PHARMACEUTICAL = "pharmaceutical"
    CHEMICAL = "chemical"
    HEAVY_METAL = "heavy_metal"
    TEXTILE = "textile"
    FURNITURE = "furniture"
    ODOROUS = "odorous"
    ODOUR_SENSITIVE = "odour_sensitive"
    SOILING = "soiling"
    UNKNOWN_CONTENTS = "unknown_contents"
    DANGEROUS_GOODS = "dangerous_goods"


class Relation(StrEnum):
    """How two tags may travel together (CO-01), from the strictest to the most lenient."""

    FORBIDDEN = "forbidden"
    SEPARATED = "separated"
    ALLOWED = "allowed"


_RELATION_RANK: Final = (Relation.FORBIDDEN, Relation.SEPARATED, Relation.ALLOWED)

_CATEGORY_VALUES: Final = frozenset(c.value for c in ContentCategory)


def tags_of(article: Article) -> tuple[Tag, ...]:
    """The tags of an article, derived from everything it declares.

    - its content categories, or ``unknown_contents`` when none is declared: undeclared contents
      could be food, so they are kept apart like food (DM-03); a dangerous-goods unit without
      categories is identified by its UN number instead and gets no ``unknown_contents``;
    - its content traits (odorous, odour-sensitive, soiling);
    - ``liquid`` for an IBC, a drum or liquid dangerous goods, whatever the declared category;
    - ``dangerous_goods`` when it carries ADR data (the ADR tables are in :mod:`tlo_domain.adr`).

    An extra tag can only add restrictions, so deriving tags is always on the safe side.
    """
    contents = article.contents
    goods = article.dangerous_goods
    tags = [Tag(c.value) for c in contents.categories]
    if not tags and goods is None:
        tags = [Tag.UNKNOWN_CONTENTS]
    if contents.emits_odour:
        tags.append(Tag.ODOROUS)
    if contents.odour_sensitive:
        tags.append(Tag.ODOUR_SENSITIVE)
    if contents.soiling:
        tags.append(Tag.SOILING)
    liquid = (
        isinstance(article.shape, IbcShape)
        or article.packaging.type is PackagingType.DRUM
        or (goods is not None and goods.physical_state is PhysicalState.LIQUID)
    )
    if liquid and Tag.LIQUID not in tags:
        tags.append(Tag.LIQUID)
    if goods is not None:
        tags.append(Tag.DANGEROUS_GOODS)
    return tuple(tags)


class PairRule(DomainModel):
    """A rule between two tags.

    For ``relation`` and ``never_next_to`` the order of ``a`` and ``b`` does not matter. For
    ``never_above``, ``a`` must never be above ``b``; when both directions are forbidden, set
    ``never_below`` as well. There is at most one rule per unordered pair. ``min_distance_cm``
    is the distance that a ``separated`` relation requires when no partition is used.
    ``separator_units_allowed`` lets a wall of other units stand in for the distance, as ADR
    7.5.4 (b) allows for food; it is off by default because a row of boxes does not stop an
    odour or a leak (ADR-0016).
    """

    a: Tag
    b: Tag
    relation: Relation = Relation.ALLOWED
    min_distance_cm: PositiveCm | None = None
    partition_allowed: Flag = True
    separator_units_allowed: Flag = False
    never_above: Flag = False
    never_below: Flag = False
    never_next_to: Flag = False
    source: Text

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.relation is Relation.SEPARATED) != (self.min_distance_cm is not None):
            raise ValueError(f"{self.a}/{self.b}: a separated relation needs min_distance_cm, "
                             "and only it")  # fmt: skip
        if self.separator_units_allowed and self.relation is not Relation.SEPARATED:
            raise ValueError(f"{self.a}/{self.b}: separator units apply to a separated relation")
        if self.never_next_to:
            # The "next to" distance is not defined yet (docs/algorithms.md); refuse rather than
            # let the engine and the validator each pick their own.
            raise ValueError(f"{self.a}/{self.b}: never_next_to needs its distance threshold, "
                             "which is not defined yet")  # fmt: skip
        rules = (self.relation is not Relation.ALLOWED, self.never_above, self.never_below)
        if not any(rules):
            raise ValueError(f"{self.a}/{self.b}: the rule says nothing")
        return self


class PairCheck(DomainModel):
    """The result of comparing two articles: relation, separation and the rules behind it.

    ``min_distance_cm`` is the largest distance among the separated tag pairs;
    ``partition_allowed`` is true only if every separated pair allows a partition instead of the
    distance (a partition at least as high as the goods, AD-02 wording), and
    ``separator_units_allowed`` only if every separated pair allows a wall of units. ``rules``
    lists the pair rules that apply, with their sources, so that a rejection can be explained
    (OP-06).
    """

    relation: Relation
    min_distance_cm: Annotated[float, Strict(), Field(gt=0)] | None = None
    partition_allowed: Flag = True
    separator_units_allowed: Flag = False
    never_above: Flag = False
    never_below: Flag = False
    never_next_to: Flag = False
    rules: tuple[PairRule, ...] = ()


class CategoryDefaults(DomainModel):
    """The handling defaults of one content category, with their source (§4.3)."""

    category: ContentCategory
    handling: Handling
    source: Text


class CompatibilityData(DomainModel):
    """Versioned category defaults and compatibility rules (CO-01, CO-02, MA-02)."""

    id: Annotated[str, Strict(), Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$")]
    version: Annotated[str, Strict(), Field(pattern=r"^\d{4}\.\d+$")]
    valid_from: IsoDate
    title: Label
    defaults: tuple[CategoryDefaults, ...]
    pairs: tuple[PairRule, ...] = ()

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        categories = [d.category for d in self.defaults]
        if sorted(categories) != sorted(ContentCategory):
            missing = sorted(set(ContentCategory) - set(categories))
            raise ValueError(f"every category needs defaults exactly once; check {missing}")
        # One rule per unordered pair, so that the relation lookup is unambiguous (symmetric).
        pairs = [tuple(sorted((rule.a, rule.b))) for rule in self.pairs]
        if len(set(pairs)) != len(pairs):
            duplicate = next(p for p in pairs if pairs.count(p) > 1)
            raise ValueError(f"the pair {duplicate[0]}/{duplicate[1]} is given twice")
        return self

    def defaults_of(self, category: ContentCategory) -> Handling:
        """The handling defaults of a category."""
        return next(d.handling for d in self.defaults if d.category is category)

    def relation(self, a: Tag, b: Tag) -> tuple[Relation, float | None]:
        """The relation between two tags and the separation distance in cm (symmetric).

        Pairs without a rule are allowed. Whether a partition may replace the distance is only
        in :meth:`between`, which callers must use for separations.
        """
        for rule in self.pairs:
            if {rule.a, rule.b} == {a, b} and rule.relation is not Relation.ALLOWED:
                return (rule.relation, rule.min_distance_cm)
        return (Relation.ALLOWED, None)

    def never_above(self, upper: Tag, lower: Tag) -> bool:
        """True if an item with tag ``upper`` must never be above one with tag ``lower``."""
        return any(
            (r.never_above and r.a is upper and r.b is lower)
            or (r.never_below and r.a is lower and r.b is upper)
            for r in self.pairs
        )

    def never_next_to(self, a: Tag, b: Tag) -> bool:
        """True if items with these tags must never be next to each other (symmetric)."""
        return any(r.never_next_to and {r.a, r.b} == {a, b} for r in self.pairs)

    def between(self, first: Article, second: Article) -> PairCheck:
        """Everything the compatibility rules say about two articles (CO-01, CO-02).

        The relation is the strictest over all pairs of their tags; ``never_above`` means
        ``first`` must never be above ``second`` and ``never_below`` the reverse. The result does
        not depend on the order of the tags.
        """
        worst, distance, partition, units = Relation.ALLOWED, None, True, True
        rules: list[PairRule] = []
        above = below = next_to = False
        first_tags, second_tags = tags_of(first), tags_of(second)
        for rule in self.pairs:
            forward = rule.a in first_tags and rule.b in second_tags
            backward = rule.b in first_tags and rule.a in second_tags
            if not (forward or backward):
                continue
            rules.append(rule)
            if _RELATION_RANK.index(rule.relation) < _RELATION_RANK.index(worst):
                worst = rule.relation
            if rule.relation is Relation.SEPARATED and rule.min_distance_cm is not None:
                distance = max(distance or 0.0, rule.min_distance_cm)
                partition = partition and rule.partition_allowed
                units = units and rule.separator_units_allowed
            above = above or (forward and rule.never_above) or (backward and rule.never_below)
            below = below or (backward and rule.never_above) or (forward and rule.never_below)
            next_to = next_to or rule.never_next_to
        separated = worst is Relation.SEPARATED
        return PairCheck(relation=worst, min_distance_cm=distance if separated else None,
                         partition_allowed=partition if separated else True,
                         separator_units_allowed=units if separated else False, never_above=above,
                         never_below=below, never_next_to=next_to, rules=tuple(rules))  # fmt: skip

    def article_never_above(self, upper: Article, lower: Article) -> bool:
        """True if ``upper`` must never be above ``lower`` for any pair of their tags."""
        return self.between(upper, lower).never_above

    def articles_never_next_to(self, first: Article, second: Article) -> bool:
        """True if the two articles must never be next to each other."""
        return self.between(first, second).never_next_to


class EffectiveHandling(DomainModel):
    """The handling rules of an article and the defaults its overrides lifted, with the source.

    ``lifted`` lists the flags a category default set and the article's overrides cleared;
    plans show them as "default lifted" with ``source`` (MA-02).
    """

    handling: Handling
    lifted: tuple[Annotated[str, Strict(), Field(max_length=64)], ...] = ()
    source: Annotated[str, Strict(), Field(min_length=1, max_length=500)] | None = None


def effective_handling(article: Article, data: CompatibilityData) -> EffectiveHandling:
    """The handling rules of an article: category defaults, then article overrides (MA-02).

    The defaults of all the article's content categories, including ``liquid`` when it is
    derived from the shape, packaging or ADR data (:func:`tags_of`), are combined (every
    restriction applies); a
    value set in ``Article.handling_overrides`` replaces the combined default, so an article
    can lift or add a rule; lifting a rule needs a source. Without categories, the ``general``
    defaults apply. Restrictions that follow from the article's own declarations or from law
    always hold on top and cannot be lifted: "this way up", "nothing on top" (also one level or
    no load on top), moisture sensitivity, a temperature range (TE-01), unknown or high
    fragility (limited load on top, DM-03), dangerous goods accessible and liquid ones upright
    (AD-04). Preferring the floor always beats preferring the top.
    """
    categories = [ContentCategory(t.value) for t in tags_of(article) if t.value in _CATEGORY_VALUES]
    combined = Handling()
    for category in categories or [ContentCategory.GENERAL]:
        combined = combined.merged(data.defaults_of(category))
    defaults = combined
    overrides = article.handling_overrides
    if overrides is not None:
        changes = {k: v for k, v in overrides.model_dump(exclude={"source"}).items()
                   if v is not None}  # fmt: skip
        combined = Handling.model_validate({**combined.model_dump(), **changes})
    contents, stacking, goods = article.contents, article.stacking, article.dangerous_goods
    declared: dict[str, bool] = {}
    if article.orientation.this_side_up:
        declared["this_side_up"] = True
    if (stacking.nothing_on_top or stacking.max_levels == 1
            or stacking.max_load_on_top_kg == 0):  # fmt: skip
        declared["nothing_on_top"] = True
    if contents.moisture_sensitive:
        declared["moisture_sensitive"] = True
    if contents.temperature_min_c is not None or contents.temperature_max_c is not None:
        declared["temperature_controlled"] = True  # TE-01
    if contents.fragility in (None, Fragility.HIGH):
        declared["limited_load_on_top"] = True  # DM-03; the strength rule sets the limit
    if contents.fragility is Fragility.HIGH:
        declared["nothing_on_top"] = True  # same answer as data_quality.conservative_stacking
    if goods is not None:
        declared["accessible"] = True  # AD-04
        if goods.physical_state is PhysicalState.LIQUID:
            declared["this_side_up"] = True  # orientation arrows, ADR 5.2.1.10 (verify)
    result = {**combined.model_dump(), **declared}
    if result["prefer_floor"] and result["prefer_top"]:
        result["prefer_top"] = False  # low beats high whatever the overrides say
    handling = Handling.model_validate(result)
    lifted = tuple(name for name in type(handling).model_fields
                   if getattr(defaults, name) and not getattr(handling, name))  # fmt: skip
    source = overrides.source if overrides is not None and lifted else None
    return EffectiveHandling(handling=handling, lifted=lifted, source=source)


def parse_compatibility(text: str) -> CompatibilityData:
    """Validate compatibility data given as JSON text.

    Raises:
        CompatibilityError: If the text is not valid compatibility data.
    """
    try:
        return CompatibilityData.model_validate_json(text)
    except ValueError as exc:
        raise CompatibilityError(f"invalid compatibility data: {exc}") from exc


def load_default_compatibility() -> CompatibilityData:
    """The compatibility data shipped with this package (reads a package data file)."""
    entry = resources.files("tlo_domain") / "data" / "compatibility.json"
    return parse_compatibility(entry.read_text(encoding="utf-8"))
