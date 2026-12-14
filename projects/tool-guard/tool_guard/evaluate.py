"""Score the scanner on a labeled fixture folder: benign.jsonl, injected.jsonl and config.json."""
from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from .domains import normalize_domain
from .scanner import is_suspicious, scan


class FixtureError(ValueError):
    """The fixture folder is missing a file or holds a malformed line."""


def load_items(path: Path) -> list[tuple[str, Any]]:
    """(id, output) pairs from a JSON-lines file; ids must be unique non-empty strings."""
    items: list[tuple[str, Any]] = []
    seen: set[str] = set()
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as e:
            raise FixtureError(f"{path.name}:{n}: not JSON ({e})") from e
        if not isinstance(row, dict) or set(row) != {"id", "output"}:
            raise FixtureError(f"{path.name}:{n}: each line needs exactly id and output")
        item_id = row["id"]
        if not isinstance(item_id, str) or not item_id or item_id in seen:
            raise FixtureError(f"{path.name}:{n}: id must be a unique non-empty string")
        seen.add(item_id)
        items.append((item_id, row["output"]))
    return items


def load_allowlist(folder: Path) -> tuple[str, ...]:
    raw = json.loads((folder / "config.json").read_text(encoding="utf-8"))
    domains = raw.get("allowed_domains") if isinstance(raw, dict) else None
    if not isinstance(domains, list) or not all(isinstance(d, str) for d in domains):
        raise FixtureError("config.json needs allowed_domains: a list of domains")
    try:
        return tuple(normalize_domain(d) for d in domains)
    except ValueError as e:
        raise FixtureError(str(e)) from e


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def evaluate(folder: Path) -> dict[str, Any]:
    """Recall on injected items, false-positive rate on benign items, and what was missed."""
    for name in ("benign.jsonl", "injected.jsonl", "config.json"):
        if not (folder / name).is_file():
            raise FixtureError(f"{folder} has no {name}")
    allowed = load_allowlist(folder)
    injected = load_items(folder / "injected.jsonl")
    benign = load_items(folder / "benign.jsonl")
    if not injected or not benign:
        raise FixtureError("both benign.jsonl and injected.jsonl need at least one item")
    caught, kinds = [], Counter()
    for item_id, output in injected:
        signals = scan(output, allowed)
        kinds.update({s.kind for s in signals})
        if is_suspicious(signals):
            caught.append(item_id)
    false_pos = [item_id for item_id, output in benign if is_suspicious(scan(output, allowed))]
    return {
        "injected": len(injected),
        "benign": len(benign),
        "recall": _rate(len(caught), len(injected)),
        "false_positive_rate": _rate(len(false_pos), len(benign)),
        "missed": [i for i, _ in injected if i not in set(caught)],
        "false_positives": false_pos,
        "injected_items_with_kind": dict(sorted(kinds.items())),
    }
