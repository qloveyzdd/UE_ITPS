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


def _tag_declaration_location(engine: KnowledgeGraphQuery, node_id: str) -> dict[str, Any] | None:
    """Best-effort file:line for a gameplay_tag via DECLARES_TAG source."""
    from compact.locations import from_node

    for relation in engine.summary.relations_by_node.get(node_id, []):
        if str(relation.get("kind")) != "DECLARES_TAG":
            continue
        if str(relation.get("target_id")) != node_id:
            continue
        source = engine.summary.nodes.get(str(relation.get("source_id")))
        if not source:
            continue
        at = from_node(source)
        if not at:
            continue
        # from_node may return path or path:line; split for properties.files/line.
        if ":" in at:
            path, _, line_text = at.rpartition(":")
            if line_text.isdigit():
                return {"files": [path], "line": int(line_text)}
        return {"files": [at]}
    return None


def _enrich_nodes_with_tag_locations(engine: KnowledgeGraphQuery, nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    enriched: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            enriched.append(node)
            continue
        if node.get("kind") != "gameplay_tag":
            enriched.append(node)
            continue
        props = dict(node.get("properties") or {})
        if props.get("files"):
            enriched.append(node)
            continue
        extra = _tag_declaration_location(engine, str(node.get("node_id") or ""))
        if not extra:
            enriched.append(node)
            continue
        props.update(extra)
        enriched.append({**node, "properties": props})
    return enriched


def _restore_location_properties(engine: KnowledgeGraphQuery, nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Put files/line back onto compact nodes (graph summary omits them by default)."""
    restored: list[dict[str, Any]] = []
    for node in nodes:
        if not isinstance(node, dict):
            restored.append(node)
            continue
        node_id = str(node.get("node_id") or "")
        full = engine.summary.nodes.get(node_id) if node_id else None
        if not full:
            restored.append(node)
            continue
        props = dict(node.get("properties") or {})
        full_props = full.get("properties") or {}
        changed = False
        for key in ("files", "line", "path"):
            if key in full_props and key not in props and full_props[key] not in (None, "", [], {}):
                props[key] = full_props[key]
                changed = True
        restored.append({**node, "properties": props} if changed else node)
    return restored


# Relation kinds that 4e6a932 added to the shared evidence expansion. The shared
# implementation is kept identical to the CLI baseline; the wider expansion is
# applied here, for the MCP compact projection only.
_MCP_EVIDENCE_EXTRA_KINDS = frozenset({"CALLS_FUNCTION", "OVERRIDES", "DECLARES_TAG"})


def _mcp_uncertainty_result(
    engine: KnowledgeGraphQuery,
    result: dict[str, Any],
    *,
    selectors: list[str],
    query: str,
    relation_kinds: list[str],
) -> dict[str, Any]:
    """MCP-only uncertainty view.

    The CLI uncertainty ignores --relation and lists only nodes that are
    themselves uncertain. For MCP, apply the relation filter (before the
    max_relations cut, so filtered relations are not lost to truncation) and
    add the endpoint nodes of the listed relations so the projection can show
    endpoint names and locations.
    """
    updated = dict(result)
    requested = set(updated.get("requested_certainties") or []) or {"candidate", "unresolved", "name_only"}
    if relation_kinds:
        relations = engine._matching_relations(query, kinds=relation_kinds, certainties=requested)
        selector_values = [str(item).strip() for item in selectors if str(item).strip()]
        if selector_values:
            scope = set(engine._resolve_entities(selector_values))
            relations = [
                relation
                for relation in relations
                if {str(relation.get("source_id")), str(relation.get("target_id"))} & scope
            ]
        updated["relations"] = [
            engine.summary.compact_relation(relation)
            for relation in relations[: engine.summary.max_relations]
        ]
        updated["relation_match_count"] = len(relations)
    nodes = [node for node in (updated.get("nodes") or []) if isinstance(node, dict)]
    present = {str(node.get("node_id")) for node in nodes}
    endpoint_ids = {
        endpoint
        for relation in updated.get("relations") or []
        for endpoint in (str(relation.get("source_id")), str(relation.get("target_id")))
        if endpoint in engine.summary.nodes and endpoint not in present
    }
    nodes.extend(
        engine.summary.compact_node(node_id)
        for node_id in engine.summary._sorted_node_ids(endpoint_ids)
    )
    updated["nodes"] = nodes
    return updated


def _mcp_evidence_result(
    engine: KnowledgeGraphQuery,
    result: dict[str, Any],
    *,
    selectors: list[str],
    query: str,
    relation_kinds: list[str],
    certainties: list[str],
) -> dict[str, Any]:
    """MCP-only evidence expansion for node selectors.

    The CLI evidence expansion for a node only follows DISPLAY_RELATIONS plus
    REFERENCES / SOFT_REFERENCES, so selecting a function node whose relations
    are CALLS_FUNCTION returns an empty page. For MCP, also expand
    CALLS_FUNCTION / OVERRIDES / DECLARES_TAG incident to the selected nodes.
    """
    from ue_editor_tools.graph_summary import DISPLAY_RELATIONS

    values = [str(item).strip() for item in selectors if str(item).strip()]
    if not values and query.strip():
        values = [query.strip()]
    entity_ids: list[str] = []
    for value in values:
        if value in engine.summary.relations:
            continue
        entity_ids.extend(engine._resolve_entities([value]))
    if not entity_ids:
        return result
    extra: list[dict[str, Any]] = []
    for node_id in entity_ids:
        extra.extend(
            relation
            for relation in engine.summary.relations_by_node.get(node_id, [])
            if engine._relation_allowed(relation, relation_kinds, certainties)
            and str(relation.get("kind")) in _MCP_EVIDENCE_EXTRA_KINDS
            and str(relation.get("kind")) not in DISPLAY_RELATIONS
            and str(relation.get("kind")) not in {"REFERENCES", "SOFT_REFERENCES"}
        )
    if not extra:
        return result
    existing_ids = {
        str(rel.get("relation_id")) for rel in result.get("relations") or [] if rel.get("relation_id")
    }
    merged: dict[str, dict[str, Any]] = {}
    for rel in extra:
        rid = str(rel.get("relation_id") or "")
        if rid and rid not in existing_ids:
            merged[rid] = rel
    if not merged:
        return result
    room = max(0, engine.summary.max_relations - len(existing_ids))
    added = engine.summary._sorted_relations(merged.values())[:room]
    if not added:
        return result
    relations = list(result.get("relations") or []) + [
        engine.summary.compact_relation(relation) for relation in added
    ]
    evidence = list(result.get("evidence") or []) + engine._evidence_for_relations(added)
    evidence = sorted(evidence, key=lambda item: str(item.get("evidence_id") or ""))
    node_ids = {
        str(node.get("node_id")) for node in result.get("nodes") or [] if isinstance(node, dict)
    }
    for relation in added:
        for endpoint in (str(relation.get("source_id")), str(relation.get("target_id"))):
            if endpoint in engine.summary.nodes:
                node_ids.add(endpoint)
    updated = dict(result)
    updated["relations"] = relations
    updated["evidence"] = evidence
    updated["evidence_count"] = len(evidence)
    updated["nodes"] = [
        engine.summary.compact_node(node_id)
        for node_id in engine.summary._sorted_node_ids(node_ids)
    ]
    return updated


def _enrich_query_result(engine: KnowledgeGraphQuery, operation: str, result: dict[str, Any]) -> dict[str, Any]:
    """Attach locations and neighbor call-site evidence for MCP projection."""
    updated = dict(result)

    def enrich_list(values: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
        if not isinstance(values, list):
            return values
        return _enrich_nodes_with_tag_locations(
            engine, _restore_location_properties(engine, values)
        )

    if operation in {"search", "overview", "domain", "inspect", "neighbors", "uncertainty", "evidence", "compare", "trace", "impact"}:
        if isinstance(updated.get("nodes"), list):
            updated["nodes"] = enrich_list(updated["nodes"])
        if isinstance(updated.get("featured_nodes"), list):
            updated["featured_nodes"] = enrich_list(updated["featured_nodes"])
        if isinstance(updated.get("matches"), list):
            updated["matches"] = enrich_list(updated["matches"])
        if isinstance(updated.get("top_nodes"), list):
            updated["top_nodes"] = enrich_list(updated["top_nodes"])
        for system in updated.get("systems") or []:
            if isinstance(system, dict) and isinstance(system.get("top_nodes"), list):
                system["top_nodes"] = enrich_list(system["top_nodes"])
        entities = updated.get("entities")
        if isinstance(entities, dict):
            for entity in entities.values():
                if isinstance(entity, dict) and isinstance(entity.get("nodes"), list):
                    entity["nodes"] = enrich_list(entity["nodes"])

    if operation in {"neighbors", "trace", "impact", "search"} and not updated.get("evidence"):
        relations = updated.get("relations") or []
        if relations:
            updated["evidence"] = engine._evidence_for_relations(relations)

    return updated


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
    if isinstance(result, dict):
        # MCP-only enrichment. The document returned by format="cli" stays the
        # same as the CLI output; only the compact projection sees these fields.
        projected_result = result
        if operation == "uncertainty":
            projected_result = _mcp_uncertainty_result(
                engine,
                projected_result,
                selectors=selectors,
                query=query_text,
                relation_kinds=_as_list(relation),
            )
        elif operation == "evidence":
            projected_result = _mcp_evidence_result(
                engine,
                projected_result,
                selectors=selectors,
                query=query_text,
                relation_kinds=_as_list(relation),
                certainties=_as_list(certainty),
            )
        projected_result = _enrich_query_result(engine, operation, projected_result)
        if projected_result is not result:
            projection_document = {**document, "result": projected_result}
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

