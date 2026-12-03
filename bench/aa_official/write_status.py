#!/usr/bin/env python3
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

RESULTS = Path("bench/aa_official/results")
STATUS_OUT = RESULTS / "sampled_benchmark_status.json"

ARTIFACTS = {
    "codex_gpt54mini_terminal": RESULTS / "terminal_balanced48_codex_gpt54mini_taxonomy.json",
    "codex_gpt54mini_deepswe": RESULTS / "deepswe_balanced48_codex_gpt54mini_taxonomy.json",
    "codex_gpt54mini_sweatlas": RESULTS / "sweatlas_balanced48_codex_gpt54mini_taxonomy.json",
    "codex_gpt54mini_scorecard": RESULTS / "balanced48_codex_gpt54mini_scorecard.json",
    "codex_gpt55_medium_scorecard": RESULTS / "balanced48_codex_gpt55_medium_scorecard.json",
    "codex_gpt55_xhigh_scorecard": RESULTS / "balanced48_codex_gpt55_xhigh_scorecard.json",
    "claude_sonnet45_terminal": RESULTS / "terminal_balanced48_claude_sonnet45_taxonomy.json",
    "claude_sonnet45_deepswe": RESULTS / "deepswe_balanced48_claude_sonnet45_taxonomy.json",
    "claude_sonnet45_sweatlas": RESULTS / "sweatlas_balanced48_claude_sonnet45_taxonomy.json",
    "claude_sonnet45_scorecard": RESULTS / "balanced48_claude_sonnet45_scorecard.json",
    "claude_opus48_terminal_partial": RESULTS / "terminal_quick_claude_opus48_partial_taxonomy.json",
    "balanced48_3repeat_status": RESULTS / "balanced48_3repeat_status.json",
    "codex_gpt54mini_3repeat_scorecard": RESULTS / "balanced48_3repeat_codex54_scorecard.json",
    "codex_gpt55_medium_3repeat_scorecard": RESULTS / "balanced48_3repeat_codex55medium_scorecard.json",
    "codex_gpt55_xhigh_3repeat_scorecard": RESULTS / "balanced48_3repeat_codex55xhigh_scorecard.json",
    "claude_sonnet45_3repeat_scorecard": RESULTS / "balanced48_3repeat_sonnet45_scorecard.json",
    "claude_opus48_3repeat_scorecard": RESULTS / "balanced48_3repeat_opus48_scorecard.json",
}


def load(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    return json.loads(path.read_text())


def slim(data: dict[str, Any] | None) -> dict[str, Any] | None:
    if data is None:
        return None
    return {
        "validTasks": data.get("validTasks"),
        "invalidTasks": data.get("invalidTasks"),
        "successes": data.get("successes"),
        "score": data.get("score") or data.get("microScore"),
        "macroScore": data.get("macroScore"),
        "wilson95": data.get("wilson95") or data.get("microWilson95"),
        "statusCounts": data.get("statusCounts"),
        "profile": data.get("profile"),
        "repeatsRequested": data.get("repeatsRequested"),
        "repeatsPresent": data.get("repeatsPresent"),
        "targetTasks": data.get("targetTasks"),
    }


def three_repeat_progress(status: dict[str, Any] | None) -> dict[str, Any] | None:
    if status is None:
        return None
    rows = status.get("rows") or []
    complete = [row for row in rows if row.get("complete")]
    missing = [row for row in rows if not row.get("complete")]
    return {
        "profile": status.get("profile"),
        "targetRepeats": status.get("targetRepeats"),
        "componentRows": len(rows),
        "completeComponentRows": len(complete),
        "incompleteComponentRows": len(missing),
        "incomplete": missing,
    }


def main() -> int:
    snapshots = {name: slim(load(path)) for name, path in ARTIFACTS.items()}
    repeat_status = load(ARTIFACTS["balanced48_3repeat_status"])
    status = {
        "kind": "local-aa-replica-sampled-status",
        "officialAAParityClaim": False,
        "scoringPolicy": "solved / valid benchmark attempts; operational invalids are excluded and retried or disclosed",
        "artifacts": {name: str(path) for name, path in ARTIFACTS.items()},
        "snapshots": snapshots,
        "threeRepeatProgress": three_repeat_progress(repeat_status),
        "remainingWork": [
            "Complete balanced48 repeats 2 and 3 for Codex gpt-5.4-mini, gpt-5.5 medium, and gpt-5.5 xhigh.",
            "Retry Claude Sonnet DeepSWE with a clean harness path; repeat 1 currently has 14/16 harness invalid.",
            "Complete Claude Opus balanced48 retries across all components if Claude provider/session limits permit.",
            "Publish rows as complete 3-repeat results only when validTasks reaches 144 for a combo.",
        ],
    }
    STATUS_OUT.parent.mkdir(parents=True, exist_ok=True)
    STATUS_OUT.write_text(json.dumps(status, indent=2, sort_keys=True))
    print(json.dumps(status, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
