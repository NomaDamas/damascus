from __future__ import annotations

import json
import os
import shlex
from pathlib import Path
from typing import override

from harbor.agents.installed.opencode import OpenCode
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext


GLM52_MODEL = "openrouter/z-ai/glm-5.2"
GLM52_OPENROUTER_PROVIDER = {"only": ["z-ai"]}

OMO_GL_M52_CONFIG = {
    "$schema": "https://raw.githubusercontent.com/code-yeongyu/oh-my-openagent/dev/assets/oh-my-opencode.schema.json",
    "new_task_system_enabled": True,
    "experimental": {"task_system": True, "auto_resume": True},
    "agents": {
        name: {"model": GLM52_MODEL}
        for name in [
            "sisyphus",
            "hephaestus",
            "oracle",
            "librarian",
            "explore",
            "multimodal-looker",
            "prometheus",
            "metis",
            "momus",
            "atlas",
            "sisyphus-junior",
        ]
    },
    "categories": {
        name: {"model": GLM52_MODEL}
        for name in [
            "visual-engineering",
            "ultrabrain",
            "deep",
            "quick",
            "unspecified-low",
            "unspecified-high",
            "writing",
        ]
    },
}


class OmoOpenAgent(OpenCode):
    """Harbor adapter for oh-my-openagent Ultimate running on OpenCode.

    The benchmark container receives a normal OpenCode install from Harbor, then
    this adapter registers the OMO plugin and forces every OMO agent/category to
    the requested GLM-5.2 OpenRouter route. It still drives OpenCode through
    `opencode run --format=json` so Harbor can collect the usual trajectory and
    token metrics.
    """

    _DEFAULT_CONFIG = {
        "plugin": ["oh-my-openagent@latest"],
        "provider": {
            "openrouter": {
                "models": {
                    "z-ai/glm-5.2": {
                        "options": {"provider": GLM52_OPENROUTER_PROVIDER},
                    }
                }
            }
        },
    }

    @staticmethod
    @override
    def name() -> str:
        return "omo-openagent"

    @override
    def version(self) -> str:
        return "0.1.0-omo-openagent-adapter"

    def _build_register_omo_config_command(self) -> str:
        config_json = json.dumps(OMO_GL_M52_CONFIG, indent=2)
        return (
            "mkdir -p ~/.config/opencode && "
            f"cat > ~/.config/opencode/oh-my-openagent.json <<'EOF'\n{config_json}\nEOF"
        )

    @override
    async def run(
        self,
        instruction: str,
        environment: BaseEnvironment,
        context: AgentContext,
    ) -> None:
        await self.exec_as_agent(environment, command=self._build_register_omo_config_command(), env={})
        await super().run(instruction, environment, context)
