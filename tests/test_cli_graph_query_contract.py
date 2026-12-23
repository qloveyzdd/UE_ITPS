"""CLI knowledge-graph query contract and MCP-only graph enrichment.

Design section 7: existing CLI arguments, output fields and formatting stay
unchanged. The shared implementation edittools/knowledge_query/graph_query.py
is used by the CLI, so MCP-only behaviour (uncertainty relation filter,
endpoint nodes, wider evidence expansion) must live in mcp_server.
"""
from __future__ import annotations

import json
import os
import subprocess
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

LYRA_ROOT = Path(os.environ.get("UE_ITPS_LYRA_ROOT", "/workspace/ue_itps_eval/lyra/Rimor4"))
LYRA = LYRA_ROOT / "LyraStarterGame.uproject"
M5_CACHE = Path(os.environ.get("UE_ITPS_M5_CACHE", "/workspace/ue_itps_m5/cache"))
GRAPH_CACHE = M5_CACHE / "graphs_by_id" / "2afbb117cd7e739c" / "graph_3a_0e0f5ce313a7.json"
CLI = ROOT / "edittools" / "knowledge_query" / "ue_query_knowledge_graph.py"


def _cached_graph_document() -> dict | None:
    if GRAPH_CACHE.is_file():
        return json.loads(GRAPH_CACHE.read_text(encoding="utf-8"))["document"]
    return None


@unittest.skipUnless(_cached_graph_document() is not None, "cached Lyra 5.7 knowledge graph required")
class CliGraphQueryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.graph_path = Path(cls._tmp.name) / "graph.json"
        cls.graph_path.write_text(
            json.dumps(_cached_graph_document(), ensure_ascii=False), encoding="utf-8"
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def cli(self, *args: str) -> tuple[dict, str]:
        proc = subprocess.run(
            [sys.executable, str(CLI), "--input", str(self.graph_path), *args],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout), proc.stdout

    def test_uncertainty_cli_ignores_relation_filter(self) -> None:
        base, _ = self.cli("--operation", "uncertainty", "--certainty", "unresolved")
        filtered, _ = self.cli(
            "--operation", "uncertainty", "--relation", "CALLS_FUNCTION", "--certainty", "unresolved"
        )
        self.assertEqual(filtered["result"]["relations"], base["result"]["relations"])
        self.assertEqual(filtered["result"]["nodes"], base["result"]["nodes"])
        self.assertEqual(filtered["result"]["nodes"], [])
        self.assertEqual(
            sorted({r["kind"] for r in base["result"]["relations"]}),
            ["PUBLISHES_EVENT", "SUBSCRIBES_EVENT", "UNSUBSCRIBES_EVENT"],
        )

    def test_uncertainty_cli_default_lists_no_endpoint_nodes(self) -> None:
        doc, text = self.cli("--operation", "uncertainty")
        self.assertEqual(doc["result"]["nodes"], [])
        self.assertEqual(len(doc["result"]["relations"]), 120)
        # indent=2 formatting is part of the CLI contract.
        self.assertEqual(text.rstrip("\n"), json.dumps(doc, indent=2, ensure_ascii=False))

    def test_evidence_cli_node_select_keeps_display_relation_kinds(self) -> None:
        doc, _ = self.cli("--operation", "evidence", "--select", "GiveToAbilitySystem")
        self.assertEqual(len(doc["result"]["nodes"]), 1)
        self.assertEqual(doc["result"]["relations"], [])
        self.assertEqual(doc["result"]["evidence"], [])

    def test_mcp_cli_format_matches_cli_and_compact_keeps_mcp_fixes(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra 5.7 mirror required")
        from mcp_server.context import ServerConfig
        from mcp_server.paths import AllowRoots
        from mcp_server.tools.graph_query import run_graph_query

        cfg = ServerConfig(project=LYRA, cache_dir=M5_CACHE, allow_roots=AllowRoots([LYRA_ROOT]))
        graph_id = "graph:0e0f5ce313a7"

        # The MCP document (returned by format="cli") stays equal to the CLI result.
        cli_unc, _ = self.cli(
            "--operation", "uncertainty", "--relation", "CALLS_FUNCTION", "--certainty", "unresolved"
        )
        out = run_graph_query(
            cfg, graph_id=graph_id, operation="uncertainty",
            relation="CALLS_FUNCTION", certainty="unresolved",
        )
        self.assertEqual(out.document["result"], cli_unc["result"])

        cli_ev, _ = self.cli("--operation", "evidence", "--select", "GiveToAbilitySystem")
        out_ev = run_graph_query(cfg, graph_id=graph_id, operation="evidence", select="GiveToAbilitySystem")
        self.assertEqual(out_ev.document["result"], cli_ev["result"])

        # Compact MCP output applies the relation filter.
        self.assertEqual(out.compact.get("relations", []), [])
        self.assertIn("no uncertain relations matched", out.compact.get("hint") or "")
        pub = run_graph_query(
            cfg, graph_id=graph_id, operation="uncertainty",
            relation="PUBLISHES_EVENT", certainty="unresolved",
        )
        rels = pub.compact.get("relations") or []
        self.assertEqual(len(rels), 5)
        self.assertTrue(all(r["kind"] == "PUBLISHES_EVENT" for r in rels))
        self.assertTrue(all(r.get("from_name") and r.get("to_name") for r in rels))

        # Compact MCP evidence expands CALLS_FUNCTION for a node selector.
        ats = {e.get("at") for e in out_ev.compact.get("evidence") or []}
        self.assertIn("Source/LyraGame/Player/LyraPlayerState.cpp:207", ats)
        self.assertIn("Source/LyraGame/GameFeatures/GameFeatureAction_AddAbilities.cpp:219", ats)


if __name__ == "__main__":
    unittest.main()
