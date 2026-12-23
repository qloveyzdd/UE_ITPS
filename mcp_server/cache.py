"""Fingerprint-based analysis and graph cache (design 3.9, 5.1).

Default directory: Windows %%LOCALAPPDATA%%/ue-itps/cache, macOS
~/Library/Caches/ue-itps, Linux $XDG_CACHE_HOME/ue-itps or ~/.cache/ue-itps.
`--cache-dir` overrides; `--no-disk-cache` keeps only the in-memory layer.
Entries invalidate when the fingerprint of their source inputs changes.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping


def default_cache_dir() -> Path:
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "ue-itps" / "cache"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "ue-itps"
    xdg = os.environ.get("XDG_CACHE_HOME")
    if xdg:
        return Path(xdg) / "ue-itps"
    return Path.home() / ".cache" / "ue-itps"


def _norm_path(path: Path | str) -> str:
    return str(path).replace("\\", "/")


def fingerprint_paths(paths: Iterable[Path | str]) -> str:
    """Stable fingerprint of path + size + mtime_ns for each existing file."""
    digest = hashlib.sha256()
    items: list[tuple[str, int, int]] = []
    for raw in paths:
        path = Path(raw)
        try:
            st = path.stat()
        except OSError:
            items.append((_norm_path(path), -1, -1))
            continue
        items.append((_norm_path(path.resolve()), int(st.st_size), int(getattr(st, "st_mtime_ns", int(st.st_mtime * 1_000_000_000)))))
    for text, size, mtime in sorted(items):
        digest.update(text.encode("utf-8", errors="replace"))
        digest.update(b"\0")
        digest.update(str(size).encode("ascii"))
        digest.update(b"\0")
        digest.update(str(mtime).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


_UNSAFE_FILE_CHARS = frozenset('<>:"/\\|?*')


def _safe_file_stem(value: str) -> str:
    """Map a cache key to a file name stem that is valid on Windows too.

    graph_id values look like ``graph:<hex>``; on Windows ``:`` starts an NTFS
    alternate data stream, so the write failed with WinError 87. Unsafe
    characters become ``_<hex>_``; keys that are already safe (hex
    fingerprints) are unchanged, so existing cache files keep working.
    """
    text = str(value)
    out: list[str] = []
    for ch in text:
        if ch in _UNSAFE_FILE_CHARS or ord(ch) < 32:
            out.append(f"_{ord(ch):02x}_")
        else:
            out.append(ch)
    stem = "".join(out)
    if stem != text and stem.endswith((".", " ")):
        stem += "_"
    return stem or "_"


def fingerprint_payload(payload: Any) -> str:
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def project_cache_key(project_file: Path) -> str:
    resolved = _norm_path(project_file.resolve())
    return hashlib.sha1(resolved.encode("utf-8")).hexdigest()[:16]


@dataclass
class CacheStats:
    """Counters used to show that a hit skipped re-parsing."""

    hits: int = 0
    misses: int = 0
    stores: int = 0
    parse_calls: dict[str, int] = field(default_factory=dict)

    def record_parse(self, kind: str) -> None:
        self.parse_calls[kind] = self.parse_calls.get(kind, 0) + 1

    def as_dict(self) -> dict[str, Any]:
        return {
            "hits": self.hits,
            "misses": self.misses,
            "stores": self.stores,
            "parse_calls": dict(self.parse_calls),
        }


@dataclass
class CacheEntry:
    kind: str
    fingerprint: str
    document: dict[str, Any]
    stored_at: float
    source: str  # "memory" | "disk" | "fresh"


class AnalysisCache:
    """Process-wide memory cache plus optional disk persistence."""

    def __init__(
        self,
        cache_dir: Path | None = None,
        *,
        disk: bool = True,
    ) -> None:
        self.disk = disk
        self.cache_dir = (cache_dir or default_cache_dir()).expanduser().resolve()
        self._memory: dict[str, CacheEntry] = {}
        self._lock = threading.RLock()
        self.stats = CacheStats()
        self._latest_graph: dict[str, str] = {}  # project_key -> graph_id

    def _disk_path(self, kind: str, project_key: str, fingerprint: str) -> Path:
        return self.cache_dir / kind / project_key / f"{_safe_file_stem(fingerprint)}.json"

    def _legacy_disk_path(self, kind: str, project_key: str, fingerprint: str) -> Path:
        """Pre-fix file name (kept readable on platforms where it was valid)."""
        return self.cache_dir / kind / project_key / f"{fingerprint}.json"

    def _latest_path(self, project_key: str) -> Path:
        return self.cache_dir / "graphs" / project_key / "latest.json"

    def get(self, kind: str, project_key: str, fingerprint: str) -> CacheEntry | None:
        key = f"{kind}:{project_key}:{fingerprint}"
        with self._lock:
            entry = self._memory.get(key)
            if entry is not None:
                self.stats.hits += 1
                return CacheEntry(
                    kind=entry.kind,
                    fingerprint=entry.fingerprint,
                    document=entry.document,
                    stored_at=entry.stored_at,
                    source="memory",
                )
            if not self.disk:
                self.stats.misses += 1
                return None
            path = self._disk_path(kind, project_key, fingerprint)
            if not path.is_file():
                legacy = self._legacy_disk_path(kind, project_key, fingerprint)
                if legacy != path and legacy.is_file():
                    path = legacy
            if not path.is_file():
                self.stats.misses += 1
                return None
            try:
                document = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                self.stats.misses += 1
                return None
            entry = CacheEntry(
                kind=kind,
                fingerprint=fingerprint,
                document=document,
                stored_at=path.stat().st_mtime,
                source="disk",
            )
            self._memory[key] = entry
            self.stats.hits += 1
            return entry

    def put(
        self,
        kind: str,
        project_key: str,
        fingerprint: str,
        document: Mapping[str, Any],
    ) -> CacheEntry:
        entry = CacheEntry(
            kind=kind,
            fingerprint=fingerprint,
            document=dict(document),
            stored_at=time.time(),
            source="fresh",
        )
        key = f"{kind}:{project_key}:{fingerprint}"
        with self._lock:
            self._memory[key] = entry
            self.stats.stores += 1
            if self.disk:
                path = self._disk_path(kind, project_key, fingerprint)
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_suffix(".tmp")
                tmp.write_text(
                    json.dumps(entry.document, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                tmp.replace(path)
        return entry

    def get_or_build(
        self,
        kind: str,
        project_key: str,
        fingerprint: str,
        builder: Callable[[], dict[str, Any]],
    ) -> tuple[dict[str, Any], CacheEntry]:
        cached = self.get(kind, project_key, fingerprint)
        if cached is not None:
            return cached.document, cached
        self.stats.record_parse(kind)
        document = builder()
        entry = self.put(kind, project_key, fingerprint, document)
        return entry.document, entry

    def remember_graph(self, project_key: str, graph_id: str, document: Mapping[str, Any], fingerprint: str) -> None:
        self.put("graphs", project_key, fingerprint, document)
        # Also index by graph_id for direct lookup.
        self.put("graphs_by_id", project_key, graph_id, {
            "graph_id": graph_id,
            "fingerprint": fingerprint,
            "document": dict(document),
        })
        with self._lock:
            self._latest_graph[project_key] = graph_id
            if self.disk:
                latest = self._latest_path(project_key)
                latest.parent.mkdir(parents=True, exist_ok=True)
                latest.write_text(
                    json.dumps(
                        {"graph_id": graph_id, "fingerprint": fingerprint},
                        ensure_ascii=False,
                        indent=2,
                    )
                    + "\n",
                    encoding="utf-8",
                )

    def latest_graph_id(self, project_key: str) -> str | None:
        with self._lock:
            if project_key in self._latest_graph:
                return self._latest_graph[project_key]
        if not self.disk:
            return None
        latest = self._latest_path(project_key)
        if not latest.is_file():
            return None
        try:
            payload = json.loads(latest.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        graph_id = payload.get("graph_id")
        if isinstance(graph_id, str) and graph_id:
            with self._lock:
                self._latest_graph[project_key] = graph_id
            return graph_id
        return None

    def load_graph(self, project_key: str, graph_id: str) -> dict[str, Any] | None:
        entry = self.get("graphs_by_id", project_key, graph_id)
        if entry is None:
            return None
        document = entry.document.get("document")
        return document if isinstance(document, dict) else None

    def clear_memory(self) -> None:
        with self._lock:
            self._memory.clear()
