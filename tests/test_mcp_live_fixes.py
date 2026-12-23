"""Regressions for the 8 problems found on the live UE 5.8.4 Lyra Editor."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from compact import project as project_document  # noqa: E402
from compact.encode import dumps, size_bytes  # noqa: E402
from mcp_server.cache import AnalysisCache, _safe_file_stem  # noqa: E402
from mcp_server.context import ServerConfig  # noqa: E402
from mcp_server.editor_access import cli_editor_document, run_editor_kind  # noqa: E402
from mcp_server.errors import ToolInputError  # noqa: E402
from mcp_server.paths import AllowRoots  # noqa: E402
from mcp_server.tools import editor_assets as editor_assets_module  # noqa: E402
from mcp_server.tools import message_flow as message_flow_module  # noqa: E402
from mcp_server.tools.editor_assets import run_editor_assets  # noqa: E402
from ue_editor_tools.remote_client import EditorConnectionError  # noqa: E402

LIVE = Path("/workspace/m4_live_test/out2c")


def _live(name: str) -> dict[str, Any] | None:
    path = LIVE / f"{name}.json"
    if not path.is_file():
        return None
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeDecodeError, ValueError):
            continue
    return None


def _minimal_project(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    uproject = folder / "Demo.uproject"
    uproject.write_text(
        json.dumps({"FileVersion": 3, "EngineAssociation": "5.6"}) + "\n",
        encoding="utf-8",
    )
    return uproject


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_live_fix_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.project = _minimal_project(self.tmp / "proj")
        self.cfg = ServerConfig(
            project=self.project,
            cache_dir=self.tmp / "cache",
            allow_roots=AllowRoots([self.tmp]),
        )


class CacheFileNameTests(_Base):
    """Problem 1: graph_id contains ':' which is invalid in Windows file names."""

    def test_graph_id_maps_to_windows_safe_name(self) -> None:
        stem = _safe_file_stem("graph:cab22850e06c")
        self.assertNotIn(":", stem)
        self.assertEqual(_safe_file_stem("abc123"), "abc123")
        self.assertNotEqual(_safe_file_stem("a:b"), _safe_file_stem("a_3ab"))

    def test_remember_and_load_graph_by_id_on_disk(self) -> None:
        cache = AnalysisCache(self.tmp / "cache", disk=True)
        cache.remember_graph("proj", "graph:cab22850e06c", {"graph": {"nodes": []}}, "f" * 64)
        folder = self.tmp / "cache" / "graphs_by_id" / "proj"
        names = sorted(p.name for p in folder.iterdir())
        self.assertTrue(all(":" not in n for n in names), names)
        fresh = AnalysisCache(self.tmp / "cache", disk=True)
        self.assertEqual(
            fresh.load_graph("proj", "graph:cab22850e06c"), {"graph": {"nodes": []}}
        )
        self.assertEqual(fresh.latest_graph_id("proj"), "graph:cab22850e06c")

    def test_legacy_colon_file_still_readable(self) -> None:
        if sys.platform == "win32":
            self.skipTest("legacy ':' file names only exist on non-Windows platforms")
        folder = self.tmp / "cache" / "graphs_by_id" / "proj"
        folder.mkdir(parents=True)
        (folder / "graph:legacy123456.json").write_text(
            json.dumps({"graph_id": "graph:legacy123456", "document": {"old": True}}),
            encoding="utf-8",
        )
        cache = AnalysisCache(self.tmp / "cache", disk=True)
        self.assertEqual(cache.load_graph("proj", "graph:legacy123456"), {"old": True})


def _primary_doc() -> dict[str, Any]:
    return {
        "schema_version": "ue_editor_scan_primary_assets",
        "kind": "primary_assets",
        "editor": {"node_id": "n", "engine_version": "5.8.4"},
        "primary_assets": [
            {
                "id": {"type": "GameFeatureData", "name": "ShooterCore"},
                "object_path": "/ShooterCore/ShooterCore.ShooterCore",
            },
            {
                "id": {"type": "Map", "name": "/Game/Maps/L_A"},
                "object_path": "/Game/Maps/L_A.L_A",
            },
        ],
    }


class PrimaryAssetsProjectionTests(unittest.TestCase):
    """Problem 2."""

    def test_primary_asset_id_and_object_path_kept(self) -> None:
        compact = project_document(_primary_doc(), max_bytes=8192)
        items = compact["items"]
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["type"], "GameFeatureData")
        self.assertEqual(items[0]["name"], "ShooterCore")
        self.assertEqual(items[0]["at"], "/ShooterCore/ShooterCore.ShooterCore")
        self.assertTrue(all(item.get("at") for item in items))

    def test_live_primary_assets_all_located(self) -> None:
        live = _live("editor_primary_assets_cli")
        if live is None:
            self.skipTest("live output not on this machine")
        compact = project_document(live["result"], limit=None, max_bytes=65536)
        self.assertEqual(len(compact["items"]), len(live["result"]["primary_assets"]))
        self.assertTrue(all(item.get("at") and item.get("name") for item in compact["items"]))


class LevelActorsProjectionTests(unittest.TestCase):
    """Problem 5."""

    def test_level_actor_location_uses_world_object_path(self) -> None:
        doc = {
            "schema_version": "ue_editor_scan_level_actors",
            "kind": "level_actors",
            "world": {
                "world_id": "level_world:071d",
                "object_path": "/Game/System/DefaultEditorMap/L_DefaultEditorOverview.L_DefaultEditorOverview",
                "class": "/Script/Engine.World",
            },
            "actors": [{"name": "Cube11", "class": "/Script/Engine.StaticMeshActor"}],
        }
        compact = project_document(doc, max_bytes=8192)
        at = compact["items"][0]["at"]
        self.assertEqual(
            at,
            "/Game/System/DefaultEditorMap/L_DefaultEditorOverview.L_DefaultEditorOverview :: Cube11",
        )
        self.assertNotIn("world_id", at)


def _blueprint_doc(count: int = 66) -> dict[str, Any]:
    nodes = [
        {
            "title": f"Node {i:03d} with a moderately long descriptive title",
            "object_path": f"/Game/BP.BP:EventGraph.K2Node_{i}",
        }
        for i in range(count)
    ]
    return {
        "schema_version": "ue_editor_inspect_blueprint",
        "kind": "blueprint",
        "editor": {"node_id": "n", "engine_version": "5.8.4-0+UE5", "project_root": "/p"},
        "asset": "/Game/BP",
        "graphs": [{"name": "EventGraph", "nodes": nodes}],
        "validation": {"status": "ok", "problem_count": 0, "problems": []},
    }


class PagingTests(_Base):
    """Problem 3: pages must cover every item once, page.returned == len(items)."""

    def _walk(self, document: dict[str, Any], kind: str, **kwargs: Any) -> list[Any]:
        collected: list[Any] = []
        cursor = None
        for _ in range(200):
            with mock.patch.object(
                editor_assets_module, "run_editor_kind", return_value=json.loads(json.dumps(document))
            ):
                outcome = run_editor_assets(self.cfg, kind=kind, cursor=cursor, **kwargs)
            compact = outcome.compact
            items = compact.get("items") or []
            page = compact.get("page") or {}
            self.assertEqual(page.get("returned"), len(items), compact.get("page"))
            self.assertLessEqual(size_bytes(compact), kwargs.get("max_bytes") or 8192)
            collected.extend(items)
            cursor = page.get("next_cursor")
            if not cursor:
                break
        return collected

    def test_blueprint_pages_cover_every_node_once(self) -> None:
        doc = _blueprint_doc(66)
        items = self._walk(doc, "blueprint", asset="/Game/BP")
        titles = [item["node"] for item in items]
        self.assertEqual(titles, [n["title"] for n in doc["graphs"][0]["nodes"]])

    def test_live_blueprint_pages_cover_every_node_once(self) -> None:
        live = _live("editor_blueprint_hero_cli")
        if live is None:
            self.skipTest("live output not on this machine")
        doc = live["result"]
        expected = [
            (g.get("name"), n.get("title"))
            for g in doc.get("graphs") or []
            for n in g.get("nodes") or []
        ]
        items = self._walk(doc, "blueprint", asset=doc["asset"])
        self.assertEqual([(i.get("graph"), i.get("node")) for i in items], expected)

    def test_structure_pages_cover_every_blueprint_once(self) -> None:
        doc = {
            "schema_version": "ue_editor_scan_blueprint_structure",
            "kind": "blueprint_structure",
            "editor": {"node_id": "n"},
            "blueprints": [
                {
                    "asset": f"/Game/Folder/B_Something_With_Long_Name_{i:03d}",
                    "parent_class": "/Script/Engine.Actor",
                    "graphs": [],
                    "variables": [],
                    "references": [],
                }
                for i in range(300)
            ],
            "validation": {"status": "ok", "problem_count": 0, "problems": []},
        }
        items = self._walk(doc, "blueprint_structure")
        self.assertEqual(
            [i["asset"] for i in items], [b["asset"] for b in doc["blueprints"]]
        )


class MessageFlowTagsBudgetTests(_Base):
    """Problem 4: tags count toward the byte budget and can be continued."""

    def _messages(self) -> dict[str, Any]:
        return {
            "schema_version": "ue_scan_cxx_gameplay_messages",
            "operations": [
                {
                    "operation": "publish",
                    "channel": {"tag": f"Lyra.Channel{i % 5}.Message"},
                    "function": f"UFoo::Bar{i}",
                    "evidence": {"file": "Source/Foo.cpp", "line": i + 1},
                }
                for i in range(10)
            ],
            "validation": {"status": "ok", "problem_count": 0, "problems": []},
        }

    def test_tags_fit_budget_and_continue(self) -> None:
        all_tags = [f"Ability.Group{i // 10}.Tag{i:03d}" for i in range(459)]
        tag_doc = {"tags": all_tags, "tag_referencers": [{"tag": t} for t in all_tags[:20]]}
        seen: list[Any] = []
        cursor = None
        pages = 0
        # include_editor path needs the Editor scan; emulate it.
        editor_doc = {
            "operations": [],
            "editor": {"node_id": "n"},
            "editor_state": {"dirty_packages": []},
        }
        with mock.patch.object(
            message_flow_module,
            "cached_messages_document",
            return_value=(self._messages(), "f" * 64, "fresh"),
        ), mock.patch.object(
            message_flow_module, "run_editor_tags", return_value=tag_doc
        ), mock.patch.object(
            message_flow_module, "run_editor_message_scan", return_value=editor_doc
        ):
            while True:
                outcome = message_flow_module.run_message_flow(
                    self.cfg, include_editor=True, tags=True, cursor=cursor
                )
                compact = outcome.compact
                pages += 1
                self.assertLessEqual(size_bytes(compact), 8192, pages)
                tags = compact.get("tags") or {}
                seen.extend(tags.get("tags") or [])
                seen.extend(tags.get("referencers") or [])
                page = compact.get("tags_page") or {}
                if "returned" in page:
                    self.assertEqual(
                        page["returned"],
                        len(tags.get("tags") or []) + len(tags.get("referencers") or []),
                    )
                cursor = page.get("next_cursor")
                if not cursor or pages > 50:
                    break
        self.assertGreater(pages, 1)
        self.assertEqual(seen[:459], all_tags)
        self.assertEqual(seen[459:], tag_doc["tag_referencers"])


class _RaisingSession:
    def __init__(self, node_id: str, message: str):
        self.node = {"node_id": node_id, "engine_version": "5.8.4"}
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def invoke(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        if operation == "editor_state":
            return {
                "engine_version": "5.8.4-0+UE5",
                "dirty_packages": [],
                "capabilities": {"blueprint_tools": True, "asset_registry": True},
            }
        raise EditorConnectionError(self.message)


def _tb(line: str) -> str:
    return (
        "Traceback (most recent call last):\n\n  File \"<string>\", line 9, in <module>\n\n"
        "  File \"E:/x/blueprints.py\", line 312, in _load_blueprint\n    raise ValueError(\n\n"
        + line
        + "\n"
    )


class EditorErrorMappingTests(_Base):
    """Problem 6."""

    def _run(self, message: str, **kwargs: Any) -> ToolInputError:
        with mock.patch("mcp_server.editor_access.resolve_node_id", return_value="n"):
            with self.assertRaises(ToolInputError) as ctx:
                run_editor_kind(
                    project_file=self.project,
                    kind="blueprint",
                    node_id="n",
                    session_factory=lambda nid: _RaisingSession(nid, message),
                    **kwargs,
                )
        return ctx.exception

    def test_missing_blueprint_is_asset_not_found(self) -> None:
        exc = self._run(
            _tb("ValueError: Blueprint asset does not exist or could not be loaded: /Game/B_None"),
            asset="/Game/B_None",
        )
        self.assertEqual(exc.code, "asset-not-found")
        self.assertNotIn("Traceback", str(exc))
        self.assertIn("/Game/B_None", str(exc))
        self.assertNotIn("Remote Execution", exc.hint or "")

    def test_missing_graph_is_graph_not_found(self) -> None:
        exc = self._run(
            _tb("ValueError: Blueprint /Game/B_Hero has no graph named Nope"),
            asset="/Game/B_Hero",
            graph="Nope",
        )
        self.assertEqual(exc.code, "graph-not-found")
        self.assertNotIn("Traceback", str(exc))

    def test_connection_failure_stays_editor_unavailable(self) -> None:
        exc = self._run("Editor session is not connected", asset="/Game/B_Hero")
        self.assertEqual(exc.code, "editor-unavailable")


class _DataAssetSession:
    def __init__(self, node_id: str, items: list[dict[str, Any]], problems: list[dict[str, Any]]):
        self.node = {"node_id": node_id, "engine_version": "5.8.4"}
        self.items = items
        self.problems = problems

    def __enter__(self):
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def invoke(self, operation: str, arguments: dict[str, Any] | None = None) -> Any:
        if operation == "editor_state":
            return {
                "engine_version": "5.8.4-0+UE5",
                "dirty_packages": [],
                "capabilities": {"blueprint_tools": True, "asset_registry": True},
            }
        if operation == "scan_data_assets_batch":
            return {"items": self.items, "problems": self.problems}
        raise RuntimeError(operation)


class DataAssetUnavailableTests(_Base):
    """Problem 7."""

    def _doc(self, items, problems, asset):
        with mock.patch("mcp_server.editor_access.resolve_node_id", return_value="n"):
            return run_editor_kind(
                project_file=self.project,
                kind="data_asset",
                node_id="n",
                asset=asset,
                property_name="MapID",
                session_factory=lambda nid: _DataAssetSession(nid, items, problems),
            )

    def test_missing_asset_marked_unavailable(self) -> None:
        doc = self._doc(
            [],
            [
                {
                    "severity": "warning",
                    "code": "data-asset-scan-failed",
                    "asset": "/Game/DA_None",
                    "message": "Asset does not exist",
                }
            ],
            "/Game/DA_None",
        )
        entry = doc["unavailable"]["data_assets"][0]
        self.assertEqual(entry["asset"], "/Game/DA_None")
        self.assertEqual(entry["reason"], "Asset does not exist")
        self.assertEqual(entry["engine_version"], "5.8.4-0+UE5")
        compact = project_document(doc, max_bytes=8192)
        self.assertIn("unavailable", compact)

    def test_missing_property_marked_unavailable(self) -> None:
        doc = self._doc(
            [{"asset": "/Game/DA_Frontend", "properties": [], "observed_properties": []}],
            [
                {
                    "severity": "warning",
                    "code": "data-asset-property-not-found",
                    "asset": "/Game/DA_Frontend",
                    "property": "NoSuch",
                }
            ],
            "/Game/DA_Frontend",
        )
        entry = doc["unavailable"]["properties"][0]
        self.assertEqual(entry["property"], "NoSuch")
        self.assertTrue(entry["reason"])

    def test_successful_read_has_no_unavailable(self) -> None:
        doc = self._doc(
            [{"asset": "/Game/DA_Frontend", "properties": [{"name": "MapID"}]}],
            [],
            "/Game/DA_Frontend",
        )
        self.assertNotIn("unavailable", doc)


class CliFormatTests(unittest.TestCase):
    """Problem 8: format=cli returns the same document as the CLI tool."""

    def _compare(self, cli_name: str, mcp_name: str, kind: str) -> None:
        cli = _live(cli_name)
        mcp = _live(mcp_name)
        if cli is None or mcp is None:
            self.skipTest("live output not on this machine")
        rebuilt = cli_editor_document(mcp["result"], kind)
        self.assertEqual(list(rebuilt.keys()), list(cli.keys()))
        for key in cli:
            if key == "actors":
                continue  # rotation strings contain process memory addresses
            self.assertEqual(rebuilt[key], cli[key], key)

    def test_blueprint_cli_document(self) -> None:
        self._compare("cli_inspect_blueprint_hero", "editor_blueprint_hero_cli", "blueprint")

    def test_primary_assets_cli_document(self) -> None:
        self._compare("cli_scan_primary_assets_live", "editor_primary_assets_cli", "primary_assets")

    def test_level_actors_cli_document(self) -> None:
        self._compare("cli_scan_level_actors_live", "editor_level_actors_cli", "level_actors")

    def test_outcome_cli_document_is_returned(self) -> None:
        import importlib.util

        if importlib.util.find_spec("mcp") is None:
            self.skipTest("mcp package not installed")
        from mcp_server.errors import ToolOutcome
        from mcp_server.server import _cli_payload

        outcome = ToolOutcome(
            document={"a": 1, "capabilities": {}},
            compact={},
            sources={"x": 1},
            cli_document={"a": 1},
        )
        self.assertEqual(_cli_payload(outcome), {"a": 1})


if __name__ == "__main__":
    unittest.main()


class RebudgetKeepsContinuationTests(_Base):
    """Problem 3 follow-up: a second byte-budget pass must keep the continuation.

    The projection budgets a page and leaves a next_cursor. ue_editor_assets then
    adds tool/kind/evidence metadata, which can push the page over the budget
    again. When the second pass can keep every item of that window (the page
    only fits once next_cursor/truncated are dropped), the continuation must
    still be reported, otherwise paging stops early and later items are lost.
    """

    def _structure_doc(self, count: int = 300) -> dict[str, Any]:
        return {
            "schema_version": "ue_editor_scan_blueprint_structure",
            "kind": "blueprint_structure",
            "editor": {"node_id": "n", "engine_version": "5.8.4-0+UE5"},
            "blueprints": [
                {
                    "asset": f"/Game/Folder/B_Something_With_Long_Name_{i:03d}",
                    "parent_class": "/Script/Engine.Actor",
                    "graphs": [],
                    "variables": [],
                    "references": [],
                }
                for i in range(count)
            ],
            "validation": {"status": "ok", "problem_count": 0, "problems": []},
        }

    def test_rebudget_of_truncated_window_keeps_next_cursor(self) -> None:
        from compact.paging import apply_byte_budget, encode_cursor

        items = [{"asset": f"/Game/B_{i:03d}", "at": f"/Game/B_{i:03d}"} for i in range(10)]
        cursor = encode_cursor(offset=10, snapshot=None)
        doc = {
            "items": items,
            "page": {"returned": 10, "total": 100, "next_cursor": cursor},
            "truncated": True,
        }
        base = size_bytes(dumps(doc))
        for budget in range(base - 80, base):
            out = apply_byte_budget(doc, list_keys=("items",), max_bytes=budget)
            page = out.get("page") or {}
            self.assertLessEqual(size_bytes(dumps(out)), budget)
            self.assertEqual(page.get("returned"), len(out["items"]))
            self.assertIn("next_cursor", page, (budget, page))
            self.assertTrue(out.get("truncated"))
            if len(out["items"]) == len(items):
                kept_all_seen = True
                self.assertEqual(page["next_cursor"], cursor)

    def test_rebudget_of_finished_list_adds_no_cursor(self) -> None:
        from compact.paging import apply_byte_budget

        items = [{"asset": f"/Game/B_{i:03d}", "at": f"/Game/B_{i:03d}"} for i in range(10)]
        doc = {"items": items, "page": {"returned": 10, "total": 10}}
        out = apply_byte_budget(doc, list_keys=("items",), max_bytes=size_bytes(dumps(doc)) + 10)
        self.assertNotIn("next_cursor", out["page"])
        self.assertNotIn("truncated", out)

    def test_structure_walk_with_added_metadata_covers_every_blueprint(self) -> None:
        # Entry sizes chosen so that, on the unfixed code, the second budget
        # pass kept the whole window of page 1 and dropped its next_cursor.
        doc = self._structure_doc(400)
        for row in doc["blueprints"]:
            row["asset"] = row["asset"] + "x" * 57
        collected: list[Any] = []
        cursor = None
        pages = 0
        stopped_early = False
        while pages < 200:
            with mock.patch.object(
                editor_assets_module, "run_editor_kind", return_value=json.loads(json.dumps(doc))
            ), mock.patch.object(
                editor_assets_module,
                "_cache_editor_document",
                return_value={
                    "cache": "fresh",
                    "fingerprint": "362dc3cfd3ed",
                    "path": "E:/cache/editor_evidence/6367a86f4cb72281/362dc3cfd3ed1963a806d85a0ff494b2cd3f4a54571141d4e582a3afcdf400aa.json",
                    "kind": "editor_evidence",
                },
            ):
                outcome = run_editor_assets(self.cfg, kind="blueprint_structure", cursor=cursor)
            compact = outcome.compact
            pages += 1
            items = compact.get("items") or []
            page = compact.get("page") or {}
            self.assertEqual(page.get("returned"), len(items))
            self.assertLessEqual(size_bytes(compact), 8192)
            collected.extend(items)
            cursor = page.get("next_cursor")
            if not cursor:
                stopped_early = len(collected) < len(doc["blueprints"])
                break
        self.assertFalse(stopped_early, f"paging stopped after {pages} pages with {len(collected)} items")
        self.assertEqual([i["asset"] for i in collected], [b["asset"] for b in doc["blueprints"]])
