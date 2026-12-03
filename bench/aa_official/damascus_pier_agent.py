from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import override

from pier.agents.base import BaseAgent
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext
from pier.models.agent.network import NetworkAllowlist


class DamascusPierAgent(BaseAgent):
    """Minimal Pier adapter for Damascus DeepSWE official-harness smokes."""

    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "damascus"

    @override
    def version(self) -> str:
        return "0.2.0-local-pier-adapter"

    @override
    def network_allowlist(self) -> NetworkAllowlist:
        return NetworkAllowlist(domains=["openrouter.ai"])

    async def _write_config(self, environment: BaseEnvironment) -> None:
        model = self.model_name or os.environ.get("AA_DAMASCUS_MODEL", "openrouter/google/gemma-4-31b-it")
        config = f'''
[providers.openrouter]
base_url = "https://openrouter.ai/api/v1"
api_key_env = "OPENROUTER_API_KEY"
[models]
planner = "{model}"
drafter = "{model}"
judge = "{model}"
repairer = "{model}"
drafters = ["{model}"]
[scaling]
candidates = 2
repair_rounds = 1
max_recursion = 1
max_steps = 4
concurrency = 4
self_verify = true
[verify]
test = "true"
timeout_secs = 60
'''
        await environment.exec("mkdir -p /tmp/damascus-agent /logs/agent", timeout_sec=30, user="root")
        await environment.exec("cat > /tmp/damascus-agent/damascus.toml <<'EOF'\n" + config + "\nEOF", timeout_sec=30)

    @override
    async def setup(self, environment: BaseEnvironment) -> None:
        host_bin = Path(os.environ.get("DAMASCUS_BIN", "target/x86_64-unknown-linux-musl/release/damascus")).resolve()
        if not host_bin.exists():
            raise FileNotFoundError(f"Damascus binary not found: {host_bin}")
        await environment.upload_file(host_bin, "/usr/local/bin/damascus")
        await environment.exec("chmod +x /usr/local/bin/damascus && mkdir -p /logs/agent", timeout_sec=30, user="root")
        await self._write_config(environment)

    def _agent_env(self, environment: BaseEnvironment) -> dict[str, str] | None:
        env: dict[str, str] = {}
        if key := os.environ.get("OPENROUTER_API_KEY"):
            env["OPENROUTER_API_KEY"] = key
        agent_env = getattr(environment, "agent_process_env", None)
        return agent_env(env) if agent_env else env

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        cmd = (
            f"damascus --config /tmp/damascus-agent/damascus.toml --quiet run {shlex.quote(instruction)} --yes "
            "> /logs/agent/damascus.stdout 2> /logs/agent/damascus.stderr"
        )
        result = await environment.exec(cmd, cwd="/app", env=self._agent_env(environment), timeout_sec=3600)
        if result.return_code != 0:
            await environment.exec(
                f"printf '%s\\n' {shlex.quote(str(result.return_code))} > /logs/agent/damascus.returncode",
                timeout_sec=30,
            )
