"""MCP-side Editor session selection and live scan helpers (design 3.6, 6, 6.1)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from .paths import install_import_paths

install_import_paths()

from ue_editor_tools.cli import (  # noqa: E402
    READ_ONLY_BOUNDARIES,
    append_dirty_package_warning,
)
from ue_editor_tools.content_scanner import (  # noqa: E402
    find_blueprint_references,
    scan_asset_graph,
    scan_blueprint_structures,
    scan_data_assets,
    scan_data_tables,
)
from ue_editor_tools.contracts import result_document  # noqa: E402
from ue_editor_tools.project_context import resolve_project_context  # noqa: E402
from ue_editor_tools.remote_client import (  # noqa: E402
    EditorConnectionError,
    EditorSession,
    discover_sessions,
    editor_identity,
)
from ue_editor_tools.runtime.capabilities import kind_support  # noqa: E402
from ue_editor_tools.scanner import scan_gameplay_messages  # noqa: E402

from .editor_runtime import apply_unavailable_records, mcp_session_factory
from .errors import ToolInputError

EDITOR_KINDS = (
    "blueprint",
    "blueprint_references",
    "blueprint_structure",
    "asset_graph",
    "data_table",
    "data_asset",
    "primary_assets",
    "level_actors",
)

KIND_SCHEMA = {
    "blueprint": "ue_editor_inspect_blueprint",
    "blueprint_references": "ue_editor_find_blueprint_references",
    "blueprint_structure": "ue_editor_scan_blueprint_structure",
    "asset_graph": "ue_editor_export_asset_graph",
    "data_table": "ue_editor_scan_data_tables",
    "data_asset": "ue_editor_scan_data_assets",
    "primary_assets": "ue_editor_scan_primary_assets",
    "level_actors": "ue_editor_scan_level_actors",
}

KIND_RESPONSIBILITY = {
    "blueprint": "Read Blueprint graphs, nodes, pins, values, types, and direct pin connections.",
    "blueprint_references": "Find Blueprint nodes and fields that reference requested C++ or Editor symbols.",
    "blueprint_structure": "Scan Blueprint type structure, graphs, variables, interfaces, and direct references.",
    "asset_graph": "Export project content assets and direct Asset Registry dependency categories.",
    "data_table": "Scan DataTable row structures, row identities, and typed path or tag references.",
    "data_asset": "Scan explicitly selected DataAsset properties and persistable semantic references.",
    "primary_assets": "Read resolved Primary Asset identifiers and types from active Asset Registry tags.",
    "level_actors": "Read the currently loaded Editor world, Level Blueprint, Actor instances, components, and common instance properties.",
}


def _normalize_project_root(value: str | Path) -> str:
    return str(value).replace(chr(92), "/").rstrip("/").casefold()


def matching_sessions(
    project_file: Path,
    *,
    timeout: float = 3.0,
    engine_root: str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Discover Editor sessions whose project_root matches the .uproject."""
    try:
        context = resolve_project_context(str(project_file), engine_root)
    except (OSError, ValueError) as exc:
        raise ToolInputError(
            f"cannot resolve project/engine for Editor discovery: {exc}",
            kind="input",
            code="editor-unavailable",
            hint="Pass a valid .uproject, or set --engine-root when EngineAssociation cannot be resolved.",
        ) from exc
    try:
        sessions = discover_sessions(context.engine_root, timeout)
    except (OSError, RuntimeError, EditorConnectionError) as exc:
        raise ToolInputError(
            str(exc),
            kind="input",
            code="editor-unavailable",
            hint=(
                "Enable Python Remote Execution in Project Settings > Plugins > Python, "
                "keep the Editor running, then retry; or pass saved editor_evidence JSON to ue_graph_build."
            ),
        ) from exc
    expected = _normalize_project_root(context.project_root)
    matched = [
        item
        for item in sessions
        if _normalize_project_root(str(item.get("project_root", ""))) == expected
    ]
    meta = {
        "engine_root": str(context.engine_root).replace(chr(92), "/"),
        "engine_version": context.engine_version,
        "project_root": str(context.project_root).replace(chr(92), "/"),
        "discovered": len(sessions),
        "matched": len(matched),
    }
    return matched, meta


def resolve_node_id(
    project_file: Path,
    node_id: str | None,
    *,
    timeout: float = 3.0,
) -> str:
    """Pick the Editor session for a project.

    One matching session may be chosen automatically. Several matches require an
    explicit node_id (never silently pick). Zero matches → editor-unavailable.
    """
    matched, meta = matching_sessions(project_file, timeout=timeout)
    if not matched:
        raise ToolInputError(
            "No Editor sessions matching the project responded before the timeout.",
            kind="input",
            code="editor-unavailable",
            hint=(
                "Open the project in Unreal Editor, enable Python Remote Execution, "
                "then retry. Offline C++/config tools do not need an Editor."
            ),
        )
    if node_id:
        selected = [item for item in matched if str(item.get("node_id")) == node_id]
        if not selected:
            candidates = [
                {
                    "node_id": item.get("node_id"),
                    "project_root": item.get("project_root"),
                    "engine_version": item.get("engine_version"),
                }
                for item in matched
            ]
            raise ToolInputError(
                f"node_id {node_id!r} is not among the Editor sessions matching this project",
                kind="argument",
                code="argument-error",
                hint="candidates: " + json.dumps(candidates, ensure_ascii=False),
            )
        return str(selected[0]["node_id"])
    if len(matched) > 1:
        candidates = [
            {
                "node_id": item.get("node_id"),
                "project_root": item.get("project_root"),
                "engine_version": item.get("engine_version"),
            }
            for item in matched
        ]
        raise ToolInputError(
            f"{len(matched)} Editor sessions match this project; pass node_id explicitly",
            kind="argument",
            code="argument-error",
            hint="candidates: " + json.dumps(candidates, ensure_ascii=False),
        )
    return str(matched[0]["node_id"])


def _as_list(value: str | Sequence[str] | None) -> list[str] | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value if str(item)]



def _normalize_editor_asset_path(value: str | None) -> str:
    """Normalize an Editor asset / world path for equality checks."""
    if not value:
        return ""
    path = str(value).replace('\\', "/").strip()
    if "/" in path:
        head, tail = path.rsplit("/", 1)
        if "." in tail:
            tail = tail.split(".", 1)[0]
            path = (head + "/" + tail) if head else tail
    return path.rstrip("/").casefold()


def _editor_paths_match(requested: str | None, loaded: str | None) -> bool:
    left = _normalize_editor_asset_path(requested)
    right = _normalize_editor_asset_path(loaded)
    return bool(left) and left == right


def _mark_level_actors_mismatch(
    document: dict[str, Any],
    *,
    requested_asset: str,
    loaded_world: str | None,
) -> None:
    """Record that level_actors answered for a different loaded world.

    The scan never loads maps; a mismatched request must not look like an
    empty level or a successful read of the requested asset (design 6.1).
    """
    engine_version = (document.get("editor_state") or {}).get("engine_version") or (
        (document.get("editor") or {}).get("engine_version")
    )
    reason = (
        "level_actors reads the currently loaded Editor world only; "
        "requested map " + str(requested_asset) + " is not the loaded world "
        + str(loaded_world or "(none)") + ". Open that map in the Editor and retry; "
        "the tool does not load or open maps."
    )
    unavailable = dict(document.get("unavailable") or {})
    unavailable["level_actors"] = {
        "requested_asset": requested_asset,
        "loaded_world": loaded_world,
        "reason": reason,
        "engine_version": engine_version,
    }
    document["unavailable"] = unavailable
    document["actors"] = []
    document["actor_count"] = 0
    document["available_actor_count"] = 0
    validation = dict(document.get("validation") or {})
    if validation.get("status") == "ok" or not validation.get("status"):
        validation["status"] = "warning"
    problems = list(validation.get("problems") or [])
    problems.append(
        {
            "severity": "warning",
            "code": "level-actors-world-mismatch",
            "message": reason,
            "asset": requested_asset,
        }
    )
    validation["problems"] = problems
    validation["problem_count"] = len(problems)
    document["validation"] = validation


def _mark_data_asset_unavailable(
    document: dict[str, Any],
    problems: Sequence[Mapping[str, Any]],
) -> None:
    """Mark DataAssets / properties that could not be read as unavailable.

    A failed asset scan leaves no data_assets entry, and a missing property
    leaves an asset entry without that property; without a mark both look
    like "there is nothing here". Successful reads with no properties are
    left as they are.
    """
    state = document.get("editor_state") or {}
    engine_version = state.get("engine_version") or (document.get("editor") or {}).get(
        "engine_version"
    )
    failed: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for problem in problems:
        if not isinstance(problem, Mapping):
            continue
        code = problem.get("code")
        if code == "data-asset-scan-failed":
            failed.append(
                {
                    "asset": problem.get("asset"),
                    "reason": problem.get("message")
                    or "DataAsset could not be loaded or read",
                    "engine_version": engine_version,
                }
            )
        elif code == "data-asset-property-not-found":
            missing.append(
                {
                    "asset": problem.get("asset"),
                    "property": problem.get("property"),
                    "reason": problem.get("message")
                    or "property not found on this DataAsset",
                    "engine_version": engine_version,
                }
            )
    if not failed and not missing:
        return
    unavailable = document.get("unavailable")
    unavailable = dict(unavailable) if isinstance(unavailable, dict) else {}
    if failed:
        unavailable["data_assets"] = failed
    if missing:
        unavailable["properties"] = missing
    document["unavailable"] = unavailable


# Errors raised by the Editor-side operation itself (the Editor answered).
# They arrive as EditorConnectionError whose text is the remote traceback.
_EDITOR_INPUT_ERRORS: tuple[tuple[str, str, str], ...] = (
    (
        "Blueprint asset does not exist or could not be loaded:",
        "asset-not-found",
        "Check the asset path, for example with ue_editor_assets kind=blueprint_structure.",
    ),
    (
        "Asset is not a Blueprint:",
        "asset-not-blueprint",
        "Pass a Blueprint asset path.",
    ),
    (
        "has no graph named",
        "graph-not-found",
        "Omit graph to read every graph of the Blueprint.",
    ),
)


def _remote_exception_line(message: str) -> str | None:
    """Last exception line of a remote traceback, or None if not a traceback."""
    if "Traceback (most recent call last)" not in message:
        return None
    lines = [line.strip() for line in message.strip().splitlines() if line.strip()]
    return lines[-1] if lines else None


def _editor_call_error(exc: BaseException) -> ToolInputError:
    """Map an Editor call failure.

    Connection problems stay editor-unavailable. An error raised inside the
    Editor by the requested read (missing asset, missing graph, bad input) is
    an input error with a short message, not editor-unavailable.
    """
    message = str(exc)
    remote_line = _remote_exception_line(message)
    probe = remote_line or message
    for marker, code, hint in _EDITOR_INPUT_ERRORS:
        if marker in probe:
            text = probe.split(": ", 1)[1] if probe.startswith("ValueError: ") else probe
            return ToolInputError(text, kind="input", code=code, hint=hint)
    probe_lower = probe.casefold()
    if (
        "stale path" in probe_lower
        or (
            "no module named" in probe_lower
            and "ue_editor_tools" in probe_lower
        )
    ):
        return ToolInputError(
            probe[:500],
            kind="input",
            code="editor-stale-module",
            hint=(
                "The Editor process still has ue_editor_tools loaded from a deleted or different "
                "checkout. Restart the Unreal Editor, then retry with the current repository."
            ),
        )
    if remote_line is not None:
        # The Editor ran the command and it failed for another reason.
        return ToolInputError(
            f"Editor read failed: {remote_line}"[:300],
            kind="input",
            code="editor-read-failed",
            hint="The Editor is connected; the requested read raised an error inside the Editor.",
        )
    return ToolInputError(
        message,
        kind="input",
        code="editor-unavailable",
        hint=(
            "Enable Python Remote Execution in Project Settings > Plugins > Python, "
            "keep the Editor running, then retry."
        ),
    )


def _unsupported_kinds_error(
    kind: str,
    support: Mapping[str, str],
    capabilities: Mapping[str, Any],
) -> ToolInputError:
    available = sorted(name for name, level in support.items() if level != "unsupported")
    details = capabilities.get("details") or {}
    engine_version = details.get("engine_version") or capabilities.get("engine_version")
    return ToolInputError(
        f"kind {kind!r} is not supported by this Editor "
        f"(engine_version={engine_version!r})",
        kind="input",
        code="unsupported-engine-version",
        hint="available kinds: " + (", ".join(available) if available else "(none)"),
    )


def _mark_partial_unavailable(
    document: dict[str, Any],
    *,
    kind: str,
    capabilities: Mapping[str, Any],
    support_level: str,
) -> None:
    if support_level != "partial":
        return
    details = capabilities.get("details") or {}
    engine_version = (
        details.get("engine_version")
        or (document.get("editor_state") or {}).get("engine_version")
    )
    reason = details.get("blueprint_tools_import_error") or (
        "editor_toolset.toolsets.blueprint is not importable; "
        "using built-in Unreal Python fallbacks"
    )
    unavailable = dict(document.get("unavailable") or {})
    unavailable["blueprint_tools"] = {
        "reason": reason,
        "engine_version": engine_version,
        "kind": kind,
        "support": support_level,
    }
    document["unavailable"] = unavailable


def run_editor_kind(
    *,
    project_file: Path,
    kind: str,
    node_id: str | None = None,
    asset: str | Sequence[str] | None = None,
    target: str | Sequence[str] | None = None,
    root: str | Sequence[str] | None = None,
    class_name: str | Sequence[str] | None = None,
    graph: str | None = None,
    property_name: str | Sequence[str] | None = None,
    include_values: bool = False,
    max_actors: int | None = None,
    timeout: float = 3.0,
    session_factory: Callable[..., Any] | None = None,
    invoke_hook: Callable[[Any, str, dict[str, Any] | None], Any] | None = None,
) -> dict[str, Any]:
    """Run one ue_editor_assets kind and return a CLI-shaped result document."""
    if kind not in EDITOR_KINDS:
        raise ToolInputError(
            f"unknown kind: {kind}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(EDITOR_KINDS),
        )

    selected = resolve_node_id(project_file, node_id, timeout=timeout)
    records: list[dict[str, Any]] = []
    factory = mcp_session_factory(
        session_factory or (lambda nid: EditorSession(nid, discovery_timeout=timeout)),
        records,
    )

    try:
        with factory(selected) as session:
            invoke = invoke_hook or (lambda s, op, args=None: s.invoke(op, args or {}))
            state = invoke(session, "editor_state", {})
            if not isinstance(state, dict):
                raise ToolInputError(
                    "editor_state returned a non-object result",
                    kind="input",
                    code="editor-unavailable",
                )
            capabilities = dict(state.get("capabilities") or {})
            support = kind_support(capabilities)
            level = support.get(kind, "unsupported")
            if level == "unsupported":
                raise _unsupported_kinds_error(kind, support, capabilities)

            assets = _as_list(asset)
            roots = _as_list(root)
            targets = _as_list(target)
            classes = _as_list(class_name)
            properties = _as_list(property_name)

            if kind == "blueprint":
                if not assets or len(assets) != 1:
                    raise ToolInputError(
                        "kind=blueprint requires a single asset path",
                        kind="argument",
                        code="argument-error",
                        hint="Pass asset=/Game/Path/To/Blueprint",
                    )
                facts = invoke(
                    session,
                    "inspect_blueprint",
                    {
                        "asset_path": assets[0],
                        "graph_name": graph or "",
                        "title_filter": "",
                        "max_nodes": 0,
                    },
                )
                facts = {"editor_state": state, **facts}
            elif kind == "blueprint_references":
                if not targets:
                    raise ToolInputError(
                        "kind=blueprint_references requires target",
                        kind="argument",
                        code="argument-error",
                    )
                facts = find_blueprint_references(
                    session,
                    targets=targets,
                    roots=roots,
                    assets=assets,
                )
            elif kind == "blueprint_structure":
                facts = scan_blueprint_structures(
                    session, roots=roots, assets=assets
                )
            elif kind == "asset_graph":
                facts = scan_asset_graph(
                    session,
                    roots=roots,
                    assets=assets,
                    class_names=classes,
                )
            elif kind == "data_table":
                facts = scan_data_tables(
                    session,
                    roots=roots,
                    assets=assets,
                    include_values=include_values,
                )
            elif kind == "data_asset":
                if not assets:
                    raise ToolInputError(
                        "kind=data_asset requires asset",
                        kind="argument",
                        code="argument-error",
                    )
                if not properties:
                    raise ToolInputError(
                        "kind=data_asset requires property",
                        kind="argument",
                        code="argument-error",
                    )
                facts = scan_data_assets(
                    session,
                    assets=assets,
                    property_names=properties,
                )
            elif kind == "primary_assets":
                facts = invoke(session, "inspect_primary_assets", {})
                facts = {"editor_state": state, **facts}
            else:  # level_actors
                facts = invoke(
                    session,
                    "scan_level_actors",
                    {
                        "actor_class": (classes[0] if classes else ""),
                        "max_actors": int(max_actors or 0),
                        "include_components": True,
                    },
                )
                facts = {"editor_state": state, **facts}
                # asset selects which map the caller asked about. The scan only
                # reads the currently loaded world and never opens another map.
                if assets:
                    world = facts.get("world") or {}
                    loaded = None
                    if isinstance(world, dict):
                        loaded = world.get("object_path") or world.get("package")
                    requested = assets[0]
                    if not _editor_paths_match(requested, loaded):
                        facts["_level_actors_mismatch"] = {
                            "requested_asset": requested,
                            "loaded_world": loaded,
                        }
                        facts["actors"] = []
                        facts["actor_count"] = 0
                        facts["available_actor_count"] = 0

            editor = editor_identity(session.node or {"node_id": selected})
    except ToolInputError:
        raise
    except (OSError, RuntimeError, ValueError, EditorConnectionError) as exc:
        raise _editor_call_error(exc) from exc

    if not isinstance(facts, dict):
        raise ToolInputError(
            f"Editor kind {kind} returned a non-object result",
            kind="input",
            code="editor-unavailable",
        )

    level_mismatch = facts.pop("_level_actors_mismatch", None)
    problems = list(facts.pop("problems", []) or [])
    editor_state = facts.get("editor_state") or state
    append_dirty_package_warning(
        problems,
        editor_state.get("dirty_packages", []),
        "Editor facts reflect live state.",
    )
    document = result_document(
        KIND_SCHEMA[kind],
        {
            "editor": editor,
            "evidence_source": "editor_live",
            "kind": kind,
            **facts,
        },
        problems,
        responsibility=KIND_RESPONSIBILITY[kind],
        boundaries=READ_ONLY_BOUNDARIES
        + [
            "MCP compact output locates Editor facts to asset / graph / node / property when reliable.",
            "Binary assets do not expose source line numbers.",
        ],
    )
    _mark_partial_unavailable(
        document,
        kind=kind,
        capabilities=capabilities,
        support_level=level,
    )
    apply_unavailable_records(document, records)
    if kind == "data_asset":
        _mark_data_asset_unavailable(document, problems)
    if kind == "level_actors" and isinstance(level_mismatch, dict):
        _mark_level_actors_mismatch(
            document,
            requested_asset=str(level_mismatch.get("requested_asset") or ""),
            loaded_world=level_mismatch.get("loaded_world"),
        )
    document["capabilities"] = {
        "support": level,
        "kinds": support,
        "flags": {
            key: capabilities.get(key)
            for key in (
                "blueprint_tools",
                "asset_registry",
                "toolset_registry",
                "gameplay_tags_toolset",
            )
            if key in capabilities
        },
    }
    return document


def run_editor_message_scan(
    *,
    project_file: Path,
    node_id: str | None = None,
    roots: Sequence[str] | None = None,
    assets: Sequence[str] | None = None,
    tags: Sequence[str] | None = None,
    timeout: float = 3.0,
    session_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Scan Blueprint Gameplay Messages in a live Editor (for ue_message_flow)."""
    selected = resolve_node_id(project_file, node_id, timeout=timeout)
    records: list[dict[str, Any]] = []
    factory = mcp_session_factory(
        session_factory or (lambda nid: EditorSession(nid, discovery_timeout=timeout)),
        records,
    )
    try:
        with factory(selected) as session:
            state = session.invoke("editor_state")
            capabilities = dict((state or {}).get("capabilities") or {})
            if not capabilities.get("blueprint_tools") and not capabilities.get(
                "asset_registry", True
            ):
                raise _unsupported_kinds_error(
                    "blueprint",
                    kind_support(capabilities),
                    capabilities,
                )
            facts = scan_gameplay_messages(
                session,
                roots=list(roots) if roots else None,
                assets=list(assets) if assets else None,
                tags=list(tags) if tags else None,
                include_referencers=False,
            )
            editor = editor_identity(session.node or {"node_id": selected})
    except ToolInputError:
        raise
    except (OSError, RuntimeError, ValueError, EditorConnectionError) as exc:
        raise ToolInputError(
            str(exc),
            kind="input",
            code="editor-unavailable",
            hint=(
                "Enable Python Remote Execution in Project Settings > Plugins > Python, "
                "keep the Editor running, then retry; offline C++ message sites remain available."
            ),
        ) from exc

    problems = list(facts.pop("problems", []) or [])
    append_dirty_package_warning(
        problems,
        facts.get("editor_state", {}).get("dirty_packages", []),
        "the scan reflects live state.",
    )
    document = result_document(
        "ue_editor_scan_gameplay_messages",
        {"editor": editor, "evidence_source": "editor_live", **facts},
        problems,
        responsibility=(
            "Scan Blueprint assets for Gameplay Message publish and subscribe operations."
        ),
        boundaries=READ_ONLY_BOUNDARIES
        + [
            "Dynamic channels are preserved as unresolved expressions with direct pin connections."
        ],
    )
    apply_unavailable_records(document, records)
    if records:
        document.setdefault("unavailable", {}).setdefault(
            "blueprint_tools",
            {
                "reason": records[0].get("reason"),
                "engine_version": records[0].get("engine_version"),
            },
        )
    return document


def run_editor_tags(
    *,
    project_file: Path,
    node_id: str | None = None,
    channel: str | None = None,
    timeout: float = 3.0,
    session_factory: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """List Gameplay Tags and optional referencers from the live Editor."""
    selected = resolve_node_id(project_file, node_id, timeout=timeout)
    records: list[dict[str, Any]] = []
    factory = mcp_session_factory(
        session_factory or (lambda nid: EditorSession(nid, discovery_timeout=timeout)),
        records,
    )
    try:
        with factory(selected) as session:
            state = session.invoke("editor_state")
            capabilities = dict((state or {}).get("capabilities") or {})
            details = capabilities.get("details") or {}
            engine_version = details.get("engine_version") or (state or {}).get(
                "engine_version"
            )
            if not capabilities.get("gameplay_tags_toolset"):
                return {
                    "unavailable": {
                        "gameplay_tags_toolset": {
                            "reason": (
                                details.get("blueprint_tools_import_error")
                                or "GameplayTagsToolset is not registered in this Editor"
                            ),
                            "engine_version": engine_version,
                        }
                    },
                    "editor_state": state,
                    "tags": [],
                    "tag_referencers": [],
                }
            parent = ""
            if channel and "." not in channel:
                # Treat a bare prefix as parentTag filter when it looks like a root.
                parent = channel
            tags_doc = session.invoke(
                "list_gameplay_tags",
                {"parent_tag": parent, "include_info": False},
            )
            tag_list = list(tags_doc.get("tags") or [])
            if channel:
                needle = channel.casefold()
                tag_list = [
                    tag
                    for tag in tag_list
                    if needle in str(tag).casefold()
                    or str(tag).casefold().startswith(needle)
                ]
            referencers: list[dict[str, Any]] = []
            # Limit referencer lookups to keep default answers small.
            for tag in tag_list[:20]:
                referencers.append(
                    session.invoke("find_tag_referencers", {"tag": tag})
                )
            editor = editor_identity(session.node or {"node_id": selected})
    except ToolInputError:
        raise
    except (OSError, RuntimeError, ValueError, EditorConnectionError) as exc:
        message = str(exc)
        if "toolset" in message.casefold() or "GameplayTags" in message:
            return {
                "unavailable": {
                    "gameplay_tags_toolset": {
                        "reason": message,
                        "engine_version": None,
                    }
                },
                "tags": [],
                "tag_referencers": [],
            }
        raise ToolInputError(
            message,
            kind="input",
            code="editor-unavailable",
            hint="Enable Python Remote Execution and ensure GameplayTagsToolset is available.",
        ) from exc

    return {
        "editor": editor,
        "editor_state": state,
        "evidence_source": "editor_live",
        "tags": tag_list,
        "tag_referencers": referencers,
    }


def live_editor_evidence_for_graph(
    *,
    project_file: Path,
    editor: str,
    timeout: float = 3.0,
    session_factory: Callable[..., Any] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Produce Editor evidence documents for ue_graph_build(editor=...).

    `editor` is `"live"` (auto session) or an explicit node_id.
    Scans blueprint_structure, asset_graph, and gameplay messages when supported.
    """
    node_id = None if editor == "live" else editor
    selected = resolve_node_id(project_file, node_id, timeout=timeout)
    documents: list[tuple[str, dict[str, Any]]] = []

    # Probe capabilities once.
    records: list[dict[str, Any]] = []
    factory = mcp_session_factory(
        session_factory or (lambda nid: EditorSession(nid, discovery_timeout=timeout)),
        records,
    )
    try:
        with factory(selected) as session:
            state = session.invoke("editor_state")
            capabilities = dict((state or {}).get("capabilities") or {})
            support = kind_support(capabilities)
    except (OSError, RuntimeError, ValueError, EditorConnectionError) as exc:
        raise ToolInputError(
            str(exc),
            kind="input",
            code="editor-unavailable",
            hint="Enable Python Remote Execution, or pass saved editor_evidence JSON paths.",
        ) from exc

    kinds_to_scan = [
        name
        for name in ("blueprint_structure", "asset_graph")
        if support.get(name) in {"full", "partial"}
    ]
    for kind in kinds_to_scan:
        document = run_editor_kind(
            project_file=project_file,
            kind=kind,
            node_id=selected,
            timeout=timeout,
            session_factory=session_factory,
        )
        documents.append((f"live:{kind}", document))

    # Messages: useful for the graph even when blueprint_tools is partial.
    if support.get("blueprint_structure") in {"full", "partial"}:
        try:
            messages = run_editor_message_scan(
                project_file=project_file,
                node_id=selected,
                timeout=timeout,
                session_factory=session_factory,
            )
            documents.append(("live:gameplay_messages", messages))
        except ToolInputError:
            # Live message scan is best-effort for graph_build; structure/assets still count.
            pass

    if not documents:
        raise _unsupported_kinds_error(
            "blueprint_structure",
            support,
            capabilities,
        )
    return documents


# Extra limits.boundaries entries each Editor CLI adds after READ_ONLY_BOUNDARIES.
_CLI_EXTRA_BOUNDARIES: dict[str, list[str]] = {
    "blueprint": [
        "UE internal Node and Graph GUIDs are not exposed by the Python wrapper; stable tool IDs are derived from asset, graph, node, and pin object paths.",
    ],
    "blueprint_references": [
        "Matching is based on serialized Blueprint symbol paths and reference values; unresolved dynamic expressions are reported only when their serialized value contains the target.",
    ],
    "blueprint_structure": [
        "Node references are direct serialized values; arbitrary Blueprint data flow is not inferred.",
    ],
    "asset_graph": [
        "Dependencies are direct Asset Registry facts and do not prove runtime loading or reachability.",
    ],
    "data_table": [
        "References are extracted from exported row values; custom serialization semantics are not inferred.",
    ],
    "data_asset": [
        "Only explicitly requested DataAssets and top-level properties are read; the tool never performs project-wide discovery.",
        "Selected Editor-visible properties are serialized with explicit depth and collection-size limits.",
        "Referenced UObject values, including instanced subobjects, retain path and class identity but are not recursively expanded.",
        "Property values and references are evidence; domain-specific runtime meaning is not inferred.",
    ],
    "primary_assets": [
        "Resolved primary assets reflect active Asset Registry tags, not cook output.",
        "Primary Asset scan rules are read by ue_scan_config_graph from project-local configuration.",
    ],
    "level_actors": [
        "This command reads the currently loaded Editor world; it does not load or save maps.",
        "Instance property coverage is limited to properties exposed by the current Unreal Python wrapper.",
    ],
}

_LEGACY_STATE_CAPABILITIES = (
    "toolset_registry",
    "gameplay_tags_toolset",
    "blueprint_graph_editor",
)


def _strip_unavailable(value: Any) -> Any:
    """Remove MCP-only ``unavailable`` marks added by the fallback reader."""
    if isinstance(value, dict):
        return {
            key: _strip_unavailable(item)
            for key, item in value.items()
            if key != "unavailable"
        }
    if isinstance(value, list):
        return [_strip_unavailable(item) for item in value]
    return value


def cli_editor_document(document: dict[str, Any], kind: str) -> dict[str, Any]:
    """Rebuild the document the corresponding Editor CLI tool writes.

    Design 7: format="cli" returns the same document as the CLI. The MCP
    document adds evidence_source, kind, capabilities, fallback unavailable
    marks and MCP limits text, probes editor_state with extra capability
    fields, and (for kind=blueprint) adds editor_state that
    ue_editor_inspect_blueprint does not output.
    """
    out: dict[str, Any] = {}
    for key, value in document.items():
        if key in {"evidence_source", "kind", "capabilities"}:
            continue
        if key == "unavailable":
            continue
        if key == "editor_state" and kind == "blueprint":
            continue
        out[key] = _strip_unavailable(value)
    state = out.get("editor_state")
    if isinstance(state, dict) and isinstance(state.get("capabilities"), dict):
        caps = state["capabilities"]
        state = dict(state)
        state["capabilities"] = {
            key: caps[key] for key in _LEGACY_STATE_CAPABILITIES if key in caps
        }
        out["editor_state"] = state
    if kind == "blueprint":
        # The CLI inspect tool does not read editor_state, so it reports no problems.
        out["validation"] = {"status": "ok", "problem_count": 0, "problems": []}
    limits = document.get("limits")
    if isinstance(limits, dict) and kind in _CLI_EXTRA_BOUNDARIES:
        out["limits"] = {
            "responsibility": limits.get("responsibility"),
            "boundaries": list(READ_ONLY_BOUNDARIES) + _CLI_EXTRA_BOUNDARIES[kind],
        }
    return out
