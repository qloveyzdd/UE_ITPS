"""ue_config_refs: config declarations and their references (design 3.7).

Calls ``config_graph.scan_config_graph`` directly and builds the same result
document as ``ue_scan_config_graph``. Without filters the compact answer is
the summary; with filters it lists matching declarations with ``file:line``.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from compact import dumps, omit_empty
from compact.encode import size_bytes
from compact.limits_catalog import remember_limits
from compact.locations import from_evidence
from compact.paging import (
    CursorStale,
    apply_byte_budget,
    apply_page,
    clamp_max_bytes,
    decode_cursor,
    encode_cursor,
)
from compact.warnings import aggregate_problems

from ..context import ServerConfig, resolve_project_argument
from ..errors import ToolInputError, ToolOutcome

from ue_editor_tools.config_graph import scan_config_graph
from ue_editor_tools.contracts import result_document

SCHEMA_VERSION = "ue_scan_config_graph"
RESPONSIBILITY = "Read project-local UE ini declarations, array operations, and explicit logical references."
BOUNDARIES = [
    "Only repository-local Config, Plugins, and Platforms ini files are read.",
    "observed_values applies deterministic local file order and is not the authoritative UE runtime config hierarchy.",
    "Only explicit UE object paths and tag-shaped values under tag-related keys become graph references.",
]
REFERENCE_KINDS = ("asset", "class", "gameplay_tag")


def config_graph_document(project_file: Path) -> dict[str, Any]:
    """Same document as ``ue_scan_config_graph --project``."""
    facts = scan_config_graph(project_file)
    return result_document(
        SCHEMA_VERSION,
        facts,
        [],
        responsibility=RESPONSIBILITY,
        boundaries=BOUNDARIES,
    )


def _operator(decl: Mapping[str, Any]) -> str:
    op = decl.get("operator")
    return "" if op in (None, "", "set") else str(op)


def _matches_file(path: str, file: str) -> bool:
    want = file.replace("\\", "/").strip().lstrip("./")
    have = path.replace("\\", "/")
    if not want:
        return True
    if have.casefold() == want.casefold():
        return True
    # Suffix match on path segments, e.g. "DefaultGame.ini" or "Windows/WindowsGame.ini".
    return ("/" + have.casefold()).endswith("/" + want.casefold())


def _filter_declarations(
    declarations: Sequence[Mapping[str, Any]],
    *,
    query: str | None,
    file: str | None,
    reference_kind: str | None,
    only_references: bool,
) -> list[dict[str, Any]]:
    needle = query.casefold() if query else None
    out: list[dict[str, Any]] = []
    for decl in declarations:
        refs = list(decl.get("references") or [])
        if reference_kind:
            refs = [r for r in refs if r.get("kind") == reference_kind]
            if not refs:
                continue
        elif only_references and not refs:
            continue
        path = str((decl.get("evidence") or {}).get("path") or "")
        if file and not _matches_file(path, file):
            continue
        if needle:
            haystack = [str(decl.get("section") or ""), str(decl.get("key") or "")]
            haystack += [str(r.get("target") or "") for r in refs]
            if not refs:
                haystack.append(str(decl.get("value") or ""))
            if not any(needle in text.casefold() for text in haystack):
                continue
        item = dict(decl)
        item["references"] = refs
        out.append(item)
    return out


def _entry(decl: Mapping[str, Any], *, detail: str, only_references: bool) -> dict[str, Any]:
    refs = list(decl.get("references") or [])
    entry: dict[str, Any] = {
        "key": f"[{decl.get('section')}] {_operator(decl)}{decl.get('key')}",
    }
    if refs:
        kinds = {str(r.get("kind")) for r in refs}
        entry["refs"] = [r.get("target") for r in refs if r.get("target")]
        if len(kinds) == 1:
            entry["kind"] = next(iter(kinds))
        elif len(kinds) > 1:
            entry["refs"] = [
                {"target": r.get("target"), "kind": r.get("kind")}
                for r in refs
                if r.get("target")
            ]
    elif not only_references:
        entry["value"] = decl.get("value")
    entry["at"] = from_evidence(decl.get("evidence"))
    if detail == "full":
        entry["section"] = decl.get("section")
        entry["name"] = decl.get("key")
        entry["operator"] = decl.get("operator")
        entry["value"] = decl.get("value")
        entry["references"] = refs
    return entry


def _snapshot(document: Mapping[str, Any], filters: Mapping[str, Any]) -> str:
    payload = json.dumps(
        {
            "files": document.get("config_files"),
            "count": document.get("declaration_count"),
            "filters": filters,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()[:12]


def _primary_assets(document: Mapping[str, Any], *, with_locations: bool) -> list[Any]:
    out: list[Any] = []
    for item in document.get("primary_asset_types") or []:
        if not isinstance(item, Mapping):
            out.append(item)
            continue
        name = item.get("primary_asset_type") or item.get("name")
        if with_locations:
            entry: dict[str, Any] = {"type": name, "op": item.get("operator")}
            entry["at"] = from_evidence(item.get("evidence"))
            out.append(omit_empty(entry) if entry.get("op") != "set" else omit_empty({k: v for k, v in entry.items() if k != "op"}))
        else:
            out.append(name)
    return out


def _attach_common(
    out: dict[str, Any],
    document: Mapping[str, Any],
    *,
    inline_limits: bool,
    warnings: str,
) -> None:
    out["status"] = str((document.get("validation") or {}).get("status") or "ok")
    problems = (document.get("validation") or {}).get("problems") or []
    if warnings == "all":
        grouped = list(problems)
    elif warnings == "none":
        grouped = []
    else:
        grouped = aggregate_problems(problems)
    if grouped:
        out["warnings"] = grouped
    ref = remember_limits("config", document.get("limits"))
    if inline_limits and document.get("limits"):
        out["limits"] = dict(document["limits"])
    else:
        out["limits_ref"] = ref


def config_refs_compact(
    document: Mapping[str, Any],
    *,
    query: str | None = None,
    file: str | None = None,
    reference_kind: str | None = None,
    only_references: bool = True,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = 8192,
    inline_limits: bool = False,
    warnings: str = "grouped",
) -> dict[str, Any]:
    declarations = list(document.get("declarations") or [])
    filtered = bool(query or file or reference_kind) or not only_references
    mode = detail or ("compact" if filtered else "summary")

    if mode == "summary":
        scope = (
            _filter_declarations(
                declarations,
                query=query,
                file=file,
                reference_kind=reference_kind,
                only_references=only_references,
            )
            if filtered
            else declarations
        )
        from collections import Counter

        kind_counts: Counter[str] = Counter()
        file_counts: Counter[str] = Counter()
        with_refs = 0
        for decl in scope:
            refs = decl.get("references") or []
            if refs:
                with_refs += 1
                path = (decl.get("evidence") or {}).get("path")
                if path:
                    file_counts[str(path)] += 1
            for ref in refs:
                kind_counts[str(ref.get("kind") or "unknown")] += 1
        summary: dict[str, Any] = {
            "config_files": len(document.get("config_files") or []),
            "declarations": len(scope) if filtered else document.get("declaration_count", len(declarations)),
            "declarations_with_references": with_refs,
            "references_by_kind": dict(kind_counts),
            "files_with_references": len(file_counts),
            "top_files": [list(pair) for pair in file_counts.most_common(10)],
        }
        out: dict[str, Any] = {"tool": "ue_config_refs"}
        if filtered:
            out["filters"] = _filters(query, file, reference_kind, only_references)
        out["summary"] = summary
        out["primary_asset_types"] = _primary_assets(document, with_locations=True)
        out["hint"] = "filter by query/file/reference_kind to list declarations with file:line"
        _attach_common(out, document, inline_limits=inline_limits, warnings=warnings)
        return omit_empty(out)

    matches = _filter_declarations(
        declarations,
        query=query,
        file=file,
        reference_kind=reference_kind,
        only_references=only_references,
    )
    entries = [_entry(d, detail=mode, only_references=only_references) for d in matches]
    filters = _filters(query, file, reference_kind, only_references)
    snapshot = _snapshot(document, filters)
    try:
        window, page = apply_page(entries, limit=limit, cursor=cursor, snapshot=snapshot)
    except CursorStale as exc:
        raise ToolInputError(
            "cursor_stale: the config files or filters changed since this cursor was issued",
            kind="input",
            code="cursor_stale",
            hint="repeat the call without cursor",
        ) from exc
    out = {"tool": "ue_config_refs"}
    if filtered:
        out["filters"] = filters
    out["declarations_total"] = document.get("declaration_count", len(declarations))
    out["matched"] = len(entries)
    out["declarations"] = window
    out["page"] = page
    if filtered and not entries:
        files = list(document.get("config_files") or [])
        out["hint"] = "no declaration matched; scanned config files are listed in config_files"
        out["config_files"] = files[:20]
        if len(files) > 20:
            out["config_files_total"] = len(files)
        # Default only_references=true hides declarations that have no refs.
        # Tell the caller when the query would match those, so "matched: 0" is
        # not read as "this key does not exist in config".
        if only_references and (query or file):
            broader = _filter_declarations(
                declarations,
                query=query,
                file=file,
                reference_kind=reference_kind,
                only_references=False,
            )
            without_refs = [d for d in broader if not (d.get("references") or [])]
            if without_refs:
                out["declarations_without_references"] = len(without_refs)
                out["hint"] = (
                    "no declarations with references matched; "
                    f"{len(without_refs)} declaration(s) match without references — "
                    "pass only_references=false to list them"
                )
    _attach_common(out, document, inline_limits=inline_limits, warnings=warnings)
    out = omit_empty(out)
    if max_bytes is not None:
        offset, _ = decode_cursor(cursor)
        out = apply_byte_budget(
            out,
            list_keys=("declarations",),
            max_bytes=max_bytes,
            snapshot=snapshot,
            page_offset=offset,
        )
        if size_bytes(dumps(out)) > clamp_max_bytes(max_bytes) and out.get("config_files"):
            out.pop("config_files", None)
    return out


def _filters(
    query: str | None, file: str | None, reference_kind: str | None, only_references: bool
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if query:
        out["query"] = query
    if file:
        out["file"] = file
    if reference_kind:
        out["reference_kind"] = reference_kind
    if not only_references:
        out["only_references"] = False
    return out


def run_config_refs(
    config: ServerConfig,
    *,
    project: str | None = None,
    query: str | None = None,
    file: str | None = None,
    reference_kind: str | None = None,
    only_references: bool = True,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    if reference_kind is not None and reference_kind not in REFERENCE_KINDS:
        raise ToolInputError(
            f"unknown reference_kind {reference_kind!r}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(REFERENCE_KINDS),
        )
    if file:
        # A file filter is a path inside the project; reject traversal outside it.
        probe = Path(file.replace("\\", "/"))
        if probe.is_absolute() or ".." in probe.parts:
            root = project_file.parent
            target = probe if probe.is_absolute() else root / probe
            try:
                rel = target.resolve().relative_to(root.resolve())
            except ValueError as exc:
                raise ToolInputError(
                    f"file filter is outside the project: {file}",
                    kind="input",
                    code="path-outside-allow-root",
                ) from exc
            file = rel.as_posix()
    try:
        document = config_graph_document(project_file)
    except (OSError, RuntimeError, ValueError) as exc:
        raise ToolInputError(str(exc), kind="input", code="input-error") from exc
    try:
        compact = config_refs_compact(
            document,
            query=query,
            file=file,
            reference_kind=reference_kind,
            only_references=only_references,
            detail=detail,
            limit=limit,
            cursor=cursor,
            max_bytes=max_bytes if max_bytes is not None else 8192,
            inline_limits=limits,
            warnings=warnings,
        )
    except ValueError as exc:
        raise ToolInputError(str(exc), kind="argument", code="invalid-cursor") from exc
    status = str((document.get("validation") or {}).get("status") or "ok")
    return ToolOutcome(
        document=document,
        compact=compact,
        exit_code=1 if status == "error" else 0,
    )
