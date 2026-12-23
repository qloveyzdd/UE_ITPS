"""MCP-only DataAsset / Blueprint CDO property reads (design 6.1, 7).

CLI keeps ``runtime.data_assets`` and ``data_asset_values`` unchanged. This
module is wired only through ``mcp_dispatch`` so command-line Editor scans
keep their previous serialization, including opaque Struct address strings.

MCP responsibilities here:

- expand UStruct array elements when ``get_editor_property`` works for known
  field names (dir()-based discovery often misses them on TArray structs);
- mark values that still cannot be expanded as unavailable, never as an
  opaque ``<Struct ... 0x...>`` string pretending to be the value;
- read Actor / Blueprint CDOs when the asset is not a DataAsset, so
  properties such as ``Option.InteractionAbilityToGrant`` stay reachable.
"""
from __future__ import annotations

import re
from typing import Any

import unreal

from ue_editor_tools.data_asset_values import (
    editor_properties,
    references_from_serialized,
    serialize_value as _cli_serialize_value,
)
from .helpers import object_path as _object_path

_OPAQUE_STRUCT_RE = re.compile(r"<Struct\s+'[^']+'\s*\(0x[0-9A-Fa-f]+\)")

_STRUCT_FIELD_SEEDS = (
    "Ability",
    "AbilityLevel",
    "InputTag",
    "AbilityTag",
    "AbilityTagsToBlock",
    "AbilityTagsToCancel",
    "ActivationRequiredTags",
    "ActivationBlockedTags",
    "InteractionAbilityToGrant",
    "InteractableTarget",
    "InteractionWidgetClass",
    "TargetAbilitySystem",
    "TargetInteractionAbilityHandle",
    "Text",
    "SubText",
    "Tag",
    "Tags",
    "Name",
    "Value",
    "Class",
    "Level",
    "Handle",
    "Effect",
    "GameplayEffect",
    "AttributeSet",
    "SoftClass",
    "RowName",
    "Option",
    "Options",
    "InteractionOption",
)

_PROPERTY_ALIASES = {
    "interactionoption": ("Option", "Options", "InteractionOption"),
    "options": ("Option", "Options", "InteractionOption"),
    "option": ("Option", "Options", "InteractionOption"),
}


def _to_snake(name: str) -> str:
    out: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index and (
            name[index - 1].islower()
            or (index + 1 < len(name) and name[index + 1].islower())
        ):
            out.append("_")
        out.append(char.lower())
    return "".join(out)


def _struct_field_candidates(extra: list[str] | None = None) -> list[str]:
    names: list[str] = []
    seen: set[str] = set()
    for seed in list(_STRUCT_FIELD_SEEDS) + list(extra or []):
        for candidate in (seed, _to_snake(seed)):
            key = candidate.casefold()
            if key in seen or not candidate:
                continue
            seen.add(key)
            names.append(candidate)
    return names


def _read_named_property(value: Any, name: str) -> tuple[bool, Any]:
    if value is None:
        return False, None
    getter = getattr(value, "get_editor_property", None)
    if getter is not None:
        try:
            return True, getter(name)
        except Exception:
            pass
    try:
        attr = getattr(value, name)
    except Exception:
        return False, None
    if callable(attr):
        return False, None
    return True, attr


_TAG_EXPORT_RE = re.compile(r'TagName\s*=\s*"?([A-Za-z0-9_.]+)"?')

_CONTAINER_UNREADABLE_REASON = (
    "gameplay tag names inside this container are not exposed by the "
    "Unreal Python wrapper for this value"
)


def _clean_tag_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("<") or _OPAQUE_STRUCT_RE.search(text) or "(0x" in text:
        return None
    return text


def _gameplay_tag_name(tag: Any) -> str | None:
    """Read one GameplayTag's name, or None when no reliable name is exposed."""
    if tag is None:
        return None
    if isinstance(tag, str):
        return _clean_tag_text(tag)
    for name in ("tag_name", "TagName"):
        ok, item = _read_named_property(tag, name)
        if ok:
            text = _clean_tag_text(item)
            if text:
                return text
    export = getattr(tag, "export_text", None)
    if callable(export):
        try:
            text = str(export() or "")
        except Exception:
            text = ""
        match = _TAG_EXPORT_RE.search(text)
        if match:
            return match.group(1)
    library = getattr(unreal, "GameplayTagLibrary", None)
    for method_name in ("get_tag_name", "get_debug_string_from_gameplay_tag"):
        method = getattr(library, method_name, None) if library is not None else None
        if callable(method):
            try:
                text = _clean_tag_text(method(tag))
            except Exception:
                text = None
            if text:
                return text
    return None


def _serialize_tag_container_mcp(value: Any, cli: dict[str, Any]) -> dict[str, Any]:
    """Expand tags inside a GameplayTagContainer; never echo opaque addresses."""
    type_name = str(cli.get("type") or type(value).__name__)
    elements: list[Any] | None = None
    for name in ("gameplay_tags", "GameplayTags"):
        ok, item = _read_named_property(value, name)
        if ok and item is not None:
            try:
                elements = list(item)
                break
            except Exception:
                elements = None
    names: list[str] = []
    unread = 0
    if elements is not None:
        for element in elements:
            tag = _gameplay_tag_name(element)
            if tag:
                names.append(tag)
            else:
                unread += 1
    else:
        cli_tags = list(cli.get("tags") or [])
        for item in cli_tags:
            tag = _clean_tag_text(item) if isinstance(item, str) else None
            if tag:
                names.append(tag)
            else:
                unread += 1
    if unread:
        # Fallback: the container's own export text lists TagName entries.
        export = getattr(value, "export_text", None)
        if callable(export):
            try:
                text = str(export() or "")
            except Exception:
                text = ""
            exported = _TAG_EXPORT_RE.findall(text)
            expected = len(elements) if elements is not None else len(cli.get("tags") or [])
            if exported and len(exported) >= expected:
                names = list(exported)
                unread = 0
    names = sorted(set(names), key=str.casefold)
    if unread and not names:
        return {
            "kind": "unavailable",
            "type": type_name,
            "reason": _CONTAINER_UNREADABLE_REASON,
            "tag_count": unread,
        }
    out: dict[str, Any] = {
        "kind": "gameplay_tag_container",
        "type": type_name,
        "tags": names,
    }
    if unread:
        out["unavailable_count"] = unread
        out["unavailable_reason"] = _CONTAINER_UNREADABLE_REASON
    return out


def _drop_equal_case_duplicates(properties: dict[str, Any]) -> dict[str, Any]:
    """Drop PascalCase keys that duplicate a snake_case key with an equal value."""
    groups: dict[str, list[str]] = {}
    for name in properties:
        groups.setdefault(_to_snake(str(name)).casefold(), []).append(name)
    drop: set[str] = set()
    for names in groups.values():
        if len(names) < 2:
            continue
        snake_names = [n for n in names if n == _to_snake(n)]
        keep = snake_names[0] if snake_names else names[0]
        for other in names:
            if other != keep and properties[other] == properties[keep]:
                drop.add(other)
    if not drop:
        return properties
    return {name: item for name, item in properties.items() if name not in drop}


def _expand_struct_properties(value: Any) -> dict[str, Any]:
    """Return {name: raw_value} for struct fields Unreal Python can read."""
    discovered, _ = editor_properties(value)
    by_name = {name: item for name, item in discovered}
    if by_name:
        return by_name
    found: dict[str, Any] = {}
    for name in _struct_field_candidates():
        ok, item = _read_named_property(value, name)
        if ok:
            found[name] = item
    return found


def _unavailable_struct(type_name: str, *, reason: str) -> dict[str, Any]:
    return {
        "kind": "unavailable",
        "type": type_name,
        "reason": reason,
    }


def serialize_value_mcp(
    value: Any,
    *,
    max_depth: int,
    max_items: int,
    _depth: int = 0,
    _seen: set[int] | None = None,
) -> dict[str, Any]:
    """Serialize like CLI, but expand structs and never emit opaque addresses."""
    if value is None or isinstance(value, (bool, int, float, str, bytes)):
        return _cli_serialize_value(value, max_depth=max_depth, max_items=max_items)

    cli = _cli_serialize_value(value, max_depth=max_depth, max_items=max_items)
    kind = str(cli.get("kind") or "")
    if kind in {
        "primary_asset_id",
        "enum",
        "null",
        "boolean",
        "integer",
        "number",
        "string",
        "bytes",
    }:
        return cli

    if kind == "gameplay_tag_container":
        return _serialize_tag_container_mcp(value, cli)
    if kind == "gameplay_tag":
        if _clean_tag_text(cli.get("tag")) is None and str(cli.get("tag") or ""):
            name = _gameplay_tag_name(value)
            if name:
                cli = dict(cli, tag=name)
            else:
                return _unavailable_struct(
                    str(cli.get("type") or type(value).__name__),
                    reason="gameplay tag name is not exposed by the Unreal Python wrapper for this value",
                )
        return cli
    if kind == "object":
        return cli

    if _depth >= max_depth:
        return {"kind": "truncated", "type": type(value).__name__}


    seen = _seen if _seen is not None else set()
    identity = id(value)
    if identity in seen:
        return {"kind": "cycle", "type": type(value).__name__}
    seen.add(identity)
    try:
        type_name = type(value).__name__
        is_map = kind == "map" or isinstance(value, dict) or (
            callable(getattr(value, "items", None))
            and not isinstance(value, (list, tuple, set, frozenset, str, bytes))
            and type_name.casefold() not in {"array", "fixedarray", "set"}
        )
        if is_map:
            try:
                entries = list(value.items())
            except Exception:
                entries = []
            entries.sort(key=lambda item: str(item[0]).casefold())
            selected = entries[:max_items]
            return {
                "kind": "map",
                "type": type_name,
                "items": [
                    {
                        "key": serialize_value_mcp(
                            key,
                            max_depth=max_depth,
                            max_items=max_items,
                            _depth=_depth + 1,
                            _seen=seen,
                        ),
                        "value": serialize_value_mcp(
                            item,
                            max_depth=max_depth,
                            max_items=max_items,
                            _depth=_depth + 1,
                            _seen=seen,
                        ),
                    }
                    for key, item in selected
                ],
                "truncated_count": max(0, len(entries) - len(selected)),
            }
        is_builtin_collection = isinstance(value, (list, tuple, set, frozenset))
        is_sequence_wrapper = (
            not hasattr(value, "get_editor_property")
            and hasattr(value, "__iter__")
            and hasattr(value, "__len__")
            and not isinstance(value, (str, bytes, dict))
        )
        is_unreal_array = type_name in {"Array", "Set", "FixedArray"} or (
            hasattr(value, "__iter__")
            and hasattr(value, "__len__")
            and not hasattr(value, "get_path_name")
            and type_name.casefold() in {"array", "fixedarray"}
        )
        if is_builtin_collection or is_sequence_wrapper or is_unreal_array:
            try:
                items = list(value)
            except Exception:
                items = []
            if isinstance(value, (set, frozenset)):
                items.sort(key=lambda item: str(item).casefold())
            selected = items[:max_items]
            return {
                "kind": "array",
                "type": type_name,
                "items": [
                    serialize_value_mcp(
                        item,
                        max_depth=max_depth,
                        max_items=max_items,
                        _depth=_depth + 1,
                        _seen=seen,
                    )
                    for item in selected
                ],
                "truncated_count": max(0, len(items) - len(selected)),
            }

        if kind == "struct" or hasattr(value, "get_editor_property"):
            fields = _expand_struct_properties(value)
            if fields:
                serialized_fields = _drop_equal_case_duplicates(
                    {
                        name: serialize_value_mcp(
                            fields[name],
                            max_depth=max_depth,
                            max_items=max_items,
                            _depth=_depth + 1,
                            _seen=seen,
                        )
                        for name in fields
                    }
                )
                selected_names = sorted(serialized_fields, key=str.casefold)[:max_items]
                return {
                    "kind": "struct",
                    "type": type_name,
                    "properties": {
                        name: serialized_fields[name] for name in selected_names
                    },
                    "truncated_count": max(0, len(serialized_fields) - len(selected_names)),
                }
            text = str(value)
            if _OPAQUE_STRUCT_RE.search(text) or kind in {"text", "struct"}:
                return _unavailable_struct(
                    type_name,
                    reason=(
                        "struct fields are not exposed by the Unreal Python wrapper "
                        "for this value"
                    ),
                )

        if kind == "text":
            text = str(cli.get("value") or "")
            if _OPAQUE_STRUCT_RE.search(text):
                return _unavailable_struct(
                    str(cli.get("type") or type_name),
                    reason=(
                        "struct fields are not exposed by the Unreal Python wrapper "
                        "for this value"
                    ),
                )
        return cli
    finally:
        seen.discard(identity)


def _serialize_property_rows(
    properties: list[tuple[str, Any]],
    baseline_by_name: dict[str, Any],
    *,
    baseline_available: bool,
    max_depth: int,
    max_items: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    observed: list[dict[str, Any]] = []
    deltas: list[dict[str, Any]] = []
    for name, value in properties:
        serialized = serialize_value_mcp(
            value, max_depth=max_depth, max_items=max_items
        )
        serialized = _drop_equal_case_duplicates_deep(serialized)
        if not baseline_available:
            comparison = "baseline_unavailable"
        elif name not in baseline_by_name:
            comparison = "baseline_property_missing"
        else:
            baseline = _drop_equal_case_duplicates_deep(
                serialize_value_mcp(
                    baseline_by_name[name], max_depth=max_depth, max_items=max_items
                )
            )
            comparison = (
                "matches_default" if serialized == baseline else "differs_from_default"
            )
        row = {
            "name": name,
            "path": name,
            "value_kind": str(serialized.get("kind", "unknown")),
            "value": serialized,
            "references": references_from_serialized(serialized),
            "comparison": comparison,
        }
        observed.append(row)
        if comparison in {"differs_from_default", "baseline_property_missing"}:
            deltas.append(row)
    observed.sort(key=lambda item: str(item["path"]).casefold())
    deltas.sort(key=lambda item: str(item["path"]).casefold())
    return observed, deltas


def _drop_equal_case_duplicates_deep(value: Any) -> Any:
    if isinstance(value, dict):
        value = {k: _drop_equal_case_duplicates_deep(v) for k, v in value.items()}
        if value.get("kind") == "struct" and isinstance(value.get("properties"), dict):
            value = dict(value, properties=_drop_equal_case_duplicates(value["properties"]))
        return value
    if isinstance(value, list):
        return [_drop_equal_case_duplicates_deep(v) for v in value]
    return value


def _blueprint_parent_class(asset: Any) -> Any:
    try:
        parent = asset.get_editor_property("parent_class")
        if parent is not None:
            return parent
    except Exception:
        pass
    library = getattr(unreal, "BlueprintEditorLibrary", None)
    method = (
        getattr(library, "get_blueprint_parent_class", None)
        if library is not None
        else None
    )
    if method is None:
        return None
    try:
        return method(asset)
    except Exception:
        return None


def _resolve_property_names(
    source: Any, requested: list[str]
) -> tuple[list[str], list[str]]:
    """Map requested names to readable names; return (resolved, still_missing)."""
    resolved: list[str] = []
    missing: list[str] = []
    seen: set[str] = set()
    for name in requested:
        ok, _ = _read_named_property(source, name)
        if ok:
            key = name.casefold()
            if key not in seen:
                seen.add(key)
                resolved.append(name)
            continue
        aliases = _PROPERTY_ALIASES.get(name.casefold(), ())
        aliased = False
        for alias in aliases:
            ok, _ = _read_named_property(source, alias)
            if ok:
                key = alias.casefold()
                if key not in seen:
                    seen.add(key)
                    resolved.append(alias)
                aliased = True
                break
        if not aliased:
            missing.append(name)
    return resolved, missing


def inspect_data_asset_mcp(
    asset_path: str,
    property_names: list[str],
    max_depth: int = 3,
    max_items: int = 200,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    asset = unreal.load_asset(asset_path)
    if asset is None:
        raise ValueError("Asset does not exist: " + asset_path)
    object_path = str(asset.get_path_name())
    package = object_path.split(".", 1)[0]
    source = asset
    source_kind = "data_asset"
    generated_class = None
    baseline = None
    baseline_kind = "class_cdo"

    if isinstance(source, unreal.DataAsset):
        source_kind = "data_asset"
        try:
            baseline = unreal.get_default_object(source.get_class())
        except Exception:
            baseline = None
    elif hasattr(asset, "generated_class"):
        generated_class = asset.generated_class()
        if generated_class is None:
            raise ValueError(
                "Asset is not a DataAsset or Blueprint with a generated class: "
                + asset_path
            )
        source = unreal.get_default_object(generated_class)
        if source is None:
            raise ValueError("Blueprint CDO could not be resolved: " + asset_path)
        if isinstance(source, unreal.DataAsset):
            source_kind = "blueprint_cdo"
            baseline_kind = "parent_cdo"
        else:
            source_kind = "actor_blueprint_cdo"
            baseline_kind = "parent_cdo"
        parent_class = _blueprint_parent_class(asset)
        if parent_class is not None:
            try:
                baseline = unreal.get_default_object(parent_class)
            except Exception:
                baseline = None
    else:
        raise ValueError("Asset is not a DataAsset or Blueprint: " + asset_path)

    resolved_names, missing = _resolve_property_names(source, property_names)
    properties: list[tuple[str, Any]] = []
    for name in resolved_names:
        ok, value = _read_named_property(source, name)
        if ok:
            properties.append((name, value))
    baseline_properties: list[tuple[str, Any]] = []
    if baseline is not None and resolved_names:
        for name in resolved_names:
            ok, value = _read_named_property(baseline, name)
            if ok:
                baseline_properties.append((name, value))
    observed_rows, delta_rows = _serialize_property_rows(
        properties,
        dict(baseline_properties),
        baseline_available=baseline is not None,
        max_depth=max_depth,
        max_items=max_items,
    )
    problems: list[dict[str, Any]] = [
        {
            "severity": "warning",
            "code": "data-asset-property-not-found",
            "asset": package,
            "property": name,
            "message": (
                "Editor-visible property was not found on "
                + source_kind
                + ": "
                + name
            ),
        }
        for name in missing
    ]
    if baseline is None:
        problems.append(
            {
                "severity": "warning",
                "code": "data-asset-baseline-unavailable",
                "asset": package,
                "message": (
                    "Class or parent default object could not be resolved; "
                    "no property deltas were emitted."
                ),
            }
        )
    return (
        {
            "asset": package,
            "object_path": object_path,
            "source_kind": source_kind,
            "source_object_path": _object_path(source, fallback_to_string=False),
            "asset_class": _object_path(source.get_class(), fallback_to_string=False),
            "generated_class": _object_path(generated_class, fallback_to_string=False),
            "baseline_kind": baseline_kind,
            "baseline_object_path": _object_path(baseline, fallback_to_string=False),
            "baseline_class": (
                _object_path(baseline.get_class(), fallback_to_string=False)
                if baseline is not None
                else None
            ),
            "observed_property_count": len(observed_rows),
            "observed_properties": observed_rows,
            "property_count": len(delta_rows),
            "properties": delta_rows,
        },
        problems,
    )


def scan_data_assets_batch(
    asset_paths: list[str],
    property_names: list[str],
    max_depth: int = 3,
    max_items: int = 200,
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    for asset_path in asset_paths:
        try:
            item, item_problems = inspect_data_asset_mcp(
                asset_path,
                property_names=property_names,
                max_depth=max_depth,
                max_items=max_items,
            )
            items.append(item)
            problems.extend(item_problems)
        except Exception as exc:
            problems.append(
                {
                    "severity": "warning",
                    "code": "data-asset-scan-failed",
                    "asset": asset_path,
                    "message": str(exc),
                }
            )
    items.sort(key=lambda item: str(item["asset"]).casefold())
    return {"items": items, "problems": problems}
