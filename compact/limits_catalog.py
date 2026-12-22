"""limits_ref catalog (design §4.3).

Compact results carry a short limits_ref by default. Full limits blobs are
available through this catalog (MCP Resource in M2).
"""
from __future__ import annotations

from typing import Any, Mapping

CATALOG_VERSION = "ue_itps.limits/v1"

# Stable refs used by projectors. Values are illustrative templates; callers
# may pass the live limits dict from a CLI document via remember_limits().
_LIMITS: dict[str, dict[str, Any]] = {
    f"{CATALOG_VERSION}#knowledge_query": {
        "responsibility": "Offline knowledge-graph query over previously built facts.",
        "boundaries": [
            "candidate relations are not compile results",
            "Editor evidence is not runtime behavior",
            "unresolved targets must be checked in source",
        ],
    },
    f"{CATALOG_VERSION}#source_scope": {
        "responsibility": "Syntax-scoped facts for one C++ function or type.",
        "boundaries": [
            "not a compiler",
            "engine symbols may be unresolved without engine sources",
        ],
    },
    f"{CATALOG_VERSION}#gameplay_messages": {
        "responsibility": "C++ Gameplay Message publish/subscribe sites.",
        "boundaries": [
            "channel resolution may be static or unresolved",
            "Editor message scans are separate",
        ],
    },
    f"{CATALOG_VERSION}#config": {
        "responsibility": "Config declaration and reference index.",
        "boundaries": [
            "references are textual; assets may be missing on disk",
        ],
    },
    f"{CATALOG_VERSION}#call_graph": {
        "responsibility": "Project-local C++ call edges from syntax analysis.",
        "boundaries": [
            "candidate and unresolved edges need source confirmation",
            "engine APIs are outside the project graph",
        ],
    },
    f"{CATALOG_VERSION}#project_overview": {
        "responsibility": "Project composition index (modules, targets, plugins).",
        "boundaries": [
            "does not replace reading descriptors or Build.cs files",
        ],
    },
    f"{CATALOG_VERSION}#graph_build": {
        "responsibility": "Merge offline (and optional Editor) facts into one knowledge graph.",
        "boundaries": [
            "writes only the server cache directory, not the project",
            "does not infer runtime reachability",
        ],
    },
    f"{CATALOG_VERSION}#symbol": {
        "responsibility": "Locate C++ function/type definitions and report structural facts.",
        "boundaries": [
            "not a substitute for reading the original source",
            "multiple same-name definitions are listed; none are chosen silently",
        ],
    },
    f"{CATALOG_VERSION}#editor_assets": {
        "responsibility": "Live Editor Blueprint/asset evidence with locatable asset paths.",
        "boundaries": [
            "Editor evidence is not runtime behavior",
            "binary assets locate to asset/graph/node/property, not source lines",
            "dirty packages mean the live Editor may differ from committed files",
        ],
    },
}


def limits_ref(suffix: str) -> str:
    if suffix.startswith(CATALOG_VERSION):
        return suffix
    return f"{CATALOG_VERSION}#{suffix.lstrip('#')}"


def get_limits(ref: str) -> dict[str, Any] | None:
    return _LIMITS.get(ref)


def remember_limits(ref: str, limits: Mapping[str, Any] | None) -> str:
    """Store a live limits blob under ref and return the ref string."""
    key = limits_ref(ref) if "#" not in ref or not ref.startswith("ue_itps") else ref
    if limits:
        _LIMITS[key] = dict(limits)
    return key


def list_refs() -> list[str]:
    return sorted(_LIMITS.keys())
