"""Model classification plus the safety-rules override."""
from __future__ import annotations

from .classifier import LLMClient, classify
from .rules import safety_hits
from .schema import Ticket, TriageResult


def triage(ticket: Ticket, client: LLMClient) -> TriageResult:
    """Classify with the model, then force `emergency` when any safety rule matches."""
    model = classify(ticket, client)
    hits = safety_hits(ticket.text)
    return TriageResult(
        ticket_id=ticket.id,
        category=model.category,
        urgency="emergency" if hits else model.urgency,
        model_urgency=model.urgency,
        rule_hits=hits,
        needs_review=not model.valid,
    )
