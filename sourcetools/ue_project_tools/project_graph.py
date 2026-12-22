from __future__ import annotations

from pathlib import Path
from collections import Counter
from typing import Any

from .cpp_frontend import CppFrontendError, load_cpp_unit
from .common import iter_files, normalized, result_document
from .dependency_graph import DependencyGraph, type_names
from .source_context import load_source_context
from .source_name_resolution import LocalNameResolver


_SUFFIXES = (".h", ".hpp", ".cpp", ".cc")


def project_cpp_files(project_root: Path) -> list[Path]:
    roots = [
        project_root / "Source",
        project_root / "Plugins",
        project_root / "Platforms",
        project_root / "Mods",
    ]
    return sorted(
        {
            path.resolve()
            for root in roots
            for suffix in _SUFFIXES
            for path in iter_files(root, suffix)
        },
        key=lambda path: normalized(path).casefold(),
    )


def _resolved_type_names(
    references: list[str],
    source_name: str,
    known: set[str],
    short_index: dict[str, list[str]],
) -> list[str]:
    resolved: list[str] = []
    for candidate in type_names(references):
        explicit = [
            name
            for name in references
            if name in known and name.rsplit("::", 1)[-1] == candidate
        ]
        target = explicit[0] if len(explicit) == 1 else None
        scope = source_name.rsplit("::", 1)[0] if "::" in source_name else ""
        while target is None and scope:
            scoped = f"{scope}::{candidate}"
            if scoped in known:
                target = scoped
                break
            scope = scope.rsplit("::", 1)[0] if "::" in scope else ""
        matches = short_index.get(candidate, [])
        if target is None and len(matches) == 1:
            target = matches[0]
        if target is not None and target not in resolved:
            resolved.append(target)
    return resolved


def _selected_node_name(
    graph: DependencyGraph, selection: str
) -> tuple[str | None, bool]:
    if selection in graph.nodes:
        return selection, False
    matches = sorted(
        name for name in graph.nodes if name.rsplit("::", 1)[-1] == selection
    )
    if len(matches) == 1:
        return matches[0], False
    return None, len(matches) > 1


def build_project_analysis(
    project_root: Path,
) -> tuple[
    DependencyGraph,
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, Any] | None,
    list[Path],
]:
    graph = DependencyGraph()
    parsed_files: list[dict[str, Any]] = []
    problems: list[dict[str, Any]] = []
    # Callers may pass an unresolved root (Windows 8.3 short names, symlinks);
    # file paths below are resolved, so resolve the root the same way.
    project_root = Path(project_root).resolve()
    project_files = project_cpp_files(project_root)
    if not project_files:
        return graph, parsed_files, problems, None, project_files
    try:
        model = load_cpp_unit(project_files[0], project_files, project_root)
    except CppFrontendError as exc:
        problems.append(
            {
                "severity": "error",
                "code": "project-tree-sitter-cpp-parse-failure",
                "path": project_files[0].relative_to(project_root).as_posix(),
                "message": str(exc),
            }
        )
        return graph, parsed_files, problems, None, project_files

    types_by_path: dict[str, list[dict[str, Any]]] = {}
    for item in model["types"]:
        if item["role"] != "definition":
            continue
        relative = Path(item["file"]).resolve().relative_to(project_root).as_posix()
        types_by_path.setdefault(relative, []).append(
            {
                "kind": item["kind"],
                "name": item["name"],
                "qualified_name": item["qualified_name"],
                "base_types": item["base_types"],
                "base_type_facts": item.get("base_type_facts", []),
                "type_references": [
                    {
                        "kind": "field",
                        "name": field["name"],
                        "type_expression": field["type_expression"],
                        "type_names": list(field.get("type", {}).get("references", [])),
                        "location": {"line": field["line"]},
                    }
                    for field in item["fields"]
                ],
                "location": {"line": item["line"]},
                "_path": relative,
            }
        )
    parsed_files = [
        {
            "path": path.relative_to(project_root).as_posix(),
            "syntax": {
                "types": types_by_path.get(
                    path.relative_to(project_root).as_posix(), []
                )
            },
        }
        for path in project_files
    ]
    for diagnostic in model["diagnostics"]:
        if diagnostic["severity"] >= 2:
            severity = "error" if diagnostic["severity"] >= 3 else "warning"
            problems.append(
                {
                    "severity": severity,
                    "code": f"project-tree-sitter-cpp-syntax-{severity}",
                    "path": Path(diagnostic["file"])
                    .resolve()
                    .relative_to(project_root)
                    .as_posix(),
                    "line": diagnostic["line"],
                    "message": diagnostic["message"],
                }
            )
    all_types = [
        (item.get("_path", parsed["path"]), item)
        for parsed in parsed_files
        for item in parsed["syntax"]["types"]
    ]
    known = {item["qualified_name"] for _, item in all_types}
    short_index: dict[str, list[str]] = {}
    for name in sorted(known):
        short_index.setdefault(name.rsplit("::", 1)[-1], []).append(name)

    for path, item in all_types:
        source = item["qualified_name"]
        base_types: list[str] = []
        for base in item["base_type_facts"]:
            references = [str(value) for value in base.get("references", [])]
            resolved = _resolved_type_names(references, source, known, short_index)
            base_types.extend(resolved or type_names(references))
        graph.add_node(
            source,
            kind=item["kind"],
            file=path,
            base_types=base_types,
        )

    for parsed in parsed_files:
        for item in parsed["syntax"]["types"]:
            path = item.get("_path", parsed["path"])
            source = item["qualified_name"]
            for base in item["base_type_facts"]:
                references = [str(value) for value in base.get("references", [])]
                for target in _resolved_type_names(
                    references, source, known, short_index
                ):
                    graph.add_edge(
                        source,
                        target,
                        kind="inheritance",
                        file=path,
                        line=item["location"]["line"],
                    )
            for reference in item["type_references"]:
                for target in _resolved_type_names(
                    [str(value) for value in reference["type_names"]],
                    source,
                    known,
                    short_index,
                ):
                    graph.add_edge(
                        source,
                        target,
                        kind=reference["kind"],
                        member=reference["name"],
                        file=path,
                        line=reference["location"]["line"],
                    )
    return graph, parsed_files, problems, model, project_files


def build_project_graph(
    project_root: Path,
) -> tuple[DependencyGraph, list[dict[str, Any]], list[dict[str, Any]]]:
    """Build only the public type graph while keeping the parser model private."""
    graph, parsed_files, problems, _, _ = build_project_analysis(project_root)
    return graph, parsed_files, problems


def dependency_result(
    project_root: Path,
) -> dict[str, Any]:
    graph, parsed_files, problems, model, project_files = build_project_analysis(project_root)
    call_graph = (
        _build_call_graph(
            project_root,
            project_files=project_files,
            model=model,
        )
        if model is not None
        else _empty_call_graph()
    )
    return result_document(
        "ue_analyze_cxx_dependencies",
        {
            "project_root": normalized(project_root),
            "source_file_count": len(parsed_files),
            "graph": graph.document(),
            "call_graph": call_graph,
        },
        problems,
        responsibility="Build project-local C++ type dependencies, direct calls and type dependency cycles.",
        boundaries=[
            "Only project-local C++ text under Source, Plugins, Platforms, and Mods is scanned.",
            "Edges cover inheritance and directly declared field types; compiler-resolved aliases and generated code are not inferred.",
            "Cycle and coupling results describe the observed static graph, not runtime object ownership.",
            "Call edges are direct project-local syntax edges resolved to one project definition; overloaded, external, indirect, and generated calls remain candidates or unresolved counts.",
        ],
    )


def _empty_call_graph() -> dict[str, Any]:
    return {
        "functions": [],
        "edges": [],
        "unresolved_calls": [],
        "unresolved_count": 0,
        "candidate_count": 0,
        "resolution_reason_counts": {},
    }


def _build_call_graph(
    project_root: Path,
    *,
    project_files: list[Path] | None = None,
    model: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project-local direct calls from the same Tree-sitter model used by type analysis."""
    project_root = Path(project_root).resolve()
    project_files = project_files if project_files is not None else project_cpp_files(project_root)
    if not project_files:
        return _empty_call_graph()
    if model is None:
        model = load_cpp_unit(project_files[0], project_files, project_root)
    definitions = [item for item in model["functions"] if item.get("role") == "definition"]
    resolver = LocalNameResolver(model)
    function_ids = {
        item["occurrence_id"]: Path(item["file"]).resolve().relative_to(project_root).as_posix()
        + ":" + item["occurrence_id"].rsplit(":", 1)[-1]
        for item in definitions
    }
    functions = [
        {
            "function_id": function_ids[item["occurrence_id"]],
            "name": str(item["qualified_name"]),
            "kind": str(item.get("kind", "function")),
            "files": [Path(item["file"]).resolve().relative_to(project_root).as_posix()],
            "signature": str(item.get("signature", "")),
            "line": int(item["line"]),
            "owner": str(item.get("owner") or ""),
        }
        for item in sorted(definitions, key=lambda value: str(value["qualified_name"]).casefold())
    ]
    edges: list[dict[str, Any]] = []
    unresolved_calls: list[dict[str, Any]] = []
    reason_counts: Counter[str] = Counter()
    candidate_count = 0
    for source in definitions:
        refs = model["references"].get(source["occurrence_id"], {})
        for call in refs.get("call_details", []):
            owner = str(call.get("target_owner") or "")
            target_name = str(call.get("target_name") or "")
            found = None
            if call.get("receiver_kind") == "member":
                if owner and target_name:
                    found = resolver.resolve(f"::{owner}::{target_name}", "", {})
            else:
                qualified = "::".join(str(part) for part in call.get("callee_path", []))
                if call["syntax"]["function"]["expression"].lstrip().startswith("::"):
                    qualified = "::" + qualified
                found = resolver.resolve(qualified, source["qualified_name"], call.get("bindings", {}))
            matches = found["value"] if found and found["kind"] == "function" else []
            # Internal free functions in other translation units are not visible.
            matches = [item for item in matches if not (
                (item.get("anonymous_namespace") or (not item.get("owner") and item.get("linkage") == "internal"))
                and item["file"] != source["file"]
            )]
            candidates = list({item["occurrence_id"]: item for item in matches if item.get("role") == "definition"}.values())
            # A static member's out-of-class definition omits `static`.
            # It must not create an artificial overload beside its declaration.
            signatures = set()
            for item in matches:
                parts = item["usr"].split("|")
                if item.get("owner"):
                    parts[-1] = ",".join(q for q in parts[-1].split(",") if q != "static")
                signatures.add("|".join(parts))
            reasons = []
            if len(signatures) > 1:
                reasons.append("overload_set")
            if len(candidates) > 1 and len(signatures) == 1:
                reasons.append("multiple_definitions")
            if call.get("receiver_kind") != "scope" and any(
                {"virtual", "override"} & set(item.get("qualifiers", [])) for item in matches
            ):
                reasons.append("virtual_dispatch")
            ambiguous = bool(reasons)
            resolution = ("unresolved" if not candidates else
                          "confirmed" if len(candidates) == 1 and not ambiguous else "candidate")
            path = Path(source["file"]).resolve().relative_to(project_root).as_posix()
            evidence = {"path": path, "line": int(call["line"]), "column": int(call["syntax"]["column"])}
            if resolution == "unresolved":
                reason = ("declaration_without_definition" if matches else
                          "indirect_call" if found and found["kind"] in {"parameter", "local", "member", "global"} else
                          "unresolved_receiver" if call.get("receiver_kind") == "member" and not owner else
                          "outside_project_or_unresolved_name")
                unresolved_calls.append({
                    "source": str(source["qualified_name"]), "source_id": function_ids[source["occurrence_id"]],
                    "callee": str(call.get("callee", "")), "reason": reason, "evidence": evidence,
                    "declarations": [{"function_id": function_ids.get(m["occurrence_id"]), "name": m["qualified_name"], "signature": m["signature"],
                                      "path": Path(m["file"]).resolve().relative_to(project_root).as_posix(),
                                      "line": m["line"]} for m in matches],
                })
                reason_counts[reason] += 1
                continue
            if resolution == "candidate":
                candidate_count += 1
            target_names = [str(item["qualified_name"]) for item in candidates]
            reasons = reasons or ["unique_project_definition"]
            reason_counts.update(reasons)
            edges.append(
                {
                    "source": str(source["qualified_name"]),
                    "source_id": function_ids[source["occurrence_id"]],
                    "target": target_names[0] if resolution == "confirmed" else None,
                    "target_id": function_ids[candidates[0]["occurrence_id"]] if resolution == "confirmed" else None,
                    "kind": "direct_call",
                    "resolution": resolution,
                    "resolution_reasons": reasons,
                    "candidates": target_names,
                    "candidate_ids": [function_ids[item["occurrence_id"]] for item in candidates],
                    "candidate_details": [{"function_id": function_ids[item["occurrence_id"]],
                                           "name": item["qualified_name"], "signature": item["signature"],
                                           "path": Path(item["file"]).resolve().relative_to(project_root).as_posix(),
                                           "line": item["line"]} for item in candidates],
                    "callee": str(call.get("callee", "")),
                    "evidence": evidence,
                }
            )
    return {
        "functions": functions,
        "edges": sorted(edges, key=lambda item: (item["source"], item["evidence"]["path"], item["evidence"]["line"], item["callee"])),
        "unresolved_calls": unresolved_calls,
        "unresolved_count": len(unresolved_calls),
        "candidate_count": candidate_count,
        "resolution_reason_counts": dict(sorted(reason_counts.items())),
    }


def hierarchy_result(
    project_root: Path,
    class_name: str,
) -> dict[str, Any]:
    graph, parsed_files, problems = build_project_graph(project_root)
    selected_name, ambiguous = _selected_node_name(graph, class_name)
    node = graph.nodes.get(selected_name) if selected_name else None
    if node is None:
        problems.append(
            {
                "severity": "error",
                "code": "class-ambiguous" if ambiguous else "class-not-found",
                "selection": class_name,
                "message": (
                    "Multiple project-local C++ types have this short name; use the qualified name"
                    if ambiguous
                    else "No matching project-local C++ type was found"
                ),
            }
        )
    return result_document(
        "ue_query_cxx_hierarchy",
        {
            "project_root": normalized(project_root),
            "selection": {"class": class_name},
            "source_file_count": len(parsed_files),
            "match": (
                {
                    "name": node.name,
                    "kind": node.kind,
                    "files": sorted(node.files),
                    "base_types": sorted(node.base_types),
                    "ancestor_chain": graph.ancestor_chain(selected_name),
                    "descendants": graph.descendants(selected_name),
                }
                if node
                else None
            ),
        },
        problems,
        responsibility="Report the observed project-local inheritance neighborhood of one C++ type.",
        boundaries=[
            "External Engine ancestors remain named leaves unless declared in project source.",
            "Multiple inheritance is preserved in base_types; ancestor_chain follows the first deterministic base.",
        ],
    )


def impact_result(
    project_root: Path,
    symbol: str,
    max_depth: int,
) -> dict[str, Any]:
    graph, parsed_files, problems = build_project_graph(project_root)
    selected_name, ambiguous = _selected_node_name(graph, symbol)
    if selected_name is None:
        problems.append(
            {
                "severity": "error",
                "code": "symbol-ambiguous" if ambiguous else "symbol-not-found",
                "selection": symbol,
                "message": (
                    "Multiple project-local C++ types have this short name; use the qualified name"
                    if ambiguous
                    else "No matching project-local C++ type was found"
                ),
            }
        )
    return result_document(
        "ue_analyze_cxx_impact",
        {
            "project_root": normalized(project_root),
            "selection": {"symbol": symbol, "max_depth": max_depth},
            "source_file_count": len(parsed_files),
            "impacted": (
                graph.impact(selected_name, max_depth) if selected_name else []
            ),
        },
        problems,
        responsibility="Trace reverse project-local C++ type dependencies for one selected symbol.",
        boundaries=[
            "Impact means a reverse static type edge, not proof that behavior or ABI changes.",
            "Generated code, Blueprint assets, Engine source, and runtime references are excluded.",
        ],
    )


def function_flow_result(
    source: Path,
    function_name: str,
) -> dict[str, Any]:
    loaded = load_source_context(source)
    syntax = loaded["parsed_by_path"][source.resolve()]["syntax_tree"]
    matches = [
        item
        for item in syntax["functions"]
        if item["name"] == function_name
        or item["name"].split("::")[-1] == function_name
    ]
    problems: list[dict[str, Any]] = []
    problems.extend(loaded["problems"])
    if not matches:
        problems.append(
            {
                "severity": "error",
                "code": "function-not-found",
                "selection": function_name,
                "message": "No matching C++ function was found",
            }
        )
    control_kinds = {
        "if_statement": "branch",
        "switch_statement": "branch",
        "for_statement": "loop",
        "for_range_loop": "loop",
        "while_statement": "loop",
        "do_statement": "loop",
        "try_statement": "exception",
        "throw_expression": "throw",
        "return_statement": "return",
    }
    return result_document(
        "ue_trace_cxx_function_flow",
        {
            "source": normalized(source),
            "selection": {"function": function_name},
            "match_count": len(matches),
            "matches": [
                {
                    "name": item["name"],
                    "signature": item["signature"],
                    "has_body": item["has_body"],
                    "evidence": item["location"],
                    "calls": item["calls"],
                    "flow": [
                        {
                            "kind": control_kinds[control["kind"]],
                            "syntax": control["kind"],
                            "evidence": control["location"],
                        }
                        for control in item["controls"]
                    ],
                }
                for item in matches
            ],
        },
        problems,
        responsibility="Report local control-flow constructs and direct calls for selected C++ function definitions.",
        boundaries=[
            "Calls and function identities are local Tree-sitter syntax projections.",
            "The flow is local to the selected file and does not recursively follow callees.",
        ],
    )
