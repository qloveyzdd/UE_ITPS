"""ue_graph_build: build or refresh the knowledge graph (design 3.2, 3.9)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from compact import dumps, omit_empty
from compact.encode import size_bytes
from compact.limits_catalog import remember_limits
from compact.warnings import aggregate_problems

from ..paths import install_import_paths

install_import_paths()

from ue_editor_tools.contracts import result_document
from ue_editor_tools.knowledge_graph import (
    build_knowledge_graph,
    diff_graphs,
    has_dirty_packages,
    validate_graph,
)

from ..analysis import (
    cached_config_document,
    cached_dependency_document,
    cached_messages_document,
    get_cache,
)
from ..cache import fingerprint_paths, fingerprint_payload, project_cache_key
from ..context import ServerConfig, resolve_allow_path, resolve_project_argument
from ..editor_access import live_editor_evidence_for_graph
from ..errors import ToolInputError, ToolOutcome

SCHEMA_VERSION = "ue_build_knowledge_graph"
RESPONSIBILITY = (
    "Merge supported source and Editor fact documents into one deterministic "
    "logical knowledge graph."
)
BOUNDARIES = [
    "The graph merges explicit supported evidence and does not infer runtime reachability.",
    "Level Actor and Component instances are included only when a ue_editor_scan_level_actors document is provided.",
]
DEFAULT_SOURCES = ("cxx_dependencies", "config", "cxx_messages")
SOURCE_LOADERS = {
    "cxx_dependencies": cached_dependency_document,
    "config": cached_config_document,
    "cxx_messages": cached_messages_document,
}


def _graph_id(fingerprint: str) -> str:
    return f"graph:{fingerprint[:12]}"


def _count_by(items: Sequence[Mapping[str, Any]], key: str) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        value = str(item.get(key) or "")
        if not value:
            continue
        out[value] = out.get(value, 0) + 1
    return dict(sorted(out.items()))


def _load_editor_evidence(
    config: ServerConfig, paths: Sequence[str] | None
) -> list[tuple[str, dict[str, Any]]]:
    documents: list[tuple[str, dict[str, Any]]] = []
    for raw in paths or ():
        path = resolve_allow_path(config, raw, what="editor_evidence")
        if not path.is_file():
            raise ToolInputError(
                f"editor_evidence file not found: {str(path).replace(chr(92), '/')}",
                kind="input",
                code="input-error",
            )
        try:
            document = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            raise ToolInputError(
                f"cannot read editor_evidence {path.name}: {exc}",
                kind="input",
                code="input-error",
            ) from exc
        if not isinstance(document, dict):
            raise ToolInputError(
                f"editor_evidence must be a JSON object: {path.name}",
                kind="input",
                code="input-error",
            )
        documents.append((str(path).replace("\\", "/"), document))
    return documents


def run_graph_build(
    config: ServerConfig,
    *,
    project: str | None = None,
    sources: Sequence[str] | None = None,
    editor_evidence: Sequence[str] | None = None,
    editor: str | None = None,
    allow_dirty: bool = False,
    compare_with: str | None = None,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    del detail, limit, cursor  # build returns a summary; paging is unused
    project_file = resolve_project_argument(config, project)
    live_editor_docs: list[tuple[str, dict[str, Any]]] = []
    if editor not in (None, ""):
        live_editor_docs = live_editor_evidence_for_graph(
            project_file=project_file,
            editor=str(editor),
        )
    wanted = list(sources) if sources else list(DEFAULT_SOURCES)
    unknown = [name for name in wanted if name not in SOURCE_LOADERS]
    if unknown:
        raise ToolInputError(
            f"unknown sources: {', '.join(unknown)}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(DEFAULT_SOURCES),
        )

    cache = get_cache(config)
    project_key = project_cache_key(project_file)
    loaded: list[tuple[str, dict[str, Any]]] = []
    source_meta: list[dict[str, Any]] = []
    fingerprint_parts: list[str] = []

    for name in wanted:
        document, fingerprint, origin = SOURCE_LOADERS[name](config, project_file)
        loaded.append((name, document))
        source_meta.append(
            {
                "source": name,
                "schema_version": document.get("schema_version"),
                "fingerprint": fingerprint[:12],
                "cache": origin,
            }
        )
        fingerprint_parts.append(f"{name}:{fingerprint}")

    editor_docs = _load_editor_evidence(config, editor_evidence)
    if live_editor_docs:
        editor_docs = list(editor_docs) + list(live_editor_docs)
    for path, document in editor_docs:
        loaded.append((path, document))
        source_meta.append(
            {
                "source": "editor_evidence",
                "path": path,
                "schema_version": document.get("schema_version"),
            }
        )
    if editor_docs:
        file_paths = [Path(path) for path, _ in editor_docs if not str(path).startswith("live:")]
        live_fps = [
            fingerprint_payload(
                {
                    "path": path,
                    "schema_version": document.get("schema_version"),
                    "kind": document.get("kind"),
                    "evidence_source": document.get("evidence_source"),
                    "editor": (document.get("editor") or {}).get("node_id"),
                }
            )
            for path, document in editor_docs
            if str(path).startswith("live:")
        ]
        parts = []
        if file_paths:
            parts.append(fingerprint_paths(file_paths))
        if live_fps:
            parts.append("live:" + ",".join(sorted(live_fps)))
        if parts:
            fingerprint_parts.append("editor:" + "+".join(parts))

    fingerprint = fingerprint_payload(
        {"project": str(project_file.resolve()), "parts": fingerprint_parts, "allow_dirty": allow_dirty}
    )
    graph_id = _graph_id(fingerprint)

    cached_doc = cache.load_graph(project_key, graph_id)
    cache_origin = "memory/disk"
    if cached_doc is None:
        cache.stats.record_parse("graph_build")
        problems: list[dict[str, Any]] = []
        dirty_inputs = [path for path, document in loaded if has_dirty_packages(document)]
        if dirty_inputs and not allow_dirty:
            problems.append(
                {
                    "severity": "error",
                    "code": "dirty-editor-packages",
                    "inputs": dirty_inputs,
                    "message": (
                        "Knowledge graph build refused because Editor evidence "
                        "contains dirty packages."
                    ),
                }
            )
            graph = {
                "project": "",
                "nodes": [],
                "relations": [],
                "evidence": [],
                "counts": {"nodes": 0, "relations": 0, "evidence": 0},
            }
            adapter_problems: list[dict[str, Any]] = []
        else:
            graph, adapter_problems = build_knowledge_graph(loaded)
            problems.extend(validate_graph(graph))
        problems.extend(adapter_problems)
        document = result_document(
            SCHEMA_VERSION,
            {
                "source_schemas": sorted(
                    {
                        str(item.get("schema_version") or "")
                        for _, item in loaded
                        if item.get("schema_version")
                    }
                ),
                "graph": graph,
            },
            problems,
            responsibility=RESPONSIBILITY,
            boundaries=BOUNDARIES,
        )
        cache.remember_graph(project_key, graph_id, document, fingerprint)
        cache_origin = "fresh"
    else:
        document = cached_doc
        cache.stats.hits += 1
        cache_origin = "hit"

    graph = document.get("graph") or {}
    counts = graph.get("counts") or {
        "nodes": len(graph.get("nodes") or []),
        "relations": len(graph.get("relations") or []),
        "evidence": len(graph.get("evidence") or []),
    }
    nodes = list(graph.get("nodes") or [])
    relations = list(graph.get("relations") or [])
    validation = document.get("validation") or {}
    status = str(validation.get("status") or "ok")

    compact: dict[str, Any] = {
        "tool": "ue_graph_build",
        "graph_id": graph_id,
        "fingerprint": fingerprint[:16],
        "project": str(project_file).replace("\\", "/"),
        "sources": source_meta,
        "counts": counts,
        "by_kind": _count_by(nodes, "kind"),
        "by_certainty": _count_by(relations, "certainty"),
        "validation": {"status": status},
        "cache": cache_origin,
        "status": status if status in {"ok", "warning", "error"} else "ok",
    }
    problems_list = list(validation.get("problems") or [])
    if warnings == "grouped":
        grouped = aggregate_problems(problems_list)
        if grouped:
            compact["warnings"] = grouped
    elif warnings == "all" and problems_list:
        compact["warnings"] = problems_list

    live_unavailable = {
        path: document["unavailable"]
        for path, document in live_editor_docs
        if isinstance(document, dict) and document.get("unavailable")
    }
    if live_unavailable:
        compact["unavailable"] = live_unavailable

    if compare_with:
        other = cache.load_graph(project_key, compare_with)
        if other is None:
            # allow fingerprint-like ids stored as graph:<fp>
            other = cache.load_graph(project_key, compare_with if compare_with.startswith("graph:") else f"graph:{compare_with}")
        if other is None:
            raise ToolInputError(
                f"compare_with graph not found: {compare_with}",
                kind="input",
                code="graph-not-found",
                hint="Pass a graph_id returned by a previous ue_graph_build for this project.",
            )
        compact["diff"] = diff_graphs(graph, other.get("graph") or {})

    remember_limits("graph_build", document.get("limits"))
    if limits:
        compact["limits"] = document.get("limits")
    else:
        compact["limits_ref"] = "ue_itps.limits/v1#graph_build"

    compact = omit_empty(compact)
    budget = 8192 if max_bytes is None else max_bytes
    if size_bytes(compact) > budget:
        # Summary should already be small; drop by_kind details if needed.
        compact.pop("by_kind", None)
        compact.pop("by_certainty", None)
        compact["truncated"] = True

    return ToolOutcome(
        document=document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
        sources={"graph_id": graph_id, "fingerprint": fingerprint, "cache": cache_origin},
    )
