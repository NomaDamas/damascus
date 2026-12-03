from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import override
from urllib.parse import urlparse

from bench.aa_official.crazy_glm_agent_config import AA_PROFILE_WORKERS_TOML, build_code_task_command
from pier.agents.base import BaseAgent
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext
from pier.models.agent.network import NetworkAllowlist


class CrazyGlmPierAgent(BaseAgent):
    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "crazyglm"

    @override
    def version(self) -> str:
        return "0.1.0-local-pier-adapter"

    @override
    def network_allowlist(self) -> NetworkAllowlist:
        proxy_domain = _network_allowlist_domain(os.environ.get("AA_CRAZY_GLM_PROVIDER_BASE_URL"))
        if proxy_domain:
            return NetworkAllowlist(domains=[proxy_domain])
        return NetworkAllowlist(domains=["openrouter.ai"])

    async def _write_profile(self, environment: BaseEnvironment) -> None:
        model = self.model_name or os.environ.get("AA_CRAZY_GLM_MODEL", "z-ai/glm-5.2")
        endpoint = os.environ.get("AA_CRAZY_GLM_PROVIDER_BASE_URL", "https://openrouter.ai/api/v1")
        profile = f'''
name = "glm-5.2-openrouter-aa"
endpoint = "{endpoint}"
api_key_env = "AA_PROXY_PROVIDER_KEY"
model = "{model}"
model_revision = "pinned-2026-06-23"
budget_tokens = 100000
budget_wall_seconds = 3600
budget_cost_micros = 1000000

[local_serving]
serving_stack = "openrouter"
quantization = "remote-provider"
hardware = "aa-harness-container"
model_revision = "pinned-2026-06-23"
{AA_PROFILE_WORKERS_TOML}
'''
        await environment.exec("mkdir -p /tmp/crazy-glm-agent /logs/agent", timeout_sec=30, user="root")
        await environment.exec("cat > /tmp/crazy-glm-agent/profile.toml <<'EOF'\n" + profile + "\nEOF", timeout_sec=30)

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        host_bin = Path(os.environ.get(
            "CRAZY_GLM_BIN",
            "/home/cheol/projects/crazy_glm/target/x86_64-unknown-linux-musl/release/crazy-glm",
        )).resolve()
        if not host_bin.exists():
            raise FileNotFoundError(f"Crazy GLM binary not found: {host_bin}")
        await environment.upload_file(host_bin, "/usr/local/bin/crazy-glm")
        await environment.exec(
            "chmod +x /usr/local/bin/crazy-glm && mkdir -p /logs/agent && "
            "sha256sum /usr/local/bin/crazy-glm > /logs/agent/crazy-glm.binary.sha256",
            timeout_sec=30,
            user="root",
        )
        await self._write_profile(environment)

    def _agent_env(self, environment: BaseEnvironment) -> dict[str, str] | None:
        env = {"AA_PROXY_PROVIDER_KEY": "unused-local-proxy-key"}
        agent_env = getattr(environment, "agent_process_env", None)
        return agent_env(env) if agent_env else env

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        cmd = build_code_task_command(instruction)
        result = await environment.exec(cmd, cwd="/app", env=self._agent_env(environment), timeout_sec=3600)
        if result.return_code != 0:
            await environment.exec(
                f"printf '%s\\n' {shlex.quote(str(result.return_code))} > /logs/agent/crazy-glm.returncode",
                timeout_sec=30,
            )


def _network_allowlist_domain(provider_proxy_url: str | None) -> str | None:
    if not provider_proxy_url:
        return None
    hostname = urlparse(provider_proxy_url).hostname
    if hostname is None:
        return None
    return hostname
