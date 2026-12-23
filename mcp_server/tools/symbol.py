"""ue_symbol: locate and inspect one C++ function or type (design 3.8)."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

from compact import omit_empty
from compact.encode import size_bytes
from compact.locations import from_evidence
from compact.paging import apply_byte_budget, apply_page, clamp_max_bytes, decode_cursor
from compact.warnings import aggregate_problems

from ..paths import install_import_paths

install_import_paths()

from ue_project_tools.common import project_root_from_input
from ue_project_tools.source_function_references import inspect_source_function
from ue_project_tools.source_type_details import inspect_source_type

from ..analysis import cached_dependency_document
from ..context import ServerConfig, relative_to_root, resolve_allow_path, resolve_project_argument
from ..errors import ToolInputError, ToolOutcome

KINDS = ("function", "type", "auto")


def _simple_name(qualified: str) -> str:
    return qualified.rsplit("::", 1)[-1]


_UE_TYPE_PREFIXES = ("U", "A", "F", "E", "I", "S", "T")


def _name_matches(candidate: str, symbol: str) -> bool:
    if not candidate:
        return False
    if candidate == symbol:
        return True
    simple = _simple_name(candidate)
    if "::" not in symbol and simple == symbol:
        return True
    # Config/Blueprint names often omit the UE type prefix (LyraAssetManager -> ULyraAssetManager).
    if (
        "::" not in symbol
        and len(symbol) >= 3
        and len(simple) == len(symbol) + 1
        and simple.startswith(_UE_TYPE_PREFIXES)
        and simple[1:] == symbol
    ):
        return True
    # Input handlers: AbilityInputTagPressed matches Input_AbilityInputTagPressed.
    if "::" not in symbol and len(symbol) >= 8 and simple.endswith(symbol) and simple != symbol:
        return True
    return False


def _rel_files(files: Sequence[Any], root: Path) -> list[str]:
    out: list[str] = []
    for item in files:
        out.append(relative_to_root(str(item), root))
    return out


def _function_candidates(document: Mapping[str, Any], symbol: str, root: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for item in (document.get("call_graph") or {}).get("functions") or []:
        name = str(item.get("name") or "")
        if not _name_matches(name, symbol):
            continue
        files = _rel_files(item.get("files") or [], root)
        line = item.get("line")
        at = None
        if files:
            at = f"{files[0]}:{line}" if line else files[0]
        found.append(
            {
                "kind": "function",
                "name": name,
                "signature": item.get("signature"),
                "files": files,
                "at": at,
                "owner": item.get("owner"),
            }
        )
    found.sort(key=lambda item: (str(item.get("name") or "").casefold(), str(item.get("at") or "")))
    return found


def _type_candidates(document: Mapping[str, Any], symbol: str, root: Path) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for item in (document.get("graph") or {}).get("nodes") or []:
        name = str(item.get("name") or "")
        if not _name_matches(name, symbol):
            continue
        files = _rel_files(item.get("files") or [], root)
        at = files[0] if files else None
        found.append(
            {
                "kind": "type",
                "name": name,
                "type_kind": item.get("kind"),
                "files": files,
                "at": at,
                "base_types": list(item.get("base_types") or []),
            }
        )
    found.sort(key=lambda item: (str(item.get("name") or "").casefold(), str(item.get("at") or "")))
    return found


def _resolve_source_files(
    config: ServerConfig,
    project_file: Path,
    candidate: Mapping[str, Any],
    file_filter: str | None,
) -> list[Path]:
    root = project_file.parent
    files = [root / rel for rel in (candidate.get("files") or [])]
    if file_filter:
        wanted = resolve_allow_path(config, file_filter, what="file")
        files = [path for path in files if path.resolve() == wanted.resolve()] or [wanted]
    existing = [path for path in files if path.is_file()]
    if not existing:
        raise ToolInputError(
            "definition file not found for symbol",
            kind="input",
            code="input-error",
            hint="Pass file= with a project-relative source path.",
        )
    return existing


def _parse_function_id(function_id: str) -> dict[str, Any]:
    # kind|namespace|owner|name|signature|unit:line:column
    parts = str(function_id or "").split("|")
    out: dict[str, Any] = {}
    if len(parts) >= 5:
        out["kind"] = parts[0] or None
        out["name"] = parts[3] or None
        out["signature"] = parts[4] or None
        if parts[2]:
            out["owner"] = parts[2]
            out["qualified_name"] = f"{parts[2]}::{parts[3]}" if parts[3] else parts[2]
        elif parts[3]:
            out["qualified_name"] = parts[3]
    if len(parts) >= 6 and ":" in parts[5]:
        unit, line, *_rest = parts[5].split(":")
        out["unit"] = unit
        try:
            out["line"] = int(line)
        except ValueError:
            out["line"] = line
    return out


def _compact_function_details(
    document: Mapping[str, Any],
    root: Path,
    *,
    candidate: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    matches = list(document.get("matches") or [])
    items = []
    candidate = candidate or {}
    cand_files = list(candidate.get("files") or [])
    for match in matches:
        parsed = _parse_function_id(str(match.get("function_id") or ""))
        at = candidate.get("at")
        if not at and cand_files:
            line = parsed.get("line") or candidate.get("line")
            at = f"{cand_files[0]}:{line}" if line else cand_files[0]
        external = []
        for symbol in match.get("external_symbols") or []:
            evidence = symbol.get("evidence") or {}
            entry = {
                "name": symbol.get("spelling") or symbol.get("name") or symbol.get("qualified_name"),
                "kind": symbol.get("kind"),
            }
            if symbol.get("owner_type"):
                entry["owner"] = symbol.get("owner_type")
            line = evidence.get("line")
            unit = evidence.get("unit")
            if line and cand_files:
                # Map unit to the matching selected file when possible.
                chosen = cand_files[0]
                if unit == "header":
                    for rel in cand_files:
                        if rel.casefold().endswith((".h", ".hpp", ".hxx", ".inl")):
                            chosen = rel
                            break
                elif unit == "cpp":
                    for rel in cand_files:
                        if rel.casefold().endswith((".c", ".cc", ".cpp", ".cxx")):
                            chosen = rel
                            break
                entry["at"] = f"{chosen}:{line}"
            external.append(omit_empty(entry))
        items.append(
            omit_empty(
                {
                    "name": candidate.get("name")
                    or parsed.get("qualified_name")
                    or match.get("qualified_name")
                    or match.get("name"),
                    "signature": candidate.get("signature") or parsed.get("signature"),
                    "kind": parsed.get("kind") or match.get("kind") or "function",
                    "at": at,
                    "files": cand_files,
                    "external_symbols": external,
                    "delegates": match.get("delegate_operations") or match.get("delegates"),
                }
            )
        )
    return {
        "kind": "function",
        "definitions": items,
        "definition_count": len(items),
    }



def _type_declaration_line(header: Path, annotation_line: int | None) -> int | None:
    """Find the class/struct/enum line at or after a UE annotation line.

    UE reflection macros (UCLASS/USTRUCT/...) sit on the line above the type
    keyword. Prefer that keyword line when it is unambiguous.
    """
    if not header.is_file() or not isinstance(annotation_line, int) or annotation_line < 1:
        return None
    try:
        lines = header.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    start = max(0, annotation_line - 1)
    for index in range(start, min(len(lines), start + 8)):
        text = lines[index].lstrip()
        if text.startswith(("class ", "struct ", "enum ", "enum\t", "class\t", "struct\t")):
            return index + 1
        if text.startswith(("UCLASS", "USTRUCT", "UENUM", "UINTERFACE")):
            continue
        if text.startswith("//") or text.startswith("/*") or not text:
            continue
        # Stop if another declaration appears before the keyword.
        break
    return None

def _member_at(
    ev: Mapping[str, Any],
    cand_files: Sequence[str],
) -> str | None:
    member_at = from_evidence(ev)
    if member_at or not cand_files or not ev.get("line"):
        return member_at
    chosen = cand_files[0]
    if ev.get("unit") == "header":
        for rel in cand_files:
            if rel.casefold().endswith((".h", ".hpp", ".hxx", ".inl")):
                chosen = rel
                break
    return f"{chosen}:{ev.get('line')}"


def _compact_type_details(
    document: Mapping[str, Any],
    root: Path,
    *,
    candidate: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    matches = list(document.get("matches") or [])
    items = []
    candidate = candidate or {}
    cand_files = list(candidate.get("files") or [])
    for match in matches:
        evidence = match.get("evidence") or {}
        unit = evidence.get("unit")
        path_value = evidence.get("path") or match.get("file")
        annotation_line = evidence.get("line") or match.get("line")
        # Resolve a header path for declaration-line lookup.
        header_rel = None
        if path_value:
            header_rel = relative_to_root(str(path_value), root)
        elif cand_files:
            header_rel = cand_files[0]
            if unit == "header":
                for rel in cand_files:
                    if rel.casefold().endswith((".h", ".hpp", ".hxx", ".inl")):
                        header_rel = rel
                        break
        decl_line = None
        if header_rel and isinstance(annotation_line, int):
            decl_line = _type_declaration_line(root / header_rel, int(annotation_line))
        line = decl_line if isinstance(decl_line, int) else annotation_line
        if header_rel:
            at = f"{header_rel}:{line}" if line else header_rel
        else:
            at = from_evidence(evidence) or candidate.get("at")

        # member_anchors includes fields and method declarations in the header.
        # member_functions only lists method definitions found in the selected files
        # and can omit fields entirely when non-empty — prefer anchors, then merge.
        anchors = list(match.get("member_anchors") or [])
        functions = list(match.get("member_functions") or [])
        members: list[dict[str, Any]] = []
        seen: set[str] = set()
        for fn in anchors + functions:
            name = str(fn.get("qualified_name") or fn.get("name") or "")
            key = name.casefold()
            if not name or key in seen:
                continue
            seen.add(key)
            ev = fn.get("evidence") or {}
            entry = omit_empty(
                {
                    "name": name,
                    "kind": fn.get("kind"),
                    "signature": fn.get("signature"),
                    "type": fn.get("type_expression"),
                    "at": _member_at(ev, cand_files),
                }
            )
            members.append(entry)

        incomplete = False
        incomplete_reason = None
        # Anchors come from the type body in selected files; if the inspect
        # boundary says members are restricted to selected files, say so when
        # the header list looks sparse relative to typical UE types — only when
        # anchors were empty but we still returned something from functions.
        if not anchors and functions:
            incomplete = True
            incomplete_reason = "member list is from method definitions in selected files only; header fields may be missing"
        elif not anchors and not functions:
            incomplete = True
            incomplete_reason = "no members recognized in selected files"

        item = omit_empty(
            {
                "name": match.get("qualified_name") or match.get("name") or candidate.get("name"),
                "kind": match.get("kind") or candidate.get("type_kind"),
                "at": at or candidate.get("at"),
                "files": cand_files,
                "base_types": list(match.get("base_types") or candidate.get("base_types") or []),
                "members": members,
                "member_count": len(members),
            }
        )
        if incomplete:
            item["members_incomplete"] = True
            if incomplete_reason:
                item["members_incomplete_reason"] = incomplete_reason
        items.append(item)
    return {
        "kind": "type",
        "definitions": items,
        "definition_count": len(items),
    }


def run_symbol(
    config: ServerConfig,
    *,
    project: str | None = None,
    symbol: str | None = None,
    kind: str = "auto",
    file: str | None = None,
    detail: str | None = None,
    limit: int | None = None,
    cursor: str | None = None,
    max_bytes: int | None = None,
    limits: bool = False,
    warnings: str = "grouped",
) -> ToolOutcome:
    project_file = resolve_project_argument(config, project)
    symbol_text = (symbol or "").strip()
    if not symbol_text:
        raise ToolInputError(
            "symbol is required",
            kind="argument",
            code="argument-error",
        )
    if kind not in KINDS:
        raise ToolInputError(
            f"unknown kind {kind!r}",
            kind="argument",
            code="argument-error",
            hint="allowed: " + ", ".join(KINDS),
        )

    document, fingerprint, origin = cached_dependency_document(config, project_file)
    root = project_root_from_input(str(project_file))

    function_hits = _function_candidates(document, symbol_text, root) if kind in {"function", "auto"} else []
    type_hits = _type_candidates(document, symbol_text, root) if kind in {"type", "auto"} else []

    if file:
        wanted = resolve_allow_path(config, file, what="file")
        rel = relative_to_root(wanted, root)

        def _in_file(item: Mapping[str, Any]) -> bool:
            files = [str(value).replace("\\", "/") for value in item.get("files") or []]
            at = str(item.get("at") or "")
            return rel in files or at.startswith(rel + ":") or any(value.endswith(rel) for value in files)

        function_hits = [item for item in function_hits if _in_file(item)]
        type_hits = [item for item in type_hits if _in_file(item)]

    # Prefer exact qualified matches when the caller passed a qualified name.
    if "::" in symbol_text:
        exact_fn = [item for item in function_hits if item.get("name") == symbol_text]
        exact_ty = [item for item in type_hits if item.get("name") == symbol_text]
        if exact_fn or exact_ty:
            function_hits, type_hits = exact_fn, exact_ty

    total = len(function_hits) + len(type_hits)
    if total == 0:
        suggestions: list[str] = []
        if kind in {"type", "auto"} and symbol_text and not any(
            symbol_text.startswith(p) for p in _UE_TYPE_PREFIXES
        ):
            # Suggest only names that actually exist in the dependency index.
            for item in (document.get("graph") or {}).get("nodes") or []:
                name = str(item.get("name") or "")
                simple = _simple_name(name)
                if (
                    len(simple) == len(symbol_text) + 1
                    and simple.startswith(_UE_TYPE_PREFIXES)
                    and simple[1:] == symbol_text
                ):
                    suggestions.append(name)
            suggestions = sorted(set(suggestions))[:8]
        compact = omit_empty(
            {
                "tool": "ue_symbol",
                "symbol": symbol_text,
                "kind": kind,
                "definitions": [],
                "definition_count": 0,
                "cache": origin,
                "status": "ok",
                "note": "No project-local definition matched; engine or generated symbols are outside this index.",
                "suggested_symbols": suggestions or None,
                "limits_ref": "ue_itps.limits/v1#symbol",
            }
        )
        return ToolOutcome(document=document, compact=compact, exit_code=0)

    if total > 1:
        candidates = function_hits + type_hits
        window, page = apply_page(candidates, limit=50 if limit is None else limit, cursor=cursor)
        compact = omit_empty(
            {
                "tool": "ue_symbol",
                "symbol": symbol_text,
                "kind": kind,
                "candidates": window,
                "candidate_count": total,
                "page": page,
                "cache": origin,
                "status": "ok",
                "note": "Multiple definitions matched; pass a qualified name or file= to select one. No silent choice.",
                "limits_ref": "ue_itps.limits/v1#symbol",
            }
        )
        budget = clamp_max_bytes(8192 if max_bytes is None else max_bytes)
        offset, _ = decode_cursor(cursor)
        compact = apply_byte_budget(compact, list_keys=("candidates",), max_bytes=budget, page_offset=offset)
        return ToolOutcome(document=document, compact=compact, exit_code=0)

    # Exactly one definition: inspect it.
    chosen_kind = "function" if function_hits else "type"
    candidate = function_hits[0] if function_hits else type_hits[0]
    source_files = _resolve_source_files(config, project_file, candidate, file)
    try:
        if chosen_kind == "function":
            details = inspect_source_function(source_files, symbol_text)
            body = _compact_function_details(details, root, candidate=candidate)
        else:
            # inspect_source_type expects an exact qualified name.
            type_name = str(candidate.get("name") or symbol_text)
            details = inspect_source_type(source_files, type_name)
            body = _compact_type_details(details, root, candidate=candidate)
    except (OSError, ValueError, RuntimeError) as exc:
        raise ToolInputError(str(exc), kind="input", code="input-error") from exc

    compact = omit_empty(
        {
            "tool": "ue_symbol",
            "symbol": symbol_text,
            **body,
            "files": _rel_files(source_files, root),
            "cache": origin,
            "fingerprint": fingerprint[:12],
            "status": str((details.get("validation") or {}).get("status") or "ok"),
            "limits_ref": "ue_itps.limits/v1#symbol",
        }
    )
    if warnings == "grouped":
        grouped = aggregate_problems((details.get("validation") or {}).get("problems") or [])
        if grouped:
            compact["warnings"] = grouped
    if limits:
        compact["limits"] = details.get("limits")
        compact.pop("limits_ref", None)
    budget = clamp_max_bytes(8192 if max_bytes is None else max_bytes)
    if size_bytes(compact) > budget:
        # Prefer keeping definitions; trim member/external lists.
        for item in compact.get("definitions") or []:
            if isinstance(item, dict) and "external_symbols" in item:
                item["external_symbols"] = item["external_symbols"][:20]
                item["external_symbols_truncated"] = True
            if isinstance(item, dict) and "members" in item:
                members = list(item.get("members") or [])
                # Keep fields first so UPROPERTY members are not dropped before methods.
                fields = [m for m in members if m.get("kind") == "variable"]
                others = [m for m in members if m.get("kind") != "variable"]
                kept = fields + others
                limit = 40 if fields else 20
                if len(kept) > limit:
                    item["members"] = kept[:limit]
                    item["members_truncated"] = True
                    item["members_incomplete"] = True
                    item["members_incomplete_reason"] = (
                        f"member list truncated to {limit} entries to fit the byte budget; "
                        "fields are kept before methods"
                    )
                else:
                    item["members"] = kept
        compact["truncated"] = True
        # Re-check; if still over budget, drop method members more aggressively.
        if size_bytes(compact) > budget:
            for item in compact.get("definitions") or []:
                if not isinstance(item, dict) or "members" not in item:
                    continue
                fields = [m for m in item.get("members") or [] if m.get("kind") == "variable"]
                methods = [m for m in item.get("members") or [] if m.get("kind") != "variable"]
                item["members"] = fields + methods[:10]
                item["members_truncated"] = True
                item["members_incomplete"] = True
                item["members_incomplete_reason"] = (
                    "member list truncated to fit the byte budget; fields kept, methods limited"
                )
    del detail  # detail reserved; inspect view stays factual
    status = str(compact.get("status") or "ok")
    return ToolOutcome(
        document=details,
        compact=omit_empty(compact),
        exit_code=1 if status == "error" else 0,
        sources={"cache": origin, "fingerprint": fingerprint},
    )

