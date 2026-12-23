"""Cursor pagination and per-call byte budget (design §4.4)."""
from __future__ import annotations

import base64
import json
from typing import Any, Callable, Mapping, Sequence

from .encode import dumps, size_bytes

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
DEFAULT_MAX_BYTES = 8 * 1024
MAX_MAX_BYTES = 64 * 1024


class CursorStale(ValueError):
    """Raised when a cursor's snapshot no longer matches the document."""

    def __init__(self, message: str = "cursor_stale") -> None:
        super().__init__(message)
        self.code = "cursor_stale"


def clamp_limit(limit: int | None, *, unbounded: bool = False) -> int | None:
    """Return a page size.

    None means 'no paging' (return all items) when unbounded is True, or the
    DEFAULT_LIMIT otherwise. Explicit values are capped at MAX_LIMIT unless
    unbounded is True (used when measuring full projections).
    """
    if limit is None:
        return None if unbounded else DEFAULT_LIMIT
    if limit < 1:
        return 1
    if unbounded:
        return int(limit)
    return min(int(limit), MAX_LIMIT)


def clamp_max_bytes(max_bytes: int | None) -> int:
    if max_bytes is None:
        return DEFAULT_MAX_BYTES
    if max_bytes < 1:
        return 1
    return min(int(max_bytes), MAX_MAX_BYTES)


def encode_cursor(*, offset: int, snapshot: str | None) -> str:
    payload = {"o": int(offset), "s": snapshot or ""}
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii")


def decode_cursor(cursor: str | None) -> tuple[int, str | None]:
    if not cursor:
        return 0, None
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
        payload = json.loads(raw.decode("utf-8"))
        offset = int(payload.get("o", 0))
        snapshot = payload.get("s") or None
        if offset < 0:
            offset = 0
        return offset, snapshot
    except (ValueError, TypeError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid cursor: {error}") from error


def apply_page(
    items: Sequence[Any],
    *,
    limit: int | None = None,
    cursor: str | None = None,
    snapshot: str | None = None,
    unbounded: bool = False,
) -> tuple[list[Any], dict[str, Any]]:
    """Slice items and build a page object.

    page = {returned, total, next_cursor?} — next_cursor omitted when done.
    Raises CursorStale when the cursor snapshot disagrees with snapshot.
    Pass unbounded=True with limit=None to return every item (full projection).
    """
    page_limit = clamp_limit(limit, unbounded=unbounded)
    offset, cursor_snapshot = decode_cursor(cursor)
    if cursor and snapshot is not None and cursor_snapshot not in (None, "") and cursor_snapshot != snapshot:
        raise CursorStale()
    total = len(items)
    if page_limit is None:
        window = list(items[offset:])
    else:
        window = list(items[offset : offset + page_limit])
    page: dict[str, Any] = {"returned": len(window), "total": total}
    next_offset = offset + len(window)
    if next_offset < total:
        page["next_cursor"] = encode_cursor(offset=next_offset, snapshot=snapshot)
    return window, page


def apply_byte_budget(
    document: Mapping[str, Any],
    *,
    list_keys: Sequence[str],
    max_bytes: int | None = None,
    snapshot: str | None = None,
    page_offset: int = 0,
) -> dict[str, Any]:
    """Truncate the first present list_key so dumps(document) fits max_bytes.

    Marks truncated=true and sets page.next_cursor when items remain.
    Operates on a shallow copy; nested structures are not deep-copied.
    """
    budget = clamp_max_bytes(max_bytes)
    out = dict(document)
    encoded = dumps(out)
    if size_bytes(encoded) <= budget:
        return out

    target_key = None
    for key in list_keys:
        if isinstance(out.get(key), list):
            target_key = key
            break
    if target_key is None:
        out["truncated"] = True
        return out

    items = list(out[target_key])
    # The incoming page may already be a truncated window (for example a
    # byte-budgeted page that later grew past the budget because metadata
    # was added). Keeping every item of that window does not mean the list
    # is finished: if the input carried a next_cursor, or more items exist
    # after this window according to page.total, the continuation must stay.
    incoming_page = out.get("page") if isinstance(out.get("page"), Mapping) else {}
    incoming_next = incoming_page.get("next_cursor")
    incoming_total = incoming_page.get("total")
    more_after_window = bool(incoming_next) or (
        isinstance(incoming_total, int) and page_offset + len(items) < incoming_total
    )

    def _mark_continuation(candidate: dict[str, Any], page: dict[str, Any], mid: int) -> None:
        if mid < len(items) or more_after_window:
            if mid == len(items) and incoming_next:
                page["next_cursor"] = incoming_next
            else:
                page["next_cursor"] = encode_cursor(
                    offset=page_offset + mid, snapshot=snapshot
                )
            candidate["truncated"] = True
        else:
            page.pop("next_cursor", None)
            candidate.pop("truncated", None)

    # Binary search the largest prefix that fits.
    low, high = 0, len(items)
    best = 0
    while low <= high:
        mid = (low + high) // 2
        candidate = dict(out)
        candidate[target_key] = items[:mid]
        page = dict(candidate.get("page") or {})
        page["returned"] = mid
        if "total" not in page:
            page["total"] = page.get("total", len(items) + page_offset)
        _mark_continuation(candidate, page, mid)
        candidate["page"] = page
        if size_bytes(dumps(candidate)) <= budget:
            best = mid
            low = mid + 1
            out = candidate
        else:
            high = mid - 1

    if best < len(items) or (more_after_window and not (out.get("page") or {}).get("next_cursor")):
        out["truncated"] = True
        page = dict(out.get("page") or {})
        page["returned"] = best
        page.setdefault("total", len(items) + page_offset)
        if best == len(items) and incoming_next:
            page["next_cursor"] = incoming_next
        else:
            page["next_cursor"] = encode_cursor(
                offset=page_offset + best, snapshot=snapshot
            )
        out["page"] = page
        out[target_key] = items[:best]
    return out


def with_page_and_budget(
    document: dict[str, Any],
    items: Sequence[Any],
    *,
    list_key: str,
    limit: int | None = None,
    cursor: str | None = None,
    snapshot: str | None = None,
    max_bytes: int | None = None,
    apply_budget: bool = True,
) -> dict[str, Any]:
    """Attach a paged list under list_key and optionally enforce max_bytes."""
    window, page = apply_page(
        items, limit=limit, cursor=cursor, snapshot=snapshot
    )
    offset, _ = decode_cursor(cursor)
    out = dict(document)
    out[list_key] = list(window)
    out["page"] = page
    if apply_budget:
        out = apply_byte_budget(
            out,
            list_keys=(list_key,),
            max_bytes=max_bytes,
            snapshot=snapshot,
            page_offset=offset,
        )
    return out
