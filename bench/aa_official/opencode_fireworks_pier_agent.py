from __future__ import annotations

import os
import shlex
from typing import override
from urllib.parse import urlparse

from pier.agents.installed.opencode import OpenCode
from pier.agents.installed.base import NonZeroAgentExitCodeError
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext
from pier.models.agent.network import NetworkAllowlist

from bench.aa_official.opencode_fireworks_agent import FIREWORKS_GLM52_FAST_MODEL, opencode_cli_model_name


class OpenCodeFireworksPierAgent(OpenCode):
    """Plain Pier OpenCode adapter using Fireworks GLM-5.2 Fast without TTS."""

    _DEFAULT_CONFIG = {
        "provider": {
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

    @staticmethod
    @override
    def name() -> str:
        return "opencode-fireworks-glm52-fast"

    @override
    def version(self) -> str:
        return "0.1.0-opencode-fireworks-glm52-fast-pier"

    @override
    def network_allowlist(self) -> NetworkAllowlist:
        base_url = self._DEFAULT_CONFIG["provider"]["fireworks"]["options"]["baseURL"]
        hostname = urlparse(base_url).hostname or "api.fireworks.ai"
        return NetworkAllowlist(domains=[hostname])

    def opencode_env(self) -> dict[str, str]:
        env = {"OPENCODE_FAKE_VCS": "git", "NO_COLOR": "1"}
        key = os.environ.get("FIREWORKS_API_KEY")
        if key:
            env["FIREWORKS_API_KEY"] = key
        return env

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        self._instruction = instruction
        self.model_name = opencode_cli_model_name(self.model_name)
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
