"""Session wrapper that routes MCP Editor calls to the MCP runtime dispatch.

CLI sessions keep calling runtime.dispatch. MCP sessions call
runtime.mcp_dispatch, which adds capability probing, the BlueprintTools
fallback and per-asset unavailable records without changing CLI output.
"""
from __future__ import annotations

from typing import Any, Callable

MCP_DISPATCH = "ue_editor_tools.runtime.mcp_dispatch"
UNAVAILABLE_KEY = "_mcp_unavailable"


class McpEditorSession:
    """Wrap an Editor session (real or test double) for MCP use."""

    def __init__(self, inner: Any, collector: list[dict[str, Any]] | None = None):
        self._inner = inner
        self.collector = collector if collector is not None else []
        self.access_modes: list[str] = []

    @property
    def node(self) -> Any:
        return getattr(self._inner, "node", None)

    def __enter__(self) -> "McpEditorSession":
        enter = getattr(self._inner, "__enter__", None)
        if enter is not None:
            enter()
        return self

    def __exit__(self, *args: Any) -> Any:
        exit_ = getattr(self._inner, "__exit__", None)
        if exit_ is not None:
            return exit_(*args)
        return None

    def invoke(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        remote = getattr(self._inner, "_invoke_with_dispatch", None)
        if callable(remote) and hasattr(self._inner, "_remote"):
            value = remote(MCP_DISPATCH, operation, arguments)
        else:
            value = self._inner.invoke(operation, arguments)
        if isinstance(value, dict):
            mode = value.pop("blueprint_access", None)
            if mode:
                self.access_modes.append(str(mode))
            records = value.pop(UNAVAILABLE_KEY, None)
            if records:
                for record in records:
                    if record not in self.collector:
                        self.collector.append(dict(record))
        return value


def mcp_session_factory(
    factory: Callable[[str], Any],
    collector: list[dict[str, Any]],
) -> Callable[[str], McpEditorSession]:
    def make(node_id: str) -> McpEditorSession:
        return McpEditorSession(factory(node_id), collector)

    return make


def _norm(path: Any) -> str:
    text = str(path or "").replace(chr(92), "/")
    # Object paths (/Game/BP_A.BP_A) and package paths (/Game/BP_A) name the same asset.
    head, _, tail = text.rpartition("/")
    if "." in tail:
        tail = tail.split(".", 1)[0]
    return (head + "/" + tail).casefold()


def _matches(record: dict[str, Any], *candidates: Any) -> bool:
    targets = {_norm(record.get("asset"))}
    if record.get("graph"):
        targets.add(_norm(str(record.get("graph")).split(":", 1)[0]))
    for candidate in candidates:
        if candidate and _norm(candidate) in targets:
            return True
    return False


def apply_unavailable_records(
    document: dict[str, Any],
    records: list[dict[str, Any]],
) -> None:
    """Mark each Blueprint / graph whose graphs or nodes the fallback could not read.

    Per-item marks (unavailable on the Blueprint, graph or Level Blueprint) say
    which list is unknown; unavailable.blueprint_fields lists every record with
    asset/graph, reason and engine version, which the compact projection keeps.
    """
    if not records:
        return
    blueprints = [bp for bp in document.get("blueprints") or [] if isinstance(bp, dict)]
    graph_lists: list[list[Any]] = []
    if isinstance(document.get("graphs"), list):
        graph_lists.append(document["graphs"])
    for bp in blueprints:
        if isinstance(bp.get("graphs"), list):
            graph_lists.append(bp["graphs"])
    world = document.get("world") if isinstance(document.get("world"), dict) else None
    if world is not None and isinstance(world.get("level_script_graphs"), list):
        graph_lists.append(world["level_script_graphs"])
    elif isinstance(document.get("level_script_graphs"), list):
        graph_lists.append(document["level_script_graphs"])

    for record in records:
        field = record.get("field")
        if field == "graphs":
            for bp in blueprints:
                if _matches(record, bp.get("asset"), bp.get("asset_object_path")):
                    bp.setdefault("unavailable", {})["graphs"] = _detail(record)
            if (
                "blueprints" not in document
                and isinstance(document.get("graphs"), list)
                and _matches(record, document.get("asset"), document.get("asset_object_path"))
            ):
                document.setdefault("unavailable", {})["graphs"] = _detail(record)
            if world is not None and _matches(record, world.get("level_script_blueprint")):
                world.setdefault("unavailable", {})["level_script_graphs"] = _detail(record)
        elif field == "nodes":
            for graphs in graph_lists:
                for graph in graphs:
                    if (
                        isinstance(graph, dict)
                        and record.get("graph")
                        and str(graph.get("object_path")) == str(record.get("graph"))
                    ):
                        graph.setdefault("unavailable", {})["nodes"] = _detail(record)

    unavailable = document.get("unavailable")
    unavailable = dict(unavailable) if isinstance(unavailable, dict) else {}
    existing = list(unavailable.get("blueprint_fields") or [])
    for record in records:
        item = dict(record)
        if item not in existing:
            existing.append(item)
    unavailable["blueprint_fields"] = existing
    document["unavailable"] = unavailable


def _detail(record: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "reason": record.get("reason"),
        "engine_version": record.get("engine_version"),
    }
