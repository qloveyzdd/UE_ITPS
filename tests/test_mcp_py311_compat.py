"""Regression: every shipped module must parse and import on Python 3.11+.

An f-string that reused its own quote inside the expression braces parsed on
3.12+ but raised SyntaxError on 3.11, so `python -m mcp_server` could not
start on the minimum supported interpreter.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import pkgutil
import sys
import unittest
from pathlib import Path

from tests.support import ROOT

HAS_MCP = importlib.util.find_spec("mcp") is not None

SOURCE_DIRS = (
    "mcp_server",
    "compact",
    "edittools",
    "sourcetools",
    "information_pool",
    "show",
    "tests",
)


def _python_files():
    for name in SOURCE_DIRS:
        folder = ROOT / name
        if not folder.is_dir():
            continue
        for path in sorted(folder.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            yield path


class Python311SyntaxTests(unittest.TestCase):
    def test_all_sources_parse_with_python_311_grammar(self) -> None:
        failures = []
        count = 0
        for path in _python_files():
            count += 1
            try:
                ast.parse(
                    path.read_text(encoding="utf-8"),
                    str(path),
                    feature_version=(3, 11),
                )
            except SyntaxError as exc:
                failures.append(f"{path.relative_to(ROOT)}:{exc.lineno}: {exc.msg}")
        self.assertGreater(count, 0)
        self.assertEqual(failures, [])

    def test_mcp_server_package_imports(self) -> None:
        if not HAS_MCP:
            self.skipTest("mcp package not installed")
        for name in ("mcp_server", "mcp_server.server", "mcp_server.__main__"):
            with self.subTest(module=name):
                importlib.import_module(name)
        import mcp_server.tools as tools

        for info in pkgutil.iter_modules(tools.__path__):
            with self.subTest(module="mcp_server.tools." + info.name):
                importlib.import_module("mcp_server.tools." + info.name)

    def test_mcp_server_stdio_starts_and_lists_tools(self) -> None:
        if not HAS_MCP:
            self.skipTest("mcp package not installed")
        import asyncio
        import tempfile

        from mcp import Client
        from mcp.client.stdio import StdioServerParameters

        async def scenario(tmp: str):
            params = StdioServerParameters(
                command=sys.executable,
                args=["-m", "mcp_server", "--cache-dir", tmp, "--no-disk-cache"],
                cwd=str(ROOT),
            )
            async with Client(params) as client:
                tools = await client.list_tools()
                return sorted(t.name for t in tools.tools)

        with tempfile.TemporaryDirectory() as tmp:
            names = asyncio.run(scenario(tmp))
        self.assertIn("ue_editor_assets", names)
        self.assertIn("ue_references", names)

    def test_unknown_reference_kind_message_unchanged(self) -> None:
        from mcp_server.errors import ToolInputError
        from mcp_server.tools.references import run_references

        import json
        import tempfile

        from mcp_server.context import ServerConfig
        from mcp_server.paths import AllowRoots

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            project = folder / "Demo.uproject"
            project.write_text(json.dumps({"FileVersion": 3, "EngineAssociation": "5.6"}), encoding="utf-8")
            config = ServerConfig(
                project=project,
                cache_dir=folder / "cache",
                no_disk_cache=True,
                allow_roots=AllowRoots([folder]),
            )
            with self.assertRaises(ToolInputError) as ctx:
                run_references(config, kinds=["not_a_kind", "other"])
        self.assertIn("unknown kinds: not_a_kind, other", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
