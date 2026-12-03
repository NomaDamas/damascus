from __future__ import annotations

import os
import shlex
from pathlib import Path
from typing import override

from harbor.agents.base import BaseAgent
from harbor.environments.base import BaseEnvironment
from harbor.models.agent.context import AgentContext


class DamascusAgent(BaseAgent):
    """Minimal Harbor/Pier adapter for Damascus official-harness smokes.

    This adapter intentionally delegates scoring to the benchmark verifier. For
    patch/terminal tasks it runs `damascus run` with a permissive local `true`
    gate; for Q&A-style tasks it runs `damascus ask` and writes the required
    `/logs/agent/answer.txt` artifact with FINAL_ANSWER tags.
    """

    SUPPORTS_WINDOWS = False

    @staticmethod
    @override
    def name() -> str:
        return "damascus"

    @override
    def version(self) -> str:
        return "0.2.0-local-adapter"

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

    def _is_qna(self, instruction: str) -> bool:
        low = instruction.lower()
        return "/logs/agent/answer.txt" in low or "final_answer" in low or "answer" in low and "do not modify" in low

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        quoted_instruction = shlex.quote(instruction)
        exec_env = self._agent_env(environment)
        if self._is_qna(instruction):
            cmd = (
                f"damascus --config /tmp/damascus-agent/damascus.toml --quiet ask --n 2 {quoted_instruction} "
                "> /tmp/damascus-agent/answer.raw 2> /logs/agent/damascus.stderr; "
                "python3 - <<'PY'\n"
                "from pathlib import Path\n"
                "ans = Path('/tmp/damascus-agent/answer.raw').read_text(errors='replace').strip()\n"
                "Path('/logs/agent/answer.txt').write_text('<<FINAL_ANSWER>>\\n' + ans + '\\n<<FINAL_ANSWER>>\\n')\n"
                "PY\n"
            )
        else:
            cmd = (
                f"damascus --config /tmp/damascus-agent/damascus.toml --quiet run {quoted_instruction} --yes "
                "> /logs/agent/damascus.stdout 2> /logs/agent/damascus.stderr"
            )
        result = await environment.exec(cmd, cwd="/app", env=exec_env, timeout_sec=3600)
        if result.return_code != 0:
            await environment.exec(
                f"printf '%s\\n' {shlex.quote(str(result.return_code))} > /logs/agent/damascus.returncode",
                timeout_sec=30,
            )
