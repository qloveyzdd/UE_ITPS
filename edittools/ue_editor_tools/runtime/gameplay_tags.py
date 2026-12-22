from __future__ import annotations

import json
from typing import Any

import unreal


TOOLSET = "GameplayTagsToolset.GameplayTagsToolset"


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
        getter = getattr(result, f"get_editor_property", None)
        if getter is not None:
            try:
                return getter(name)
            except Exception:
                continue
    return None


def _execute(tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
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
        raise RuntimeError(
            f"Tool did not complete synchronously: {TOOLSET}.{tool_name}"
        )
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


def list_gameplay_tags(
    parent_tag: str = "", include_info: bool = False
) -> dict[str, Any]:
    tags = [
        str(value)
        for value in _execute("ListTags", {"parentTag": parent_tag})["returnValue"]
    ]
    tags.sort(key=str.casefold)
    infos: list[dict[str, Any]] = []
    if include_info:
        for tag in tags:
            info = _execute("GetTagInfo", {"tagName": tag})["returnValue"]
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
        for value in _execute("FindReferencersByTag", {"tagName": tag})["returnValue"]
    ]
    return {"tag": tag, "referencers": sorted(set(referencers), key=str.casefold)}


def find_tag_referencers_batch(tags: list[str]) -> dict[str, Any]:
    return {
        "items": [
            find_tag_referencers(tag) for tag in sorted(set(tags), key=str.casefold)
        ]
    }
