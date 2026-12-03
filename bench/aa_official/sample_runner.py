#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import math
import random
import subprocess
import sys
from pathlib import Path
from typing import Sequence
try:
    from aggregate_results import aggregate as aggregate_with_taxonomy
except ImportError:
    aggregate_with_taxonomy = None


AA_TERMINAL_84 = [
    "adaptive-rejection-sampler",
    "bn-fit-modify",
    "break-filter-js-from-html",
    "build-cython-ext",
    "build-pmars",
    "build-pov-ray",
    "caffe-cifar-10",
    "cancel-async-tasks",
    "chess-best-move",
    "circuit-fibsqrt",
    "cobol-modernization",
    "code-from-image",
    "compile-compcert",
    "configure-git-webserver",
    "constraints-scheduling",
    "count-dataset-tokens",
    "crack-7z-hash",
    "custom-memory-heap-crash",
    "db-wal-recovery",
    "distribution-search",
    "dna-assembly",
    "dna-insert",
    "extract-elf",
    "extract-moves-from-video",
    "feal-differential-cryptanalysis",
    "financial-document-processor",
    "fix-code-vulnerability",
    "fix-git",
    "fix-ocaml-gc",
    "gcode-to-text",
    "git-leak-recovery",
    "git-multibranch",
    "headless-terminal",
    "hf-model-inference",
    "install-windows-3.11",
    "kv-store-grpc",
    "large-scale-text-editing",
    "largest-eigenval",
    "llm-inference-batching-scheduler",
    "log-summary-date-ranges",
    "mailman",
    "make-mips-interpreter",
    "mcmc-sampling-stan",
    "merge-diff-arc-agi-task",
    "model-extraction-relu-logits",
    "modernize-scientific-stack",
    "mteb-leaderboard",
    "mteb-retrieve",
    "multi-source-data-merger",
    "nginx-request-logging",
    "openssl-selfsigned-cert",
    "overfull-hbox",
    "password-recovery",
    "path-tracing",
    "path-tracing-reverse",
    "polyglot-c-py",
    "polyglot-rust-c",
    "portfolio-optimization",
    "protein-assembly",
    "prove-plus-comm",
    "pypi-server",
    "pytorch-model-cli",
    "pytorch-model-recovery",
    "qemu-alpine-ssh",
    "qemu-startup",
    "query-optimize",
    "raman-fitting",
    "regex-chess",
    "regex-log",
    "reshard-c4-data",
    "rstan-to-pystan",
    "sam-cell-seg",
    "sanitize-git-repo",
    "schemelike-metacircular-eval",
    "sparql-university",
    "sqlite-db-truncate",
    "sqlite-with-gcov",
    "torch-pipeline-parallelism",
    "torch-tensor-parallelism",
    "train-fasttext",
    "tune-mjcf",
    "video-processing",
    "vulnerable-secret",
    "winning-avg-corewars",
]

DEEPSWE_SAMPLE = [
    "abs-module-cache-flags",
    "adaptix-name-mapping-aliases",
    "bandit-incremental-cache-control",
    "cattrs-partial-structuring-recovery",
    "clack-async-autocomplete-options",
    "csstree-shorthand-expansion-compression",
    "dasel-html-document-format",
    "drf-spectacular-callback-operation-id",
]

SWEATLAS_QA_SAMPLE = [
    "task-6905333b74f22949d97ba998",
    "task-6905333b74f22949d97ba999",
    "task-6905333b74f22949d97ba99a",
    "task-6905333b74f22949d97ba99b",
    "task-6905333b74f22949d97ba99d",
    "task-6905333b74f22949d97ba99f",
    "task-6905333b74f22949d97ba9a2",
    "task-6905333b74f22949d97ba9a3",
]

FOCUSED_TRIO_TERMINAL = [
    "anko-default-function-arguments",
    "arcane-drift-detection-baselines",
    "meriyah-explicit-resource-declarations",
]

AA_FIXED_TASKS = {
    "aa_micro3": {
        "terminal": [
            "build-pov-ray",
        ],
        "deepswe": [
            "kea-atomic-signal-selectors",
        ],
        "sweatlas": [
            "task-6905333b74f22949d97ba9a9",
        ],
    },
    "aa_mini9": {
        "terminal": [
            "build-pov-ray",
            "path-tracing-reverse",
            "sam-cell-seg",
        ],
        "deepswe": [
            "ipython-session-bundle-replay",
            "kea-atomic-signal-selectors",
            "returns-validated-error-accumulation",
        ],
        "sweatlas": [
            "task-6905333b74f22949d97ba9a9",
            "task-6905333b74f22949d97baa15",
            "task-6905333b74f22949d97baa22",
        ],
    },
    "aa_small27": {
        "terminal": [
            "build-pov-ray",
            "dna-insert",
            "feal-differential-cryptanalysis",
            "headless-terminal",
            "log-summary-date-ranges",
            "path-tracing",
            "path-tracing-reverse",
            "regex-chess",
            "sam-cell-seg",
        ],
        "deepswe": [
            "arcane-drift-detection-baselines",
            "clack-async-autocomplete-options",
            "dateutil-rfc5545-timezone-interop",
            "eicrud-keyset-pagination-cursor",
            "httpx-deterministic-cookie-store",
            "ipython-session-bundle-replay",
            "kea-atomic-signal-selectors",
            "meriyah-explicit-resource-declarations",
            "returns-validated-error-accumulation",
        ],
        "sweatlas": [
            "task-6905333b74f22949d97ba9a9",
            "task-6905333b74f22949d97ba9b3",
            "task-6905333b74f22949d97ba9bf",
            "task-6905333b74f22949d97ba9cd",
            "task-6905333b74f22949d97ba9ce",
            "task-6905333b74f22949d97ba9fc",
            "task-6905333b74f22949d97baa15",
            "task-6905333b74f22949d97baa22",
            "task-6905333b74f22949d97baa23",
        ],
    },
}

PROFILES = {
    "smoke": {"terminal": 4, "deepswe": 1, "sweatlas": 1},
    "aa_micro3": {"terminal": 1, "deepswe": 1, "sweatlas": 1},
    "aa_mini9": {"terminal": 3, "deepswe": 3, "sweatlas": 3},
    "aa_small27": {"terminal": 9, "deepswe": 9, "sweatlas": 9},
    "quick": {"terminal": 16, "deepswe": 8, "sweatlas": 8},
    "balanced48": {"terminal": 16, "deepswe": 16, "sweatlas": 16},
    "standard": {"terminal": 28, "deepswe": 14, "sweatlas": 14},
    "focused_trio": {"terminal": 3, "deepswe": 0, "sweatlas": 0},
    "estimate": {"terminal": 32, "deepswe": 16, "sweatlas": 16},
}

DEFAULT_SEED = 20260630


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.startswith("export "):
            key = key.removeprefix("export ").strip()
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def load_env_values() -> dict[str, str]:
    values = load_env_file(Path.home() / ".hermes" / ".env")
    values.update(load_env_file(Path.home() / ".config/agent-secrets/agent-tokens.env"))
    return values


def _stable_sample(items: Sequence[str], count: int, seed: int, salt: str) -> list[str]:
    pool = sorted(items)
    if count > len(pool):
        raise SystemExit(
            f"sample_runner: profile requests {count} {salt} tasks but only {len(pool)} are available; "
            "install or point at the full public task pool, or use a smaller profile"
        )
    if count == len(pool):
        return pool
    rng = random.Random(f"{seed}:{salt}")
    return sorted(rng.sample(pool, count))


def _task_dirs(path: str) -> list[str]:
    root = Path(path)
    if not root.exists():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir())


def selected_tasks(profile: str, seed: int = DEFAULT_SEED) -> dict[str, list[str]]:
    sizes = PROFILES[profile]
    if profile == "focused_trio":
        return {"terminal": FOCUSED_TRIO_TERMINAL, "deepswe": [], "sweatlas": []}
    if profile in AA_FIXED_TASKS:
        return {component: list(tasks) for component, tasks in AA_FIXED_TASKS[profile].items()}
    deepswe_pool = _task_dirs("external/deep-swe/tasks") or DEEPSWE_SAMPLE
    sweatlas_pool = _task_dirs("external/SWE-Atlas/data/qa") or SWEATLAS_QA_SAMPLE
    return {
        "terminal": _stable_sample(AA_TERMINAL_84, sizes["terminal"], seed, "terminal"),
        "deepswe": _stable_sample(deepswe_pool, sizes["deepswe"], seed, "deepswe"),
        "sweatlas": _stable_sample(sweatlas_pool, sizes["sweatlas"], seed, "sweatlas"),
    }


def redacted_command(cmd: Sequence[str]) -> str:
    redacted: list[str] = []
    redact_next = False
    for part in cmd:
        if redact_next:
            if "=" in part:
                key, _ = part.split("=", 1)
                redacted.append(f"{key}=<redacted>")
            else:
                redacted.append("<redacted>")
            redact_next = False
            continue
        redacted.append(part)
        if part in {"--agent-env", "--ve"}:
            redact_next = True
    return " ".join(redacted)


def wilson_interval(successes: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 1.0)
    phat = successes / n
    denom = 1 + z * z / n
    center = (phat + z * z / (2 * n)) / denom
    margin = z * math.sqrt((phat * (1 - phat) + z * z / (4 * n)) / n) / denom
    return (max(0.0, center - margin), min(1.0, center + margin))


def _opencode_tts_required_key(model: str) -> str:
    if model == "accounts/fireworks/routers/glm-5p2-fast":
        return "FIREWORKS_API_KEY"
    return "OPENROUTER_API_KEY"


def agent_args(agent: str, model: str, env_values: dict[str, str], codex_effort: str | None = None) -> list[str]:
    if agent == "codex":
        key = os.environ.get("NOMADAMAS_PROXY_API_KEY") or env_values.get("NOMADAMAS_PROXY_API_KEY")
        if not key:
            raise SystemExit("sample_runner: NOMADAMAS_PROXY_API_KEY is required for codex")
        args = [
            "--agent",
            "codex",
            "--model",
            model,
            "--agent-env",
            f"OPENAI_API_KEY={key}",
            "--agent-env",
            "OPENAI_BASE_URL=https://proxy.nomadamas.org/v1",
        ]
        if codex_effort:
            args += ["--ak", f"reasoning_effort={codex_effort}"]
        return args
    if agent == "claude":
        # Token source precedence: AA_CLAUDE_OAUTH_TOKEN (raw token) >
        # AA_CLAUDE_CREDS (path to a .credentials.json) > default ~/.claude creds.
        # Lets separate driver processes drive distinct Claude accounts.
        token = os.environ.get("AA_CLAUDE_OAUTH_TOKEN")
        if not token:
            creds_path = os.environ.get("AA_CLAUDE_CREDS")
            cred = Path(creds_path) if creds_path else Path.home() / ".claude" / ".credentials.json"
            data = json.loads(cred.read_text())
            token = data["claudeAiOauth"]["accessToken"]
        return [
            "--agent",
            "claude-code",
            "--model",
            model,
            "--agent-env",
            "CLAUDE_FORCE_OAUTH=1",
            "--agent-env",
            f"CLAUDE_CODE_OAUTH_TOKEN={token}",
        ]
    if agent == "damascus":
        if model.startswith("openrouter/"):
            key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
            if not key:
                raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for damascus")
        return [
            "--agent-import-path",
            "bench.aa_official.damascus_agent:DamascusAgent",
            "--model",
            model,
        ]
    if agent == "ncode":
        return [
            "--agent-import-path",
            "bench.aa_official.ncode_agent:NcodeAgent",
            "--model",
            model,
        ]
    if agent == "opencode":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for opencode")
        return [
            "--agent",
            "opencode",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "opencode_fireworks":
        key = os.environ.get("FIREWORKS_API_KEY") or env_values.get("FIREWORKS_API_KEY")
        if not key:
            raise SystemExit("sample_runner: FIREWORKS_API_KEY is required for opencode_fireworks")
        return [
            "--agent-import-path",
            "bench.aa_official.opencode_fireworks_agent:OpenCodeFireworksAgent",
            "--model",
            model,
        ]
    if agent == "opencode_tts":
        required_key = _opencode_tts_required_key(model)
        if not os.environ.get(required_key):
            raise SystemExit(f"sample_runner: {required_key} is required for opencode_tts")
        args = [
            "--agent-import-path",
            "bench.aa_official.opencode_tts_agent:OpenCodeTTSAgent",
            "--model",
            model,
        ]
        timeout_seconds = os.environ.get("AA_OPENCODE_TTS_TIMEOUT_SECONDS")
        if timeout_seconds is not None:
            args += ["--agent-env", f"AA_OPENCODE_TTS_TIMEOUT_SECONDS={timeout_seconds}"]
        candidate_count = os.environ.get("AA_OPENCODE_TTS_CANDIDATES")
        if candidate_count is not None:
            args += ["--agent-env", f"AA_OPENCODE_TTS_CANDIDATES={candidate_count}"]
        return args
    if agent == "omo":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for omo")
        return [
            "--agent-import-path",
            "bench.aa_official.omo_agent:OmoOpenAgent",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "gjc":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for gjc")
        return [
            "--agent-import-path",
            "bench.aa_official.gjc_agent:GjcAgent",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "omp":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for omp")
        return [
            "--agent-import-path",
            "bench.aa_official.omp_agent:OmpAgent",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "crazyglm":
        return [
            "--agent-import-path",
            "bench.aa_official.crazy_glm_agent:CrazyGlmAgent",
            "--model",
            model,
        ]
    raise SystemExit(f"sample_runner: unknown agent {agent}")


def pier_agent_args(agent: str, model: str, env_values: dict[str, str], codex_effort: str | None = None) -> list[str]:
    if agent == "damascus":
        return [
            "--agent-import-path",
            "bench.aa_official.damascus_pier_agent:DamascusPierAgent",
            "--model",
            model,
        ]
    if agent == "codex":
        return agent_args(agent, model, env_values, codex_effort)
    if agent == "claude":
        return agent_args(agent, model, env_values, codex_effort)
    if agent == "opencode":
        return agent_args(agent, model, env_values, codex_effort)
    if agent == "opencode_fireworks":
        key = os.environ.get("FIREWORKS_API_KEY") or env_values.get("FIREWORKS_API_KEY")
        if not key:
            raise SystemExit("sample_runner: FIREWORKS_API_KEY is required for opencode_fireworks")
        return [
            "--agent-import-path",
            "bench.aa_official.opencode_fireworks_pier_agent:OpenCodeFireworksPierAgent",
            "--model",
            model,
        ]
    if agent == "opencode_tts":
        required_key = _opencode_tts_required_key(model)
        if not os.environ.get(required_key):
            raise SystemExit(f"sample_runner: {required_key} is required for opencode_tts")
        return [
            "--agent-import-path",
            "bench.aa_official.opencode_tts_pier_agent:OpenCodeTTSPierAgent",
            "--model",
            model,
        ]
    if agent == "omo":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for omo")
        return [
            "--agent-import-path",
            "bench.aa_official.omo_pier_agent:OmoOpenAgentPier",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "gjc":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for gjc")
        return [
            "--agent-import-path",
            "bench.aa_official.gjc_pier_agent:GjcPierAgent",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "omp":
        key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for omp")
        return [
            "--agent-import-path",
            "bench.aa_official.gjc_pier_agent:OmpPierAgent",
            "--model",
            model,
            "--agent-env",
            f"OPENROUTER_API_KEY={key}",
        ]
    if agent == "crazyglm":
        return [
            "--agent-import-path",
            "bench.aa_official.crazy_glm_pier_agent:CrazyGlmPierAgent",
            "--model",
            model,
        ]
    if agent == "ncode":
        return [
            "--agent-import-path",
            "bench.aa_official.ncode_pier_agent:NcodePierAgent",
            "--model",
            model,
        ]
    raise SystemExit(f"sample_runner: unknown agent {agent}")


def build_command(component: str, tasks: Sequence[str], agent: str, model: str, profile: str, concurrency: int, codex_effort: str | None = None) -> list[str]:
    env_values = load_env_values()
    suffix = f"aa-{component}-{profile}-{agent}-{model.replace('/', '_')}{('-' + codex_effort) if codex_effort else ''}"
    if component == "terminal":
        cmd = ["harbor", "run", "--dataset", "terminal-bench@2.0"]
        cmd += agent_args(agent, model, env_values, codex_effort)
        cmd += ["--n-concurrent", str(concurrency), "--job-name", suffix, "--yes"]
        for task in tasks:
            cmd += ["--include-task-name", task]
        return cmd
    if component == "deepswe":
        cmd = ["pier", "run", "-p", "external/deep-swe/tasks"]
        cmd += pier_agent_args(agent, model, env_values, codex_effort)
        if agent in {"crazyglm", "ncode"}:
            cmd += [
                "--environment-import-path",
                "bench.aa_official.crazy_glm_pier_environment:CrazyGlmPierDockerEnvironment",
            ]
        cmd += ["--n-concurrent", str(concurrency), "--job-name", suffix, "--yes"]
        for task in tasks:
            cmd += ["--include-task-name", task]
        return cmd
    if component == "sweatlas":
        cmd = ["harbor", "run", "-p", "external/SWE-Atlas/data/qa"]
        cmd += agent_args(agent, model, env_values, codex_effort)
        judge_key = os.environ.get("OPENROUTER_API_KEY") or env_values.get("OPENROUTER_API_KEY")
        if not judge_key:
            raise SystemExit("sample_runner: OPENROUTER_API_KEY is required for SWE-Atlas judge")
        cmd += [
            "--env",
            "docker",
            "--extra-docker-compose",
            "/tmp/swe-atlas-entrypoint-override.yaml",
            "--ve",
            f"EVAL_API_KEY={judge_key}",
            "--ve",
            "EVAL_BASE_URL=https://openrouter.ai/api/v1",
            "--ve",
            "EVAL_MODEL=openai/gpt-5.4-mini",
            "--n-concurrent",
            str(concurrency),
            "--job-name",
            suffix,
            "--yes",
        ]
        for task in tasks:
            cmd += ["--include-task-name", task]
        return cmd
    raise SystemExit(f"sample_runner: unknown component {component}")


def summarize(path: Path) -> dict[str, object]:
    data = json.loads(path.read_text())
    stats = data.get("stats", {})
    evals = stats.get("evals") or {}
    first = next(iter(evals.values()), {})
    rewards = (first.get("reward_stats") or {}).get("reward", {})
    successes = sum(len(ids) * float(score) for score, ids in rewards.items())
    total = data.get("n_total_trials") or 0
    low, high = wilson_interval(successes, int(total))
    summary: dict[str, object] = {
        "path": str(path),
        "total": total,
        "completed": stats.get("n_completed_trials"),
        "errors": stats.get("n_errored_trials"),
        "successes": successes,
        "score": (successes / total) if total else None,
        "wilson_95": [low, high],
        "metrics": first.get("metrics"),
        "exceptions": first.get("exception_stats"),
    }
    if aggregate_with_taxonomy is not None and path.name == "result.json":
        taxonomy = aggregate_with_taxonomy([path.parent])
        summary["taxonomy"] = {
            "validTasks": taxonomy["validTasks"],
            "invalidTasks": taxonomy["invalidTasks"],
            "validScore": taxonomy["score"],
            "wilson95": taxonomy["wilson95"],
            "statusCounts": taxonomy["statusCounts"],
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Run fixed local AA-replica samples")
    parser.add_argument("action", choices=["plan", "run", "summarize"])
    parser.add_argument("--profile", choices=sorted(PROFILES), default="quick")
    parser.add_argument("--component", choices=["terminal", "deepswe", "sweatlas", "all"], default="all")
    parser.add_argument("--agent", choices=["codex", "claude", "damascus", "opencode", "opencode_tts", "omo", "gjc", "omp", "crazyglm"], default="codex")
    parser.add_argument("--model", default="gpt-5.5")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--result", type=Path)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--codex-effort", choices=["low", "medium", "high", "xhigh"], default=None)
    args = parser.parse_args()

    samples = selected_tasks(args.profile, args.seed)
    components = ["terminal", "deepswe", "sweatlas"] if args.component == "all" else [args.component]

    if args.action == "plan":
        print(json.dumps({c: samples[c] for c in components}, indent=2))
        for component in components:
            print(redacted_command(build_command(component, samples[component], args.agent, args.model, args.profile, args.concurrency, args.codex_effort)))
        return 0

    if args.action == "summarize":
        if not args.result:
            raise SystemExit("sample_runner: --result is required for summarize")
        print(json.dumps(summarize(args.result), indent=2))
        return 0

    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path.cwd())
    for component in components:
        cmd = build_command(component, samples[component], args.agent, args.model, args.profile, args.concurrency, args.codex_effort)
        print("sample_runner: running", component, "tasks", len(samples[component]))
        print("sample_runner:", redacted_command(cmd))
        completed = subprocess.run(cmd, env=env)
        if completed.returncode != 0:
            return completed.returncode
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
