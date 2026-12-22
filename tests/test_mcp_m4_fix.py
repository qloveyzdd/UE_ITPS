"""Fixes after M4: CLI Editor runtime unchanged, per-asset fallback unavailable marks."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compact import project as project_document  # noqa: E402

PRE_M4 = "0257492"
CLI_RUNTIME_FILES = (
    "edittools/ue_editor_tools/runtime/__init__.py",
    "edittools/ue_editor_tools/runtime/dispatch.py",
    "edittools/ue_editor_tools/runtime/state.py",
    "edittools/ue_editor_tools/runtime/blueprints.py",
    "edittools/ue_editor_tools/runtime/blueprint_structure.py",
    "edittools/ue_editor_tools/runtime/gameplay_messages.py",
    "edittools/ue_editor_tools/runtime/gameplay_tags.py",
    "edittools/ue_editor_tools/runtime/levels.py",
    "edittools/ue_editor_tools/runtime/helpers.py",
)


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=False
    )


# Runs inside a fresh interpreter with a mocked unreal module.
_CHILD = textwrap.dedent(
    r'''
    import json, sys, types
    root, toolset, dispatcher, scenario = sys.argv[1:5]
    sys.path.insert(0, root + "/edittools")

    class Obj:
        def __init__(self, name, path, props=None, cls="K2Node_CallFunction"):
            self._name = name; self._path = path; self._props = props or {}; self._cls = cls
        def get_name(self): return self._name
        def get_path_name(self): return self._path
        def get_class(self): return Obj(self._cls, "/Script/BlueprintGraph." + self._cls)
        def get_node_title(self): return self._name
        def get_editor_property(self, n):
            if n in self._props: return self._props[n]
            raise Exception("no prop " + n)
        def generated_class(self): return None
        def list_all_pins(self): return []
        def get_node_pos(self): return types.SimpleNamespace(x=0, y=0)

    node_props = {} if scenario == "fail" else {"nodes": []}
    bp_none_props = {} if scenario == "fail" else {"ubergraph_pages": []}
    n1 = Obj("Print", "/Game/BP_A.BP_A:EventGraph.K2Node_1")
    g_a = Obj("EventGraph", "/Game/BP_A.BP_A:EventGraph", {"nodes": [n1]}, cls="EdGraph")
    g_bad = Obj("EventGraph", "/Game/BP_Bad.BP_Bad:EventGraph", node_props, cls="EdGraph")
    assets = {
        "/Game/BP_A": Obj("BP_A", "/Game/BP_A.BP_A", {"ubergraph_pages": [g_a]}, cls="Blueprint"),
        "/Game/BP_Bad": Obj("BP_Bad", "/Game/BP_Bad.BP_Bad", {"ubergraph_pages": [g_bad]}, cls="Blueprint"),
        "/Game/BP_None": Obj("BP_None", "/Game/BP_None.BP_None", bp_none_props, cls="Blueprint"),
    }
    u = types.ModuleType("unreal")
    u.Blueprint = Obj
    u.load_asset = lambda p: assets.get(p)
    u.SystemLibrary = types.SimpleNamespace(get_engine_version=lambda: "5.6.1-test")
    u.Paths = types.SimpleNamespace(convert_relative_path_to_full=lambda p: "/proj/", project_dir=lambda: "/proj/")
    u.EditorLoadingAndSavingUtils = types.SimpleNamespace()
    u.AssetRegistryHelpers = object
    u.GameplayTagsToolset = object
    class TR:
        @staticmethod
        def is_toolset_registered(n): return True
        @staticmethod
        def execute_tool(ts, name, args):
            return types.SimpleNamespace(Value=json.dumps({"returnValue": ["A.B"]}))
    u.ToolsetRegistry = TR
    sys.modules["unreal"] = u
    if toolset == "1":
        et = types.ModuleType("editor_toolset"); et.__path__ = []
        ts = types.ModuleType("editor_toolset.toolsets"); ts.__path__ = []
        bpmod = types.ModuleType("editor_toolset.toolsets.blueprint")
        class BlueprintTools:
            @staticmethod
            def list_graphs(b): return list(b.get_editor_property("ubergraph_pages"))
            @staticmethod
            def find_nodes(g, title=""): return list(g.get_editor_property("nodes"))
        bpmod.BlueprintTools = BlueprintTools
        bpmod._get_node_type_id = lambda n: "TOOLSET_TYPE"
        sys.modules["editor_toolset"] = et
        sys.modules["editor_toolset.toolsets"] = ts
        sys.modules["editor_toolset.toolsets.blueprint"] = bpmod

    import importlib
    out = {}
    calls = [
        ("editor_state", {}),
        ("inspect_blueprint", {"asset_path": "/Game/BP_A"}),
        ("inspect_blueprint", {"asset_path": "/Game/BP_Bad"}),
        ("inspect_blueprint", {"asset_path": "/Game/BP_None"}),
        ("scan_blueprint_batch", {"asset_paths": ["/Game/BP_A", "/Game/BP_Bad", "/Game/BP_None"]}),
        ("scan_blueprint_structure_batch", {"asset_paths": ["/Game/BP_A", "/Game/BP_Bad", "/Game/BP_None"]}),
        ("list_gameplay_tags", {}),
    ]
    for index, (op, args) in enumerate(calls):
        try:
            value = importlib.import_module(dispatcher).invoke(op, args)
        except Exception as exc:
            value = {"EXC": type(exc).__name__ + ": " + str(exc)}
        out[str(index) + ":" + op + ":" + str(args.get("asset_path", ""))] = value
    out["_stub_left"] = sorted(m for m in sys.modules if m.startswith("editor_toolset"))
    print(json.dumps(out, sort_keys=True, default=str))
    '''
)


def _run_child(root: Path, *, toolset: bool, dispatcher: str, scenario: str = "nodes") -> dict[str, Any]:
    proc = subprocess.run(
        [sys.executable, "-c", _CHILD, str(root), "1" if toolset else "0", dispatcher, scenario],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise AssertionError(proc.stderr)
    return json.loads(proc.stdout)


class CliRuntimeUnchangedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if _git("rev-parse", "--verify", PRE_M4).returncode != 0:
            raise unittest.SkipTest("pre-M4 commit not available")
        cls.tmp = tempfile.TemporaryDirectory(prefix="ue_itps_pre_m4_")
        archive = subprocess.run(
            ["git", "archive", PRE_M4, "edittools"], cwd=ROOT, capture_output=True, check=True
        ).stdout
        subprocess.run(["tar", "-x", "-C", cls.tmp.name], input=archive, check=True)
        cls.base = Path(cls.tmp.name)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmp.cleanup()

    def test_cli_runtime_sources_match_pre_m4(self) -> None:
        for rel in CLI_RUNTIME_FILES:
            with self.subTest(rel):
                self.assertEqual((ROOT / rel).read_bytes(), (self.base / rel).read_bytes())
        self.assertFalse((ROOT / "edittools/ue_editor_tools/runtime/blueprint_access.py").exists())

    def test_cli_dispatch_output_matches_pre_m4_with_blueprint_tools(self) -> None:
        before = _run_child(self.base, toolset=True, dispatcher="ue_editor_tools.runtime.dispatch")
        after = _run_child(ROOT, toolset=True, dispatcher="ue_editor_tools.runtime.dispatch")
        self.assertEqual(before, after)
        self.assertEqual(
            sorted(before["0:editor_state:"]["capabilities"]),
            ["blueprint_graph_editor", "gameplay_tags_toolset", "toolset_registry"],
        )
        self.assertNotIn("EXC", before["1:inspect_blueprint:/Game/BP_A"])

    def test_cli_dispatch_without_editor_toolset_fails_as_before(self) -> None:
        before = _run_child(self.base, toolset=False, dispatcher="ue_editor_tools.runtime.dispatch")
        after = _run_child(ROOT, toolset=False, dispatcher="ue_editor_tools.runtime.dispatch")
        self.assertEqual(before, after)
        self.assertIn("editor_toolset", before["0:editor_state:"]["EXC"])

    def test_cli_remote_command_still_uses_cli_dispatch(self) -> None:
        text = (ROOT / "edittools/ue_editor_tools/remote_client.py").read_text(encoding="utf-8")
        self.assertIn('"ue_editor_tools.runtime.dispatch", operation, arguments', text)


class McpRuntimeFallbackTests(unittest.TestCase):
    def test_mcp_with_blueprint_tools_matches_cli_facts(self) -> None:
        cli = _run_child(ROOT, toolset=True, dispatcher="ue_editor_tools.runtime.dispatch")
        mcp = _run_child(ROOT, toolset=True, dispatcher="ue_editor_tools.runtime.mcp_dispatch")
        for key, value in cli.items():
            if key.startswith("0:editor_state") or key == "_stub_left" or key.startswith("6:"):
                continue
            got = dict(mcp[key])
            got.pop("blueprint_access", None)
            self.assertEqual(value, got, key)
        caps = mcp["0:editor_state:"]["capabilities"]
        self.assertTrue(caps["blueprint_tools"])
        self.assertEqual(caps["details"]["blueprint_access"], "toolset")

    def test_mcp_without_blueprint_tools_probes_fallback(self) -> None:
        mcp = _run_child(ROOT, toolset=False, dispatcher="ue_editor_tools.runtime.mcp_dispatch")
        state = mcp["0:editor_state:"]
        self.assertFalse(state["capabilities"]["blueprint_tools"])
        self.assertEqual(state["capabilities"]["details"]["blueprint_access"], "fallback")

    def test_fallback_read_failure_is_recorded_per_asset_and_graph(self) -> None:
        mcp = _run_child(ROOT, toolset=False, dispatcher="ue_editor_tools.runtime.mcp_dispatch", scenario="fail")
        none = mcp["3:inspect_blueprint:/Game/BP_None"]
        self.assertEqual(none["graphs"], [])
        records = none["_mcp_unavailable"]
        self.assertEqual([r["field"] for r in records], ["graphs"])
        self.assertEqual(records[0]["asset"], "/Game/BP_None.BP_None")
        self.assertEqual(records[0]["engine_version"], "5.6.1-test")
        self.assertTrue(records[0]["reason"])
        bad = mcp["2:inspect_blueprint:/Game/BP_Bad"]
        self.assertEqual([r["field"] for r in bad["_mcp_unavailable"]], ["nodes"])
        self.assertEqual(bad["_mcp_unavailable"][0]["graph"], "/Game/BP_Bad.BP_Bad:EventGraph")
        batch = mcp["5:scan_blueprint_structure_batch:"]
        self.assertEqual(
            sorted(r["field"] for r in batch["_mcp_unavailable"]), ["graphs", "nodes"]
        )
        self.assertEqual(mcp["_stub_left"], [])

    def test_fallback_successful_empty_reads_stay_empty(self) -> None:
        mcp = _run_child(ROOT, toolset=False, dispatcher="ue_editor_tools.runtime.mcp_dispatch", scenario="empty")
        none = mcp["3:inspect_blueprint:/Game/BP_None"]
        self.assertEqual(none["graphs"], [])
        self.assertNotIn("_mcp_unavailable", none)
        bad = mcp["2:inspect_blueprint:/Game/BP_Bad"]
        self.assertEqual(bad["graphs"][0]["nodes"], [])
        self.assertNotIn("_mcp_unavailable", bad)
        self.assertNotIn("_mcp_unavailable", mcp["5:scan_blueprint_structure_batch:"])

    def test_mcp_tags_accept_value_field_naming(self) -> None:
        mcp = _run_child(ROOT, toolset=True, dispatcher="ue_editor_tools.runtime.mcp_dispatch")
        self.assertEqual(mcp["6:list_gameplay_tags:"]["tags"], ["A.B"])
        cli = _run_child(ROOT, toolset=True, dispatcher="ue_editor_tools.runtime.dispatch")
        self.assertIn("EXC", cli["6:list_gameplay_tags:"])


class _RuntimeSession:
    """Editor session double whose calls run the real MCP runtime dispatch in-process."""

    def __init__(self) -> None:
        self.node = {"node_id": "n1", "project_root": "/tmp/demo", "project_name": "demo"}
        self._remote = None

    def __enter__(self) -> "_RuntimeSession":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def invoke(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        raise AssertionError("MCP sessions must use the MCP dispatch")

    def _invoke_with_dispatch(self, module: str, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        import importlib

        assert module == "ue_editor_tools.runtime.mcp_dispatch"
        for name in list(sys.modules):
            if name.startswith("ue_editor_tools.runtime"):
                sys.modules.pop(name, None)
        dispatch = importlib.import_module(module)
        return json.loads(json.dumps(dispatch.invoke(operation, arguments or {}), default=str))


def _install_fake_editor(scenario: str) -> None:
    for name in list(sys.modules):
        if name == "unreal" or name.startswith("editor_toolset"):
            sys.modules.pop(name, None)
    namespace: dict[str, Any] = {}
    source = _CHILD.split("import importlib")[0]
    saved = sys.argv
    try:
        sys.argv = [saved[0], str(ROOT), "0", "", scenario]
        exec(compile(source, "<fake-editor>", "exec"), namespace)
    finally:
        sys.argv = saved


class McpDocumentUnavailableTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m4_fix_"))
        self.project = self.tmp / "demo.uproject"
        self.project.write_text("{}", encoding="utf-8")
        self.saved_modules = {
            name: module
            for name, module in sys.modules.items()
            if name == "unreal" or name.startswith("editor_toolset") or name.startswith("ue_editor_tools.runtime")
        }

    def tearDown(self) -> None:
        import shutil

        shutil.rmtree(self.tmp, True)
        for name in list(sys.modules):
            if name == "unreal" or name.startswith("editor_toolset") or name.startswith("ue_editor_tools.runtime"):
                sys.modules.pop(name, None)
        sys.modules.update(self.saved_modules)

    def _kind(self, kind: str, **kwargs: Any) -> dict[str, Any]:
        from mcp_server.editor_access import run_editor_kind

        with mock.patch("mcp_server.editor_access.resolve_node_id", return_value="n1"):
            return run_editor_kind(
                project_file=self.project,
                kind=kind,
                node_id="n1",
                session_factory=lambda node_id: _RuntimeSession(),
                **kwargs,
            )

    def test_blueprint_kinds_mark_unreadable_assets_and_graphs(self) -> None:
        _install_fake_editor("fail")
        doc = self._kind("blueprint", asset="/Game/BP_None")
        self.assertEqual(doc["graphs"], [])
        self.assertEqual(doc["unavailable"]["graphs"]["status"], "unavailable")
        self.assertEqual(doc["unavailable"]["graphs"]["engine_version"], "5.6.1-test")
        compact = project_document(doc, max_bytes=8192)
        self.assertEqual(compact["unavailable"]["blueprint_fields"][0]["field"], "graphs")

        doc = self._kind("blueprint", asset="/Game/BP_Bad")
        self.assertEqual(doc["graphs"][0]["unavailable"]["nodes"]["status"], "unavailable")

        doc = self._kind("blueprint_structure", asset=["/Game/BP_Bad", "/Game/BP_None"])
        rows = {bp["asset"]: bp for bp in doc["blueprints"]}
        self.assertEqual(rows["/Game/BP_None"]["unavailable"]["graphs"]["status"], "unavailable")
        self.assertNotIn("unavailable", rows["/Game/BP_Bad"])
        self.assertEqual(rows["/Game/BP_Bad"]["graphs"][0]["unavailable"]["nodes"]["status"], "unavailable")

        doc = self._kind("blueprint_references", target="Print", asset=["/Game/BP_None"])
        self.assertEqual(doc["unavailable"]["blueprint_fields"][0]["asset"], "/Game/BP_None.BP_None")

    def test_blueprint_kinds_keep_genuine_empty_lists(self) -> None:
        _install_fake_editor("empty")
        doc = self._kind("blueprint", asset="/Game/BP_None")
        self.assertEqual(doc["graphs"], [])
        self.assertNotIn("graphs", doc.get("unavailable") or {})
        self.assertNotIn("blueprint_fields", doc.get("unavailable") or {})
        doc = self._kind("blueprint_structure", asset=["/Game/BP_Bad", "/Game/BP_None"])
        for bp in doc["blueprints"]:
            self.assertNotIn("unavailable", bp)
            for graph in bp["graphs"]:
                self.assertNotIn("unavailable", graph)

    def test_message_scan_marks_unreadable_blueprints(self) -> None:
        from mcp_server.editor_access import run_editor_message_scan

        _install_fake_editor("fail")
        with mock.patch("mcp_server.editor_access.resolve_node_id", return_value="n1"):
            doc = run_editor_message_scan(
                project_file=self.project,
                node_id="n1",
                assets=["/Game/BP_Bad", "/Game/BP_None"],
                session_factory=lambda node_id: _RuntimeSession(),
            )
        fields = doc["unavailable"]["blueprint_fields"]
        self.assertEqual(sorted(item["field"] for item in fields), ["graphs", "nodes"])

        _install_fake_editor("empty")
        with mock.patch("mcp_server.editor_access.resolve_node_id", return_value="n1"):
            doc = run_editor_message_scan(
                project_file=self.project,
                node_id="n1",
                assets=["/Game/BP_Bad", "/Game/BP_None"],
                session_factory=lambda node_id: _RuntimeSession(),
            )
        self.assertNotIn("unavailable", doc)


if __name__ == "__main__":
    unittest.main()

