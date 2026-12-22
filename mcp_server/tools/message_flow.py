"""ue_message_flow: C++ Gameplay Message publish/subscribe sites (design 3.5).

M3 covers the offline C++ scan only. Editor Blueprint merging is M4.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

from compact import omit_empty
from compact import project as project_document
from compact.paging import CursorStale

from ..analysis import cached_messages_document
from ..context import ServerConfig, resolve_project_argument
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
    if include_editor or node_id:
        raise ToolInputError(
            "Editor message merging is not available in M3; offline C++ scan only",
            kind="input",
            code="editor-unavailable",
            hint="M4 adds Blueprint message merging via ue_editor_assets / include_editor.",
        )
    document, fingerprint, origin = cached_messages_document(config, project_file)
    filtered = _filter_document(document, channel)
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
    notes = ["M3: offline C++ Gameplay Message sites only; Editor merging is M4."]
    if tags:
        # Tag list/referencers need Editor APIs (M4). Report channels present in the C++ scan.
        channel_tags = sorted(
            {
                str((op.get("channel") or {}).get("tag") or "")
                for op in filtered.get("operations") or []
                if (op.get("channel") or {}).get("tag")
            }
        )
        compact["tags"] = channel_tags
        notes.append("tags lists channels observed in the C++ scan; Editor tag referencers are M4.")
    compact = omit_empty(
        {
            **compact,
            "channel_filter": channel,
            "cache": origin,
            "fingerprint": fingerprint[:12],
            "notes": notes,
        }
    )
    status = str((document.get("validation") or {}).get("status") or "ok")
    return ToolOutcome(
        document=document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
        sources={"cache": origin, "fingerprint": fingerprint},
    )

