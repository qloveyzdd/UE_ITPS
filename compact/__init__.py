"""Compact projection library for UE_ITPS MCP output (design M1).

Pure functions: full CLI-style documents in, compact structures out.
CLI JSON contracts are unchanged; this package is additive.
"""
from __future__ import annotations

from .counts import (
    count_certainties,
    count_list_certainties,
    primary_fact_certainties,
    primary_projected_certainties,
)
from .encode import dumps, omit_empty, size_bytes
from .limits_catalog import get_limits, limits_ref, list_refs
from .locations import count_located_values, format_loc, from_evidence
from .paging import (
    DEFAULT_LIMIT,
    DEFAULT_MAX_BYTES,
    MAX_LIMIT,
    MAX_MAX_BYTES,
    CursorStale,
    apply_byte_budget,
    apply_page,
    encode_cursor,
)
from .project import project
from .warnings import aggregate_problems

__all__ = [
    "CursorStale",
    "DEFAULT_LIMIT",
    "DEFAULT_MAX_BYTES",
    "MAX_LIMIT",
    "MAX_MAX_BYTES",
    "aggregate_problems",
    "apply_byte_budget",
    "apply_page",
    "count_certainties",
    "count_list_certainties",
    "count_located_values",
    "dumps",
    "encode_cursor",
    "format_loc",
    "from_evidence",
    "get_limits",
    "limits_ref",
    "list_refs",
    "omit_empty",
    "primary_fact_certainties",
    "primary_projected_certainties",
    "project",
    "size_bytes",
]
