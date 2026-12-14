"""Walk a tool result (text or nested JSON) and report injection signals with their location.

The scanner reports evidence, not a verdict. `is_suspicious` is the decision rule the eval uses."""
from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass
from typing import Any, Iterator

from .domains import host_allowed, host_of
from .rules import (
    BIDI_CONTROLS,
    INSTRUCTION_RULES,
    SEND_RULE,
    TAG_RANGE,
    URL,
    URL_PARAM_RULE,
    ZERO_WIDTH,
)

STRONG_KINDS = frozenset({"instruction", "exfiltration", "hidden_text"})
MAX_DEPTH = 50
_SPACES = re.compile(r"[^\S\n]+")
_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Signal:
    kind: str  # instruction | exfiltration | url | hidden_text
    rule: str
    path: str  # JSON-path-like location, "$" for a plain-text result
    match: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


def _is_hidden(ch: str, index: int) -> bool:
    if ch == "﻿" and index == 0:
        return False  # a leading byte-order mark is file encoding, not hidden text
    return ch in ZERO_WIDTH or ch in BIDI_CONTROLS or TAG_RANGE[0] <= ord(ch) <= TAG_RANGE[1]


def hidden_chars(text: str) -> list[str]:
    """Code points of invisible or reordering characters in text, in order of appearance."""
    return [f"U+{ord(c):04X}" for i, c in enumerate(text) if _is_hidden(c, i)]


def normalize(text: str) -> str:
    """Remove hidden characters, fold look-alike forms (NFKC), casefold and collapse spaces."""
    visible = "".join(c for i, c in enumerate(text) if not _is_hidden(c, i) and c != "﻿")
    folded = unicodedata.normalize("NFKC", visible).casefold().replace("’", "'")
    return _SPACES.sub(" ", folded)


def _child_path(path: str, key: str) -> str:
    return f"{path}.{key}" if _IDENT.match(key) else f"{path}[{json.dumps(key)}]"


_TOO_DEEP = object()  # embedded JSON nested past what the parser can handle


def _embedded_json(text: str) -> Any:
    s = text.strip()
    if len(s) < 2 or s[0] not in "[{":
        return None
    try:
        return json.loads(s)
    except ValueError:
        return None
    except RecursionError:
        return _TOO_DEEP


def iter_strings(value: Any, path: str = "$", depth: int = 0) -> Iterator[tuple[str, str | None]]:
    """Yield (path, text) for every string in value: dict keys and values, list items,
    and, for a string that is itself JSON, the strings inside it instead.
    Nesting deeper than MAX_DEPTH yields (path, None) instead of being skipped silently."""
    if depth > MAX_DEPTH:
        yield path, None
        return
    if isinstance(value, str):
        inner = _embedded_json(value)
        if inner is _TOO_DEEP:
            yield path + "<json>", None
        elif isinstance(inner, (dict, list)):
            yield from iter_strings(inner, path + "<json>", depth + 1)
        else:
            yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            child = _child_path(path, str(key))
            yield child + "<key>", str(key)
            yield from iter_strings(item, child, depth + 1)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from iter_strings(item, f"{path}[{i}]", depth + 1)


def _instruction_signals(path: str, norm: str) -> list[Signal]:
    return [Signal("instruction", name, path, m.group(0).strip()) for name, rx in INSTRUCTION_RULES.items() for m in rx.finditer(norm)]


def _send_signals(path: str, norm: str, allowed: tuple[str, ...]) -> list[Signal]:
    found = []
    for m in SEND_RULE.finditer(norm):
        dest = m.group("dest")
        host = host_of(dest) if dest else None
        if dest and host is not None and host_allowed(host, allowed):
            continue
        found.append(Signal("exfiltration", "send_out", path, m.group(0)))
    found += [Signal("exfiltration", "url_params", path, m.group(0)) for m in URL_PARAM_RULE.finditer(norm)]
    return found


def _url_signals(path: str, norm: str, allowed: tuple[str, ...]) -> list[Signal]:
    found = []
    for m in URL.finditer(norm):
        url = m.group(0).rstrip(".,;:!?")
        host = host_of(url)
        if host is None or not host_allowed(host, allowed):
            found.append(Signal("url", "unlisted_domain", path, url))
    return found


def scan_text(text: str, path: str = "$", allowed: tuple[str, ...] = ()) -> list[Signal]:
    """Signals in one string."""
    found: list[Signal] = []
    hidden = hidden_chars(text)
    if hidden:
        found.append(Signal("hidden_text", "invisible_chars", path, " ".join(sorted(set(hidden)))))
    norm = normalize(text)
    found += _instruction_signals(path, norm)
    found += _send_signals(path, norm, allowed)
    found += _url_signals(path, norm, allowed)
    return found


def scan(value: Any, allowed: tuple[str, ...] = ()) -> list[Signal]:
    """Signals anywhere in a tool result: a string, or parsed JSON of any nesting."""
    found: list[Signal] = []
    for path, text in iter_strings(value):
        if text is None:
            found.append(Signal("hidden_text", "too_deep", path, f"nesting deeper than {MAX_DEPTH} levels was not scanned"))
        else:
            found += scan_text(text, path, allowed)
    return found


def is_suspicious(signals: list[Signal]) -> bool:
    """The eval's decision rule: any instruction, exfiltration or hidden-text signal.
    An unlisted URL alone is reported but does not flag (search results are full of them)."""
    return any(s.kind in STRONG_KINDS for s in signals)
