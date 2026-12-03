from __future__ import annotations

import json
from typing import override

from pier.agents.installed.opencode import OpenCode
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext
from pier.models.agent.install import AgentInstallSpec
from pier.models.agent.network import NetworkAllowlist

from bench.aa_official.omo_agent import GLM52_OPENROUTER_PROVIDER, OMO_GL_M52_CONFIG


class OmoOpenAgentPier(OpenCode):
    """Pier adapter for oh-my-openagent Ultimate running on OpenCode."""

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
        return "0.1.0-omo-openagent-pier-adapter"

    @override
    def install_spec(self) -> AgentInstallSpec:
        return super().install_spec()

    @override
    def network_allowlist(self) -> NetworkAllowlist:
        return super().network_allowlist()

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
