#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RESULTS = Path("bench/aa_official/results")
OUT = RESULTS / "quick_comparison_summary.json"
BALANCED_OUT = RESULTS / "balanced48_comparison_summary.json"
REPEAT_OUT = RESULTS / "balanced48_3repeat_comparison_summary.json"

ONE_REPEAT_ITEMS = {
    "codex_gpt54mini_balanced48": RESULTS / "balanced48_codex_gpt54mini_scorecard.json",
    "codex_gpt55_medium_balanced48": RESULTS / "balanced48_codex_gpt55_medium_scorecard.json",
    "codex_gpt55_xhigh_balanced48": RESULTS / "balanced48_codex_gpt55_xhigh_scorecard.json",
    "claude_sonnet45_balanced48_partial": RESULTS / "balanced48_claude_sonnet45_scorecard.json",
    "claude_opus48_terminal_partial": RESULTS / "terminal_quick_claude_opus48_partial_taxonomy.json",
}

THREE_REPEAT_ITEMS = {
    "codex_gpt54mini_balanced48_3repeat": RESULTS / "balanced48_3repeat_codex54_scorecard.json",
    "codex_gpt55_medium_balanced48_3repeat": RESULTS / "balanced48_3repeat_codex55medium_scorecard.json",
    "codex_gpt55_xhigh_balanced48_3repeat": RESULTS / "balanced48_3repeat_codex55xhigh_scorecard.json",
    "claude_sonnet45_balanced48_3repeat": RESULTS / "balanced48_3repeat_sonnet45_scorecard.json",
    "claude_opus48_balanced48_3repeat": RESULTS / "balanced48_3repeat_opus48_scorecard.json",
}


def load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text())


def row(name: str, path: Path) -> dict[str, Any]:
    data = load(path)
    if data is None:
        return {"name": name, "path": str(path), "missing": True}
    score = data.get("microScore", data.get("score"))
    wilson = data.get("microWilson95", data.get("wilson95"))
    return {
        "name": name,
        "path": str(path),
        "missing": False,
        "validTasks": data.get("validTasks"),
        "invalidTasks": data.get("invalidTasks"),
        "successes": data.get("successes"),
        "score": score,
        "macroScore": data.get("macroScore"),
        "wilson95": wilson,
        "statusCounts": data.get("statusCounts"),
        "components": data.get("components"),
        "profile": data.get("profile"),
        "repeatsRequested": data.get("repeatsRequested"),
        "repeatsPresent": data.get("repeatsPresent"),
        "targetTasks": data.get("targetTasks"),
        "officialAAParityClaim": data.get("officialAAParityClaim", False),
    }


def build(kind: str, items: dict[str, Path], notes: list[str]) -> dict[str, Any]:
    rows = [row(name, path) for name, path in items.items()]
    return {
        "kind": kind,
        "officialAAParityClaim": False,
        "scoringPolicy": "solved / valid benchmark attempts; provider/auth/harness/monitor operational invalids excluded and retried or disclosed",
        "rows": rows,
        "notes": notes,
    }


def main() -> int:
    one = build(
        "local-aa-replica-balanced48-comparison",
        ONE_REPEAT_ITEMS,
        [
            "Codex gpt-5.4-mini, gpt-5.5 medium, and gpt-5.5 xhigh have 48-valid-task balanced profiles for repeat 1.",
            "Claude Sonnet 4.5 has complete Terminal and SWE-Atlas valid attempts but DeepSWE is mostly harness invalid in repeat 1.",
            "Claude Opus 4.8 remains partial until provider/harness retries complete.",
        ],
    )
    repeat = build(
        "local-aa-replica-balanced48-3repeat-comparison",
        THREE_REPEAT_ITEMS,
        [
            "3-repeat rows are complete only when validTasks reaches 144 for the 48-task balanced profile.",
            "Rows with fewer than 144 valid tasks are in-progress diagnostics and must not be ranked as complete AA-replica results.",
            "Operational invalids are excluded from score and surfaced through invalidTasks/statusCounts for retry planning.",
        ],
    )
    OUT.write_text(json.dumps(one, indent=2, sort_keys=True))
    BALANCED_OUT.write_text(json.dumps(one, indent=2, sort_keys=True))
    REPEAT_OUT.write_text(json.dumps(repeat, indent=2, sort_keys=True))
    print(json.dumps({"balanced48": one, "balanced48_3repeat": repeat}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
