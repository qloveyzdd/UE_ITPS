"""Runtime dispatch used only by MCP Editor calls (design 6.1, 7).

The MCP layer sends its remote commands to this module instead of
runtime.dispatch, so the command-line dispatch and the runtime modules it uses
stay exactly as they were before M4. This module adds:

- capability probing merged into editor_state (MCP-only fields);
- BlueprintTools fallback through mcp_blueprint when editor_toolset is absent,
  with per-Blueprint / per-graph unavailable records under _mcp_unavailable;
- GameplayTags execute_tool compatibility across 5.8/5.9 result shapes;
- DataAsset / Blueprint CDO property expansion via mcp_data_assets.
"""
from __future__ import annotations

import json
from typing import Any, Callable

from . import mcp_blueprint
from . import mcp_data_assets

MCP_UNAVAILABLE_KEY = mcp_blueprint.UNAVAILABLE_KEY

_BLUEPRINT_OPERATIONS = {
    "inspect_blueprint",
    "scan_blueprint_batch",
    "scan_blueprint_structure_batch",
    "scan_level_actors",
}
_TAG_OPERATIONS = {
    "list_gameplay_tags",
    "find_tag_referencers",
    "find_tag_referencers_batch",
}


class GameplayTagsUnavailable(RuntimeError):
    """Raised when the Gameplay Tags toolset cannot be used on this engine."""


def _result_field(result: Any, *names: str) -> Any:
    """Read a field from execute_tool results across 5.8/5.9 naming."""
    for name in names:
        if hasattr(result, name):
            try:
                return getattr(result, name)
            except Exception:
                continue
        getter = getattr(result, "get_editor_property", None)
        if getter is not None:
            try:
                return getter(name)
            except Exception:
                continue
    return None


def _tags_execute(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    import unreal

    from .gameplay_tags import TOOLSET

    if not hasattr(unreal, "ToolsetRegistry"):
        raise GameplayTagsUnavailable(
            "unreal.ToolsetRegistry is not available in this Editor"
        )
    try:
        registered = unreal.ToolsetRegistry.is_toolset_registered(TOOLSET)
    except Exception as exc:
        raise GameplayTagsUnavailable(
            f"ToolsetRegistry.is_toolset_registered failed: {exc}"
        ) from exc
    if not registered:
        raise GameplayTagsUnavailable(f"Required UE toolset is not registered: {TOOLSET}")
    result = unreal.ToolsetRegistry.execute_tool(
        TOOLSET,
        tool_name,
        json.dumps(arguments, ensure_ascii=False, separators=(",", ":")),
    )
    is_complete = _result_field(result, "is_complete", "bIsComplete", "IsComplete")
    if is_complete is False:
        raise RuntimeError(f"Tool did not complete synchronously: {TOOLSET}.{tool_name}")
    error = _result_field(result, "error", "Error")
    if error:
        raise RuntimeError(str(error))
    raw_value = _result_field(result, "value", "Value")
    if raw_value is None:
        raise GameplayTagsUnavailable(
            f"execute_tool result for {TOOLSET}.{tool_name} has no value/Value field "
            "(engine version may use a different AsyncFunctionResult shape)"
        )
    value = json.loads(raw_value)
    if not isinstance(value, dict):
        raise RuntimeError(f"Tool returned a non-object result: {TOOLSET}.{tool_name}")
    return value


def _tag_operations() -> dict[str, Callable[..., Any]]:
    from . import gameplay_tags

    def list_gameplay_tags(parent_tag: str = "", include_info: bool = False) -> dict[str, Any]:
        tags = [
            str(value)
            for value in _tags_execute("ListTags", {"parentTag": parent_tag})["returnValue"]
        ]
        tags.sort(key=str.casefold)
        infos: list[dict[str, Any]] = []
        if include_info:
            for tag in tags:
                info = _tags_execute("GetTagInfo", {"tagName": tag})["returnValue"]
                infos.append(
                    {
                        "tag": tag,
                        "comment": str(info.get("comment", "")),
                        "source": str(info.get("source", "")),
                        "children": sorted(
                            (str(item) for item in info.get("children", [])),
                            key=str.casefold,
                        ),
                    }
                )
        return {"parent_tag": parent_tag, "tags": tags, "tag_infos": infos}

    def find_tag_referencers(tag: str) -> dict[str, Any]:
        referencers = [
            str(value)
            for value in _tags_execute("FindReferencersByTag", {"tagName": tag})["returnValue"]
        ]
        return {"tag": tag, "referencers": sorted(set(referencers), key=str.casefold)}

    def find_tag_referencers_batch(tags: list[str]) -> dict[str, Any]:
        return {
            "items": [
                find_tag_referencers(tag) for tag in sorted(set(tags), key=str.casefold)
            ]
        }

    del gameplay_tags
    return {
        "list_gameplay_tags": list_gameplay_tags,
        "find_tag_referencers": find_tag_referencers,
        "find_tag_referencers_batch": find_tag_referencers_batch,
    }


def mcp_editor_state() -> dict[str, Any]:
    from .capabilities import probe_capabilities
    from .state import editor_state

    state = dict(editor_state())
    legacy = dict(state.get("capabilities") or {})
    probed = probe_capabilities()
    merged = dict(legacy)
    for key, value in probed.items():
        if key in legacy:
            continue  # keep the CLI meaning of the legacy flags
        merged[key] = value
    details = dict(merged.get("details") or {})
    details["blueprint_access"] = (
        "toolset" if details.get("blueprint_tools_importable") else "fallback"
    )
    merged["details"] = details
    state["capabilities"] = merged
    return state


def _operations() -> dict[str, Callable[..., Any]]:
    from .dispatch import OPERATIONS

    ops = dict(OPERATIONS)
    ops["editor_state"] = mcp_editor_state
    ops["scan_data_assets_batch"] = mcp_data_assets.scan_data_assets_batch
    ops.update(_tag_operations())
    return ops


def _attach(value: Any, records: list[dict[str, Any]], mode: str) -> Any:
    if not isinstance(value, dict):
        return value
    out = dict(value)
    out["blueprint_access"] = mode
    if records:
        out[MCP_UNAVAILABLE_KEY] = records
    return out


def invoke(operation: str, arguments: dict[str, Any]) -> Any:
    if operation == "editor_state":
        # Probe before any fallback stub is installed so the stub is never
        # mistaken for a real BlueprintTools.
        return mcp_editor_state()
    mode = mcp_blueprint.install()
    function = _operations().get(operation)
    if function is None:
        raise ValueError(f"Unknown editor operation: {operation}")
    mcp_blueprint.reset_records()
    try:
        try:
            value = function(**arguments)
        except ValueError as exc:
            records = mcp_blueprint.take_records()
            if (
                operation == "inspect_blueprint"
                and records
                and "has no graph named" in str(exc)
            ):
                # The requested graph cannot be confirmed missing when graphs are unreadable.
                return _attach(
                    {
                        "asset": arguments.get("asset_path"),
                        "graphs": [],
                        "graph_name": arguments.get("graph_name", ""),
                    },
                    records,
                    mode,
                )
            raise
        records = mcp_blueprint.take_records()
    finally:
        mcp_blueprint.uninstall()
    if operation in _BLUEPRINT_OPERATIONS or records:
        return _attach(value, records, mode)
    return value
