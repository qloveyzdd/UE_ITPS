"""Server configuration and project resolution shared by tools."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TYPE_CHECKING

from .errors import ToolInputError
from .paths import AllowRoots, PathOutsideAllowRoot, install_import_paths

install_import_paths()

from ue_project_tools.common import read_json  # noqa: E402

if TYPE_CHECKING:
    from .cache import AnalysisCache


@dataclass
class ServerConfig:
    project: Path | None = None
    cache_dir: Path | None = None
    no_disk_cache: bool = False
    allow_roots: AllowRoots = field(default_factory=lambda: AllowRoots([]))
    cache: AnalysisCache | None = None


def resolve_project_argument(config: ServerConfig, project: str | None) -> Path:
    """Resolve the ``project`` argument (or the --project default) to a .uproject.

    Relative paths are resolved against the default project directory when the
    server has one, otherwise against the single --allow-root, otherwise
    against the current working directory.
    """
    raw = project if project not in (None, "") else None
    if raw is None:
        if config.project is None:
            raise ToolInputError(
                "no project given: pass the 'project' argument (.uproject path) "
                "or start the server with --project",
                kind="argument",
                code="project-required",
            )
        candidate = config.project
    else:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            if config.project is not None:
                base = config.project.parent
            elif len(config.allow_roots.roots) == 1:
                base = config.allow_roots.roots[0]
            else:
                base = Path.cwd()
            candidate = base / candidate
    try:
        resolved = config.allow_roots.check(candidate)
    except PathOutsideAllowRoot as exc:
        raise ToolInputError(
            f"project path is outside the allowed root: {str(exc.path).replace(chr(92), '/')}",
            kind="input",
            code="path-outside-allow-root",
            hint="allowed roots: " + ", ".join(config.allow_roots.describe()),
        ) from exc
    if resolved.is_dir():
        found = sorted(
            (p for p in resolved.iterdir() if p.suffix.casefold() == ".uproject" and p.is_file()),
            key=lambda p: p.name.casefold(),
        )
        if len(found) == 1:
            resolved = found[0]
        else:
            raise ToolInputError(
                f"expected a .uproject file, got a directory with {len(found)} .uproject files: "
                f"{str(resolved).replace(chr(92), '/')}",
                kind="input",
                code="project-not-found",
                hint=(
                    "candidates: " + ", ".join(p.name for p in found) if found else None
                ),
            )
    if not resolved.is_file() or resolved.suffix.casefold() != ".uproject":
        raise ToolInputError(
            f"project must be an existing .uproject file: {str(resolved).replace(chr(92), '/')}",
            kind="input",
            code="project-not-found",
        )
    return resolved


def read_descriptor(project_file: Path) -> dict[str, Any]:
    try:
        return read_json(project_file)
    except (OSError, ValueError) as exc:
        raise ToolInputError(
            f"cannot read project descriptor {project_file.name}: {exc}",
            kind="input",
            code="project-unreadable",
        ) from exc


def relative_to_root(path: str | Path, root: Path) -> str:
    """Project-relative path with '/' separators; absolute when outside root."""
    item = Path(path)
    try:
        return item.resolve().relative_to(root.resolve()).as_posix()
    except (ValueError, OSError):
        return str(path).replace("\\", "/")


def resolve_allow_path(config: ServerConfig, value: str, *, what: str = "path") -> Path:
    """Resolve a path argument and require it to stay inside allow-roots."""
    candidate = Path(value).expanduser()
    if not candidate.is_absolute():
        if config.project is not None:
            base = config.project.parent
        elif len(config.allow_roots.roots) == 1:
            base = config.allow_roots.roots[0]
        else:
            base = Path.cwd()
        candidate = base / candidate
    try:
        return config.allow_roots.check(candidate)
    except PathOutsideAllowRoot as exc:
        raise ToolInputError(
            f"{what} is outside the allowed root: {str(exc.path).replace(chr(92), '/')}",
            kind="input",
            code="path-outside-allow-root",
            hint="allowed roots: " + ", ".join(config.allow_roots.describe()),
        ) from exc

