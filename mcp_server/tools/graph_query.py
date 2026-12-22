"""ue_graph_query: query a built knowledge graph (design 3.3)."""
from __future__ import annotations

from typing import Any, Iterable, Sequence

from compact import omit_empty
from compact import project as project_document
from compact.paging import CursorStale

from ..paths import install_import_paths

install_import_paths()

from knowledge_query.graph_query import KnowledgeGraphQuery
from ue_editor_tools.contracts import result_document
from ue_editor_tools.knowledge_graph import validate_graph

from ..analysis import get_cache
from ..cache import project_cache_key
from ..context import ServerConfig, resolve_project_argument
from ..errors import ToolInputError, ToolOutcome

SCHEMA_VERSION = "ue_query_knowledge_graph"
RESPONSIBILITY = (
    "Expose fine-grained, read-only queries over a validated UE knowledge graph "
    "without querying raw fact documents."
)
BOUNDARIES = [
    "search and domain return projections and identifiers; they do not include raw evidence payloads.",
    "inspect and neighbors expose compact entities and relations for the next LLM query step.",
    "trace and impact follow only declared graph relations and enforce depth and result limits.",
    "evidence expands only evidence attached to selected entities or relations.",
    "The query reads a built graph and does not scan, modify, or infer new facts from raw project files.",
]

OPERATIONS = (
    "search", "inspect", "neighbors", "trace", "impact", "evidence",
    "uncertainty", "domain", "compare", "overview",
)
DIRECTIONS = ("both", "incoming", "outgoing")


def _as_list(value: str | Sequence[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        text = value.strip()
        return [text] if text else []
    return [str(item).strip() for item in value if str(item).strip()]


def _load_graph_document(config: ServerConfig, project_file, graph_id: str | None) -> tuple[dict, str]:
    cache = get_cache(config)
    project_key = project_cache_key(project_file)
    resolved_id = graph_id
    if not resolved_id:
        resolved_id = cache.latest_graph_id(project_key)
    if not resolved_id:
        raise ToolInputError(
            "no graph_id given and no graph has been built for this project yet",
            kind="input",
            code="graph-not-found",
            hint="Call ue_graph_build first, or pass graph_id from a previous build.",
        )
    document = cache.load_graph(project_key, resolved_id)
    if document is None:
        raise ToolInputError(
            f"graph not found: {resolved_id}",
            kind="input",
            code="graph-not-found",
            hint="Call ue_graph_build for this project, then reuse the returned graph_id.",
        )
    return document, resolved_id


def _fit_after_envelope(compact, document, **kwargs):
    """Re-project with a smaller budget when graph_id/tool push past max_bytes."""
    from compact.encode import size_bytes
    from compact.paging import clamp_max_bytes

    budget = clamp_max_bytes(kwargs["max_bytes"])
    for _ in range(6):
        size = size_bytes(compact)
        if size <= budget:
            break
        kwargs["max_bytes"] = max(256, kwargs["max_bytes"] - (size - budget) - 16)
        compact = {
            **project_document(document, **kwargs),
            "graph_id": compact.get("graph_id"),
            "tool": compact.get("tool"),
        }
    return compact


def run_graph_query(
    config: ServerConfig,
    *,
    project: str | None = None,
    graph_id: str | None = None,
    operation: str = "search",
    select: str | Sequence[str] | None = None,
    query: str | None = None,
    kind: str | Sequence[str] | None = None,
    relation: str | Sequence[str] | None = None,
    certainty: str | Sequence[str] | None = None,
    direction: str = "both",
    depth: int = 1,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    if operation not in OPERATIONS:
        raise ToolInputError(
            f"unknown operation {operation!r}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(OPERATIONS),
        )
    if direction not in DIRECTIONS:
        raise ToolInputError(
            f"unknown direction {direction!r}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(DIRECTIONS),
        )
    if depth < 1:
        raise ToolInputError(
            "depth must be >= 1",
            kind="argument",
            code="argument-error",
        )
    selectors = _as_list(select)
    query_text = (query or "").strip()
    if operation in {"inspect", "neighbors", "trace", "impact", "evidence"} and not selectors and not query_text:
        raise ToolInputError(
            f"operation {operation} requires select or query",
            kind="argument",
            code="argument-error",
        )
    if operation == "compare" and len(selectors) != 2:
        raise ToolInputError(
            "operation compare requires exactly two select values",
            kind="argument",
            code="argument-error",
        )

    build_document, resolved_id = _load_graph_document(config, project_file, graph_id)
    graph = build_document.get("graph")
    if not isinstance(graph, dict):
        raise ToolInputError(
            "cached graph document is missing a graph object",
            kind="input",
            code="input-error",
        )
    problems = validate_graph(graph)
    try:
        engine = KnowledgeGraphQuery(build_document, max_nodes=120, max_relations=120)
        if operation == "overview":
            result = engine.overview(query_text)
        elif operation == "domain":
            result = engine.domain(query=query_text, selectors=selectors)
        else:
            result = engine.query(
                None,
                operation=operation,
                selectors=selectors,
                query=query_text,
                node_kinds=_as_list(kind),
                relation_kinds=_as_list(relation),
                certainties=_as_list(certainty),
                direction=direction,
                depth=depth,
            )
    except ValueError as exc:
        raise ToolInputError(str(exc), kind="argument", code="argument-error") from exc

    content = {
        "source_schema": "ue_build_knowledge_graph",
        "project": engine.project,
        "operation": operation,
        "level": None,
        "request": {
            "operation": operation,
            "select": selectors,
            "query": query_text,
            "kind": _as_list(kind),
            "relation": _as_list(relation),
            "certainty": _as_list(certainty),
            "direction": direction,
            "depth": depth,
        },
        "result": result,
        "source_graph": {
            "schema_version": "ue_build_knowledge_graph",
            "project": engine.project,
            "counts": {
                "nodes": len(engine.summary.nodes),
                "relations": len(engine.summary.relations),
                "evidence": len(engine.summary.evidence),
            },
            "graph_id": resolved_id,
        },
    }
    document = result_document(
        SCHEMA_VERSION,
        content,
        problems,
        responsibility=RESPONSIBILITY,
        boundaries=BOUNDARIES,
    )
    projection_document = document
    if operation == "compare" and isinstance(result, dict):
        # The source compare result lists neighbor ids only. Look the ids up in
        # the same graph so the compact view can show names and locations.
        # The CLI document itself is left unchanged.
        neighbor_nodes: dict[str, Any] = {}
        for key in ("shared_neighbor_ids", "only_left_neighbor_ids", "only_right_neighbor_ids"):
            for nid in result.get(key) or []:
                nid = str(nid)
                if nid in engine.summary.nodes and nid not in neighbor_nodes:
                    neighbor_nodes[nid] = engine.summary.compact_node(nid)
        projection_document = {**document, "result": {**result, "_neighbor_nodes": neighbor_nodes}}

    try:
        compact = project_document(
            projection_document,
            detail=detail or "compact",
            limit=limit,
            cursor=cursor,
            max_bytes=8192 if max_bytes is None else max_bytes,
            limits=limits,
            warnings=warnings,
        )
    except CursorStale as exc:
        raise ToolInputError(
            str(exc),
            kind="input",
            code="cursor_stale",
            hint="Repeat the query without cursor, then follow next_cursor.",
        ) from exc
    except ValueError as exc:
        raise ToolInputError(str(exc), kind="argument", code="invalid-cursor") from exc
    compact = {**compact, "graph_id": resolved_id, "tool": compact.get("tool") or "ue_graph_query"}
    if compact.get("op") in {"trace", "impact", "overview", "domain", "compare"}:
        compact = _fit_after_envelope(
            compact,
            projection_document,
            detail=detail or "compact",
            limit=limit,
            cursor=cursor,
            max_bytes=8192 if max_bytes is None else max_bytes,
            limits=limits,
            warnings=warnings,
        )
    budget = 8192 if max_bytes is None else max_bytes

    def finish(value: dict[str, Any]) -> dict[str, Any]:
        value = omit_empty(value)
        if value.get("op") in {"trace", "impact"} and "direction" not in value:
            # omit_empty drops the default "both"; the design asks to keep direction.
            value["direction"] = (document.get("result") or {}).get("direction") or direction
        return value

    compact = finish(compact)
    if compact.get("op") in {"trace", "impact", "overview", "domain", "compare"}:
        from compact.encode import size_bytes

        # Restoring direction can push a fitted page past the budget; refit
        # with the final serialized size in mind.
        fit_kwargs = dict(
            detail=detail or "compact", limit=limit, cursor=cursor,
            max_bytes=budget, limits=limits, warnings=warnings,
        )
        for _ in range(4):
            size = size_bytes(compact)
            if size <= budget:
                break
            fit_kwargs["max_bytes"] = max(256, fit_kwargs["max_bytes"] - (size - budget) - 16)
            compact = finish(_fit_after_envelope(
                {**project_document(projection_document, **fit_kwargs),
                 "graph_id": resolved_id, "tool": "ue_graph_query"},
                projection_document,
                **fit_kwargs,
            ))
    status = str((document.get("validation") or {}).get("status") or "ok")
    return ToolOutcome(
        document=document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
    )

