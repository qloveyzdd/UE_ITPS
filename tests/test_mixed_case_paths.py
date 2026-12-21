from __future__ import annotations

"""Regression: mixed-case project paths must round-trip on case-sensitive filesystems."""

from pathlib import Path
import sys
import tempfile
import unittest

from tests.support import ROOT, create_fixture, run_cli, write_json

sys.path.insert(0, str(ROOT / "sourcetools"))

from ue_project_tools.cpp_frontend import _normal_key, load_cpp_unit
from ue_project_tools.project_graph import build_project_graph, dependency_result
from ue_project_tools.source_scope import SourceScope


class MixedCasePathRegressionTests(unittest.TestCase):
    def test_normal_key_preserves_original_case(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "MixedCase" / "Dir" / "SampleFile.CPP"
            path.parent.mkdir(parents=True)
            path.write_text("void Fn() {}\n", encoding="utf-8")
            key = _normal_key(path)
            self.assertEqual(key, path.resolve().as_posix())
            self.assertNotEqual(key, key.casefold())
            self.assertTrue(Path(key).is_file())

    def test_dependency_graph_with_mixed_case_sources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "GameProject"
            source = root / "Source" / "MixedModule" / "Private" / "MixedActor.cpp"
            header = root / "Source" / "MixedModule" / "Public" / "MixedActor.h"
            source.parent.mkdir(parents=True)
            header.parent.mkdir(parents=True)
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
            graph, parsed, problems = build_project_graph(root)
            self.assertEqual(problems, [])
            edges = {
                (edge.source, edge.target, edge.kind, edge.member) for edge in graph.edges
            }
            self.assertIn(("FOwner", "FBase", "inheritance", ""), edges)
            paths = {item["path"] for item in parsed}
            self.assertTrue(any("MixedModule" in path for path in paths))
            for path in paths:
                self.assertNotEqual(path, path.casefold())
                self.assertTrue((root / path).is_file(), path)

            result = dependency_result(root)
            self.assertEqual(result["source_file_count"], len(parsed))
            call_names = {item["name"] for item in result["call_graph"]["functions"]}
            self.assertIn("FOwner::Run", call_names)
            for function in result["call_graph"]["functions"]:
                relative = function["function_id"].rsplit(":", 1)[0]
                self.assertNotEqual(relative, relative.casefold())
                self.assertTrue((root / relative).is_file(), relative)

    def test_scope_and_cli_with_mixed_case_fixture(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            fixture = create_fixture(Path(directory))
            self.assertTrue(any(part != part.casefold() for part in fixture.source.parts))
            model = load_cpp_unit(
                fixture.source,
                [fixture.source, fixture.header],
                fixture.project.parent,
            )
            for item in model["functions"]:
                self.assertTrue(Path(item["file"]).is_file(), item["file"])
                self.assertEqual(item["file"], _normal_key(item["file"]))
            for key in model["source_texts"]:
                self.assertTrue(Path(key).is_file(), key)
                self.assertNotEqual(key, key.casefold())

            profile = write_json(
                Path(directory) / "scope.json",
                {
                    "version": 1,
                    "id": "mixed",
                    "name": "mixed-case",
                    "description": "case regression",
                    "units": [
                        {
                            "id": "worker",
                            "sources": [
                                fixture.source.relative_to(fixture.project.parent).as_posix(),
                                fixture.header.relative_to(fixture.project.parent).as_posix(),
                            ],
                            "roles": {"AWorker": ["entry"]},
                            "entry_points": ["AWorker::BeginPlay"],
                        }
                    ],
                },
            )
            scope = SourceScope(fixture.project, profile)
            overview = scope.query()
            self.assertGreaterEqual(overview["summary"]["functions"], 1)
            for item in overview["items"]:
                evidence = item.get("evidence")
                if not evidence:
                    continue
                relative = evidence["path"]
                self.assertTrue((fixture.project.parent / relative).is_file(), relative)
                self.assertNotEqual(relative, relative.casefold())

            completed, document = run_cli(
                "sourcetools/ue_analyze_cxx_dependencies.py",
                "--project",
                fixture.project,
            )
            self.assertEqual(completed.returncode, 0)
            blob = str(document)
            self.assertIn("Worker", blob)
            self.assertIn("Source/Sample", blob)
