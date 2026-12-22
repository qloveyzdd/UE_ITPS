"""Compact projections for trace, impact, domain, overview and compare."""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from compact import CursorStale, dumps, project, size_bytes
from compact.locations import from_node
from compact.projectors import _qn_node

ROOT = Path(__file__).resolve().parents[1]
EVAL_DESIGN = Path(os.environ.get("UE_ITPS_EVAL_DESIGN", "/workspace/ue_itps_eval/design_out"))
LYRA_ROOT = Path(os.environ.get("UE_ITPS_LYRA_ROOT", "/workspace/ue_itps_eval/lyra/Rimor4"))
LYRA = LYRA_ROOT / "LyraStarterGame.uproject"


def _doc(operation: str, result: dict) -> dict:
    return {
        "schema_version": "ue_query_knowledge_graph",
        "operation": operation,
        "result": result,
        "source_graph": {"graph_id": "graph:test"},
        "validation": {"status": "ok", "problems": []},
    }


def _node(i: int, distance: int | None = None, kind: str = "cxx_function") -> dict:
    node = {
        "node_id": f"node:{i:03d}",
        "kind": kind,
        "name": f"Fn{i}",
        "canonical_key": f"p|cxx_function|UThing::Fn{i}|Source/Thing/Thing{i % 3}.cpp:{100 + i}",
        "properties": {"qualified_name": f"UThing::Fn{i}"},
    }
    if distance is not None:
        node["distance"] = distance
    return node


def _rel(i: int, src: int, dst: int, candidate: bool = False) -> dict:
    rel = {
        "relation_id": f"relation:{i:03d}",
        "source_id": f"node:{src:03d}",
        "target_id": f"node:{dst:03d}",
        "kind": "CALLS_FUNCTION",
        "certainty": "candidate" if candidate else "confirmed",
        "properties": {"resolution_reasons": ["virtual_dispatch"]} if candidate else {},
        "evidence_ids": [f"evidence:{i:03d}"],
    }
    return rel


def _chain_result(count: int, *, direction: str = "both", truncated: bool = False) -> dict:
    """Center node:000 plus a chain of ``count`` relations."""
    nodes = [_node(0, 0)] + [_node(i + 1, i + 1) for i in range(count)]
    relations = [_rel(i, i, i + 1, candidate=(i % 4 == 0)) for i in range(count)]
    return {
        "center_ids": ["node:000"],
        "nodes": nodes,
        "relations": relations,
        "truncated": truncated,
        "depth": 3,
        "direction": direction,
    }


def _collect(doc: dict, **kw) -> tuple[list[dict], list[dict], list[dict]]:
    """Walk every page; return pages, edges (with endpoint ids) and nodes."""
    pages, edges, nodes = [], [], []
    cursor = None
    for _ in range(500):
        out = project(doc, cursor=cursor, **kw)
        pages.append(out)
        page_nodes = out.get("nodes") or []
        nodes.extend(page_nodes)
        for e in out.get("edges") or []:
            edges.append({**e, "from": page_nodes[e["from"]]["id"], "to": page_nodes[e["to"]]["id"]})
        cursor = (out.get("page") or {}).get("next_cursor")
        if not cursor:
            break
    return pages, edges, nodes


class TraceImpactProjectionTests(unittest.TestCase):
    def test_trace_lists_nodes_with_names_kinds_locations_and_distance(self) -> None:
        result = _chain_result(5)
        doc = _doc("trace", result)
        out = project(doc, limit=None)
        self.assertEqual(out["op"], "trace")
        nodes = {n["id"]: n for n in out["nodes"]}
        for src in result["nodes"]:
            got = nodes[src["node_id"]]
            self.assertEqual(got["name"], _qn_node(src))
            self.assertEqual(got["kind"], src["kind"])
            self.assertEqual(got["at"], from_node(src))
            self.assertEqual(got["distance"], src["distance"])
        self.assertEqual(out["centers"][0]["id"], "node:000")
        src_rels = {r["relation_id"]: r for r in result["relations"]}
        for e in out["edges"]:
            s = src_rels[e["rel_id"]]
            self.assertEqual(out["nodes"][e["from"]]["id"], s["source_id"])
            self.assertEqual(out["nodes"][e["to"]]["id"], s["target_id"])
            self.assertEqual(e["kind"], "CALLS_FUNCTION")
            if s["certainty"] == "candidate":
                self.assertEqual(e["certainty"], "candidate")
                self.assertEqual(e["why"], ["virtual_dispatch"])
            else:
                self.assertNotIn("certainty", e)
        self.assertEqual(out["depth"], 3)
        self.assertEqual((out["node_count"], out["relation_count"]), (6, 5))
        self.assertNotIn("source_truncated", out)

    def test_impact_keeps_incoming_direction_and_source_truncated(self) -> None:
        doc = _doc("impact", _chain_result(3, direction="incoming", truncated=True))
        out = project(doc, limit=None)
        self.assertEqual(out["op"], "impact")
        self.assertEqual(out["direction"], "incoming")
        self.assertTrue(out["source_truncated"])

    def test_isolated_center_is_listed_on_first_page_only(self) -> None:
        result = {"center_ids": ["node:000"], "nodes": [_node(0, 0)], "relations": [],
                  "truncated": False, "depth": 2, "direction": "both"}
        out = project(_doc("trace", result), limit=None)
        self.assertEqual([n["id"] for n in out["nodes"]], ["node:000"])
        self.assertEqual(out["nodes"][0]["name"], "UThing::Fn0")
        self.assertEqual(out.get("edges", []), [])

    def test_limit_pages_edges_and_rebuilds_page_local_nodes(self) -> None:
        result = _chain_result(12)
        doc = _doc("trace", result)
        pages, edges, nodes = _collect(doc, limit=5)
        self.assertEqual([len(p["edges"]) for p in pages], [5, 5, 2])
        self.assertEqual([e["rel_id"] for e in edges], [r["relation_id"] for r in result["relations"]])
        for p in pages:
            used = {i for e in p["edges"] for i in (e["from"], e["to"])}
            # Every listed node is an endpoint on this page or the center.
            self.assertTrue(used <= set(range(len(p["nodes"]))))
            for i, n in enumerate(p["nodes"]):
                self.assertTrue(i in used or n["id"] == "node:000", n)
        self.assertEqual(pages[1]["page"]["returned"], 5)

    def test_byte_budget_trims_edges_and_pages_cover_all_relations(self) -> None:
        result = _chain_result(60)
        doc = _doc("impact", result)
        full = project(doc, limit=None, max_bytes=None)
        self.assertGreater(size_bytes(dumps(full)), 2048)
        pages, edges, _ = _collect(doc, limit=None, max_bytes=2048)
        self.assertGreater(len(pages), 1)
        for p in pages:
            self.assertLessEqual(size_bytes(dumps(p)), 2048)
        self.assertEqual([e["rel_id"] for e in edges], [r["relation_id"] for r in result["relations"]])
        self.assertTrue(pages[0].get("truncated"))

    def test_stale_cursor_is_rejected(self) -> None:
        doc = _doc("trace", _chain_result(12))
        first = project(doc, limit=5)
        cursor = first["page"]["next_cursor"]
        changed = _doc("trace", _chain_result(12))
        changed["source_graph"] = {"graph_id": "graph:other"}
        with self.assertRaises(CursorStale):
            project(changed, limit=5, cursor=cursor)

    @unittest.skipUnless((EVAL_DESIGN / "q_trace.json").is_file(), "design samples missing")
    def test_lyra_samples_match_source(self) -> None:
        for name in ("q_trace", "q_impact"):
            doc = json.loads((EVAL_DESIGN / f"{name}.json").read_text(encoding="utf-8"))
            result = doc["result"]
            _, edges, nodes = _collect(doc, limit=None)
            self.assertEqual([e["rel_id"] for e in edges], [r["relation_id"] for r in result["relations"]])
            by_id = {r["relation_id"]: r for r in result["relations"]}
            for e in edges:
                self.assertEqual((e["from"], e["to"]), (by_id[e["rel_id"]]["source_id"], by_id[e["rel_id"]]["target_id"]))
            src_nodes = {n["node_id"]: n for n in result["nodes"]}
            self.assertEqual({n["id"] for n in nodes}, set(src_nodes))
            for n in nodes:
                self.assertEqual(n.get("name", ""), _qn_node(src_nodes[n["id"]]))
                self.assertEqual(n.get("at"), from_node(src_nodes[n["id"]]))


def _overview_result(featured: int = 4, matches: int | None = None) -> dict:
    result = {
        "raw_counts": {"nodes": 100, "relations": 200},
        "node_counts": {"cxx_function": 60, "cxx_class": 40},
        "relation_counts": {"CALLS_FUNCTION": 150, "USES_TYPE": 50},
        "relation_confidence_counts": {"confirmed": 180, "candidate": 20},
        "domain_counts": {"equipment": 30},
        "featured_nodes": [_node(i) for i in range(featured)],
    }
    if matches is not None:
        result["matches"] = [_node(100 + i) for i in range(matches)]
        result["match_count"] = matches
    return result


def _domain_result(systems: int = 3, cross: int = 5) -> dict:
    return {
        "systems": [
            {
                "system_id": f"sys{i}",
                "name": f"系统{i}",
                "node_count": 10 + i,
                "relation_counts": {"USES_TYPE": i + 1},
                "top_nodes": [_node(10 * i + j) for j in range(5)],
            }
            for i in range(systems)
        ],
        "cross_system_relations": [
            {"source_system": f"sys{i % systems}", "relation_kind": "USES_TYPE",
             "target_system": f"sys{(i + 1) % systems}", "count": cross - i, "relation_ids": []}
            for i in range(cross)
        ],
        "slices": {},
    }


class SummaryOperationProjectionTests(unittest.TestCase):
    def test_overview_keeps_counts_featured_nodes_and_entry_points(self) -> None:
        out = project(_doc("overview", _overview_result()), limit=None)
        self.assertEqual(out["op"], "overview")
        self.assertEqual(out["counts"], {"nodes": 100, "relations": 200})
        self.assertEqual(out["relation_certainty_counts"], {"confirmed": 180, "candidate": 20})
        self.assertEqual(out["featured"][0]["name"], "UThing::Fn0")
        self.assertEqual(out["featured"][0]["at"], "Source/Thing/Thing0.cpp")
        self.assertIn("inspect", out["next"])
        self.assertNotIn("summary", out)

    def test_overview_matches_are_paged(self) -> None:
        doc = _doc("overview", _overview_result(matches=7))
        first = project(doc, limit=3)
        self.assertEqual(len(first["matches"]), 3)
        self.assertEqual(first["match_count"], 7)
        second = project(doc, limit=3, cursor=first["page"]["next_cursor"])
        third = project(doc, limit=3, cursor=second["page"]["next_cursor"])
        ids = [m["id"] for p in (first, second, third) for m in p["matches"]]
        self.assertEqual(ids, [f"node:{100 + i:03d}" for i in range(7)])
        self.assertNotIn("next_cursor", third["page"])

    def test_overview_byte_budget_pages_featured(self) -> None:
        doc = _doc("overview", _overview_result(featured=80))
        out = project(doc, limit=None, max_bytes=2048)
        self.assertLessEqual(size_bytes(dumps(out)), 2048)
        self.assertLess(len(out["featured"]), 80)
        self.assertIn("next_cursor", out["page"])

    def test_domain_keeps_systems_and_entry_points(self) -> None:
        out = project(_doc("domain", _domain_result()), limit=None)
        self.assertEqual(out["op"], "domain")
        self.assertEqual([s["id"] for s in out["systems"]], ["sys0", "sys1", "sys2"])
        self.assertEqual(out["systems"][0]["top_node_ids"], ["node:000", "node:001", "node:002"])
        self.assertEqual(out["systems"][0]["top_nodes_total"], 5)
        self.assertEqual(len(out["cross_system"]), 5)
        self.assertIn("system", out["next"])
        full = project(_doc("domain", _domain_result()), limit=None, detail="full")
        self.assertEqual(full["systems"][0]["top_nodes"][0]["name"], "UThing::Fn0")

    def test_domain_byte_budget_marks_omissions(self) -> None:
        doc = _doc("domain", _domain_result(systems=6, cross=60))
        out = project(doc, limit=None, max_bytes=1500)
        self.assertLessEqual(size_bytes(dumps(out)), 1500)
        self.assertTrue(out.get("top_nodes_omitted"))
        self.assertEqual(len(out["systems"]), 6)
        if "cross_system_omitted" in out:
            self.assertEqual(len(out["cross_system"]) + out["cross_system_omitted"], 60)

    def test_compare_ids_only_without_lookup_and_named_with_lookup(self) -> None:
        result = {
            "left": _node(0),
            "right": _node(1),
            "shared_neighbor_ids": ["node:002"],
            "only_left_neighbor_ids": ["node:003", "node:004"],
            "only_right_neighbor_ids": ["node:005"],
            "relation_kind_counts": {"left": {"CALLS_FUNCTION": 3}, "right": {"CALLS_FUNCTION": 2}, "shared": ["CALLS_FUNCTION"]},
        }
        out = project(_doc("compare", result), limit=None)
        self.assertEqual(out["left"]["name"], "UThing::Fn0")
        self.assertEqual(out["shared_neighbors_count"], 1)
        self.assertEqual([n["id"] for n in out["neighbors"]], ["node:002", "node:003", "node:004", "node:005"])
        self.assertNotIn("name", out["neighbors"][0])

        enriched = dict(result)
        enriched["_neighbor_nodes"] = {f"node:{i:03d}": _node(i) for i in range(2, 6)}
        out = project(_doc("compare", enriched), limit=2)
        self.assertEqual(
            [(n["group"], n["id"], n["name"], n["at"]) for n in out["neighbors"]],
            [("shared_neighbors", "node:002", "UThing::Fn2", "Source/Thing/Thing2.cpp"),
             ("only_left_neighbors", "node:003", "UThing::Fn3", "Source/Thing/Thing0.cpp")],
        )
        rest = project(_doc("compare", enriched), limit=2, cursor=out["page"]["next_cursor"])
        self.assertEqual([n["id"] for n in rest["neighbors"]], ["node:004", "node:005"])
        self.assertNotIn("_neighbor_nodes", dumps(out))

    def test_compare_byte_budget_pages_neighbors(self) -> None:
        ids = [f"node:{i:03d}" for i in range(2, 90)]
        result = {
            "left": _node(0), "right": _node(1),
            "shared_neighbor_ids": ids[:40], "only_left_neighbor_ids": ids[40:70],
            "only_right_neighbor_ids": ids[70:],
            "relation_kind_counts": {},
            "_neighbor_nodes": {f"node:{i:03d}": _node(i) for i in range(2, 90)},
        }
        doc = _doc("compare", result)
        got, cursor = [], None
        pages = 0
        for _ in range(50):
            out = project(doc, limit=None, max_bytes=2048, cursor=cursor)
            pages += 1
            self.assertLessEqual(size_bytes(dumps(out)), 2048)
            got.extend(n["id"] for n in out["neighbors"])
            cursor = out["page"].get("next_cursor")
            if not cursor:
                break
        self.assertGreater(pages, 1)
        self.assertEqual(got, ids)


@unittest.skipUnless(LYRA.is_file(), "Lyra mirror missing")
class GraphQueryToolDirectionTests(unittest.TestCase):
    """MCP tool layer keeps the default direction and the original CLI document."""

    @classmethod
    def setUpClass(cls) -> None:
        import sys
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from mcp_server.context import ServerConfig
        from mcp_server.paths import AllowRoots
        from mcp_server.tools.graph_build import run_graph_build

        cls.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_trace_proj_"))
        eval_out = Path(os.environ.get("UE_ITPS_EVAL_OUT", "/workspace/ue_itps_eval/out"))
        from tests.test_mcp_m3 import _seed_lyra_cache
        if (eval_out / "ue_analyze_cxx_dependencies.json").is_file():
            _seed_lyra_cache(cls.tmp / "cache")
        cls.cfg = ServerConfig(project=LYRA, cache_dir=cls.tmp / "cache", allow_roots=AllowRoots([LYRA_ROOT]))
        cls.gid = run_graph_build(cls.cfg).compact["graph_id"]

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.tmp, True)

    def test_default_direction_both_is_kept_and_cli_document_unchanged(self) -> None:
        from mcp_server.tools.graph_query import run_graph_query

        select = "ULyraEquipmentManagerComponent::EquipItem"
        for op in ("trace", "impact"):
            out = run_graph_query(self.cfg, graph_id=self.gid, operation=op, select=select, depth=2)
            self.assertEqual(out.compact.get("direction"), out.document["result"]["direction"])
            self.assertTrue(out.compact["nodes"])
            self.assertTrue(all("name" in n for n in out.compact["nodes"]))
        cmp_ = run_graph_query(
            self.cfg, graph_id=self.gid, operation="compare",
            select=["ULyraEquipmentManagerComponent::EquipItem", "ULyraEquipmentInstance::OnEquipped"],
        )
        self.assertNotIn("_neighbor_nodes", cmp_.document["result"])
        for n in cmp_.compact.get("neighbors") or []:
            self.assertIn("name", n)
