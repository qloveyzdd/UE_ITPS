"""Lazy BlueprintTools access with Unreal-Python fallbacks (design 6.1).

Toolset-backed BlueprintTools is preferred. When the `editor_toolset` package
is missing (observed on UE 5.6.1 and some 5.9 source trees), fall back to
Blueprint / EdGraph properties exposed by the built-in Unreal Python API.
Callers must treat missing graphs/nodes as `unavailable`, never as "empty".
"""
from __future__ import annotations

from typing import Any, Callable

from .helpers import editor_property

_BLUEPRINT_TOOLS: Any | None = None
_BLUEPRINT_TOOLS_ERROR: str | None = None
_TRIED_IMPORT = False

_GRAPH_PROPERTY_NAMES = (
    "ubergraph_pages",
    "UbergraphPages",
    "function_graphs",
    "FunctionGraphs",
    "macro_graphs",
    "MacroGraphs",
    "delegate_signature_graphs",
    "DelegateSignatureGraphs",
    "event_graphs",
    "EventGraphs",
)


def _load_blueprint_tools() -> Any | None:
    global _BLUEPRINT_TOOLS, _BLUEPRINT_TOOLS_ERROR, _TRIED_IMPORT
    if _TRIED_IMPORT:
        return _BLUEPRINT_TOOLS
    _TRIED_IMPORT = True
    try:
        from editor_toolset.toolsets.blueprint import BlueprintTools as tools

        _BLUEPRINT_TOOLS = tools
        _BLUEPRINT_TOOLS_ERROR = None
    except Exception as exc:  # noqa: BLE001
        _BLUEPRINT_TOOLS = None
        _BLUEPRINT_TOOLS_ERROR = f"{type(exc).__name__}: {exc}"
    return _BLUEPRINT_TOOLS


def blueprint_tools_available() -> bool:
    return _load_blueprint_tools() is not None


def blueprint_tools_error() -> str | None:
    _load_blueprint_tools()
    return _BLUEPRINT_TOOLS_ERROR


def access_mode() -> str:
    """Return 'toolset' or 'fallback'."""
    return "toolset" if blueprint_tools_available() else "fallback"


def get_node_type_id(node: Any) -> str:
    tools = _load_blueprint_tools()
    if tools is not None:
        getter = getattr(tools, "_get_node_type_id", None)
        if getter is None:
            # Public helper lived as module-level _get_node_type_id in 5.8.
            try:
                from editor_toolset.toolsets.blueprint import _get_node_type_id as mod_getter

                return str(mod_getter(node))
            except Exception:
                pass
        else:
            try:
                return str(getter(node))
            except Exception:
                pass
    try:
        return str(node.get_class().get_name())
    except Exception:
        return ""


def _as_sequence(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    try:
        return list(value)
    except Exception:
        return []


def _fallback_list_graphs(blueprint: Any) -> list[Any]:
    seen: set[int] = set()
    graphs: list[Any] = []
    for name in _GRAPH_PROPERTY_NAMES:
        pages = editor_property(blueprint, name, None)
        if pages is None and hasattr(blueprint, name):
            try:
                pages = getattr(blueprint, name)
            except Exception:
                pages = None
        for graph in _as_sequence(pages):
            marker = id(graph)
            if marker in seen:
                continue
            seen.add(marker)
            graphs.append(graph)
    return graphs


def _fallback_find_nodes(graph: Any, title: str = "") -> list[Any]:
    nodes = editor_property(graph, "nodes", None)
    if nodes is None:
        nodes = editor_property(graph, "Nodes", None)
    if nodes is None and hasattr(graph, "nodes"):
        try:
            nodes = graph.nodes
        except Exception:
            nodes = None
    if nodes is None and hasattr(graph, "Nodes"):
        try:
            nodes = graph.Nodes
        except Exception:
            nodes = None
    collected = _as_sequence(nodes)
    if not title:
        return collected
    needle = title.casefold()
    matched: list[Any] = []
    for node in collected:
        try:
            node_title = str(node.get_node_title())
        except Exception:
            try:
                node_title = str(editor_property(node, "node_title", "") or "")
            except Exception:
                node_title = ""
        if needle in node_title.casefold():
            matched.append(node)
    return matched


def list_graphs(blueprint: Any) -> list[Any]:
    tools = _load_blueprint_tools()
    if tools is not None:
        return list(tools.list_graphs(blueprint))
    return _fallback_list_graphs(blueprint)


def find_nodes(graph: Any, title: str = "") -> list[Any]:
    tools = _load_blueprint_tools()
    if tools is not None:
        if title:
            return list(tools.find_nodes(graph, title=title))
        return list(tools.find_nodes(graph))
    return _fallback_find_nodes(graph, title=title)


def with_access_meta(payload: dict[str, Any]) -> dict[str, Any]:
    """Attach blueprint access mode metadata for unavailable-field reporting."""
    out = dict(payload)
    mode = access_mode()
    out.setdefault("blueprint_access", mode)
    if mode == "fallback":
        out.setdefault(
            "unavailable",
            {
                "blueprint_tools": {
                    "reason": blueprint_tools_error()
                    or "editor_toolset.toolsets.blueprint could not be imported",
                    "engine_version": (payload.get("editor_state") or {}).get(
                        "engine_version"
                    ),
                }
            },
        )
    return out
