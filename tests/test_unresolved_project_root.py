from __future__ import annotations

"""Regression: project roots given as Windows 8.3 short names or symlinks must work.

On Windows CI the temp directory can be an 8.3 short path (e.g.
C:\\Users\\RUNNER~1\\...), while file paths resolved by the tools use the long
name. Project graph construction must resolve the root the same way as the
files, without changing the case-preserving file identity used on Linux.
"""

import os
from pathlib import Path
import sys
import tempfile
import unittest

from tests.support import ROOT

sys.path.insert(0, str(ROOT / "sourcetools"))

from ue_project_tools.project_graph import (  # noqa: E402
    _build_call_graph,
    build_project_graph,
    dependency_result,
)


def _windows_short_path(path: Path) -> Path | None:
    if os.name != "nt":
        return None
    import ctypes

    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetShortPathNameW(str(path), buffer, len(buffer))
    if length == 0 or length >= len(buffer):
        return None
    short = Path(buffer.value)
    return short if short != path.resolve() else None


def _symlink_alias(target: Path, link: Path) -> bool:
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError, AttributeError):
        return False
    return link.is_symlink()


class UnresolvedProjectRootTests(unittest.TestCase):
    def _make_project(self, directory: Path) -> Path:
        root = directory / "LongProjectDirectoryName" / "GameProject"
        header = root / "Source" / "MixedModule" / "Public" / "MixedActor.h"
        source = root / "Source" / "MixedModule" / "Private" / "MixedActor.cpp"
        header.parent.mkdir(parents=True)
        source.parent.mkdir(parents=True)
        header.write_text(
            "#pragma once\n"
            "class FBase {};\n"
            "class FOwner : public FBase\n"
            "{\n"
            "public:\n"
            "    void Run();\n"
            "};\n",
            encoding="utf-8",
        )
        source.write_text(
            '#include "MixedActor.h"\n'
            "void Helper() {}\n"
            "void FOwner::Run() { Helper(); }\n",
            encoding="utf-8",
        )
        return root

    def _aliases(self, directory: Path, root: Path) -> list[tuple[str, Path]]:
        aliases: list[tuple[str, Path]] = []
        short = _windows_short_path(root)
        if short is not None:
            aliases.append(("windows-8.3-short-name", short))
        link = directory / "ProjectAlias"
        if _symlink_alias(root, link):
            aliases.append(("symlink", link))
        return aliases

    def _check_alias(self, root: Path, alias: Path) -> None:
        expected_graph, expected_parsed, expected_problems = build_project_graph(root.resolve())
        graph, parsed, problems = build_project_graph(alias)
        self.assertEqual(problems, expected_problems)
        self.assertEqual(parsed, expected_parsed)
        self.assertEqual(graph.document(), expected_graph.document())
        self.assertTrue(parsed)
        for item in parsed:
            self.assertIn("MixedModule", item["path"])
            self.assertTrue((root / item["path"]).is_file(), item["path"])

        expected = dependency_result(root.resolve())
        result = dependency_result(alias)
        self.assertEqual(result, expected)
        self.assertGreaterEqual(len(result["call_graph"]["functions"]), 1)

        calls = _build_call_graph(alias)
        self.assertEqual(calls, _build_call_graph(root.resolve()))

    def test_project_graph_accepts_unresolved_project_root(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = self._make_project(base)
            aliases = self._aliases(base, root)
            if not aliases:
                self.skipTest("No unresolved alias (8.3 short name or symlink) available")
            for label, alias in aliases:
                with self.subTest(alias=label):
                    self.assertNotEqual(alias, alias.resolve())
                    self._check_alias(root, alias)

    def test_dependency_cli_accepts_short_or_symlinked_project(self) -> None:
        from tests.support import run_cli

        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = self._make_project(base)
            aliases = self._aliases(base, root)
            if not aliases:
                self.skipTest("No unresolved alias (8.3 short name or symlink) available")
            _, expected = run_cli(
                "sourcetools/ue_analyze_cxx_dependencies.py", "--project", root.resolve()
            )
            for label, alias in aliases:
                with self.subTest(alias=label):
                    completed, document = run_cli(
                        "sourcetools/ue_analyze_cxx_dependencies.py", "--project", alias
                    )
                    self.assertEqual(completed.returncode, 0, document)
                    self.assertEqual(document, expected)


if __name__ == "__main__":
    unittest.main()
