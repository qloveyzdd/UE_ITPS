"""M2 MCP server tests (design 3.1, 3.7, 5.5, 5.6).

Library-level checks run without the MCP SDK. Protocol checks start
``python -m mcp_server`` over stdio with the SDK client and are skipped when
``mcp`` is not installed, so the core suite still passes without it.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mcp_server.context import ServerConfig  # noqa: E402
from mcp_server.errors import ToolInputError  # noqa: E402
from mcp_server.paths import AllowRoots  # noqa: E402
from mcp_server.tools.config_refs import config_graph_document, run_config_refs  # noqa: E402
from mcp_server.tools.project_overview import run_project_overview  # noqa: E402

LYRA_ROOT = Path(os.environ.get("UE_ITPS_LYRA_ROOT", "/workspace/ue_itps_eval/lyra/Rimor4"))
LYRA = LYRA_ROOT / "LyraStarterGame.uproject"
HAS_MCP = importlib.util.find_spec("mcp") is not None
HAS_JSONSCHEMA = importlib.util.find_spec("jsonschema") is not None


def _config(project: Path | None, roots: list[Path]) -> ServerConfig:
    return ServerConfig(project=project, allow_roots=AllowRoots(roots))


def _minimal_project(directory: Path, *, targets: bool = True, descriptor: str | None = None) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    project = directory / "Mini.uproject"
    project.write_text(
        descriptor
        if descriptor is not None
        else json.dumps({"FileVersion": 3, "EngineAssociation": "5.7", "Modules": [{"Name": "Mini", "Type": "Runtime"}]}),
        encoding="utf-8",
    )
    if targets:
        source = directory / "Source"
        source.mkdir(exist_ok=True)
        (source / "Mini.Target.cs").write_text(
            "using UnrealBuildTool;\npublic class MiniTarget : TargetRules\n{\n"
            "    public MiniTarget(TargetInfo Target) : base(Target)\n    {\n"
            "        Type = TargetType.Game;\n        ExtraModuleNames.Add(\"Mini\");\n    }\n}\n",
            encoding="utf-8",
        )
    return project


class LibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_mcp_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_config_document_matches_cli_bytes(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        import subprocess

        cli = subprocess.run(
            [sys.executable, str(ROOT / "edittools" / "ue_scan_config_graph.py"), "--project", str(LYRA)],
            capture_output=True,
            check=True,
        )
        ours = json.dumps(config_graph_document(LYRA), ensure_ascii=False, indent=2) + "\n"
        self.assertEqual(cli.stdout.decode("utf-8").replace("\r\n", "\n"), ours)

    def test_config_summary_without_filters_and_list_with_filters(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        cfg = _config(LYRA, [LYRA_ROOT])
        summary = run_config_refs(cfg).compact
        self.assertIn("summary", summary)
        self.assertNotIn("declarations", summary)
        for item in summary["primary_asset_types"]:
            self.assertRegex(item["at"], r"\.ini:\d+$")
        listed = run_config_refs(cfg, query="GameDefaultMap").compact
        self.assertEqual(listed["matched"], 1)
        entry = listed["declarations"][0]
        self.assertIn("GameDefaultMap", entry["key"])
        self.assertRegex(entry["at"], r"^Config/.+\.ini:\d+$")
        by_file = run_config_refs(cfg, file="DefaultGame.ini").compact
        self.assertTrue(by_file["declarations"])
        for entry in by_file["declarations"]:
            self.assertTrue(entry["at"].startswith("Config/DefaultGame.ini:"), entry)
        tags = run_config_refs(cfg, reference_kind="gameplay_tag").compact
        self.assertTrue(tags["declarations"])
        for entry in tags["declarations"]:
            self.assertEqual(entry.get("kind"), "gameplay_tag", entry)

    def test_config_paging_collects_every_match(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        cfg = _config(LYRA, [LYRA_ROOT])
        full = run_config_refs(cfg, detail="compact", limit=200, max_bytes=65536).compact
        expected = list(full["declarations"])
        cursor = full["page"].get("next_cursor")
        while cursor:
            page = run_config_refs(cfg, detail="compact", limit=200, max_bytes=65536, cursor=cursor).compact
            expected += page["declarations"]
            cursor = page["page"].get("next_cursor")
        collected: list = []
        cursor = None
        for _ in range(100):
            page = run_config_refs(cfg, detail="compact", limit=7, cursor=cursor).compact
            self.assertLessEqual(len(json.dumps(page, ensure_ascii=False, separators=(",", ":")).encode()), 8192)
            collected += page["declarations"]
            cursor = page["page"].get("next_cursor")
            if not cursor:
                break
        self.assertEqual(collected, expected)
        self.assertEqual(len(collected), 224)

    def test_config_cursor_from_other_filters_is_stale(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        cfg = _config(LYRA, [LYRA_ROOT])
        first = run_config_refs(cfg, detail="compact", limit=5).compact
        cursor = first["page"]["next_cursor"]
        with self.assertRaises(ToolInputError) as caught:
            run_config_refs(cfg, file="DefaultGame.ini", cursor=cursor)
        self.assertEqual(caught.exception.code, "cursor_stale")

    def test_overview_locations_and_engine_state(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        out = run_project_overview(_config(LYRA, [LYRA_ROOT]))
        compact = out.compact
        self.assertEqual(out.exit_code, 0)
        self.assertEqual(compact["engine_association"], "5.7")
        self.assertIn(compact["engine"]["resolution"], {"resolved", "unresolved", "ambiguous"})
        for module in compact["modules"]:
            self.assertTrue((LYRA_ROOT / module["build_rules"]).is_file(), module)
        for target in compact["targets"]:
            self.assertTrue((LYRA_ROOT / target["at"]).is_file(), target)
        for path in compact["build_rules"] + compact["local_plugins"]:
            self.assertTrue((LYRA_ROOT / path).is_file(), path)
        text = json.dumps(compact, ensure_ascii=False)
        self.assertNotIn(str(LYRA_ROOT), text)

    def test_overview_module_detail(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        compact = run_project_overview(_config(LYRA, [LYRA_ROOT]), module="LyraGame").compact
        module = compact["module"]
        self.assertEqual(module["build_rules"], "Source/LyraGame/LyraGame.Build.cs")
        self.assertIn("Engine", module["dependencies"]["public_dependency_modules"])
        self.assertGreater(module["cxx_files"]["headers"], 0)
        with self.assertRaises(ToolInputError) as caught:
            run_project_overview(_config(LYRA, [LYRA_ROOT]), module="NoSuchModule")
        self.assertEqual(caught.exception.code, "module-not-found")

    def test_project_required_and_missing(self) -> None:
        with self.assertRaises(ToolInputError) as caught:
            run_config_refs(_config(None, [self.tmp]))
        self.assertEqual(caught.exception.code, "project-required")
        with self.assertRaises(ToolInputError) as caught:
            run_config_refs(_config(None, [self.tmp]), project=str(self.tmp / "Nope.uproject"))
        self.assertEqual(caught.exception.code, "project-not-found")

    def test_unreadable_descriptor_is_input_failure(self) -> None:
        project = _minimal_project(self.tmp / "bad", descriptor="{not json")
        # ue_scan_config_graph does not read the .uproject contents, so only the
        # overview (which reads the descriptor) reports this as an input failure.
        with self.assertRaises(ToolInputError) as caught:
            run_project_overview(_config(project, [self.tmp]))
        self.assertEqual(caught.exception.kind, "input")
        self.assertEqual(caught.exception.code, "project-unreadable")

    def test_paths_outside_allow_root_are_rejected(self) -> None:
        inside = _minimal_project(self.tmp / "inside")
        outside = _minimal_project(self.tmp / "outside")
        cfg = _config(inside, [inside.parent])
        for runner in (run_config_refs, run_project_overview):
            with self.assertRaises(ToolInputError) as caught:
                runner(cfg, project=str(outside))
            self.assertEqual(caught.exception.code, "path-outside-allow-root")
            with self.assertRaises(ToolInputError) as caught:
                runner(cfg, project="../outside/Mini.uproject")
            self.assertEqual(caught.exception.code, "path-outside-allow-root")
        link = inside.parent / "link.uproject"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            link = None
        if link is not None:
            with self.assertRaises(ToolInputError) as caught:
                run_config_refs(cfg, project=str(link))
            self.assertEqual(caught.exception.code, "path-outside-allow-root")
        with self.assertRaises(ToolInputError) as caught:
            run_config_refs(cfg, file="../outside/Config/DefaultGame.ini")
        self.assertEqual(caught.exception.code, "path-outside-allow-root")
        # No allowed root at all: every path is rejected.
        with self.assertRaises(ToolInputError) as caught:
            run_config_refs(_config(None, []), project=str(inside))
        self.assertEqual(caught.exception.code, "path-outside-allow-root")

    def test_blocking_problem_is_completed_result_with_status_error(self) -> None:
        project = _minimal_project(self.tmp / "notargets", targets=False)
        outcome = run_project_overview(_config(project, [self.tmp]))
        self.assertEqual(outcome.exit_code, 1)
        self.assertEqual(outcome.compact["status"], "error")
        codes = [w["code"] for w in outcome.compact.get("warnings", [])]
        self.assertIn("project-target-not-found", codes)
        self.assertEqual(outcome.compact["project"], "Mini.uproject")

    def test_schemas_are_valid_and_outputs_conform(self) -> None:
        if not HAS_JSONSCHEMA:
            self.skipTest("jsonschema not installed")
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource

        schema_dir = ROOT / "mcp_server" / "schemas"
        schemas = {p.name: json.loads(p.read_text(encoding="utf-8")) for p in schema_dir.glob("*.json")}
        self.assertEqual(
            set(schemas),
            {"common.schema.json", "ue_project_overview.schema.json", "ue_config_refs.schema.json"},
        )
        for schema in schemas.values():
            Draft202012Validator.check_schema(schema)
        registry = Registry().with_resources(
            [(s["$id"], Resource.from_contents(s)) for s in schemas.values()]
        )
        cfg = _config(LYRA, [LYRA_ROOT])
        cases = [
            ("ue_project_overview.schema.json", run_project_overview(cfg).compact),
            ("ue_project_overview.schema.json", run_project_overview(cfg, detail="summary").compact),
            ("ue_project_overview.schema.json", run_project_overview(cfg, module="LyraGame").compact),
            ("ue_project_overview.schema.json", run_project_overview(cfg, limit=5).compact),
            ("ue_config_refs.schema.json", run_config_refs(cfg).compact),
            ("ue_config_refs.schema.json", run_config_refs(cfg, query="GameDefaultMap").compact),
            ("ue_config_refs.schema.json", run_config_refs(cfg, query="zzz_none").compact),
            ("ue_config_refs.schema.json", run_config_refs(cfg, only_references=False, file="DefaultGame.ini").compact),
        ]
        for name, doc in cases:
            errors = list(Draft202012Validator(schemas[name], registry=registry).iter_errors(doc))
            self.assertEqual(errors, [], [e.message for e in errors])


@unittest.skipUnless(HAS_MCP, "mcp SDK not installed (see requirements-mcp.txt)")
class StdioProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_mcp_stdio_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _call(self, server_args: list[str], fn):
        import asyncio

        from mcp import Client
        from mcp.client.stdio import StdioServerParameters

        async def main():
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "mcp_server", *server_args],
                cwd=str(ROOT),
            )
            async with Client(params) as client:
                return await fn(client)

        return asyncio.run(main())

    @staticmethod
    def _payload(result):
        return json.loads(result.content[0].text)

    def test_list_tools_instructions_resource_and_calls(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")

        async def scenario(client):
            tools = await client.list_tools()
            resources = await client.list_resources()
            limits = await client.read_resource("ue-itps://limits/v1")
            overview = await client.call_tool("ue_project_overview", {})
            config = await client.call_tool("ue_config_refs", {})
            query = await client.call_tool("ue_config_refs", {"query": "GameDefaultMap"})
            return client.instructions, tools, resources, limits, overview, config, query

        instructions, tools, resources, limits, overview, config, query = self._call(
            ["--project", str(LYRA)], scenario
        )
        self.assertIn("not compile results", instructions)
        self.assertEqual(
            sorted(t.name for t in tools.tools),
            [
                "ue_config_refs",
                "ue_editor_assets",
                "ue_graph_build",
                "ue_graph_query",
                "ue_message_flow",
                "ue_project_overview",
                "ue_references",
                "ue_symbol",
            ],
        )
        for tool in tools.tools:
            if tool.name == "ue_graph_build":
                self.assertFalse(tool.annotations.read_only_hint)
                self.assertTrue(tool.annotations.idempotent_hint)
            else:
                self.assertTrue(tool.annotations.read_only_hint)
        self.assertIn("ue-itps://limits/v1", [str(r.uri) for r in resources.resources])
        limits_doc = json.loads(limits.contents[0].text)
        self.assertIn("ue_itps.limits/v1#config", limits_doc["limits"])
        for result in (overview, config, query):
            self.assertFalse(result.is_error)
            self.assertIsNone(result.structured_content)
            self.assertLessEqual(len(result.content[0].text.encode("utf-8")), 8192)
        self.assertEqual(self._payload(overview)["tool"], "ue_project_overview")
        self.assertIn("summary", self._payload(config))
        self.assertEqual(self._payload(query)["declarations"][0]["at"], "Config/DefaultEngine.ini:68")

    def test_error_mapping(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        other = Path(tempfile.mkdtemp(prefix="ue_itps_mcp_other_"))
        self.addCleanup(shutil.rmtree, other, True)
        outside = _minimal_project(other / "outside")
        broken = _minimal_project(self.tmp / "broken", descriptor="{not json")
        blocked = _minimal_project(self.tmp / "blocked", targets=False)

        async def scenario(client):
            return {
                "schema": await client.call_tool("ue_project_overview", {"detail": "bogus"}),
                "limit": await client.call_tool("ue_config_refs", {"limit": 0}),
                "missing": await client.call_tool("ue_config_refs", {"project": str(LYRA_ROOT / "Nope.uproject")}),
                "broken": await client.call_tool("ue_project_overview", {"project": str(broken)}),
                "outside": await client.call_tool("ue_project_overview", {"project": str(outside)}),
                "cursor": await client.call_tool("ue_config_refs", {"query": "a", "cursor": "!!notbase64"}),
            }

        results = self._call(
            ["--project", str(LYRA), "--allow-root", str(LYRA_ROOT), "--allow-root", str(self.tmp)],
            scenario,
        )
        # Parameter errors against the tool schema are reported by the SDK.
        self.assertTrue(results["schema"].is_error)
        self.assertTrue(results["limit"].is_error)
        for key in ("missing", "broken", "outside", "cursor"):
            result = results[key]
            self.assertTrue(result.is_error, key)
            payload = self._payload(result)
            self.assertIn(payload["error"]["kind"], {"argument", "input"}, key)
        self.assertEqual(self._payload(results["missing"])["error"]["code"], "project-not-found")
        self.assertEqual(self._payload(results["outside"])["error"]["code"], "path-outside-allow-root")

        async def blocked_call(client):
            return await client.call_tool("ue_project_overview", {})

        result = self._call(["--project", str(blocked)], blocked_call)
        self.assertFalse(result.is_error)
        self.assertEqual(self._payload(result)["status"], "error")

    def test_cli_format_returns_source_document(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")

        async def scenario(client):
            return await client.call_tool("ue_config_refs", {"format": "cli"})

        result = self._call(["--project", str(LYRA)], scenario)
        doc = self._payload(result)
        self.assertEqual(doc["schema_version"], "ue_scan_config_graph")
        self.assertEqual(doc["declaration_count"], 1976)


if __name__ == "__main__":
    unittest.main()
