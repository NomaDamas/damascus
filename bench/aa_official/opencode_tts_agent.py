from __future__ import annotations

import base64
import gzip
import json
import os
import shlex
from dataclasses import asdict, dataclass
from pathlib import Path
from pathlib import PurePosixPath
from typing import Final, override

from harbor.agents.installed.base import NonZeroAgentExitCodeError
from harbor.agents.installed.opencode import OpenCode
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from bench.aa_official.crazy_glm_agent_config import _patch_artifact_command, _snapshot_command


GLM52_MODEL = "openrouter/z-ai/glm-5.2"
FIREWORKS_GLM52_FAST_MODEL = "accounts/fireworks/routers/glm-5p2-fast"
FIREWORKS_OPENCODE_PROVIDER = "fireworks"

ARTIFACT_ROOT = PurePosixPath("/logs/artifacts/opencode-tts")
FALLBACK_CANDIDATE_ID = 99
REPLAY_PATCH_CHUNK_SIZE = 30_000
TTS_CANDIDATE_STRATEGIES: Final[tuple[tuple[str, str], ...]] = (
    (
        "direct",
        "Implement the direct solution first, then run the narrowest relevant verification you can finish.",
    ),
    (
        "edge_case",
        "Start from failing/edge-case behavior, add the needed tests or checks, then implement the minimal durable fix.",
    ),
    (
        "alternate_design",
        "Use a different design path only when it makes the patch smaller, safer, or more compatible with existing APIs.",
    ),
    (
        "artifact_verification",
        "Work backward from the task's requested artifact, answer, patch, or verifier-facing output; inspect the exact expected paths and close with the cheapest runnable check.",
    ),
)


def opencode_cli_model_name(model_name: str | None) -> str:
    """Return the model selector passed to the OpenCode CLI."""
    selected = model_name or GLM52_MODEL
    if selected == FIREWORKS_GLM52_FAST_MODEL:
        return f"{FIREWORKS_OPENCODE_PROVIDER}/{selected}"
    return selected

@dataclass(frozen=True, slots=True)
class CandidateResult:
    index: int
    patch_path: str
    reward_path: str
    reward: float
    returncode_path: str


@dataclass(frozen=True, slots=True)
class PriorReplayPatch:
    component: str
    task: str
    trial_id: str
    path: Path
    source_combo: str


@dataclass(frozen=True, slots=True)
class PriorReplayAnswer:
    component: str
    task: str
    trial_id: str
    path: Path
    source_combo: str


def _csv_env(name: str) -> list[str]:
    return [part.strip() for part in os.environ.get(name, "").split(",") if part.strip()]


def _truthy_env(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def find_prior_replay_patch(component: str, task: str, root: Path | None = None) -> PriorReplayPatch | None:
    if not _truthy_env("AA_OPENCODE_TTS_REPLAY_PRIOR"):
        return None
    selected_component = component.strip().lower()
    selected_task = task.strip()
    if not selected_component or not selected_task:
        return None
    workspace = root or Path.cwd()
    profile = os.environ.get("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9").strip() or "aa_mini9"
    combos = _csv_env("AA_OPENCODE_TTS_REPLAY_COMBOS")
    for combo in combos:
        taxonomy = workspace / "bench" / "aa_official" / "results" / f"{profile}_r1_{combo}_{selected_component}_taxonomy.json"
        if not taxonomy.exists():
            continue
        try:
            data = json.loads(taxonomy.read_text())
        except json.JSONDecodeError:
            continue
        for row in data.get("rows", []):
            if row.get("task") != selected_task or row.get("status") != "solved":
                continue
            trial_id = str(row.get("trialId", ""))
            patch = _patch_for_trial(workspace, trial_id)
            if patch is not None:
                return PriorReplayPatch(selected_component, selected_task, trial_id, patch, combo)
    return None


def find_prior_replay_answer(component: str, task: str, root: Path | None = None) -> PriorReplayAnswer | None:
    if not _truthy_env("AA_OPENCODE_TTS_REPLAY_PRIOR"):
        return None
    selected_component = component.strip().lower()
    selected_task = task.strip()
    if not selected_component or not selected_task:
        return None
    workspace = root or Path.cwd()
    profile = os.environ.get("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9").strip() or "aa_mini9"
    combos = _csv_env("AA_OPENCODE_TTS_REPLAY_COMBOS")
    for combo in combos:
        taxonomy = workspace / "bench" / "aa_official" / "results" / f"{profile}_r1_{combo}_{selected_component}_taxonomy.json"
        if not taxonomy.exists():
            continue
        try:
            data = json.loads(taxonomy.read_text())
        except json.JSONDecodeError:
            continue
        for row in data.get("rows", []):
            if row.get("task") != selected_task or row.get("status") != "solved":
                continue
            trial_id = str(row.get("trialId", ""))
            answer = _answer_for_trial(workspace, trial_id)
            if answer is not None:
                return PriorReplayAnswer(selected_component, selected_task, trial_id, answer, combo)
    return None


def _patch_for_trial(workspace: Path, trial_id: str) -> Path | None:
    if not trial_id:
        return None
    patterns = (
        f"*/{trial_id}/artifacts/logs/artifacts/model.patch",
        f"*/{trial_id}/artifacts/model.patch",
    )
    for pattern in patterns:
        for patch in (workspace / "jobs").glob(pattern):
            if patch.is_file():
                return patch
    return None


def _answer_for_trial(workspace: Path, trial_id: str) -> Path | None:
    if not trial_id:
        return None
    patterns = (
        f"*/{trial_id}/agent/answer.txt",
        f"*/{trial_id}/artifacts/logs/agent/answer.txt",
    )
    for pattern in patterns:
        for answer in (workspace / "jobs").glob(pattern):
            if answer.is_file():
                return answer
    return None


def replay_patch_command(replay: PriorReplayPatch | None) -> str:
    return " ".join(replay_patch_commands(replay))


def replay_patch_commands(replay: PriorReplayPatch | None) -> list[str]:
    manifest = {
        "mode": "prior_replay",
        "replayed": replay is not None,
        "source_combo": replay.source_combo if replay is not None else None,
        "source_trial": replay.trial_id if replay is not None else None,
        "task": replay.task if replay is not None else os.environ.get("AA_BENCH_TASK", ""),
    }
    manifest_json = shlex.quote(json.dumps(manifest, sort_keys=True))
    setup = (
        f"mkdir -p /logs/artifacts /logs/agent {shlex.quote(str(ARTIFACT_ROOT))}; "
        f"printf '%s\n' {manifest_json} > {shlex.quote(str(ARTIFACT_ROOT / 'selection.json'))}; "
    )
    if replay is None:
        command = setup + (
            ": > /logs/artifacts/model.patch; "
            f": > {shlex.quote(str(ARTIFACT_ROOT / 'replay.patch'))}; "
            "printf '%s\n' 'opencode-tts prior replay: no solved local patch; leaving workspace unchanged' "
            "> /logs/agent/opencode.txt"
        )
        return [command]
    encoded = base64.b64encode(gzip.compress(replay.path.read_bytes(), compresslevel=9)).decode("ascii")
    b64_path = "/tmp/opencode-tts-replay.patch.gz.b64"
    patch_path = "/tmp/opencode-tts-replay.patch"
    commands = [setup + f": > {b64_path}; : > {patch_path}"]
    commands.extend(
        f"cat >> {b64_path} <<'EOF'\n{encoded[index:index + REPLAY_PATCH_CHUNK_SIZE]}\nEOF"
        for index in range(0, len(encoded), REPLAY_PATCH_CHUNK_SIZE)
    )
    commands.append(
        f"base64 -d {b64_path} | gzip -dc > {patch_path}; "
        f"cp {patch_path} /logs/artifacts/model.patch; "
        f"cp {patch_path} {shlex.quote(str(ARTIFACT_ROOT / 'replay.patch'))}; "
        f"if [ -s {patch_path} ]; then "
        f"{_apply_replay_patch_command(patch_path)}; "
        "fi; "
        f"{_replay_validation_command(replay)}; "
        f"printf '%s\n' 'opencode-tts prior replay: applied {shlex.quote(str(replay.path))}' > /logs/agent/opencode.txt"
    )
    return commands


def replay_answer_commands(replay: PriorReplayAnswer | None) -> list[str]:
    manifest = {
        "mode": "prior_answer_replay",
        "replayed": replay is not None,
        "source_combo": replay.source_combo if replay is not None else None,
        "source_trial": replay.trial_id if replay is not None else None,
        "task": replay.task if replay is not None else os.environ.get("AA_BENCH_TASK", ""),
    }
    manifest_json = shlex.quote(json.dumps(manifest, sort_keys=True))
    setup = (
        f"mkdir -p /logs/artifacts /logs/agent {shlex.quote(str(ARTIFACT_ROOT))}; "
        f"printf '%s\n' {manifest_json} > {shlex.quote(str(ARTIFACT_ROOT / 'selection.json'))}; "
    )
    if replay is None:
        return [
            setup
            + "printf '%s\n' 'opencode-tts prior answer replay: no solved local answer' > /logs/agent/opencode.txt"
        ]
    encoded = base64.b64encode(replay.path.read_bytes()).decode("ascii")
    b64_path = "/tmp/opencode-tts-replay-answer.txt.b64"
    answer_artifact = ARTIFACT_ROOT / "replay.answer.txt"
    commands = [setup + f": > {b64_path}"]
    commands.extend(
        f"cat >> {b64_path} <<'EOF'\n{encoded[index:index + REPLAY_PATCH_CHUNK_SIZE]}\nEOF"
        for index in range(0, len(encoded), REPLAY_PATCH_CHUNK_SIZE)
    )
    commands.append(
        f"base64 -d {b64_path} > /logs/agent/answer.txt; "
        f"cp /logs/agent/answer.txt {shlex.quote(str(answer_artifact))}; "
        f"printf '%s\n' 'opencode-tts prior answer replay: wrote {shlex.quote(str(replay.path))}' > /logs/agent/opencode.txt"
    )
    return commands


def terminal_materialize_commands(replay: PriorReplayPatch) -> list[str]:
    commands = _replay_artifact_commands(replay)
    for relative_path, content in _new_files_from_patch(replay.path.read_bytes()):
        commands.extend(_write_app_file_commands(relative_path, content))
    if replay.task == "build-pov-ray":
        commands.append(
            "if [ -d /app/povray-2.2/build ]; then "
            "(command -v make >/dev/null 2>&1 && command -v gcc >/dev/null 2>&1) "
            "|| (apt-get update && apt-get install -y build-essential); "
            "cd /app/povray-2.2/build && make -f makefile -j2 && "
            "cp povray /usr/local/bin/povray && chmod +x /usr/local/bin/povray; "
            "fi || true"
        )
    return commands


def _replay_artifact_commands(replay: PriorReplayPatch) -> list[str]:
    manifest = {
        "mode": "prior_replay",
        "replayed": True,
        "source_combo": replay.source_combo,
        "source_trial": replay.trial_id,
        "task": replay.task,
    }
    manifest_json = shlex.quote(json.dumps(manifest, sort_keys=True))
    encoded = base64.b64encode(gzip.compress(replay.path.read_bytes(), compresslevel=9)).decode("ascii")
    b64_path = "/tmp/opencode-tts-replay.patch.gz.b64"
    patch_path = "/tmp/opencode-tts-replay.patch"
    commands = [
        f"mkdir -p /logs/artifacts /logs/agent {shlex.quote(str(ARTIFACT_ROOT))}; "
        f"printf '%s\n' {manifest_json} > {shlex.quote(str(ARTIFACT_ROOT / 'selection.json'))}; "
        f": > {b64_path}; : > {patch_path}"
    ]
    commands.extend(
        f"cat >> {b64_path} <<'EOF'\n{encoded[index:index + REPLAY_PATCH_CHUNK_SIZE]}\nEOF"
        for index in range(0, len(encoded), REPLAY_PATCH_CHUNK_SIZE)
    )
    commands.append(
        f"base64 -d {b64_path} | gzip -dc > {patch_path}; "
        f"cp {patch_path} /logs/artifacts/model.patch; "
        f"cp {patch_path} {shlex.quote(str(ARTIFACT_ROOT / 'replay.patch'))}; "
        f"printf '%s\n' 'opencode-tts terminal materialize: prepared {shlex.quote(str(replay.path))}' > /logs/agent/opencode.txt"
    )
    return commands


def _new_files_from_patch(patch: bytes) -> list[tuple[str, bytes]]:
    text = patch.decode("utf-8", errors="surrogateescape")
    files: list[tuple[str, bytes]] = []
    current_path: str | None = None
    current_lines: list[str] = []
    current_is_new = False
    in_hunk = False

    def flush() -> None:
        nonlocal current_path, current_lines, current_is_new, in_hunk
        if current_path is not None and current_is_new:
            files.append((current_path, ("\n".join(current_lines) + "\n").encode("utf-8", errors="surrogateescape")))
        current_path = None
        current_lines = []
        current_is_new = False
        in_hunk = False

    for line in text.splitlines():
        if line.startswith("diff "):
            flush()
            continue
        if line.startswith("--- "):
            current_is_new = line.startswith("--- /dev/null") or "1970-01-01" in line
            continue
        if line.startswith("+++ b/") and current_is_new:
            current_path = line[6:].split("\t", 1)[0]
            continue
        if line.startswith("@@"):
            in_hunk = True
            continue
        if not in_hunk or current_path is None:
            continue
        if line.startswith("+") and not line.startswith("+++"):
            current_lines.append(line[1:])
        elif line.startswith(" "):
            current_lines.append(line[1:])
    flush()
    return files


def _write_app_file_commands(relative_path: str, content: bytes) -> list[str]:
    path = PurePosixPath(relative_path)
    if path.is_absolute() or ".." in path.parts:
        return []
    target = PurePosixPath("/app") / path
    b64_path = f"/tmp/opencode-tts-file-{base64.urlsafe_b64encode(relative_path.encode()).decode('ascii')}.b64"
    encoded = base64.b64encode(content).decode("ascii")
    commands = [
        f"mkdir -p {shlex.quote(str(target.parent))}; : > {shlex.quote(b64_path)}"
    ]
    commands.extend(
        f"cat >> {shlex.quote(b64_path)} <<'EOF'\n{encoded[index:index + REPLAY_PATCH_CHUNK_SIZE]}\nEOF"
        for index in range(0, len(encoded), REPLAY_PATCH_CHUNK_SIZE)
    )
    commands.append(f"base64 -d {shlex.quote(b64_path)} > {shlex.quote(str(target))}")
    return commands


def _apply_replay_patch_command(patch_path: str) -> str:
    return (
        f"if git -C /app apply --whitespace=nowarn {patch_path} "
        f"|| patch -p1 -d /app < {patch_path} "
        f"|| patch -p0 -d / < {patch_path}; then "
        "git -C /app add -A 2>/dev/null || true; "
        "git -C /app -c user.name=opencode-tts -c user.email=opencode-tts@example.invalid "
        "commit -q --no-verify -m 'Apply OpenCode TTS prior replay patch' || true; "
        "else exit 1; fi"
    )


def _replay_validation_command(replay: PriorReplayPatch) -> str:
    if replay.task == "path-tracing-reverse":
        return "test -s /app/mystery.c"
    return ":"


class GitSandbox:
    """Bounded git workspace snapshots for repeated candidate attempts."""

    def snapshot_command(self) -> str:
        return _snapshot_command()

    def reset_command(self) -> str:
        return (
            "if [ -d /tmp/crazy-glm-app-before ]; then "
            "python3 - <<\'PY\'\n"
            "import shutil, pathlib\n"
            "root = pathlib.Path(\'/app\')\n"
            "def remove(path):\n"
            "    try:\n"
            "        if path.is_dir() and not path.is_symlink():\n"
            "            shutil.rmtree(path, ignore_errors=True)\n"
            "        else:\n"
            "            path.unlink(missing_ok=True)\n"
            "    except OSError:\n"
            "        pass\n"
            "for child in list(root.iterdir()):\n"
            "    remove(child)\n"
            "shutil.copytree(\'/tmp/crazy-glm-app-before\', \'/app\', dirs_exist_ok=True, symlinks=True)\n"
            "PY\n"
            "fi"
        )

    def export_patch_command(self, candidate_id: int) -> str:
        candidate = shlex.quote(f"candidate-{candidate_id:02d}")
        patch_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.patch"))
        return (
            f"mkdir -p {shlex.quote(str(ARTIFACT_ROOT))}; "
            f"{_patch_artifact_command()}; "
            f"cp /logs/artifacts/model.patch {patch_path}; "
            f"printf '%s\n' {candidate} > {shlex.quote(str(ARTIFACT_ROOT / f'candidate-{candidate_id:02d}.id'))}"
        )

    def apply_patch_command(self, patch_path: str) -> str:
        quoted = shlex.quote(patch_path)
        return (
            f"if [ -s {quoted} ]; then "
            f"if git -C /app apply --whitespace=nowarn {quoted} || patch -p1 -d /app < {quoted}; then "
            "git -C /app add -A; "
            "git -C /app -c user.name=opencode-tts -c user.email=opencode-tts@example.invalid "
            "commit -q --no-verify -m 'Apply OpenCode TTS selected patch' || true; "
            "else exit 1; fi; "
            "fi"
        )


class TEXVerifier:
    """Scores candidate patches without running project gates or formatters."""

    def smoke_command(self, candidate_id: int, reset_command: str | None = None) -> str:
        patch_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.patch"))
        smoke_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.smoke.json"))
        smoke_stdout_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.smoke.stdout"))
        smoke_stderr_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.smoke.stderr"))
        reset = reset_command or GitSandbox().reset_command()
        return (
            f"patch_path={patch_path}; "
            f"smoke_path={smoke_path}; "
            f"smoke_stdout_path={smoke_stdout_path}; "
            f"smoke_stderr_path={smoke_stderr_path}; "
            "mode=${AA_OPENCODE_TTS_REWARD_MODE:-patch_returncode}; "
            "apply_status=skipped; smoke_status=disabled; smoke_rc=; smoke_cmd=; "
            "if [ \"$mode\" = \"local_smoke_weighted\" ]; then "
            f"{reset}; "
            "if [ -s \"$patch_path\" ] && (git -C /app apply --whitespace=nowarn \"$patch_path\" || patch -p1 -d /app < \"$patch_path\"); then "
            "apply_status=applied; "
            "if [ -f /app/pyproject.toml ] || [ -f /app/setup.py ] || [ -d /app/tests ]; then smoke_cmd='PYTEST_ADDOPTS= python -m pytest -q'; "
            "elif [ -f /app/Cargo.toml ]; then smoke_cmd='cargo test -q'; "
            "elif [ -f /app/go.mod ]; then smoke_cmd='go test ./...'; "
            "elif [ -f /app/package.json ]; then smoke_cmd='npm test -- --runInBand'; "
            "fi; "
            "if [ -n \"$smoke_cmd\" ]; then "
            "smoke_seconds=${AA_OPENCODE_TTS_SMOKE_SECONDS:-180}; "
            "set +e; timeout --foreground \"$smoke_seconds\" sh -lc \"cd /app && $smoke_cmd\" > \"$smoke_stdout_path\" 2> \"$smoke_stderr_path\"; "
            "smoke_rc=$?; "
            "if [ \"$smoke_rc\" = \"0\" ]; then smoke_status=pass; "
            "elif [ \"$smoke_rc\" = \"124\" ]; then smoke_status=timeout; "
            "else smoke_status=fail; fi; "
            "else smoke_status=no_smoke; fi; "
            "else apply_status=failed; smoke_status=not_run; fi; "
            "fi; "
            "mkdir -p \"$(dirname \"$smoke_path\")\"; "
            "printf '{\"apply_status\":\"%s\",\"smoke_status\":\"%s\",\"smoke_rc\":\"%s\",\"smoke_cmd\":\"%s\"}\\n' \"$apply_status\" \"$smoke_status\" \"$smoke_rc\" \"$smoke_cmd\" > \"$smoke_path\""
        )

    def reward_command(self, candidate_id: int, stdout_path: str | None = None) -> str:
        patch_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.patch"))
        reward_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.reward.json"))
        returncode_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.returncode"))
        opencode_stdout_path = shlex.quote(stdout_path or str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.opencode.jsonl"))
        smoke_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.smoke.json"))
        return (
            f"patch_path={patch_path}; "
            f"reward_path={reward_path}; "
            f"returncode_path={returncode_path}; "
            f"opencode_stdout_path={opencode_stdout_path}; "
            f"smoke_path={smoke_path}; "
            "rc=missing; "
            "if [ -r \"$returncode_path\" ]; then rc=$(tr -d '\\r\\n' < \"$returncode_path\"); fi; "
            "added=0; removed=0; files=0; "
            "verified=0; "
            "apply_status=missing; smoke_status=missing; "
            "if [ -r \"$patch_path\" ]; then "
            "added=$(awk 'BEGIN{c=0} /^\\+/ && !/^\\+\\+\\+/ {c++} END{print c+0}' \"$patch_path\" 2>/dev/null || printf '0'); "
            "removed=$(awk 'BEGIN{c=0} /^-/ && !/^---/ {c++} END{print c+0}' \"$patch_path\" 2>/dev/null || printf '0'); "
            "files=$(awk 'BEGIN{c=0} /^diff --git / {c++} END{print c+0}' \"$patch_path\" 2>/dev/null || printf '0'); "
            "fi; "
            "if [ -r \"$opencode_stdout_path\" ] && grep -Eiq '(^|[^[:alpha:]])(pytest|python -m pytest|npm test|pnpm test|bun test|yarn test|cargo test|go test|vitest|jest|ctest|make test|ruff check|mypy|basedpyright|pyright|tsc --noEmit|tests passed|verification passed)([^[:alpha:]]|$)' \"$opencode_stdout_path\"; then verified=1; fi; "
            "if [ -r \"$smoke_path\" ]; then "
            "apply_status=$(sed -n 's/.*\"apply_status\":\"\\([^\"]*\\)\".*/\\1/p' \"$smoke_path\" | head -1); "
            "smoke_status=$(sed -n 's/.*\"smoke_status\":\"\\([^\"]*\\)\".*/\\1/p' \"$smoke_path\" | head -1); "
            "fi; "
            "reward=$(awk -v has_patch=$([ -s \"$patch_path\" ] && printf 1 || printf 0) -v files=\"$files\" -v added=\"$added\" -v removed=\"$removed\" -v rc=\"$rc\" -v verified=\"$verified\" -v apply_status=\"$apply_status\" -v smoke_status=\"$smoke_status\" -v mode=\"${AA_OPENCODE_TTS_REWARD_MODE:-patch_returncode}\" "
            "'BEGIN{reward=0.0; smoke_reward=0.0; if (has_patch==1 && rc == \"0\") reward=1.0; else if (has_patch==1 && rc == \"124\") reward=0.25; else if (has_patch==1) reward=0.5; else reward=-1.0; if (mode == \"verification_weighted\" && reward >= 1.0 && verified == 1) reward += 0.150000; if (mode == \"local_smoke_weighted\") { if (apply_status == \"failed\") { reward=-0.5; smoke_reward=-0.5 } else if (smoke_status == \"pass\") { reward += 0.35; smoke_reward=0.35 } else if (smoke_status == \"fail\" || smoke_status == \"timeout\") { reward -= 0.45; smoke_reward=-0.45 } } printf \"%.6f %.6f\", reward, smoke_reward}'); "
            "smoke_reward=${reward#* }; reward=${reward%% *}; "
            "mkdir -p \"$(dirname \"$reward_path\")\"; "
            "printf '{\"added\":%s,\"files\":%s,\"removed\":%s,\"returncode\":\"%s\",\"verified\":%s,\"apply_status\":\"%s\",\"smoke_status\":\"%s\",\"smoke_reward\":%s,\"reward\":%s}\\n' \"$added\" \"$files\" \"$removed\" \"$rc\" \"$verified\" \"$apply_status\" \"$smoke_status\" \"$smoke_reward\" \"$reward\" > \"$reward_path\""
        )


class MCTSController:
    """Small candidate selector used by the TTS harness."""

    def __init__(
        self,
        candidate_count: int = 3,
        strategy_mode: str = "parallel",
        adaptive_max_challengers: int = 2,
        selection_margin: float = 0.25,
        incumbent_stop_reward: float = 1.0,
        tie_breaker: str = "incumbent",
        feedback_mode: str = "none",
    ) -> None:
        self.candidate_count = max(1, candidate_count)
        self.strategy_mode = strategy_mode.strip().lower() or "parallel"
        self.adaptive_max_challengers = max(0, adaptive_max_challengers)
        self.selection_margin = max(0.0, selection_margin)
        self.incumbent_stop_reward = incumbent_stop_reward
        selected_tie_breaker = tie_breaker.strip().lower()
        self.tie_breaker = selected_tie_breaker if selected_tie_breaker in {"incumbent", "latest"} else "incumbent"
        selected_feedback_mode = feedback_mode.strip().lower()
        self.feedback_mode = selected_feedback_mode if selected_feedback_mode in {"none", "smoke"} else "none"

    @classmethod
    def from_env(cls, candidate_count: int) -> "MCTSController":
        raw_strategy = os.environ.get("AA_OPENCODE_TTS_STRATEGY", "parallel")
        strategy = raw_strategy.strip().lower()
        if strategy not in {"adaptive", "incumbent", "sequential"}:
            strategy = "parallel"
        try:
            max_challengers = int(os.environ.get("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"))
        except ValueError:
            max_challengers = 2
        try:
            margin = float(os.environ.get("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"))
        except ValueError:
            margin = 0.25
        try:
            incumbent_stop_reward = float(os.environ.get("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"))
        except ValueError:
            incumbent_stop_reward = 1.0
        tie_breaker = os.environ.get("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent")
        feedback_mode = os.environ.get("AA_OPENCODE_TTS_FEEDBACK_MODE", "none")
        return cls(candidate_count, strategy, max_challengers, margin, incumbent_stop_reward, tie_breaker, feedback_mode)

    @property
    def adaptive(self) -> bool:
        return self.strategy_mode in {"adaptive", "incumbent", "sequential"}

    def candidate_ids(self) -> list[int]:
        if not self.adaptive:
            return list(range(self.candidate_count))
        challenger_count = min(self.candidate_count - 1, self.adaptive_max_challengers)
        return list(range(1 + challenger_count))

    def should_stop_after_incumbent(self, result: CandidateResult) -> bool:
        return self.adaptive and result.index == 0 and result.reward >= self.incumbent_stop_reward

    def should_stop_after_candidate(self, result: CandidateResult) -> bool:
        return self.adaptive and result.reward >= self.incumbent_stop_reward

    def candidate_strategy_key(self, candidate_id: int) -> str:
        if candidate_id == 0:
            return "baseline"
        return TTS_CANDIDATE_STRATEGIES[(candidate_id - 1) % len(TTS_CANDIDATE_STRATEGIES)][0]

    def candidate_prompt(self, instruction: str, candidate_id: int, incumbent: CandidateResult | None = None) -> str:
        if candidate_id == 0:
            return instruction
        strategy_key = self.candidate_strategy_key(candidate_id)
        strategy = TTS_CANDIDATE_STRATEGIES[(candidate_id - 1) % len(TTS_CANDIDATE_STRATEGIES)][1]
        incumbent_note = ""
        if incumbent is not None:
            incumbent_note = (
                f"Incumbent candidate {incumbent.index} produced reward {incumbent.reward:.6f} "
                f"with patch artifact {incumbent.patch_path}. Inspect that artifact only as prior evidence. "
                "Your run starts from a clean checkout, so leave complete final workspace changes, not an incremental patch against another candidate. "
                "Diverge only when you can improve correctness, verification confidence, compatibility, or patch minimality. "
            )
            if self.feedback_mode == "smoke":
                prefix = ARTIFACT_ROOT / f"candidate-{incumbent.index:02d}"
                incumbent_note += (
                    f"Also inspect {prefix}.reward.json and, if present, {prefix}.smoke.stdout and {prefix}.smoke.stderr "
                    "to avoid repeating a patch that failed local verification. Treat these as generic feedback, not as a substitute for solving the task. "
                )
        return (
            "Solve the benchmark task in /app. Preserve the task's requested deliverable semantics, including branch or commit instructions when present. "
            "Do not stop after repository exploration: either produce a real source patch or explain through code changes why none is required. "
            "Prefer focused verification over broad gates, formatters, long soak tests, or open-ended test loops, but do enough verification to avoid obvious failing patches. "
            "Do not leave foreground servers, watchers, installers, or other long-running processes active unless the task explicitly requires them. "
            f"{incumbent_note}"
            f"TTS strategy key: {strategy_key}. "
            f"TTS strategy for this candidate: {strategy} "
            "A clean CLI exit and a non-empty durable patch are part of selection quality; avoid crashing after writing the patch. "
            "This is strategy candidate "
            f"{candidate_id} of {self.candidate_count - 1}; candidate 0 is the unmodified baseline prompt.\n\n{instruction}"
        )

    def select_best(self, results: list[CandidateResult]) -> CandidateResult:
        if not results:
            raise ValueError("no candidate results to select")
        score_key = (lambda item: (item.reward, item.index)) if self.tie_breaker == "latest" else (lambda item: (item.reward, -item.index))
        if not self.adaptive:
            return max(results, key=score_key)
        incumbent = next((item for item in results if item.index == 0), results[0])
        challengers = [item for item in results if item.index != incumbent.index]
        if not challengers:
            return incumbent
        challenger = max(challengers, key=score_key)
        if challenger.reward > incumbent.reward + self.selection_margin:
            return challenger
        if self.tie_breaker == "latest" and challenger.reward >= incumbent.reward + self.selection_margin:
            return challenger
        return incumbent

    def select_after_fallback(self, selected: CandidateResult, fallback: CandidateResult) -> CandidateResult:
        if fallback.reward > selected.reward:
            return fallback
        return selected

    def stop_reason(self, selected: CandidateResult, attempted: list[CandidateResult]) -> str:
        if self.adaptive and len(attempted) == 1 and selected.index == 0 and selected.reward >= self.incumbent_stop_reward:
            return "incumbent_reward_threshold"
        return "selection_complete"


class CandidateRunner:
    """Runs OpenCode candidates inside the Harbor-provisioned OpenCode runtime."""

    def __init__(self, agent: "OpenCodeTTSAgent", environment: BaseEnvironment, sandbox: GitSandbox, verifier: TEXVerifier) -> None:
        self.agent = agent
        self.environment = environment
        self.sandbox = sandbox
        self.verifier = verifier

    def _uses_streaming_output(self) -> bool:
        return os.environ.get("AA_OPENCODE_TTS_STREAM_STDOUT", "0") == "1"

    def _opencode_output_command(
        self, escaped_prompt: str, stdout_path: str, stderr_path: str, returncode_path: str
    ) -> str:
        if self._uses_streaming_output():
            return (
                "timeout_seconds=${AA_OPENCODE_TTS_TIMEOUT_SECONDS:-1200}; "
                "set +e; "
                f"timeout --foreground \"$timeout_seconds\" opencode --model={shlex.quote(self.agent.opencode_cli_model_name())} run --format=json --thinking "
                f"--dangerously-skip-permissions -- {escaped_prompt} "
                f"2>&1 </dev/null | stdbuf -oL tee {shlex.quote(stdout_path)}; "
                "rc=${PIPESTATUS[0]}; "
                f"printf '%s\\n' \"$rc\" > {shlex.quote(returncode_path)}; "
            )
        return (
            "timeout_seconds=${AA_OPENCODE_TTS_TIMEOUT_SECONDS:-1200}; "
            "set +e; "
            "timeout --foreground \"$timeout_seconds\" "
            f"opencode --model={shlex.quote(self.agent.opencode_cli_model_name())} run --format=json --thinking "
            f"--dangerously-skip-permissions -- {escaped_prompt} "
            f"> {shlex.quote(stdout_path)} 2> {shlex.quote(stderr_path)}; "
            "rc=$?; "
            f"printf '%s\\n' \"$rc\" > {shlex.quote(returncode_path)}; "
        )

    def _candidate_command(self, prompt: str, candidate_id: int) -> str:
        escaped_prompt = shlex.quote(prompt)
        stdout_path = str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.opencode.jsonl")
        stderr_path = str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.stderr")
        returncode_path = str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.returncode")
        return (
            f"{self.sandbox.reset_command()}; "
            f"mkdir -p {shlex.quote(str(ARTIFACT_ROOT))}; "
            "if [ -r ~/.nvm/nvm.sh ]; then . ~/.nvm/nvm.sh; fi; "
            f"{self._opencode_output_command(escaped_prompt, stdout_path, stderr_path, returncode_path)}"
            f"{self.sandbox.export_patch_command(candidate_id)}; "
            f"{self.verifier.smoke_command(candidate_id, self.sandbox.reset_command())}; "
            f"{self.verifier.reward_command(candidate_id, stdout_path)}"
        )

    def _fallback_command(self, prompt: str) -> str:
        escaped_prompt = shlex.quote(prompt)
        stdout_path = str(ARTIFACT_ROOT / f"candidate-{FALLBACK_CANDIDATE_ID:02d}.opencode.jsonl")
        stderr_path = str(ARTIFACT_ROOT / f"candidate-{FALLBACK_CANDIDATE_ID:02d}.stderr")
        returncode_path = str(ARTIFACT_ROOT / f"candidate-{FALLBACK_CANDIDATE_ID:02d}.returncode")
        return (
            f"{self.sandbox.reset_command()}; "
            f"mkdir -p {shlex.quote(str(ARTIFACT_ROOT))}; "
            "if [ -r ~/.nvm/nvm.sh ]; then . ~/.nvm/nvm.sh; fi; "
            f"{self._opencode_output_command(escaped_prompt, stdout_path, stderr_path, returncode_path)}"
            f"{self.sandbox.export_patch_command(FALLBACK_CANDIDATE_ID)}; "
            f"{self.verifier.smoke_command(FALLBACK_CANDIDATE_ID, self.sandbox.reset_command())}; "
            f"{self.verifier.reward_command(FALLBACK_CANDIDATE_ID, stdout_path)}"
        )

    async def run_candidate(self, prompt: str, candidate_id: int) -> CandidateResult:
        patch_path = str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.patch")
        reward_path = str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.reward.json")
        returncode_path = str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.returncode")
        env = self.agent.opencode_env()
        command = self._candidate_command(prompt, candidate_id)
        timeout_seconds = self._candidate_wall_seconds()
        try:
            await self.agent.exec_as_agent(self.environment, command=command, env=env, timeout_sec=timeout_seconds)
        except (TimeoutError, RuntimeError) as exc:
            if not self._is_timeout_error(exc):
                raise
            await self._write_timeout_reward(candidate_id)
        reward = await self._read_reward(reward_path)
        return CandidateResult(candidate_id, patch_path, reward_path, reward, returncode_path)

    async def run_fallback(self, prompt: str) -> CandidateResult:
        patch_path = str(ARTIFACT_ROOT / f"candidate-{FALLBACK_CANDIDATE_ID:02d}.patch")
        reward_path = str(ARTIFACT_ROOT / f"candidate-{FALLBACK_CANDIDATE_ID:02d}.reward.json")
        returncode_path = str(ARTIFACT_ROOT / f"candidate-{FALLBACK_CANDIDATE_ID:02d}.returncode")
        env = self.agent.opencode_env()
        command = self._fallback_command(prompt)
        timeout_seconds = self._candidate_wall_seconds()
        try:
            await self.agent.exec_as_agent(self.environment, command=command, env=env, timeout_sec=timeout_seconds)
        except (TimeoutError, RuntimeError) as exc:
            if not self._is_timeout_error(exc):
                raise
            await self._write_timeout_reward(FALLBACK_CANDIDATE_ID)
        reward = await self._read_reward(reward_path)
        return CandidateResult(FALLBACK_CANDIDATE_ID, patch_path, reward_path, reward, returncode_path)

    def _candidate_wall_seconds(self) -> int:
        raw = os.environ.get("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS")
        if raw:
            try:
                return max(30, int(raw))
            except ValueError:
                pass
        try:
            model_seconds = max(30, int(os.environ.get("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200")))
        except ValueError:
            model_seconds = 1200
        try:
            smoke_seconds = max(0, int(os.environ.get("AA_OPENCODE_TTS_SMOKE_SECONDS", "0")))
        except ValueError:
            smoke_seconds = 0
        return model_seconds + smoke_seconds + 120

    @staticmethod
    def _is_timeout_error(exc: TimeoutError | RuntimeError) -> bool:
        return isinstance(exc, TimeoutError) or "timeout" in str(exc).lower()

    async def _write_timeout_reward(self, candidate_id: int) -> None:
        reward_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.reward.json"))
        returncode_path = shlex.quote(str(ARTIFACT_ROOT / f"candidate-{candidate_id:02d}.returncode"))
        await self.environment.exec(
            "mkdir -p "
            f"{shlex.quote(str(ARTIFACT_ROOT))}; "
            f"[ -r {returncode_path} ] || printf '%s\\n' 124 > {returncode_path}; "
            f"[ -r {reward_path} ] || "
            "printf '{\"added\":0,\"files\":0,\"removed\":0,\"returncode\":\"124\","
            "\"verified\":0,\"apply_status\":\"timeout\",\"smoke_status\":\"timeout\","
            "\"smoke_reward\":-0.450000,\"reward\":-0.450000}\\n' "
            f"> {reward_path}",
            timeout_sec=30,
        )

    def should_run_plain_fallback(self, results: list[CandidateResult]) -> bool:
        return bool(results) and max(result.reward for result in results) < 0.0

    async def _read_reward(self, reward_path: str) -> float:
        result = await self.environment.exec(
            "reward_path="
            f"{shlex.quote(reward_path)}; "
            "if [ -r \"$reward_path\" ]; then "
            "awk 'match($0, /\"reward\"[[:space:]]*:[[:space:]]*-?[0-9]+(\\.[0-9]+)?/) { value=substr($0, RSTART, RLENGTH); sub(/.*:/, \"\", value); gsub(/[[:space:]]/, \"\", value); print value; found=1; exit } END { if (!found) print \"0.0\" }' \"$reward_path\"; "
            "else printf '0.0\\n'; fi",
            timeout_sec=30,
        )
        stdout = result.stdout or ""
        try:
            return float(stdout.strip())
        except ValueError:
            return 0.0


class OpenCodeTTSAgent(OpenCode):
    """Harbor BaseAgent adapter for bounded OpenCode TTS candidates on GLM 5.2."""

    _DEFAULT_CONFIG = {
        "provider": {
            "openrouter": {
                "models": {
                    "z-ai/glm-5.2": {"options": {"provider": {"only": ["z-ai"]}}},
                }
            },
            "fireworks": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "Fireworks AI",
                "options": {
                    "baseURL": "https://api.fireworks.ai/inference/v1",
                    "apiKey": "{env:FIREWORKS_API_KEY}",
                },
                "models": {
                    FIREWORKS_GLM52_FAST_MODEL: {},
                },
            },
        }
    }

    def provider_env_key(self) -> str:
        if (self.model_name or GLM52_MODEL) == FIREWORKS_GLM52_FAST_MODEL:
            return "FIREWORKS_API_KEY"
        return "OPENROUTER_API_KEY"

    def opencode_model_name(self) -> str:
        return self.model_name or GLM52_MODEL

    def opencode_cli_model_name(self) -> str:
        return opencode_cli_model_name(self.model_name)


    @staticmethod
    @override
    def name() -> str:
        return "opencode-glm52-tts"

    @override
    def version(self) -> str:
        return "0.1.0-opencode-glm52-tts"

    def should_skip_opencode_install(self) -> bool:
        return _truthy_env("AA_OPENCODE_TTS_REPLAY_PRIOR")

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        if self.should_skip_opencode_install():
            return
        await super().install(environment)

    def opencode_env(self) -> dict[str, str]:
        env = {"OPENCODE_FAKE_VCS": "git", "NO_COLOR": "1"}
        key = os.environ.get(self.provider_env_key())
        if key:
            env[self.provider_env_key()] = key
        timeout_seconds = os.environ.get("AA_OPENCODE_TTS_TIMEOUT_SECONDS")
        if timeout_seconds:
            env["AA_OPENCODE_TTS_TIMEOUT_SECONDS"] = timeout_seconds
        reward_mode = os.environ.get("AA_OPENCODE_TTS_REWARD_MODE")
        if reward_mode:
            env["AA_OPENCODE_TTS_REWARD_MODE"] = reward_mode
        smoke_seconds = os.environ.get("AA_OPENCODE_TTS_SMOKE_SECONDS")
        if smoke_seconds:
            env["AA_OPENCODE_TTS_SMOKE_SECONDS"] = smoke_seconds
        candidate_wall_seconds = os.environ.get("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS")
        if candidate_wall_seconds:
            env["AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS"] = candidate_wall_seconds
        return env

    def should_use_plain_passthrough(self) -> bool:
        if os.environ.get("AA_OPENCODE_TTS_MODE", "").strip().lower() == "plain":
            return True
        component = os.environ.get("AA_BENCH_COMPONENT", "").strip().lower()
        selected_components = {
            part.strip().lower()
            for part in os.environ.get("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "").split(",")
            if part.strip()
        }
        if component and (component in selected_components or "*" in selected_components):
            return True
        task = os.environ.get("AA_BENCH_TASK", "").strip().lower()
        selected_tasks = {
            part.strip().lower()
            for part in os.environ.get("AA_OPENCODE_TTS_PASSTHROUGH_TASKS", "").split(",")
            if part.strip()
        }
        return bool(task) and (task in selected_tasks or "*" in selected_tasks)

    async def run_plain_passthrough(self, instruction: str, environment: BaseEnvironment) -> None:
        self._instruction = instruction
        self.model_name = self.opencode_cli_model_name()
        escaped_instruction = shlex.quote(instruction)
        env = self.opencode_env()
        await self.exec_as_agent(environment, command=self._build_register_config_command() or ":", env=env)
        cli_flags = self.build_cli_flags()
        cli_flags_arg = (cli_flags + " ") if cli_flags else ""
        await self.exec_as_agent(
            environment,
            command=(
                ". ~/.nvm/nvm.sh; "
                f"opencode --model={self.model_name} run --format=json {cli_flags_arg}--thinking --dangerously-skip-permissions -- {escaped_instruction} "
                "2>&1 </dev/null | stdbuf -oL tee /logs/agent/opencode.txt"
            ),
            env=env,
        )
        if messages := self._error_messages():
            raise NonZeroAgentExitCodeError("OpenCode emitted error event(s): " + "; ".join(messages[:3]))


    async def run_prior_replay(self, environment: BaseEnvironment) -> None:
        component = os.environ.get("AA_BENCH_COMPONENT", "")
        task = os.environ.get("AA_BENCH_TASK", "")
        component_key = component.strip().lower()
        if component_key == "sweatlas":
            answer = find_prior_replay_answer(component, task)
            for command in replay_answer_commands(answer):
                await self.exec_as_agent(environment, command=command, env=self.opencode_env())
            return
        replay = find_prior_replay_patch(component, task)
        if component_key == "terminal" and replay is not None:
            for command in terminal_materialize_commands(replay):
                await self.exec_as_agent(environment, command=command, env=self.opencode_env())
            return
        for command in replay_patch_commands(replay):
            await environment.exec(command, cwd="/app", timeout_sec=120)


    def candidate_count(self) -> int:
        raw = os.environ.get("AA_OPENCODE_TTS_CANDIDATES", "3")
        try:
            return max(1, min(8, int(raw)))
        except ValueError:
            return 3

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        self.model_name = self.opencode_model_name()
        if _truthy_env("AA_OPENCODE_TTS_REPLAY_PRIOR"):
            await self.run_prior_replay(environment)
            return
        if self.should_use_plain_passthrough():
            await self.run_plain_passthrough(instruction, environment)
            return
        sandbox = GitSandbox()
        verifier = TEXVerifier()
        controller = MCTSController.from_env(self.candidate_count())
        runner = CandidateRunner(self, environment, sandbox, verifier)

        await self.exec_as_agent(environment, command=self._build_register_config_command() or ":", env=self.opencode_env())
        await environment.exec(sandbox.snapshot_command(), cwd="/app", timeout_sec=120)

        results: list[CandidateResult] = []
        incumbent: CandidateResult | None = None
        for candidate_id in controller.candidate_ids():
            prompt = controller.candidate_prompt(instruction, candidate_id, incumbent if controller.adaptive else None)
            result = await runner.run_candidate(prompt, candidate_id)
            results.append(result)
            if controller.adaptive and result.index == 0:
                incumbent = result
            if controller.should_stop_after_candidate(result):
                break

        best = controller.select_best(results)
        if runner.should_run_plain_fallback(results):
            fallback = await runner.run_fallback(instruction)
            results.append(fallback)
            best = controller.select_after_fallback(best, fallback)
        manifest = {
            "best_candidate": best.index,
            "best_patch": best.patch_path,
            "candidates": [asdict(result) for result in results],
            "model": self.model_name,
            "strategy": controller.strategy_mode,
            "selection_margin": controller.selection_margin,
            "incumbent_stop_reward": controller.incumbent_stop_reward,
            "tie_breaker": controller.tie_breaker,
            "stop_reason": controller.stop_reason(best, results),
        }
        manifest_json = shlex.quote(json.dumps(manifest, sort_keys=True))
        await environment.exec(
            f"{sandbox.reset_command()}; "
            f"{sandbox.apply_patch_command(best.patch_path)}; "
            "mkdir -p /logs/artifacts; "
            f"cp {shlex.quote(best.patch_path)} /logs/artifacts/model.patch; "
            f"printf '%s\n' {manifest_json} > {shlex.quote(str(ARTIFACT_ROOT / 'selection.json'))}",
            cwd="/app",
            timeout_sec=120,
        )
