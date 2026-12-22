"""Shared analysis helpers: fingerprints, cached dependency/config/message docs."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Iterable

from .paths import install_import_paths

install_import_paths()

from ue_editor_tools.config_graph import scan_config_graph
from ue_editor_tools.contracts import result_document as editor_result_document
from ue_editor_tools.cxx_messages import scan_cxx_gameplay_messages
from ue_project_tools.common import iter_files, project_root_from_input
from ue_project_tools.project_graph import dependency_result, project_cpp_files

from .cache import AnalysisCache, fingerprint_paths, project_cache_key
from .context import ServerConfig
from .errors import ToolInputError
from .tools.config_refs import config_graph_document

CXX_SUFFIXES = (".h", ".hpp", ".hh", ".hxx", ".c", ".cc", ".cpp", ".cxx", ".inl", ".inc")
CONFIG_SUFFIXES = (".ini",)


def project_root(project_file: Path) -> Path:
    return project_root_from_input(str(project_file))


def _existing(paths: Iterable[Path]) -> list[Path]:
    return [path for path in paths if path.is_file()]


def cxx_input_files(project_file: Path) -> list[Path]:
    root = project_root(project_file)
    files = list(project_cpp_files(root))
    # Headers matter for fingerprints too; project_cpp_files already returns
    # the scanned translation units / headers the analyzer uses.
    return sorted({path.resolve() for path in files}, key=lambda p: str(p).casefold())


def config_input_files(project_file: Path) -> list[Path]:
    root = project_root(project_file)
    found: set[Path] = set()
    for folder in (root / "Config", root / "Plugins", root / "Platforms"):
        for path in iter_files(folder, ".ini"):
            found.add(path.resolve())
    return sorted(found, key=lambda p: str(p).casefold())


def fingerprint_cxx(project_file: Path) -> str:
    return fingerprint_paths(cxx_input_files(project_file))


def fingerprint_config(project_file: Path) -> str:
    return fingerprint_paths(config_input_files(project_file))


def fingerprint_messages(project_file: Path) -> str:
    # C++ message scan walks the same project-local C++ text.
    return fingerprint_cxx(project_file)


def get_cache(config: ServerConfig) -> AnalysisCache:
    if config.cache is None:
        config.cache = AnalysisCache(
            cache_dir=config.cache_dir,
            disk=not config.no_disk_cache,
        )
    return config.cache


def cached_dependency_document(config: ServerConfig, project_file: Path) -> tuple[dict[str, Any], str, str]:
    cache = get_cache(config)
    key = project_cache_key(project_file)
    fingerprint = fingerprint_cxx(project_file)
    root = project_root(project_file)

    def build() -> dict[str, Any]:
        try:
            return dependency_result(root)
        except (OSError, ValueError) as exc:
            raise ToolInputError(str(exc), kind="input", code="input-error") from exc

    document, entry = cache.get_or_build("cxx_dependencies", key, fingerprint, build)
    return document, fingerprint, entry.source


def cached_config_document(config: ServerConfig, project_file: Path) -> tuple[dict[str, Any], str, str]:
    cache = get_cache(config)
    key = project_cache_key(project_file)
    fingerprint = fingerprint_config(project_file)

    def build() -> dict[str, Any]:
        try:
            return config_graph_document(project_file)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ToolInputError(str(exc), kind="input", code="input-error") from exc

    document, entry = cache.get_or_build("config", key, fingerprint, build)
    return document, fingerprint, entry.source


def messages_document(project_file: Path) -> dict[str, Any]:
    facts = scan_cxx_gameplay_messages(project_file)
    problems = list(facts.pop("problems", []))
    return editor_result_document(
        "ue_scan_cxx_gameplay_messages",
        facts,
        problems,
        responsibility=(
            "Scan project-local C++ for direct Gameplay Message publish, "
            "subscribe, and unsubscribe calls."
        ),
        boundaries=[
            "Only project-local C++ text is scanned.",
            "Direct supported API calls are reported; overload resolution, aliases, "
            "wrappers, and runtime control flow are not inferred.",
            "Unresolved channel and payload expressions remain explicit evidence.",
        ],
    )


def cached_messages_document(config: ServerConfig, project_file: Path) -> tuple[dict[str, Any], str, str]:
    cache = get_cache(config)
    key = project_cache_key(project_file)
    fingerprint = fingerprint_messages(project_file)

    def build() -> dict[str, Any]:
        try:
            return messages_document(project_file)
        except (OSError, RuntimeError, ValueError) as exc:
            raise ToolInputError(str(exc), kind="input", code="input-error") from exc

    document, entry = cache.get_or_build("cxx_messages", key, fingerprint, build)
    return document, fingerprint, entry.source
