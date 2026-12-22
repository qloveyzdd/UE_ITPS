"""Repository import paths and the read-only path boundary (design 5.2, 5.6)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def install_import_paths() -> None:
    """Make the CLI library packages importable the way the CLI scripts do."""
    for entry in (REPO_ROOT, REPO_ROOT / "sourcetools", REPO_ROOT / "edittools"):
        text = str(entry)
        if text not in sys.path:
            sys.path.insert(0, text)


class PathOutsideAllowRoot(ValueError):
    def __init__(self, path: Path, roots: tuple[Path, ...]) -> None:
        super().__init__(f"path is outside the allowed root: {path}")
        self.path = path
        self.roots = roots


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def is_within(path: Path, root: Path) -> bool:
    candidate = _norm(path)
    base = _norm(root)
    try:
        return os.path.commonpath([candidate, base]) == base
    except ValueError:  # different drives on Windows
        return False


class AllowRoots:
    """Directories that every path argument must resolve inside."""

    def __init__(self, roots: list[Path] | tuple[Path, ...]) -> None:
        resolved: list[Path] = []
        for root in roots:
            item = Path(root).expanduser().resolve()
            if item not in resolved:
                resolved.append(item)
        self.roots = tuple(resolved)

    def contains(self, path: Path) -> bool:
        return any(is_within(path, root) for root in self.roots)

    def check(self, path: Path) -> Path:
        resolved = Path(path).expanduser().resolve()
        if not self.roots or not self.contains(resolved):
            raise PathOutsideAllowRoot(resolved, self.roots)
        return resolved

    def describe(self) -> list[str]:
        return [str(root).replace("\\", "/") for root in self.roots]
