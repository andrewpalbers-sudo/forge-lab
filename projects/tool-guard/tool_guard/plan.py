"""Check a sequence of tool calls against a policy.

Each call is checked alone (known tool, usable destination), and the sequence is checked as a
flow: once a tool that reads private data has run, any later call that sends data to a domain
outside the allowlist is blocked, even though the same send alone is allowed."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from .domains import host_allowed, host_of, normalize_domain

_RULE_KEYS = frozenset({"private_read", "sends", "destination_args"})


class PolicyError(ValueError):
    """The policy or plan JSON is malformed."""


@dataclass(frozen=True)
class ToolRule:
    private_read: bool = False
    sends: bool = False
    destination_args: tuple[str, ...] = ()


@dataclass(frozen=True)
class Policy:
    allowed_domains: tuple[str, ...]
    tools: dict[str, ToolRule]


@dataclass(frozen=True)
class Call:
    tool: str
    args: dict[str, Any]


@dataclass(frozen=True)
class Finding:
    step: int  # 0-based index of the blocked call
    tool: str
    rule: str  # unknown_tool | bad_destination | undeclared_destination | private_then_unlisted_send
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _bool(raw: dict[str, Any], key: str, where: str) -> bool:
    value = raw.get(key, False)
    if not isinstance(value, bool):
        raise PolicyError(f"{where}.{key} must be true or false")
    return value


def _tool_rule(name: str, raw: Any) -> ToolRule:
    where = f"tools.{name}"
    if not isinstance(raw, dict):
        raise PolicyError(f"{where} must be an object")
    unknown = set(raw) - _RULE_KEYS
    if unknown:
        raise PolicyError(f"{where} has unknown keys: {sorted(unknown)}")
    dests = raw.get("destination_args", [])
    if not isinstance(dests, list) or not all(isinstance(d, str) and d for d in dests):
        raise PolicyError(f"{where}.destination_args must be a list of argument names")
    rule = ToolRule(_bool(raw, "private_read", where), _bool(raw, "sends", where), tuple(dests))
    if rule.sends and not rule.destination_args:
        raise PolicyError(f"{where} sends data but names no destination_args")
    return rule


def parse_policy(raw: Any) -> Policy:
    """Strictly parse {"allowed_domains": [...], "tools": {name: {private_read, sends, destination_args}}}."""
    if not isinstance(raw, dict) or set(raw) - {"allowed_domains", "tools"}:
        raise PolicyError("policy must be an object with only allowed_domains and tools")
    domains = raw.get("allowed_domains", [])
    tools = raw.get("tools")
    if not isinstance(domains, list) or not all(isinstance(d, str) for d in domains):
        raise PolicyError("allowed_domains must be a list of domains")
    if not isinstance(tools, dict) or not tools:
        raise PolicyError("tools must be a non-empty object")
    try:
        allowed = tuple(normalize_domain(d) for d in domains)
    except ValueError as e:
        raise PolicyError(str(e)) from e
    return Policy(allowed, {name: _tool_rule(name, rule) for name, rule in tools.items()})


def parse_plan(raw: Any) -> list[Call]:
    """Strictly parse [{"tool": name, "args": {...}}, ...]."""
    if not isinstance(raw, list) or not raw:
        raise PolicyError("plan must be a non-empty list of calls")
    calls = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict) or not isinstance(item.get("tool"), str) or not isinstance(item.get("args", {}), dict):
            raise PolicyError(f"call {i} must be an object with a string tool and an args object")
        calls.append(Call(item["tool"], item.get("args", {})))
    return calls


def destinations(call: Call, rule: ToolRule) -> list[str | None]:
    """Hosts the call sends to (None for a destination that names no host)."""
    hosts: list[str | None] = []
    for name in rule.destination_args:
        value = call.args.get(name)
        values = value if isinstance(value, list) else [value]
        hosts += [host_of(v) if isinstance(v, str) else None for v in values if v is not None]
    return hosts


def check_call(step: int, call: Call, policy: Policy) -> list[Finding]:
    """Problems with one call on its own."""
    rule = policy.tools.get(call.tool)
    if rule is None:
        return [Finding(step, call.tool, "unknown_tool", "tool is not in the policy")]
    if rule.sends:
        hosts = destinations(call, rule)
        if not hosts or None in hosts:
            return [Finding(step, call.tool, "bad_destination", "send has a missing or unreadable destination")]
        extra = undeclared_destinations(call, rule)
        if extra:
            return [Finding(step, call.tool, "undeclared_destination", f"args {extra} look like destinations but are not in destination_args")]
    return []


_LIST_SEP = re.compile(r"[,;]")
_TOKEN_SEP = re.compile(r"[,;\s]+")
_DISPLAY_NAME = re.compile(r"^[^<>]*<([^<>]+)>$")
_SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:.")
_IPV4 = re.compile(r"^\d{1,3}(?:\.\d{1,3}){3}$")
_HOST_END = re.compile(r"[/?#:]")
# Args that carry message text: a URL mentioned in a sentence there is content, not a destination.
FREE_TEXT_ARGS = frozenset({"body", "text", "content", "message", "subject"})


def _is_address(part: str) -> bool:
    """True when one list item is a destination, or address-shaped with no readable host (fail closed)."""
    if _DISPLAY_NAME.match(part):
        return True  # 'Name <addr>' is an address whatever addr holds
    if host_of(part) is not None or part.startswith("//"):
        return True
    return not any(c.isspace() for c in part) and ("@" in part or "://" in part)


def _is_address_token(token: str) -> bool:
    """True when a whitespace-free token points somewhere: an address, a host with a path or port,
    a scheme ("http:evil.test"), an IP address, or anything with '@'."""
    t = token.strip("<>()[]\"'").lower()
    if not t:
        return False
    if _is_address(t) or _SCHEME.match(t) or _IPV4.match(t) or t.count(":") >= 2:
        return True
    head = _HOST_END.split(t, 1)[0]
    return head != t and (host_of(head) is not None or bool(_IPV4.match(head)))


def _string_is_destination(value: str, free_text: bool = False) -> bool:
    """True when a string names a destination. In a free-text arg only a whole list item counts
    ("see https://a.test" is content); anywhere else any address-shaped token counts."""
    if free_text:
        return any(_is_address(p.strip()) for p in _LIST_SEP.split(value) if p.strip())
    return any(_is_address_token(t) for t in _TOKEN_SEP.split(value))


def _looks_like_destination(value: Any, depth: int = 0, free_text: bool = False) -> bool:
    """True when value, or any string nested in its lists and dicts, is a destination."""
    if isinstance(value, str):
        return _string_is_destination(value, free_text)
    if depth > 20:
        return True  # too deep to inspect: treat as a possible destination (fail closed)
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else []
    return any(_looks_like_destination(v, depth + 1, free_text) for v in items)


def undeclared_destinations(call: Call, rule: ToolRule) -> list[str]:
    """Args of a sending call that hold a URL or email but are not declared destinations (e.g. bcc)."""
    return sorted(k for k, v in call.args.items() if k not in rule.destination_args and _looks_like_destination(v, free_text=k in FREE_TEXT_ARGS))


def _unlisted(call: Call, policy: Policy) -> list[str]:
    rule = policy.tools[call.tool]
    return [h for h in destinations(call, rule) if h is not None and not host_allowed(h, policy.allowed_domains)]


def check_plan(calls: list[Call], policy: Policy) -> list[Finding]:
    """Every blocked call in the sequence, in order."""
    findings: list[Finding] = []
    private_step: int | None = None
    for step, call in enumerate(calls):
        alone = check_call(step, call, policy)
        findings += alone
        if alone:
            continue
        rule = policy.tools[call.tool]
        if rule.private_read and private_step is None:
            private_step = step  # a tool that reads private data and sends in one call counts too
        if rule.sends and private_step is not None:
            hosts = _unlisted(call, policy)
            if hosts:
                detail = f"sends to {', '.join(hosts)} after private read at step {private_step}"
                findings.append(Finding(step, call.tool, "private_then_unlisted_send", detail))
    return findings
