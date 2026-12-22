"""Editor capability probing (design 6.1).

Detect what the live Editor can do before choosing an implementation.
`hasattr` alone is not enough: Blueprint scanning imports
`editor_toolset.toolsets.blueprint`, which is absent on some engine builds
that still expose unrelated `unreal.BlueprintGraphEditor` symbols.
"""
from __future__ import annotations

from typing import Any


def _try_import_blueprint_tools() -> tuple[bool, str | None]:
    try:
        import editor_toolset.toolsets.blueprint as _blueprint_tools  # noqa: F401
    except Exception as exc:  # noqa: BLE001 - any import failure is a capability miss
        return False, f"{type(exc).__name__}: {exc}"
    return True, None


def _toolset_registry_available() -> bool:
    try:
        import unreal
    except Exception:
        return False
    return hasattr(unreal, "ToolsetRegistry")


def _gameplay_tags_toolset_available() -> bool:
    try:
        import unreal
    except Exception:
        return False
    if not hasattr(unreal, "ToolsetRegistry"):
        return False
    if not hasattr(unreal, "GameplayTagsToolset"):
        # Class may be absent even when the toolset name is registered.
        # Still try the registry probe below.
        pass
    try:
        return bool(
            unreal.ToolsetRegistry.is_toolset_registered(
                "GameplayTagsToolset.GameplayTagsToolset"
            )
        )
    except Exception:
        return False


def _asset_registry_available() -> bool:
    try:
        import unreal
    except Exception:
        return False
    return hasattr(unreal, "AssetRegistryHelpers")


def probe_capabilities() -> dict[str, Any]:
    """Return capability flags for the current Editor Python environment.

    Safe to call inside the Editor. Each flag is a boolean; `details` carries
    import/registration reasons so callers can mark fields unavailable instead
    of pretending an empty result means "nothing exists".
    """
    blueprint_ok, blueprint_reason = _try_import_blueprint_tools()
    try:
        import unreal

        engine_version = str(unreal.SystemLibrary.get_engine_version())
        hasattr_toolset_registry = hasattr(unreal, "ToolsetRegistry")
        hasattr_gameplay_tags = hasattr(unreal, "GameplayTagsToolset")
        hasattr_blueprint_graph_editor = hasattr(unreal, "BlueprintGraphEditor")
    except Exception as exc:  # noqa: BLE001
        return {
            "toolset_registry": False,
            "gameplay_tags_toolset": False,
            "blueprint_graph_editor": False,
            "blueprint_tools": False,
            "asset_registry": False,
            "details": {
                "unreal_import_error": f"{type(exc).__name__}: {exc}",
            },
        }

    tags_ok = _gameplay_tags_toolset_available()
    registry_ok = _asset_registry_available()
    return {
        # Legacy hasattr flags (kept for callers that already read them).
        "toolset_registry": hasattr_toolset_registry,
        "gameplay_tags_toolset": tags_ok,
        "blueprint_graph_editor": hasattr_blueprint_graph_editor,
        # M4 capability flags used by the adapter.
        "blueprint_tools": blueprint_ok,
        "asset_registry": registry_ok,
        "details": {
            "engine_version": engine_version,
            "hasattr_toolset_registry": hasattr_toolset_registry,
            "hasattr_gameplay_tags_toolset": hasattr_gameplay_tags,
            "hasattr_blueprint_graph_editor": hasattr_blueprint_graph_editor,
            "blueprint_tools_importable": blueprint_ok,
            "blueprint_tools_import_error": blueprint_reason,
            "gameplay_tags_toolset_registered": tags_ok,
            "asset_registry_available": registry_ok,
        },
    }


def kind_support(capabilities: dict[str, Any]) -> dict[str, str]:
    """Map ue_editor_assets kinds to full / partial / unsupported.

    `partial` means the scan can run via built-in Unreal Python fallbacks, but
    some fields (graphs/nodes) may be marked unavailable.
    """
    caps = capabilities or {}
    has_registry = bool(caps.get("asset_registry", True))
    has_blueprint_tools = bool(caps.get("blueprint_tools"))
    support: dict[str, str] = {}
    for kind in (
        "asset_graph",
        "data_table",
        "data_asset",
        "primary_assets",
    ):
        support[kind] = "full" if has_registry else "unsupported"
    for kind in (
        "blueprint",
        "blueprint_references",
        "blueprint_structure",
    ):
        if has_blueprint_tools:
            support[kind] = "full"
        elif has_registry:
            support[kind] = "partial"
        else:
            support[kind] = "unsupported"
    # Level actors: world/actor listing does not need BlueprintTools; Level
    # Blueprint graphs are partial without it.
    support["level_actors"] = "full" if has_blueprint_tools else "partial"
    return support
