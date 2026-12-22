"""M3 MCP graph tools tests (design 3.2-3.5, 3.8, 3.9, 5.5)."""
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

from mcp_server.analysis import (  # noqa: E402
    fingerprint_config,
    fingerprint_cxx,
    fingerprint_messages,
    get_cache,
    project_cache_key,
)
from mcp_server.cache import AnalysisCache, fingerprint_paths  # noqa: E402
from mcp_server.context import ServerConfig  # noqa: E402
from mcp_server.errors import ToolInputError  # noqa: E402
from mcp_server.paths import AllowRoots  # noqa: E402
from mcp_server.tools.graph_build import run_graph_build  # noqa: E402
from mcp_server.tools.graph_query import run_graph_query  # noqa: E402
from mcp_server.tools.message_flow import run_message_flow  # noqa: E402
from mcp_server.tools.references import run_references  # noqa: E402
from mcp_server.tools.symbol import run_symbol  # noqa: E402

LYRA_ROOT = Path(os.environ.get("UE_ITPS_LYRA_ROOT", "/workspace/ue_itps_eval/lyra/Rimor4"))
LYRA = LYRA_ROOT / "LyraStarterGame.uproject"
EVAL_OUT = Path(os.environ.get("UE_ITPS_EVAL_OUT", "/workspace/ue_itps_eval/out"))
HAS_MCP = importlib.util.find_spec("mcp") is not None


def _config(project: Path | None, roots: list[Path], cache_dir: Path | None = None) -> ServerConfig:
    return ServerConfig(project=project, cache_dir=cache_dir, allow_roots=AllowRoots(roots))


def _seed_lyra_cache(cache_dir: Path) -> None:
    if not LYRA.is_file() or not EVAL_OUT.is_dir():
        return
    cache = AnalysisCache(cache_dir=cache_dir, disk=True)
    key = project_cache_key(LYRA)
    mapping = {
        "cxx_dependencies": ("ue_analyze_cxx_dependencies.json", fingerprint_cxx(LYRA)),
        "config": ("ue_scan_config_graph.json", fingerprint_config(LYRA)),
        "cxx_messages": ("ue_scan_cxx_gameplay_messages.json", fingerprint_messages(LYRA)),
    }
    for kind, (name, fp) in mapping.items():
        path = EVAL_OUT / name
        if path.is_file():
            cache.put(kind, key, fp, json.loads(path.read_text(encoding="utf-8")))


def _bytes(payload: dict) -> int:
    return len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


class GraphToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m3_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cache_dir = self.tmp / "cache"

    def test_cache_hit_skips_parse_and_invalidates_on_change(self) -> None:
        cfg = _config(None, [self.tmp], cache_dir=self.cache_dir)
        cache = get_cache(cfg)
        key = "demo"
        path = self.tmp / "sample.cpp"
        path.write_text('int main() { return 0; }\n', encoding='utf-8')
        fp1 = fingerprint_paths([path])
        parses = {"n": 0}

        def builder():
            parses["n"] += 1
            return {"schema_version": "demo", "value": parses["n"]}

        _doc1, entry1 = cache.get_or_build("demo", key, fp1, builder)
        self.assertEqual(parses["n"], 1)
        self.assertEqual(entry1.source, "fresh")
        _doc2, entry2 = cache.get_or_build("demo", key, fp1, builder)
        self.assertEqual(parses["n"], 1)
        self.assertIn(entry2.source, {"memory", "disk"})
        path.write_text('int main() { return 11; }\n' + ('//pad' * 200) + '\n', encoding='utf-8')
        fp2 = fingerprint_paths([path])
        self.assertNotEqual(fp1, fp2)
        doc3, entry3 = cache.get_or_build("demo", key, fp2, builder)
        self.assertEqual(parses["n"], 2)
        self.assertEqual(entry3.source, "fresh")
        self.assertEqual(doc3["value"], 2)
        self.assertEqual(cache.stats.parse_calls.get("demo"), 2)

    def test_graph_build_query_flow_on_lyra(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        if not (EVAL_OUT / "ue_analyze_cxx_dependencies.json").is_file():
            self.skipTest("eval analysis JSON missing")
        _seed_lyra_cache(self.cache_dir)
        cfg = _config(LYRA, [LYRA_ROOT], cache_dir=self.cache_dir)
        built = run_graph_build(cfg)
        self.assertEqual(built.compact.get("tool"), "ue_graph_build")
        self.assertIn("graph_id", built.compact)
        self.assertLessEqual(_bytes(built.compact), 8192)
        graph_id = built.compact["graph_id"]
        before = get_cache(cfg).stats.as_dict()
        built2 = run_graph_build(cfg)
        self.assertEqual(built2.compact["graph_id"], graph_id)
        after = get_cache(cfg).stats.as_dict()
        self.assertGreaterEqual(after["hits"], before["hits"])

        searched = run_graph_query(
            cfg, graph_id=graph_id, operation='search', query='EquipItem', kind='cxx_function'
        )
        self.assertEqual(searched.compact.get("op"), "search")
        self.assertLessEqual(_bytes(searched.compact), 8192)
        hits = searched.compact.get("hits") or []
        self.assertTrue(hits)
        center = next(
            (n for n in hits if str(n.get('name') or '').endswith('EquipItem') or str(n.get('name') or '') == 'EquipItem'),
            hits[0],
        )
        neighbors = run_graph_query(cfg, graph_id=graph_id, operation='neighbors', select=center['id'])
        self.assertEqual(neighbors.compact.get("op"), "neighbors")
        self.assertLessEqual(_bytes(neighbors.compact), 8192)
        rels = neighbors.compact.get("edges") or neighbors.compact.get("relations") or []
        self.assertTrue(rels)
        evidence = run_graph_query(cfg, graph_id=graph_id, operation='evidence', select=rels[0].get('rel_id'))
        self.assertEqual(evidence.compact.get("op"), "evidence")
        self.assertTrue(evidence.compact.get("evidence") or evidence.compact.get("relations"))
        self.assertLessEqual(_bytes(evidence.compact), 8192)

    def test_symbol_one_and_many(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        if not (EVAL_OUT / "ue_analyze_cxx_dependencies.json").is_file():
            self.skipTest("eval analysis JSON missing")
        _seed_lyra_cache(self.cache_dir)
        cfg = _config(LYRA, [LYRA_ROOT], cache_dir=self.cache_dir)
        many = run_symbol(cfg, symbol='EndPlay', kind='function')
        self.assertIn("candidates", many.compact)
        self.assertGreater(many.compact.get("candidate_count", 0), 1)
        self.assertIn("no silent choice", str(many.compact.get("note") or "").casefold())
        one = run_symbol(cfg, symbol='ULyraEquipmentManagerComponent::EquipItem', kind='function')
        self.assertEqual(one.compact.get("definition_count"), 1)
        definition = one.compact["definitions"][0]
        self.assertIn("ULyraEquipmentManagerComponent::EquipItem", definition.get("name"))
        self.assertRegex(str(definition.get("at") or ""), r"\.cpp:\d+$")

    def test_references_and_messages_byte_budget(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        if not (EVAL_OUT / "ue_analyze_cxx_dependencies.json").is_file():
            self.skipTest("eval analysis JSON missing")
        _seed_lyra_cache(self.cache_dir)
        cfg = _config(LYRA, [LYRA_ROOT], cache_dir=self.cache_dir)
        summary = run_references(cfg).compact
        self.assertIn("summary", summary)
        self.assertLessEqual(_bytes(summary), 8192)
        edges = run_references(cfg, symbol='ULyraEquipmentManagerComponent::EquipItem').compact
        self.assertTrue(edges.get("edges"))
        for edge in edges["edges"]:
            self.assertTrue(edge.get("at"))
        self.assertLessEqual(_bytes(edges), 8192)
        messages = run_message_flow(cfg, channel='Lyra.AddNotification').compact
        self.assertEqual(messages.get("tool"), "ue_message_flow")
        self.assertLessEqual(_bytes(messages), 8192)

    def test_editor_unavailable_and_allow_root(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        cfg = _config(LYRA, [LYRA_ROOT], cache_dir=self.cache_dir)
        with self.assertRaises(ToolInputError) as ctx:
            run_graph_build(cfg, editor='live')
        self.assertEqual(ctx.exception.code, "editor-unavailable")
        with self.assertRaises(ToolInputError) as ctx2:
            run_message_flow(cfg, include_editor=True)
        self.assertEqual(ctx2.exception.code, "editor-unavailable")
        with self.assertRaises(ToolInputError) as ctx3:
            run_graph_build(cfg, editor_evidence=['/tmp/not-allowed.json'])
        self.assertEqual(ctx3.exception.code, "path-outside-allow-root")


@unittest.skipUnless(HAS_MCP, 'mcp package not installed')
class M3StdioTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ue_itps_m3_stdio_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.cache_dir = self.tmp / "cache"
        if LYRA.is_file() and (EVAL_OUT / "ue_analyze_cxx_dependencies.json").is_file():
            _seed_lyra_cache(self.cache_dir)

    def test_list_tools_includes_m3(self) -> None:
        if not LYRA.is_file():
            self.skipTest("Lyra mirror missing")
        import asyncio
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        async def run() -> list[str]:
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    '-m', 'mcp_server',
                    '--project', str(LYRA),
                    '--allow-root', str(LYRA_ROOT),
                    '--cache-dir', str(self.cache_dir),
                ],
                cwd=str(ROOT),
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    return sorted(tool.name for tool in tools.tools)

        names = asyncio.run(run())
        for name in (
            'ue_graph_build', 'ue_graph_query', 'ue_references',
            'ue_message_flow', 'ue_symbol', 'ue_project_overview', 'ue_config_refs',
        ):
            self.assertIn(name, names)

