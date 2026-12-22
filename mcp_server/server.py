"""MCP server registration: tools, limits Resource, instructions (design 4, 5)."""
from __future__ import annotations

import json
import logging
import sys
import traceback
from typing import Annotated, Any, Literal

from pydantic import Field

from compact import dumps
from compact import limits_catalog

from . import __version__
from .context import ServerConfig
from .errors import ToolInputError, ToolOutcome
from .tools.config_refs import run_config_refs
from .tools.graph_build import run_graph_build
from .tools.graph_query import run_graph_query
from .tools.message_flow import run_message_flow
from .tools.project_overview import run_project_overview
from .tools.references import run_references
from .tools.symbol import run_symbol

logger = logging.getLogger("ue_itps.mcp")

LIMITS_RESOURCE_URI = "ue-itps://limits/v1"

INSTRUCTIONS = (
    "UE_ITPS reports what exists in a UE project and where to look (file:line, "
    "project-relative). It does not judge errors or suggest fixes; open the "
    "original files to verify. Candidate relations are not compile results; "
    "Editor evidence is not runtime behavior. Missing fields mean default or "
    "empty values. Full capability boundaries: resource ue-itps://limits/v1."
)

Detail = Literal["summary", "compact", "full"]
Format = Literal["compact", "pretty", "cli"]
Warnings = Literal["grouped", "all", "none"]


def _text_result(payload: Any, *, pretty: bool = False, is_error: bool = False):
    from mcp_types import CallToolResult, TextContent

    if pretty:
        text = json.dumps(payload, ensure_ascii=False, indent=2)
    else:
        text = dumps(payload)
    return CallToolResult(content=[TextContent(type="text", text=text)], is_error=is_error)


def _cli_payload(outcome: ToolOutcome) -> dict[str, Any]:
    if outcome.sources:
        return {"result": outcome.document, "sources": outcome.sources}
    return outcome.document


def _dispatch(fn, config: ServerConfig, kwargs: dict[str, Any]):
    fmt = kwargs.pop("format", None) or "compact"
    try:
        outcome = fn(config, **kwargs)
    except ToolInputError as exc:
        return _text_result(exc.payload(), is_error=True)
    except Exception as exc:  # noqa: BLE001 - mapped to internal-error per 5.5
        traceback.print_exc(file=sys.stderr)
        return _text_result(
            {
                "error": {
                    "kind": "internal",
                    "code": "internal-error",
                    "message": f"{type(exc).__name__}: {exc}"[:300],
                }
            },
            is_error=True,
        )
    if fmt == "cli":
        return _text_result(_cli_payload(outcome), pretty=True)
    return _text_result(outcome.compact, pretty=(fmt == "pretty"))


def limits_resource_document() -> dict[str, Any]:
    return {
        "catalog": limits_catalog.CATALOG_VERSION,
        "resource": LIMITS_RESOURCE_URI,
        "note": (
            "Compact results carry limits_ref; the entries here are the full "
            "responsibility and boundaries for each ref. Pass limits=true to "
            "inline them in a result."
        ),
        "limits": {
            ref: limits_catalog.get_limits(ref) for ref in limits_catalog.list_refs()
        },
    }


def create_server(config: ServerConfig):
    from mcp.server.mcpserver import MCPServer
    from mcp_types import ToolAnnotations

    server = MCPServer(
        name="ue-itps",
        version=__version__,
        instructions=INSTRUCTIONS,
        log_level="WARNING",
    )
    read_only = ToolAnnotations(read_only_hint=True, idempotent_hint=True)

    @server.tool(
        name="ue_project_overview",
        description=(
            "Project composition index: .uproject modules (with Build.cs paths), "
            "EngineAssociation and resolved engine version, declared plugin "
            "counts, targets (with Target.cs paths), project Build.cs and local "
            ".uplugin files, optional Editor sessions and one module's "
            "dependencies and file counts. Facts and locations only."
        ),
        annotations=read_only,
        structured_output=False,
    )
    def ue_project_overview(
        project: Annotated[
            str | None,
            Field(description=".uproject path; defaults to the server --project."),
        ] = None,
        include: Annotated[
            list[Literal["modules", "plugins", "targets", "editor_sessions", "module_dependencies"]] | None,
            Field(
                description=(
                    "Sections to include. Default: modules, plugins, targets. "
                    "editor_sessions probes running Editors (about 3 s)."
                )
            ),
        ] = None,
        module: Annotated[
            str | None,
            Field(description="Module name: adds its Build.cs dependencies, C++ file counts and entry point."),
        ] = None,
        detail: Annotated[Detail | None, Field(description="summary, compact (default) or full.")] = None,
        limit: Annotated[int | None, Field(ge=1, le=200, description="Page size for file lists (default 50).", )] = None,
        cursor: Annotated[str | None, Field(description="next_cursor from a previous page.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536, description="Byte budget (default 8192).")] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_project_overview,
            config,
            dict(
                project=project,
                include=include,
                module=module,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    @server.tool(
        name="ue_config_refs",
        description=(
            "Config declarations and the asset, class and Gameplay Tag "
            "references written in them, plus Primary Asset type rules. "
            "Without filters: a summary with counts and files. With query, "
            "file or reference_kind: matching declarations with file:line."
        ),
        annotations=read_only,
        structured_output=False,
    )
    def ue_config_refs(
        project: Annotated[
            str | None,
            Field(description=".uproject path; defaults to the server --project."),
        ] = None,
        query: Annotated[
            str | None,
            Field(description="Case-insensitive substring of section, key or reference target."),
        ] = None,
        file: Annotated[
            str | None,
            Field(description="Config file path or path suffix, e.g. Config/DefaultGame.ini or DefaultGame.ini."),
        ] = None,
        reference_kind: Annotated[
            Literal["asset", "class", "gameplay_tag"] | None,
            Field(description="Keep only references of this kind."),
        ] = None,
        only_references: Annotated[
            bool,
            Field(description="Default true: only declarations that have references."),
        ] = True,
        detail: Annotated[
            Detail | None,
            Field(description="summary, compact or full. Default: summary without filters, compact with filters."),
        ] = None,
        limit: Annotated[int | None, Field(ge=1, le=200, description="Page size (default 50).")] = None,
        cursor: Annotated[str | None, Field(description="next_cursor from a previous page.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536, description="Byte budget (default 8192).")] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_config_refs,
            config,
            dict(
                project=project,
                query=query,
                file=file,
                reference_kind=reference_kind,
                only_references=only_references,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    graph_build_annotations = ToolAnnotations(read_only_hint=False, idempotent_hint=True)

    @server.tool(
        name="ue_graph_build",
        description=(
            "Build or refresh the project knowledge graph from offline C++ "
            "dependencies, config and C++ gameplay messages (optional saved "
            "Editor evidence). Writes only the server cache, not the project. "
            "Returns graph_id, fingerprint, counts and validation status."
        ),
        annotations=graph_build_annotations,
        structured_output=False,
    )
    def ue_graph_build(
        project: Annotated[str | None, Field(description=".uproject path; defaults to the server --project.")] = None,
        sources: Annotated[
            list[Literal["cxx_dependencies", "config", "cxx_messages"]] | None,
            Field(description="Input sources. Default: cxx_dependencies, config, cxx_messages."),
        ] = None,
        editor_evidence: Annotated[
            list[str] | None,
            Field(description="Saved Editor scan JSON paths to merge (optional)."),
        ] = None,
        editor: Annotated[
            str | None,
            Field(description="Live Editor scan (M4). M3 returns editor-unavailable."),
        ] = None,
        allow_dirty: Annotated[bool, Field(description="Allow merging Editor evidence that has dirty packages.")] = False,
        compare_with: Annotated[str | None, Field(description="Optional previous graph_id to diff against.")] = None,
        detail: Annotated[Detail | None, Field(description="summary, compact or full.")] = None,
        limit: Annotated[int | None, Field(ge=1, le=200)] = None,
        cursor: Annotated[str | None, Field(description="Unused for build summary.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536)] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_graph_build,
            config,
            dict(
                project=project,
                sources=sources,
                editor_evidence=editor_evidence,
                editor=editor,
                allow_dirty=allow_dirty,
                compare_with=compare_with,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    @server.tool(
        name="ue_graph_query",
        description=(
            "Query a built knowledge graph: search, inspect, neighbors, trace, "
            "impact, evidence, uncertainty, domain, compare or overview. "
            "Facts and locations only; candidate relations are not compile results."
        ),
        annotations=read_only,
        structured_output=False,
    )
    def ue_graph_query(
        project: Annotated[str | None, Field(description=".uproject path; defaults to the server --project.")] = None,
        graph_id: Annotated[str | None, Field(description="graph_id from ue_graph_build; default: latest for the project.")] = None,
        operation: Annotated[
            Literal["search", "inspect", "neighbors", "trace", "impact", "evidence", "uncertainty", "domain", "compare", "overview"],
            Field(description="Query operation."),
        ] = "search",
        select: Annotated[str | list[str] | None, Field(description="node_id, relation_id or unique qualified name.")] = None,
        query: Annotated[str | None, Field(description="Substring match over names and keys.")] = None,
        kind: Annotated[str | list[str] | None, Field(description="Node kind filter.")] = None,
        relation: Annotated[str | list[str] | None, Field(description="Relation kind filter.")] = None,
        certainty: Annotated[str | list[str] | None, Field(description="Certainty filter.")] = None,
        direction: Annotated[Literal["both", "incoming", "outgoing"], Field(description="Neighbor/trace direction.")] = "both",
        depth: Annotated[int, Field(ge=1, le=8, description="Trace/impact depth (default 1).")] = 1,
        detail: Annotated[Detail | None, Field(description="summary, compact or full.")] = None,
        limit: Annotated[int | None, Field(ge=1, le=200)] = None,
        cursor: Annotated[str | None, Field(description="next_cursor from a previous page.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536)] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_graph_query,
            config,
            dict(
                project=project,
                graph_id=graph_id,
                operation=operation,
                select=select,
                query=query,
                kind=kind,
                relation=relation,
                certainty=certainty,
                direction=direction,
                depth=depth,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    @server.tool(
        name="ue_references",
        description=(
            "Project-local C++ callers/callees, inheritance and field edges. "
            "Without symbol: summary counts. With symbol: edge list with file:line."
        ),
        annotations=read_only,
        structured_output=False,
    )
    def ue_references(
        project: Annotated[str | None, Field(description=".uproject path; defaults to the server --project.")] = None,
        symbol: Annotated[str | None, Field(description="Qualified or simple symbol name.")] = None,
        direction: Annotated[Literal["callers", "callees", "both"], Field(description="Call direction filter.")] = "both",
        depth: Annotated[int, Field(ge=1, le=8, description="Reserved; M3 returns direct edges.")] = 1,
        kinds: Annotated[
            list[Literal["calls", "inherits", "fields"]] | None,
            Field(description="Edge kinds. Default: calls."),
        ] = None,
        certainty: Annotated[str | list[str] | None, Field(description="Call resolution filter.")] = None,
        detail: Annotated[Detail | None, Field(description="summary, compact or full.")] = None,
        limit: Annotated[int | None, Field(ge=1, le=200)] = None,
        cursor: Annotated[str | None, Field(description="next_cursor from a previous page.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536)] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_references,
            config,
            dict(
                project=project,
                symbol=symbol,
                direction=direction,
                depth=depth,
                kinds=kinds,
                certainty=certainty,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    @server.tool(
        name="ue_message_flow",
        description=(
            "C++ Gameplay Message publish/subscribe/unsubscribe sites by channel. "
            "M3 is offline C++ only; Editor Blueprint merging is M4."
        ),
        annotations=read_only,
        structured_output=False,
    )
    def ue_message_flow(
        project: Annotated[str | None, Field(description=".uproject path; defaults to the server --project.")] = None,
        channel: Annotated[str | None, Field(description="Gameplay Tag or prefix filter.")] = None,
        include_editor: Annotated[bool, Field(description="Merge Editor Blueprint messages (M4).")] = False,
        node_id: Annotated[str | None, Field(description="Editor session node_id (M4).")] = None,
        tags: Annotated[bool, Field(description="Also list channels/tags observed in the C++ scan.")] = False,
        detail: Annotated[Detail | None, Field(description="summary, compact or full.")] = None,
        limit: Annotated[int | None, Field(ge=1, le=200)] = None,
        cursor: Annotated[str | None, Field(description="next_cursor from a previous page.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536)] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_message_flow,
            config,
            dict(
                project=project,
                channel=channel,
                include_editor=include_editor,
                node_id=node_id,
                tags=tags,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    @server.tool(
        name="ue_symbol",
        description=(
            "Locate a C++ function or type definition. One match returns details "
            "(signature, file:line, referenced symbols / members). Multiple same-name "
            "definitions return candidates with qualified name and file:line; no silent choice."
        ),
        annotations=read_only,
        structured_output=False,
    )
    def ue_symbol(
        project: Annotated[str | None, Field(description=".uproject path; defaults to the server --project.")] = None,
        symbol: Annotated[str | None, Field(description="Simple or qualified symbol name.")] = None,
        kind: Annotated[Literal["function", "type", "auto"], Field(description="Symbol kind filter.")] = "auto",
        file: Annotated[str | None, Field(description="Optional source file to disambiguate.")] = None,
        detail: Annotated[Detail | None, Field(description="summary, compact or full.")] = None,
        limit: Annotated[int | None, Field(ge=1, le=200)] = None,
        cursor: Annotated[str | None, Field(description="next_cursor when listing candidates.")] = None,
        max_bytes: Annotated[int | None, Field(ge=256, le=65536)] = None,
        limits: Annotated[bool, Field(description="Inline full limits instead of limits_ref.")] = False,
        warnings: Warnings = "grouped",
        format: Format = "compact",
    ):
        return _dispatch(
            run_symbol,
            config,
            dict(
                project=project,
                symbol=symbol,
                kind=kind,
                file=file,
                detail=detail,
                limit=limit,
                cursor=cursor,
                max_bytes=max_bytes,
                limits=limits,
                warnings=warnings,
                format=format,
            ),
        )

    @server.resource(
        LIMITS_RESOURCE_URI,
        name="limits",
        description="Full responsibility and boundaries behind each limits_ref.",
        mime_type="application/json",
    )
    def limits_resource() -> str:
        return dumps(limits_resource_document())

    return server
