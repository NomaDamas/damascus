from __future__ import annotations

import os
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


GJC_MODELS_JSON = r'''{
  "providers": {
    "openrouter": {
      "baseUrl": "https://openrouter.ai/api/v1",
      "apiKeyEnv": "OPENROUTER_API_KEY",
      "apiKey": "OPENROUTER_API_KEY",
      "modelOverrides": {
        "z-ai/glm-5.2": {
          "compat": {"openRouterRouting": {"only": ["z-ai"]}}
        }
      }
    }
  }
}'''

CLI_PATH = "/usr/local/bin:/usr/bin:/bin:/root/.local/bin:/root/.bun/bin:/root/.npm-global/bin:/tmp/gjc-home/.local/bin:/tmp/omp-home/.local/bin"
HOST_GJC_BIN = Path(os.environ.get("AA_GJC_BIN", "/home/cheol/.local/bin/gjc"))
HOST_BUN_BIN = Path(os.environ.get("AA_BUN_BIN", "/home/cheol/.bun/bin/bun"))
HOST_OMP_CLI = Path(os.environ.get("AA_OMP_CLI", "/home/cheol/.bun/install/cache/@oh-my-pi/pi-coding-agent@16.5.2@@@1/dist/cli.js"))


async def _upload_executable(environment: BaseEnvironment, source: Path, target: str) -> None:
    if not source.exists():
        raise FileNotFoundError(f"CLI source not found: {source}")
    await environment.upload_file(source, target)
    await environment.exec(f"chmod +x {shlex.quote(target)}", timeout_sec=30, user="root")


async def _install_cli_files(environment: BaseEnvironment, command: str) -> None:
    if command == "gjc":
        await _upload_executable(environment, HOST_GJC_BIN, "/usr/local/bin/gjc")
    elif command == "omp":
        await _upload_executable(environment, HOST_BUN_BIN, "/usr/local/bin/bun")
        await environment.exec(
            f"export PATH={shlex.quote(CLI_PATH)}:$PATH; bun install -g @oh-my-pi/pi-coding-agent",
            timeout_sec=600,
            user="root",
        )
    else:
        raise ValueError(f"unknown CLI command: {command}")
    await environment.exec(
        f"export PATH={shlex.quote(CLI_PATH)}:$PATH; command -v {shlex.quote(command)} && {shlex.quote(command)} --version || true",
        timeout_sec=60,
        user="root",
    )






def _benchmark_prompt(instruction: str) -> str:
    return f"""
Solve the benchmark task in the current workspace.

For implementation tasks, edit the repository directly, make the smallest correct
source change, and run a focused checker when useful. The scorer reads the final
workspace diff, so do not stop at prose when files must change.

For Q&A tasks that mention /logs/agent/answer.txt or FINAL_ANSWER, write the
answer to /logs/agent/answer.txt wrapped in <<FINAL_ANSWER>> tags.

Benchmark task:
{instruction}
""".strip()


def _install_cli_script(command: str, package: str) -> str:
    return (
        "python3 - <<'PY'\n"
        "import os, shutil, subprocess, sys\n"
        f"os.environ['PATH'] = {CLI_PATH!r} + ':' + os.environ.get('PATH', '')\n"
        f"if not shutil.which({command!r}):\n"
        f"    subprocess.check_call(['npm', 'install', '-g', {package!r}])\n"
        f"exe = shutil.which({command!r})\n"
        "if not exe:\n"
        "    print('installed CLI is not on PATH', file=sys.stderr)\n"
        "    print('PATH=' + os.environ.get('PATH', ''), file=sys.stderr)\n"
        "    sys.exit(127)\n"
        "print(exe)\n"
        "PY"
    )


def _run_cli_prefix(command: str, package: str) -> str:
    quoted_command = shlex.quote(command)
    quoted_package = shlex.quote(package)
    return (
        f"export PATH={shlex.quote(CLI_PATH)}:$PATH; "
        "mkdir -p /logs/agent; "
        f"if ! command -v {quoted_command} >/dev/null 2>&1 && command -v bun >/dev/null 2>&1; then "
        f"bun install -g {quoted_package} > /logs/agent/{quoted_command}.install.stdout 2> /logs/agent/{quoted_command}.install.stderr || true; "
        "fi; "
        f"CLI=$(command -v {quoted_command} || true); "
        "if [ -z \"$CLI\" ]; then printf '%s\n' 'CLI command not found after install attempt' >&2; "
        "else printf 'using CLI: %s\n' \"$CLI\" >&2; fi"
    )


def _export_runtime_env(extra_env: dict[str, str] | None = None) -> str:
    key = shlex.quote((extra_env or {}).get("OPENROUTER_API_KEY") or os.environ.get("OPENROUTER_API_KEY", ""))
    return f"export OPENROUTER_API_KEY={key}; export NO_COLOR=1"




class GjcAgent(BaseAgent):
    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "gjc"

    @override
    def version(self) -> str:
        return "0.1.0-gjc-adapter"

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        await environment.exec("mkdir -p /logs/agent /tmp/gjc-home/.gjc/agent", timeout_sec=30, user="root")
        await _install_cli_files(environment, "gjc")
        await environment.exec(
            "cat > /tmp/gjc-home/.gjc/agent/models.json <<'EOF'\n" + GJC_MODELS_JSON + "\nEOF",
            timeout_sec=30,
            user="root",
        )

    def _agent_env(self, environment: BaseEnvironment) -> dict[str, str] | None:
        env = {
            "HOME": "/tmp/gjc-home",
            "GJC_CODING_AGENT_DIR": "/tmp/gjc-home/.gjc/agent",
            "OPENROUTER_API_KEY": os.environ.get("OPENROUTER_API_KEY", ""),
            "NO_COLOR": "1",
            "PATH": CLI_PATH,
        }
        agent_env = getattr(environment, "agent_process_env", None)
        return agent_env(env) if agent_env else env

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        prompt = shlex.quote(_benchmark_prompt(instruction))
        cmd = (
            f"{_snapshot_command()}; "
            f"{_export_runtime_env(self.extra_env)}; "
            f"{_run_cli_prefix('gjc', 'gajae-code')}; "
            "if [ -z \"$CLI\" ]; then rc=127; else "
            "\"$CLI\" -p --model openrouter/z-ai/glm-5.2 --thinking high --mode text --no-session "
            f"{prompt} > /logs/agent/gjc.stdout 2> /logs/agent/gjc.stderr; "
            "rc=$?; fi; "
            "printf '%s\n' \"$rc\" > /logs/agent/gjc.returncode; "
            f"{_patch_artifact_command()}; "
            f"{_commit_workspace_command()}; "
            "exit $rc"
        )
        await environment.exec(cmd, cwd="/app", env=self._agent_env(environment), timeout_sec=3600)
