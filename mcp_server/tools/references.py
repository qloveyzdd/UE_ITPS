"""ue_references: project-local C++ calls, inheritance and fields (design 3.4)."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from compact import omit_empty
from compact import project as project_document
from compact.encode import size_bytes
from compact.locations import from_evidence
from compact.paging import CursorStale, apply_byte_budget, apply_page, clamp_max_bytes, decode_cursor
from compact.warnings import aggregate_problems

from ..analysis import cached_dependency_document
from ..context import ServerConfig, resolve_project_argument
from ..errors import ToolInputError, ToolOutcome

KIND_MAP = {"calls": "direct_call", "inherits": "inheritance", "fields": "field"}
DIRECTIONS = ("callers", "callees", "both")


def _symbol_simple(name: str) -> str:
    text = str(name or "")
    if "::" in text:
        text = text.rsplit("::", 1)[-1]
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    # Drop trailing template args / call parens fragments: Foo<Bar> / Foo()
    for sep in ("<", "("):
        if sep in text:
            text = text.split(sep, 1)[0]
    return text


def _symbol_matches(name: str, symbol: str) -> bool:
    if not name:
        return False
    if name == symbol:
        return True
    if symbol in name.split("::"):
        return True
    if name.endswith("::" + symbol):
        return True
    simple_name = _symbol_simple(name)
    simple_symbol = _symbol_simple(symbol)
    if simple_name and simple_name == simple_symbol:
        return True
    # UE accessors: TagRelationshipMapping matches SetTagRelationshipMapping.
    if (
        simple_symbol
        and len(simple_symbol) >= 8
        and simple_name in {
            f"Get{simple_symbol}",
            f"Set{simple_symbol}",
            f"On{simple_symbol}",
            f"Is{simple_symbol}",
            f"Has{simple_symbol}",
        }
    ):
        return True
    if (
        simple_symbol
        and len(simple_symbol) >= 8
        and simple_name.endswith(simple_symbol)
        and simple_name != simple_symbol
    ):
        return True
    return False


def _edge_matches_symbol(edge: Mapping[str, Any], symbol: str, direction: str) -> bool:
    source = str(edge.get("source") or "")
    target = str(edge.get("target") or "")
    src_hit = _symbol_matches(source, symbol)
    tgt_hit = _symbol_matches(target, symbol)
    if direction == "callees":
        return src_hit
    if direction == "callers":
        return tgt_hit
    return src_hit or tgt_hit


def _compact_call_edge(edge: Mapping[str, Any], *, detail: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "s": edge.get("source"),
        "t": edge.get("target"),
        "k": edge.get("kind"),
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
    return entry


def _compact_type_edge(edge: Mapping[str, Any], *, detail: str) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "s": edge.get("source"),
        "t": edge.get("target"),
        "k": edge.get("kind"),
        "at": from_evidence(edge.get("evidence")),
    }
    if edge.get("member"):
        entry["member"] = edge.get("member")
    if detail == "full" and edge.get("evidence"):
        entry["evidence"] = edge.get("evidence")
    return entry


def run_references(
    config: ServerConfig,
    *,
    project: str | None = None,
    symbol: str | None = None,
    direction: str = "both",
    depth: int = 1,
    kinds: Sequence[str] | None = None,
    certainty: str | Sequence[str] | None = None,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    if direction not in DIRECTIONS:
        raise ToolInputError(
            f"unknown direction {direction!r}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(DIRECTIONS),
        )
    if depth < 1:
        raise ToolInputError("depth must be >= 1", kind="argument", code="argument-error")
    wanted_kinds = list(kinds) if kinds else ["calls"]
    unknown = [k for k in wanted_kinds if k not in KIND_MAP]
    if unknown:
        raise ToolInputError(
            f"unknown kinds: {', '.join(unknown)}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(KIND_MAP),
        )
    detail_level = detail or ("summary" if not symbol else "compact")

    document, fingerprint, origin = cached_dependency_document(config, project_file)
    if not symbol and detail_level == "summary":
        try:
            compact = project_document(
                document,
                detail="summary",
                limit=limit,
                cursor=cursor,
                max_bytes=8192 if max_bytes is None else max_bytes,
                limits=limits,
                warnings=warnings,
            )
        except CursorStale as exc:
            raise ToolInputError(str(exc), kind="input", code="cursor_stale") from exc
        compact = omit_empty(
            {
                **compact,
                "cache": origin,
                "fingerprint": fingerprint[:12],
            }
        )
        # Enrich summary with function/cycle counts from the type graph.
        call_graph = document.get("call_graph") or {}
        graph = document.get("graph") or {}
        summary = dict(compact.get("summary") or {})
        summary["functions"] = len(call_graph.get("functions") or [])
        summary["type_edges"] = len(graph.get("edges") or [])
        summary["cycles"] = len(graph.get("cycles") or [])
        compact["summary"] = summary
        status = str((document.get("validation") or {}).get("status") or "ok")
        return ToolOutcome(document=document, compact=omit_empty(compact), exit_code=1 if status == "error" else 0)

    certainty_filter: set[str] = set()
    if isinstance(certainty, str) and certainty.strip():
        certainty_filter.add(certainty.strip())
    elif isinstance(certainty, Sequence):
        certainty_filter = {str(item).strip() for item in certainty if str(item).strip()}

    edges: list[dict[str, Any]] = []
    symbol_text = (symbol or "").strip()

    if "calls" in wanted_kinds:
        for edge in (document.get("call_graph") or {}).get("edges") or []:
            if symbol_text and not _edge_matches_symbol(edge, symbol_text, direction):
                continue
            resolution = str(edge.get("resolution") or "confirmed")
            if certainty_filter and resolution not in certainty_filter:
                continue
            edges.append(_compact_call_edge(edge, detail=detail_level))

        # Unresolved calls are stored separately. Keep the call site and mark the
        # target as unresolved instead of omitting the location. Only expand them
        # when a symbol filter is present so an unfiltered listing stays compact.
        include_unresolved = bool(symbol_text) and (
            (not certainty_filter) or ("unresolved" in certainty_filter)
        )
        if include_unresolved:
            for item in (document.get("call_graph") or {}).get("unresolved_calls") or []:
                callee = str(item.get("callee") or "")
                source = str(item.get("source") or "")
                if symbol_text:
                    # Callers of X: callee matches X. Callees of X: source matches X.
                    if direction == "callers" and not _symbol_matches(callee, symbol_text):
                        continue
                    if direction == "callees" and not _symbol_matches(source, symbol_text):
                        continue
                    if direction == "both" and not (
                        _symbol_matches(callee, symbol_text) or _symbol_matches(source, symbol_text)
                    ):
                        continue
                synthetic = {
                    "source": source,
                    "target": callee or None,
                    "kind": "direct_call",
                    "callee": callee,
                    "resolution": "unresolved",
                    "resolution_reasons": [item.get("reason")] if item.get("reason") else [],
                    "evidence": item.get("evidence"),
                    "source_id": item.get("source_id"),
                }
                edges.append(_compact_call_edge(synthetic, detail=detail_level))

    type_kinds = {KIND_MAP[k] for k in wanted_kinds if k != "calls"}
    if type_kinds:
        for edge in (document.get("graph") or {}).get("edges") or []:
            if edge.get("kind") not in type_kinds:
                continue
            if symbol_text and not _edge_matches_symbol(edge, symbol_text, "both"):
                continue
            edges.append(_compact_type_edge(edge, detail=detail_level))

    # depth>1 is reserved; M3 returns direct edges only and reports the requested depth.
    try:
        window, page = apply_page(edges, limit=50 if limit is None else limit, cursor=cursor)
    except CursorStale as exc:
        raise ToolInputError(str(exc), kind="input", code="cursor_stale") from exc
    except ValueError as exc:
        raise ToolInputError(str(exc), kind="argument", code="invalid-cursor") from exc

    call_graph = document.get("call_graph") or {}
    unresolved_summary = None
    if "calls" in wanted_kinds:
        unresolved_summary = {
            "count": call_graph.get("unresolved_count", 0),
            "by_reason": dict(call_graph.get("resolution_reason_counts") or {}),
        }
        if detail_level == "full":
            unresolved_summary["items"] = list(call_graph.get("unresolved_calls") or [])[:50]

    compact: dict[str, Any] = {
        "tool": "ue_references",
        "symbol": symbol_text or None,
        "direction": direction,
        "depth": depth,
        "kinds": wanted_kinds,
        "edges": window,
        "page": page,
        "cache": origin,
        "status": str((document.get("validation") or {}).get("status") or "ok"),
    }
    if unresolved_summary is not None:
        compact["unresolved_summary"] = unresolved_summary
    if depth > 1:
        compact["note"] = "M3 returns direct edges only; depth>1 does not expand further hops."
    if warnings == "grouped":
        grouped = aggregate_problems((document.get("validation") or {}).get("problems") or [])
        if grouped:
            compact["warnings"] = grouped
    elif warnings == "all":
        problems = list((document.get("validation") or {}).get("problems") or [])
        if problems:
            compact["warnings"] = problems
    if limits:
        compact["limits"] = document.get("limits")
    else:
        compact["limits_ref"] = "ue_itps.limits/v1#call_graph"

    compact = omit_empty(compact)
    budget = clamp_max_bytes(8192 if max_bytes is None else max_bytes)
    offset, _ = decode_cursor(cursor)
    compact = apply_byte_budget(compact, list_keys=("edges",), max_bytes=budget, page_offset=offset)
    status = str(compact.get("status") or "ok")
    return ToolOutcome(document=document, compact=compact, exit_code=1 if status == "error" else 0)

