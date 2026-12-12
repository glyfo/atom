"""A JSON Schema validator for the subset that the Core schemas use, with the standard library only.

A keyword outside the subset is reported by `unsupported_keywords` and is never accepted silently.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

SUPPORTED = frozenset({
    "$schema", "$id", "title", "description", "type", "required", "properties", "additionalProperties", "items", "enum", "const",
    "pattern", "minLength", "maxLength", "minItems", "maxItems", "uniqueItems", "minProperties", "minimum", "maximum",
    "oneOf", "anyOf", "allOf", "not", "propertyNames", "format",
})
SCHEMA_DIRECTORY = Path(__file__).parent / "schemas"


def load_schema(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIRECTORY / f"{name}.schema.json").read_text(encoding="utf-8"))


def validate(value: object, schema: dict[str, Any], location: str = "$") -> list[str]:
    """Return the problems of a value against a schema. An empty list means it conforms."""
    errors: list[str] = []
    _check(value, schema, location, errors)
    return errors


def unsupported_keywords(schema: object) -> set[str]:
    found: set[str] = set()
    if isinstance(schema, dict):
        for key, item in schema.items():
            if key == "properties" and isinstance(item, dict):
                for sub in item.values():
                    found |= unsupported_keywords(sub)
            elif key in ("items", "additionalProperties", "not", "propertyNames"):
                found |= unsupported_keywords(item)
            elif key in ("oneOf", "anyOf", "allOf") and isinstance(item, list):
                for sub in item:
                    found |= unsupported_keywords(sub)
            elif key not in SUPPORTED:
                found.add(key)
    return found


def _is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _type_matches(value: object, expected: str) -> bool:
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return _is_number(value)
    python_types = {"string": str, "boolean": bool, "array": list, "object": dict}
    if expected == "null":
        return value is None
    return isinstance(value, python_types[expected])


def _check(value: object, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    expected = schema.get("type")
    if isinstance(expected, str) and not _type_matches(value, expected):
        errors.append(f"{location}: expected {expected}")
        return
    if "const" in schema and (value != schema["const"] or type(value) is not type(schema["const"])):
        errors.append(f"{location}: must be {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{location}: unsupported value {value!r}")
    _check_combinators(value, schema, location, errors)
    if isinstance(value, str):
        _check_string(value, schema, location, errors)
    elif _is_number(value):
        _check_number(value, schema, location, errors)  # type: ignore[arg-type]
    elif isinstance(value, list):
        _check_array(value, schema, location, errors)
    elif isinstance(value, dict):
        _check_object(value, schema, location, errors)


def _check_combinators(value: object, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    def matches(branch: dict[str, Any]) -> bool:
        return not validate(value, branch, location)

    if isinstance(schema.get("oneOf"), list) and sum(matches(branch) for branch in schema["oneOf"]) != 1:
        errors.append(f"{location}: must match exactly one of the allowed forms")
    if isinstance(schema.get("anyOf"), list) and not any(matches(branch) for branch in schema["anyOf"]):
        errors.append(f"{location}: must match at least one of the allowed forms")
    if isinstance(schema.get("allOf"), list) and not all(matches(branch) for branch in schema["allOf"]):
        errors.append(f"{location}: must match every one of the required forms")
    if isinstance(schema.get("not"), dict) and matches(schema["not"]):
        errors.append(f"{location}: must not match the excluded form")


def _check_string(value: str, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    if len(value) < schema.get("minLength", 0):
        errors.append(f"{location}: must have at least {schema['minLength']} character(s)")
    if len(value) > schema.get("maxLength", len(value)):
        errors.append(f"{location}: must have at most {schema['maxLength']} characters")
    pattern = schema.get("pattern")
    if pattern and not re.search(pattern, value):
        errors.append(f"{location}: does not match the required pattern")


def _check_number(value: float, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    if value < schema.get("minimum", value):
        errors.append(f"{location}: must be at least {schema['minimum']}")
    if value > schema.get("maximum", value):
        errors.append(f"{location}: must be at most {schema['maximum']}")


def _check_array(value: list[object], schema: dict[str, Any], location: str, errors: list[str]) -> None:
    if len(value) < schema.get("minItems", 0):
        errors.append(f"{location}: must contain at least {schema['minItems']} item(s)")
    if len(value) > schema.get("maxItems", len(value)):
        errors.append(f"{location}: must contain at most {schema['maxItems']} item(s)")
    if schema.get("uniqueItems") is True and len({json.dumps(item, sort_keys=True) for item in value}) != len(value):
        errors.append(f"{location}: items must be unique")
    if isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            _check(item, schema["items"], f"{location}[{index}]", errors)


def _check_object(value: dict[str, object], schema: dict[str, Any], location: str, errors: list[str]) -> None:
    if len(value) < schema.get("minProperties", 0):
        errors.append(f"{location}: must contain at least {schema['minProperties']} entry(ies)")
    for key in schema.get("required", []):
        if key not in value:
            errors.append(f"{location}: missing required field '{key}'")
    properties = schema.get("properties", {})
    extra = schema.get("additionalProperties")
    for key, item in value.items():
        if key in properties:
            _check(item, properties[key], f"{location}.{key}", errors)
        elif extra is False:
            errors.append(f"{location}: unsupported field '{key}'")
        elif isinstance(extra, dict):
            _check(item, extra, f"{location}.{key}", errors)
    if isinstance(schema.get("propertyNames"), dict):
        for key in value:
            _check(key, schema["propertyNames"], f"{location} key '{key}'", errors)
