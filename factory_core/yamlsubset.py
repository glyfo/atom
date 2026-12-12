"""Reader for the YAML subset that Core definitions use: mappings, string scalars and lists of strings.

Anything outside the subset (block scalars, inline collections, anchors, tags, duplicate keys, tabs) is an error.
"""

from __future__ import annotations


class DefinitionSyntaxError(ValueError):
    """A definition file is outside the supported YAML subset."""


def _scalar(text: str, number: int) -> str:
    if text[:1] in "{[&*!|>%@`":
        raise DefinitionSyntaxError(f"line {number}: unsupported YAML construct {text[:1]!r}")
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        return text[1:-1]
    return text


def parse(source: str) -> dict[str, object]:
    lines: list[tuple[int, int, str]] = []
    for number, raw in enumerate(source.splitlines(), 1):
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise DefinitionSyntaxError(f"line {number}: tabs are not allowed")
        stripped = raw.strip()
        if stripped and not stripped.startswith("#"):
            lines.append((number, len(raw) - len(raw.lstrip(" ")), stripped))
    if not lines:
        raise DefinitionSyntaxError("empty definition")

    def block(index: int, indent: int) -> tuple[object, int]:
        number, found, text = lines[index]
        if found != indent:
            raise DefinitionSyntaxError(f"line {number}: unexpected indentation")
        if text.startswith("- "):
            items: list[str] = []
            while index < len(lines) and lines[index][1] == indent and lines[index][2].startswith("- "):
                items.append(_scalar(lines[index][2][2:].strip(), lines[index][0]))
                index += 1
            return items, index
        mapping: dict[str, object] = {}
        while index < len(lines) and lines[index][1] == indent:
            number, _, text = lines[index]
            if text.startswith("- ") or ":" not in text:
                raise DefinitionSyntaxError(f"line {number}: expected 'key: value'")
            key, rest = (part.strip() for part in text.split(":", 1))
            if not key or key in mapping:
                raise DefinitionSyntaxError(f"line {number}: empty or duplicate key {key!r}")
            index += 1
            if rest:
                mapping[key] = _scalar(rest, number)
            elif index < len(lines) and lines[index][1] > indent:
                mapping[key], index = block(index, lines[index][1])
            else:
                mapping[key] = {}
        if index < len(lines) and lines[index][1] > indent:
            raise DefinitionSyntaxError(f"line {lines[index][0]}: unexpected indentation")
        return mapping, index

    value, end = block(0, lines[0][1])
    if end != len(lines) or not isinstance(value, dict):
        raise DefinitionSyntaxError("a definition must be one mapping")
    return value
