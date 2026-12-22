"""MCP-only Blueprint graph/node access with Unreal-Python fallback (design 6.1).

The command-line runtime modules import editor_toolset.toolsets.blueprint
directly and keep their pre-M4 behaviour. Only the MCP dispatch
(mcp_dispatch) installs the adapter below, so nothing here changes what the
CLI emits.

When BlueprintTools cannot be imported (for example UE 5.6.1), the adapter
reads Blueprint / EdGraph properties exposed by the built-in Unreal Python API.
If none of those properties can be read, the graphs of that Blueprint (or the
nodes of that graph) are recorded as unavailable with the reason and engine
version instead of being reported as an empty list. A property that is read
successfully and is empty stays an empty list.
"""
from __future__ import annotations

import sys
import types
from typing import Any

UNAVAILABLE_KEY = "_mcp_unavailable"

_GRAPH_PROPERTY_GROUPS = (
    ("ubergraph_pages", "UbergraphPages"),
    ("function_graphs", "FunctionGraphs"),
    ("macro_graphs", "MacroGraphs"),
    ("delegate_signature_graphs", "DelegateSignatureGraphs"),
    ("event_graphs", "EventGraphs"),
)
_NODE_PROPERTY_NAMES = ("nodes", "Nodes")

_MISSING = object()

_TOOLS: Any | None = None
_TOOLS_MODULE: Any | None = None
_TOOLS_ERROR: str | None = None
_TRIED = False
_RECORDS: list[dict[str, Any]] = []


def engine_version() -> str | None:
    try:
        import unreal

        return str(unreal.SystemLibrary.get_engine_version())
    except Exception:
        return None


def _import_blueprint_tools() -> tuple[Any | None, Any | None, str | None]:
    global _TOOLS, _TOOLS_MODULE, _TOOLS_ERROR, _TRIED
    if _TRIED:
        return _TOOLS, _TOOLS_MODULE, _TOOLS_ERROR
    _TRIED = True
    try:
        import editor_toolset.toolsets.blueprint as module

        _TOOLS_MODULE = module
        _TOOLS = module.BlueprintTools
        _TOOLS_ERROR = None
    except Exception as exc:  # noqa: BLE001 - any import failure means fallback
        _TOOLS_MODULE = None
        _TOOLS = None
        _TOOLS_ERROR = f"{type(exc).__name__}: {exc}"
    return _TOOLS, _TOOLS_MODULE, _TOOLS_ERROR


def blueprint_tools_available() -> bool:
    return _import_blueprint_tools()[0] is not None


def blueprint_tools_error() -> str | None:
    return _import_blueprint_tools()[2]


def access_mode() -> str:
    return "toolset" if blueprint_tools_available() else "fallback"


def reset_records() -> None:
    _RECORDS.clear()


def take_records() -> list[dict[str, Any]]:
    records = list(_RECORDS)
    _RECORDS.clear()
    return records


def _path(value: Any) -> str | None:
    try:
        return str(value.get_path_name())
    except Exception:
        return None


def _record(field: str, target: Any, reason: str) -> None:
    path = _path(target)
    entry: dict[str, Any] = {
        "field": field,
        "status": "unavailable",
        "reason": reason,
        "engine_version": engine_version(),
        "blueprint_access": "fallback",
    }
    if field == "graphs":
        entry["asset"] = path
    else:
        entry["graph"] = path
        asset = None
        try:
            asset = _path(target.get_outer())
        except Exception:
            asset = None
        if not asset and path and ":" in path:
            asset = path.split(":", 1)[0]
        entry["asset"] = asset
    if entry not in _RECORDS:
        _RECORDS.append(entry)


def _read_property(obj: Any, name: str) -> tuple[bool, Any]:
    """Return (read_ok, value). read_ok is False only when the property is unreadable."""
    getter = getattr(obj, "get_editor_property", None)
    if callable(getter):
        try:
            return True, getter(name)
        except Exception:
            pass
    try:
        value = getattr(obj, name, _MISSING)
    except Exception:
        return False, None
    if value is _MISSING:
        return False, None
    return True, value


def _sequence(value: Any) -> list[Any] | None:
    if value is None:
        return []
    if isinstance(value, (str, bytes)):
        return None
    if isinstance(value, (list, tuple)):
        return list(value)
    try:
        return list(value)
    except Exception:
        return None


def _fallback_reason(what: str, detail: str) -> str:
    return (
        "BlueprintTools is unavailable ("
        + (blueprint_tools_error() or "editor_toolset.toolsets.blueprint not importable")
        + ") and the Unreal Python fallback could not read the "
        + what
        + ": "
        + detail
    )


def fallback_list_graphs(blueprint: Any) -> list[Any]:
    seen: set[int] = set()
    graphs: list[Any] = []
    readable = False
    failures: list[str] = []
    for group in _GRAPH_PROPERTY_GROUPS:
        for name in group:
            ok, value = _read_property(blueprint, name)
            if not ok:
                continue
            items = _sequence(value)
            if items is None:
                failures.append(f"{name} is not a list")
                continue
            readable = True
            for graph in items:
                if graph is None:
                    continue
                marker = id(graph)
                if marker in seen:
                    continue
                seen.add(marker)
                graphs.append(graph)
            break
    if not readable:
        detail = "; ".join(failures) if failures else "no Blueprint graph property could be read"
        _record("graphs", blueprint, _fallback_reason("Blueprint graphs", detail))
    return graphs


def _node_title(node: Any) -> str:
    try:
        return str(node.get_node_title())
    except Exception:
        ok, value = _read_property(node, "node_title")
        return str(value or "") if ok else ""


def fallback_find_nodes(graph: Any, title: str = "") -> list[Any]:
    collected: list[Any] = []
    readable = False
    for name in _NODE_PROPERTY_NAMES:
        ok, value = _read_property(graph, name)
        if not ok:
            continue
        items = _sequence(value)
        if items is None:
            continue
        readable = True
        collected = [node for node in items if node is not None]
        break
    if not readable:
        _record(
            "nodes",
            graph,
            _fallback_reason("graph nodes property", "nodes/Nodes could not be read"),
        )
        return []
    if not title:
        return collected
    needle = title.casefold()
    return [node for node in collected if needle in _node_title(node).casefold()]


class _FallbackBlueprintTools:
    """Stand-in for BlueprintTools used only by the MCP dispatch."""

    @staticmethod
    def list_graphs(blueprint: Any) -> list[Any]:
        return fallback_list_graphs(blueprint)

    @staticmethod
    def find_nodes(graph: Any, title: str = "") -> list[Any]:
        return fallback_find_nodes(graph, title=title)


def _fallback_node_type_id(node: Any) -> str:
    try:
        return str(node.get_class().get_name())
    except Exception:
        return ""


def _install_stub_modules() -> None:
    root = sys.modules.get("editor_toolset")
    if root is None:
        root = types.ModuleType("editor_toolset")
        root.__path__ = []  # type: ignore[attr-defined]
        sys.modules["editor_toolset"] = root
    toolsets = sys.modules.get("editor_toolset.toolsets")
    if toolsets is None:
        toolsets = types.ModuleType("editor_toolset.toolsets")
        toolsets.__path__ = []  # type: ignore[attr-defined]
        sys.modules["editor_toolset.toolsets"] = toolsets
        setattr(root, "toolsets", toolsets)
    stub = types.ModuleType("editor_toolset.toolsets.blueprint")
    stub.BlueprintTools = _FallbackBlueprintTools  # type: ignore[attr-defined]
    stub._get_node_type_id = _fallback_node_type_id  # type: ignore[attr-defined]
    sys.modules["editor_toolset.toolsets.blueprint"] = stub
    setattr(toolsets, "blueprint", stub)


_STUB_MARK = "_ue_itps_mcp_stub"


def install() -> str:
    """Prepare Blueprint access for MCP runtime calls. Returns 'toolset' or 'fallback'."""
    if _import_blueprint_tools()[0] is not None:
        return "toolset"
    _install_stub_modules()
    sys.modules["editor_toolset.toolsets.blueprint"].__dict__[_STUB_MARK] = True
    return "fallback"


def uninstall() -> None:
    """Remove the fallback stub so later CLI commands in the same Editor see the real import."""
    module = sys.modules.get("editor_toolset.toolsets.blueprint")
    if module is None or not getattr(module, _STUB_MARK, False):
        return
    sys.modules.pop("editor_toolset.toolsets.blueprint", None)
    for name in ("editor_toolset.toolsets", "editor_toolset"):
        parent = sys.modules.get(name)
        if parent is not None and not getattr(parent, "__file__", None):
            sys.modules.pop(name, None)
    toolsets = sys.modules.get("editor_toolset.toolsets")
    if toolsets is not None and getattr(toolsets, "blueprint", None) is module:
        delattr(toolsets, "blueprint")
