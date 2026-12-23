"""Tool outcome types and the error mapping of design 5.5."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ToolInputError(Exception):
    """CLI exit code 2 equivalent: argument, input or read failure.

    Mapped to a tool result with ``isError: true`` and
    ``{error: {kind, code, message}, hint?}``.
    """

    def __init__(
        self,
        message: str,
        *,
        kind: str = "input",
        code: str = "input-error",
        hint: str | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.kind = kind
        self.code = code
        self.hint = hint

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "error": {"kind": self.kind, "code": self.code, "message": self.message}
        }
        if self.hint:
            out["hint"] = self.hint
        return out


@dataclass
class ToolOutcome:
    """A completed tool call.

    ``document`` is the full CLI-style result document; ``compact`` is its
    compact projection. ``exit_code`` is the exit code the equivalent CLI
    would return (0, or 1 when validation has blocking problems). Exit code 1
    stays a normal result with ``status: "error"`` (design 5.5).
    """

    document: dict[str, Any]
    compact: dict[str, Any]
    exit_code: int = 0
    sources: dict[str, Any] = field(default_factory=dict)
    # Document returned for format="cli" when it must differ from ``document``
    # (for example the exact CLI tool output). None means use ``document``.
    cli_document: dict[str, Any] | None = None
