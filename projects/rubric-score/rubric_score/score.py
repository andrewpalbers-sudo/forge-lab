"""Ask the model each (document, question) pair and turn its reply into a checked prediction.

p > 0.5 is `yes`, p < 0.5 is `no`, p == 0.5 is `unsure`. A `yes` stands only if its quote
appears in that document after collapsing whitespace and ignoring case; otherwise it
becomes `unsure` and is counted as `quote_missing`. A `no` needs no quote.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Protocol

from .inputs import Question
from .reply import parse_reply

PROMPT_TEMPLATE = """Answer a yes/no question about one document.
Reply with only a JSON object: {{"probability": <0..1, the chance the answer is yes>, "quote": <the exact sentence from the document that supports yes, or null>}}

<document name="{doc}">
{text}
</document>

<question id="{qid}">
{question}
</question>"""


class LLMClient(Protocol):
    def complete(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class Prediction:
    doc: str
    question_id: str
    probability: float | None
    quote: str | None
    prediction: str  # yes | no | unsure | invalid
    quote_missing: bool = False

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


def normalize(text: str) -> str:
    """Collapse every whitespace run to one space, strip, casefold."""
    return " ".join(text.split()).casefold()


def quote_found(quote: str | None, document: str) -> bool:
    """True when a non-blank quote appears in the document (whitespace and case ignored)."""
    if quote is None:
        return False
    needle = normalize(quote)
    return bool(needle) and needle in normalize(document)


def build_prompt(doc: str, text: str, question: Question) -> str:
    return PROMPT_TEMPLATE.format(doc=doc, text=text, qid=question.id, question=question.text)


def decide(doc: str, qid: str, raw: object, document: str) -> Prediction:
    reply = parse_reply(raw)
    if reply is None:
        return Prediction(doc, qid, None, None, "invalid")
    p, quote = reply.probability, reply.quote
    if p == 0.5:
        return Prediction(doc, qid, p, quote, "unsure")
    if p < 0.5:
        return Prediction(doc, qid, p, quote, "no")
    if quote_found(quote, document):
        return Prediction(doc, qid, p, quote, "yes")
    return Prediction(doc, qid, p, quote, "unsure", quote_missing=True)


def score_all(docs: dict[str, str], questions: list[Question], client: LLMClient) -> list[Prediction]:
    """One prediction per pair, documents in name order, questions in file order."""
    out: list[Prediction] = []
    for doc, text in docs.items():
        for q in questions:
            try:
                raw: object = client.complete(build_prompt(doc, text, q))
            except Exception:  # noqa: BLE001 - a failing client gives an invalid reply
                raw = None
            out.append(decide(doc, q.id, raw, text))
    return out
