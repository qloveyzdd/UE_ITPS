"""Extract and format openable locations (design §1.1).

Prefer project-relative file:line when reliable. Fall back to file path or
file + function. Never invent line numbers.
"""
from __future__ import annotations

from typing import Any, Iterable, Mapping


def format_loc(
    path: str | None,
    line: int | None = None,
    end_line: int | None = None,
) -> str | None:
    if not path:
        return None
    path = str(path).replace("\\", "/")
    if line is None:
        return path
    if end_line is not None and end_line != line:
        return f"{path}:{line}-{end_line}"
    return f"{path}:{line}"


def from_evidence(evidence: Mapping[str, Any] | None) -> str | None:
    if not evidence:
        return None
    return format_loc(
        evidence.get("path"),
        evidence.get("line"),
        evidence.get("end_line"),
    )


def from_canonical_key(canonical_key: str | None) -> str | None:
    """KG canonical_key ends with path:byte_offset; byte offsets are not lines.

    Return the file path only (coarser but reliable).
    """
    if not canonical_key:
        return None
    parts = str(canonical_key).split("|")
    if len(parts) < 4:
        return None
    tail = parts[3]
    # Strip trailing :integer (byte offset), keep path.
    if ":" in tail:
        path, _, maybe_offset = tail.rpartition(":")
        if maybe_offset.isdigit():
            return path or None
    return tail or None


def _looks_like_path(text: str | None) -> bool:
    return bool(text) and "/" in str(text)


def from_node(node: Mapping[str, Any] | None) -> str | None:
    """Reliable location for a knowledge-graph node, or None.

    canonical_key layout depends on node kind, so the kind decides which part
    is a path. Query results usually omit properties such as files/line, so the
    key is the main source. Never returns a symbol name, key name, or bare
    line number. Config declaration lines and primary asset rule lines are
    real source lines and are kept; C++ function offsets are byte offsets and
    are dropped.
    """
    if not node:
        return None
    kind = node.get("kind")
    props = node.get("properties") or {}
    parts = str(node.get("canonical_key") or "").split("|")

    files = props.get("files")
    if isinstance(files, list) and files:
        line = props.get("line")
        return format_loc(files[0], line if isinstance(line, int) else None)

    if kind == "cxx_function" and len(parts) >= 4:
        if _looks_like_path(parts[2]):
            return parts[2]
        tail = parts[3]
        if ":" in tail:
            path, _, offset = tail.rpartition(":")
            if offset.isdigit():
                return path or None
        return tail if _looks_like_path(tail) else None
    if kind == "config_section" and len(parts) >= 4:
        return parts[2] if _looks_like_path(parts[2]) else None
    if kind == "config_file" and len(parts) >= 3:
        return parts[2] or None
    if kind == "config_declaration" and len(parts) >= 6:
        return format_loc(parts[2], int(parts[3]) if parts[3].isdigit() else None)
    if kind == "primary_asset_rule" and len(parts) >= 6:
        return format_loc(parts[4], int(parts[5]) if parts[5].isdigit() else None)
    if kind == "message_channel_expression" and len(parts) >= 4:
        return parts[2] or None
    if kind == "asset" and len(parts) >= 3:
        return parts[2] or None
    # Types, tags, config keys and other nodes carry no reliable file here.
    return None


def count_located_values(value: Any) -> int:
    """Count mappings that carry an openable location field.

    Recognized keys: loc, at, from_at, to_at, and evidence.path.
    """
    count = 0
    if isinstance(value, Mapping):
        if _mapping_has_location(value):
            count += 1
        for item in value.values():
            count += count_located_values(item)
        return count
    if isinstance(value, list):
        for item in value:
            count += count_located_values(item)
        return count
    return 0


def _mapping_has_location(value: Mapping[str, Any]) -> bool:
    for key in ("loc", "at", "from_at", "to_at"):
        raw = value.get(key)
        if isinstance(raw, str) and raw.strip():
            return True
    evidence = value.get("evidence")
    if isinstance(evidence, Mapping) and evidence.get("path"):
        return True
    # Knowledge-graph nodes store file path inside canonical_key.
    if from_canonical_key(value.get("canonical_key")):
        return True
    return False


def iter_located_strings(value: Any) -> Iterable[str]:
    if isinstance(value, Mapping):
        for key in ("loc", "at", "from_at", "to_at"):
            raw = value.get(key)
            if isinstance(raw, str) and raw.strip():
                yield raw
        evidence = value.get("evidence")
        if isinstance(evidence, Mapping):
            loc = from_evidence(evidence)
            if loc:
                yield loc
        for item in value.values():
            yield from iter_located_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_located_strings(item)
