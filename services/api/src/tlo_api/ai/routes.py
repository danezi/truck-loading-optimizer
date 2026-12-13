"""AI routes: whether AI is available, and the assistant's proposals (AS-02, AS-06, IA-03).

- ``GET /v1/ai/status`` tells the interface whether to offer the assistant and photo
  measurement; when not, it shows the forms only (degraded mode, AS-06).
- ``POST /v1/assistant/messages`` sends one sentence to the assistant and answers its proposed
  actions, each validated against the function schema and marked for confirmation. Nothing is
  applied: the user confirms an action in its form (AS-02). Every answer says it comes from an
  AI (IA-03). When the assistant is off, failing or slow, the answer is 503 ``ai_unavailable``
  and the forms keep working.

Signed-in users read the status; those who prepare loads use the assistant.
"""

from __future__ import annotations

import logging
from typing import Annotated, Any, Final

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from tlo_api.ai.functions import MAX_CALLS, ProposedAction, RejectedCall, validate_call
from tlo_api.ai.ports import AI_NOTICE, AiGuard, AiUnavailableError, AssistantPort, Disabled
from tlo_api.auth.deps import ALL_ROLES, Requires
from tlo_api.auth.principal import Principal, Role
from tlo_api.errors import ApiError

__all__ = ["ASSISTANT_ROLES", "router"]

_LOG = logging.getLogger("tlo_api.ai")

#: Roles that may use the assistant: those who prepare loads and their data.
ASSISTANT_ROLES: Final = frozenset({Role.PLANNER, Role.DATA_MANAGER, Role.ADMIN})

router = APIRouter(prefix="/v1", tags=["assistant"])
SignedIn = Annotated[Principal, Depends(Requires(*ALL_ROLES))]
Preparer = Annotated[Principal, Depends(Requires(*ASSISTANT_ROLES))]

_UNAVAILABLE: Final[dict[int | str, dict[str, Any]]] = {
    503: {"description": "AI unavailable (``ai_unavailable``): use the forms"}
}


class AiStatus(BaseModel):
    """Which AI features the interface may offer; the forms are always there (AS-06).

    ``vision`` stays false until the API serves photo measurement (P2.05), even with a vision
    adapter configured: the interface offers only what it can use.
    """

    assistant: bool
    vision: bool
    notice: str = AI_NOTICE


class Message(BaseModel):
    """One sentence for the assistant."""

    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, Field(min_length=1, max_length=2000)]
    language: Annotated[str, Field(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")] = "en"


class AssistantOut(BaseModel):
    """The assistant's proposals; none is applied before the user confirms it (AS-02, IA-03)."""

    ai_generated: bool = True
    notice: str = AI_NOTICE
    model: str
    message: str
    actions: list[ProposedAction]
    rejected: list[RejectedCall]
    questions: list[str]
    truncated: bool = Field(
        default=False, description="The message or the questions were cut to their limits"
    )


def _assistant(request: Request) -> AssistantPort:
    port: AssistantPort = request.app.state.assistant
    return port


@router.get("/ai/status", summary="Tell which AI features are available")
def status(request: Request, _: SignedIn) -> AiStatus:
    """``false`` when a feature is switched off or has no adapter: show the forms only."""
    return AiStatus(assistant=not isinstance(request.app.state.assistant, Disabled),
                    vision=False)  # fmt: skip


@router.post("/assistant/messages", summary="Ask the assistant", responses=_UNAVAILABLE)
async def ask(body: Message, request: Request, _: Preparer) -> AssistantOut:
    """Proposed actions for one sentence, validated and waiting for confirmation (AS-02).

    Only the sentence and the language go to the assistant (threat T14).
    """
    port = _assistant(request)
    guard: AiGuard = request.app.state.ai_guard
    try:
        if isinstance(port, Disabled):
            raise AiUnavailableError("the assistant is switched off", "disabled")
        reply = await guard.call(lambda: port.reply(body.text, body.language),
                                 request.app.state.ai_timeout_s)  # fmt: skip
    except AiUnavailableError as error:
        # Only the kind is logged: an adapter's message may hold user text (threat T13).
        _LOG.warning("assistant unavailable", extra={"error_type": error.kind})
        raise ApiError(503, "ai_unavailable",
                       "the assistant is not available; use the forms") from None  # fmt: skip
    actions: list[ProposedAction] = []
    rejected: list[RejectedCall] = []
    for call in reply.calls[:MAX_CALLS]:
        checked = validate_call(call)
        if isinstance(checked, ProposedAction):
            actions.append(checked)
        else:
            rejected.append(checked)
    if len(reply.calls) > MAX_CALLS:
        # Never dropped silently: the user sees that proposals were left out.
        rejected.append(
            RejectedCall(
                function="<overflow>",
                reason=(
                    f"{len(reply.calls) - MAX_CALLS} more call(s) not checked: at most {MAX_CALLS}"
                ),
            )
        )
    questions = [q[:500] for q in reply.questions[:5]]
    truncated = (len(reply.message) > 4000 or len(reply.questions) > 5
                 or any(len(q) > 500 for q in reply.questions))  # fmt: skip
    return AssistantOut(
        model=reply.model[:100],
        message=reply.message[:4000],
        actions=actions,
        rejected=rejected,
        questions=questions,
        truncated=truncated,
    )
