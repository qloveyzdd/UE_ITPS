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
