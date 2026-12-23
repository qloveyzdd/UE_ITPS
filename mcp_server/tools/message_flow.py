"""ue_message_flow: C++ Gameplay Message sites plus optional Editor merge (design 3.5)."""
from __future__ import annotations

import base64
import json
from typing import Any, Mapping

from compact import omit_empty
from compact import project as project_document
from compact.encode import dumps, size_bytes
from compact.paging import CursorStale, decode_cursor, encode_cursor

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


def _decode_tags_offset(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        import base64

        payload = json.loads(base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8"))
        return max(0, int(payload.get("t", 0)))
    except (ValueError, TypeError):
        return 0


def _encode_tags_cursor(channel_offset: int, tags_offset: int, snapshot: str | None) -> str:
    payload = {"o": int(channel_offset), "s": snapshot or "", "t": int(tags_offset)}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _tag_streams(tags_value: Any) -> list[tuple[str | None, list[Any]]]:
    """Ordered (key, list) streams inside the tags section."""
    if isinstance(tags_value, list):
        return [(None, list(tags_value))]
    if isinstance(tags_value, dict):
        streams = []
        for key in ("tags", "from_cxx_scan", "referencers"):
            if isinstance(tags_value.get(key), list):
                streams.append((key, list(tags_value[key])))
        return streams
    return []


def _slice_tags(tags_value: Any, start: int, count: int) -> Any:
    """Items [start, start+count) across the concatenated tag streams."""
    streams = _tag_streams(tags_value)
    if isinstance(tags_value, list):
        return streams[0][1][start : start + count] if streams else []
    out = {k: v for k, v in tags_value.items() if k not in {"tags", "from_cxx_scan", "referencers"}}
    position = 0
    for key, values in streams:
        lo = max(0, start - position)
        hi = max(0, start + count - position)
        out[key] = values[lo:hi] if hi > lo else []
        position += len(values)
    return out


def _fit_tags(
    compact: dict[str, Any],
    *,
    budget: int,
    cursor: str | None,
) -> dict[str, Any]:
    """Keep the tags section inside the byte budget and make it continuable.

    Tags are paged by a ``t`` offset stored in the cursor. When tags are cut,
    ``tags_page`` reports returned/total and ``tags_next_cursor`` continues the
    tag list from the same channel page.
    """
    tags_value = compact.get("tags")
    streams = _tag_streams(tags_value)
    total = sum(len(values) for _, values in streams)
    start = _decode_tags_offset(cursor)
    channel_offset, snapshot = decode_cursor(cursor)
    remaining = max(0, total - start)

    def candidate(count: int) -> dict[str, Any]:
        out = dict(compact)
        out["tags"] = _slice_tags(tags_value, start, count)
        if start or count < remaining:
            page = {"returned": count, "total": total}
            if start:
                page["offset"] = start
            if start + count < total:
                page["next_cursor"] = _encode_tags_cursor(
                    channel_offset, start + count, snapshot
                )
            out["tags_page"] = page
        else:
            out.pop("tags_page", None)
        if start + count < total:
            out["truncated"] = True
        return out

    full = candidate(remaining)
    if size_bytes(dumps(full)) <= budget:
        return full
    low, high, best = 0, remaining, 0
    while low <= high:
        mid = (low + high) // 2
        if size_bytes(dumps(candidate(mid))) <= budget:
            best = mid
            low = mid + 1
        else:
            high = mid - 1
    out = candidate(best)
    if best == 0 and remaining and size_bytes(dumps(out)) > budget:
        # Channels alone exceed the budget even without tags: shrink channels
        # is already handled by the projection; report how to continue tags.
        notes = list(out.get("notes") or [])
        notes.append(
            "tags omitted to fit max_bytes; pass tags_page.next_cursor or a larger max_bytes."
        )
        out["notes"] = notes
    elif best < remaining:
        out["truncated"] = True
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
    if tags and "tags" in compact:
        compact = _fit_tags(
            compact,
            budget=8192 if max_bytes is None else max_bytes,
            cursor=cursor,
        )

    status = str((filtered.get("validation") or document.get("validation") or {}).get("status") or "ok")
    return ToolOutcome(
        document=filtered if include_editor or node_id else document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
        sources={"cache": origin, "fingerprint": fingerprint, **editor_meta},
    )
