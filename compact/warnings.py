"""Group validation.problems by (severity, code) for compact output."""
from __future__ import annotations

from collections import OrderedDict
from typing import Any, Mapping, Sequence


def aggregate_problems(
    problems: Sequence[Mapping[str, Any]] | None,
    *,
    examples: int = 2,
) -> list[dict[str, Any]]:
    """Collapse problems into {severity, code, count, examples[<=N]} groups.

    Example payloads keep only fields useful for locating the issue:
    include spelling + unit for include-not-found; otherwise drop message
    and keep remaining non-identity fields.
    """
    if not problems:
        return []

    groups: OrderedDict[tuple[Any, Any], dict[str, Any]] = OrderedDict()
    for problem in problems:
        key = (problem.get("severity"), problem.get("code"))
        entry = groups.setdefault(
            key,
            {
                "severity": key[0],
                "code": key[1],
                "count": 0,
                "examples": [],
            },
        )
        entry["count"] += 1
        if len(entry["examples"]) >= examples:
            continue
        example = _example_from_problem(problem)
        if example:
            entry["examples"].append(example)
    return list(groups.values())


def _example_from_problem(problem: Mapping[str, Any]) -> dict[str, Any]:
    include = problem.get("include")
    if isinstance(include, Mapping):
        evidence = include.get("evidence")
        unit = None
        if isinstance(evidence, Mapping):
            unit = evidence.get("unit")
        out: dict[str, Any] = {"include": include.get("spelling")}
        if unit is not None:
            out["unit"] = unit
        return out

    # Generic: keep non-identity fields except the long message text.
    skip = {"severity", "code", "message"}
    return {key: value for key, value in problem.items() if key not in skip}
