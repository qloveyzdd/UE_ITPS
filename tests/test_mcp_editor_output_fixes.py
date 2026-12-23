"""Regression tests for Editor compact output and MCP Editor gap fixes."""
from __future__ import annotations

import unittest
from pathlib import Path
from unittest import mock

from compact import project as project_document
from compact.projectors import _compact_editor_value
from mcp_server.editor_access import (
    _editor_call_error,
    _editor_paths_match,
    _mark_level_actors_mismatch,
    _normalize_editor_asset_path,
)
from mcp_server.errors import ToolInputError

ROOT = Path(__file__).resolve().parents[1]


class CompactEditorValueTests(unittest.TestCase):
    def test_object_path_kept(self) -> None:
        value = {
            "kind": "object",
            "type": "LyraPawnData",
            "path": "/Game/Characters/Heroes/SimplePawnData/SimplePawnData.SimplePawnData",
            "class": "/Script/LyraGame.LyraPawnData",
        }
        self.assertEqual(
            _compact_editor_value(value),
            "/Game/Characters/Heroes/SimplePawnData/SimplePawnData.SimplePawnData",
        )

    def test_gameplay_tag_kept(self) -> None:
        self.assertEqual(_compact_editor_value({"kind": "gameplay_tag", "tag": "InputTag.Jump"}), "InputTag.Jump")

    def test_opaque_struct_marked_unavailable(self) -> None:
        value = {
            "kind": "text",
            "type": "LyraAbilitySet_GameplayAbility",
            "value": "<Struct 'LyraAbilitySet_GameplayAbility' (0x000001E9D20E7680) {}>",
        }
        out = _compact_editor_value(value)
        self.assertTrue(out["unavailable"])
        self.assertIn("not exposed", out["reason"])

    def test_expanded_struct_fields_kept(self) -> None:
        value = {
            "kind": "struct",
            "type": "LyraAbilitySet_GameplayAbility",
            "properties": {
                "Ability": {"kind": "object", "path": "/ShooterCore/GA_Hero_Jump.GA_Hero_Jump_C"},
                "InputTag": {"kind": "gameplay_tag", "tag": "InputTag.Jump"},
                "AbilityLevel": {"kind": "integer", "value": 1},
            },
        }
        out = _compact_editor_value(value)
        self.assertEqual(out["InputTag"], "InputTag.Jump")
        self.assertEqual(out["AbilityLevel"], 1)
        self.assertIn("GA_Hero_Jump", out["Ability"])


class CompactDataAssetProjectionTests(unittest.TestCase):
    def test_includes_property_values_and_references(self) -> None:
        document = {
            "schema_version": "ue_editor_scan_data_assets",
            "kind": "data_asset",
            "evidence_source": "editor_live",
            "editor": {"project_root": "E:/UEProject5.8/LyraStarterGame", "engine_version": "5.8.4-0+UE5"},
            "data_assets": [
                {
                    "asset": "/ShooterCore/Game/HeroData_ShooterGame",
                    "properties": [
                        {
                            "name": "AbilitySets",
                            "value": {
                                "kind": "array",
                                "items": [
                                    {
                                        "kind": "object",
                                        "path": "/ShooterCore/Game/AbilitySet_ShooterHero.AbilitySet_ShooterHero",
                                    }
                                ],
                            },
                            "references": [
                                {
                                    "kind": "object",
                                    "target": "/ShooterCore/Game/AbilitySet_ShooterHero.AbilitySet_ShooterHero",
                                }
                            ],
                        },
                        {
                            "name": "TagRelationshipMapping",
                            "value": {
                                "kind": "object",
                                "path": "/ShooterCore/Game/TagRelationships_ShooterHero.TagRelationships_ShooterHero",
                            },
                        },
                    ],
                }
            ],
            "validation": {"status": "ok"},
        }
        out = project_document(document, detail="compact", max_bytes=8192, limit=None)
        text = str(out)
        self.assertIn("AbilitySet_ShooterHero", text)
        self.assertIn("TagRelationships_ShooterHero", text)
        props = {item["property"]: item for item in out["items"]}
        self.assertIn("value", props["AbilitySets"])
        self.assertIn("AbilitySet_ShooterHero", str(props["AbilitySets"]["value"]))

    def test_includes_input_tags_from_expanded_struct_array(self) -> None:
        document = {
            "schema_version": "ue_editor_scan_data_assets",
            "kind": "data_asset",
            "evidence_source": "editor_live",
            "editor": {"engine_version": "5.8.4-0+UE5"},
            "data_assets": [
                {
                    "asset": "/ShooterCore/Game/AbilitySet_ShooterHero",
                    "properties": [
                        {
                            "name": "GrantedGameplayAbilities",
                            "value": {
                                "kind": "array",
                                "type": "Array",
                                "items": [
                                    {
                                        "kind": "struct",
                                        "type": "LyraAbilitySet_GameplayAbility",
                                        "properties": {
                                            "InputTag": {"kind": "gameplay_tag", "tag": "InputTag.Jump"},
                                            "Ability": {
                                                "kind": "object",
                                                "path": "/ShooterCore/GA_Hero_Jump.GA_Hero_Jump_C",
                                            },
                                        },
                                    },
                                    {
                                        "kind": "struct",
                                        "type": "LyraAbilitySet_GameplayAbility",
                                        "properties": {
                                            "InputTag": {"kind": "gameplay_tag", "tag": "InputTag.Weapon.ADS"},
                                        },
                                    },
                                ],
                                "truncated_count": 0,
                            },
                        }
                    ],
                }
            ],
            "validation": {"status": "ok"},
        }
        out = project_document(document, detail="full", max_bytes=8192, limit=None)
        text = str(out)
        self.assertIn("InputTag.Jump", text)
        self.assertIn("InputTag.Weapon.ADS", text)


class CompactAssetGraphProjectionTests(unittest.TestCase):
    def test_includes_dependency_paths(self) -> None:
        document = {
            "schema_version": "ue_editor_export_asset_graph",
            "kind": "asset_graph",
            "evidence_source": "editor_live",
            "editor": {"engine_version": "5.8.4-0+UE5"},
            "packages": [
                {
                    "package": "/Game/System/Experiences/B_LyraDefaultExperience",
                    "assets": [{"class": "/Script/Engine.Blueprint"}],
                    "dependencies": {
                        "hard_package": [
                            "/Game/Characters/Heroes/SimplePawnData/SimplePawnData",
                            "/Script/LyraGame",
                        ],
                        "soft_package": ["/Game/UI/Hud/W_DefaultHUDLayout"],
                    },
                }
            ],
            "validation": {"status": "ok"},
        }
        out = project_document(document, detail="compact", max_bytes=8192, limit=None)
        item = out["items"][0]
        self.assertEqual(item["dependency_count"], 3)
        self.assertIn("/Game/Characters/Heroes/SimplePawnData/SimplePawnData", item["dependencies"])
        self.assertIn("/Game/UI/Hud/W_DefaultHUDLayout", item["dependencies"])


class LevelActorsMismatchTests(unittest.TestCase):
    def test_path_normalization(self) -> None:
        self.assertEqual(
            _normalize_editor_asset_path("/Game/Maps/Foo.Foo"),
            "/game/maps/foo",
        )
        self.assertTrue(
            _editor_paths_match(
                "/ShooterExplorer/Maps/L_InteractionTestMap",
                "/ShooterExplorer/Maps/L_InteractionTestMap.L_InteractionTestMap",
            )
        )
        self.assertFalse(
            _editor_paths_match(
                "/ShooterExplorer/Maps/L_InteractionTestMap",
                "/Game/System/DefaultEditorMap/L_DefaultEditorOverview.L_DefaultEditorOverview",
            )
        )

    def test_mismatch_clears_actors_and_marks_unavailable(self) -> None:
        document = {
            "schema_version": "ue_editor_scan_level_actors",
            "kind": "level_actors",
            "evidence_source": "editor_live",
            "editor": {"engine_version": "5.8.4-0+UE5"},
            "editor_state": {"engine_version": "5.8.4-0+UE5"},
            "world": {
                "object_path": "/Game/System/DefaultEditorMap/L_DefaultEditorOverview.L_DefaultEditorOverview"
            },
            "actors": [{"name": "AtmosphericFog_1", "class": "/Script/Engine.AtmosphericFog"}],
            "actor_count": 1,
            "validation": {"status": "ok"},
        }
        _mark_level_actors_mismatch(
            document,
            requested_asset="/ShooterExplorer/Maps/L_InteractionTestMap",
            loaded_world=document["world"]["object_path"],
        )
        self.assertEqual(document["actors"], [])
        self.assertEqual(document["actor_count"], 0)
        self.assertEqual(document["validation"]["status"], "warning")
        info = document["unavailable"]["level_actors"]
        self.assertEqual(info["requested_asset"], "/ShooterExplorer/Maps/L_InteractionTestMap")
        self.assertIn("does not load", info["reason"])

        out = project_document(document, detail="compact", max_bytes=8192, limit=None)
        self.assertTrue(out["items"])
        self.assertTrue(out["items"][0].get("unavailable"))
        self.assertNotIn("AtmosphericFog_1", str(out))


class StaleEditorModuleErrorTests(unittest.TestCase):
    def test_stale_path_message_mapped(self) -> None:
        exc = RuntimeError(
            "ue_editor_tools is still loaded in this Editor from a stale path: "
            "E:/UE_ITPS_m4_test/UE_ITPS/edittools. Expected edittools root: "
            "E:/UE_ITPS/edittools. Restart the Unreal Editor so it can load the package "
            "from the current repository."
        )
        err = _editor_call_error(exc)
        self.assertIsInstance(err, ToolInputError)
        self.assertEqual(err.code, "editor-stale-module")
        self.assertIn("Restart", err.hint or "")

    def test_no_module_named_runtime_mapped(self) -> None:
        exc = RuntimeError("No module named 'ue_editor_tools.runtime'")
        err = _editor_call_error(exc)
        self.assertEqual(err.code, "editor-stale-module")

    def test_remote_command_detects_stale_package(self) -> None:
        remote_client = (ROOT / "edittools/ue_editor_tools/remote_client.py").read_text(encoding="utf-8")
        self.assertIn("stale path", remote_client)
        self.assertIn("Restart the Unreal Editor", remote_client)
        self.assertIn("sys.modules.get('ue_editor_tools')", remote_client)


class McpDispatchDataAssetWiringTests(unittest.TestCase):
    def test_operations_override_points_at_mcp_module(self) -> None:
        text = (ROOT / "edittools/ue_editor_tools/runtime/mcp_dispatch.py").read_text(encoding="utf-8")
        self.assertIn("mcp_data_assets", text)
        self.assertIn('ops["scan_data_assets_batch"] = mcp_data_assets.scan_data_assets_batch', text)


if __name__ == "__main__":
    unittest.main()
