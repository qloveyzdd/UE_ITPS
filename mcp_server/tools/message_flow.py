"""ue_message_flow: C++ Gameplay Message sites plus optional Editor merge (design 3.5)."""
from __future__ import annotations

from typing import Any, Mapping

from compact import omit_empty
from compact import project as project_document
from compact.paging import CursorStale

from ..analysis import cached_messages_document
from ..context import ServerConfig, resolve_project_argument
from ..editor_access import run_editor_message_scan, run_editor_tags
from ..errors import ToolInputError, ToolOutcome


def _filter_document(document: Mapping[str, Any], channel: str | None) -> dict[str, Any]:
    if not channel:
        return dict(document)
    needle = channel.casefold()
    operations = []
    for op in document.get("operations") or []:
        ch = op.get("channel") or {}
        tag = str(ch.get("tag") or "")
        expression = str(ch.get("expression") or "")
        if needle in tag.casefold() or needle in expression.casefold() or tag.casefold().startswith(needle):
            operations.append(op)
    out = dict(document)
    out["operations"] = operations
    out["message_operation_count"] = len(operations)
    return out


def _editor_operations_as_cxx_shape(document: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Normalize Editor Blueprint message ops into the C++ scan operation shape."""
    converted: list[dict[str, Any]] = []
    for op in document.get("operations") or []:
        channel = op.get("channel") or {}
        evidence = {
            "asset": op.get("asset"),
            "graph": op.get("graph"),
            "node": op.get("node"),
            "source": "editor_live",
        }
        converted.append(
            {
                "operation": op.get("operation"),
                "channel": channel,
                "function": op.get("node") or op.get("function"),
                "asset": op.get("asset"),
                "graph": op.get("graph"),
                "node": op.get("node"),
                "payload_type": op.get("payload_type"),
                "evidence": evidence,
                "evidence_source": "editor_live",
            }
        )
    return converted


def run_message_flow(
    config: ServerConfig,
    *,
    project: str | None = None,
    channel: str | None = None,
    include_editor: bool = False,
    node_id: str | None = None,
    tags: bool = False,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    document, fingerprint, origin = cached_messages_document(config, project_file)
    filtered = _filter_document(document, channel)
    notes: list[str] = []
    editor_meta: dict[str, Any] = {}

    if include_editor or node_id:
        editor_doc = run_editor_message_scan(
            project_file=project_file,
            node_id=node_id,
        )
        editor_ops = _editor_operations_as_cxx_shape(editor_doc)
        if channel:
            needle = channel.casefold()
            editor_ops = [
                op
                for op in editor_ops
                if needle in str((op.get("channel") or {}).get("tag") or "").casefold()
                or needle
                in str((op.get("channel") or {}).get("expression") or "").casefold()
            ]
        merged = list(filtered.get("operations") or []) + editor_ops
        filtered = dict(filtered)
        filtered["operations"] = merged
        filtered["message_operation_count"] = len(merged)
        filtered["editor_operation_count"] = len(editor_ops)
        editor_meta = {
            "evidence_source": "editor_live",
            "editor": editor_doc.get("editor"),
            "editor_operation_count": len(editor_ops),
        }
        if editor_doc.get("editor_state", {}).get("dirty_packages"):
            problems = list((filtered.get("validation") or {}).get("problems") or [])
            problems.append(
                {
                    "severity": "warning",
                    "code": "dirty-editor-packages",
                    "message": (
                        f"Editor has {len(editor_doc['editor_state']['dirty_packages'])} "
                        "dirty packages; Blueprint message sites reflect live state."
                    ),
                }
            )
            validation = dict(filtered.get("validation") or {})
            validation["problems"] = problems
            if validation.get("status") == "ok":
                validation["status"] = "warning"
            filtered["validation"] = validation
        if editor_doc.get("unavailable"):
            # Fallback could not read some Blueprint graphs/nodes: say which, do not imply none exist.
            filtered["unavailable"] = editor_doc["unavailable"]
            editor_meta["unavailable"] = editor_doc["unavailable"]
            notes.append(
                "Some Blueprint graphs or nodes could not be read in the Editor; see unavailable."
            )
        notes.append("include_editor merged live Blueprint Gameplay Message sites.")
    else:
        notes.append("offline C++ Gameplay Message sites; pass include_editor=true to merge Blueprint scans.")

    try:
        compact = project_document(
            filtered,
            detail=detail or "compact",
            limit=limit,
            cursor=cursor,
            max_bytes=8192 if max_bytes is None else max_bytes,
            limits=limits,
            warnings=warnings,
        )
    except CursorStale as exc:
        raise ToolInputError(str(exc), kind="input", code="cursor_stale") from exc
    except ValueError as exc:
        raise ToolInputError(str(exc), kind="argument", code="invalid-cursor") from exc

    if tags:
        if include_editor or node_id:
            tag_doc = run_editor_tags(
                project_file=project_file,
                node_id=node_id,
                channel=channel,
            )
            if tag_doc.get("unavailable"):
                compact["tags"] = {
                    "unavailable": tag_doc["unavailable"],
                    "from_cxx_scan": sorted(
                        {
                            str((op.get("channel") or {}).get("tag") or "")
                            for op in filtered.get("operations") or []
                            if (op.get("channel") or {}).get("tag")
                        }
                    ),
                }
                notes.append(
                    "GameplayTagsToolset unavailable; tags lists channels from the message scan instead."
                )
            else:
                compact["tags"] = {
                    "tags": tag_doc.get("tags") or [],
                    "referencers": tag_doc.get("tag_referencers") or [],
                    "evidence_source": "editor_live",
                }
                notes.append("tags lists Editor Gameplay Tags and referencers.")
        else:
            channel_tags = sorted(
                {
                    str((op.get("channel") or {}).get("tag") or "")
                    for op in filtered.get("operations") or []
                    if (op.get("channel") or {}).get("tag")
                }
            )
            compact["tags"] = channel_tags
            notes.append(
                "tags lists channels observed in the C++ scan; pass include_editor=true for Editor tag referencers."
            )

    compact = omit_empty(
        {
            **compact,
            "channel_filter": channel,
            "cache": origin,
            "fingerprint": fingerprint[:12],
            "notes": notes,
            **editor_meta,
        }
    )
    status = str((filtered.get("validation") or document.get("validation") or {}).get("status") or "ok")
    return ToolOutcome(
        document=filtered if include_editor or node_id else document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
        sources={"cache": origin, "fingerprint": fingerprint, **editor_meta},
    )
