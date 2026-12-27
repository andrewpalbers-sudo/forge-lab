"""Load documents, questions and labels; any bad input raises InputError (CLI exit 2)."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path

LABELS = ("yes", "no")
LABEL_COLUMNS = ("doc", "question_id", "label")


class InputError(ValueError):
    pass


@dataclass(frozen=True)
class Question:
    id: str
    text: str


def load_docs(folder: Path) -> dict[str, str]:
    """Every `*.txt` file in `folder`, keyed by file stem, sorted by name."""
    if not folder.is_dir():
        raise InputError(f"docs folder not found: {folder}")
    docs: dict[str, str] = {}
    for path in sorted(folder.glob("*.txt")):
        try:
            docs[path.stem] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise InputError(f"cannot read document {path}: {exc}") from exc
    if not docs:
        raise InputError(f"no .txt documents in {folder}")
    return docs


def _read_text(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"cannot read {what} {path}: {exc}") from exc


def load_questions(path: Path) -> list[Question]:
    """A JSON list of {"id": str, "text": str}; ids must be unique and non-empty."""
    try:
        data = json.loads(_read_text(path, "questions file"))
    except json.JSONDecodeError as exc:
        raise InputError(f"questions file is not JSON: {exc}") from exc
    if not isinstance(data, list) or not data:
        raise InputError("questions file must be a non-empty JSON list")
    questions: list[Question] = []
    seen: set[str] = set()
    for item in data:
        if not isinstance(item, dict) or set(item) != {"id", "text"}:
            raise InputError(f"each question needs exactly 'id' and 'text': {item!r}")
        qid, text = item["id"], item["text"]
        if not isinstance(qid, str) or not qid.strip() or not isinstance(text, str) or not text.strip():
            raise InputError(f"question id and text must be non-empty strings: {item!r}")
        if qid in seen:
            raise InputError(f"duplicate question id: {qid}")
        seen.add(qid)
        questions.append(Question(id=qid, text=text))
    return questions


def load_labels(path: Path, docs: dict[str, str], questions: list[Question]) -> dict[tuple[str, str], str]:
    """CSV with doc,question_id,label (yes or no); every name must exist, no pair twice."""
    try:
        rows = list(csv.DictReader(_read_text(path, "labels file").splitlines()))
    except csv.Error as exc:
        raise InputError(f"labels file is not valid CSV: {exc}") from exc
    if not rows:
        raise InputError("labels file has no rows")
    missing = [c for c in LABEL_COLUMNS if c not in rows[0]]
    if missing:
        raise InputError(f"labels file is missing column(s): {', '.join(missing)}")
    qids = {q.id for q in questions}
    labels: dict[tuple[str, str], str] = {}
    for n, row in enumerate(rows, start=2):
        doc, qid, label = (row[c] for c in LABEL_COLUMNS)
        if doc not in docs:
            raise InputError(f"line {n}: unknown document {doc!r}")
        if qid not in qids:
            raise InputError(f"line {n}: unknown question {qid!r}")
        if label not in LABELS:
            raise InputError(f"line {n}: label must be yes or no, got {label!r}")
        if (doc, qid) in labels:
            raise InputError(f"line {n}: duplicate label for {doc} {qid}")
        labels[(doc, qid)] = label
    return labels
