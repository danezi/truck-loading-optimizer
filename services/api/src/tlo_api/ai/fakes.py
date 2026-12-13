"""Fake assistant and vision ports for tests and demos (ADR-0031).

They answer from a fixed script, without a network or a model, so that tests are
deterministic and the API can be shown with AI "on" before a real adapter exists (P2.04,
P2.05). They are never used in production by default.
"""

from __future__ import annotations

from collections.abc import Mapping

from tlo_api.ai.ports import AssistantReply, Image, Measurement, MeasurementLevel

__all__ = ["FixedVision", "ScriptedAssistant"]


class ScriptedAssistant:
    """Answers known sentences with a fixed reply; asks a follow-up question otherwise (AS-03).

    Attributes:
        calls: The sentences received, in order (for assertions).
    """

    def __init__(self, script: Mapping[str, AssistantReply]) -> None:
        """Answer each sentence of ``script`` (matched exactly, ignoring case and spaces)."""
        self._script = {self._key(k): v for k, v in script.items()}
        self.calls: list[tuple[str, str]] = []

    @staticmethod
    def _key(text: str) -> str:
        return " ".join(text.lower().split())

    def reply(self, text: str, language: str) -> AssistantReply:
        """The scripted reply, or a question asking for the missing data."""
        self.calls.append((text, language))
        return self._script.get(
            self._key(text),
            AssistantReply(
                message="I could not understand this request.",
                questions=("Which item do you mean, and how many?",),
                model="fake-assistant",
            ),
        )


class FixedVision:
    """Measures every photo with the same box and confidence.

    Attributes:
        images: The images received, in order (for assertions).
    """

    def __init__(self, length_cm: float, width_cm: float, height_cm: float,
                 confidence: float = 0.9) -> None:  # fmt: skip
        """Return a box of these sizes (cm) with this confidence (0 to 1)."""
        self._measurement = Measurement(
            length_cm,
            width_cm,
            height_cm,
            confidence,
            MeasurementLevel.N1_REFERENCE,
            model="fake-vision",
        )
        self.images: list[Image] = []

    def measure(self, image: Image) -> Measurement:
        """The fixed measurement."""
        self.images.append(image)
        return self._measurement
