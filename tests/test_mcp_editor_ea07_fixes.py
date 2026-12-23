"""Regression tests for EA07: oversized compact items and container tags."""
from __future__ import annotations

import copy
import json
import sys
import types
import unittest
from pathlib import Path

from compact.encode import dumps, size_bytes
from compact.projectors import project_editor_assets

ROOT = Path(__file__).resolve().parents[1]
OPAQUE = "<Struct 'GameplayTag' (0x000001A493A96AC0) {}>"
ASSET = "/ShooterCore/Game/TagRelationships_ShooterHero"


def _tag(name: str) -> dict:
    return {"kind": "gameplay_tag", "type": "GameplayTag", "tag": name}


def _container(tags: list) -> dict:
    return {"kind": "gameplay_tag_container", "type": "GameplayTagContainer", "tags": tags}


def _relationship(ability: str, block: list, cancel: list, blocked: list | None = None) -> dict:
    props = {
        "ability_tag": _tag(ability),
        "ability_tags_to_block": _container(block),
        "ability_tags_to_cancel": _container(cancel),
        "AbilityTag": _tag(ability),
        "AbilityTagsToBlock": _container(block),
        "AbilityTagsToCancel": _container(cancel),
        "activation_blocked_tags": _container(blocked or []),
        "activation_required_tags": _container([]),
        "ActivationBlockedTags": _container(blocked or []),
        "ActivationRequiredTags": _container([]),
    }
    return {"kind": "struct", "type": "LyraAbilityTagRelationship", "properties": props, "truncated_count": 0}


def _ea07_document(extra_rows: int = 0) -> dict:
    rows = [
        _relationship("Ability.Type.Action", [], [], [OPAQUE, OPAQUE]),
        _relationship("Ability.Type.Action.WeaponFire", [OPAQUE, OPAQUE], [OPAQUE, OPAQUE]),
        _relationship("Ability.Type.Action.ADS", [], []),
        _relationship("Ability.Type.Action.Melee", [OPAQUE] * 3, [OPAQUE] * 2),
        _relationship("Ability.Type.Action.Dash", [OPAQUE], [OPAQUE]),
        _relationship("Ability.Type.Action.Drop", [OPAQUE] * 3, [OPAQUE] * 2),
        _relationship("Ability.Type.Action.Grenade", [OPAQUE] * 3, [OPAQUE] * 2),
        _relationship("Ability.Type.Action.Reload", [OPAQUE], []),
        _relationship("Ability.Type.Action.Emote", [], [], [OPAQUE]),
    ]
    for index in range(extra_rows):
        rows.append(_relationship(f"Ability.Type.Extra.Row{index:03d}", [OPAQUE] * 3, [OPAQUE] * 3))
    refs = [
        {"kind": "gameplay_tag", "target": OPAQUE, "field": f"items[0].tags[{i}]"}
        for i in range(50)
    ] + [
        {"kind": "gameplay_tag", "target": "Ability.Type.Action", "field": "items[0].ability_tag"},
        {"kind": "gameplay_tag", "target": "Ability.Type.Action", "field": "items[0].AbilityTag"},
    ]
    prop = {
        "name": "AbilityTagRelationships",
        "path": "AbilityTagRelationships",
        "value_kind": "array",
        "value": {"kind": "array", "type": "Array", "items": rows, "truncated_count": 0},
        "references": refs,
        "comparison": "differs_from_default",
    }
    return {
        "schema_version": "ue_editor_scan_data_assets",
        "kind": "data_asset",
        "evidence_source": "editor_live",
        "editor": {"project_root": "E:/UEProject5.8/LyraStarterGame", "engine_version": "5.8.4-0+UE5"},
        "data_assets": [{"asset": ASSET, "properties": [prop], "observed_properties": [prop]}],
        "validation": {"status": "ok", "problem_count": 0, "problems": []},
    }


class EA07CompactTests(unittest.TestCase):
    def test_default_compact_keeps_asset_path_and_values(self) -> None:
        out = project_editor_assets(_ea07_document(), detail="compact", max_bytes=8192)
        self.assertEqual(out["page"]["returned"], 1)
        item = out["items"][0]
        self.assertEqual(item["asset"], ASSET)
        self.assertEqual(item["property"], "AbilityTagRelationships")
        self.assertIn("Ability.Type.Action.WeaponFire", dumps(item))
        self.assertLessEqual(size_bytes(dumps(out)), 8192)

    def test_duplicate_case_fields_removed_only_when_equal(self) -> None:
        doc = _ea07_document()
        out = project_editor_assets(doc, detail="compact", max_bytes=65536)
        first = out["items"][0]["value"]["items"][0]
        self.assertIn("ability_tag", first)
        self.assertNotIn("AbilityTag", first)
        self.assertNotIn("ActivationBlockedTags", first)

        doc = _ea07_document()
        props = doc["data_assets"][0]["properties"][0]["value"]["items"][0]["properties"]
        props["AbilityTag"] = _tag("Ability.Type.Other")
        out = project_editor_assets(doc, detail="compact", max_bytes=65536)
        first = out["items"][0]["value"]["items"][0]
        self.assertEqual(first["ability_tag"], "Ability.Type.Action")
        self.assertEqual(first["AbilityTag"], "Ability.Type.Other")

    def test_opaque_container_tags_marked_unavailable(self) -> None:
        out = project_editor_assets(_ea07_document(), detail="compact", max_bytes=65536)
        text = dumps(out)
        self.assertNotIn("0x0000", text)
        self.assertNotIn("<Struct", text)
        rows = out["items"][0]["value"]["items"]
        blocked = rows[0]["activation_blocked_tags"]
        self.assertTrue(blocked["unavailable"])
        self.assertEqual(blocked["tag_count"], 2)
        self.assertEqual(out["items"][0]["references"], ["Ability.Type.Action"])
        self.assertEqual(out["items"][0]["references_unavailable"], 50)

    def test_readable_container_tags_kept(self) -> None:
        doc = _ea07_document()
        props = doc["data_assets"][0]["properties"][0]["value"]["items"][0]["properties"]
        props["activation_blocked_tags"] = _container(["Movement.Mode.Falling", "Status.Death.Dying"])
        props["ActivationBlockedTags"] = _container(["Movement.Mode.Falling", "Status.Death.Dying"])
        out = project_editor_assets(doc, detail="compact", max_bytes=65536)
        rows = out["items"][0]["value"]["items"]
        self.assertEqual(
            rows[0]["activation_blocked_tags"],
            ["Movement.Mode.Falling", "Status.Death.Dying"],
        )

    def test_oversized_single_item_keeps_location_and_marks_omission(self) -> None:
        doc = _ea07_document(extra_rows=60)
        full = project_editor_assets(doc, detail="compact", max_bytes=65536)
        self.assertGreater(size_bytes(dumps(full["items"][0])), 8192)
        out = project_editor_assets(doc, detail="compact", max_bytes=8192)
        self.assertLessEqual(size_bytes(dumps(out)), 8192)
        self.assertEqual(len(out["items"]), 1)
        item = out["items"][0]
        self.assertEqual(item["asset"], ASSET)
        self.assertEqual(item["property"], "AbilityTagRelationships")
        self.assertEqual(item["at"], ASSET + " :: AbilityTagRelationships")
        self.assertTrue(item.get("detail_omitted"))
        self.assertTrue(out.get("truncated"))
        self.assertNotIn("next_cursor", out["page"])
        self.assertNotIn("0x0000", dumps(out))

    def test_oversized_item_cursor_advances_when_more_items_follow(self) -> None:
        doc = _ea07_document(extra_rows=60)
        second = copy.deepcopy(doc["data_assets"][0])
        second["asset"] = "/Game/Other"
        doc["data_assets"].append(second)
        out = project_editor_assets(doc, detail="compact", max_bytes=8192)
        self.assertEqual(out["page"]["total"], 2)
        self.assertEqual(len(out["items"]), 1)
        cursor = out["page"].get("next_cursor")
        self.assertTrue(cursor)
        self.assertNotEqual(cursor, "eyJvIjowLCJzIjoiIn0=")
        nxt = project_editor_assets(doc, detail="compact", max_bytes=8192, cursor=cursor)
        self.assertEqual(nxt["items"][0]["asset"], "/Game/Other")


# ---------------------------------------------------------------------------
# MCP-side serializer with fake Unreal objects
# ---------------------------------------------------------------------------


class GameplayTag:
    def __init__(self, name: str | None, *, export: str | None = None) -> None:
        self._name = name
        self._export = export

    def get_editor_property(self, name: str):
        if name == "tag_name" and self._name is not None:
            return self._name
        raise Exception("not found")

    def export_text(self) -> str:
        if self._export is None:
            raise Exception("no export")
        return self._export

    def __str__(self) -> str:
        return "<Struct 'GameplayTag' (0x000001A493A96AC0) {}>"


class GameplayTagContainer:
    def __init__(self, tags: list, *, export: str | None = None) -> None:
        self._tags = tags
        self._export = export

    def get_editor_property(self, name: str):
        if name == "gameplay_tags":
            return list(self._tags)
        raise Exception("not found")

    def export_text(self) -> str:
        if self._export is None:
            raise Exception("no export")
        return self._export


class _FakeStruct:
    def __init__(self, fields: dict) -> None:
        self._fields = fields

    def get_editor_property(self, name: str):
        if name in self._fields:
            return self._fields[name]
        raise Exception("not found")

    def __str__(self) -> str:
        return "<Struct 'LyraAbilityTagRelationship' (0x000001A493A96AC0) {}>"


def _load_mcp_module():
    if "unreal" not in sys.modules:
        sys.modules["unreal"] = types.ModuleType("unreal")
    edittools = str(ROOT / "edittools")
    if edittools not in sys.path:
        sys.path.insert(0, edittools)
    import importlib

    return importlib.import_module("ue_editor_tools.runtime.mcp_data_assets")


class McpContainerTagTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = _load_mcp_module()

    def serialize(self, value):
        return self.mod.serialize_value_mcp(value, max_depth=3, max_items=200)

    def test_container_tags_read_from_tag_name(self) -> None:
        container = GameplayTagContainer([GameplayTag("Status.Death.Dead"), GameplayTag("Movement.Mode.Falling")])
        out = self.serialize(container)
        self.assertEqual(out["kind"], "gameplay_tag_container")
        self.assertEqual(out["tags"], ["Movement.Mode.Falling", "Status.Death.Dead"])

    def test_container_tags_read_from_export_text(self) -> None:
        container = GameplayTagContainer(
            [GameplayTag(None), GameplayTag(None)],
            export='(GameplayTags=((TagName="Status.Death.Dying"),(TagName="Status.Death.Dead")))',
        )
        out = self.serialize(container)
        self.assertEqual(out["tags"], ["Status.Death.Dead", "Status.Death.Dying"])

    def test_empty_gameplay_tag_none_is_kept(self) -> None:
        out = self.serialize(GameplayTag("None"))
        self.assertEqual(out["kind"], "gameplay_tag")
        self.assertEqual(out["tag"], "None")

    def test_unreadable_container_tags_marked_unavailable(self) -> None:
        container = GameplayTagContainer([GameplayTag(None), GameplayTag(None)])
        out = self.serialize(container)
        self.assertEqual(out["kind"], "unavailable")
        self.assertEqual(out["tag_count"], 2)
        self.assertNotIn("0x", json.dumps(out))

    def test_struct_duplicate_case_fields_removed(self) -> None:
        value = _FakeStruct(
            {
                "AbilityTag": GameplayTag("Ability.Type.Action"),
                "ability_tag": GameplayTag("Ability.Type.Action"),
                "ActivationBlockedTags": GameplayTagContainer([GameplayTag("Status.Death.Dead")]),
                "activation_blocked_tags": GameplayTagContainer([GameplayTag("Status.Death.Dead")]),
            }
        )
        out = self.serialize(value)
        self.assertEqual(out["kind"], "struct")
        self.assertEqual(sorted(out["properties"]), ["ability_tag", "activation_blocked_tags"])
        self.assertEqual(
            out["properties"]["activation_blocked_tags"]["tags"], ["Status.Death.Dead"]
        )


if __name__ == "__main__":
    unittest.main()
