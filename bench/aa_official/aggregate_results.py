#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

OPERATIONAL_EXCEPTIONS = {
    "ApiRateLimitError": "provider_limit",
    "RateLimitError": "provider_limit",
    "ProviderRateLimitError": "provider_limit",
    "SessionLimitError": "provider_limit",
    "AuthenticationError": "auth_error",
    "PermissionDeniedError": "auth_error",
}
VALID_ZERO_EXCEPTIONS = {
    "AgentTimeoutError": "agent_timeout",
    "NonZeroAgentExitCodeError": "agent_nonzero_exit",
}

PROVIDER_LIMIT_PATTERNS = (
    "rate limit",
    "session limit",
    "too many requests",
    "quota exceeded",
    "429",
    "resets ",
    "you've hit your session limit",
)
AUTH_PATTERNS = (
    "401 Unauthorized",
    "401 -",
    "Invalid API key",
    "Not logged in",
    "authentication_failed",
    "refresh token",
    "oauth token",
    "apiKeySource:\"none\"",
)
HARNESS_PATTERNS = (
    "all predefined address pools have been fully subnetted",
    "Docker compose command failed",
    "docker network",
    "Cannot connect to the Docker daemon",
    "No space left on device",
    "PermissionError",
    "verifier timeout",
)
CRAZY_GLM_ALWAYS_INVALID_PATTERNS = PROVIDER_LIMIT_PATTERNS + AUTH_PATTERNS + (
    "http 401",
    "http 403",
    "http 429",
    "squid",
    "requested url could not be retrieved",
    "proxy error",
    "connection refused",
)
CRAZY_GLM_TRANSIENT_PROVIDER_PATTERNS = (
    "http 500",
    "http 502",
    "http 503",
    "http 504",
    "operation timed out",
    "error sending request",
    "provider http request",
)


def wilson(successes: float, n: int, z: float = 1.96) -> list[float]:
    if n <= 0:
        return [0.0, 1.0]
    phat = successes / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    margin = z * math.sqrt((phat * (1 - phat) + z * z / (4 * n)) / n) / denom
    return [max(0.0, center - margin), min(1.0, center + margin)]


def classify_exception(job_dir: Path, trial_id: str, exc_type: str) -> str:
    if exc_type in OPERATIONAL_EXCEPTIONS:
        return OPERATIONAL_EXCEPTIONS[exc_type]
    if exc_type == "AgentTimeoutError":
        return "agent_timeout"

    text = ""
    trial_dir = job_dir / trial_id
    for path in trial_dir.glob("exception.txt"):
        text += path.read_text(errors="replace")[:20000]
    for path in trial_dir.glob("agent/*.txt"):
        text += path.read_text(errors="replace")[:20000]

    folded = text.casefold()
    # A nonzero agent exit can be a genuine agent failure OR an operational failure
    # (e.g. the Claude CLI returns exit 1 on a 401 auth error). Inspect the log for
    # operational patterns before treating the exit as a valid scored outcome.
    if any(pattern.casefold() in folded for pattern in AUTH_PATTERNS):
        return "auth_error"
    if any(pattern.casefold() in folded for pattern in PROVIDER_LIMIT_PATTERNS):
        return "provider_limit"
    if any(pattern.casefold() in folded for pattern in HARNESS_PATTERNS):
        return "harness_error"
    if exc_type in VALID_ZERO_EXCEPTIONS:
        return VALID_ZERO_EXCEPTIONS[exc_type]
    return "agent_exception"


def task_name_for_trial(job_dir: Path, trial_id: str) -> str:
    task = trial_id.rsplit("__", 1)[0]
    config_path = job_dir / trial_id / "config.json"
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text())
            task_path = ((config.get("task") or {}).get("path") or "").rstrip("/")
            if task_path:
                return Path(task_path).name
        except Exception:
            return task
    return task


def _sweatlas_agg_score(job_dir: Path, trial_id: str) -> float | None:
    """Return the fractional rubric agg_score for a SWE-Atlas trial, or None.

    Present only for rubric-graded (SWE-Atlas) tasks; absent for pytest-graded
    Terminal/DeepSWE tasks, so this is a no-op for those components.
    """
    p = job_dir / trial_id / "verifier" / "evaluation_results.json"
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text())
    except Exception:
        return None
    v = d.get("agg_score")
    return float(v) if isinstance(v, (int, float)) else None


def _crazy_glm_operational_status(
    job_dir: Path,
    trial_id: str,
    *,
    verifier_reward_present: bool,
) -> str | None:
    p = job_dir / trial_id / "agent" / "crazy-glm-run" / "summary.json"
    if not p.exists():
        return None
    try:
        summary = json.loads(p.read_text(errors="replace"))
    except json.JSONDecodeError:
        return "harness_error"
    if summary.get("status") != "model-call-error":
        return None
    text = " ".join(
        str(part)
        for part in [
            summary.get("error"),
            " ".join(str(item) for item in (summary.get("error_chain") or [])),
        ]
        if part is not None
    )
    folded = text.casefold()
    if any(pattern.casefold() in folded for pattern in AUTH_PATTERNS):
        return "auth_error"
    if any(pattern.casefold() in folded for pattern in PROVIDER_LIMIT_PATTERNS):
        return "provider_limit"
    if any(pattern.casefold() in folded for pattern in CRAZY_GLM_ALWAYS_INVALID_PATTERNS):
        return "provider_http_error"
    if any(pattern.casefold() in folded for pattern in CRAZY_GLM_TRANSIENT_PROVIDER_PATTERNS):
        return None if verifier_reward_present else "provider_http_error"
    return None


def read_job(job_dir: Path) -> list[dict[str, Any]]:
    result_path = job_dir / "result.json"
    data = json.loads(result_path.read_text())
    stats = data.get("stats", {})
    evals = stats.get("evals") or {}
    first = next(iter(evals.values()), {})
    rows: dict[str, dict[str, Any]] = {}

    for score_text, ids in ((first.get("reward_stats") or {}).get("reward") or {}).items():
        score = float(score_text)
        for trial_id in ids:
            task = task_name_for_trial(job_dir, trial_id)
            # SWE-Atlas is rubric-graded with PARTIAL credit in AA (0..1). The harbor
            # verifier emits a binary reward (all must-have rubrics pass) but also writes
            # the fractional agg_score to verifier/evaluation_results.json. Prefer the
            # partial agg_score to match AA scoring; fall back to the binary reward.
            partial = _sweatlas_agg_score(job_dir, trial_id)
            eff_score = partial if partial is not None else score
            rows[task] = {
                "task": task,
                "trialId": trial_id,
                "score": eff_score,
                "status": "solved" if eff_score >= 1.0 else ("partial_rubric" if partial is not None else "failed_verifier"),
                "validForScore": True,
                "job": job_dir.name,
            }
            crazy_status = _crazy_glm_operational_status(
                job_dir,
                trial_id,
                verifier_reward_present=True,
            )
            if crazy_status is not None:
                rows[task]["score"] = None
                rows[task]["status"] = crazy_status
                rows[task]["validForScore"] = False

    for exc_type, ids in ((first.get("exception_stats") or {}).items()):
        for trial_id in ids:
            task = task_name_for_trial(job_dir, trial_id)
            classification = classify_exception(job_dir, trial_id, exc_type)
            valid = classification in {"agent_timeout", "agent_nonzero_exit", "agent_exception"}
            rows.setdefault(
                task,
                {
                    "task": task,
                    "trialId": trial_id,
                    "score": 0.0,
                    "status": classification,
                    "validForScore": valid,
                    "job": job_dir.name,
                },
            )
            rows[task]["exceptionType"] = exc_type
            rows[task]["status"] = classification
            rows[task]["validForScore"] = valid
            if valid:
                rows[task]["score"] = 0.0
            crazy_status = _crazy_glm_operational_status(
                job_dir,
                trial_id,
                verifier_reward_present=False,
            )
            if crazy_status is not None:
                rows[task]["score"] = None
                rows[task]["status"] = crazy_status
                rows[task]["validForScore"] = False

    # If the job was interrupted, mark known in-progress tasks invalid rather than silently scoring them.
    if data.get("finished_at") is None:
        for trial_dir in job_dir.iterdir():
            if not trial_dir.is_dir() or "__" not in trial_dir.name:
                continue
            task = task_name_for_trial(job_dir, trial_dir.name)
            if task not in rows:
                rows[task] = {
                    "task": task,
                    "trialId": trial_dir.name,
                    "score": None,
                    "status": "monitor_interrupted",
                    "validForScore": False,
                    "job": job_dir.name,
                }

    return list(rows.values())


def aggregate(job_dirs: list[Path]) -> dict[str, Any]:
    merged: dict[str, dict[str, Any]] = {}
    for job_dir in job_dirs:
        for row in read_job(job_dir):
            old = merged.get(row["task"])
            # Prefer valid scored attempts over operational invalid attempts, and later arguments over earlier ties.
            if old is None or (row["validForScore"] and not old["validForScore"]):
                merged[row["task"]] = row
            elif old is not None and row["validForScore"] == old["validForScore"]:
                merged[row["task"]] = row

    rows = [merged[k] for k in sorted(merged)]
    valid_rows = [row for row in rows if row["validForScore"]]
    invalid_rows = [row for row in rows if not row["validForScore"]]
    successes = sum(float(row.get("score") or 0.0) for row in valid_rows)
    n = len(valid_rows)
    return {
        "tasksSeen": len(rows),
        "validTasks": n,
        "invalidTasks": len(invalid_rows),
        "successes": successes,
        "score": successes / n if n else None,
        "wilson95": wilson(successes, n),
        "statusCounts": {status: sum(1 for row in rows if row["status"] == status) for status in sorted({row["status"] for row in rows})},
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Aggregate local AA-replica result jobs with failure taxonomy")
    parser.add_argument("jobs", nargs="+", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = aggregate(args.jobs)
    text = json.dumps(result, indent=2, sort_keys=True)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
