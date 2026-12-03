from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from typing import Final

DEFAULT_AGENT_MAX_SECONDS: Final = 2700
DEFAULT_AGENT_TIMEOUT_SECONDS: Final = 2760
DEFAULT_AGENT_KILL_AFTER_SECONDS: Final = 30
DEFAULT_MAX_TOKENS: Final = 8192
DEFAULT_MAX_STEPS: Final = 64
DEFAULT_TOOL_TIMEOUT_SECONDS: Final = 120
DEFAULT_EFFORT: Final = "max"
DEFAULT_BOOTSTRAP_PYTHON: Final = False
GENERATED_ARTIFACT_PATTERNS: Final = (
    "*.aux",
    "*.dvi",
    "*.fls",
    "*.fdb_latexmk",
    "*.log",
    "*.out",
    "*.pdf",
    "*.synctex.gz",
)
DEFAULT_VERIFY_COMMAND: Final = (
    "if [ -f check.py ]; then "
    "if command -v python3 >/dev/null 2>&1; then python3 check.py; "
    "elif command -v python >/dev/null 2>&1; then python check.py; "
    "else printf '%s\\n' 'check.py exists but no python runtime is installed' >&2; exit 127; fi; "
    "elif [ -f Cargo.toml ]; then cargo test --quiet --no-run; "
    "elif [ -f go.mod ]; then go test ./... -run '^$'; "
    "elif [ -f package.json ]; then "
    "if command -v npm >/dev/null 2>&1; then npm run -s build --if-present; "
    "elif command -v pnpm >/dev/null 2>&1; then pnpm -s run build --if-present; "
    "elif command -v bun >/dev/null 2>&1; then bun run --if-present build; "
    "elif command -v node >/dev/null 2>&1; then "
    "find . -maxdepth 4 -type f -name '*.js' -exec node --check {} +; "
    "else printf '%s\\n' 'package.json exists but no JavaScript runtime is installed' >&2; exit 127; fi; "
    "else PYTHON_BIN=$(command -v python3 || command -v python || true); "
    "if [ -z \"$PYTHON_BIN\" ]; then printf '%s\\n' 'no python runtime is installed' >&2; exit 127; fi; "
    "find . "
    "-path '*/.*' -prune -o "
    "-path '*/__pycache__' -prune -o "
    "-path './venv' -prune -o "
    "-path './.venv' -prune -o "
    "-type f -name '*.py' -exec \"$PYTHON_BIN\" -m py_compile {} +; "
    "fi"
)
AA_PROFILE_WORKERS_TOML: Final = """
[[workers]]
role = "scout"
model = "openai/gpt-oss-120b"
model_revision = "pinned-2026-06-24-openrouter-models"
max_tokens = 8000
max_wall_seconds = 300
max_cost_micros = 50000

[[workers]]
role = "search"
model = "qwen/qwen3-coder"
model_revision = "pinned-2026-06-24-openrouter-models"
max_tokens = 6000
max_wall_seconds = 240
max_cost_micros = 50000

[[workers]]
role = "summarize"
model = "google/gemma-4-31b-it"
model_revision = "pinned-2026-06-24-openrouter-models"
max_tokens = 5000
max_wall_seconds = 180
max_cost_micros = 40000

[[workers]]
role = "review"
model = "moonshotai/kimi-k2.7-code"
model_revision = "pinned-2026-06-24-openrouter-models"
max_tokens = 12000
max_wall_seconds = 600
max_cost_micros = 80000

[[workers]]
role = "qa"
model = "qwen/qwen3-coder:free"
model_revision = "openrouter-available-2026-07-03"
max_tokens = 7000
max_wall_seconds = 300
max_cost_micros = 50000
"""


@dataclass(frozen=True, slots=True)
class CrazyGlmRunConfig:
    agent_max_seconds: int
    agent_timeout_seconds: int
    agent_kill_after_seconds: int
    max_tokens: int
    max_steps: int
    tool_timeout_seconds: int
    effort: str
    verify_command: str | None
    bootstrap_python: bool


def run_config_from_env() -> CrazyGlmRunConfig:
    return CrazyGlmRunConfig(
        agent_max_seconds=_int_env("AA_CRAZY_GLM_AGENT_MAX_SECONDS", DEFAULT_AGENT_MAX_SECONDS),
        agent_timeout_seconds=_int_env("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", DEFAULT_AGENT_TIMEOUT_SECONDS),
        agent_kill_after_seconds=_int_env("AA_CRAZY_GLM_AGENT_KILL_AFTER_SECONDS", DEFAULT_AGENT_KILL_AFTER_SECONDS),
        max_tokens=_int_env("AA_CRAZY_GLM_MAX_TOKENS", DEFAULT_MAX_TOKENS),
        max_steps=_int_env("AA_CRAZY_GLM_MAX_STEPS", DEFAULT_MAX_STEPS),
        tool_timeout_seconds=_int_env("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", DEFAULT_TOOL_TIMEOUT_SECONDS),
        effort=os.environ.get("AA_CRAZY_GLM_EFFORT", DEFAULT_EFFORT),
        verify_command=_verify_command_from_env(),
        bootstrap_python=_bool_env("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", DEFAULT_BOOTSTRAP_PYTHON),
    )


def build_code_task_command(instruction: str, config: CrazyGlmRunConfig | None = None) -> str:
    cfg = config or run_config_from_env()
    return (
        f"{_snapshot_command()}; "
        f"{_runtime_bootstrap_command(cfg)}; "
        f"{_timeout_prefix(cfg)}{_base_agent_command(instruction, cfg, include_verify=True)} "
        "--out /logs/agent/crazy-glm-run "
        "> /logs/agent/crazy-glm.stdout 2> /logs/agent/crazy-glm.stderr; "
        "rc=$?; "
        f"{_patch_artifact_command()}; "
        f"{_commit_workspace_command()}; "
        "exit $rc"
    )


def build_qna_task_command(instruction: str, config: CrazyGlmRunConfig | None = None) -> str:
    cfg = config or run_config_from_env()
    return (
        f"{_timeout_prefix(cfg)}{_base_agent_command(instruction, cfg, include_verify=False)} "
        "--answer-out /logs/agent/answer.raw --out /logs/agent/crazy-glm-run "
        "> /logs/agent/crazy-glm.stdout 2> /logs/agent/crazy-glm.stderr; "
        "rc=$?; "
        f"{_answer_artifact_command()}"
        "exit $rc"
    )


def _base_agent_command(instruction: str, config: CrazyGlmRunConfig, *, include_verify: bool) -> str:
    command = (
        "crazy-glm run --profile /tmp/crazy-glm-agent/profile.toml --agent-loop "
        f"--workspace /app --prompt {shlex.quote(instruction)} --effort {shlex.quote(config.effort)} "
        f"--max-seconds {config.agent_max_seconds} --max-tokens {config.max_tokens} "
        f"--max-steps {config.max_steps} --tool-timeout-seconds {config.tool_timeout_seconds}"
    )
    if include_verify and config.verify_command:
        command += f" --verify-command {shlex.quote(config.verify_command)}"
    return command


def _timeout_prefix(config: CrazyGlmRunConfig) -> str:
    return f"timeout -k {config.agent_kill_after_seconds}s {config.agent_timeout_seconds}s "


def _snapshot_command() -> str:
    return (
        "rm -rf /tmp/crazy-glm-app-before; "
        "mkdir -p /tmp/crazy-glm-app-before /logs/agent; "
        "cp -a /app/. /tmp/crazy-glm-app-before/ "
        "> /logs/agent/crazy-glm.snapshot.stderr 2>&1 || true; "
        "if command -v git >/dev/null 2>&1 && git -C /app rev-parse --is-inside-work-tree "
        ">> /logs/agent/crazy-glm.snapshot.stderr 2>&1; then "
        "git -C /app ls-files --others --exclude-standard | sort "
        "> /tmp/crazy-glm-initial-untracked "
        "2>> /logs/agent/crazy-glm.snapshot.stderr || true; "
        "git -C /app rev-parse HEAD > /tmp/crazy-glm-base-head "
        "2>> /logs/agent/crazy-glm.snapshot.stderr || true; "
        "else : > /tmp/crazy-glm-initial-untracked; fi"
    )


def _runtime_bootstrap_command(config: CrazyGlmRunConfig) -> str:
    if not config.bootstrap_python:
        return ":"
    return (
        "if ! command -v python3 >/dev/null 2>&1 && command -v apt-get >/dev/null 2>&1; then "
        "mkdir -p /logs/agent; "
        "DEBIAN_FRONTEND=noninteractive apt-get update -qq "
        "> /logs/agent/crazy-glm.bootstrap-python.log 2>&1 && "
        "DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3 "
        ">> /logs/agent/crazy-glm.bootstrap-python.log 2>&1; "
        "fi"
    )


def _patch_artifact_command() -> str:
    generated_case_patterns = _generated_artifact_case_patterns()
    generated_git_excludes = _generated_artifact_git_excludes()
    generated_diff_excludes = _generated_artifact_diff_excludes()
    return (
        "mkdir -p /logs/artifacts /logs/agent; "
        "if command -v git >/dev/null 2>&1 && git -C /app rev-parse --is-inside-work-tree "
        ">/logs/agent/crazy-glm.patch.stderr 2>&1; then "
        "git -C /app ls-files --others --exclude-standard | sort "
        "> /tmp/crazy-glm-current-untracked "
        "2>> /logs/agent/crazy-glm.patch.stderr || true; "
        "comm -13 /tmp/crazy-glm-initial-untracked /tmp/crazy-glm-current-untracked "
        "> /tmp/crazy-glm-new-untracked "
        "2>> /logs/agent/crazy-glm.patch.stderr || true; "
        "while IFS= read -r path; do "
        "[ -n \"$path\" ] || continue; "
        "case \"$path\" in "
        ".cache/*|.crazy-glm/*|.pytest_cache/*|.mypy_cache/*|.ruff_cache/*|"
        "node_modules/*|.venv/*|venv/*|target/*|*/__pycache__/*|"
        f"{generated_case_patterns}) continue ;; "
        "esac; "
        "case \"$path\" in "
        "*.py|*.pyi|*.rs|*.go|*.js|*.jsx|*.ts|*.tsx|*.mts|*.cts|*.json|*.toml|"
        "*.yaml|*.yml|*.md|*.html|*.css|*.scss|*.sh|*.c|*.cc|*.cpp|*.h|*.hpp|"
        "*.java|*.kt|*.rb|*.php|*.sql|*.y) ;; "
        "*) continue ;; "
        "esac; "
        "[ -f \"/app/$path\" ] || continue; "
        "size=$(wc -c < \"/app/$path\" 2>/dev/null || printf '%s' 9999999); "
        "[ \"$size\" -le 1048576 ] || continue; "
        "git -C /app add -N -- \"$path\" "
        ">> /logs/agent/crazy-glm.patch.stderr 2>&1 || true; "
        "done < /tmp/crazy-glm-new-untracked; "
        "git_base=$(cat /tmp/crazy-glm-base-head 2>/dev/null || printf 'HEAD'); "
        "git -C /app diff --binary \"$git_base\" -- . "
        "':(exclude).cache/**' ':(exclude).crazy-glm/**' ':(exclude).pytest_cache/**' "
        "':(exclude).mypy_cache/**' ':(exclude).ruff_cache/**' ':(exclude)node_modules/**' "
        "':(exclude).venv/**' ':(exclude)venv/**' ':(exclude)target/**' "
        f"':(exclude)**/__pycache__/**' {generated_git_excludes} > /logs/artifacts/model.patch "
        "2>> /logs/agent/crazy-glm.patch.stderr || true; "
        "elif command -v diff >/dev/null 2>&1 && [ -d /tmp/crazy-glm-app-before ]; then "
        "diff -ruN --exclude=.git --exclude=.cache --exclude=.crazy-glm "
        "--exclude=.pytest_cache --exclude=.mypy_cache --exclude=.ruff_cache "
        "--exclude=node_modules --exclude=.venv --exclude=venv --exclude=target "
        f"--exclude=__pycache__ {generated_diff_excludes} /tmp/crazy-glm-app-before /app "
        "| sed 's#--- /tmp/crazy-glm-app-before/#--- a/#; s#+++ /app/#+++ b/#' "
        "> /logs/artifacts/model.patch 2>> /logs/agent/crazy-glm.patch.stderr || true; "
        "else "
        "printf '%s\n' 'no git or diff available for model.patch export' "
        ">> /logs/agent/crazy-glm.patch.stderr; "
        ": > /logs/artifacts/model.patch; "
        "fi; "
        "wc -c /logs/artifacts/model.patch > /logs/agent/crazy-glm.patch.bytes || true"
    )


def _commit_workspace_command() -> str:
    generated_case_patterns = _generated_artifact_case_patterns()
    return (
        "if command -v git >/dev/null 2>&1 && git -C /app rev-parse --is-inside-work-tree "
        ">> /logs/agent/crazy-glm.commit.stderr 2>&1; then "
        "git -C /app config user.name 'Crazy GLM' "
        ">> /logs/agent/crazy-glm.commit.stderr 2>&1 || true; "
        "git -C /app config user.email 'crazy-glm@local.invalid' "
        ">> /logs/agent/crazy-glm.commit.stderr 2>&1 || true; "
        "git -C /app add -u >> /logs/agent/crazy-glm.commit.stderr 2>&1 || true; "
        "git -C /app ls-files --others --exclude-standard | sort "
        "> /tmp/crazy-glm-current-untracked "
        "2>> /logs/agent/crazy-glm.commit.stderr || true; "
        "comm -13 /tmp/crazy-glm-initial-untracked /tmp/crazy-glm-current-untracked "
        "> /tmp/crazy-glm-new-untracked "
        "2>> /logs/agent/crazy-glm.commit.stderr || true; "
        "while IFS= read -r path; do "
        "[ -n \"$path\" ] || continue; "
        "case \"$path\" in "
        ".cache/*|.crazy-glm/*|.pytest_cache/*|.mypy_cache/*|.ruff_cache/*|"
        "node_modules/*|.venv/*|venv/*|target/*|*/__pycache__/*|"
        f"{generated_case_patterns}) continue ;; "
        "esac; "
        "case \"$path\" in "
        "*.py|*.pyi|*.rs|*.go|*.js|*.jsx|*.ts|*.tsx|*.mts|*.cts|*.json|*.toml|"
        "*.yaml|*.yml|*.md|*.html|*.css|*.scss|*.sh|*.c|*.cc|*.cpp|*.h|*.hpp|"
        "*.java|*.kt|*.rb|*.php|*.sql|*.y) ;; "
        "*) continue ;; "
        "esac; "
        "[ -f \"/app/$path\" ] || continue; "
        "size=$(wc -c < \"/app/$path\" 2>/dev/null || printf '%s' 9999999); "
        "[ \"$size\" -le 1048576 ] || continue; "
        "git -C /app add -- \"$path\" "
        ">> /logs/agent/crazy-glm.commit.stderr 2>&1 || true; "
        "done < /tmp/crazy-glm-new-untracked; "
        "if ! git -C /app diff --cached --quiet --exit-code "
        ">> /logs/agent/crazy-glm.commit.stderr 2>&1; then "
        "git -C /app commit -q --no-verify -m 'Crazy GLM benchmark submission' "
        ">> /logs/agent/crazy-glm.commit.stderr 2>&1 || true; "
        "fi; "
        "fi"
    )


def _generated_artifact_case_patterns() -> str:
    return "|".join(f"{pattern}|*/{pattern}" for pattern in GENERATED_ARTIFACT_PATTERNS)


def _generated_artifact_git_excludes() -> str:
    return " ".join(f"':(exclude)**/{pattern}'" for pattern in GENERATED_ARTIFACT_PATTERNS)


def _generated_artifact_diff_excludes() -> str:
    return " ".join(f"--exclude={pattern}" for pattern in GENERATED_ARTIFACT_PATTERNS)


def _answer_artifact_command() -> str:
    return (
        "python3 - <<'PY'\n"
        "from pathlib import Path\n"
        "raw = Path('/logs/agent/answer.raw')\n"
        "ans = raw.read_text(errors='replace').strip() if raw.exists() else ''\n"
        "Path('/logs/agent/answer.txt').write_text('<<FINAL_ANSWER>>\\n' + ans + '\\n<<FINAL_ANSWER>>\\n')\n"
        "PY\n"
    )


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return int(raw)


def _bool_env(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _verify_command_from_env() -> str | None:
    raw = os.environ.get("AA_CRAZY_GLM_VERIFY_COMMAND")
    if raw is None:
        return DEFAULT_VERIFY_COMMAND
    value = raw.strip()
    if value.lower() in {"", "none", "off", "false", "0"}:
        return None
    return value
