"""Schema-specific compact projections (pure functions).

Each projector takes a full CLI-style result document and returns a compact
dict. Defaults / empty values are omitted by the caller via omit_empty.
"""
from __future__ import annotations

import re

from collections import Counter, OrderedDict
from typing import Any, Mapping, Sequence

from . import limits_catalog
from .encode import dumps
from .locations import format_loc, from_canonical_key, from_evidence, from_node
from .paging import (
    apply_byte_budget,
    apply_page,
    decode_cursor,
)
from .warnings import aggregate_problems


def _status_from_validation(document: Mapping[str, Any]) -> str:
    validation = document.get("validation") or {}
    status = validation.get("status")
    if status:
        return str(status)
    return "ok"


def _warnings(document: Mapping[str, Any], *, mode: str = "grouped") -> list[dict[str, Any]]:
    validation = document.get("validation") or {}
    problems = validation.get("problems") or []
    if mode == "all":
        return list(problems)
    if mode == "none":
        return []
    return aggregate_problems(problems)


def _attach_limits(
    out: dict[str, Any],
    document: Mapping[str, Any],
    ref_suffix: str,
    *,
    inline_limits: bool,
) -> None:
    ref = limits_catalog.remember_limits(ref_suffix, document.get("limits"))
    if inline_limits and document.get("limits"):
        out["limits"] = dict(document["limits"])
    else:
        out["limits_ref"] = ref


def _qn_node(node: Mapping[str, Any]) -> str:
    props = node.get("properties") or {}
    return str(props.get("qualified_name") or node.get("name") or "")


# ---------------------------------------------------------------------------
# Knowledge graph query
# ---------------------------------------------------------------------------

def project_knowledge_query(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    operation = document.get("operation") or (document.get("request") or {}).get("operation")
    if operation == "neighbors":
        return _project_neighbors(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    if operation == "search":
        return _project_search(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    if operation == "uncertainty":
        return _project_uncertainty(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    if operation == "evidence":
        return _project_evidence(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    if operation == "inspect":
        return _project_inspect(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    if operation in {"trace", "impact"}:
        return _project_trace(
            document,
            operation=operation,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    if operation in {"overview", "domain", "compare"}:
        return _project_summary_operation(
            document,
            operation=operation,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=inline_limits,
            warnings=warnings,
        )
    # Generic fallback: summary of result sizes.
    result = document.get("result") or {}
    out: dict[str, Any] = {
        "op": operation or "query",
        "summary": {
            "nodes": len(result.get("nodes") or []),
            "relations": len(result.get("relations") or []),
            "node_match_count": result.get("node_match_count"),
            "relation_match_count": result.get("relation_match_count"),
        },
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    return out


def _project_neighbors(
    document: Mapping[str, Any],
    *,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    result = document.get("result") or {}
    nodes = {n["node_id"]: n for n in (result.get("nodes") or []) if "node_id" in n}
    center_ids = list(result.get("center_ids") or [])
    center_id = center_ids[0] if center_ids else None
    center_node = nodes.get(center_id) if center_id else None

    center: dict[str, Any] = {}
    if center_id:
        center["id"] = center_id

    # Edges keep endpoint IDs only while paging; they are rewritten to indexes
    # into the page-local "nodes" list afterwards. The nodes list carries each
    # node's full ID, qualified name and reliable location, so dropping the
    # readable "edge" label loses neither names nor locations.
    evidence_by_rel: dict[str, list[Mapping[str, Any]]] = {}
    for item in result.get("evidence") or []:
        rid = str(item.get("relation_id") or "")
        if rid:
            evidence_by_rel.setdefault(rid, []).append(item)

    edges: list[dict[str, Any]] = []
    for rel in result.get("relations") or []:
        kind = rel.get("kind") or "?"
        edge: dict[str, Any] = {
            "from": rel.get("source_id"),
            "to": rel.get("target_id"),
            "rel_id": rel.get("relation_id"),
            "kind": kind,
        }
        certainty = rel.get("certainty") or "confirmed"
        if certainty != "confirmed":
            edge["certainty"] = certainty
            reasons = (rel.get("properties") or {}).get("resolution_reasons")
            if reasons:
                edge["why"] = list(reasons)
        rid = str(rel.get("relation_id") or "")
        ev_items = evidence_by_rel.get(rid) or []
        if ev_items:
            at = _evidence_at(ev_items[0])
            if at:
                edge["at"] = at
        if detail == "full":
            props = rel.get("properties") or {}
            if props:
                edge["properties"] = dict(props)
            if rel.get("evidence_ids"):
                edge["evidence_ids"] = list(rel["evidence_ids"])
        edges.append(edge)

    snapshot = str(document.get("snapshot") or document.get("source_graph") or "")[:64] or None
    window, page = apply_page(
        edges, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
    )
    out: dict[str, Any] = {
        "op": "neighbors",
        "center": center,
        "edges": list(window),
        "page": page,
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    out = _neighbors_index_nodes(out, nodes, center_id, result)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        out = _neighbors_byte_budget(
            out,
            nodes,
            center_id,
            result,
            max_bytes=max_bytes,
            snapshot=snapshot,
            page_offset=offset,
        )
    return out


def _neighbors_byte_budget(
    out: dict[str, Any],
    nodes: Mapping[str, Mapping[str, Any]],
    center_id: str | None,
    result: Mapping[str, Any],
    *,
    max_bytes: int | None,
    snapshot: str | None,
    page_offset: int,
) -> dict[str, Any]:
    """Trim page edges until the output, including its nodes list, fits.

    The generic budget counts the nodes list as fixed overhead, which would
    drop edges that fit once unused nodes are removed. Measure each candidate
    prefix after rebuilding the nodes list instead.
    """
    from .encode import size_bytes
    from .paging import clamp_max_bytes, encode_cursor

    budget = clamp_max_bytes(max_bytes)
    if size_bytes(dumps(out)) <= budget:
        return out
    edges = list(out.get("edges") or [])

    def candidate(count: int) -> dict[str, Any]:
        c = dict(out)
        c["edges"] = edges[:count]
        page = dict(c.get("page") or {})
        page["returned"] = count
        page.setdefault("total", len(edges) + page_offset)
        if count < len(edges):
            page["next_cursor"] = encode_cursor(offset=page_offset + count, snapshot=snapshot)
            c["truncated"] = True
        c["page"] = page
        return _neighbors_index_nodes(c, nodes, center_id, result, ids_are_indexes=True)

    best = 0
    for count in range(len(edges) - 1, -1, -1):
        if size_bytes(dumps(candidate(count))) <= budget:
            best = count
            break
    return candidate(best)


def _neighbors_index_nodes(
    out: dict[str, Any],
    nodes: Mapping[str, Mapping[str, Any]],
    center_id: str | None,
    result: Mapping[str, Any],
    *,
    ids_are_indexes: bool = False,
) -> dict[str, Any]:
    """Attach a page-local nodes list and point edges at it by index."""
    previous = list(out.get("nodes") or [])
    edges = [dict(e) for e in (out.get("edges") or [])]

    def resolve(value: Any) -> Any:
        if ids_are_indexes and isinstance(value, int) and 0 <= value < len(previous):
            return previous[value].get("id")
        return value

    order: list[str] = []
    if center_id:
        order.append(center_id)
    for edge in edges:
        for key in ("from", "to"):
            nid = resolve(edge.get(key))
            edge[key] = nid
            if nid is not None and nid not in order:
                order.append(nid)
    index = {nid: i for i, nid in enumerate(order)}

    fallback_names: dict[str, str] = {}
    for rel in result.get("relations") or []:
        if rel.get("source_id") and rel.get("source_name"):
            fallback_names.setdefault(rel["source_id"], str(rel["source_name"]))
        if rel.get("target_id") and rel.get("target_name"):
            fallback_names.setdefault(rel["target_id"], str(rel["target_name"]))

    node_list: list[dict[str, Any]] = []
    for nid in order:
        node = nodes.get(nid) or {}
        item: dict[str, Any] = {"id": nid}
        name = _qn_node(node) if node else fallback_names.get(nid, "")
        if name:
            item["name"] = name
        loc = from_node(node) if node else None
        if loc:
            item["at"] = loc
        node_list.append(item)

    for edge in edges:
        for key in ("from", "to"):
            if edge.get(key) in index:
                edge[key] = index[edge[key]]

    rebuilt: dict[str, Any] = {}
    for key, value in out.items():
        if key == "nodes":
            continue
        rebuilt[key] = value
        if key == "center":
            rebuilt["nodes"] = node_list
    if "nodes" not in rebuilt:
        rebuilt["nodes"] = node_list
    rebuilt["edges"] = edges
    return rebuilt


def _node_entry(node_id: Any, node: Mapping[str, Any] | None, fallback_name: str = "") -> dict[str, Any]:
    item: dict[str, Any] = {"id": node_id}
    name = _qn_node(node) if node else fallback_name
    if name:
        item["name"] = name
    if node and node.get("kind"):
        item["kind"] = node.get("kind")
    loc = from_node(node) if node else None
    if loc:
        item["at"] = loc
    return item


def _evidence_at(item: Mapping[str, Any]) -> str | None:
    line = item.get("line")
    end_line = item.get("end_line")
    return format_loc(
        item.get("path"),
        line if isinstance(line, int) else None,
        end_line if isinstance(end_line, int) else None,
    )


def _compact_evidence_item(item: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"id": item.get("evidence_id"), "rel_id": item.get("relation_id")}
    at = _evidence_at(item)
    if at:
        out["at"] = at
    if item.get("member"):
        out["member"] = item.get("member")
    return out


def _relation_entry(
    rel: Mapping[str, Any],
    index: Mapping[Any, int],
    *,
    detail: str,
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "from": index.get(rel.get("source_id"), rel.get("source_id")),
        "to": index.get(rel.get("target_id"), rel.get("target_id")),
        "rel_id": rel.get("relation_id"),
        "kind": rel.get("kind") or "?",
    }
    certainty = rel.get("certainty") or "confirmed"
    if certainty != "confirmed":
        entry["certainty"] = certainty
        reasons = (rel.get("properties") or {}).get("resolution_reasons")
        if reasons:
            entry["why"] = list(reasons)
    if detail == "full":
        props = rel.get("properties") or {}
        if props:
            entry["properties"] = dict(props)
    return entry


def _snapshot_of(document: Mapping[str, Any]) -> str | None:
    return str(document.get("snapshot") or document.get("source_graph") or "")[:64] or None


def _project_evidence(
    document: Mapping[str, Any],
    *,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    """Compact evidence: relations with endpoint names plus source locations (file:line)."""
    result = document.get("result") or {}
    nodes = {n["node_id"]: n for n in (result.get("nodes") or []) if "node_id" in n}
    relations = list(result.get("relations") or [])
    evidence = list(result.get("evidence") or [])
    by_relation: dict[Any, list[Mapping[str, Any]]] = {}
    for item in evidence:
        by_relation.setdefault(item.get("relation_id"), []).append(item)

    # Page by relation so each relation keeps all of its evidence locations.
    snapshot = _snapshot_of(document)
    window, page = apply_page(
        relations, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
    )

    def build(rels: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        order: list[Any] = []
        fallback: dict[Any, str] = {}
        for rel in rels:
            for id_key, name_key in (("source_id", "source_name"), ("target_id", "target_name")):
                nid = rel.get(id_key)
                if nid is not None and nid not in order:
                    order.append(nid)
                if nid is not None and rel.get(name_key):
                    fallback.setdefault(nid, str(rel[name_key]))
        index = {nid: i for i, nid in enumerate(order)}
        node_list = [_node_entry(nid, nodes.get(nid), fallback.get(nid, "")) for nid in order]
        rel_list: list[dict[str, Any]] = []
        ev_list: list[dict[str, Any]] = []
        for rel in rels:
            entry = _relation_entry(rel, index, detail=detail)
            items = by_relation.get(rel.get("relation_id"), [])
            if not items and rel.get("evidence_ids"):
                entry["evidence_ids"] = list(rel["evidence_ids"])
            rel_list.append(entry)
            ev_list.extend(_compact_evidence_item(item) for item in items)
        return node_list, rel_list, ev_list

    node_list, rel_list, ev_list = build(window)
    out: dict[str, Any] = {
        "op": "evidence",
        "nodes": node_list,
        "relations": rel_list,
        "evidence": ev_list,
        "page": page,
        "status": _status_from_validation(document),
    }
    if not relations and evidence:
        # Evidence without relations: still return the locations.
        out["evidence"] = [_compact_evidence_item(item) for item in evidence]
    if not relations and not evidence:
        request = document.get("request") or {}
        select = request.get("select") or []
        out["hint"] = (
            "no evidence rows for this select; pass a relation id (rel_id) from "
            "neighbors/trace, or select a node that participates in CALLS_FUNCTION/"
            "REFERENCES/DECLARES relations"
        )
        if select:
            out["select"] = select
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)

    if max_bytes is not None:
        from .encode import size_bytes
        from .paging import clamp_max_bytes, encode_cursor

        budget = clamp_max_bytes(max_bytes)
        if size_bytes(dumps(out)) > budget:
            offset, _ = decode_cursor(cursor)
            chosen = 0
            for count in range(len(window) - 1, -1, -1):
                cand_nodes, cand_rels, cand_ev = build(window[:count])
                cand = dict(out)
                cand.update({"nodes": cand_nodes, "relations": cand_rels, "evidence": cand_ev})
                cand_page = dict(page)
                cand_page["returned"] = count
                cand_page["next_cursor"] = encode_cursor(offset=offset + count, snapshot=snapshot)
                cand["page"] = cand_page
                cand["truncated"] = True
                if size_bytes(dumps(cand)) <= budget:
                    chosen = count
                    break
            cand_nodes, cand_rels, cand_ev = build(window[:chosen])
            out.update({"nodes": cand_nodes, "relations": cand_rels, "evidence": cand_ev})
            out_page = dict(page)
            out_page["returned"] = chosen
            out_page["next_cursor"] = encode_cursor(offset=offset + chosen, snapshot=snapshot)
            out["page"] = out_page
            out["truncated"] = True
    return out


def _project_inspect(
    document: Mapping[str, Any],
    *,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    """Compact inspect: each selected entity with its displayed relations.

    inspect itself carries no evidence records, only evidence_ids; locations of
    those relations are available through operation=evidence with rel_id.
    Relations folded by the source query are not invented here; degree keeps
    the full incident count so the fold is visible.
    """
    result = document.get("result") or {}
    entities = result.get("entities") or {}
    snapshot = _snapshot_of(document)

    projected: list[dict[str, Any]] = []
    for key, ent in entities.items():
        entity = ent.get("entity") or {}
        entity_id = entity.get("node_id") or key
        related = {n["node_id"]: n for n in (ent.get("neighbors") or []) if "node_id" in n}
        related.setdefault(entity_id, entity)
        # Identity (name, kind, at) lives once, in nodes[0].
        item: dict[str, Any] = {"id": entity_id}
        if ent.get("degree"):
            item["degree"] = dict(ent["degree"])
        relations = list(ent.get("relations") or [])
        order: list[Any] = [entity_id]
        fallback: dict[Any, str] = {}
        for rel in relations:
            for id_key, name_key in (("source_id", "source_name"), ("target_id", "target_name")):
                nid = rel.get(id_key)
                if nid is not None and nid not in order:
                    order.append(nid)
                if nid is not None and rel.get(name_key):
                    fallback.setdefault(nid, str(rel[name_key]))
        index = {nid: i for i, nid in enumerate(order)}
        item["nodes"] = [_node_entry(nid, related.get(nid), fallback.get(nid, "")) for nid in order]
        rel_entries = []
        for rel in relations:
            entry = _relation_entry(rel, index, detail=detail)
            if rel.get("evidence_ids"):
                entry["evidence_ids"] = list(rel["evidence_ids"])
            rel_entries.append(entry)
        window, page = apply_page(
            rel_entries, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
        )
        if len(window) < len(rel_entries) or cursor:
            item["_relation_offset"] = decode_cursor(cursor)[0]
            used = {0}
            for edge in window:
                for side in ("from", "to"):
                    if isinstance(edge.get(side), int):
                        used.add(edge[side])
            remap = {old: new for new, old in enumerate(sorted(used))}
            item["nodes"] = [item["nodes"][old] for old in sorted(used)]
            window = [
                {**edge, "from": remap.get(edge["from"], edge["from"]), "to": remap.get(edge["to"], edge["to"])}
                for edge in window
            ]
            item["page"] = page
        item["relations"] = window
        folded = (ent.get("degree") or {}).get("total")
        if isinstance(folded, int) and folded > len(relations):
            item["relations_not_shown"] = folded - len(relations)
        projected.append(item)

    out: dict[str, Any] = {
        "op": "inspect",
        "entities": projected,
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    if max_bytes is not None:
        out = _inspect_byte_budget(out, max_bytes=max_bytes, snapshot=snapshot, cursor=cursor)
    return out


def _inspect_relations_prefix(out: Mapping[str, Any], count: int) -> dict[str, Any]:
    """Keep the first `count` relations across entities, dropping unreferenced nodes."""
    remaining = count
    entities: list[dict[str, Any]] = []
    for ent in out.get("entities") or []:
        rels = list(ent.get("relations") or [])
        kept = rels[:remaining]
        remaining -= len(kept)
        item = dict(ent)
        used = {0}
        for edge in kept:
            for side in ("from", "to"):
                if isinstance(edge.get(side), int):
                    used.add(edge[side])
        order = sorted(used)
        remap = {old: new for new, old in enumerate(order)}
        nodes = list(ent.get("nodes") or [])
        item["nodes"] = [nodes[i] for i in order if i < len(nodes)]
        item["relations"] = [
            {**edge, "from": remap.get(edge["from"], edge["from"]), "to": remap.get(edge["to"], edge["to"])}
            for edge in kept
        ]
        entities.append(item)
    result = dict(out)
    result["entities"] = entities
    return result


def _inspect_byte_budget(
    out: dict[str, Any],
    *,
    max_bytes: int | None,
    snapshot: str | None,
    cursor: str | None,
) -> dict[str, Any]:
    """Trim inspect relations, not whole entities, until the output fits."""
    from .encode import size_bytes
    from .paging import clamp_max_bytes, encode_cursor

    budget = clamp_max_bytes(max_bytes)
    if size_bytes(dumps(out)) <= budget:
        return out
    entities = list(out.get("entities") or [])
    offset = 0
    if entities and isinstance(entities[0].get("_relation_offset"), int):
        offset = entities[0]["_relation_offset"]
    cleaned = []
    for ent in entities:
        ent = dict(ent)
        ent.pop("_relation_offset", None)
        cleaned.append(ent)
    out = dict(out)
    out["entities"] = cleaned
    total = sum(len(ent.get("relations") or []) for ent in cleaned)

    def candidate(count: int) -> dict[str, Any]:
        cand = _inspect_relations_prefix(out, count)
        cand["truncated"] = True
        page = dict(cand.get("page") or {})
        page["returned"] = count
        page.setdefault("total", total + offset)
        page["next_cursor"] = encode_cursor(offset=offset + count, snapshot=snapshot)
        cand["page"] = page
        return cand

    best = 0
    for count in range(total - 1, -1, -1):
        if size_bytes(dumps(candidate(count))) <= budget:
            best = count
            break
    return candidate(best)


def _trace_node_entry(
    node_id: Any,
    node: Mapping[str, Any] | None,
    fallback_name: str = "",
) -> dict[str, Any]:
    item: dict[str, Any] = {"id": node_id}
    name = _qn_node(node) if node else fallback_name
    if name:
        item["name"] = name
    if node and node.get("kind"):
        item["kind"] = node.get("kind")
    loc = from_node(node) if node else None
    if loc:
        item["at"] = loc
    if node and isinstance(node.get("distance"), int):
        item["distance"] = node["distance"]
    return item


def _trace_index_nodes(
    out: dict[str, Any],
    nodes: Mapping[str, Mapping[str, Any]],
    center_ids: Sequence[Any],
    result: Mapping[str, Any],
    *,
    ids_are_indexes: bool = False,
) -> dict[str, Any]:
    """Page-local nodes list (id, qualified name, kind, reliable location)."""
    previous = list(out.get("nodes") or [])
    edges = [dict(e) for e in (out.get("edges") or [])]

    def resolve(value: Any) -> Any:
        if ids_are_indexes and isinstance(value, int) and 0 <= value < len(previous):
            return previous[value].get("id")
        return value

    order: list[Any] = []
    for cid in center_ids:
        if cid not in order:
            order.append(cid)
    for edge in edges:
        for key in ("from", "to"):
            nid = resolve(edge.get(key))
            edge[key] = nid
            if nid is not None and nid not in order:
                order.append(nid)
    # Nodes the trace reached that no relation touches (for example an
    # isolated center) stay visible on the first page only.
    if (out.get("page") or {}).get("_trace_first"):
        for nid in result.get("_isolated_ids") or []:
            if nid not in order:
                order.append(nid)
    index = {nid: i for i, nid in enumerate(order)}

    fallback_names: dict[Any, str] = {}
    for rel in result.get("relations") or []:
        if rel.get("source_id") and rel.get("source_name"):
            fallback_names.setdefault(rel["source_id"], str(rel["source_name"]))
        if rel.get("target_id") and rel.get("target_name"):
            fallback_names.setdefault(rel["target_id"], str(rel["target_name"]))

    node_list = [_trace_node_entry(nid, nodes.get(nid), fallback_names.get(nid, "")) for nid in order]
    for edge in edges:
        for key in ("from", "to"):
            if edge.get(key) in index:
                edge[key] = index[edge[key]]

    rebuilt: dict[str, Any] = {}
    for key, value in out.items():
        if key == "nodes":
            continue
        rebuilt[key] = value
        if key == "centers" or (key == "op" and "centers" not in out):
            rebuilt["nodes"] = node_list
    if "nodes" not in rebuilt:
        rebuilt["nodes"] = node_list
    rebuilt["edges"] = edges
    return rebuilt


def _trace_byte_budget(
    out: dict[str, Any],
    nodes: Mapping[str, Mapping[str, Any]],
    center_ids: Sequence[Any],
    result: Mapping[str, Any],
    *,
    max_bytes: int | None,
    snapshot: str | None,
    page_offset: int,
) -> dict[str, Any]:
    from .encode import size_bytes
    from .paging import clamp_max_bytes, encode_cursor

    budget = clamp_max_bytes(max_bytes)
    if size_bytes(dumps(out)) <= budget:
        return out
    edges = list(out.get("edges") or [])

    def candidate(count: int) -> dict[str, Any]:
        c = dict(out)
        c["edges"] = edges[:count]
        page = dict(c.get("page") or {})
        page["returned"] = count
        page.setdefault("total", len(edges) + page_offset)
        if count < len(edges):
            page["next_cursor"] = encode_cursor(offset=page_offset + count, snapshot=snapshot)
        c["page"] = page
        c["truncated"] = True
        return _trace_index_nodes(c, nodes, center_ids, result, ids_are_indexes=True)

    best = 0
    for count in range(len(edges) - 1, -1, -1):
        if size_bytes(dumps(candidate(count))) <= budget:
            best = count
            break
    return candidate(best)


def _project_trace(
    document: Mapping[str, Any],
    *,
    operation: str,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    """Compact trace/impact: neighbors-style page-local nodes plus edges.

    Pages over relations; nodes that no returned relation touches are listed on
    the first page. The source truncated flag (the query hit its node cap) is
    reported as source_truncated so it is not confused with paging.
    """
    result = dict(document.get("result") or {})
    nodes = {n["node_id"]: n for n in (result.get("nodes") or []) if "node_id" in n}
    center_ids = list(result.get("center_ids") or [])

    edges: list[dict[str, Any]] = []
    touched: set[Any] = set()
    for rel in result.get("relations") or []:
        edge: dict[str, Any] = {
            "from": rel.get("source_id"),
            "to": rel.get("target_id"),
            "rel_id": rel.get("relation_id"),
            "kind": rel.get("kind") or "?",
        }
        certainty = rel.get("certainty") or "confirmed"
        if certainty != "confirmed":
            edge["certainty"] = certainty
            reasons = (rel.get("properties") or {}).get("resolution_reasons")
            if reasons:
                edge["why"] = list(reasons)
        if detail == "full":
            props = rel.get("properties") or {}
            if props:
                edge["properties"] = dict(props)
            if rel.get("evidence_ids"):
                edge["evidence_ids"] = list(rel["evidence_ids"])
        touched.add(rel.get("source_id"))
        touched.add(rel.get("target_id"))
        edges.append(edge)

    isolated = [nid for nid in nodes if nid not in touched]
    isolated.sort(key=lambda nid: (nid not in center_ids, str(nid)))
    result["_isolated_ids"] = isolated

    snapshot = _snapshot_of(document)
    window, page = apply_page(
        edges, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
    )
    offset, _ = decode_cursor(cursor)
    centers = [_trace_node_entry(cid, nodes.get(cid)) for cid in center_ids]
    out: dict[str, Any] = {
        "op": operation,
        "centers": centers,
        "direction": result.get("direction"),
        "depth": result.get("depth"),
        "edges": list(window),
        "page": page,
        "node_count": len(nodes),
        "relation_count": len(edges),
    }
    if result.get("truncated"):
        out["source_truncated"] = True
    out["status"] = _status_from_validation(document)
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    if offset == 0:
        page["_trace_first"] = True
    out = _trace_index_nodes(out, nodes, center_ids, result)
    if max_bytes is not None:
        out = _trace_byte_budget(
            out, nodes, center_ids, result,
            max_bytes=max_bytes, snapshot=snapshot, page_offset=offset,
        )
    if isinstance(out.get("page"), dict) and "_trace_first" in out["page"]:
        out["page"] = {k: v for k, v in out["page"].items() if k != "_trace_first"}
    return out


def _summary_node(node: Mapping[str, Any]) -> dict[str, Any]:
    return _node_entry(node.get("node_id"), node)


def _project_summary_operation(
    document: Mapping[str, Any],
    *,
    operation: str,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    """overview / domain / compare: keep the summary, add query entry points."""
    result = document.get("result") or {}
    snapshot = _snapshot_of(document)
    out: dict[str, Any] = {"op": operation}
    page_key: str | None = None

    if operation == "overview":
        out["counts"] = dict(result.get("raw_counts") or {})
        out["node_counts"] = dict(result.get("node_counts") or {})
        out["relation_counts"] = dict(result.get("relation_counts") or {})
        out["relation_certainty_counts"] = dict(result.get("relation_confidence_counts") or {})
        out["domain_counts"] = dict(result.get("domain_counts") or {})
        featured = [_summary_node(n) for n in (result.get("featured_nodes") or [])]
        if "matches" in result:
            out["match_count"] = result.get("match_count")
            items = [_summary_node(n) for n in (result.get("matches") or [])]
            page_key = "matches"
        else:
            items = featured
            page_key = "featured"
        window, page = apply_page(items, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None))
        out[page_key] = window
        out["page"] = page
        if "matches" in result and featured and detail == "full":
            out["featured"] = featured
        out["next"] = {
            "domain": "operation=domain lists systems and slices",
            "search": "operation=search with query=<name>",
            "inspect": "operation=inspect with select=<id>",
        }
    elif operation == "domain":
        systems = []
        for s in result.get("systems") or []:
            entry: dict[str, Any] = {
                "id": s.get("system_id"),
                "name": s.get("name"),
                "nodes": s.get("node_count"),
                "relation_counts": dict(s.get("relation_counts") or {}),
            }
            top = [_summary_node(n) for n in (s.get("top_nodes") or [])]
            if top:
                # Names + locations for the first few; keep top_node_ids at three
                # for compatibility with existing compact clients/tests.
                trimmed = []
                for node in top[:5]:
                    item = {k: node.get(k) for k in ("id", "name", "kind", "at") if node.get(k)}
                    trimmed.append(item)
                if detail == "full":
                    entry["top_nodes"] = trimmed
                else:
                    entry["top_nodes"] = trimmed[:3]
                    entry["top_node_ids"] = [n.get("id") for n in top[:3]]
                    if len(top) > 3:
                        entry["top_nodes_total"] = len(top)
            if s.get("folded_relation_counts"):
                entry["folded_relation_counts"] = dict(s["folded_relation_counts"])
            systems.append(entry)
        out["systems"] = systems
        cross = [
            {
                "from": c.get("source_system"),
                "kind": c.get("relation_kind"),
                "to": c.get("target_system"),
                "count": c.get("count"),
            }
            for c in (result.get("cross_system_relations") or [])
        ]
        out["cross_system"] = cross
        slices = []
        for sid, sl in (result.get("slices") or {}).items():
            entry = {
                "id": sl.get("slice_id") or sid,
                "name": sl.get("name"),
                "nodes": len(sl.get("node_ids") or sl.get("nodes") or []),
                "relations": len(sl.get("relation_ids") or sl.get("relations") or []),
            }
            if detail == "full":
                entry["members"] = [_summary_node(n) for n in (sl.get("nodes") or [])]
            slices.append(entry)
        if slices:
            out["slices"] = slices
        out["next"] = {
            "system": "operation=domain with select=<system id>",
            "slice": "operation=domain with select=<slice id>",
            "members": "operation=search with query=<name or system term>",
        }
    else:  # compare
        out["left"] = _summary_node(result.get("left") or {})
        out["right"] = _summary_node(result.get("right") or {})
        out["relation_kind_counts"] = dict(result.get("relation_kind_counts") or {})
        groups = [
            ("shared_neighbors", "shared_neighbor_ids"),
            ("only_left_neighbors", "only_left_neighbor_ids"),
            ("only_right_neighbors", "only_right_neighbor_ids"),
        ]
        # Neighbor ids are paged together as one flat list tagged by group, so
        # paging never drops a group. The source result carries ids only; names
        # and locations come from _neighbor_nodes when the caller supplies them.
        flat: list[dict[str, Any]] = []
        for label, key in groups:
            ids = list(result.get(key) or [])
            out[label + "_count"] = len(ids)
            lookup = result.get("_neighbor_nodes") or {}
            for nid in ids:
                item: dict[str, Any] = {"group": label, "id": nid}
                node = lookup.get(str(nid))
                if node:
                    details = _node_entry(nid, node)
                    item.update({k: v for k, v in details.items() if k != "id"})
                flat.append(item)
        window, page = apply_page(flat, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None))
        out["neighbors"] = window
        out["page"] = page
        page_key = "neighbors"
        out["next"] = {"inspect": "operation=inspect with select=<id>"}

    out["status"] = _status_from_validation(document)
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    if max_bytes is not None and page_key:
        offset, _ = decode_cursor(cursor)
        out = apply_byte_budget(out, list_keys=(page_key,), max_bytes=max_bytes, snapshot=snapshot, page_offset=offset)
    if max_bytes is not None and operation in {"domain", "overview"}:
        out = _summary_fit(out, max_bytes)
    return out


def _summary_fit(out: dict[str, Any], max_bytes: int) -> dict[str, Any]:
    """Shrink domain summary lists, marking what was left out."""
    from .encode import size_bytes
    from .paging import clamp_max_bytes

    budget = clamp_max_bytes(max_bytes)
    if size_bytes(dumps(out)) <= budget:
        return out
    out = dict(out)
    systems = [dict(s) for s in (out.get("systems") or [])]
    if any("top_node_ids" in s or "top_nodes" in s for s in systems):
        for s in systems:
            s.pop("top_node_ids", None)
            s.pop("top_nodes", None)
            s.pop("top_nodes_total", None)
        out["systems"] = systems
        out["top_nodes_omitted"] = True
        if size_bytes(dumps(out)) <= budget:
            return out
    cross = list(out.get("cross_system") or [])
    total = len(cross)
    while cross and size_bytes(dumps(out)) > budget:
        cross = cross[:-1]
        out["cross_system"] = cross
        out["cross_system_omitted"] = total - len(cross)
    return out


def _project_search(
    document: Mapping[str, Any],
    *,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    result = document.get("result") or {}
    request = document.get("request") or {}
    hits: list[dict[str, Any]] = []
    for node in result.get("nodes") or []:
        hit: dict[str, Any] = {
            "id": node.get("node_id"),
            "kind": node.get("kind"),
            "name": _qn_node(node),
        }
        at = from_node(node) or from_canonical_key(node.get("canonical_key"))
        if at:
            hit["at"] = at
        if detail == "full":
            hit["canonical_key"] = node.get("canonical_key")
            if node.get("properties"):
                hit["properties"] = dict(node["properties"])
        hits.append(hit)

    total = result.get("node_match_count", len(hits))
    snapshot = None
    window, page = apply_page(
        hits, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
    )
    # apply_page total is len(hits); prefer reported match_count when larger.
    page["total"] = total if isinstance(total, int) else page["total"]

    # Attach evidence locations for related relations when present so a search
    # can surface call sites / field declaration lines without a second hop.
    evidence_by_rel: dict[str, list[Mapping[str, Any]]] = {}
    for item in result.get("evidence") or []:
        rid = str(item.get("relation_id") or "")
        if rid:
            evidence_by_rel.setdefault(rid, []).append(item)

    related_rows: list[dict[str, Any]] = []
    for rel in result.get("relations") or []:
        row: dict[str, Any] = {
            "rel_id": rel.get("relation_id"),
            "kind": rel.get("kind"),
            "from": rel.get("source_name") or rel.get("source_id"),
            "to": rel.get("target_name") or rel.get("target_id"),
        }
        member = (rel.get("properties") or {}).get("member")
        if member:
            row["member"] = member
        certainty = rel.get("certainty") or "confirmed"
        if certainty != "confirmed":
            row["certainty"] = certainty
        rid = str(rel.get("relation_id") or "")
        ev_items = evidence_by_rel.get(rid) or []
        if ev_items:
            at = _evidence_at(ev_items[0])
            if at:
                row["at"] = at
        cleaned = {k: v for k, v in row.items() if v is not None}
        # Prefer rows with openable locations; skip nameless scaffolding.
        if cleaned.get("at") or detail == "full":
            related_rows.append(cleaned)

    out: dict[str, Any] = {
        "op": "search",
        "query": request.get("query"),
        "hits": window,
        "page": page,
        "status": _status_from_validation(document),
    }
    related_total = len(result.get("relations") or [])
    if related_rows:
        # Cap related rows in the first page to protect the 8 KB budget.
        out["related"] = related_rows[:8]
        out["related_relations_count"] = related_total
        if len(related_rows) > 8 or related_total > len(related_rows):
            out["related_truncated"] = True
    elif related_total:
        out["related_relations_count"] = related_total
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        out = apply_byte_budget(
            out,
            list_keys=("hits", "related"),
            max_bytes=max_bytes,
            snapshot=snapshot,
            page_offset=offset,
        )
    return out


def _project_uncertainty(
    document: Mapping[str, Any],
    *,
    detail: str,
    limit: int | None,
    cursor: str | None,
    max_bytes: int | None,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    result = document.get("result") or {}
    request = document.get("request") or {}
    relations = list(result.get("relations") or [])
    total = result.get("relation_match_count", len(relations))
    has_filters = bool(
        (request.get("select") or request.get("relation") or request.get("certainty") or request.get("kind"))
    )

    # Summary only when there are no filters and detail is summary/compact.
    if detail in {"summary", "compact"} and not has_filters:
        by_kind_certainty: Counter[str] = Counter()
        for rel in relations:
            kind = rel.get("kind") or "?"
            certainty = rel.get("certainty") or "confirmed"
            by_kind_certainty[f"{kind}|{certainty}"] += 1
        summary: dict[str, Any] = {
            "total_uncertain": total if isinstance(total, int) else len(relations),
            "by_kind_certainty": dict(by_kind_certainty),
        }
        if isinstance(total, int) and total > len(relations):
            summary["breakdown_scope"] = "page"
            summary["page_relations"] = len(relations)
        out: dict[str, Any] = {
            "op": "uncertainty",
            "summary": summary,
            "hint": "add relation/kind/select filters or detail=full to list items",
            "status": _status_from_validation(document),
        }
        grouped = _warnings(document, mode=warnings)
        if grouped:
            out["warnings"] = grouped
        _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
        return out

    # List relations with endpoint names and reliable locations.
    nodes = {n["node_id"]: n for n in (result.get("nodes") or []) if "node_id" in n}
    items: list[dict[str, Any]] = []
    for rel in relations:
        item: dict[str, Any] = {
            "rel_id": rel.get("relation_id"),
            "kind": rel.get("kind"),
            "from": rel.get("source_id"),
            "to": rel.get("target_id"),
            "certainty": rel.get("certainty"),
        }
        source = nodes.get(rel.get("source_id"))
        target = nodes.get(rel.get("target_id"))
        from_name = (_qn_node(source) if source else "") or rel.get("source_name")
        to_name = (_qn_node(target) if target else "") or rel.get("target_name")
        if from_name:
            item["from_name"] = from_name
        if to_name:
            item["to_name"] = to_name
        if source:
            at = from_node(source) or from_canonical_key(source.get("canonical_key"))
            if at:
                item["from_at"] = at
        if target:
            at = from_node(target) or from_canonical_key(target.get("canonical_key"))
            if at:
                item["to_at"] = at
        items.append(item)
    offset, _ = decode_cursor(cursor)
    window, page = apply_page(
        items, limit=limit, cursor=cursor, snapshot=None, unbounded=(limit is None)
    )
    page["total"] = total if isinstance(total, int) else page["total"]
    out = {
        "op": "uncertainty",
        "relations": window,
        "page": page,
        "status": _status_from_validation(document),
    }
    if has_filters and not items:
        out["hint"] = "no uncertain relations matched the given select/relation/certainty filters"
    _attach_limits(out, document, "knowledge_query", inline_limits=inline_limits)
    if max_bytes is not None:
        return apply_byte_budget(
            out, list_keys=("relations",), max_bytes=max_bytes, page_offset=offset
        )
    return out


# ---------------------------------------------------------------------------
# Scope / symbol
# ---------------------------------------------------------------------------

def project_scope(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    selection = document.get("selection") or {}
    evidence = selection.get("evidence") or {}
    loc = from_evidence(evidence)

    relations: list[dict[str, Any]] = []
    for item in document.get("items") or []:
        entry: dict[str, Any] = {
            "rel": item.get("relation_kind"),
            "target": item.get("target"),
            "status": item.get("status"),
        }
        resolution = item.get("resolution") or {}
        reason = resolution.get("reason") if isinstance(resolution, Mapping) else None
        if reason:
            entry["why"] = reason
        # Scope items rarely carry their own evidence; keep receiver as a clue.
        if item.get("receiver"):
            entry["receiver"] = item["receiver"]
        if detail == "full":
            if item.get("id"):
                entry["id"] = item["id"]
            if resolution:
                entry["resolution"] = dict(resolution)
        relations.append(entry)

    snapshot = document.get("snapshot")
    window, page = apply_page(
        relations, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
    )
    out: dict[str, Any] = {
        "tool": "ue_symbol",
        "kind": selection.get("kind") or document.get("level") or "function",
        "name": selection.get("name"),
        "loc": loc,
        "relations": window,
        "page": page,
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "source_scope", inline_limits=inline_limits)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        return apply_byte_budget(
            out,
            list_keys=("relations",),
            max_bytes=max_bytes,
            snapshot=str(snapshot) if snapshot else None,
            page_offset=offset,
        )
    return out


# ---------------------------------------------------------------------------
# Gameplay messages
# ---------------------------------------------------------------------------

def project_gameplay_messages(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    channels: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for op in document.get("operations") or []:
        channel = op.get("channel") or {}
        tag = channel.get("tag")
        if not tag:
            expression = channel.get("expression")
            tag = f"?{expression}" if expression is not None else "?unknown"
        bucket = channels.setdefault(
            tag,
            {"channel": tag, "publish": [], "subscribe": [], "unsubscribe": []},
        )
        operation = op.get("operation") or "publish"
        if operation not in bucket:
            bucket[operation] = []
        entry: dict[str, Any] = {
            "fn": op.get("function"),
            "at": from_evidence(op.get("evidence")),
        }
        payload = op.get("payload_type")
        if payload:
            entry["payload"] = payload
        channel_status = channel.get("status")
        if channel_status and channel_status != "static":
            entry["channel_status"] = channel_status
        elif detail == "full" and channel_status:
            entry["channel_status"] = channel_status
        # Prototype kept channel_status even when static; keep for parity when
        # detail=compact by including it (omit_empty will drop default static
        # if we mark it as default — DEFAULTS has channel_status=static).
        if channel_status:
            entry["channel_status"] = channel_status
        bucket[operation].append(entry)

    channel_list = list(channels.values())
    # Channel list is the primary unit; page across channels.
    snapshot = None
    window, page = apply_page(
        channel_list,
        limit=limit,
        cursor=cursor,
        snapshot=snapshot,
        unbounded=(limit is None),
    )
    out: dict[str, Any] = {
        "tool": "ue_message_flow",
        "channels": window,
        "page": page,
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "gameplay_messages", inline_limits=inline_limits)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        return apply_byte_budget(
            out, list_keys=("channels",), max_bytes=max_bytes, snapshot=snapshot, page_offset=offset
        )
    return out


# ---------------------------------------------------------------------------
# Config graph
# ---------------------------------------------------------------------------

def project_config_graph(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    declarations = list(document.get("declarations") or [])
    with_refs = [decl for decl in declarations if decl.get("references")]

    if detail == "summary":
        return _config_summary(document, with_refs, inline_limits=inline_limits, warnings=warnings)

    refs: list[dict[str, Any]] = []
    for decl in with_refs:
        entry: dict[str, Any] = {
            "key": f"[{decl.get('section')}] {decl.get('operator', '')}{decl.get('key')}",
            "refs": [ref.get("target") for ref in (decl.get("references") or []) if ref.get("target")],
            "at": from_evidence(decl.get("evidence")),
        }
        refs.append(entry)

    snapshot = None
    window, page = apply_page(
        refs, limit=limit, cursor=cursor, snapshot=snapshot, unbounded=(limit is None)
    )
    out: dict[str, Any] = {
        "tool": "ue_config_refs",
        "declarations_total": document.get("declaration_count", len(declarations)),
        "with_references": len(with_refs),
        "references": window,
        "page": page,
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "config", inline_limits=inline_limits)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        return apply_byte_budget(
            out, list_keys=("references",), max_bytes=max_bytes, snapshot=snapshot, page_offset=offset
        )
    return out


def _config_summary(
    document: Mapping[str, Any],
    with_refs: Sequence[Mapping[str, Any]],
    *,
    inline_limits: bool,
    warnings: str,
) -> dict[str, Any]:
    kind_counts: Counter[str] = Counter()
    file_counts: Counter[str] = Counter()
    for decl in with_refs:
        evidence = decl.get("evidence") or {}
        path = evidence.get("path")
        if path:
            file_counts[str(path)] += 1
        for ref in decl.get("references") or []:
            kind = ref.get("kind") or "unknown"
            kind_counts[str(kind)] += 1

    top_files = file_counts.most_common(10)
    primary_raw = document.get("primary_asset_types") or []
    primary: list[Any] = []
    for item in primary_raw:
        if isinstance(item, Mapping):
            primary.append(item.get("primary_asset_type") or item.get("name") or item)
        else:
            primary.append(item)
    out: dict[str, Any] = {
        "summary": {
            "config_files": len(document.get("config_files") or []),
            "declarations": document.get("declaration_count", len(document.get("declarations") or [])),
            "declarations_with_references": len(with_refs),
            "references_by_kind": dict(kind_counts),
            "files_with_references": len(file_counts),
            "top_files": [list(pair) for pair in top_files],
        },
        "primary_asset_types": primary,
        "hint": "filter by file/section/key/target to list references",
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "config", inline_limits=inline_limits)
    return out


# ---------------------------------------------------------------------------
# Dependencies / call graph
# ---------------------------------------------------------------------------

def project_dependencies(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    call_graph = document.get("call_graph") or {}
    edges_in = list(call_graph.get("edges") or [])

    if detail == "summary":
        by_resolution: Counter[str] = Counter(
            str(edge.get("resolution") or "confirmed") for edge in edges_in
        )
        out: dict[str, Any] = {
            "tool": "ue_references",
            "kind": "call_graph",
            "summary": {
                "edges": len(edges_in),
                "by_resolution": dict(by_resolution),
                "unresolved_count": call_graph.get("unresolved_count"),
                "candidate_count": call_graph.get("candidate_count"),
                "by_reason": dict(call_graph.get("resolution_reason_counts") or {}),
            },
            "hint": "detail=compact or filter by symbol to list edges with locations",
            "status": _status_from_validation(document),
        }
        grouped = _warnings(document, mode=warnings)
        if grouped:
            out["warnings"] = grouped
        _attach_limits(out, document, "call_graph", inline_limits=inline_limits)
        return out

    edges: list[dict[str, Any]] = []
    for edge in edges_in:
        entry: dict[str, Any] = {
            "s": edge.get("source"),
            "t": edge.get("target"),
            "k": edge.get("kind"),
            # Location of the call site — required by §1.1; prototype omitted
            # this and understated size. Prefer evidence path:line.
            "at": from_evidence(edge.get("evidence")),
        }
        resolution = edge.get("resolution") or "confirmed"
        if resolution != "confirmed":
            entry["r"] = resolution
            reasons = edge.get("resolution_reasons")
            if reasons:
                entry["why"] = list(reasons)
        if detail == "full":
            if edge.get("source_id"):
                entry["source_id"] = edge["source_id"]
            if edge.get("target_id"):
                entry["target_id"] = edge["target_id"]
            if edge.get("callee"):
                entry["callee"] = edge["callee"]
        edges.append(entry)

    unresolved = list(call_graph.get("unresolved_calls") or [])
    top = Counter(u.get("callee") for u in unresolved).most_common(15)
    unresolved_summary = {
        "count": call_graph.get("unresolved_count", len(unresolved)),
        "by_reason": dict(call_graph.get("resolution_reason_counts") or {}),
        "top_callees": [list(pair) for pair in top],
    }

    # Full edge list is huge; default paging applies. Pass limit=None for the
    # complete compact projection (section-2 size targets).
    window, page = apply_page(
        edges, limit=limit, cursor=cursor, snapshot=None, unbounded=(limit is None)
    )
    out = {
        "tool": "ue_references",
        "kind": "call_graph",
        "edges": window,
        "unresolved_summary": unresolved_summary,
        "page": page,
        "hint": "detail=full or filter by symbol to list unresolved call sites",
        "status": _status_from_validation(document),
    }
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "call_graph", inline_limits=inline_limits)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        out = apply_byte_budget(
            out, list_keys=("edges",), max_bytes=max_bytes, page_offset=offset
        )
    return out


# ---------------------------------------------------------------------------
# Project overview (assembled input, not a single CLI schema)
# ---------------------------------------------------------------------------

def project_overview(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    """Project an already-assembled overview document.

    Expected keys (any subset): project, engine_association, modules,
    plugins_declared / Plugins, targets / items, build_rules, local_plugins,
    editor, validation, limits.
    """
    modules_in = document.get("modules") or []
    modules = []
    for mod in modules_in:
        if isinstance(mod, Mapping):
            modules.append({
                "name": mod.get("name", mod.get("Name")),
                "type": mod.get("type", mod.get("Type")),
            })

    plugins_declared = document.get("plugins_declared")
    if plugins_declared is None and document.get("Plugins") is not None:
        plugins = list(document.get("Plugins") or [])
        plugins_declared = {
            "total": len(plugins),
            "enabled": sum(1 for p in plugins if p.get("Enabled")),
            "disabled": [p.get("Name") for p in plugins if not p.get("Enabled")],
        }

    targets_in = document.get("targets") or document.get("items") or []
    targets = []
    for item in targets_in:
        if not isinstance(item, Mapping):
            continue
        targets.append({
            "name": item.get("name"),
            "type": item.get("type", item.get("target_type")),
            "modules": item.get("modules", item.get("extra_module_names")),
        })

    out: dict[str, Any] = {
        "tool": "ue_project_overview",
        "project": document.get("project") or document.get("FileVersion") and document.get("project"),
        "engine_association": document.get("engine_association") or document.get("EngineAssociation"),
        "modules": modules,
        "plugins_declared": plugins_declared,
        "targets": targets,
        "build_rules": list(document.get("build_rules") or []),
        "local_plugins": list(document.get("local_plugins") or []),
        "editor": document.get("editor") or {"sessions": "not probed"},
        "status": _status_from_validation(document) if document.get("validation") else "ok",
    }
    # Prefer explicit project filename when provided.
    if document.get("project"):
        out["project"] = document["project"]
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "project_overview", inline_limits=inline_limits)
    return out

# ---------------------------------------------------------------------------
# Editor assets (live Editor evidence)
# ---------------------------------------------------------------------------

_EDITOR_SCHEMAS = {
    "ue_editor_inspect_blueprint",
    "ue_editor_find_blueprint_references",
    "ue_editor_scan_blueprint_structure",
    "ue_editor_export_asset_graph",
    "ue_editor_scan_data_tables",
    "ue_editor_scan_data_assets",
    "ue_editor_scan_primary_assets",
    "ue_editor_scan_level_actors",
    "ue_editor_scan_gameplay_messages",
}


def _editor_identity(document: Mapping[str, Any]) -> dict[str, Any]:
    editor = document.get("editor") or {}
    out: dict[str, Any] = {}
    for key in ("node_id", "project", "project_root", "engine_version", "user"):
        if editor.get(key) not in (None, ""):
            out[key if key != "project_root" else "project"] = editor.get(key)
    # Prefer explicit project_root naming when present.
    if editor.get("project_root"):
        out["project"] = editor.get("project_root")
    if editor.get("node_id"):
        out["node_id"] = editor.get("node_id")
    if editor.get("engine_version"):
        out["engine_version"] = editor.get("engine_version")
    return out


def _asset_loc(asset: str | None, *, graph: str | None = None, node: str | None = None, prop: str | None = None) -> str | None:
    if not asset:
        return None
    parts = [str(asset)]
    if graph:
        parts.append(str(graph))
    if node:
        parts.append(str(node))
    if prop:
        parts.append(str(prop))
    return "/".join(parts) if len(parts) == 1 else " :: ".join(parts)




_OPAQUE_EDITOR_STRUCT_RE = re.compile(r"<Struct\s+'[^']+'\s*\(0x[0-9A-Fa-f]+\)")

_CONTAINER_TAG_UNREADABLE = (
    "gameplay tag names inside this container are not exposed by the "
    "Unreal Python wrapper for this value"
)


def _is_opaque_editor_text(value: Any) -> bool:
    return isinstance(value, str) and (
        value.startswith("<Struct ") or bool(_OPAQUE_EDITOR_STRUCT_RE.search(value))
    )


def _snake_editor_name(name: str) -> str:
    out: list[str] = []
    for index, char in enumerate(name):
        if char.isupper() and index and (
            name[index - 1].islower()
            or (index + 1 < len(name) and name[index + 1].islower())
        ):
            out.append("_")
        out.append(char.lower())
    return "".join(out)


def _drop_equal_editor_duplicates(props: dict[str, Any]) -> dict[str, Any]:
    """Drop PascalCase keys that repeat a snake_case key with the same value."""
    groups: dict[str, list[str]] = {}
    for name in props:
        groups.setdefault(_snake_editor_name(str(name)).casefold(), []).append(name)
    drop: set[str] = set()
    for names in groups.values():
        if len(names) < 2:
            continue
        snake = [n for n in names if n == _snake_editor_name(n)]
        keep = snake[0] if snake else names[0]
        for other in names:
            if other != keep and props[other] == props[keep]:
                drop.add(other)
    if not drop:
        return props
    return {name: item for name, item in props.items() if name not in drop}


def _compact_editor_tag_container(value: Mapping[str, Any]) -> Any:
    tags: list[Any] = []
    unread = int(value.get("unavailable_count") or 0)
    for tag in value.get("tags") or []:
        if isinstance(tag, Mapping):
            if tag.get("kind") == "gameplay_tag" and not _is_opaque_editor_text(tag.get("tag")):
                tags.append(tag.get("tag"))
            else:
                unread += 1
            continue
        if _is_opaque_editor_text(tag):
            unread += 1
            continue
        tags.append(tag)
    if unread and not tags:
        out: dict[str, Any] = {
            "unavailable": True,
            "reason": str(value.get("unavailable_reason") or _CONTAINER_TAG_UNREADABLE),
            "tag_count": unread,
        }
        if value.get("type"):
            out["type"] = value.get("type")
        return out
    if unread:
        return {
            "tags": tags,
            "unavailable_count": unread,
            "reason": str(value.get("unavailable_reason") or _CONTAINER_TAG_UNREADABLE),
        }
    return tags


def _compact_editor_references(refs: Any) -> tuple[list[str], int]:
    """Unique reference targets; opaque address strings are counted, not echoed."""
    targets: list[str] = []
    seen: set[str] = set()
    opaque = 0
    for ref in refs or []:
        if isinstance(ref, Mapping) and ref.get("target"):
            target = str(ref.get("target"))
        elif isinstance(ref, str):
            target = ref
        else:
            continue
        if _is_opaque_editor_text(target):
            opaque += 1
            continue
        if target not in seen:
            seen.add(target)
            targets.append(target)
    return targets, opaque


def _compact_editor_value(value, *, detail: str = "compact"):
    """Reduce a CLI serialized Editor property value for MCP compact output.

    Keeps reliable locations (paths, tags, nested struct fields). Opaque
    ``<Struct ... 0x...>`` strings are marked unavailable rather than echoed
    as if they were the value (design 6.1).
    """
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if not isinstance(value, Mapping):
        return value
    kind = str(value.get("kind") or "")
    if kind == "object":
        path = value.get("path")
        if detail == "full":
            out = {"path": path}
            if value.get("class"):
                out["class"] = value.get("class")
            if value.get("type"):
                out["type"] = value.get("type")
            return out
        return path
    if kind == "gameplay_tag":
        tag = value.get("tag")
        if _is_opaque_editor_text(tag):
            return {
                "unavailable": True,
                "reason": "gameplay tag name is not exposed by the Unreal Python wrapper for this value",
            }
        return tag
    if kind == "gameplay_tag_container":
        return _compact_editor_tag_container(value)
    if kind == "primary_asset_id":
        return value.get("id")
    if kind in {"string", "integer", "number", "boolean", "null", "enum"}:
        return value.get("value")
    if kind == "unavailable":
        out = {"unavailable": True, "reason": value.get("reason")}
        if value.get("type"):
            out["type"] = value.get("type")
        return out
    if kind == "array":
        items = [
            _compact_editor_value(item, detail=detail)
            for item in (value.get("items") or [])
        ]
        out = {"items": items}
        if value.get("truncated_count"):
            out["truncated_count"] = value.get("truncated_count")
        return out
    if kind == "struct":
        props = value.get("properties") or {}
        return _drop_equal_editor_duplicates(
            {
                name: _compact_editor_value(item, detail=detail)
                for name, item in props.items()
            }
        )
    if kind == "text":
        text_value = str(value.get("value") or "")
        if text_value.startswith("<Struct ") or " (0x" in text_value:
            out = {
                "unavailable": True,
                "reason": "struct fields are not exposed by the Unreal Python wrapper for this value",
            }
            if value.get("type"):
                out["type"] = value.get("type")
            return out
        return text_value
    if kind == "truncated":
        return {"truncated": True, "type": value.get("type")}
    return value


def _asset_graph_dependencies(deps) -> tuple[list[str], dict[str, list[str]]]:
    """Flatten dependency categories into a unique path list plus by-category map."""
    by_category: dict[str, list[str]] = {}
    ordered: list[str] = []
    seen: set[str] = set()
    if not isinstance(deps, Mapping):
        return ordered, by_category
    for category, entries in deps.items():
        paths: list[str] = []
        for entry in entries or []:
            if isinstance(entry, str):
                path = entry
            elif isinstance(entry, Mapping):
                path = (
                    entry.get("package")
                    or entry.get("path")
                    or entry.get("asset")
                    or entry.get("object_path")
                )
            else:
                path = None
            if not path:
                continue
            path = str(path)
            paths.append(path)
            key = path.casefold()
            if key not in seen:
                seen.add(key)
                ordered.append(path)
        if paths:
            by_category[str(category)] = paths
    return ordered, by_category


def project_editor_assets(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    """Compact projection for live Editor scan documents (design 3.6, 1.1)."""
    schema = str(document.get("schema_version") or "")
    kind = str(document.get("kind") or "")
    items: list[dict[str, Any]] = []

    if schema == "ue_editor_inspect_blueprint" or kind == "blueprint":
        asset = document.get("asset")
        for graph in document.get("graphs") or []:
            graph_name = graph.get("name")
            for node in graph.get("nodes") or []:
                item = {
                    "asset": asset,
                    "graph": graph_name,
                    "node": node.get("title") or node.get("class"),
                    "at": _asset_loc(asset, graph=graph_name, node=node.get("title") or node.get("object_path")),
                }
                if detail == "full" and node.get("object_path"):
                    item["object_path"] = node.get("object_path")
                items.append(item)
            if not graph.get("nodes"):
                items.append(
                    {
                        "asset": asset,
                        "graph": graph_name,
                        "at": _asset_loc(asset, graph=graph_name),
                        "node_count": graph.get("node_count"),
                    }
                )
        if not items and asset:
            items.append({"asset": asset, "at": str(asset)})

    elif schema == "ue_editor_find_blueprint_references" or kind == "blueprint_references":
        for match in document.get("matches") or document.get("references") or []:
            asset = match.get("asset") or match.get("blueprint")
            items.append(
                {
                    "asset": asset,
                    "target": match.get("target"),
                    "graph": match.get("graph"),
                    "node": match.get("node") or match.get("title"),
                    "field": match.get("field") or match.get("property"),
                    "at": _asset_loc(
                        asset,
                        graph=match.get("graph"),
                        node=match.get("node") or match.get("title"),
                        prop=match.get("field") or match.get("property"),
                    ),
                }
            )

    elif schema == "ue_editor_scan_blueprint_structure" or kind == "blueprint_structure":
        for bp in document.get("blueprints") or []:
            asset = bp.get("asset")
            base = {
                "asset": asset,
                "at": str(asset) if asset else None,
                "parent": (bp.get("parent_class") or bp.get("parent")),
                "graph_count": len(bp.get("graphs") or []),
                "variable_count": len(bp.get("variables") or []),
                "reference_count": len(bp.get("references") or []),
            }
            if detail == "full":
                base["graphs"] = [
                    {"name": g.get("name"), "node_count": g.get("node_count")}
                    for g in (bp.get("graphs") or [])[:20]
                ]
            items.append(base)

    elif schema == "ue_editor_export_asset_graph" or kind == "asset_graph":
        for row in document.get("packages") or []:
            package = row.get("package") or row.get("asset")
            deps = row.get("dependencies") or {}
            dep_paths, by_category = _asset_graph_dependencies(deps)
            # Prefer class from nested assets[0] when package row omits it.
            asset_class = row.get("class") or row.get("asset_class")
            if not asset_class:
                nested = row.get("assets") or []
                if nested and isinstance(nested[0], Mapping):
                    asset_class = nested[0].get("class")
            item = {
                "asset": package,
                "class": asset_class,
                "at": str(package) if package else None,
                "dependency_count": len(dep_paths),
            }
            if dep_paths:
                item["dependencies"] = dep_paths
                if detail == "full" and by_category:
                    item["dependencies_by_category"] = by_category
            items.append(item)

    elif schema == "ue_editor_scan_data_tables" or kind == "data_table":
        for table in document.get("data_tables") or []:
            asset = table.get("asset")
            rows = table.get("rows") or table.get("row_names") or []
            items.append(
                {
                    "asset": asset,
                    "at": str(asset) if asset else None,
                    "row_count": table.get("row_count") or len(rows),
                    "struct": table.get("row_struct") or table.get("struct"),
                }
            )
            if detail == "full":
                for row in list(rows)[:20]:
                    if isinstance(row, Mapping):
                        items.append(
                            {
                                "asset": asset,
                                "row": row.get("name") or row.get("row_name"),
                                "at": _asset_loc(asset, prop=str(row.get("name") or row.get("row_name") or "")),
                            }
                        )

    elif schema == "ue_editor_scan_data_assets" or kind == "data_asset":
        for asset_row in document.get("data_assets") or []:
            asset = asset_row.get("asset")
            prop_rows = (
                asset_row.get("properties")
                or asset_row.get("values")
                or asset_row.get("observed_properties")
                or []
            )
            for prop in prop_rows:
                if isinstance(prop, Mapping):
                    name = prop.get("name") or prop.get("property")
                    item = {
                        "asset": asset,
                        "property": name,
                        "at": _asset_loc(asset, prop=name),
                    }
                    if "value" in prop:
                        item["value"] = _compact_editor_value(
                            prop.get("value"), detail=detail
                        )
                    refs = prop.get("references") or []
                    if refs:
                        targets, opaque_refs = _compact_editor_references(refs)
                        if targets:
                            item["references"] = targets
                        if opaque_refs:
                            item["references_unavailable"] = opaque_refs
                    items.append(item)
                else:
                    items.append(
                        {
                            "asset": asset,
                            "property": str(prop),
                            "at": _asset_loc(asset, prop=str(prop)),
                        }
                    )
            if not prop_rows:
                items.append({"asset": asset, "at": str(asset) if asset else None})

    elif schema == "ue_editor_scan_primary_assets" or kind == "primary_assets":
        for row in document.get("primary_assets") or document.get("assets") or []:
            ident = row.get("id") if isinstance(row.get("id"), Mapping) else {}
            asset_type = (
                ident.get("type")
                or row.get("primary_asset_type")
                or row.get("type")
            )
            name = (
                ident.get("name")
                or row.get("primary_asset_name")
                or row.get("name")
            )
            location = row.get("object_path") or row.get("asset") or row.get("package")
            item = {
                "type": asset_type,
                "name": name,
                "asset": location,
                "at": str(location) if location else None,
            }
            if not location and asset_type and name:
                # No object path recorded: the Primary Asset id still locates it.
                item["at"] = f"{asset_type}:{name}"
            items.append(item)

    elif schema == "ue_editor_scan_level_actors" or kind == "level_actors":
        world = document.get("world") or document.get("map") or document.get("level")
        if isinstance(world, Mapping):
            world_path = world.get("object_path") or world.get("package") or world.get("name")
        else:
            world_path = world
        mismatch = None
        unavailable = document.get("unavailable") or {}
        if isinstance(unavailable, Mapping):
            mismatch = unavailable.get("level_actors")
        if isinstance(mismatch, Mapping):
            items.append(
                {
                    "asset": mismatch.get("requested_asset"),
                    "loaded_world": mismatch.get("loaded_world") or world_path,
                    "at": mismatch.get("requested_asset"),
                    "unavailable": True,
                    "reason": mismatch.get("reason"),
                }
            )
        else:
            for actor in document.get("actors") or []:
                name = actor.get("name") or actor.get("actor") or actor.get("label")
                level_path = world_path or actor.get("world")
                if level_path:
                    at = _asset_loc(str(level_path), node=name)
                else:
                    at = actor.get("object_path")
                item = {
                    "actor": name,
                    "class": actor.get("class") or actor.get("class_path"),
                    "at": at,
                }
                if world_path:
                    item["world"] = world_path
                items.append(item)
            if not (document.get("actors") or []) and world_path:
                items.append({"world": world_path, "at": str(world_path), "actor_count": 0})

    elif schema == "ue_editor_scan_gameplay_messages":
        for op in document.get("operations") or []:
            channel = op.get("channel") or {}
            items.append(
                {
                    "operation": op.get("operation"),
                    "channel": channel.get("tag") or channel.get("expression"),
                    "asset": op.get("asset"),
                    "graph": op.get("graph"),
                    "node": op.get("node"),
                    "at": _asset_loc(op.get("asset"), graph=op.get("graph"), node=op.get("node")),
                }
            )

    snapshot = None
    window, page = apply_page(
        items,
        limit=limit,
        cursor=cursor,
        snapshot=snapshot,
        unbounded=(limit is None),
    )
    out: dict[str, Any] = {
        "tool": "ue_editor_assets",
        "kind": kind or schema.replace("ue_editor_", ""),
        "evidence_source": document.get("evidence_source") or "editor_live",
        "editor": _editor_identity(document),
        "items": window,
        "page": page,
        "status": _status_from_validation(document),
    }
    if document.get("unavailable"):
        out["unavailable"] = document.get("unavailable")
    if document.get("capabilities"):
        out["capabilities"] = document.get("capabilities")
    dirty = (document.get("editor_state") or {}).get("dirty_packages") or []
    if dirty:
        out["dirty_packages"] = len(dirty) if detail != "full" else dirty
    grouped = _warnings(document, mode=warnings)
    if grouped:
        out["warnings"] = grouped
    _attach_limits(out, document, "editor_assets", inline_limits=inline_limits)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        window = list(out.get("items") or [])
        out = apply_byte_budget(
            out, list_keys=("items",), max_bytes=max_bytes, snapshot=snapshot, page_offset=offset
        )
        out = retain_oversized_editor_item(
            out,
            window,
            max_bytes=max_bytes,
            page_offset=offset,
            snapshot=snapshot,
        )
    return out


def retain_oversized_editor_item(
    out: dict[str, Any],
    window: Sequence[Any],
    *,
    max_bytes: int | None,
    page_offset: int = 0,
    snapshot: str | None = None,
) -> dict[str, Any]:
    """Keep a smaller projection when the first item alone exceeds the budget.

    The generic byte budget drops every item when the first one does not fit,
    leaving an empty page whose next_cursor stays at the same offset. Here the
    oversized item is replaced by a reduced projection (location first, then as
    much value as fits) that is explicitly marked ``detail_omitted``. The cursor
    advances past that item so paging cannot stall.
    """
    from .encode import size_bytes
    from .paging import clamp_max_bytes, encode_cursor

    if max_bytes is None or not window:
        return out
    if out.get("items"):
        return out
    budget = clamp_max_bytes(max_bytes)
    first = window[0]
    if not isinstance(first, Mapping):
        return out
    total = (out.get("page") or {}).get("total")
    if not isinstance(total, int):
        total = page_offset + len(window)
    has_more = page_offset + 1 < total

    def build(item: dict[str, Any]) -> dict[str, Any]:
        candidate = dict(out)
        candidate["items"] = [item]
        page = dict(candidate.get("page") or {})
        page["returned"] = 1
        page["total"] = total
        if has_more:
            page["next_cursor"] = encode_cursor(offset=page_offset + 1, snapshot=snapshot)
        else:
            page.pop("next_cursor", None)
        candidate["page"] = page
        candidate["truncated"] = True
        return candidate

    for reduced in _reduced_editor_item_candidates(dict(first)):
        candidate = build(reduced)
        if size_bytes(dumps(candidate)) <= budget:
            return candidate
    return out


def _reduced_editor_item_candidates(item: dict[str, Any]) -> list[dict[str, Any]]:
    note = (
        "item exceeds the byte budget; a reduced projection is shown and the "
        "omitted detail is marked. Raise max_bytes or use format=cli for the full item."
    )
    candidates: list[dict[str, Any]] = []
    if "references" in item:
        without_refs = dict(item)
        without_refs.pop("references", None)
        without_refs["detail_omitted"] = ["references"]
        without_refs["detail_note"] = note
        candidates.append(without_refs)
    location_keys = [
        key
        for key in (
            "asset", "property", "at", "world", "graph", "node", "row",
            "name", "type", "class", "operation", "channel", "target",
        )
        if key in item
    ]
    value = item.get("value")
    if isinstance(value, Mapping) and isinstance(value.get("items"), list):
        elements = value["items"]
        for count in range(len(elements) - 1, 0, -1):
            partial = {key: item[key] for key in location_keys}
            partial["value"] = {
                "items": elements[:count],
                "omitted_count": len(elements) - count,
            }
            omitted = ["value.items"]
            if "references" in item:
                omitted.append("references")
            partial["detail_omitted"] = omitted
            partial["detail_note"] = note
            candidates.append(partial)
    location = {key: item[key] for key in location_keys} or dict(item)
    omitted = [key for key in item if key not in location]
    location["detail_omitted"] = omitted or ["detail"]
    location["detail_note"] = note
    candidates.append(location)
    return candidates
