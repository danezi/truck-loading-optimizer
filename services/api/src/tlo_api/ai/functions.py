"""The typed function schema of the assistant (draft for P2.04; AS-02, AS-06, IA-03; ADR-0031).

The language model may only *propose* calls to these functions. The API validates each call
against its strict model (unknown names, unknown fields and wrong types are refused) and shows
the valid ones to the user, who confirms them in the matching form. Nothing is applied without
that confirmation.

Every function names its **form route**: the API route the user's form calls to do the same
thing without AI. A test checks that each one exists, so that no action is possible only
through the assistant (degraded mode, AS-06).

Values the assistant gives for measurements are an AI estimate: the server marks them
``estimated`` whatever the model claims, and they stay flagged on the plan until the user
replaces them (DM-02, IA-03).

Example:
    >>> from tlo_api.ai.ports import FunctionCall
    >>> action = validate_call(FunctionCall("remove_item", {"line_id": "L1"}))
    >>> (action.function, action.form_route)
    ('remove_item', 'PUT /v1/load-lists/{list_id}')
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Final, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from tlo_domain.article import DataSource
from tlo_domain.base import Label, PositiveCm, PositiveKg
from tlo_domain.data_quality import DraftLine
from tlo_domain.load_list import Identifier, PositionWish, Priority, Quantity

from tlo_api.ai.ports import FunctionCall

__all__ = [
    "FUNCTIONS",
    "MAX_CALLS",
    "AddItems",
    "ExplainUnplaced",
    "Function",
    "ItemChanges",
    "ProposedAction",
    "RejectedCall",
    "RemoveItem",
    "SetConstraint",
    "SetVehicle",
    "UpdateItem",
    "WhatFits",
    "tool_definitions",
    "validate_call",
]


def _given(model: BaseModel) -> set[str]:
    """The fields given with a value (an explicit ``null`` is not a value)."""
    return {f for f in model.model_fields_set if getattr(model, f) is not None}


class _Arguments(BaseModel):
    """Arguments of one function: closed, so that an unknown field is refused."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class AddItems(_Arguments):
    """Add lines to the load list being prepared (AS-01, LI-03)."""

    items: Annotated[tuple[DraftLine, ...], Field(min_length=1, max_length=50)]


class ItemChanges(_Arguments):
    """The fields of a line to change; at least one."""

    designation: Label | None = None
    quantity: Quantity | None = None
    length_cm: PositiveCm | None = None
    width_cm: PositiveCm | None = None
    height_cm: PositiveCm | None = None
    gross_mass_kg: PositiveKg | None = None
    stop_id: Identifier | None = None

    @model_validator(mode="after")
    def _something(self) -> ItemChanges:
        if not _given(self):
            raise ValueError("name at least one field to change")
        return self


class UpdateItem(_Arguments):
    """Change one line of the load list."""

    line_id: Identifier
    changes: ItemChanges


class RemoveItem(_Arguments):
    """Remove one line of the load list."""

    line_id: Identifier


class SetVehicle(_Arguments):
    """Choose the fleet vehicle to plan with."""

    vehicle_id: uuid.UUID


class SetConstraint(_Arguments):
    """Set one constraint on a line: a position wish, a priority or a handling rule (SA-06, SA-07).

    Exactly one of the fields is given. The handling rules can only be *set*: removing "nothing
    on top" or "this side up" relaxes a hard constraint, which only a person does, in the form
    (conservative choice against prompt injection, threat T22).
    """

    line_id: Identifier
    position_wish: PositionWish | None = None
    priority: Priority | None = None
    nothing_on_top: Literal[True] | None = None
    this_side_up: Literal[True] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> SetConstraint:
        if len(_given(self) - {"line_id"}) != 1:
            raise ValueError("give exactly one constraint")
        return self


class ExplainUnplaced(_Arguments):
    """Explain why units of a plan are not loaded (AS-04); one unit or all."""

    plan_id: uuid.UUID
    unit_id: Annotated[str, Field(min_length=3, max_length=300)] | None = None


class WhatFits(_Arguments):
    """Tell which of these items still fit into a plan (RP-02)."""

    plan_id: uuid.UUID
    items: Annotated[tuple[DraftLine, ...], Field(min_length=1, max_length=20)]


@dataclass(frozen=True)
class Function:
    """One function the assistant may propose.

    Attributes:
        name: Name given to the model.
        description: What it does, for the model and the user.
        arguments: The strict model of its arguments.
        form_route: The route of the form that does the same without AI (AS-06).
        requirements: Requirement IDs it serves.
    """

    name: str
    description: str
    arguments: type[_Arguments]
    form_route: str
    requirements: tuple[str, ...]


_LIST_FORM: Final = "PUT /v1/load-lists/{list_id}"

#: Every function of the assistant, by name (P2.04 names: add_items, update_item, set_vehicle,
#: set_constraint, explain_unplaced, what_fits; remove_item completes the list editing).
FUNCTIONS: Final[Mapping[str, Function]] = {f.name: f for f in (
    Function("add_items", "Add items to the load list being prepared.", AddItems,
             "POST /v1/load-lists/complete", ("AS-01", "LI-03")),
    Function("update_item", "Change the quantity, size, weight or stop of one item.",
             UpdateItem, _LIST_FORM, ("AS-01",)),
    Function("remove_item", "Remove one item from the load list.", RemoveItem, _LIST_FORM,
             ("AS-01",)),
    Function("set_vehicle", "Choose the vehicle to plan with.", SetVehicle, "POST /v1/plans",
             ("SA-03",)),
    Function("set_constraint",
             "Set a position wish, a priority, 'nothing on top' or 'this side up' on an item.",
             SetConstraint, _LIST_FORM, ("AS-01", "SA-06", "SA-07")),
    Function("explain_unplaced", "Explain why items of a plan are not loaded.",
             ExplainUnplaced, "GET /v1/plans/{plan_id}", ("AS-04",)),
    Function("what_fits", "Tell which items still fit into a plan.", WhatFits,
             "POST /v1/plans/{plan_id}/what-fits", ("RP-02",)),
)}  # fmt: skip


class ProposedAction(BaseModel):
    """A validated call, shown to the user for confirmation; never applied by the API (AS-02)."""

    function: str
    arguments: dict[str, Any]
    form_route: str
    requires_confirmation: bool = True
    ai_estimated: tuple[str, ...] = Field(
        default=(), description="Fields whose values are an AI estimate (IA-03)"
    )


class RejectedCall(BaseModel):
    """A call refused by the schema; the user sees that a proposal was dropped and why."""

    function: Annotated[str, Field(max_length=100)]
    reason: Annotated[str, Field(max_length=500)]


_MEASURES: Final = (("length_cm", "width_cm", "height_cm"), ("gross_mass_kg",))
#: Fields of a draft line that change safety rules (stacking, compatibility): shown as AI values.
_RULE_FIELDS: Final = ("fragility", "categories")
_NAME: Final = re.compile(r"^[a-z_]{1,40}$")
#: Every field name of the schema: any other name in an error path was chosen by the model.
_KNOWN: Final = frozenset(
    {name for f in FUNCTIONS.values() for name in f.arguments.model_fields}
    | set(ItemChanges.model_fields)
    | set(DraftLine.model_fields)
)
#: Most calls of one reply that are checked; the others are reported as dropped.
MAX_CALLS: Final = 20


def _estimated(item: DraftLine) -> tuple[DraftLine, list[str]]:
    """The line as an AI estimate: both sources ``estimated``, its AI values named (IA-03).

    Whatever source the model claims, values from an AI are estimates until a person confirms
    them (DM-02). Fragility and contents categories change the stacking and compatibility
    rules, so they are named too.
    """
    flagged = [f"{item.id}.{f}" for fields in _MEASURES for f in fields
               if getattr(item, f) is not None]  # fmt: skip
    flagged += [f"{item.id}.{f}" for f in _RULE_FIELDS if getattr(item, f)]
    line = item.model_copy(update={"dimensions_source": DataSource.ESTIMATED,
                                   "mass_source": DataSource.ESTIMATED})  # fmt: skip
    return line, flagged


def _path(location: tuple[int | str, ...]) -> str:
    """An error path with every name the model chose replaced (no input echoed, T22)."""
    parts = [str(p) if isinstance(p, int) or p in _KNOWN else "<unknown field>"
             for p in location]  # fmt: skip
    return ".".join(parts) or "arguments"


def validate_call(call: FunctionCall) -> ProposedAction | RejectedCall:
    """Check one proposed call against the schema (AS-02).

    Numbers, texts and flags of the domain types are strict (``"3"`` is not a quantity); a
    malformed call from an adapter is refused like any other.

    Args:
        call: The call as the model gave it.

    Returns:
        The action to confirm, with its AI values named, or the refusal with its reason. No
        text chosen by the model comes back: an unknown function is ``<invalid>`` unless its
        name is plain, unknown field names are replaced.
    """
    given: object = call.name  # an adapter may break the type: checked, not trusted
    name = given if isinstance(given, str) and _NAME.match(given) else "<invalid>"
    function = FUNCTIONS.get(name)
    if function is None:
        return RejectedCall(function=name, reason="unknown function")
    try:
        # The domain types are strict (numbers, texts, flags): no conversion of "3" or "yes".
        arguments = function.arguments.model_validate(dict(call.arguments))
    except ValidationError as error:
        reasons = "; ".join(f"{_path(tuple(e['loc']))}: {e['type']}"
                            for e in error.errors(include_input=False)[:5])  # fmt: skip
        return RejectedCall(function=name, reason=reasons[:500])
    except (TypeError, ValueError):
        return RejectedCall(function=name, reason="arguments are not a JSON object")
    flagged: list[str] = []
    if isinstance(arguments, AddItems | WhatFits):
        items = [_estimated(item) for item in arguments.items]
        arguments = arguments.model_copy(update={"items": tuple(i for i, _ in items)})
        flagged = [f for _, fields in items for f in fields]
    elif isinstance(arguments, UpdateItem):
        given = _given(arguments.changes)
        flagged = [f"changes.{f}" for fields in _MEASURES for f in fields if f in given]
    return ProposedAction(function=function.name, arguments=arguments.model_dump(mode="json"),
                          form_route=function.form_route, ai_estimated=tuple(flagged))  # fmt: skip


def tool_definitions() -> list[dict[str, Any]]:
    """The functions as provider-neutral tool definitions: name, description, JSON schema.

    An adapter (P2.04) converts them to its provider's format. Sorted by name, so that the
    list is the same on every run.
    """
    return [{"name": f.name, "description": f.description,
             "parameters": f.arguments.model_json_schema()}
            for f in sorted(FUNCTIONS.values(), key=lambda f: f.name)]  # fmt: skip
