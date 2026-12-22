"""ue_project_overview: project composition index (design 3.1).

Assembles one full result document (schema_version ``ue_project_overview``)
from the library functions behind the existing project CLIs, then projects it
with the M1 compact library. Facts only: names, paths and counts.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from compact import dumps, omit_empty, project
from compact.encode import size_bytes
from compact.paging import (
    clamp_max_bytes,
    decode_cursor,
    encode_cursor,
)
from compact.warnings import aggregate_problems

from ..context import ServerConfig, read_descriptor, relative_to_root, resolve_project_argument
from ..errors import ToolInputError, ToolOutcome

from ue_project_tools.code_inventory import discover_module_build_rules, inspect_targets
from ue_project_tools.common import iter_files, result_document
from ue_project_tools.descriptor import resolve_internal_directories
from ue_project_tools.engine import engine_resolution_status, resolve_engine
from ue_project_tools.module_entry import inspect_module_entry
from ue_project_tools.project_cxx_sources import list_module_cxx_sources
from ue_project_tools.rule_source import inspect_module_rules

SCHEMA_VERSION = "ue_project_overview"
RESPONSIBILITY = (
    "Index one project's composition: descriptor modules and plugins, targets, "
    "Build.cs and .uplugin files, resolved engine version and Editor sessions."
)
BOUNDARIES = [
    "Descriptor, Target.cs and Build.cs facts are static declarations, not effective UBT build results.",
    "EngineAssociation is an association key; the resolved version is reported only when one Engine installation is found.",
    "Editor session discovery only listens for Python Remote Execution broadcasts; it does not execute commands.",
]

INCLUDE_SECTIONS = ("modules", "plugins", "targets", "editor_sessions", "module_dependencies")
DEFAULT_SECTIONS = ("modules", "plugins", "targets")


def _plugin_roots(project_file: Path, descriptor: Mapping[str, Any]) -> list[Path]:
    root = project_file.parent
    extra, _ = resolve_internal_directories(project_file, dict(descriptor), "AdditionalPluginDirectories")
    return [root / "Plugins", root / "Platforms", root / "Mods", *extra]


def _local_plugins(project_file: Path, descriptor: Mapping[str, Any]) -> list[str]:
    root = project_file.parent.resolve()
    found = {
        path
        for plugin_root in _plugin_roots(project_file, descriptor)
        for path in iter_files(plugin_root, ".uplugin")
    }
    return sorted(
        (relative_to_root(path, root) for path in found),
        key=str.casefold,
    )


def _build_rules(project_file: Path) -> tuple[dict[str, list[Path]], list[str]]:
    root = project_file.parent.resolve()
    rules_by_module, _ = discover_module_build_rules([root])
    paths = sorted(
        {relative_to_root(p, root) for group in rules_by_module.values() for p in group},
        key=str.casefold,
    )
    return rules_by_module, paths


def _modules(
    descriptor: Mapping[str, Any],
    rules_by_module: Mapping[str, list[Path]],
    root: Path,
) -> list[dict[str, Any]]:
    modules: list[dict[str, Any]] = []
    for item in descriptor.get("Modules") or []:
        if not isinstance(item, Mapping):
            continue
        name = item.get("Name")
        entry: dict[str, Any] = {"name": name, "type": item.get("Type")}
        matches = rules_by_module.get(str(name).casefold(), []) if name else []
        if len(matches) == 1:
            entry["build_rules"] = relative_to_root(matches[0], root)
        elif len(matches) > 1:
            entry["build_rules_candidates"] = sorted(
                (relative_to_root(p, root) for p in matches), key=str.casefold
            )
        modules.append(entry)
    return modules


def _plugins_declared(descriptor: Mapping[str, Any]) -> dict[str, Any]:
    plugins = [p for p in (descriptor.get("Plugins") or []) if isinstance(p, Mapping)]
    return {
        "total": len(plugins),
        "enabled": sum(1 for p in plugins if p.get("Enabled")),
        "disabled": [p.get("Name") for p in plugins if not p.get("Enabled")],
    }


def _engine(project_file: Path, descriptor: Mapping[str, Any]) -> dict[str, Any]:
    association = str(descriptor.get("EngineAssociation") or "")
    result = resolve_engine(project_file, association)
    return {
        "association": association or None,
        "resolution": engine_resolution_status(result),
        "version": result.get("version"),
        "document": result,
    }


def _editor_sessions(project_file: Path, timeout: float) -> dict[str, Any]:
    from ue_editor_tools.remote_client import discover_sessions

    root = project_file.parent.resolve()
    try:
        sessions = discover_sessions(root, timeout)
    except (OSError, RuntimeError, ValueError) as exc:
        return {"status": "unavailable", "reason": str(exc)}
    expected = str(root).replace("\\", "/").rstrip("/").casefold()
    matching = []
    for item in sessions:
        project_root = str(item.get("project_root", "")).replace("\\", "/").rstrip("/")
        if project_root.casefold() != expected:
            continue
        matching.append(
            {
                "node_id": item.get("node_id"),
                "project_name": item.get("project_name"),
                "project_root": project_root or None,
                "engine_version": item.get("engine_version"),
            }
        )
    return {
        "status": "probed",
        "matching_sessions": len(matching),
        "sessions": matching,
        "other_sessions": len(sessions) - len(matching),
    }


def _module_detail(
    project_file: Path,
    module: str,
    rules_by_module: Mapping[str, list[Path]],
    *,
    dependencies: bool,
) -> dict[str, Any]:
    root = project_file.parent.resolve()
    matches = rules_by_module.get(module.strip().casefold(), [])
    if not matches:
        known = sorted({p.name[: -len(".Build.cs")] for g in rules_by_module.values() for p in g}, key=str.casefold)
        raise ToolInputError(
            f"no project-local Build.cs found for module {module!r}",
            kind="input",
            code="module-not-found",
            hint="project-local modules: " + ", ".join(known) if known else None,
        )
    if len(matches) > 1:
        return {
            "name": module,
            "build_rules_candidates": sorted(
                (relative_to_root(p, root) for p in matches), key=str.casefold
            ),
        }
    rules = matches[0]
    out: dict[str, Any] = {"name": rules.name[: -len(".Build.cs")], "build_rules": relative_to_root(rules, root)}
    problems: list[dict[str, Any]] = []
    if dependencies:
        doc = inspect_module_rules(rules)
        problems.extend(doc["validation"]["problems"])
        classes = doc.get("rules_classes") or []
        deps: dict[str, list[str]] = {}
        for cls in classes:
            for kind, names in (cls.get("dependencies") or {}).items():
                bucket = deps.setdefault(kind, [])
                for name in names or []:
                    if name not in bucket:
                        bucket.append(name)
        out["dependencies"] = deps
        out["rules_classes"] = [cls.get("name") for cls in classes]
    try:
        sources = list_module_cxx_sources(rules)
    except (OSError, ValueError) as exc:
        out["cxx_files"] = {"status": "unavailable", "reason": str(exc)}
    else:
        problems.extend(sources["validation"]["problems"])
        pairs = sources.get("pairs") or []
        header_only = sources.get("header_only") or []
        cpp_only = sources.get("cpp_only") or []
        out["cxx_files"] = {
            "headers": len(pairs) + len(header_only),
            "sources": len(pairs) + len(cpp_only),
            "paired": len(pairs),
            "header_only": len(header_only),
            "cpp_only": len(cpp_only),
        }
        module_root = relative_to_root(rules.parent, root)
        out["module_root"] = module_root
    try:
        entry = inspect_module_entry(rules)
    except (OSError, ValueError):
        entry = None
    if entry:
        problems.extend(entry["validation"]["problems"])
        entries = []
        for item in entry.get("entrypoints") or []:
            reg = item.get("registration") or {}
            source = item.get("source")
            loc = relative_to_root(source, root) if source else None
            if loc and reg.get("source_line"):
                loc = f"{loc}:{reg['source_line']}"
            entries.append({"at": loc, "macro": reg.get("macro"), "module_class": reg.get("module_class")})
        if entries:
            out["entrypoints"] = entries
    out["_problems"] = problems
    return out


def build_overview_document(
    project_file: Path,
    *,
    sections: Sequence[str],
    module: str | None,
    editor_timeout: float = 3.0,
) -> tuple[dict[str, Any], dict[str, Any]]:
    descriptor = read_descriptor(project_file)
    root = project_file.parent.resolve()
    rules_by_module, build_rules = _build_rules(project_file)
    engine = _engine(project_file, descriptor)
    problems: list[dict[str, Any]] = []
    sources: dict[str, Any] = {"engine": engine["document"]}

    content: dict[str, Any] = {
        "project": project_file.name,
        "project_root": str(root).replace("\\", "/"),
        "engine_association": engine["association"],
        "engine": {k: engine[k] for k in ("association", "resolution", "version")},
        "sections": list(sections),
    }
    if "modules" in sections:
        content["modules"] = _modules(descriptor, rules_by_module, root)
        content["build_rules"] = build_rules
    if "plugins" in sections:
        content["plugins_declared"] = _plugins_declared(descriptor)
        content["local_plugins"] = _local_plugins(project_file, descriptor)
    if "targets" in sections:
        targets = inspect_targets(root)
        sources["targets"] = targets
        problems.extend(targets["validation"]["problems"])
        content["targets"] = [
            {
                "name": item.get("name"),
                "type": item.get("target_type"),
                "modules": item.get("extra_module_names"),
                "at": relative_to_root(item.get("path"), root) if item.get("path") else None,
            }
            for item in targets.get("items") or []
        ]
    if "editor_sessions" in sections:
        content["editor"] = _editor_sessions(project_file, editor_timeout)
    else:
        content["editor"] = {"sessions": "not probed", "hint": "include=[\"editor_sessions\"] probes running Editors"}
    if module:
        detail = _module_detail(
            project_file,
            module,
            rules_by_module,
            dependencies=True,
        )
        problems.extend(detail.pop("_problems", []))
        content["module"] = detail

    document = result_document(
        SCHEMA_VERSION,
        content,
        problems,
        responsibility=RESPONSIBILITY,
        boundaries=BOUNDARIES,
    )
    return document, sources


def _status(document: Mapping[str, Any]) -> str:
    return str((document.get("validation") or {}).get("status") or "ok")


def project_overview_compact(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    """Compact overview with locations, paging of file lists and byte budget."""
    base = project(document, detail="compact", limits=inline_limits, warnings=warnings, omit=False)
    sections = list(document.get("sections") or DEFAULT_SECTIONS)
    engine = document.get("engine") or {}
    out: dict[str, Any] = {
        "tool": "ue_project_overview",
        "project": document.get("project"),
        "engine_association": document.get("engine_association"),
    }
    engine_out: dict[str, Any] = {"resolution": engine.get("resolution")}
    if engine.get("version"):
        engine_out["version"] = engine["version"]
    out["engine"] = engine_out

    if detail == "summary":
        summary: dict[str, Any] = {}
        if "modules" in sections:
            summary["modules"] = len(document.get("modules") or [])
            summary["build_rules"] = len(document.get("build_rules") or [])
        if "plugins" in sections:
            declared = document.get("plugins_declared") or {}
            summary["plugins_declared"] = declared.get("total")
            summary["plugins_enabled"] = declared.get("enabled")
            summary["local_plugins"] = len(document.get("local_plugins") or [])
        if "targets" in sections:
            summary["targets"] = len(document.get("targets") or [])
        out["summary"] = summary
        if "modules" in sections:
            out["modules"] = [
                {k: m.get(k) for k in ("name", "type", "build_rules") if m.get(k) is not None}
                for m in document.get("modules") or []
            ]
    else:
        if "modules" in sections:
            out["modules"] = list(document.get("modules") or [])
        if "plugins" in sections:
            out["plugins_declared"] = document.get("plugins_declared")
        if "targets" in sections:
            out["targets"] = list(document.get("targets") or [])

    if document.get("module"):
        out["module"] = document["module"]
    editor = dict(document.get("editor") or {})
    if editor.get("status") == "probed" and not editor.get("sessions"):
        editor["sessions"] = "none"
    out["editor"] = editor

    lists: dict[str, list[Any]] = {}
    if detail != "summary":
        if "modules" in sections:
            lists["build_rules"] = list(document.get("build_rules") or [])
        if "plugins" in sections:
            lists["local_plugins"] = list(document.get("local_plugins") or [])

    snapshot = None
    pages: dict[str, Any] = {}
    offset = 0
    if lists:
        offset, _ = decode_cursor(cursor)
        pages = {key: True for key in lists}
    out["status"] = _status(document)
    grouped = []
    if warnings != "none":
        problems = (document.get("validation") or {}).get("problems") or []
        grouped = list(problems) if warnings == "all" else aggregate_problems(problems)
    if grouped:
        out["warnings"] = grouped
    if inline_limits:
        out["limits"] = document.get("limits")
    else:
        out["limits_ref"] = base.get("limits_ref")
    out = omit_empty(out)

    if pages:
        # Both file lists share one offset, so every page returns the same
        # number of items from each list (fewer only when a list runs out).
        # The next offset is offset + k, so pages never overlap or skip.
        budget = clamp_max_bytes(max_bytes) if max_bytes is not None else None
        page_limit = limit if limit is not None else 50

        def finish(k: int) -> dict[str, Any]:
            candidate = dict(out)
            merged: dict[str, Any] = {}
            more = False
            for key in lists:
                window = lists[key][offset : offset + k]
                candidate[key] = window
                total = len(lists[key])
                merged[key] = {"returned": len(window), "total": total}
                if offset + k < total:
                    more = True
            candidate.pop("truncated", None)
            candidate.pop("page", None)
            if more:
                candidate["truncated"] = True
                candidate["page"] = {
                    "lists": merged,
                    "next_cursor": encode_cursor(offset=offset + k, snapshot=snapshot),
                }
            elif offset:
                candidate["page"] = {"lists": merged}
            return candidate

        k = max(len(items[offset : offset + page_limit]) for items in lists.values())
        candidate = finish(k)
        if budget is not None:
            # Keep at least one item per page so paging always progresses,
            # even if that exceeds a very small budget.
            while k > 1 and size_bytes(dumps(candidate)) > budget:
                k -= 1
                candidate = finish(k)
        out = candidate
    elif max_bytes is not None and size_bytes(dumps(out)) > clamp_max_bytes(max_bytes):
        out["truncated"] = True
    return out


def run_project_overview(
    config: ServerConfig,
    *,
    project: str | None = None,
    include: Sequence[str] | None = None,
    module: str | None = None,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
    format: str = "compact",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    sections = list(DEFAULT_SECTIONS)
    for item in include or []:
        if item not in INCLUDE_SECTIONS:
            raise ToolInputError(
                f"unknown include section {item!r}",
                kind="argument",
                code="argument-error",
                hint="allowed: " + ", ".join(INCLUDE_SECTIONS),
            )
        if item not in sections:
            sections.append(item)
    if module is not None and not module.strip():
        raise ToolInputError("module must be a non-empty name", kind="argument", code="argument-error")
    detail_value = detail or "compact"
    document, sources = build_overview_document(project_file, sections=sections, module=module)
    try:
        compact = project_overview_compact(
            document,
            detail=detail_value,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes if max_bytes is not None else 8192,
            inline_limits=limits,
            warnings=warnings,
        )
    except ValueError as exc:
        raise ToolInputError(str(exc), kind="argument", code="invalid-cursor") from exc
    status = _status(document)
    return ToolOutcome(
        document=document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
        sources=sources,
    )
