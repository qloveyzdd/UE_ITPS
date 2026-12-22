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
from .tools.project_overview import run_project_overview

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

    @server.resource(
        LIMITS_RESOURCE_URI,
        name="limits",
        description="Full responsibility and boundaries behind each limits_ref.",
        mime_type="application/json",
    )
    def limits_resource() -> str:
        return dumps(limits_resource_document())

    return server
