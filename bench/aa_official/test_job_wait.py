from __future__ import annotations

import json
from pathlib import Path

from bench.aa_official.job_wait import job_finished


def test_job_is_not_finished_when_harbor_created_running_result(tmp_path: Path) -> None:
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    (job_dir / "result.json").write_text(json.dumps({"finished_at": None}))

    assert job_finished(job_dir) is False


def test_job_is_finished_when_result_has_finished_at(tmp_path: Path) -> None:
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    (job_dir / "result.json").write_text(json.dumps({"finished_at": "2026-07-09T00:00:00Z"}))

    assert job_finished(job_dir) is True
