"""One ticket schema for every intake channel, plus the label vocabularies."""
from __future__ import annotations

from dataclasses import dataclass, field

CATEGORIES: tuple[str, ...] = (
    "plumbing",
    "electrical",
    "hvac",
    "appliance",
    "pest",
    "security",
    "structural",
    "safety",
    "other",
)
URGENCIES: tuple[str, ...] = ("emergency", "urgent", "routine")
CHANNELS: tuple[str, ...] = ("email", "sms", "form")


@dataclass(frozen=True)
class Ticket:
    """A maintenance request after normalization, whatever channel it came from."""

    id: str
    channel: str
    unit: str
    contact: str
    text: str


@dataclass(frozen=True)
class Classification:
    category: str
    urgency: str
    valid: bool = True


@dataclass(frozen=True)
class TriageResult:
    ticket_id: str
    category: str
    urgency: str
    model_urgency: str
    rule_hits: tuple[str, ...] = field(default_factory=tuple)
    needs_review: bool = False

    @property
    def escalated_by_rule(self) -> bool:
        return bool(self.rule_hits) and self.model_urgency != "emergency"
