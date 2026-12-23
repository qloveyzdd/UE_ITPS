"""ue_editor_assets: live Editor Blueprint/asset evidence (design 3.6, 6.1)."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from compact import omit_empty
from compact import project as project_document
from compact.encode import size_bytes
from compact.paging import CursorStale, apply_byte_budget, decode_cursor
from compact.projectors import retain_oversized_editor_item

from ..analysis import get_cache, project_cache_key
from ..cache import fingerprint_payload
from ..context import ServerConfig, resolve_project_argument
from ..editor_access import EDITOR_KINDS, cli_editor_document, run_editor_kind
from ..errors import ToolInputError, ToolOutcome


def _cache_editor_document(
    config: ServerConfig,
    project_file: Path,
    document: dict[str, Any],
) -> dict[str, Any]:
    """Persist a live Editor scan so ue_graph_build can reuse it as evidence."""
    cache = get_cache(config)
    project_key = project_cache_key(project_file)
    kind = str(document.get("kind") or document.get("schema_version") or "editor")
    fingerprint = fingerprint_payload(
        {
            "project": str(project_file.resolve()),
            "schema_version": document.get("schema_version"),
            "kind": kind,
            "editor": (document.get("editor") or {}).get("node_id"),
            "asset": document.get("asset") or document.get("roots"),
            "evidence_source": document.get("evidence_source"),
        }
    )
    entry = cache.put("editor_evidence", project_key, fingerprint, document)
    path = cache.cache_dir / "editor_evidence" / project_key / f"{fingerprint}.json"
    return {
        "cache": entry.source,
        "fingerprint": fingerprint[:12],
        "path": str(path).replace(chr(92), "/"),
        "kind": "editor_evidence",
    }


def run_editor_assets(
    config: ServerConfig,
    *,
    project: str | None = None,
    kind: str,
    node_id: str | None = None,
    asset: str | list[str] | None = None,
    target: str | list[str] | None = None,
    root: str | list[str] | None = None,
    class_name: str | list[str] | None = None,
    graph: str | None = None,
    property_name: str | list[str] | None = None,
    include_values: bool = False,
    max_actors: int | None = None,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    if kind not in EDITOR_KINDS:
        raise ToolInputError(
            f"unknown kind: {kind}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(EDITOR_KINDS),
        )

    document = run_editor_kind(
        project_file=project_file,
        kind=kind,
        node_id=node_id,
        asset=asset,
        target=target,
        root=root,
        class_name=class_name,
        graph=graph,
        property_name=property_name,
        include_values=include_values,
        max_actors=max_actors,
    )
    cache_meta = _cache_editor_document(config, project_file, document)

    try:
        compact = project_document(
            document,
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
        # Unknown schema falls through to a dedicated editor projector via project().
        raise ToolInputError(str(exc), kind="argument", code="argument-error") from exc

    compact = omit_empty(
        {
            **compact,
            "tool": "ue_editor_assets",
            "kind": kind,
            "evidence_source": "editor_live",
            "editor_evidence_cache": cache_meta,
        }
    )
    # The projection already applied the byte budget, but the fields added
    # above can push the result over it again. Re-apply the budget so the
    # removed items are reflected in page.returned and page.next_cursor;
    # otherwise the next page would skip the dropped items.
    budget = 8192 if max_bytes is None else max_bytes
    if size_bytes(compact) > budget:
        offset, snapshot = decode_cursor(cursor)
        window = list(compact.get("items") or [])
        compact = apply_byte_budget(
            compact,
            list_keys=("items",),
            max_bytes=budget,
            snapshot=snapshot,
            page_offset=offset,
        )
        if size_bytes(compact) > budget:
            # Even an empty page does not fit; drop optional cache metadata.
            compact.pop("editor_evidence_cache", None)
        # Added metadata can drop the only item of a page when that item is
        # larger than the remaining budget. Keep a reduced, explicitly marked
        # projection instead of an empty page with a non-advancing cursor.
        if window and not compact.get("items"):
            compact = retain_oversized_editor_item(
                compact,
                window,
                max_bytes=budget,
                page_offset=offset,
                snapshot=snapshot,
            )
            if not compact.get("items") and "editor_evidence_cache" in compact:
                compact.pop("editor_evidence_cache", None)
                compact = retain_oversized_editor_item(
                    compact,
                    window,
                    max_bytes=budget,
                    page_offset=offset,
                    snapshot=snapshot,
                )

    status = str((document.get("validation") or {}).get("status") or "ok")
    return ToolOutcome(
        document=document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
        cli_document=cli_editor_document(document, kind),
        sources={
            "evidence_source": "editor_live",
            "editor_evidence_cache": cache_meta,
        },
    )
