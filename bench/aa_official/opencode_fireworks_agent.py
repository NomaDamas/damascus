from __future__ import annotations

import os
import shlex
from typing import override
from urllib.parse import urlparse

from harbor.agents.installed.opencode import OpenCode
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext
from harbor.agents.installed.base import NonZeroAgentExitCodeError

FIREWORKS_GLM52_FAST_MODEL = "accounts/fireworks/routers/glm-5p2-fast"
FIREWORKS_OPENCODE_PROVIDER = "fireworks"


def opencode_cli_model_name(model_name: str | None) -> str:
    selected = model_name or FIREWORKS_GLM52_FAST_MODEL
    if selected == FIREWORKS_GLM52_FAST_MODEL:
        return f"{FIREWORKS_OPENCODE_PROVIDER}/{selected}"
    return selected


class OpenCodeFireworksAgent(OpenCode):
    """Plain OpenCode adapter using Fireworks GLM-5.2 Fast without TTS."""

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
        return "0.1.0-opencode-fireworks-glm52-fast"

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
