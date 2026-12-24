"""Unit and Lyra-sample acceptance tests for the compact projection library."""
from __future__ import annotations

import json
import os
import unittest
from pathlib import Path

from compact import (
    CursorStale,
    aggregate_problems,
    apply_page,
    count_located_values,
    dumps,
    omit_empty,
    primary_fact_certainties,
    primary_projected_certainties,
    project,
    size_bytes,
)
from compact.locations import from_canonical_key, from_evidence, from_node


ROOT = Path(__file__).resolve().parents[1]
# inspect/evidence samples are committed so these checks also run on CI,
# where the external evaluation directory is absent.
FIXTURES = Path(__file__).resolve().parent / "fixtures"
EVAL_OUT = Path(os.environ.get("UE_ITPS_EVAL_OUT", "/workspace/ue_itps_eval/out"))
EVAL_DESIGN = Path(os.environ.get("UE_ITPS_EVAL_DESIGN", "/workspace/ue_itps_eval/design_out"))
LYRA_ROOT = Path(
    os.environ.get(
        "UE_ITPS_LYRA_ROOT",
        str(Path(os.environ.get("UE_ITPS_LYRA_PROJECT", "")).expanduser().resolve().parent)
        if os.environ.get("UE_ITPS_LYRA_PROJECT")
        else "/workspace/ue_itps_eval/lyra/Rimor4",
    )
)

# Design §2 prototype compact sizes (bytes) and 120% acceptance ceiling.
PROTOTYPE_SIZES = {
    "scope_fn": 1220,
    "neighbors": 1036,
    "search": 900,
    "uncertainty": 356,
    "messages": 6645,
    "config": 37859,
    "config_summary": 903,
    "deps": 330361,
    "overview": 3367,
}


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _has_eval() -> bool:
    return (EVAL_OUT / "scope_fn.json").is_file()


@unittest.skipUnless(_has_eval(), "UE_ITPS eval JSON samples not available")
class CompactLyraSampleTests(unittest.TestCase):
    """Acceptance against design §2 Lyra samples."""

    def _project_full(self, document: dict, **kwargs) -> dict:
        return project(document, limit=None, max_bytes=None, **kwargs)

    def _assert_size(self, name: str, projected: dict, *, allow_over: bool = False) -> int:
        actual = size_bytes(projected)
        target = PROTOTYPE_SIZES[name]
        ceiling = int(target * 1.2)
        if allow_over:
            # Still record the comparison; caller explains the exceedance.
            self.assertGreater(actual, 0)
        else:
            self.assertLessEqual(
                actual,
                ceiling,
                f"{name}: compact size {actual} exceeds 120% of prototype {target} (ceiling {ceiling})",
            )
        return actual

    def test_scope_fn_size_certainty_locations(self) -> None:
        doc = _load(EVAL_OUT / "scope_fn.json")
        out = self._project_full(doc)
        self._assert_size("scope_fn", out)
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))
        self.assertTrue(out.get("loc"))
        self.assertGreaterEqual(count_located_values(out), 1)
        self.assertNotIn("结论", dumps(out))
        self.assertNotIn("should fix", dumps(out).lower())

    def test_neighbors_certainty_and_locations(self) -> None:
        doc = _load(EVAL_DESIGN / "q_neigh.json")
        out = self._project_full(doc)
        size = self._assert_size("neighbors", out)
        self.assertLessEqual(size, int(PROTOTYPE_SIZES["neighbors"] * 1.2))
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))
        nodes = out["nodes"]
        self.assertEqual(nodes[0]["id"], out["center"]["id"])
        for node in nodes:
            self.assertTrue(node.get("name"), node)
            self.assertTrue(node.get("at"), node)
        for edge in out["edges"]:
            self.assertNotIn("edge", edge)
            self.assertTrue(edge.get("kind"), edge)
            self.assertIsInstance(edge["from"], int)
            self.assertIsInstance(edge["to"], int)
            self.assertLess(edge["from"], len(nodes))
            self.assertLess(edge["to"], len(nodes))

    def test_neighbors_nodes_keep_names_kinds_and_direction(self) -> None:
        doc = _load(EVAL_DESIGN / "q_neigh.json")
        out = self._project_full(doc)
        by_id = {n["id"]: n for n in out["nodes"]}
        source = {n["node_id"]: n for n in doc["result"]["nodes"]}
        for nid, node in by_id.items():
            self.assertEqual(node["name"], source[nid]["properties"]["qualified_name"])
        relations = {r["relation_id"]: r for r in doc["result"]["relations"]}
        for edge in out["edges"]:
            rel = relations[edge["rel_id"]]
            self.assertEqual(out["nodes"][edge["from"]]["id"], rel["source_id"])
            self.assertEqual(out["nodes"][edge["to"]]["id"], rel["target_id"])
            self.assertEqual(edge["kind"], rel["kind"])

    def test_neighbors_byte_budget_rebuilds_nodes(self) -> None:
        doc = _load(EVAL_DESIGN / "q_neigh.json")
        out = project(doc, max_bytes=1000)
        self.assertLessEqual(size_bytes(out), 1000)
        self.assertEqual(len(out["edges"]), 2)
        used = {0}
        for edge in out["edges"]:
            used.update((edge["from"], edge["to"]))
        self.assertEqual(used, set(range(len(out["nodes"]))))
        self.assertTrue(out["page"].get("next_cursor"))

    def test_search_size_and_hit_locations(self) -> None:
        doc = _load(EVAL_DESIGN / "q_search.json")
        out = self._project_full(doc)
        self._assert_size("search", out)
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))
        for hit in out["hits"]:
            self.assertTrue(hit.get("at"), f"hit missing location: {hit}")

    def test_uncertainty_summary_size(self) -> None:
        doc = _load(EVAL_DESIGN / "q_unc.json")
        out = self._project_full(doc, detail="summary")
        self._assert_size("uncertainty", out)
        total = (doc.get("result") or {}).get("relation_match_count")
        self.assertEqual(out["summary"]["total_uncertain"], total)

    def test_messages_size_certainty_locations(self) -> None:
        doc = _load(EVAL_OUT / "ue_scan_cxx_gameplay_messages.json")
        out = self._project_full(doc)
        self._assert_size("messages", out)
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))
        located = 0
        for channel in out["channels"]:
            for key in ("publish", "subscribe", "unsubscribe"):
                for entry in channel.get(key) or []:
                    self.assertTrue(entry.get("at"), entry)
                    located += 1
        self.assertEqual(located, len(doc["operations"]))

    def test_config_refs_size_and_locations(self) -> None:
        doc = _load(EVAL_OUT / "ue_scan_config_graph.json")
        out = self._project_full(doc)
        self._assert_size("config", out)
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))
        for ref in out["references"]:
            self.assertTrue(ref.get("at"), ref)
        summary = self._project_full(doc, detail="summary")
        self._assert_size("config_summary", summary)

    def test_deps_certainty_locations_may_exceed_prototype(self) -> None:
        doc = _load(EVAL_OUT / "ue_analyze_cxx_dependencies.json")
        out = self._project_full(doc)
        size = self._assert_size("deps", out, allow_over=True)
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))
        for edge in out["edges"]:
            self.assertTrue(edge.get("at"), edge)
        # Prototype dropped call-site locations; keeping them grows past 120%.
        self.assertGreater(size, int(PROTOTYPE_SIZES["deps"] * 1.2))

    def test_overview_size(self) -> None:
        uproject = LYRA_ROOT / "LyraStarterGame.uproject"
        targets = EVAL_DESIGN / "ue_inspect_targets.json"
        if not uproject.is_file() or not targets.is_file():
            self.skipTest("Lyra overview inputs missing")
        import glob as _glob

        descriptor = json.loads(uproject.read_text(encoding="utf-8-sig"))
        target_doc = _load(targets)
        root = str(LYRA_ROOT)
        builds = sorted(
            os.path.relpath(p, root)
            for p in _glob.glob(root + "/**/Source/**/*.Build.cs", recursive=True)
        )
        plugins = sorted(
            os.path.relpath(p, root)
            for p in _glob.glob(root + "/Plugins/**/*.uplugin", recursive=True)
        )
        doc = {
            "schema_version": "ue_project_overview",
            "project": "LyraStarterGame.uproject",
            "engine_association": descriptor.get("EngineAssociation"),
            "modules": descriptor.get("Modules", []),
            "Plugins": descriptor.get("Plugins", []),
            "targets": target_doc["items"],
            "build_rules": builds,
            "local_plugins": plugins,
            "editor": {"sessions": "not probed in prototype"},
        }
        out = self._project_full(doc)
        self._assert_size("overview", out)
        self.assertTrue(out.get("build_rules"))
        self.assertTrue(out.get("local_plugins"))


class CompactUnitTests(unittest.TestCase):
    def test_omit_empty_and_defaults(self) -> None:
        raw = {
            "certainty": "confirmed",
            "why": [],
            "name": "X",
            "nested": {"keep": 1, "drop": None},
            "channel_status": "static",
        }
        cleaned = omit_empty(raw)
        self.assertEqual(cleaned, {"name": "X", "nested": {"keep": 1}})

    def test_dumps_is_compact(self) -> None:
        text = dumps({"a": 1, "b": [2, 3]})
        self.assertEqual(text, '{"a":1,"b":[2,3]}')

    def test_aggregate_problems_groups(self) -> None:
        problems = [
            {"severity": "warning", "code": "source-include-not-found", "message": "x",
             "include": {"spelling": "A.h", "evidence": {"unit": "cpp"}}},
            {"severity": "warning", "code": "source-include-not-found", "message": "y",
             "include": {"spelling": "B.h", "evidence": {"unit": "header"}}},
            {"severity": "warning", "code": "source-unit-engine-unresolved", "message": "z",
             "scope_unit": "definition"},
        ]
        groups = aggregate_problems(problems)
        self.assertEqual(len(groups), 2)
        by_code = {g["code"]: g for g in groups}
        self.assertEqual(by_code["source-include-not-found"]["count"], 2)
        self.assertEqual(len(by_code["source-include-not-found"]["examples"]), 2)

    def test_apply_page_and_stale_cursor(self) -> None:
        items = list(range(10))
        window, page = apply_page(items, limit=3, snapshot="snap1")
        self.assertEqual(window, [0, 1, 2])
        self.assertEqual(page["returned"], 3)
        self.assertEqual(page["total"], 10)
        self.assertIn("next_cursor", page)
        window2, page2 = apply_page(
            items, limit=3, cursor=page["next_cursor"], snapshot="snap1"
        )
        self.assertEqual(window2, [3, 4, 5])
        with self.assertRaises(CursorStale):
            apply_page(items, limit=3, cursor=page["next_cursor"], snapshot="other")

    def test_apply_page_unbounded(self) -> None:
        items = list(range(5))
        window, page = apply_page(items, limit=None, unbounded=True)
        self.assertEqual(window, items)
        self.assertEqual(page["returned"], 5)
        self.assertNotIn("next_cursor", page)

    def test_project_is_pure(self) -> None:
        doc = {
            "schema_version": "ue_inspect_cxx_scope",
            "selection": {
                "kind": "function",
                "name": "A::B",
                "evidence": {"path": "Source/A.cpp", "line": 10, "end_line": 12},
            },
            "items": [
                {
                    "relation_kind": "member_call",
                    "target": "C()",
                    "status": "syntax_candidate",
                    "resolution": {"status": "candidate", "reason": "scope_candidate"},
                },
                {
                    "relation_kind": "unknown",
                    "target": "D()",
                    "status": "unresolved",
                    "resolution": {"status": "candidate", "reason": "semantic_contract"},
                },
            ],
            "validation": {"status": "warning", "problems": []},
            "limits": {"responsibility": "test", "boundaries": []},
        }
        original = json.loads(json.dumps(doc))
        out1 = project(doc, limit=None, max_bytes=None)
        out2 = project(doc, limit=None, max_bytes=None)
        self.assertEqual(doc, original)
        self.assertEqual(out1, out2)
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out1))
        self.assertEqual(out1["loc"], "Source/A.cpp:10-12")

    def test_node_locations_follow_node_kind(self) -> None:
        self.assertEqual(
            from_node({"kind": "config_declaration", "canonical_key": "p|config_declaration|Config/A.ini|13|Section|Key"}),
            "Config/A.ini:13",
        )
        self.assertEqual(
            from_node({"kind": "config_section", "canonical_key": "p|config_section|Config/A.ini|Section"}),
            "Config/A.ini",
        )
        self.assertIsNone(from_node({"kind": "config_key", "canonical_key": "p|config_key|Section|Key"}))
        self.assertEqual(
            from_node({"kind": "cxx_function", "canonical_key": "p|cxx_function|Source/A.cpp|U::F"}),
            "Source/A.cpp",
        )
        self.assertEqual(
            from_node({"kind": "cxx_function", "canonical_key": "p|cxx_function|U::F|Source/A.cpp:4244"}),
            "Source/A.cpp",
        )
        self.assertEqual(
            from_node({"kind": "primary_asset_rule", "canonical_key": "p|primary_asset_rule|config|Map|Config/G.ini|59"}),
            "Config/G.ini:59",
        )

    def test_location_helpers(self) -> None:
        self.assertEqual(from_evidence({"path": "A.cpp", "line": 3}), "A.cpp:3")
        self.assertEqual(
            from_canonical_key(
                "proj|cxx_function|Foo::Bar|Source/Foo.cpp:4244"
            ),
            "Source/Foo.cpp",
        )

    def test_neighbors_projection_keeps_candidate_why(self) -> None:
        doc = {
            "schema_version": "ue_query_knowledge_graph",
            "operation": "neighbors",
            "result": {
                "center_ids": ["node:aaaa"],
                "nodes": [
                    {
                        "node_id": "node:aaaa",
                        "kind": "cxx_function",
                        "name": "EquipItem",
                        "canonical_key": "p|cxx_function|U::EquipItem|Source/E.cpp:100",
                        "properties": {"qualified_name": "U::EquipItem"},
                        "distance": 0,
                    },
                    {
                        "node_id": "node:bbbb",
                        "kind": "cxx_function",
                        "name": "OnEquipped",
                        "canonical_key": "p|cxx_function|V::OnEquipped|Source/V.cpp:50",
                        "properties": {"qualified_name": "V::OnEquipped"},
                        "distance": 1,
                    },
                ],
                "relations": [
                    {
                        "relation_id": "relation:1",
                        "source_id": "node:aaaa",
                        "target_id": "node:bbbb",
                        "kind": "CALLS_FUNCTION",
                        "certainty": "candidate",
                        "properties": {"resolution_reasons": ["virtual_dispatch"]},
                    }
                ],
            },
            "validation": {"status": "ok", "problems": []},
        }
        out = project(doc, limit=None, max_bytes=None)
        self.assertEqual(out["edges"][0]["certainty"], "candidate")
        self.assertEqual(out["edges"][0]["why"], ["virtual_dispatch"])
        self.assertEqual(out["nodes"][0]["at"], "Source/E.cpp")
        nodes = out["nodes"]
        self.assertEqual(nodes[out["edges"][0]["from"]]["at"], "Source/E.cpp")
        self.assertEqual(nodes[out["edges"][0]["to"]]["at"], "Source/V.cpp")
        self.assertEqual(nodes[out["edges"][0]["to"]]["name"], "V::OnEquipped")
        self.assertEqual(out["edges"][0]["kind"], "CALLS_FUNCTION")
        self.assertNotIn("edge", out["edges"][0])


class CompactInspectEvidenceTests(unittest.TestCase):
    @staticmethod
    def _doc(operation: str, result: dict) -> dict:
        return {
            "schema_version": "ue_query_knowledge_graph",
            "operation": operation,
            "result": result,
            "validation": {"status": "ok", "problems": []},
        }

    def test_evidence_keeps_relation_names_kind_and_line(self) -> None:
        doc = _load(FIXTURES / "q_evid.json")
        out = project(doc, limit=None, max_bytes=None)
        self.assertEqual(out["op"], "evidence")
        nodes = out["nodes"]
        self.assertEqual(
            [n["name"] for n in nodes],
            [
                "ULyraEquipmentManagerComponent::EquipItem",
                "ULyraEquipmentInstance::OnEquipped",
            ],
        )
        rel = out["relations"][0]
        self.assertEqual(nodes[rel["from"]]["id"], doc["result"]["relations"][0]["source_id"])
        self.assertEqual(nodes[rel["to"]]["id"], doc["result"]["relations"][0]["target_id"])
        self.assertEqual(rel["kind"], "CALLS_FUNCTION")
        self.assertEqual(rel["certainty"], "candidate")
        self.assertEqual(rel["why"], ["virtual_dispatch"])
        self.assertEqual(
            out["evidence"][0]["at"],
            "Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp:156",
        )
        self.assertNotIn("producer", dumps(out))
        self.assertEqual(primary_fact_certainties(doc), primary_projected_certainties(out))

    def test_inspect_keeps_entity_degree_and_reports_folded_relations(self) -> None:
        doc = _load(FIXTURES / "q_inspect.json")
        out = project(doc, limit=None, max_bytes=None)
        self.assertEqual(out["op"], "inspect")
        ent = out["entities"][0]
        self.assertEqual(ent["nodes"][0]["name"], "ULyraEquipmentManagerComponent::EquipItem")
        self.assertEqual(ent["nodes"][0]["at"], "Source/LyraGame/Equipment/LyraEquipmentManagerComponent.cpp")
        self.assertEqual(ent["degree"], {"incoming": 1, "outgoing": 2, "total": 3})
        # The source inspect folds CALLS_FUNCTION for functions; the fold stays visible.
        self.assertEqual(ent["relations_not_shown"], 3)

    def test_inspect_relations_use_node_indexes_and_keep_evidence_ids(self) -> None:
        doc = self._doc(
            "inspect",
            {
                "entities": {
                    "node:c": {
                        "entity": {
                            "node_id": "node:c",
                            "kind": "cxx_class",
                            "name": "UCam",
                            "canonical_key": "p|cxx_class|UCam",
                            "properties": {"qualified_name": "UCam"},
                        },
                        "neighbors": [
                            {
                                "node_id": "node:a",
                                "kind": "cxx_class",
                                "name": "AChar",
                                "canonical_key": "p|cxx_class|AChar",
                                "properties": {"qualified_name": "AChar"},
                            }
                        ],
                        "relations": [
                            {
                                "relation_id": "relation:1",
                                "source_id": "node:a",
                                "target_id": "node:c",
                                "kind": "USES_TYPE",
                                "certainty": "confirmed",
                                "evidence_ids": ["evidence:1"],
                            }
                        ],
                        "degree": {"incoming": 1, "outgoing": 0, "total": 1},
                    }
                }
            },
        )
        out = project(doc, limit=None, max_bytes=None)
        ent = out["entities"][0]
        self.assertEqual([n["id"] for n in ent["nodes"]], ["node:c", "node:a"])
        rel = ent["relations"][0]
        self.assertEqual((rel["from"], rel["to"]), (1, 0))
        self.assertEqual(rel["kind"], "USES_TYPE")
        self.assertEqual(rel["evidence_ids"], ["evidence:1"])
        self.assertNotIn("relations_not_shown", ent)


if __name__ == "__main__":
    unittest.main()
