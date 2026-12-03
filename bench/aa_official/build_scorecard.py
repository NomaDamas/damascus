#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


def wilson(successes: float, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    phat = successes / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    margin = z * math.sqrt((phat * (1 - phat) + z * z / (4 * n)) / n) / denom
    return [max(0.0, center - margin), min(1.0, center + margin)]


def load_component(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text())
    return {
        "path": str(path),
        "validTasks": int(data.get("validTasks") or 0),
        "invalidTasks": int(data.get("invalidTasks") or 0),
        "successes": float(data.get("successes") or 0.0),
        "score": data.get("score"),
        "wilson95": data.get("wilson95"),
        "statusCounts": data.get("statusCounts") or {},
    }


def combine(components: dict[str, dict[str, Any]]) -> dict[str, Any]:
    valid = sum(component["validTasks"] for component in components.values())
    invalid = sum(component["invalidTasks"] for component in components.values())
    successes = sum(component["successes"] for component in components.values())
    component_scores = {
        name: component["score"] for name, component in sorted(components.items()) if component["validTasks"] > 0
    }
    macro_scores = [score for score in component_scores.values() if score is not None]
    status_counts: dict[str, int] = {}
    for component in components.values():
        for status, count in component["statusCounts"].items():
            status_counts[status] = status_counts.get(status, 0) + int(count)
    return {
        "validTasks": valid,
        "invalidTasks": invalid,
        "successes": successes,
        "score": successes / valid if valid else None,
        "microScore": successes / valid if valid else None,
        "microWilson95": wilson(successes, valid),
        "macroScore": sum(macro_scores) / len(macro_scores) if macro_scores else None,
        "components": components,
        "statusCounts": dict(sorted(status_counts.items())),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build a local AA-replica sampled scorecard from component taxonomy files")
    parser.add_argument("--component", action="append", nargs=2, metavar=("NAME", "PATH"), required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    components = {name: load_component(Path(path)) for name, path in args.component}
    result = combine(components)
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
