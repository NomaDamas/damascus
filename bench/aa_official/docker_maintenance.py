#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

KEEP_RUNNING_MARKERS = ("crazyglm", "crazy-glm", "bn-fit-modify")


def run(cmd: list[str], dry_run: bool = False) -> subprocess.CompletedProcess[str]:
    print("$", " ".join(cmd))
    if dry_run:
        return subprocess.CompletedProcess(cmd, 0, "", "")
    completed = subprocess.run(cmd, text=True, capture_output=True)
    if completed.stdout:
        print(completed.stdout)
    if completed.stderr:
        print(completed.stderr, file=sys.stderr)
    return completed


def docker_json_lines(args: list[str]) -> list[dict[str, object]]:
    completed = subprocess.run(args, text=True, capture_output=True, check=True)
    rows = []
    for line in completed.stdout.splitlines():
        if line.strip():
            rows.append(json.loads(line))
    return rows


def active_container_names() -> list[str]:
    rows = docker_json_lines(["docker", "ps", "--format", "{{json .}}"])
    return [str(row.get("Names") or row.get("Name") or "") for row in rows]


def safe_to_prune_networks() -> tuple[bool, list[str]]:
    active = active_container_names()
    blockers = [name for name in active if any(marker in name.casefold() for marker in KEEP_RUNNING_MARKERS)]
    return (not blockers, blockers)


def status() -> dict[str, object]:
    return {
        "activeContainers": active_container_names(),
        "networkCount": len(docker_json_lines(["docker", "network", "ls", "--format", "{{json .}}"])),
        "safeNetworkPrune": safe_to_prune_networks()[0],
        "networkPruneBlockers": safe_to_prune_networks()[1],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Safe Docker cleanup for local AA-replica runs")
    parser.add_argument("action", choices=["status", "prune-safe"])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.action == "status":
        print(json.dumps(status(), indent=2, sort_keys=True))
        return 0
    ok, blockers = safe_to_prune_networks()
    print(json.dumps({"safeNetworkPrune": ok, "networkPruneBlockers": blockers}, indent=2, sort_keys=True))
    run(["docker", "container", "prune", "--force"], args.dry_run)
    run(["docker", "builder", "prune", "--force", "--filter", "until=24h"], args.dry_run)
    if ok:
        run(["docker", "network", "prune", "--force"], args.dry_run)
    else:
        print("Skipping docker network prune because active containers match keep markers.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
