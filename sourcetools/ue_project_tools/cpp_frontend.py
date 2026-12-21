from __future__ import annotations

from importlib.metadata import version as package_version
import json
from pathlib import Path
from typing import Any, Iterator

from tree_sitter import Language, Node, Parser
import tree_sitter_ue_cpp

from .common import normalized
from . import cpp_expression_facts as expression_facts
from .source_delegate_analysis import analyze_delegates
from .source_name_resolution import LocalNameResolver
from .cpp_source_text import TOKEN_RE as _TOKEN_RE, source_fragment
from .cpp_retrieval_facts import call_contexts, statement as retrieval_statement
from .ue_cpp_conventions import (
    UE_TEST_LIFECYCLE_METHODS,
    is_ignored_external_macro,
    is_ignored_external_member_call,
    is_ue_declaration_annotation,
    is_ue_function_like_macro,
    is_ue_same_type_static_accessor,
    ue_gameplay_tag_symbol,
)


ENGINE = "tree-sitter/ue-cpp"
_TYPE_NODES = {
    "class_specifier": "class",
    "struct_specifier": "struct",
    "union_specifier": "union",
    "enum_specifier": "enum",
    "ue_test_class_declaration": "struct",
    "ue_test_spec_declaration": "class",
}
_CONTAINER_NODES = {
    "translation_unit",
    "declaration_list",
    "linkage_specification",
    "template_declaration",
    "preproc_if",
    "preproc_ifdef",
    "preproc_elif",
    "preproc_else",
}
_CONTROL_NODES = {
    "if_statement": "if_statement",
    "switch_statement": "switch_statement",
    "for_statement": "for_statement",
    "for_range_loop": "for_range_loop",
    "while_statement": "while_statement",
    "do_statement": "do_statement",
    "try_statement": "try_statement",
    "throw_statement": "throw_expression",
    "return_statement": "return_statement",
}
_PRIMITIVE_TYPES = expression_facts.BUILTIN_TYPE_NAMES | {"auto"}
class CppFrontendError(ValueError):
    pass


def frontend_version() -> str:
    try:
        return f"tree-sitter-ue-cpp {package_version('tree-sitter-ue-cpp')}"
    except Exception:
        return "tree-sitter-ue-cpp unknown"


def _parser() -> Parser:
    try:
        language = Language(tree_sitter_ue_cpp.language())
        missing = [name for name in (
            "ue_macro_argument", "ue_test_class_declaration",
            "ue_test_spec_declaration", "ue_slate_arguments_declaration",
        ) if language.id_for_node_kind(name, True) is None]
        if missing:
            raise CppFrontendError(
                f"Incompatible Tree-sitter UE C++ grammar ({frontend_version()}): "
                f"missing {', '.join(missing)}. Reinstall ./parsers/tree-sitter-ue-cpp "
                "in the Python environment running this command."
            )
        return Parser(language)
    except CppFrontendError:
        raise
    except Exception as exc:
        raise CppFrontendError(
            f"Unable to load Tree-sitter UE C++ grammar: {exc}"
        ) from exc


def _normal_key(value: str | Path) -> str:
    """Preserve original path case for file identity.

    Call sites that need case-insensitive matching must casefold() only
    for comparison or dict lookup keys, never as a path to open or emit.
    """
    return normalized(Path(value).resolve())


def _text(node: Node, source: bytes) -> str:
    return source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def _line(node: Node) -> int:
    return int(node.start_point.row) + 1


def _end_line(node: Node) -> int:
    # Tree-sitter end points are exclusive; column zero belongs to the previous line.
    return max(_line(node), int(node.end_point.row) + int(node.end_point.column > 0))


def _walk(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.named_children))


def _walk_function_body(node: Node, *, executable: bool = False) -> Iterator[Node]:
    """Include lambda expressions, but leave local type members to their own bodies."""
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        if current != node and (current.type in _TYPE_NODES or current.type == "function_definition"):
            continue
        if executable and current.type in {"function_declarator", "abstract_function_declarator"}:
            continue
        stack.extend(reversed(current.named_children))


def _walk_all(node: Node) -> Iterator[Node]:
    """Walk named and anonymous syntax nodes, including missing tokens."""
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


def _descendant(node: Node | None, kinds: set[str]) -> Node | None:
    if node is None:
        return None
    return next((item for item in _walk(node) if item.type in kinds), None)


def _string_literals(node: Node | None, source: bytes) -> list[str]:
    if node is None:
        return []
    results: list[str] = []
    for current in _walk(node):
        if current.type != "string_literal":
            continue
        raw = _text(current, source).strip()
        opening = raw.find('"')
        if opening < 0:
            continue
        literal = raw[opening:]
        try:
            value = str(json.loads(literal))
        except (json.JSONDecodeError, TypeError):
            value = literal[1:-1] if literal.endswith('"') else literal[1:]
        if value not in results:
            results.append(value)
    return results


def _cpp_name_path(node: Node | None, source: bytes) -> list[str]:
    if node is None:
        return []
    if expression_facts.expression_kind(node, source) == "member_pointer_expression":
        return []
    if node.type in {
        "identifier",
        "field_identifier",
        "namespace_identifier",
        "type_identifier",
        "this",
    }:
        value = _text(node, source).strip()
        return [value] if value else []
    if node.type == "destructor_name":
        name = next(iter(node.named_children), None)
        value = _text(name, source).strip() if name is not None else ""
        return [f"~{value}"] if value else []
    if node.type in {"operator_name", "literal_operator_name"}:
        value = source_fragment(node, source, canonical=True)
        return [value] if value else []
    if node.type in {"template_method", "template_function", "template_type"}:
        name = node.child_by_field_name("name")
        if name is None and node.named_children:
            name = node.named_children[0]
        return _cpp_name_path(name, source)
    if node.type in {"field_expression", "qualified_identifier"}:
        left = node.child_by_field_name("argument") or node.child_by_field_name("scope")
        right = node.child_by_field_name("field") or node.child_by_field_name("name")
        return [*_cpp_name_path(left, source), *_cpp_name_path(right, source)]
    if node.type == "call_expression":
        return _cpp_name_path(node.child_by_field_name("function"), source)
    if len(node.named_children) == 1:
        return _cpp_name_path(node.named_children[0], source)
    return []


def _template_arguments(node: Node | None, source: bytes) -> list[str]:
    if node is None:
        return []
    arguments = node.child_by_field_name("arguments")
    if arguments is None or arguments.type != "template_argument_list":
        return []
    return [source_fragment(child, source) for child in arguments.named_children]


def _callee_fact(node: Node, source: bytes) -> dict[str, Any]:
    if node.type == "call_expression":
        return _callee_fact(node.child_by_field_name("function"), source)
    target = node
    while target.type == "parenthesized_expression" and target.named_children:
        target = target.named_children[-1]
    if expression_facts.expression_kind(target, source) == "member_pointer_expression":
        return {
            "path": [], "receiver": None, "receiver_kind": "indirect",
            "target_name": source_fragment(node, source), "template_arguments": [],
        }
    target = node
    receiver = None
    if node.type == "field_expression":
        receiver = node.child_by_field_name("argument")
        target = node.child_by_field_name("field") or node
        receiver_kind = "member"
    elif node.type == "qualified_identifier":
        receiver = node.child_by_field_name("scope")
        target = node.child_by_field_name("name") or node
        receiver_kind = "scope"
        if target.type == "qualified_identifier":
            nested = _callee_fact(target, source)
            scope = source_fragment(receiver, source, canonical=True) if receiver is not None else ""
            return {
                **nested,
                "path": _cpp_name_path(node, source),
                "receiver": "::".join(
                    part for part in (scope, nested["receiver"]) if part
                ),
            }
    else:
        receiver_kind = None
    path = _cpp_name_path(node, source)
    return {
        "path": path,
        "receiver": source_fragment(receiver, source, canonical=True)
        if receiver is not None
        else None,
        "receiver_kind": receiver_kind,
        "target_name": path[-1] if path else source_fragment(target, source),
        "template_arguments": _template_arguments(target, source),
    }


def _macros(root: Node, source: bytes, file_key: str) -> list[dict[str, Any]]:
    results = []
    for node in _walk(root):
        if node.type not in {"ue_gameplay_tag_macro", "ue_macro_invocation"}:
            continue
        name_node = node.child_by_field_name("head")
        arguments_node = node.child_by_field_name("arguments")
        if name_node is None or arguments_node is None:
            continue
        start = int(node.start_byte)
        end = int(arguments_node.end_byte)
        head = _text(name_node, source).rstrip()
        name = head[:-1].strip() if head.endswith("(") else head
        expression = source[start:end].decode("utf-8", errors="replace")
        arguments = [
            {
                "expression": source_fragment(argument, source),
                "literal_values": _string_literals(argument, source),
            }
            for argument in arguments_node.named_children
            if argument.type == "ue_macro_argument"
        ]
        results.append(
            {
                "name": name,
                "arguments": arguments,
                "tokens": _TOKEN_RE.findall(expression),
                "expression": source_fragment(node, source, canonical=True, end_byte=end),
                "file": file_key,
                "scope": expression_facts.scope_path(node, source),
                "line": source.count(b"\n", 0, start) + 1,
                "end_line": source.count(b"\n", 0, end) + 1,
                "start_offset": start,
                "end_offset": end,
            }
        )
    return results


def _macro_definitions(root: Node, source: bytes, file_key: str) -> list[dict[str, Any]]:
    results = []
    for node in _walk(root):
        if node.type not in {"preproc_def", "preproc_function_def"}:
            continue
        name = node.child_by_field_name("name")
        if name is None:
            continue
        parameters = node.child_by_field_name("parameters")
        results.append({
            "name": _text(name, source),
            "parameters": [
                _text(child, source) for child in parameters.children
                if child.type not in {"(", ")", ",", "comment"}
            ] if parameters is not None else None,
            "file": file_key, "line": _line(node), "end_line": _end_line(node),
        })
    return results


def _function_like_macro_definitions(root: Node, source: bytes) -> set[str]:
    results: set[str] = set()
    for node in _walk(root):
        if node.type != "preproc_function_def":
            continue
        name = node.child_by_field_name("name")
        if name is not None:
            results.add(_text(name, source))
    return results


def _includes(root: Node, source: bytes, file_key: str) -> list[dict[str, Any]]:
    results = []
    for node in _walk(root):
        if node.type != "preproc_include":
            continue
        path = node.child_by_field_name("path")
        if path is None:
            continue
        raw = _text(path, source).strip()
        if path.type == "ue_generated_header_path":
            kind = "generated_header"
            syntax = "quote"
            spelling = raw[1:-1]
        elif path.type == "ue_inline_generated_cpp_path":
            kind = "generated_source"
            syntax = "macro"
            spelling = raw
        elif path.type == "system_lib_string":
            kind = "regular"
            syntax = "angle"
            spelling = raw[1:-1]
        elif path.type == "string_literal":
            kind = "regular"
            syntax = "quote"
            spelling = raw[1:-1]
        else:
            kind = "regular"
            syntax = "macro"
            spelling = raw
        results.append(
            {
                "source_file": file_key,
                "included_file": None,
                "spelling": spelling.replace("\\", "/"),
                "syntax": syntax,
                "kind": kind,
                "line": _line(node),
            }
        )
    return results


def _declarator_name_path(node: Node | None, source: bytes) -> list[str]:
    if node is None:
        return []
    current = node
    while current.type in {
        "function_declarator",
        "pointer_declarator",
        "reference_declarator",
        "parenthesized_declarator",
        "array_declarator",
        "init_declarator",
    }:
        child = current.child_by_field_name("declarator")
        if child is None:
            break
        current = child
    return _cpp_name_path(current, source)


def _name_from_declarator(node: Node | None, source: bytes) -> tuple[str, str]:
    path = _declarator_name_path(node, source)
    return (path[-1], "::".join(path)) if path else ("", "")


def _declarator_modifiers(node: Node | None, source: bytes) -> tuple[str, str]:
    prefix: list[str] = []
    suffix: list[str] = []
    current = node
    while current is not None:
        child = current.child_by_field_name("declarator")
        if current.type in {"pointer_declarator", "abstract_pointer_declarator"}:
            prefix.append("*")
        elif current.type in {
            "reference_declarator",
            "reference_field_declarator",
            "abstract_reference_declarator",
        }:
            token = next(
                (
                    _text(item, source)
                    for item in current.children
                    if not item.is_named and _text(item, source) in {"&", "&&"}
                ),
                "&",
            )
            prefix.append(token)
        elif current.type == "array_declarator":
            size = current.child_by_field_name("size")
            suffix.append(
                f"[{source_fragment(size, source) if size is not None else ''}]"
            )
        if child is None:
            break
        current = child
    return "".join(prefix), "".join(reversed(suffix))


def _type_references(node: Node | None, source: bytes) -> list[str]:
    if node is None:
        return []
    results: list[str] = []

    def visit(current: Node) -> None:
        if current.type == "qualified_identifier":
            value = "::".join(_cpp_name_path(current, source))
            if value and value not in results:
                results.append(value)
            name = current.child_by_field_name("name")
            if name is not None and name.type in {"template_type", "template_function"}:
                arguments = name.child_by_field_name("arguments")
                if arguments is not None:
                    for child in arguments.named_children:
                        visit(child)
            return
        if current.type in {"template_type", "template_function"}:
            name = current.child_by_field_name("name")
            value = "::".join(_cpp_name_path(name, source))
            if value and value not in results:
                results.append(value)
            arguments = current.child_by_field_name("arguments")
            if arguments is not None:
                for child in arguments.named_children:
                    visit(child)
            return
        if current.type in {
            "type_identifier",
            "primitive_type",
            "sized_type_specifier",
        }:
            value = source_fragment(current, source)
            if value and value not in results:
                results.append(value)
            return
        for child in current.named_children:
            visit(child)

    visit(node)
    return results


def _type_fact(node: Node | None, source: bytes) -> dict[str, Any]:
    # A named inline definition used in a declaration denotes that name, not its body.
    if node is not None and node.type in _TYPE_NODES:
        node = node.child_by_field_name("name")
    expression = source_fragment(node, source, canonical=True) if node is not None else ""
    references = _type_references(node, source)
    primary = references[0] if references else None
    return {
        "expression": expression,
        "template_name": _text(node.child_by_field_name("name"), source) if node is not None and node.type == "template_type" else None,
        "name": primary.rsplit("::", 1)[-1] if primary else None,
        "qualified_name": primary,
        "references": references,
        "is_placeholder": node is not None and node.type == "placeholder_type_specifier",
    }


def _storage_classes(node: Node, source: bytes) -> list[str]:
    return [
        _text(child, source)
        for child in node.named_children
        if child.type == "storage_class_specifier"
    ]


def _is_scoped_enum(node: Node, source: bytes) -> bool:
    name = node.child_by_field_name("name")
    for child in node.children:
        if name is not None and child.start_byte >= name.start_byte:
            break
        if not child.is_named and _text(child, source) in {"class", "struct"}:
            return True
    return False


def _enumerator_facts(
    node: Node,
    source: bytes,
    file_key: str,
    macros_by_start: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    body = node.child_by_field_name("body")
    if body is None:
        return []
    results = []
    for enumerator in _walk(body):
        if enumerator.type != "enumerator":
            continue
        name_node = enumerator.child_by_field_name("name")
        if name_node is None:
            continue
        value_node = enumerator.child_by_field_name("value")
        macros = []
        for child in enumerator.named_children:
            if child.type != "ue_macro_invocation":
                continue
            macro = macros_by_start.get(int(child.start_byte))
            if macro is not None:
                macros.append(str(macro["expression"]))
        results.append(
            {
                "name": source_fragment(name_node, source),
                "value": (
                    source_fragment(value_node, source)
                    if value_node is not None
                    else None
                ),
                "macros": macros,
                "file": file_key,
                "line": _line(enumerator),
                "end_line": _end_line(enumerator),
            }
        )
    return results


def _leading_macros(
    node: Node,
    macros_by_start: dict[int, dict[str, Any]],
    target: str,
) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []
    current = node.prev_named_sibling
    while current is not None:
        if current.type == "comment":
            current = current.prev_named_sibling
            continue
        if current.type not in {"ue_gameplay_tag_macro", "ue_macro_invocation"}:
            break
        macro = macros_by_start.get(int(current.start_byte))
        if macro is not None:
            if not is_ue_declaration_annotation(str(macro["name"]), target):
                break
            results.append(macro)
        current = current.prev_named_sibling
    results.reverse()
    return results


def _leading_macro_expressions(
    node: Node,
    macros_by_start: dict[int, dict[str, Any]],
    target: str,
) -> list[str]:
    return [str(macro["expression"]) for macro in _leading_macros(node, macros_by_start, target)]


def _parameter_facts(function_declarator: Node, source: bytes) -> list[dict[str, Any]]:
    parameters = function_declarator.child_by_field_name("parameters")
    if parameters is None:
        return []
    results = []
    for parameter in parameters.named_children:
        if parameter.type not in {
            "parameter_declaration",
            "optional_parameter_declaration",
        }:
            continue
        declarator = parameter.child_by_field_name("declarator")
        name, _ = _name_from_declarator(declarator, source)
        specifiers = []
        for index, child in enumerate(parameter.children):
            if not child.is_named or child == declarator:
                continue
            if child.type in {"ue_parameter_macro", "ue_parameter_modifier"}:
                continue
            if parameter.field_name_for_child(index) == "default_value":
                continue
            specifiers.append(child)
        base_type = _type_fact(parameter.child_by_field_name("type"), source)
        type_expression = " ".join(source_fragment(child, source, canonical=True) for child in specifiers)
        prefix, suffix = _declarator_modifiers(declarator, source)
        type_expression = f"{type_expression}{prefix}{suffix}"
        results.append(
            {
                "name": name,
                "type_expression": type_expression,
                "type": base_type,
            }
        )
    return results


def _base_types(node: Node, source: bytes) -> list[str]:
    clause = next(
        (child for child in node.named_children if child.type == "base_class_clause"),
        None,
    )
    if clause is None:
        return []
    results = []
    for child in clause.named_children:
        if child.type in {"access_specifier", "virtual"}:
            continue
        value = source_fragment(child, source, canonical=True)
        if value and value not in results:
            results.append(value)
    return results


def _base_type_facts(node: Node, source: bytes) -> list[dict[str, Any]]:
    clause = next(
        (child for child in node.named_children if child.type == "base_class_clause"),
        None,
    )
    if clause is None:
        return []
    return [
        _type_fact(child, source)
        for child in clause.named_children
        if child.type != "access_specifier"
    ]


def _type_expression(declaration: Node, source: bytes) -> str:
    type_node = declaration.child_by_field_name("type")
    return source_fragment(type_node, source) if type_node is not None else ""


def _declarators(declaration: Node) -> list[Node]:
    return [
        child
        for index, child in enumerate(declaration.children)
        if child.is_named and declaration.field_name_for_child(index) == "declarator"
    ]


def _function_declarator(node: Node) -> Node | None:
    # The modifier nearest the name determines whether this declares a function
    # or an object containing a function pointer. Do not enter parameter types.
    function = None
    current = node
    while current is not None:
        child = current.child_by_field_name("declarator")
        if current.type in {"parenthesized_declarator", "reference_declarator", "reference_field_declarator"}:
            child = next((c for c in current.named_children if c.type != "comment"), None)
        if child is None:
            break
        if current.type == "function_declarator":
            function = current
        elif current.type in {"pointer_declarator", "reference_declarator", "reference_field_declarator", "array_declarator"}:
            function = None
        current = child
    return function


def _anonymous_namespace(node: Node) -> bool:
    parent = node.parent
    while parent is not None:
        if parent.type == "namespace_definition" and parent.child_by_field_name("name") is None:
            return True
        parent = parent.parent
    return False


def _function_qualifiers(
    node: Node, function_declarator: Node, source: bytes
) -> list[str]:
    values: set[str] = set()
    parameters = function_declarator.child_by_field_name("parameters")
    for child in function_declarator.named_children:
        if parameters is not None and child.start_byte < parameters.end_byte:
            continue
        if child.type in {"type_qualifier", "virtual_specifier"}:
            value = _text(child, source)
            if value in {"const", "override", "final"}:
                values.add(value)
    for child in node.children:
        if child.end_byte > function_declarator.start_byte:
            continue
        value = _text(child, source)
        if child.type == "storage_class_specifier" and value == "static":
            values.add(value)
        elif child.type == "virtual" or value == "virtual":
            values.add("virtual")
    return [
        value
        for value in ("const", "static", "virtual", "override", "final")
        if value in values
    ]


def _function_fact(
    node: Node,
    function_declarator: Node,
    source: bytes,
    file_key: str,
    namespaces: tuple[str, ...],
    owners: tuple[str, ...],
    role: str,
) -> dict[str, Any] | None:
    name_path = _declarator_name_path(function_declarator, source)
    if not name_path:
        return None
    name = name_path[-1]
    parameters = _parameter_facts(function_declarator, source)
    container = node.parent
    while container is not None and container.type not in _TYPE_NODES:
        container = container.parent
    test_method = container is not None and container.type == "ue_test_class_declaration"
    projected_test_method = False
    if test_method and node.child_by_field_name("type") is None:
        if name == "TEST_METHOD" and len(parameters) == 1:
            name = parameters[0]["type_expression"]
            projected_test_method = True
        elif name in UE_TEST_LIFECYCLE_METHODS and not parameters:
            name = UE_TEST_LIFECYCLE_METHODS[name]
            projected_test_method = True
        if projected_test_method:
            parameters = []
    owner_parts = list(owners)
    if len(name_path) > 1:
        prefix_parts = name_path[:-1]
        if namespaces and prefix_parts[: len(namespaces)] == list(namespaces):
            prefix_parts = prefix_parts[len(namespaces) :]
        owner_parts = prefix_parts
    owner = "::".join(owner_parts) or None
    qualified_parts = [*namespaces, *owner_parts, name]
    qualified_name = "::".join(qualified_parts)
    parameter_text = ", ".join(
        f"{item['type_expression']} {item['name']}".strip() for item in parameters
    )
    body = node.child_by_field_name("body")
    if body is None:
        function_try = next((child for child in node.named_children if child.type == "try_statement"), None)
        body = function_try.child_by_field_name("body") if function_try is not None else None
    declaration_end = body.start_byte if body is not None else node.end_byte
    declaration_text = source_fragment(node, source, end_byte=declaration_end).rstrip(";")
    qualifiers = _function_qualifiers(node, function_declarator, source)
    identity = "|".join(
        (
            "method" if owner else "free_function",
            "::".join(namespaces),
            owner or "",
            name,
            ",".join(item["type_expression"] for item in parameters),
            ",".join(value for value in qualifiers if value in {"const", "static"}),
        )
    )
    return {
        "usr": identity,
        # A signature denotes an entity; each syntax occurrence owns its own body.
        "occurrence_id": f"{file_key}:{node.start_byte}",
        "kind": "method" if owner else "free_function",
        "namespace": "::".join(namespaces) or None,
        "owner": owner,
        "name": name,
        "qualified_name": qualified_name,
        "parameters": parameter_text,
        "parameter_facts": parameters,
        "signature": declaration_text or source_fragment(function_declarator, source),
        "return_type": ({"expression": "void", "template_name": None, "name": "void",
                         "qualified_name": "void", "references": ["void"]}
                        if projected_test_method else _type_fact(node.child_by_field_name("type"), source)),
        "qualifiers": qualifiers,
        "role": role,
        "linkage": "internal" if "static" in qualifiers else "external",
        "anonymous_namespace": _anonymous_namespace(node),
        "file": file_key,
        "line": _line(node),
        "column": int(node.start_point.column) + 1,
        "end_line": _end_line(node),
        "start_offset": int(node.start_byte),
        "end_offset": int(node.end_byte),
    }


def _address_symbol(
    address: dict[str, Any], function: dict[str, Any], resolver: LocalNameResolver,
) -> dict[str, Any] | None:
    """Classify an address using selected-file declarations and lexical bindings."""
    symbol = {"kind": "unknown", "spelling": address["expression"],
              "line": address["line"], "start_offset": address["start_offset"]}
    if address["target_kind"] not in {"identifier", "qualified_identifier", "template_function"}:
        return symbol
    path = address["path"]
    if not path:
        return symbol
    if not address["global_scope"] and path[0] in address["bindings"]:
        return None if len(path) == 1 else symbol
    name = ("::" if address["global_scope"] else "") + "::".join(path)
    found = resolver.resolve(name, function["qualified_name"], address["bindings"])
    if found:
        if found["kind"] in {"local", "parameter", "member", "global"}:
            return None
        if found["kind"] == "function":
            symbol.update(kind="function_address", spelling=address["target_expression"])
            if len(path) > 1:
                symbol["owner_type"] = "::".join(path[:-1])
    return symbol


def _function_references(
    node: Node,
    source: bytes,
) -> dict[str, Any]:
    symbols: list[dict[str, Any]] = []
    calls: list[dict[str, Any]] = []
    controls: list[dict[str, Any]] = []
    call_details: list[dict[str, Any]] = []
    addresses: list[dict[str, Any]] = []
    local_variables: list[dict[str, str]] = []
    identifier_references: list[dict[str, Any]] = []
    statements = []
    binding_nodes = [current for current in _walk_function_body(node)
                     if current.type in {"declaration", "parameter_declaration", "optional_parameter_declaration", "for_range_loop"}]

    def bindings_at(current):
        return expression_facts.visible_bindings(current, node, source, _walk_function_body,
            _type_fact, _declarators, _name_from_declarator, binding_nodes)

    # Only executable regions belong to a definition. Defaults, noexcept and
    # trailing return types belong to its declaration, even when they contain calls.
    regions = [child for child in node.named_children
               if child.type in {"field_initializer_list", "compound_statement", "try_statement"}]
    for current in (item for region in regions for item in _walk_function_body(region, executable=True)):
        fact = retrieval_statement(current, source)
        if fact is not None:
            statements.append(fact)
        if current.type == "pointer_expression" and _text(current.child_by_field_name("operator"), source) == "&":
            target = current.child_by_field_name("argument")
            while target is not None and target.type == "parenthesized_expression":
                target = next(iter(target.named_children), None)
            if target is not None:
                addresses.append({
                    "expression": source_fragment(current, source, canonical=True),
                    "target_expression": source_fragment(target, source, canonical=True),
                    "target_kind": target.type, "path": _cpp_name_path(target, source),
                    "global_scope": target.type == "qualified_identifier" and target.child_by_field_name("scope") is None,
                    "bindings": bindings_at(current),
                    "line": _line(current), "start_offset": int(current.start_byte),
                })
        if current.type in {"identifier", "qualified_identifier"} and (
            current.parent is None or current.parent.type != "qualified_identifier"
        ):
            identifier_references.append(
                {
                    "path": _cpp_name_path(current, source),
                    "qualified": current.type == "qualified_identifier",
                    "bindings": bindings_at(current),
                    "global_scope": current.type == "qualified_identifier"
                    and current.child_by_field_name("scope") is None,
                    "line": _line(current),
                    "start_offset": int(current.start_byte),
                }
            )
        if current.type in _CONTROL_NODES:
            controls.append(
                {
                    "kind": _CONTROL_NODES[current.type],
                    "location": {"line": _line(current)},
                }
            )
        if current.type == "declaration":
            type_expression = _type_expression(current, source)
            type_fact = _type_fact(current.child_by_field_name("type"), source)
            type_name = str(type_fact.get("expression") or "")
            if type_name and type_name not in _PRIMITIVE_TYPES and not type_fact["is_placeholder"]:
                symbols.append(
                    {"kind": "type", "spelling": type_name, "line": _line(current),
                     "start_offset": int(current.start_byte)}
                )
            for declarator in _declarators(current):
                if _function_declarator(declarator) is not None:
                    continue
                name, _ = _name_from_declarator(declarator, source)
                if name and type_name:
                    local_variables.append(
                        {
                            "name": name,
                            "type_expression": type_expression,
                            "type": type_fact,
                        }
                    )
        if (
            current.type == "type_descriptor"
            and current.parent is not None
            and current.parent.type == "template_argument_list"
            and current.parent.parent is not None
            and current.parent.parent.type in {"template_method", "template_function"}
        ):
            type_name = source_fragment(current, source, canonical=True)
            if type_name and type_name not in _PRIMITIVE_TYPES:
                symbols.append({
                    "kind": "type", "spelling": type_name, "line": _line(current),
                    "start_offset": int(current.start_byte),
                })
        if expression_facts.expression_kind(current, source) != "call_expression":
            continue
        callee_node = current.child_by_field_name("function")
        arguments_node = current.child_by_field_name("arguments")
        if callee_node is None:
            continue
        raw_callee = source_fragment(callee_node, source)
        callee_fact = _callee_fact(callee_node, source)
        callee = (raw_callee if callee_fact["receiver_kind"] == "indirect"
                  else source_fragment(callee_node, source, normalize_members=True))
        receiver_node = (
            callee_node.child_by_field_name("argument")
            if callee_node.type == "field_expression"
            else callee_node.child_by_field_name("scope")
        )
        receiver_fact = None
        if receiver_node is not None:
            receiver_fact = _callee_fact(receiver_node, source)
            if receiver_node.type == "call_expression":
                receiver_fact["call_expression"] = source_fragment(receiver_node, source, canonical=True)
        target_name = str(callee_fact["target_name"])
        argument_nodes = (
            [child for child in arguments_node.named_children if child.type != "comment"]
            if arguments_node is not None else []
        )
        arguments = [source_fragment(child, source) for child in argument_nodes]
        argument_details = (
            [
                {
                    "expression": source_fragment(child, source),
                    "syntax_kind": child.type,
                    "literal_values": _string_literals(child, source),
                    "name_path": _cpp_name_path(child, source),
                }
                for child in argument_nodes
            ]
            if arguments_node is not None
            else []
        )
        line = _line(current)
        calls.append({"callee": callee, "location": {"line": line}})
        call_details.append(
            {
                "syntax": expression_facts.expression(current, source),
                "argument_syntax": [expression_facts.expression(arg, source) for arg in argument_nodes],
                "execution_scope": expression_facts.execution_scope(current, source),
                "result_target": expression_facts.result_target(current, source),
                "result_used": expression_facts.result_is_used(current),
                "contexts": call_contexts(current, source),
                "bindings": bindings_at(current),
                "callee": callee,
                "raw_callee": raw_callee,
                "callee_path": callee_fact["path"],
                "receiver": callee_fact["receiver"],
                "receiver_kind": callee_fact["receiver_kind"],
                "expression": source_fragment(current, source),
                "arguments": arguments,
                "argument_details": argument_details,
                "template_arguments": callee_fact["template_arguments"],
                "target_name": target_name,
                "target_owner": None,
                "receiver_fact": receiver_fact,
                "line": line,
                "start_offset": int(current.start_byte),
            }
        )
    return {
        "external_symbols": symbols,
        "calls": calls,
        "controls": controls,
        "call_details": call_details,
        "addresses": addresses,
        "local_variables": local_variables,
        "identifier_references": identifier_references,
        "statements": statements,
    }


def _parse_file(path: Path, parser: Parser) -> dict[str, Any]:
    source = path.read_bytes()
    file_key = _normal_key(path)
    tree = parser.parse(source)
    macros = _macros(tree.root_node, source, file_key)
    macros_by_start = {int(item["start_offset"]): item for item in macros}
    types: list[dict[str, Any]] = []
    functions: list[dict[str, Any]] = []
    variables: list[dict[str, Any]] = []
    references: dict[str, dict[str, Any]] = {}
    aliases = []

    def append_gameplay_tag_macro(
        macro: dict[str, Any],
        namespaces: tuple[str, ...],
        owners: tuple[str, ...],
    ) -> None:
        if owners:
            return
        symbol = ue_gameplay_tag_symbol(
            str(macro["name"]),
            [
                str(argument.get("expression") or "")
                for argument in macro.get("arguments", [])
            ],
        )
        if symbol is None:
            return
        symbol_name, role, linkage = symbol
        qualified = (
            symbol_name
            if "::" in symbol_name
            else "::".join((*namespaces, symbol_name))
        )
        variables.append(
            {
                "usr": f"variable|{qualified}",
                "name": symbol_name.rsplit("::", 1)[-1],
                "qualified_name": qualified,
                "namespace": qualified.rsplit("::", 1)[0] if "::" in qualified else None,
                "type_expression": "FNativeGameplayTag",
                "type": {
                    "expression": "FNativeGameplayTag",
                    "name": "FNativeGameplayTag",
                    "qualified_name": "FNativeGameplayTag",
                    "references": ["FNativeGameplayTag"],
                },
                "role": role,
                "linkage": linkage,
                "storage_classes": (
                    ["extern"]
                    if role == "declaration"
                    else (["static"] if linkage == "internal" else [])
                ),
                "macros": [],
                "file": file_key,
                "line": int(macro["line"]),
                "end_line": int(macro["end_line"]),
                "start_offset": int(macro["start_offset"]),
                "end_offset": int(macro["end_offset"]),
            }
        )

    def visit_local_types(node: Node, namespaces: tuple[str, ...], owners: tuple[str, ...]) -> None:
        if node.type in _TYPE_NODES:
            visit(node, namespaces, owners)
            return
        for child in node.named_children:
            visit_local_types(child, namespaces, owners)

    def visit(node: Node, namespaces: tuple[str, ...], owners: tuple[str, ...]) -> None:
        if node.type == "friend_declaration":
            # An unqualified friend definition belongs to the enclosing namespace.
            for child in node.named_children:
                visit(child, namespaces, ())
            return
        if node.type in {"alias_declaration", "type_definition"}:
            name_node = node.child_by_field_name("name") or node.child_by_field_name("declarator")
            target = node.child_by_field_name("type")
            if name_node is not None and target is not None:
                if target.type == "type_descriptor":
                    target = target.child_by_field_name("type") or target
                aliases.append({
                    "qualified_name": "::".join((*namespaces, *owners, _text(name_node, source))),
                    "type": _type_fact(target, source), "file": file_key, "line": _line(node),
                    "anonymous_namespace": _anonymous_namespace(node),
                })
            return
        if node.type == "namespace_definition":
            name_node = node.child_by_field_name("name")
            name = source_fragment(name_node, source) if name_node is not None else ""
            body = node.child_by_field_name("body")
            if body is not None:
                visit(body, (*namespaces, name) if name else namespaces, owners)
            return
        if node.type in {"ue_gameplay_tag_macro", "ue_macro_invocation"}:
            macro = macros_by_start.get(int(node.start_byte))
            if macro is not None:
                append_gameplay_tag_macro(macro, namespaces, owners)
            return
        if node.type in _TYPE_NODES:
            name_node = node.child_by_field_name("name")
            body = node.child_by_field_name("body")
            test_head = node.child_by_field_name("begin") or node
            if node.type in {"ue_test_class_declaration", "ue_test_spec_declaration"}:
                arguments = test_head.child_by_field_name("arguments")
                name_node = next((child for child in arguments.named_children if child.type != "comment"), None)
                if node.type == "ue_test_spec_declaration":
                    body = node
            name = source_fragment(name_node, source) if name_node is not None else ""
            if not name:
                return
            kind = _TYPE_NODES[node.type]
            qualified = "::".join((*namespaces, *owners, name))
            fields = []
            methods = []

            def append_member_declaration(
                child: Node, *, append_function: bool
            ) -> None:
                type_expression = _type_expression(child, source)
                type_fact = _type_fact(child.child_by_field_name("type"), source)
                for declarator in _declarators(child):
                    function_declarator = _function_declarator(declarator)
                    if function_declarator is not None:
                        role = "definition" if child.type == "function_definition" else "declaration"
                        function = _function_fact(
                            child,
                            function_declarator,
                            source,
                            file_key,
                            namespaces,
                            (*owners, name),
                            role,
                        )
                        if function is not None:
                            function["macros"] = _leading_macro_expressions(
                                child, macros_by_start, "function"
                            )
                            if append_function:
                                functions.append(function)
                            methods.append(
                                {
                                    "name": function["name"],
                                    "signature": function["signature"],
                                    "role": role,
                                    "macros": function["macros"],
                                    "line": _line(child),
                                    "end_line": _end_line(child),
                                }
                            )
                        continue
                    field_name, _ = _name_from_declarator(declarator, source)
                    if field_name:
                        fields.append(
                            {
                                "name": field_name,
                                "type_expression": type_expression,
                                "type": type_fact,
                                "macros": _leading_macro_expressions(
                                    child, macros_by_start, "field"
                                ),
                                "line": _line(child),
                                "end_line": _end_line(child),
                                "start_offset": int(child.start_byte),
                                "end_offset": int(child.end_byte),
                            }
                        )

            def append_contained_members(container: Node) -> None:
                for child in container.named_children:
                    if child.type in {"field_declaration", "declaration", "function_definition"}:
                        # The normal recursive visitor records these functions
                        # in the file model. Add only the owning type anchor here.
                        append_member_declaration(child, append_function=False)
                    elif child.type in _CONTAINER_NODES:
                        append_contained_members(child)

            if body is not None and kind != "enum":
                for child in body.named_children:
                    if child.type in {"field_declaration", "declaration", "function_definition"}:
                        append_member_declaration(child, append_function=child.type == "field_declaration")
                    elif child.type in _CONTAINER_NODES:
                        append_contained_members(child)
            type_macros = _leading_macros(node, macros_by_start, "type")
            declaration_macros = [str(macro["expression"]) for macro in type_macros]
            if node.type in {"ue_test_class_declaration", "ue_test_spec_declaration"}:
                arguments = test_head.child_by_field_name("arguments")
                declaration_macros.append(source_fragment(test_head, source, end_byte=arguments.end_byte))
            types.append(
                {
                    "usr": f"{kind}|{qualified}",
                    "anonymous_namespace": _anonymous_namespace(node),
                    "kind": kind,
                    "name": name,
                    "namespace": "::".join(namespaces) or None,
                    "owner": "::".join(owners) or None,
                    "qualified_name": qualified,
                    "role": "definition" if body is not None else "declaration",
                    "base_types": _base_types(node, source),
                    "base_type_facts": _base_type_facts(node, source),
                    "fields": fields,
                    "methods": methods,
                    "enumerators": (
                        _enumerator_facts(
                            node, source, file_key, macros_by_start
                        )
                        if kind == "enum"
                        else []
                    ),
                    "scoped": kind == "enum" and _is_scoped_enum(node, source),
                    "macros": declaration_macros,
                    "macro_names": [macro["name"] for macro in type_macros],
                    "annotation_line": int(type_macros[0]["line"]) if type_macros else _line(node),
                    "file": file_key,
                    "line": _line(node),
                    "end_line": _end_line(node),
                    "start_offset": int(node.start_byte),
                    "end_offset": int(node.end_byte),
                }
            )
            if body is not None:
                for child in body.named_children:
                    if child.type != "field_declaration":
                        visit(child, namespaces, (*owners, name))
                        continue
                    nested_types = [
                        item
                        for item in child.named_children
                        if item.type in _TYPE_NODES
                    ]
                    for nested in nested_types:
                        visit(nested, namespaces, (*owners, name))
            return
        if node.type == "function_definition":
            declarator = _function_declarator(node)
            if declarator is None:
                return
            function = _function_fact(
                node, declarator, source, file_key, namespaces, owners, "definition"
            )
            if function is not None:
                function["macros"] = _leading_macro_expressions(
                    node, macros_by_start, "function"
                )
                functions.append(function)
                references[function["occurrence_id"]] = _function_references(
                    node, source
                )
                body = node.child_by_field_name("body")
                if body is not None:
                    local_owners = tuple(filter(None, str(function["owner"] or "").split("::")))
                    visit_local_types(body, namespaces, (*local_owners, function["name"]))
            return
        if node.type in {"declaration", "field_declaration"}:
            direct_types = [
                child for child in node.named_children if child.type in _TYPE_NODES
            ]
            if direct_types:
                for child in direct_types:
                    visit(child, namespaces, owners)
            type_expression = _type_expression(node, source)
            type_fact = _type_fact(node.child_by_field_name("type"), source)
            storage_classes = _storage_classes(node, source)
            for item in _declarators(node):
                declarator = _function_declarator(item)
                if declarator is not None:
                    function = _function_fact(
                        node,
                        declarator,
                        source,
                        file_key,
                        namespaces,
                        owners,
                        "declaration",
                    )
                    if function is not None:
                        function["macros"] = _leading_macro_expressions(
                            node, macros_by_start, "function"
                        )
                        functions.append(function)
                    continue
                if not owners:
                    name, declared_name = _name_from_declarator(item, source)
                    if not name:
                        continue
                    namespace = "::".join(namespaces)
                    qualified = (
                        declared_name
                        if not namespace or declared_name.startswith(f"{namespace}::")
                        else f"{namespace}::{declared_name}"
                    )
                    variables.append(
                        {
                            "usr": f"variable|{qualified}",
                            "anonymous_namespace": _anonymous_namespace(node),
                            "name": name,
                            "qualified_name": qualified,
                            "namespace": namespace or None,
                            "type_expression": type_expression,
                            "type": type_fact,
                            "role": "declaration"
                            if "extern" in storage_classes and item.child_by_field_name("value") is None
                            else "definition",
                            "linkage": "internal"
                            if "static" in storage_classes
                            else "external",
                            "storage_classes": storage_classes,
                            "macros": _leading_macro_expressions(
                                node, macros_by_start, "field"
                            ),
                            "file": file_key,
                            "line": _line(node),
                            "end_line": _end_line(node),
                            "start_offset": int(node.start_byte),
                            "end_offset": int(node.end_byte),
                        }
                    )
            return
        if node.type in _CONTAINER_NODES:
            for child in node.named_children:
                visit(child, namespaces, owners)

    visit(tree.root_node, (), ())
    scopes = sorted(
        (item for item in [*types, *functions] if item["role"] == "definition"),
        key=lambda item: item["end_offset"] - item["start_offset"],
    )
    for macro in macros:
        owner = next((item for item in scopes
                      if item["start_offset"] <= macro["start_offset"] < item["end_offset"]), None)
        if owner is not None:
            macro["scope"] = owner["qualified_name"]
    diagnostics = []
    syntax_nodes = list(_walk_all(tree.root_node))
    for node in syntax_nodes:
        if node.is_error or node.is_missing:
            detail = (
                f"missing syntax {node.type!r}"
                if node.is_missing
                else "an incomplete syntax region"
            )
            diagnostics.append(
                {
                    "severity": 2,
                    "message": f"Tree-sitter reported {detail}",
                    "file": file_key,
                    "line": _line(node),
                }
            )
    for node in syntax_nodes:
        if (
            node.has_error
            and not node.is_error
            and not node.is_missing
            and not any(child.has_error for child in node.children)
        ):
            diagnostics.append(
                {
                    "severity": 2,
                    "message": "Tree-sitter reported a hidden syntax recovery",
                    "file": file_key,
                    "line": _line(node),
                }
            )
    return {
        "aliases": aliases,
        "file": file_key,
        # Evidence and fingerprints must describe the bytes used by this parse.
        "source_text": source.decode("utf-8-sig", errors="replace").replace("\r\n", "\n").replace("\r", "\n"),
        "types": types,
        "functions": functions,
        "variables": variables,
        "references": references,
        "includes": _includes(tree.root_node, source, file_key),
        "macros": macros,
        "macro_definitions": _macro_definitions(tree.root_node, source, file_key),
        "function_like_macro_definitions": _function_like_macro_definitions(
            tree.root_node, source
        ),
        "diagnostics": diagnostics,
    }


def _deduplicate(
    items: list[dict[str, Any]], keys: tuple[str, ...]
) -> list[dict[str, Any]]:
    unique = {tuple(item.get(key) for key in keys): item for item in items}
    return list(unique.values())


def _finalize_references(
    model: dict[str, Any], function_like_macro_definitions: set[str]
) -> None:
    resolver = LocalNameResolver(model)
    functions_by_occurrence = {
        str(item["occurrence_id"]): item
        for item in model["functions"]
        if item["role"] == "definition"
    }
    for occurrence_id, references in model["references"].items():
        function = functions_by_occurrence[occurrence_id]
        symbols = list(references.get("external_symbols", []))
        for call in references.get("call_details", []):
            callee = str(call["callee"])
            target_name = str(call.get("target_name") or "")
            segments = [str(part) for part in call.get("callee_path", [])]
            receiver = str(call.get("receiver") or "")
            bindings = call["bindings"]
            scope = function["qualified_name"]
            callee_syntax = call["syntax"]["function"]
            name = "::".join(segments)
            if callee_syntax["expression"].lstrip().startswith("::"):
                name = "::" + name
            found = resolver.resolve(name, scope, bindings) if call["receiver_kind"] != "member" else None
            functions = found["value"] if found and found["kind"] == "function" else []
            free = next((f for f in functions if not f.get("owner")), None)
            constructed = found["value"] if found and found["kind"] == "type" and not found["value"].get("ambiguous") else None
            resolved_owner = ""
            if call["receiver_kind"] == "member":
                _, owner_fact = resolver.subject(callee_syntax.get("receiver"), call, scope)
                resolved_owner = resolver.owner_type(owner_fact, scope)
            elif functions and free is None:
                resolved_owner = functions[0]["qualified_name"].rpartition("::")[0]
            elif call["receiver_kind"] == "scope" and found is None:
                resolved_owner = receiver
            if (not resolved_owner and call["receiver_kind"] == "member" and len(segments) >= 3
                    and is_ue_same_type_static_accessor(segments[-2])
                    and receiver.endswith(f"::{segments[-2]}()")):
                resolved_owner = (call.get("receiver_fact") or {}).get("receiver") or ""
            if len(segments) == 1 and (
                is_ue_function_like_macro(target_name)
                or target_name in function_like_macro_definitions
            ):
                if not is_ignored_external_macro(target_name):
                    symbols.append(
                        {
                            "kind": "macro",
                            "spelling": f"{target_name}()",
                            "line": int(call["line"]),
                            "start_offset": int(call["start_offset"]),
                        }
                    )
            elif constructed is not None:
                symbols.append({"kind": "type", "spelling": constructed["qualified_name"],
                                "line": int(call["line"]), "start_offset": int(call["start_offset"])})
            elif resolved_owner:
                call["target_owner"] = resolved_owner
                is_static_accessor = (
                    call.get("receiver_kind") == "scope"
                    and is_ue_same_type_static_accessor(target_name)
                )
                if not is_static_accessor and not is_ignored_external_member_call(
                    resolved_owner, target_name
                ):
                    symbols.append(
                        {
                            "kind": "member_call",
                            "spelling": f"{resolved_owner}->{target_name}()",
                            "owner_type": resolved_owner,
                            "line": int(call["line"]),
                            "start_offset": int(call["start_offset"]),
                        }
                    )
            elif free is not None:
                symbols.append(
                    {
                        "kind": "free_function",
                        "spelling": free["qualified_name"],
                        "line": int(call["line"]),
                        "start_offset": int(call["start_offset"]),
                    }
                )
            elif target_name:
                symbols.append(
                    {
                        "kind": "unknown",
                        "spelling": f"{callee}()",
                        "line": int(call["line"]),
                        "start_offset": int(call["start_offset"]),
                    }
                )
        for address in references["addresses"]:
            symbol = _address_symbol(address, function, resolver)
            if symbol is not None:
                symbols.append(symbol)
        for reference in references.get("identifier_references", []):
            path = reference["path"]
            if not path:
                continue
            name = ("::" if reference["global_scope"] else "") + "::".join(path)
            found = resolver.resolve(name, function["qualified_name"], reference["bindings"])
            if not found or found["kind"] != "global":
                continue
            item = found["value"]
            symbols.append(
                {
                    "kind": "global_variable",
                    "spelling": item["qualified_name"],
                    "line": int(reference["line"]),
                    "start_offset": int(reference["start_offset"]),
                }
            )
        # Preserve occurrence facts before the legacy line-based presentation.
        references["symbol_occurrences"] = sorted(
            _deduplicate(symbols, ("kind", "spelling", "owner_type", "start_offset")),
            key=lambda item: int(item["start_offset"]),
        )
        references["external_symbols"] = sorted(
            _deduplicate(symbols, ("kind", "spelling", "owner_type", "line")),
            key=lambda item: int(item["start_offset"]),
        )
    analyze_delegates(model)



def _normalize_function_names(model: dict[str, Any]) -> None:
    types = {item["qualified_name"] for item in model["types"]
             if item["kind"] in {"class", "struct", "union"}}
    declarations = {item["qualified_name"] for item in model["functions"] if item["role"] == "declaration"}
    for item in model["functions"]:
        parts = item["qualified_name"].split("::")
        original = item["qualified_name"]
        for index in range(len(parts) - 2, 0, -1):
            # C::C can denote the injected class name. Repeated namespace names
            # and owners absent from the selection supply no such evidence.
            if parts[index] != parts[index - 1] or "::".join(parts[:index]) not in types:
                continue
            candidate = "::".join(parts[:index] + parts[index + 1:])
            if candidate not in declarations:
                continue
            item["source_qualified_name"] = original
            item["qualified_name"] = candidate
            owner = candidate.rpartition("::")[0]
            namespace = item.get("namespace")
            item["owner"] = owner.removeprefix(namespace + "::") if namespace else owner
            identity = item["usr"].split("|")
            identity[2] = item["owner"]
            item["usr"] = "|".join(identity)
            break


def load_cpp_unit(
    anchor: Path,
    unit_files: list[Path],
    project_root: Path,
) -> dict[str, Any]:
    anchor = anchor.resolve()
    project_root = project_root.resolve()
    if not anchor.is_file():
        raise CppFrontendError(f"C++ source file is not a file: {anchor}")
    parser = _parser()
    parsed = [_parse_file(path.resolve(), parser) for path in unit_files]
    model: dict[str, Any] = {
        "engine": ENGINE,
        "version": frontend_version(),
        "source_texts": {result["file"]: result["source_text"] for result in parsed},
        "types": [item for result in parsed for item in result["types"]],
        "aliases": [item for result in parsed for item in result["aliases"]],
        "functions": [item for result in parsed for item in result["functions"]],
        "variables": [item for result in parsed for item in result["variables"]],
        "references": {
            key: value
            for result in parsed
            for key, value in result["references"].items()
        },
        "includes": [item for result in parsed for item in result["includes"]],
        "macros": [item for result in parsed for item in result["macros"]],
        "macro_definitions": [item for result in parsed for item in result["macro_definitions"]],
        "diagnostics": [item for result in parsed for item in result["diagnostics"]],
    }
    for key in ("types", "functions", "variables"):
        model[key].sort(
            key=lambda item: (
                str(item["file"]),
                int(item["line"]),
                str(item.get("qualified_name") or item.get("name") or ""),
                str(item.get("role") or ""),
            )
        )
    model["includes"].sort(
        key=lambda item: (item["source_file"], item["line"], item["spelling"])
    )
    model["macros"].sort(key=lambda item: (item["file"], item["line"], item["name"]))
    model["diagnostic_error_count"] = sum(
        int(item["severity"]) >= 2 for item in model["diagnostics"]
    )
    function_like_macro_definitions = {
        name
        for result in parsed
        for name in result["function_like_macro_definitions"]
    }
    _normalize_function_names(model)
    _finalize_references(model, function_like_macro_definitions)
    return model


def syntax_projection(model: dict[str, Any], path: Path) -> dict[str, Any]:
    key = _normal_key(path)
    functions = [item for item in model["functions"] if item["file"] == key]
    return {
        "engine": model["engine"],
        "language": "cpp",
        "parse_error_count": sum(
            1 for item in model["diagnostics"] if item["file"] == key
        ),
        "includes": [
            {"text": item["spelling"], "location": {"line": item["line"]}}
            for item in model["includes"]
            if item["source_file"] == key
        ],
        "types": [
            {
                "kind": item["kind"],
                "name": item["name"],
                "namespace": item["namespace"],
                "owner": item["owner"],
                "qualified_name": item["qualified_name"],
                "base_types": item["base_types"],
                "type_references": [
                    {
                        "kind": "field",
                        "name": field["name"],
                        "type_expression": field["type_expression"],
                        "location": {"line": field["line"]},
                    }
                    for field in item["fields"]
                ],
                "location": {"line": item["line"]},
            }
            for item in model["types"]
            if item["file"] == key and item["role"] == "definition"
        ],
        "functions": [
            {
                "name": item["qualified_name"],
                "signature": item["signature"],
                "has_body": item["role"] == "definition",
                "location": {"line": item["line"]},
                "calls": model["references"].get(item["occurrence_id"], {}).get("calls", []),
                "controls": model["references"]
                .get(item["occurrence_id"], {})
                .get("controls", []),
            }
            for item in functions
        ],
    }
