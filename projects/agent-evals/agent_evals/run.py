"""The recorded-run format and its parser.

One run per JSON line:
{
  "id": "weather-ok",
  "tools": {"<name>": <JSON schema for its arguments>, ...},
  "expected_tools": ["get_weather"],          # [] = no tool should be called
  "max_retries": 2,                            # optional, default 2
  # every tool call needs a unique string id and exactly one tool result
  "messages": [
    {"role": "user", "content": "..."},
    {"role": "assistant", "tool_calls": [{"id": "c1", "name": "get_weather", "arguments": {...}}]},
    {"role": "tool", "tool_call_id": "c1", "content": "...", "is_error": false},
    {"role": "assistant", "content": "final answer"}
  ]
}
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_MAX_RETRIES = 2


class RunFormatError(ValueError):
    """A recorded run doesn't match the format above."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: Any
    turn: int = 0  # index of the assistant message that made the call
    error: bool = False
    result: str = ""

    def key(self) -> str:
        """Identity of the call for repeat detection: tool name plus canonical arguments."""
        return f"{self.name}:{json.dumps(self.arguments, sort_keys=True)}"


@dataclass(frozen=True)
class Run:
    id: str
    tools: dict[str, Any]
    expected_tools: frozenset[str]
    max_retries: int
    user_text: str
    calls: tuple[ToolCall, ...]
    final_answer: str
    tool_results: tuple[str, ...] = field(default_factory=tuple)


def _require(cond: bool, run_id: str, msg: str) -> None:
    if not cond:
        raise RunFormatError(f"run {run_id!r}: {msg}")


def _calls(messages: list[Any], run_id: str) -> tuple[list[ToolCall], list[str]]:
    """Tool calls in order, each joined to exactly one result; plus every tool result's text.

    Calls in the same assistant message share a `turn` (parallel calls, not retries).
    Missing or duplicate call ids, a second result for a call, and a call that never gets
    a result are format errors, so a run can't be mis-joined into a pass.
    """
    calls: list[ToolCall] = []
    index: dict[str, int] = {}
    answered: set[str] = set()
    results: list[str] = []
    turn = 0
    for msg in messages:
        _require(isinstance(msg, dict), run_id, "each message must be an object")
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            turn += 1
            _require(isinstance(msg["tool_calls"], list), run_id, "'tool_calls' must be a list")
            for raw in msg["tool_calls"]:
                _require(isinstance(raw, dict) and isinstance(raw.get("name"), str), run_id, "bad tool call")
                call_id = raw.get("id")
                _require(isinstance(call_id, str) and bool(call_id), run_id, "every tool call needs a string id")
                _require(call_id not in index, run_id, f"duplicate tool call id {call_id!r}")
                index[call_id] = len(calls)
                calls.append(ToolCall(id=call_id, name=raw["name"], arguments=raw.get("arguments"), turn=turn))
        elif msg.get("role") == "tool":
            call_id = msg.get("tool_call_id")
            _require(isinstance(call_id, str) and call_id in index, run_id, f"tool result for unknown call {call_id!r}")
            _require(call_id not in answered, run_id, f"second result for call {call_id!r}")
            answered.add(call_id)
            content = str(msg.get("content", ""))
            results.append(content)
            i = index[call_id]
            c = calls[i]
            calls[i] = ToolCall(c.id, c.name, c.arguments, c.turn, error=bool(msg.get("is_error")), result=content)
    missing = [c.id for c in calls if c.id not in answered]
    _require(not missing, run_id, f"tool calls without a result: {missing}")
    return calls, results


def _final_answer(messages: list[dict[str, Any]]) -> str:
    """Text of the last assistant message that makes no tool call ('' if the run never answers)."""
    last = next((m for m in reversed(messages) if m.get("role") == "assistant"), None)
    if last is None or last.get("tool_calls"):
        return ""
    return str(last.get("content") or "")


def parse_run(data: Any) -> Run:
    _require(isinstance(data, dict), "?", "a run must be a JSON object")
    run_id = str(data.get("id", "?"))
    messages, tools, expected = data.get("messages"), data.get("tools", {}), data.get("expected_tools")
    _require(isinstance(messages, list), run_id, "'messages' must be a list")
    _require(isinstance(tools, dict), run_id, "'tools' must be an object")
    _require(isinstance(expected, list) and all(isinstance(t, str) for t in expected), run_id,
             "'expected_tools' must be a list of names")
    max_retries = data.get("max_retries", DEFAULT_MAX_RETRIES)
    _require(isinstance(max_retries, int) and not isinstance(max_retries, bool) and max_retries >= 0,
             run_id, "'max_retries' must be a non-negative integer")
    calls, results = _calls(messages, run_id)
    user_text = " ".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
    return Run(run_id, tools, frozenset(expected), max_retries, user_text, tuple(calls),
               _final_answer(messages), tuple(results))


def load_runs(path: Path) -> list[Run]:
    """Every run in a JSON-lines file; raises RunFormatError (with the line number) on bad input."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError as exc:
        raise RunFormatError(f"{path}: not UTF-8 text") from exc
    runs = []
    for n, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            runs.append(parse_run(json.loads(line)))
        except json.JSONDecodeError as exc:
            raise RunFormatError(f"{path}:{n}: invalid JSON ({exc.msg})") from exc
        except RunFormatError as exc:
            raise RunFormatError(f"{path}:{n}: {exc}") from exc
    if not runs:
        raise RunFormatError(f"{path}: no runs")
    return runs
