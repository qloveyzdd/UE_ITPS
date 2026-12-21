#!/usr/bin/env python3
"""Parse every project-local .h/.cpp under a Lyra (or similar) .uproject and require 0 ERROR nodes.

Lyra is an external mirror and is not vendored in this repository. Provide the
project via UE_ITPS_LYRA_PROJECT, or pass the .uproject path as argv[1].
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_ue_cpp


SKIP = {".git", "binaries", "intermediate", "saved", "deriveddatacache"}


def main() -> int:
    raw = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("UE_ITPS_LYRA_PROJECT", "")
    if not raw:
        print("UE_ITPS_LYRA_PROJECT is unset and no path was passed; nothing to check.", file=sys.stderr)
        return 2
    project = Path(raw).expanduser().resolve()
    if not project.is_file() or project.suffix.casefold() != ".uproject":
        print(f"Expected an existing .uproject file: {project}", file=sys.stderr)
        return 2
    root = project.parent
    files = [
        path
        for path in sorted([*root.rglob("*.h"), *root.rglob("*.cpp")])
        if not any(part.casefold() in SKIP for part in path.parts)
    ]
    parser = Parser(Language(tree_sitter_ue_cpp.language()))
    error_nodes = 0
    error_files = 0
    for path in files:
        tree = parser.parse(path.read_bytes())
        stack = [tree.root_node]
        file_errors = 0
        while stack:
            node = stack.pop()
            if node.type == "ERROR" or node.is_error:
                file_errors += 1
            stack.extend(node.children)
        if file_errors or tree.root_node.has_error:
            error_files += 1
            print(f"ERROR in {path.relative_to(root).as_posix()} ({file_errors} nodes)")
        error_nodes += file_errors
    print(f"lyra_files={len(files)} error_files={error_files} error_nodes={error_nodes}")
    if error_nodes != 0:
        print(f"Expected 0 ERROR nodes, found {error_nodes}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
