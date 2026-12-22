"""python -m mcp_server [--project X.uproject] [--cache-dir DIR] [--allow-root DIR] [--no-disk-cache]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .cache import default_cache_dir
from .paths import AllowRoots, install_import_paths

install_import_paths()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m mcp_server",
        description="UE_ITPS stdio MCP server (read-only toward the project).",
    )
    parser.add_argument("--project", metavar="X.uproject", help="default .uproject for tool calls")
    parser.add_argument(
        "--cache-dir",
        metavar="DIR",
        help="cache directory for graph and analysis results (default: user cache dir)",
    )
    parser.add_argument(
        "--no-disk-cache",
        action="store_true",
        help="disable disk cache; keep only in-memory cache for this process",
    )
    parser.add_argument(
        "--allow-root",
        metavar="DIR",
        action="append",
        help="directory that path arguments must stay inside (default: --project directory)",
    )
    return parser


def config_from_args(args: argparse.Namespace):
    from .context import ServerConfig

    project: Path | None = None
    if args.project:
        project = Path(args.project).expanduser().resolve()
        if not project.is_file() or project.suffix.casefold() != ".uproject":
            raise SystemExit(f"--project must be an existing .uproject file: {project}")
    roots: list[Path] = []
    if args.allow_root:
        for item in args.allow_root:
            root = Path(item).expanduser().resolve()
            if not root.is_dir():
                raise SystemExit(f"--allow-root must be an existing directory: {root}")
            roots.append(root)
    elif project is not None:
        roots.append(project.parent)
    if args.cache_dir:
        cache_dir = Path(args.cache_dir).expanduser().resolve()
    else:
        cache_dir = default_cache_dir()
    return ServerConfig(
        project=project,
        cache_dir=cache_dir,
        no_disk_cache=bool(args.no_disk_cache),
        allow_roots=AllowRoots(roots),
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = config_from_args(args)
    try:
        from .server import create_server
    except ImportError as exc:
        print(
            f"mcp_server failed to import its dependencies ({exc}); "
            "install it with: pip install -r requirements-mcp.txt",
            file=sys.stderr,
        )
        return 2
    # stdout carries the MCP protocol; logs go to stderr.
    create_server(config).run("stdio")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
