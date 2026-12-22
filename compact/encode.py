"""Compact JSON encoding helpers.

Default: UTF-8, no indentation, omit null / empty containers / known defaults.
Missing fields mean defaults; see module DEFAULTS.
"""
from __future__ import annotations

from typing import Any, Mapping

# Fields that may be omitted when equal to these defaults (design §4.1).
DEFAULTS: dict[str, Any] = {
    "certainty": "confirmed",
    "direction": "both",
    # Keep top-level status even when "ok" (prototypes always emit it).
    "channel_status": "static",
    "resolution": "confirmed",
    "r": "confirmed",
}


def dumps(value: Any) -> str:
    """Serialize to compact JSON text (no indent, tight separators)."""
    import json

    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def size_bytes(value: Any) -> int:
    """UTF-8 byte length of the compact JSON form of value."""
    if isinstance(value, (bytes, bytearray)):
        return len(value)
    if isinstance(value, str):
        # If it already looks like JSON text, measure as-is; otherwise dump.
        return len(value.encode("utf-8"))
    return len(dumps(value).encode("utf-8"))


def omit_empty(
    value: Any,
    *,
    defaults: Mapping[str, Any] | None = None,
    drop_defaults: bool = True,
) -> Any:
    """Return a copy with null / empty containers removed.

    When drop_defaults is true, mapping entries whose key is listed in
    defaults (or DEFAULTS) and whose value equals that default are removed.
    """
    table = DEFAULTS if defaults is None else defaults

    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for key, item in value.items():
            cleaned = omit_empty(item, defaults=table, drop_defaults=drop_defaults)
            if cleaned is None:
                continue
            if cleaned == [] or cleaned == {}:
                continue
            if drop_defaults and key in table and cleaned == table[key]:
                continue
            out[key] = cleaned
        return out

    if isinstance(value, list):
        return [
            cleaned
            for cleaned in (
                omit_empty(item, defaults=table, drop_defaults=drop_defaults)
                for item in value
            )
            if cleaned is not None and cleaned != [] and cleaned != {}
        ]

    return value
