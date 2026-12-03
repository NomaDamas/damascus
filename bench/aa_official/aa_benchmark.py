#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Final, Sequence


MODE_TO_PROFILE: Final = {
    "3": "aa_micro3",
    "micro3": "aa_micro3",
    "aa_micro3": "aa_micro3",
    "9": "aa_mini9",
    "mini9": "aa_mini9",
    "aa_mini9": "aa_mini9",
    "27": "aa_small27",
    "small27": "aa_small27",
    "aa_small27": "aa_small27",
    "48": "balanced48",
    "balanced48": "balanced48",
}

DEFAULT_RUN_MISSING_ARGS: Final = ("--chunk-size", "1", "--max-passes", "1", "--ignore-unfinished")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def mode_help() -> str:
    return "\n".join(
        [
            "3  -> aa_micro3  (3 tasks/repeat, 9 attempts at 3 repeats, smoke)",
            "9  -> aa_mini9   (9 tasks/repeat, 27 attempts at 3 repeats, fast estimate)",
            "27 -> aa_small27 (27 tasks/repeat, 81 attempts at 3 repeats, stronger estimate)",
            "48 -> balanced48 (48 tasks/repeat, 144 attempts at 3 repeats, final local score)",
        ]
    )


def profile_for_mode(mode: str) -> str:
    try:
        return MODE_TO_PROFILE[mode]
    except KeyError as exc:
        raise SystemExit(f"aa_benchmark: unknown mode {mode!r}\n{mode_help()}") from exc


def delegate_command(action: str, mode: str, combos: Sequence[str], extra_args: Sequence[str]) -> list[str]:
    command = [
        sys.executable,
        str(repo_root() / "bench" / "aa_official" / "run_repeats.py"),
        action,
        "--profile",
        profile_for_mode(mode),
    ]
    for combo in combos:
        command.extend(["--combo", combo])
    command.extend(extra_args)
    if action == "run-missing" and not extra_args:
        command.extend(DEFAULT_RUN_MISSING_ARGS)
    return command


def parse_args(argv: Sequence[str]) -> tuple[argparse.Namespace, list[str]]:
    parser = argparse.ArgumentParser(
        description="External-friendly entrypoint for AA replica benchmark modes",
        epilog=mode_help(),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("action", nargs="?", choices=["plan", "status", "aggregate", "run-missing"], default="plan")
    parser.add_argument("--mode", choices=sorted(MODE_TO_PROFILE), default="9", help="benchmark size alias")
    parser.add_argument("--combo", action="append", default=[], help="combo key; repeatable; defaults to run_repeats.py behavior")
    parser.add_argument("--print-command", action="store_true", help="print the delegated command before running it")
    return parser.parse_known_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args, extra_args = parse_args(sys.argv[1:] if argv is None else argv)
    command = delegate_command(args.action, args.mode, args.combo, extra_args)
    if args.print_command:
        print(" ".join(command), flush=True)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root())
    completed = subprocess.run(command, cwd=repo_root(), env=env)
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main())
