"""Regression tests for M5 coverage-gap fixes (MCP projection / query behavior)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
for _pkg in (ROOT / "sourcetools", ROOT / "edittools", ROOT / "information_pool"):
    if str(_pkg) not in sys.path:
        sys.path.insert(0, str(_pkg))

from compact.locations import from_node  # noqa: E402
from compact.projectors import _project_search, _project_uncertainty  # noqa: E402
from mcp_server.context import ServerConfig  # noqa: E402
from mcp_server.paths import AllowRoots  # noqa: E402
from mcp_server.tools.config_refs import config_refs_compact  # noqa: E402
from mcp_server.tools.references import _symbol_matches, run_references  # noqa: E402
from mcp_server.tools.symbol import _name_matches, run_symbol  # noqa: E402
from mcp_server.tools.graph_query import run_graph_query  # noqa: E402
from compact.paging import decode_cursor  # noqa: E402

LYRA_ROOT = Path(os.environ.get("UE_ITPS_LYRA_ROOT", "/workspace/ue_itps_eval/lyra/Rimor4"))
LYRA = LYRA_ROOT / "LyraStarterGame.uproject"
M5_CACHE = Path(os.environ.get("UE_ITPS_M5_CACHE", "/workspace/ue_itps_m5/cache"))


def _lyra_config() -> ServerConfig | None:
    if not LYRA.is_file() or not M5_CACHE.is_dir():
        return None
    return ServerConfig(project=LYRA, cache_dir=M5_CACHE, allow_roots=AllowRoots([LYRA_ROOT]))


class TypeDeclarationLineHelperTests(unittest.TestCase):
    def test_finds_class_line_after_uclass(self) -> None:
        from mcp_server.tools.symbol import _type_declaration_line

        with tempfile.TemporaryDirectory() as directory:
            header = Path(directory) / "Sample.h"
            header.write_text("UCLASS()\nclass USample : public UObject\n{\n};\n", encoding="utf-8")
            self.assertEqual(_type_declaration_line(header, 1), 2)


class NameMatchTests(unittest.TestCase):
    def test_ue_prefix_and_suffix_matches(self) -> None:
        self.assertTrue(_name_matches("ULyraAssetManager", "LyraAssetManager"))
        self.assertTrue(_name_matches("ALyraPlayerState", "LyraPlayerState"))
        self.assertTrue(
            _name_matches(
                "ULyraHeroComponent::Input_AbilityInputTagPressed",
                "AbilityInputTagPressed",
            )
        )
        self.assertFalse(_name_matches("ULyraAssetManager", "Asset"))
        self.assertTrue(_symbol_matches("AbilitySet.GiveToAbilitySystem", "GiveToAbilitySystem"))
        self.assertTrue(
            _symbol_matches(
                "ULyraAbilitySystemComponent::SetTagRelationshipMapping",
                "TagRelationshipMapping",
            )
        )


class ConfigRefsHintTests(unittest.TestCase):
    def test_only_references_default_hints_unreferenced_matches(self) -> None:
        document = {
            "declaration_count": 2,
            "config_files": ["Config/DefaultGameplayTags.ini"],
            "declarations": [
                {
                    "section": "/Script/GameplayTags.GameplayTagsSettings",
                    "key": "GameplayTagList",
                    "operator": "+",
                    "value": '(Tag="ShooterGame.GamePhase.Playing")',
                    "references": [],
                    "evidence": {
                        "path": "Config/DefaultGameplayTags.ini",
                        "line": 10,
                    },
                }
            ],
            "validation": {"status": "ok", "problems": []},
        }
        compact = config_refs_compact(document, query="GamePhase", only_references=True)
        self.assertEqual(compact.get("matched"), 0)
        self.assertEqual(compact.get("declarations_without_references"), 1)
        self.assertIn("only_references=false", compact.get("hint") or "")


class ProjectorLocationTests(unittest.TestCase):
    def test_search_uses_node_files_and_line(self) -> None:
        document = {
            "operation": "search",
            "request": {"query": "ULyraPawnData"},
            "result": {
                "nodes": [
                    {
                        "node_id": "node:1",
                        "kind": "cxx_class",
                        "name": "ULyraPawnData",
                        "canonical_key": "proj|cxx_class|ULyraPawnData",
                        "properties": {
                            "qualified_name": "ULyraPawnData",
                            "files": ["Source/LyraGame/Character/LyraPawnData.h"],
                        },
                    }
                ],
                "node_match_count": 1,
            },
            "validation": {"status": "ok"},
        }
        compact = _project_search(
            document, detail="compact", limit=None, cursor=None, max_bytes=None,
            inline_limits=False, warnings="none",
        )
        self.assertEqual(compact["hits"][0]["at"], "Source/LyraGame/Character/LyraPawnData.h")

    def test_from_node_reads_files_property(self) -> None:
        loc = from_node(
            {
                "kind": "cxx_class",
                "canonical_key": "proj|cxx_class|UFoo",
                "properties": {"files": ["Source/Foo.h"], "line": 12},
            }
        )
        self.assertEqual(loc, "Source/Foo.h:12")

    def test_uncertainty_lists_names_when_filtered(self) -> None:
        document = {
            "operation": "uncertainty",
            "request": {"relation": ["CALLS_FUNCTION"], "certainty": ["unresolved"]},
            "result": {
                "relations": [
                    {
                        "relation_id": "relation:1",
                        "kind": "CALLS_FUNCTION",
                        "source_id": "node:a",
                        "target_id": "node:b",
                        "certainty": "unresolved",
                    }
                ],
                "nodes": [
                    {
                        "node_id": "node:a",
                        "name": "Caller",
                        "properties": {
                            "qualified_name": "Caller",
                            "files": ["Source/A.cpp"],
                            "line": 3,
                        },
                    },
                    {
                        "node_id": "node:b",
                        "name": "Callee",
                        "properties": {"qualified_name": "Callee", "files": ["Source/B.cpp"]},
                    },
                ],
                "relation_match_count": 1,
            },
            "validation": {"status": "ok"},
        }
        compact = _project_uncertainty(
            document, detail="compact", limit=None, cursor=None, max_bytes=None,
            inline_limits=False, warnings="none",
        )
        self.assertIn("relations", compact)
        rel = compact["relations"][0]
        self.assertEqual(rel["from_name"], "Caller")
        self.assertEqual(rel["from_at"], "Source/A.cpp:3")
        self.assertEqual(rel["to_name"], "Callee")


@unittest.skipUnless(LYRA.is_file() and M5_CACHE.is_dir(), "Lyra 5.7 mirror + M5 cache required")
class LyraCoverageFixLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cfg = _lyra_config()
        assert cfg is not None
        cls.cfg = cfg

    def test_type_uses_class_line_and_lists_fields(self) -> None:
        out = run_symbol(self.cfg, symbol="ULyraEquipmentManagerComponent", kind="type")
        definition = (out.compact.get("definitions") or [None])[0]
        self.assertIsNotNone(definition)
        self.assertTrue(str(definition.get("at") or "").endswith(":115"), definition.get("at"))
        names = {str(m.get("name") or "").rsplit("::", 1)[-1] for m in definition.get("members") or []}
        self.assertIn("EquipItem", names)
        self.assertIn("UnequipItem", names)
        self.assertIn("EquipmentList", names)

    def test_player_state_lists_ability_system_component_field(self) -> None:
        out = run_symbol(self.cfg, symbol="ALyraPlayerState", kind="type")
        definition = (out.compact.get("definitions") or [None])[0]
        names = {str(m.get("name") or "").rsplit("::", 1)[-1] for m in definition.get("members") or []}
        self.assertIn("AbilitySystemComponent", names)

    def test_ue_prefix_suggestion_and_direct_match(self) -> None:
        missing = run_symbol(self.cfg, symbol="LyraAssetManager", kind="type")
        # Either matched via prefix, or suggested the U-prefixed name.
        if missing.compact.get("definition_count"):
            self.assertGreaterEqual(missing.compact.get("definition_count"), 1)
        else:
            self.assertIn("ULyraAssetManager", missing.compact.get("suggested_symbols") or [])
        found = run_symbol(self.cfg, symbol="ULyraAssetManager", kind="type")
        self.assertGreaterEqual(found.compact.get("definition_count") or 0, 1)

    def test_unresolved_call_site_listed_for_give_to_ability_system(self) -> None:
        out = run_references(
            self.cfg,
            symbol="ULyraAbilitySet::GiveToAbilitySystem",
            direction="callers",
        )
        ats = {str(edge.get("at") or "") for edge in out.compact.get("edges") or []}
        self.assertIn(
            "Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:93",
            ats,
        )
        unresolved = [
            edge
            for edge in out.compact.get("edges") or []
            if edge.get("r") == "unresolved"
            and str(edge.get("at") or "").endswith("LyraEquipmentManagerComponent.cpp:93")
        ]
        self.assertEqual(len(unresolved), 1)

    def test_uncertainty_full_pages_advance(self) -> None:
        cursor = None
        seen: list[str] = []
        offsets: list[int] = []
        for _ in range(4):
            kwargs = {"operation": "uncertainty", "detail": "full", "limit": 20}
            if cursor:
                kwargs["cursor"] = cursor
            compact = run_graph_query(self.cfg, **kwargs).compact
            relations = compact.get("relations") or []
            ids = [str(item.get("rel_id")) for item in relations]
            self.assertTrue(ids)
            self.assertTrue(set(ids).isdisjoint(seen), "page repeated earlier relations")
            seen.extend(ids)
            page = compact.get("page") or {}
            nxt = page.get("next_cursor")
            self.assertTrue(nxt, "expected another uncertainty page")
            offset, _ = decode_cursor(nxt)
            if offsets:
                self.assertGreater(offset, offsets[-1], "next_cursor did not advance")
            offsets.append(offset)
            self.assertNotEqual(nxt, cursor)
            cursor = nxt
        self.assertGreaterEqual(len(seen), 40)

    def test_tag_relationship_mapping_finds_application_call(self) -> None:
        out = run_references(self.cfg, symbol="TagRelationshipMapping", direction="both")
        ats = {str(edge.get("at") or "") for edge in out.compact.get("edges") or []}
        self.assertIn(
            "Source/LyraGame/Character/LyraPawnExtensionComponent.cpp:146",
            ats,
        )


if __name__ == "__main__":
    unittest.main()
