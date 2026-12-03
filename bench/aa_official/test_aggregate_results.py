from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from bench.aa_official.aggregate_results import aggregate


def _write_result(job_dir: Path, trial_id: str) -> None:
    job_dir.mkdir()
    (job_dir / "result.json").write_text(
        json.dumps(
            {
                "finished_at": "2026-07-08T00:00:00",
                "stats": {
                    "evals": {
                        "default": {
                            "reward_stats": {"reward": {"0": [trial_id]}},
                            "exception_stats": {},
                        }
                    }
                },
            }
        )
    )


def _write_crazy_summary(job_dir: Path, trial_id: str, error: str) -> None:
    summary_dir = job_dir / trial_id / "agent" / "crazy-glm-run"
    summary_dir.mkdir(parents=True)
    (summary_dir / "summary.json").write_text(
        json.dumps({"status": "model-call-error", "error": error})
    )


def test_provider_http_error_is_invalid_when_reward_is_zero(tmp_path: Path) -> None:
    trial_id = "task-one__abc123"
    job_dir = tmp_path / "job"
    _write_result(job_dir, trial_id)
    _write_crazy_summary(job_dir, trial_id, "Crazy GLM agent request failed with HTTP 403; Squid")

    result = aggregate([job_dir])

    assert result["validTasks"] == 0
    assert result["invalidTasks"] == 1
    assert result["rows"][0]["status"] == "provider_http_error"
    assert result["rows"][0]["validForScore"] is False


def test_provider_timeout_with_verifier_reward_is_valid_zero(tmp_path: Path) -> None:
    trial_id = "task-timeout__abc123"
    job_dir = tmp_path / "job"
    _write_result(job_dir, trial_id)
    _write_crazy_summary(job_dir, trial_id, "error sending request: operation timed out")

    result = aggregate([job_dir])

    assert result["validTasks"] == 1
    assert result["invalidTasks"] == 0
    assert result["rows"][0]["status"] == "failed_verifier"
    assert result["rows"][0]["score"] == 0.0


def test_model_json_error_remains_valid_zero(tmp_path: Path) -> None:
    trial_id = "task-two__abc123"
    job_dir = tmp_path / "job"
    _write_result(job_dir, trial_id)
    _write_crazy_summary(job_dir, trial_id, "agent response was not JSON")

    result = aggregate([job_dir])

    assert result["validTasks"] == 1
    assert result["invalidTasks"] == 0
    assert result["rows"][0]["status"] == "failed_verifier"
    assert result["rows"][0]["score"] == 0.0
