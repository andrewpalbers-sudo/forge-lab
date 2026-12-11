"""A small JSON-schema subset validator (no dependency), enough for tool argument schemas.

Supported keywords: type (a name or a list of names: object, string, integer, number,
boolean, array, null), properties, required, additionalProperties (false or a schema),
enum, minimum, maximum, minLength, maxLength, items. A boolean schema means accept all
(true) or nothing (false). Unknown keywords, and keywords with malformed values, are
ignored rather than crashing.
"""
from __future__ import annotations

from typing import Any

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "boolean": (bool,),
    "null": (type(None),),
}


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _type_ok(value: Any, expected: str) -> bool:
    if expected == "integer":
        return _is_number(value) and (isinstance(value, int) or float(value).is_integer())
    if expected == "number":
        return _is_number(value)
    return isinstance(value, _TYPES.get(expected, (object,)))


def _same(a: Any, b: Any) -> bool:
    """JSON equality: true is not 1, and 1 equals 1.0."""
    return a == b and isinstance(a, bool) == isinstance(b, bool)


def _check_type(value: Any, expected: Any, path: str) -> list[str]:
    names = [expected] if isinstance(expected, str) else expected if isinstance(expected, list) else []
    names = [n for n in names if isinstance(n, str)]
    if names and not any(_type_ok(value, n) for n in names):
        return [f"{path}: expected {'/'.join(names)}, got {type(value).__name__}"]
    return []


def _check_object(value: dict[str, Any], schema: dict[str, Any], path: str) -> list[str]:
    required = schema.get("required")
    errors = [f"{path}: missing required '{k}'" for k in (required if isinstance(required, list) else [])
              if isinstance(k, str) and k not in value]
    props = schema.get("properties")
    props = props if isinstance(props, dict) else {}
    extra = schema.get("additionalProperties", True)
    for key, sub in value.items():
        if key in props:
            errors += validate(sub, props[key], f"{path}.{key}")
        elif extra is False:
            errors.append(f"{path}: unexpected '{key}'")
        elif isinstance(extra, dict):
            errors += validate(sub, extra, f"{path}.{key}")
    return errors


def _bound(schema: dict[str, Any], key: str) -> float | None:
    v = schema.get(key)
    return v if _is_number(v) else None


def _check_scalar(value: Any, schema: dict[str, Any], path: str) -> list[str]:
    errors = []
    enum = schema.get("enum")
    if isinstance(enum, list) and not any(_same(value, e) for e in enum):
        errors.append(f"{path}: {value!r} not in {enum}")
    if _is_number(value):
        low, high = _bound(schema, "minimum"), _bound(schema, "maximum")
        if low is not None and value < low:
            errors.append(f"{path}: {value} < minimum {low}")
        if high is not None and value > high:
            errors.append(f"{path}: {value} > maximum {high}")
    if isinstance(value, str):
        short, long_ = _bound(schema, "minLength"), _bound(schema, "maxLength")
        if short is not None and len(value) < short:
            errors.append(f"{path}: shorter than {short}")
        if long_ is not None and len(value) > long_:
            errors.append(f"{path}: longer than {long_}")
    return errors


def validate(value: Any, schema: Any, path: str = "$") -> list[str]:
    """Every way `value` breaks `schema`, as readable strings; [] means valid."""
    if schema is False:
        return [f"{path}: no value allowed"]
    if not isinstance(schema, dict):
        return []
    type_errors = _check_type(value, schema.get("type"), path)
    if type_errors:
        return type_errors
    errors = _check_scalar(value, schema, path)
    if isinstance(value, dict):
        errors += _check_object(value, schema, path)
    if isinstance(value, list) and isinstance(schema.get("items"), (dict, bool)):
        for i, item in enumerate(value):
            errors += validate(item, schema["items"], f"{path}[{i}]")
    return errors
