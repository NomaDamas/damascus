from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import override
from urllib.parse import urlparse

from pier.agents.base import BaseAgent
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext
from pier.models.agent.network import NetworkAllowlist

from bench.aa_official.ncode_agent import NcodeAgent, _benchmark_prompt

from bench.aa_official.crazy_glm_agent_config import (
    _commit_workspace_command,
    _patch_artifact_command,
    _snapshot_command,
)


def _is_qna(instruction: str) -> bool:
    low = instruction.lower()
    return "/logs/agent/answer.txt" in low or "final_answer" in low or ("answer" in low and "do not modify" in low)

class NcodePierAgent(BaseAgent):
    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "ncode"

    @override
    def version(self) -> str:
        return "0.1.0-nomadamas-pier-adapter"

    @override
    def network_allowlist(self) -> NetworkAllowlist:
        proxy_domain = _network_allowlist_domain(os.environ.get("AA_NCODE_PROVIDER_BASE_URL"))
        if proxy_domain:
            return NetworkAllowlist(domains=[proxy_domain])
        return NetworkAllowlist(domains=["openrouter.ai"])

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
        env = {
            "OPENROUTER_API_KEY": os.environ.get("AA_NCODE_CONTAINER_API_KEY", "unused-local-proxy-key"),
            "NCODE_SOLVE_DUMP_DIR": "/logs/agent/solve-candidates",
            "NCODE_LIVE_USE_ENV_PROXY": "1",
        }
        if key := os.environ.get("OPENROUTER_API_KEY"):
            if not os.environ.get("AA_NCODE_PROVIDER_BASE_URL"):
                env["OPENROUTER_API_KEY"] = key
        agent_env = getattr(environment, "agent_process_env", None)
        resolved = agent_env(env) if agent_env else env
        proxy_debug = []
        for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
            value = resolved.get(name)
            if value:
                proxy_debug.append(f"{name}={urlparse(value).scheme}://{urlparse(value).hostname or ''}:{urlparse(value).port or ''}")
        if proxy_debug:
            resolved["AA_NCODE_PROXY_DEBUG"] = ",".join(proxy_debug)
        return resolved

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        model = self.model_name or os.environ.get("AA_NCODE_MODEL", "openrouter/z-ai/glm-5.2")
        base_url = os.environ.get("AA_NCODE_PROVIDER_BASE_URL", "https://openrouter.ai/api/v1")
        component = os.environ.get("AA_NCODE_COMPONENT", "deepswe")
        task = os.environ.get("AA_NCODE_TASK", "")
        prompt = _benchmark_prompt(instruction)
        core_cmd = (
            NcodeAgent._agent_run_command(self, prompt, model, base_url, component, task)
            if _is_qna(instruction) or NcodeAgent._use_agent_runtime(self, component)
            else NcodeAgent._solve_repo_command(self, instruction, model, base_url)
        )
        cmd = (
            f"{_snapshot_command()}; "
            "printf '%s\\n' \"${AA_NCODE_PROXY_DEBUG:-no-proxy-env}\" > /logs/agent/ncode.proxy.env; "
            f"{NcodeAgent._run_core_with_diagnostics_command(self, core_cmd)}"
            f"{_patch_artifact_command()}; "
            f"{NcodeAgent._fallback_patch_artifact_command(self)}"
            f"{_commit_workspace_command()}; "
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


def _network_allowlist_domain(provider_proxy_url: str | None) -> str | None:
    if not provider_proxy_url:
        return None
    return urlparse(provider_proxy_url).hostname
