from __future__ import annotations

import json
import time
from pathlib import Path


def job_finished(job_dir: Path) -> bool:
    result_path = job_dir / "result.json"
    if not result_path.exists():
        return False
    with result_path.open() as handle:
        result = json.load(handle)
    return result.get("finished_at") is not None


def wait_for_job_finish(job_dir: Path, *, timeout_seconds: int, poll_seconds: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if job_finished(job_dir):
            return True
        time.sleep(poll_seconds)
    return job_finished(job_dir)
