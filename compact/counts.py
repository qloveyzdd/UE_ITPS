"""Certainty / resolution counters for projection acceptance checks."""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence


CERTAINTY_KEYS = ("confirmed", "candidate", "unresolved")

# List keys whose items are facts that default to confirmed when unlabeled.
FACT_LIST_KEYS = frozenset({
    "edges",
    "relations",
    "items",
    "hits",
    "operations",
    "references",
    "publish",
    "subscribe",
    "unsubscribe",
})


def _bucket(raw: Any) -> str | None:
    if raw is None:
        return None
    text = str(raw).lower()
    if text in {"confirmed", "observed"}:
        return "confirmed"
    if text in {"candidate", "syntax_candidate", "name_only"}:
        return "candidate"
    if text in {"unresolved", "unknown"}:
        return "unresolved"
    if "candidate" in text:
        return "candidate"
    if "unresolved" in text:
        return "unresolved"
    if "confirm" in text:
        return "confirmed"
    return None


def count_certainties(value: Any) -> dict[str, int]:
    """Walk a document and count confirmed/candidate/unresolved fact labels.

    For items inside fact lists (edges/relations/...), a missing certainty
    field counts as confirmed — matching omit-default compact output.
    """
    counter: Counter[str] = Counter()
    _walk(value, counter, in_fact_list=False)
    return {key: int(counter.get(key, 0)) for key in CERTAINTY_KEYS}


def count_list_certainties(items: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """Count certainties for one explicit fact list (schema-accurate checks)."""
    counter: Counter[str] = Counter()
    for item in items:
        if not isinstance(item, Mapping):
            continue
        label = _fact_label(item)
        counter[label or "confirmed"] += 1
    return {key: int(counter.get(key, 0)) for key in CERTAINTY_KEYS}


def primary_fact_certainties(document: Mapping[str, Any]) -> dict[str, int]:
    """Count certainties on the primary fact list for a known CLI schema.

    Avoids double-counting nested lists such as deps graph.edges vs
    call_graph.edges, or search's related relations vs hits.
    """
    schema = str(document.get("schema_version") or "")
    if schema == "ue_analyze_cxx_dependencies":
        edges = (document.get("call_graph") or {}).get("edges") or []
        return count_list_certainties(edges)
    if schema == "ue_inspect_cxx_scope":
        return count_list_certainties(document.get("items") or [])
    if schema == "ue_query_knowledge_graph":
        op = document.get("operation") or (document.get("request") or {}).get("operation")
        result = document.get("result") or {}
        if op == "search":
            # Search compact output keeps hits, not related relations.
            return {"confirmed": len(result.get("nodes") or []), "candidate": 0, "unresolved": 0}
        return count_list_certainties(result.get("relations") or [])
    if schema == "ue_scan_cxx_gameplay_messages":
        return count_list_certainties(document.get("operations") or [])
    if schema == "ue_scan_config_graph":
        # Config refs have no certainty; treat each declaration-with-refs as confirmed.
        refs = [d for d in (document.get("declarations") or []) if d.get("references")]
        return {"confirmed": len(refs), "candidate": 0, "unresolved": 0}
    return count_certainties(document)


def primary_projected_certainties(projected: Mapping[str, Any]) -> dict[str, int]:
    """Count certainties on the primary list of a compact projection."""
    if "edges" in projected and projected.get("tool") == "ue_references":
        return count_list_certainties(projected.get("edges") or [])
    if "edges" in projected and projected.get("op") == "neighbors":
        return count_list_certainties(projected.get("edges") or [])
    if "relations" in projected and projected.get("tool") == "ue_symbol":
        return count_list_certainties(projected.get("relations") or [])
    if "relations" in projected:
        return count_list_certainties(projected.get("relations") or [])
    if "hits" in projected:
        return {"confirmed": len(projected.get("hits") or []), "candidate": 0, "unresolved": 0}
    if "channels" in projected:
        items = []
        for channel in projected.get("channels") or []:
            for key in ("publish", "subscribe", "unsubscribe"):
                items.extend(channel.get(key) or [])
        return count_list_certainties(items)
    if "references" in projected:
        return {
            "confirmed": len(projected.get("references") or []),
            "candidate": 0,
            "unresolved": 0,
        }
    if "summary" in projected and projected.get("op") == "uncertainty":
        total = int((projected.get("summary") or {}).get("total_uncertain") or 0)
        return {"confirmed": 0, "candidate": total, "unresolved": 0}
    return count_certainties(projected)


def _fact_label(item: Mapping[str, Any]) -> str | None:
    for key in ("certainty", "r", "channel_status"):
        if key in item:
            return _bucket(item.get(key))
    # Prefer item.status when it is certainty-like (scope uses status=
    # unresolved while resolution.status may still say candidate).
    if "status" in item:
        status = item.get("status")
        if status not in {"ok", "warning", "error", "failed", "static"}:
            bucket = _bucket(status)
            if bucket:
                return bucket
    if "resolution" in item:
        resolution = item.get("resolution")
        if isinstance(resolution, str):
            return _bucket(resolution)
        if isinstance(resolution, Mapping):
            return _bucket(resolution.get("status") or resolution.get("reason"))
    channel = item.get("channel")
    if isinstance(channel, Mapping) and "status" in channel:
        return _bucket(channel.get("status"))
    return None


def _walk(value: Any, counter: Counter[str], *, in_fact_list: bool) -> None:
    if isinstance(value, Mapping):
        if in_fact_list:
            label = _fact_label(value)
            if label is None:
                counter["confirmed"] += 1
            else:
                counter[label] += 1
            for key, item in value.items():
                child_fact = key in FACT_LIST_KEYS
                _walk(item, counter, in_fact_list=child_fact)
            return
        for key, item in value.items():
            child_fact = key in FACT_LIST_KEYS
            _walk(item, counter, in_fact_list=child_fact)
        return
    if isinstance(value, list):
        for item in value:
            _walk(item, counter, in_fact_list=in_fact_list)
