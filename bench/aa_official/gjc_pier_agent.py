from __future__ import annotations

import os
import shlex
from typing import override

from pier.agents.base import BaseAgent
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext

from bench.aa_official.crazy_glm_agent_config import (
    _commit_workspace_command,
    _patch_artifact_command,
    _snapshot_command,
)
from bench.aa_official.gjc_agent import CLI_PATH, GJC_MODELS_JSON, _benchmark_prompt, _export_runtime_env, _install_cli_files, _run_cli_prefix


class _CliPierAgent(BaseAgent):
    SUPPORTS_WINDOWS = False
    command_name = ""
    home_dir = ""
    agent_dir_env = ""
    returncode_name = ""
    stdout_name = ""
    stderr_name = ""

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        await environment.exec(
            f"mkdir -p /logs/agent {self.home_dir}/{self.agent_dir_env.lower().split('_coding_agent_dir')[0].lower()}/agent",
            timeout_sec=30,
            user="root",
        )
        await _install_cli_files(environment, self.command_name)
        config_root = ".gjc" if self.command_name == "gjc" else ".omp"
        await environment.exec(
            f"mkdir -p {self.home_dir}/{config_root}/agent && "
            f"cat > {self.home_dir}/{config_root}/agent/models.json <<'EOF'\n" + GJC_MODELS_JSON + "\nEOF",
            timeout_sec=30,
            user="root",
        )

    def _agent_env(self, environment: BaseEnvironment) -> dict[str, str] | None:
        config_root = ".gjc" if self.command_name == "gjc" else ".omp"
        env = {
            "HOME": self.home_dir,
            self.agent_dir_env: f"{self.home_dir}/{config_root}/agent",
            "OPENROUTER_API_KEY": os.environ.get("OPENROUTER_API_KEY", ""),
            "NO_COLOR": "1",
            "PATH": CLI_PATH,
        }
        agent_env = getattr(environment, "agent_process_env", None)
        return agent_env(env) if agent_env else env

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        prompt = shlex.quote(_benchmark_prompt(instruction))
        package = "gajae-code" if self.command_name == "gjc" else "@oh-my-pi/pi-coding-agent"
        cmd = (
            f"{_snapshot_command()}; "
            f"{_export_runtime_env(self.extra_env)}; "
            f"{_run_cli_prefix(self.command_name, package)}; "
            "if [ -z \"$CLI\" ]; then rc=127; else "
            "\"$CLI\" -p --model openrouter/z-ai/glm-5.2 --thinking high --mode text --no-session "
            f"{prompt} > /logs/agent/{self.stdout_name} 2> /logs/agent/{self.stderr_name}; "
            "rc=$?; fi; "
            f"printf '%s\n' \"$rc\" > /logs/agent/{self.returncode_name}; "
            f"{_patch_artifact_command()}; "
            f"{_commit_workspace_command()}; "
            "exit $rc"
        )
        await environment.exec(cmd, cwd="/app", env=self._agent_env(environment), timeout_sec=3600)


class GjcPierAgent(_CliPierAgent):
    command_name = "gjc"
    home_dir = "/tmp/gjc-home"
    agent_dir_env = "GJC_CODING_AGENT_DIR"
    returncode_name = "gjc.returncode"
    stdout_name = "gjc.stdout"
    stderr_name = "gjc.stderr"

    @staticmethod
    @override
    def name() -> str:
        return "gjc"

    @override
    def version(self) -> str:
        return "0.1.1-gjc-pier-adapter"


class OmpPierAgent(_CliPierAgent):
    command_name = "omp"
    home_dir = "/tmp/omp-home"
    agent_dir_env = "PI_CODING_AGENT_DIR"
    returncode_name = "omp.returncode"
    stdout_name = "omp.stdout"
    stderr_name = "omp.stderr"

    @staticmethod
    @override
    def name() -> str:
        return "omp"

    @override
    def version(self) -> str:
        return "0.1.1-omp-pier-adapter"
