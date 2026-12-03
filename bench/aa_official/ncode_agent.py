from __future__ import annotations

import os
import base64
import shlex
from pathlib import Path
from typing import override

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from bench.aa_official.crazy_glm_agent_config import (
    _commit_workspace_command,
    _patch_artifact_command,
    _snapshot_command,
)
from bench.aa_official.crazy_glm_agent_config import DEFAULT_VERIFY_COMMAND




AA_SCORE_LESSON = """AA benchmark scoring lesson:
- The verifier scores the final workspace diff, not a candidate transcript.
- Produce one minimal patch to existing relevant files unless the task explicitly requires a new file.
- Do not add broad helper files, rewrites, markdown, or prose around the patch.
- Prefer exact unified-diff/update hunks that apply cleanly.
- A patch artifact without a real workspace change scores zero.
"""
NCODE_PROTOCOL = """
You are n-code running inside the benchmark workspace at /app.
Reply with exactly one fenced block per turn:
```nc-action
{"action":"read","path":"relative/path"}
```
Valid actions:
- read: {"action":"read","path":"relative/path"}
- write: {"action":"write","path":"relative/path","content":"full file content"}
- edit: {"action":"edit","path":"relative/path","search":"old exact text","replace":"new exact text"}
- shell: {"action":"shell","program":"python3","args":["-m","pytest","-q"]}
- final: {"action":"final","answer":"brief completion or final answer"}
Use relative workspace paths only. Do not emit prose outside the fenced nc-action block.
For implementation tasks, inspect files, apply the minimal change, run the relevant checker when useful, then final.
For Q&A tasks, do not modify files; answer with final.
""".strip()


def _benchmark_prompt(instruction: str) -> str:
    return f"""
You are n-code running inside the benchmark workspace at /app.

Solve the benchmark task by editing files in /app. Do not stop at a prose-only
answer for implementation tasks: the scorer rewards the final workspace diff
exported as /logs/artifacts/model.patch. Inspect the repository, make the
smallest correct source change, run a focused checker when useful, and finish
only after the workspace contains the intended change.

Benchmark task:
{instruction}
""".strip()




class NcodeAgent(BaseAgent):
    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "ncode"

    @override
    def version(self) -> str:
        return "0.1.0-nomadamas-adapter"

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        host_bin = Path(
            os.environ.get(
                "NCODE_BIN",
                "/home/cheol/projects/nomadamas-code/target/x86_64-unknown-linux-musl/release/nomadamas",
            )
        ).resolve()
        if not host_bin.exists():
            raise FileNotFoundError(f"n-code binary not found: {host_bin}")
        await environment.upload_file(host_bin, "/usr/local/bin/nomadamas")
        await environment.exec(
            "chmod +x /usr/local/bin/nomadamas && mkdir -p /logs/agent && "
            "sha256sum /usr/local/bin/nomadamas > /logs/agent/ncode.binary.sha256",
            timeout_sec=30,
            user="root",
        )

    def _agent_env(self, environment: BaseEnvironment) -> dict[str, str] | None:
        # The benchmark runner points AA_NCODE_PROVIDER_BASE_URL at a host proxy
        # that injects the real OpenRouter key. n-code still requires a non-empty
        # OPENROUTER_API_KEY env var to open the live gate; keep the value
        # dummy when using the proxy so no host secret enters the container.
        env = {
            "OPENROUTER_API_KEY": os.environ.get("AA_NCODE_CONTAINER_API_KEY", "unused-local-proxy-key"),
            "NCODE_SOLVE_DUMP_DIR": "/logs/agent/solve-candidates",
            "NCODE_LIVE_USE_ENV_PROXY": "1",
            "NCODE_BENCH_SHELL_PREVIEW": "1",
        }
        if key := os.environ.get("OPENROUTER_API_KEY"):
            if not os.environ.get("AA_NCODE_PROVIDER_BASE_URL"):
                env["OPENROUTER_API_KEY"] = key
        agent_env = getattr(environment, "agent_process_env", None)
        return agent_env(env) if agent_env else env

    def _is_qna(self, instruction: str) -> bool:
        low = instruction.lower()
        return "/logs/agent/answer.txt" in low or "final_answer" in low or ("answer" in low and "do not modify" in low)

    def _use_agent_runtime(self, component: str) -> bool:
        mode = os.environ.get("AA_NCODE_RUNTIME", "agent").strip().lower()
        if mode in {"solve-repo", "solve_repo", "tts"}:
            return False
        if mode in {"agent", "opencode-style", "opencode_style"}:
            return True
        return component == "terminal"

    def _solve_repo_command(self, instruction: str, model: str, base_url: str) -> str:
        solve_model = model.removeprefix("openrouter/")
        candidates = os.environ.get("AA_NCODE_TTS_CANDIDATES", "4")
        threshold = os.environ.get("AA_NCODE_TTS_THRESHOLD", "6000")
        base_temp = os.environ.get("AA_NCODE_BASE_TEMPERATURE_BP", "2000")
        explore_temp = os.environ.get("AA_NCODE_EXPLORE_TEMPERATURE_BP", "12000")
        verify_command = os.environ.get("AA_NCODE_VERIFY_COMMAND", DEFAULT_VERIFY_COMMAND)
        task_literal = repr(AA_SCORE_LESSON + "\n" + instruction)
        context_builder = (
            "python3 - <<'PY' > /tmp/ncode_task.txt\n"
            "from pathlib import Path\n"
            f"task = {task_literal}\n"
            "print(task)\n"
            "print('\\nLikely target-file context (read these exact files before patching):')\n"
            "tokens = {t.lower() for t in task.replace('-', ' ').replace('_', ' ').split() if len(t) >= 4}\n"
            "suffixes = {'.py','.js','.ts','.tsx','.jsx','.rs','.go','.java','.c','.cc','.cpp','.h','.hpp','.json','.toml'}\n"
            "cands = []\n"
            "for p in Path('/app').rglob('*'):\n"
            "    if not p.is_file() or p.suffix not in suffixes: continue\n"
            "    parts = set(str(p.relative_to('/app')).lower().replace('-', ' ').replace('_', ' ').replace('/', ' ').split())\n"
            "    score = len(tokens & parts)\n"
            "    if score:\n"
            "        try: size = p.stat().st_size\n"
            "        except OSError: size = 0\n"
            "        if size <= 80000 and 'node_modules' not in p.parts and '.git' not in p.parts:\n"
            "            cands.append((score, size, p))\n"
            "for score, size, p in sorted(cands, key=lambda x: (-x[0], x[1]))[:8]:\n"
            "    rel = p.relative_to('/app')\n"
            "    print(f'\\n--- FILE {rel} ({size} bytes, token_score={score}) ---')\n"
            "    try:\n"
            "        txt = p.read_text(errors='replace')\n"
            "    except Exception as exc:\n"
            "        print(f'<read error {exc}>'); continue\n"
            "    print(txt[:3500])\n"
            "PY\n"
        )
        return (
            context_builder
            + "nomadamas solve-repo "
            "--task \"$(cat /tmp/ncode_task.txt)\" "
            "--workspace /app "
            f"--test {shlex.quote(verify_command)} "
            f"--models {shlex.quote(solve_model)} "
            f"--candidates {shlex.quote(candidates)} "
            f"--threshold {shlex.quote(threshold)} "
            f"--base-temperature-bp {shlex.quote(base_temp)} "
            f"--explore-temperature-bp {shlex.quote(explore_temp)} "
            f"--base-url {shlex.quote(base_url)} "
        )

    def _agent_run_command(self, prompt: str, model: str, base_url: str, component: str, task: str) -> str:
        quoted_prompt = shlex.quote(prompt)
        return (
            "nomadamas agent run "
            f"--model {shlex.quote(model)} "
            "--benchmark --allow-network --allow-apply --allow-shell "
            "--network-transport real "
            f"--base-url {shlex.quote(base_url)} "
            "--workspace /app "
            f"--component {shlex.quote(component)} --task {shlex.quote(task)} "
            "--harness-profile thorough --effort max --thinking "
            f"--max-turns {os.environ.get('AA_NCODE_MAX_TURNS', '40' if component == 'terminal' else '96')} "
            f"--timeout-seconds {os.environ.get('AA_NCODE_TIMEOUT_SECONDS', '3300')} "
            f"{quoted_prompt} "
        )

    def _apply_candidate_patch_command(self) -> str:
        return (
            "if [ -s /logs/agent/solve-candidates/winner.patch ]; then "
            "cp /logs/agent/solve-candidates/winner.patch /logs/agent/ncode.candidate.patch; "
            "git -C /app apply /logs/agent/ncode.candidate.patch "
            ">> /logs/agent/ncode.apply-candidate.stderr 2>&1 || true; "
            "fi; "
        )

    def _fallback_patch_artifact_command(self) -> str:
        return (
            "if [ ! -s /logs/artifacts/model.patch ]; then "
            "mkdir -p /logs/artifacts; "
            "for p in /logs/agent/ncode.candidate.patch "
            "/logs/agent/solve-candidates/winner.patch "
            "/logs/agent/solve-candidates/model.patch; do "
            "if [ -s \"$p\" ]; then cp \"$p\" /logs/artifacts/model.patch; "
            "cp \"$p\" /logs/agent/ncode.model.patch.copy; break; fi; "
            "done; "
            "fi; "
        )

    @staticmethod
    def _diagnostic_command_prefix(core_cmd: str) -> str:
        return (
            "mkdir -p /logs/agent /logs/artifacts; "
            ": > /logs/agent/ncode.stdout; "
            ": > /logs/agent/ncode.stderr; "
            "cat > /logs/agent/ncode.command <<'NCODE_COMMAND_EOF'\n"
            f"{core_cmd}\n"
            "NCODE_COMMAND_EOF\n"
            "printf '%s\n' \"AA_NCODE_RUNTIME=${AA_NCODE_RUNTIME:-}\" "
            "> /logs/agent/ncode.env.summary; "
            "printf '%s\n' \"AA_NCODE_COMPONENT=${AA_NCODE_COMPONENT:-}\" "
            ">> /logs/agent/ncode.env.summary; "
            "printf '%s\n' \"AA_NCODE_TASK=${AA_NCODE_TASK:-}\" "
            ">> /logs/agent/ncode.env.summary; "
            "printf '%s\n' \"AA_NCODE_PROVIDER_BASE_URL=${AA_NCODE_PROVIDER_BASE_URL:-}\" "
            ">> /logs/agent/ncode.env.summary; "
            "printf '%s\n' \"HTTPS_PROXY=${HTTPS_PROXY:-}\" "
            ">> /logs/agent/ncode.env.summary; "
            "printf '%s\n' \"HTTP_PROXY=${HTTP_PROXY:-}\" "
            ">> /logs/agent/ncode.env.summary; "
            "printf '%s\n' \"PATH=${PATH:-}\" "
            ">> /logs/agent/ncode.env.summary; "
            "{ command -v nomadamas || true; } > /logs/agent/ncode.which 2>&1; "
            "{ nomadamas --help || true; } > /logs/agent/ncode.help 2>&1; "
            "{ nomadamas agent run --help || true; } > /logs/agent/ncode.agent-help 2>&1; "
            f"printf '%s' {shlex.quote(base64.b64encode(('set -x\nprintf %s\\\\n NCODE_RUN_SCRIPT_STARTED >&2\n' + core_cmd + '\n').encode()).decode())} | base64 -d > /logs/agent/ncode.run.sh; "
        )

    def _run_core_with_diagnostics_command(self, core_cmd: str) -> str:
        return (
            NcodeAgent._diagnostic_command_prefix(core_cmd)
            + "sh /logs/agent/ncode.run.sh > /logs/agent/ncode.stdout 2> /logs/agent/ncode.stderr; "
            "rc=$?; "
            "printf '%s\\n' \"$rc\" > /logs/agent/ncode.returncode; "
        )

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        model = self.model_name or os.environ.get("AA_NCODE_MODEL", "openrouter/z-ai/glm-5.2")
        base_url = os.environ.get("AA_NCODE_PROVIDER_BASE_URL", "https://openrouter.ai/api/v1")
        component = os.environ.get("AA_NCODE_COMPONENT", "")
        task = os.environ.get("AA_NCODE_TASK", "")
        prompt = _benchmark_prompt(instruction)
        core_cmd = (
            self._agent_run_command(prompt, model, base_url, component, task)
            if self._is_qna(instruction) or self._use_agent_runtime(component)
            else self._solve_repo_command(instruction, model, base_url)
        )

        cmd = (
            f"{_snapshot_command()}; "
            f"{self._run_core_with_diagnostics_command(core_cmd)}"
            f"{self._apply_candidate_patch_command()}; "
            f"{_patch_artifact_command()}; "
            f"{self._fallback_patch_artifact_command()}"
            f"{_commit_workspace_command()}; "
            "if [ -f /logs/agent/answer.txt ]; then cp /logs/agent/answer.txt /logs/agent/answer.raw; fi; "
            "exit $rc"
        )
        result = await environment.exec(cmd, cwd="/app", env=self._agent_env(environment), timeout_sec=3600)
        env_result = (
            "return_code=" + str(result.return_code) + "\n"
            + "stdout:\n" + (getattr(result, "stdout", "") or "") + "\n"
            + "stderr:\n" + (getattr(result, "stderr", "") or "") + "\n"
        )
        await environment.exec(
            f"cat > /logs/agent/ncode.environment-result <<'NCODE_ENV_RESULT_EOF'\n{env_result}\nNCODE_ENV_RESULT_EOF",
            timeout_sec=30,
        )
        if result.return_code != 0:
            await environment.exec(
                f"printf '%s\n' {shlex.quote(str(result.return_code))} > /logs/agent/ncode.returncode",
                timeout_sec=30,
            )
