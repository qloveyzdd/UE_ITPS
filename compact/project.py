"""Dispatch compact projection by schema_version / operation."""
from __future__ import annotations

from typing import Any, Mapping

from .encode import omit_empty
from .projectors import (
    project_config_graph,
    project_dependencies,
    project_editor_assets,
    project_gameplay_messages,
    project_knowledge_query,
    project_overview,
    project_scope,
)


def project(
    document: Mapping[str, Any],
    *,
    detail: str = "compact",
    limit: int | None = 50,  # None = full projection (no page cap)
    cursor: str | None = None,
    max_bytes: int | None = 8192,
    limits: bool = False,
    warnings: str = "grouped",
    omit: bool = True,
) -> dict[str, Any]:
    """Project a full CLI-style document to a compact result.

    Pure function of its arguments. max_bytes=None disables the byte budget
    (used for measuring full projections that exceed the MCP default).
    limits=True inlines the full limits object instead of limits_ref.
    """
    schema = str(document.get("schema_version") or "")
    raw: dict[str, Any]

    if schema == "ue_query_knowledge_graph":
        raw = project_knowledge_query(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=limits,
            warnings=warnings,
        )
    elif schema in {"ue_inspect_cxx_scope", "source_scope_analysis"}:
        raw = project_scope(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=limits,
            warnings=warnings,
        )
    elif schema == "ue_scan_cxx_gameplay_messages":
        raw = project_gameplay_messages(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=limits,
            warnings=warnings,
        )
    elif schema == "ue_scan_config_graph":
        raw = project_config_graph(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=limits,
            warnings=warnings,
        )
    elif schema == "ue_analyze_cxx_dependencies":
        raw = project_dependencies(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=limits,
            warnings=warnings,
        )
    elif (
        schema.startswith("ue_editor_")
        or document.get("evidence_source") == "editor_live"
        or document.get("tool") == "ue_editor_assets"
    ):
        raw = project_editor_assets(
            document,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes,
            inline_limits=limits,
            warnings=warnings,
        )
    elif schema in {"ue_project_overview", "ue_itps_project_overview"} or document.get("tool") == "ue_project_overview":
        raw = project_overview(
            document,
            detail=detail,
            inline_limits=limits,
            warnings=warnings,
        )
    elif document.get("Modules") is not None and document.get("EngineAssociation") is not None:
        # Bare .uproject-like dict assembled into overview elsewhere.
        raw = project_overview(
            document,
            detail=detail,
            inline_limits=limits,
            warnings=warnings,
        )
    else:
        raise ValueError(
            f"unsupported schema_version for compact projection: {schema!r}"
        )

    if omit:
        return omit_empty(raw)
    return raw
