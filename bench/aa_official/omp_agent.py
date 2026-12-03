from __future__ import annotations

import os
import shlex
from typing import override

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext

from bench.aa_official.crazy_glm_agent_config import (
    _commit_workspace_command,
    _patch_artifact_command,
    _snapshot_command,
)
from bench.aa_official.gjc_agent import CLI_PATH, GJC_MODELS_JSON, _benchmark_prompt, _export_runtime_env, _install_cli_files, _run_cli_prefix


class OmpAgent(BaseAgent):
    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "omp"

    @override
    def version(self) -> str:
        return "0.1.0-omp-adapter"

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        await environment.exec("mkdir -p /logs/agent /tmp/omp-home/.omp/agent", timeout_sec=30, user="root")
        await _install_cli_files(environment, "omp")
        await environment.exec(
            "cat > /tmp/omp-home/.omp/agent/models.json <<'EOF'\n" + GJC_MODELS_JSON + "\nEOF",
            timeout_sec=30,
            user="root",
        )

    def _agent_env(self, environment: BaseEnvironment) -> dict[str, str] | None:
        env = {
            "HOME": "/tmp/omp-home",
            "PI_CODING_AGENT_DIR": "/tmp/omp-home/.omp/agent",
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
            f"{_run_cli_prefix('omp', '@oh-my-pi/pi-coding-agent')}; "
            "if [ -z \"$CLI\" ]; then rc=127; else "
            "\"$CLI\" -p --model openrouter/z-ai/glm-5.2 --thinking high --mode text --no-session "
            f"{prompt} > /logs/agent/omp.stdout 2> /logs/agent/omp.stderr; "
            "rc=$?; fi; "
            "printf '%s\n' \"$rc\" > /logs/agent/omp.returncode; "
            f"{_patch_artifact_command()}; "
            f"{_commit_workspace_command()}; "
            "exit $rc"
        )
        await environment.exec(cmd, cwd="/app", env=self._agent_env(environment), timeout_sec=3600)
