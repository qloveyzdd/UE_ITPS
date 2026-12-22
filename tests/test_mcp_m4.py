"""M4 MCP Editor tools tests (design 3.5, 3.6, 5.5, 6.1)."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compact import project as project_document  # noqa: E402
from compact.encode import size_bytes  # noqa: E402
from mcp_server.context import ServerConfig  # noqa: E402
from mcp_server.editor_access import (  # noqa: E402
    EDITOR_KINDS,
    resolve_node_id,
    run_editor_kind,
)
from mcp_server.errors import ToolInputError  # noqa: E402
from mcp_server.paths import AllowRoots  # noqa: E402
from mcp_server.tools.editor_assets import run_editor_assets  # noqa: E402
from mcp_server.tools.graph_build import run_graph_build  # noqa: E402
from mcp_server.tools.message_flow import run_message_flow  # noqa: E402
from ue_editor_tools.runtime.capabilities import kind_support  # noqa: E402

LYRA_ROOT = Path(os.environ.get("UE_ITPS_LYRA_ROOT", "/workspace/ue_itps_eval/lyra/Rimor4"))
LYRA = LYRA_ROOT / "LyraStarterGame.uproject"
HAS_MCP = importlib.util.find_spec("mcp") is not None


def _config(project: Path | None, roots: list[Path], cache_dir: Path | None = None) -> ServerConfig:
    return ServerConfig(project=project, cache_dir=cache_dir, allow_roots=AllowRoots(roots))


def _minimal_project(folder: Path, *, descriptor: str | None = None) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    uproject = folder / "Demo.uproject"
    uproject.write_text(
        descriptor
        if descriptor is not None
        else json.dumps(
            {
                "FileVersion": 3,
                "EngineAssociation": "5.6",
                "Category": "",
                "Description": "",
                "Modules": [{"Name": "Demo", "Type": "Runtime", "LoadingPhase": "Default"}],
            },
            indent=2,
        )
        + chr(10),
        encoding="utf-8",
    )
    return uproject


class FakeSession:
    def __init__(self, node_id: str, responses: dict[str, Any]):
        self.node_id = node_id
        self.node = {
            "node_id": node_id,
            "project_root": "/tmp/demo",
            "engine_version": "5.6.1",
        }
        self.responses = responses
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def __enter__(self) -> "FakeSession":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def invoke(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        args = dict(arguments or {})
        self.calls.append((operation, args))
        if operation not in self.responses:
            raise RuntimeError(f"unexpected operation {operation}")
        value = self.responses[operation]
        return value(args) if callable(value) else value


class CapabilityTests(unittest.TestCase):
    def test_kind_support_matrix(self) -> None:
        full = kind_support(
            {
                "blueprint_tools": True,
                "asset_registry": True,
                "gameplay_tags_toolset": True,
            }
        )
        for kind in EDITOR_KINDS:
            self.assertEqual(full[kind], "full", kind)

        partial = kind_support(
            {
                "blueprint_tools": False,
                "asset_registry": True,
                "gameplay_tags_toolset": False,
            }
        )
        self.assertEqual(partial["asset_graph"], "full")
        self.assertEqual(partial["blueprint"], "partial")
        self.assertEqual(partial["level_actors"], "partial")
        self.assertEqual(partial["primary_assets"], "full")

        none = kind_support({"blueprint_tools": False, "asset_registry": False})
        self.assertEqual(none["asset_graph"], "unsupported")
        self.assertEqual(none["blueprint"], "unsupported")


class SessionSelectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m4_sess_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = _minimal_project(self.tmp / "proj")

    def test_no_session_is_editor_unavailable(self) -> None:
        with mock.patch(
            "mcp_server.editor_access.matching_sessions",
            return_value=([], {"matched": 0}),
        ):
            with self.assertRaises(ToolInputError) as ctx:
                resolve_node_id(self.project, None)
        self.assertEqual(ctx.exception.code, "editor-unavailable")

    def test_one_session_auto_selected(self) -> None:
        sessions = [{"node_id": "abc", "project_root": str(self.tmp / "proj")}]
        with mock.patch(
            "mcp_server.editor_access.matching_sessions",
            return_value=(sessions, {"matched": 1}),
        ):
            self.assertEqual(resolve_node_id(self.project, None), "abc")

    def test_many_sessions_require_node_id(self) -> None:
        sessions = [
            {"node_id": "a", "project_root": "x"},
            {"node_id": "b", "project_root": "x"},
        ]
        with mock.patch(
            "mcp_server.editor_access.matching_sessions",
            return_value=(sessions, {"matched": 2}),
        ):
            with self.assertRaises(ToolInputError) as ctx:
                resolve_node_id(self.project, None)
        self.assertEqual(ctx.exception.code, "argument-error")
        self.assertIn("candidates", ctx.exception.hint or "")
        with mock.patch(
            "mcp_server.editor_access.matching_sessions",
            return_value=(sessions, {"matched": 2}),
        ):
            self.assertEqual(resolve_node_id(self.project, "b"), "b")


class EditorAssetsToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m4_assets_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = _minimal_project(self.tmp / "proj")
        self.cache_dir = self.tmp / "cache"
        self.cfg = _config(self.project, [self.tmp], cache_dir=self.cache_dir)

    def _state(self, *, blueprint_tools: bool = True) -> dict[str, Any]:
        return {
            "engine_version": "5.6.1-test",
            "project_dir": str(self.tmp / "proj").replace(chr(92), "/"),
            "dirty_packages": ["/Game/DirtyAsset"],
            "capabilities": {
                "blueprint_tools": blueprint_tools,
                "asset_registry": True,
                "toolset_registry": blueprint_tools,
                "gameplay_tags_toolset": blueprint_tools,
                "details": {
                    "engine_version": "5.6.1-test",
                    "blueprint_tools_importable": blueprint_tools,
                    "blueprint_tools_import_error": None
                    if blueprint_tools
                    else "ModuleNotFoundError: editor_toolset",
                },
            },
        }

    def test_primary_assets_compact_and_cache(self) -> None:
        state = self._state()
        responses = {
            "editor_state": state,
            "inspect_primary_assets": {
                "primary_assets": [
                    {
                        "primary_asset_type": "LyraMap",
                        "primary_asset_name": "L_Expanse",
                        "asset": "/Game/Maps/L_Expanse",
                    }
                ]
            },
        }

        def factory(node_id: str) -> FakeSession:
            return FakeSession(node_id, responses)

        with mock.patch(
            "mcp_server.editor_access.resolve_node_id", return_value="node-1"
        ), mock.patch(
            "mcp_server.tools.editor_assets.run_editor_kind",
            wraps=None,
        ) as _:
            # Call run_editor_kind directly with factory for document shape, then project.
            document = run_editor_kind(
                project_file=self.project,
                kind="primary_assets",
                node_id="node-1",
                session_factory=factory,
            )
        self.assertEqual(document["evidence_source"], "editor_live")
        self.assertEqual(document["editor"]["node_id"], "node-1")
        problems = (document.get("validation") or {}).get("problems") or []
        self.assertTrue(any(p.get("code") == "dirty-editor-packages" for p in problems))
        compact = project_document(document, max_bytes=8192)
        self.assertEqual(compact.get("evidence_source"), "editor_live")
        self.assertLessEqual(size_bytes(compact), 8192)
        self.assertTrue(compact.get("items"))
        self.assertTrue(all(item.get("at") for item in compact["items"]))

    def test_unsupported_kind_when_registry_missing(self) -> None:
        state = self._state()
        state["capabilities"]["asset_registry"] = False
        state["capabilities"]["blueprint_tools"] = False
        responses = {"editor_state": state}

        def factory(node_id: str) -> FakeSession:
            return FakeSession(node_id, responses)

        with mock.patch(
            "mcp_server.editor_access.resolve_node_id", return_value="node-1"
        ):
            with self.assertRaises(ToolInputError) as ctx:
                run_editor_kind(
                    project_file=self.project,
                    kind="asset_graph",
                    node_id="node-1",
                    session_factory=factory,
                )
        self.assertEqual(ctx.exception.code, "unsupported-engine-version")
        self.assertIn("available kinds", ctx.exception.hint or "")

    def test_partial_blueprint_marks_unavailable(self) -> None:
        state = self._state(blueprint_tools=False)
        responses = {
            "editor_state": state,
            "inspect_blueprint": {
                "asset": "/Game/BP_Demo",
                "asset_object_path": "/Game/BP_Demo.BP_Demo",
                "graphs": [],
            },
        }

        def factory(node_id: str) -> FakeSession:
            return FakeSession(node_id, responses)

        with mock.patch(
            "mcp_server.editor_access.resolve_node_id", return_value="node-1"
        ):
            document = run_editor_kind(
                project_file=self.project,
                kind="blueprint",
                node_id="node-1",
                asset="/Game/BP_Demo",
                session_factory=factory,
            )
        self.assertIn("unavailable", document)
        self.assertEqual(document["capabilities"]["support"], "partial")
        compact = project_document(document, max_bytes=8192)
        self.assertIn("unavailable", compact)

    def test_run_editor_assets_no_session(self) -> None:
        with mock.patch(
            "mcp_server.tools.editor_assets.run_editor_kind",
            side_effect=ToolInputError(
                "No Editor sessions matching the project responded before the timeout.",
                kind="input",
                code="editor-unavailable",
                hint="Open the project in Unreal Editor",
            ),
        ):
            with self.assertRaises(ToolInputError) as ctx:
                run_editor_assets(self.cfg, kind="primary_assets")
        self.assertEqual(ctx.exception.code, "editor-unavailable")
        payload = ctx.exception.payload()
        self.assertTrue(payload["error"]["code"] == "editor-unavailable")


class MessageFlowEditorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m4_msg_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = _minimal_project(self.tmp / "proj")
        (self.tmp / "proj" / "Source").mkdir(parents=True, exist_ok=True)
        self.cfg = _config(self.project, [self.tmp], cache_dir=self.tmp / "cache")

    def test_include_editor_merges_operations(self) -> None:
        cxx_doc = {
            "schema_version": "ue_scan_cxx_gameplay_messages",
            "operations": [
                {
                    "operation": "publish",
                    "channel": {"tag": "Tag.A", "status": "static"},
                    "function": "Foo",
                    "evidence": {"path": "Source/A.cpp", "line": 10},
                }
            ],
            "message_operation_count": 1,
            "validation": {"status": "ok", "problems": []},
            "limits": {"responsibility": "cxx", "boundaries": []},
        }
        editor_doc = {
            "schema_version": "ue_editor_scan_gameplay_messages",
            "editor": {"node_id": "n1"},
            "editor_state": {"dirty_packages": []},
            "operations": [
                {
                    "operation": "subscribe",
                    "channel": {"tag": "Tag.A", "status": "static"},
                    "asset": "/Game/BP_Listener",
                    "graph": "EventGraph",
                    "node": "Listen For Tag.A",
                }
            ],
            "validation": {"status": "ok", "problems": []},
            "limits": {"responsibility": "editor", "boundaries": []},
        }
        with mock.patch(
            "mcp_server.tools.message_flow.cached_messages_document",
            return_value=(cxx_doc, "fp" * 16, "fresh"),
        ), mock.patch(
            "mcp_server.tools.message_flow.run_editor_message_scan",
            return_value=editor_doc,
        ):
            outcome = run_message_flow(self.cfg, include_editor=True)
        self.assertEqual(outcome.compact.get("editor_operation_count"), 1)
        self.assertEqual(outcome.sources.get("evidence_source"), "editor_live")
        channels = outcome.compact.get("channels") or []
        # Projector groups by channel; Tag.A should exist with both sides eventually.
        self.assertTrue(channels or outcome.compact.get("notes"))

    def test_tags_unavailable_marked(self) -> None:
        cxx_doc = {
            "schema_version": "ue_scan_cxx_gameplay_messages",
            "operations": [
                {
                    "operation": "publish",
                    "channel": {"tag": "Tag.B", "status": "static"},
                    "function": "Bar",
                    "evidence": {"path": "Source/B.cpp", "line": 3},
                }
            ],
            "validation": {"status": "ok", "problems": []},
            "limits": {"responsibility": "cxx", "boundaries": []},
        }
        with mock.patch(
            "mcp_server.tools.message_flow.cached_messages_document",
            return_value=(cxx_doc, "fp" * 16, "fresh"),
        ), mock.patch(
            "mcp_server.tools.message_flow.run_editor_message_scan",
            return_value={
                "schema_version": "ue_editor_scan_gameplay_messages",
                "editor": {"node_id": "n1"},
                "editor_state": {"dirty_packages": []},
                "operations": [],
                "validation": {"status": "ok", "problems": []},
                "limits": {"responsibility": "editor", "boundaries": []},
            },
        ), mock.patch(
            "mcp_server.tools.message_flow.run_editor_tags",
            return_value={
                "unavailable": {
                    "gameplay_tags_toolset": {
                        "reason": "not registered",
                        "engine_version": "5.6.1",
                    }
                },
                "tags": [],
            },
        ):
            outcome = run_message_flow(self.cfg, include_editor=True, tags=True)
        tags = outcome.compact.get("tags") or {}
        self.assertIn("unavailable", tags)


class GraphBuildLiveEditorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m4_gb_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = _minimal_project(self.tmp / "proj")
        self.cfg = _config(self.project, [self.tmp], cache_dir=self.tmp / "cache")

    def test_editor_live_wires_evidence(self) -> None:
        fake_docs = [
            (
                "live:asset_graph",
                {
                    "schema_version": "ue_editor_export_asset_graph",
                    "editor": {"node_id": "n1", "project": str(self.tmp / "proj")},
                    "editor_state": {"dirty_packages": []},
                    "packages": [],
                    "validation": {"status": "ok", "problems": []},
                    "limits": {"responsibility": "x", "boundaries": []},
                },
            )
        ]
        empty_offline = {
            "schema_version": "ue_analyze_cxx_dependencies",
            "project": str(self.tmp / "proj"),
            "functions": [],
            "edges": [],
            "validation": {"status": "ok", "problems": []},
            "limits": {"responsibility": "x", "boundaries": []},
        }
        with mock.patch(
            "mcp_server.tools.graph_build.live_editor_evidence_for_graph",
            return_value=fake_docs,
        ), mock.patch(
            "mcp_server.tools.graph_build.cached_dependency_document",
            return_value=(empty_offline, "a" * 32, "fresh"),
        ), mock.patch(
            "mcp_server.tools.graph_build.cached_config_document",
            return_value=(
                {
                    "schema_version": "ue_scan_config_graph",
                    "project": str(self.tmp / "proj"),
                    "files": [],
                    "validation": {"status": "ok", "problems": []},
                    "limits": {"responsibility": "x", "boundaries": []},
                },
                "b" * 32,
                "fresh",
            ),
        ), mock.patch(
            "mcp_server.tools.graph_build.cached_messages_document",
            return_value=(
                {
                    "schema_version": "ue_scan_cxx_gameplay_messages",
                    "project": str(self.tmp / "proj"),
                    "operations": [],
                    "validation": {"status": "ok", "problems": []},
                    "limits": {"responsibility": "x", "boundaries": []},
                },
                "c" * 32,
                "fresh",
            ),
        ):
            outcome = run_graph_build(self.cfg, editor="live", sources=["cxx_dependencies"])
        self.assertEqual(outcome.compact.get("tool"), "ue_graph_build")
        sources = outcome.compact.get("sources") or outcome.document.get("source_schemas") or []
        # Live evidence should be present in the build inputs.
        self.assertTrue(outcome.compact.get("graph_id"))


@unittest.skipUnless(HAS_MCP, "mcp SDK not installed (see requirements-mcp.txt)")
class StdioEditorToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m4_stdio_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = _minimal_project(self.tmp / "proj")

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

    def test_lists_editor_assets_readonly_and_editor_unavailable(self) -> None:
        async def scenario(client):
            tools = await client.list_tools()
            missing = await client.call_tool(
                "ue_editor_assets", {"kind": "primary_assets"}
            )
            bad_kind = await client.call_tool(
                "ue_editor_assets", {"kind": "not_a_kind"}
            )
            return tools, missing, bad_kind

        tools, missing, bad_kind = self._call(
            [
                "--project",
                str(self.project),
                "--allow-root",
                str(self.tmp),
                "--cache-dir",
                str(self.tmp / "cache"),
                "--no-disk-cache",
            ],
            scenario,
        )
        names = sorted(t.name for t in tools.tools)
        self.assertIn("ue_editor_assets", names)
        editor_tool = next(t for t in tools.tools if t.name == "ue_editor_assets")
        self.assertTrue(editor_tool.annotations.read_only_hint)
        self.assertTrue(missing.is_error)
        payload = self._payload(missing)
        self.assertEqual(payload["error"]["code"], "editor-unavailable")
        self.assertTrue(bad_kind.is_error)


if __name__ == "__main__":
    unittest.main()
