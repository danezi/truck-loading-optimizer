"""The assistant and vision ports: what the API asks of an AI, and nothing more (ADR-0031).

AI is an assistant, never the decision maker (CLAUDE.md 2.6). A port only *proposes* data:

- :class:`AssistantPort` turns a sentence into function calls (names and raw arguments). The API
  validates each call against the strict function schema (:mod:`tlo_api.ai.functions`) and
  shows the valid ones to the user for confirmation; it never applies them itself (AS-02).
- :class:`VisionPort` turns a photo into a measurement proposal with a confidence score
  (VI-01); a value from it stays ``estimated`` until the user confirms it (DM-02, IA-03).

The product works without either (AS-06): :class:`Disabled` stands in for both when AI is off,
and every action they propose is also a form route (:data:`tlo_api.ai.functions.FUNCTIONS`).

A port receives only what it needs (threat T14): the user's sentence and language, or the
image. No tenant, user, site or stored record goes to it.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Final, Protocol

__all__ = [
    "AI_NOTICE",
    "AiGuard",
    "AiUnavailableError",
    "AssistantPort",
    "AssistantReply",
    "Disabled",
    "FunctionCall",
    "Image",
    "Measurement",
    "MeasurementLevel",
    "VisionPort",
]

#: Shown with every AI answer (IA-03, EU AI Act art. 50): users know they deal with an AI.
AI_NOTICE: Final = (
    "Proposed by an AI assistant. Check every value before you confirm it; "
    "the load plan is always computed and checked by the engine and the validator."
)


class AiUnavailableError(Exception):
    """The AI cannot answer: switched off, busy, failing or too slow. Forms still work (AS-06).

    Attributes:
        kind: ``disabled``, ``busy``, ``timeout`` or ``failed``: what may be logged (the message
            of an adapter's error may hold user text and is never logged, threat T13).
    """

    def __init__(self, message: str, kind: str = "failed") -> None:
        """Describe why the AI cannot answer."""
        super().__init__(message)
        self.kind = kind


@dataclass(frozen=True)
class FunctionCall:
    """One function call proposed by the assistant, not yet validated.

    Attributes:
        name: The function name, as the model gave it (checked against the schema).
        arguments: The raw arguments (validated by the API, never trusted).
    """

    name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True)
class AssistantReply:
    """The assistant's answer to one sentence (AS-01 to AS-03).

    Attributes:
        message: Text for the user.
        calls: Proposed function calls, in order.
        questions: Follow-up questions when data is missing (AS-03).
        model: Name of the model that answered (shown for transparency, IA-03).
    """

    message: str
    calls: tuple[FunctionCall, ...] = ()
    questions: tuple[str, ...] = ()
    model: str = "unknown"


class AssistantPort(Protocol):
    """A language model that translates a request into function calls (AS-01, AS-02)."""

    def reply(self, text: str, language: str) -> AssistantReply:
        """Answer one sentence of the user.

        Args:
            text: The user's sentence (at most a few thousand characters).
            language: The user's language (BCP 47, e.g. ``de``).

        Returns:
            The proposed calls and questions.

        Raises:
            AiUnavailableError: If the model cannot answer.
        """
        ...


@dataclass(frozen=True)
class Image:
    """A photo to measure.

    Attributes:
        media_type: ``image/jpeg`` or ``image/png``.
        data: The encoded image.
    """

    media_type: str
    data: bytes = field(repr=False)


class MeasurementLevel(StrEnum):
    """The measuring method (spec 7.1): reference marker, LiDAR or fixed depth camera."""

    N1_REFERENCE = "n1_reference"
    N2_LIDAR = "n2_lidar"
    N3_DEPTH_STATION = "n3_depth_station"


@dataclass(frozen=True)
class Measurement:
    """A proposed bounding box of one item (VI-01), in cm.

    Attributes:
        length_cm: Longest horizontal side (cm).
        width_cm: Other horizontal side (cm).
        height_cm: Height (cm).
        confidence: 0 to 1; below the review threshold the user must check it (VI-01).
        level: How it was measured.
        model: Name of the model that measured (IA-03).
    """

    length_cm: float
    width_cm: float
    height_cm: float
    confidence: float
    level: MeasurementLevel
    model: str = "unknown"


class VisionPort(Protocol):
    """A vision model that measures an item on a photo (VI-01)."""

    def measure(self, image: Image) -> Measurement:
        """Measure the item on the photo.

        Raises:
            AiUnavailableError: If the model cannot answer or finds no item.
        """
        ...


class Disabled:
    """Both ports when AI is switched off: every call says so (degraded mode, AS-06)."""

    def reply(self, text: str, language: str) -> AssistantReply:
        """Refuse: the assistant is off."""
        raise AiUnavailableError("the assistant is switched off", "disabled")

    def measure(self, image: Image) -> Measurement:
        """Refuse: photo measurement is off."""
        raise AiUnavailableError("photo measurement is switched off", "disabled")


class AiGuard:
    """At most ``slots`` AI calls at once, on threads of their own (threats T17, T19).

    A slot is held by the worker thread until the provider returns, even after the request gave
    up waiting: a hung provider fills the slots, and further calls are refused at once with
    ``busy`` instead of queueing. The calls run on their own thread limiter, never on the pool
    the form routes use, so AI trouble cannot slow the forms (AS-06).
    """

    def __init__(self, slots: int) -> None:
        """Allow ``slots`` calls at once (1 to 64)."""
        self._slots = threading.BoundedSemaphore(slots)
        # As many threads as slots: a call never waits for a thread, and never uses the
        # shared pool of the synchronous routes.
        self._pool = ThreadPoolExecutor(max_workers=slots, thread_name_prefix="tlo-ai")

    def shutdown(self) -> None:
        """Stop the threads once their calls return (at application shutdown)."""
        self._pool.shutdown(wait=False, cancel_futures=True)

    async def call[T](self, call: Callable[[], T], timeout_s: float) -> T:
        """Run a port call off the event loop, with a time limit.

        The result of a call that took longer than ``timeout_s`` is dropped; its thread ends
        when the provider returns (an adapter must set its own network timeouts).

        Raises:
            AiUnavailableError: If all slots are taken, or the port refuses, fails or takes
                longer than ``timeout_s``.
        """
        if not self._slots.acquire(blocking=False):
            raise AiUnavailableError("the AI service is busy", "busy")

        def held() -> T:
            try:
                return call()
            finally:
                self._slots.release()

        try:
            try:
                submitted = self._pool.submit(held)
            except RuntimeError:  # the application is shutting down
                self._slots.release()
                raise AiUnavailableError("the AI service is stopping", "disabled") from None
            future = asyncio.wrap_future(submitted)
            return await asyncio.wait_for(future, timeout=timeout_s)
        except TimeoutError:
            raise AiUnavailableError("the AI service took too long", "timeout") from None
        except AiUnavailableError:
            raise
        except Exception as error:
            # An adapter bug or a provider error: the user gets the degraded answer; only the
            # kind is logged, never the content.
            raise AiUnavailableError(f"the AI service failed ({type(error).__name__})",
                                     "failed") from error  # fmt: skip
