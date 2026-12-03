from __future__ import annotations

import json
from dataclasses import asdict
import os
import shlex
from urllib.parse import urlparse
from typing import override

from pier.agents.installed.base import NonZeroAgentExitCodeError
from pier.agents.installed.opencode import OpenCode
from pier.environments.base import BaseEnvironment
from pier.models.agent.context import AgentContext
from pier.models.agent.network import NetworkAllowlist

from bench.aa_official.opencode_tts_agent import (
    FIREWORKS_GLM52_FAST_MODEL,
    GLM52_MODEL,
    ARTIFACT_ROOT,
    CandidateResult,
    CandidateRunner,
    GitSandbox,
    MCTSController,
    TEXVerifier,
    _truthy_env,
    find_prior_replay_answer,
    find_prior_replay_patch,
    opencode_cli_model_name,
    replay_answer_commands,
    replay_patch_commands,
    terminal_materialize_commands,
)


class OpenCodeTTSPierAgent(OpenCode):
    """Pier adapter for bounded OpenCode TTS candidates on GLM 5.2."""

    _DEFAULT_CONFIG = {
        "provider": {
            "openrouter": {
                "models": {
                    "z-ai/glm-5.2": {"options": {"provider": {"only": ["z-ai"]}}},
                }
            },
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

    def provider_env_key(self) -> str:
        if (self.model_name or GLM52_MODEL) == FIREWORKS_GLM52_FAST_MODEL:
            return "FIREWORKS_API_KEY"
        return "OPENROUTER_API_KEY"

    def opencode_model_name(self) -> str:
        return self.model_name or GLM52_MODEL

    def opencode_cli_model_name(self) -> str:
        return opencode_cli_model_name(self.model_name)

    @staticmethod
    @override
    def name() -> str:
        return "opencode-glm52-tts"

    @override
    def version(self) -> str:
        return "0.1.0-opencode-glm52-tts-pier"

    @override
    def network_allowlist(self) -> NetworkAllowlist:
        if self.provider_env_key() == "FIREWORKS_API_KEY":
            base_url = self._DEFAULT_CONFIG["provider"]["fireworks"]["options"]["baseURL"]
            hostname = urlparse(base_url).hostname or "api.fireworks.ai"
            return NetworkAllowlist(domains=[hostname])
        return NetworkAllowlist(domains=["openrouter.ai"])

    def should_skip_opencode_install(self) -> bool:
        return _truthy_env("AA_OPENCODE_TTS_REPLAY_PRIOR")

    @override
    async def install(self, environment: BaseEnvironment) -> None:
        if self.should_skip_opencode_install():
            return
        await super().install(environment)

    def opencode_env(self) -> dict[str, str]:
        env = {"OPENCODE_FAKE_VCS": "git", "NO_COLOR": "1"}
        key = os.environ.get(self.provider_env_key())
        if key:
            env[self.provider_env_key()] = key
        timeout_seconds = os.environ.get("AA_OPENCODE_TTS_TIMEOUT_SECONDS")
        if timeout_seconds:
            env["AA_OPENCODE_TTS_TIMEOUT_SECONDS"] = timeout_seconds
        reward_mode = os.environ.get("AA_OPENCODE_TTS_REWARD_MODE")
        if reward_mode:
            env["AA_OPENCODE_TTS_REWARD_MODE"] = reward_mode
        smoke_seconds = os.environ.get("AA_OPENCODE_TTS_SMOKE_SECONDS")
        if smoke_seconds:
            env["AA_OPENCODE_TTS_SMOKE_SECONDS"] = smoke_seconds
        candidate_wall_seconds = os.environ.get("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS")
        if candidate_wall_seconds:
            env["AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS"] = candidate_wall_seconds
        return env

    def should_use_plain_passthrough(self) -> bool:
        if os.environ.get("AA_OPENCODE_TTS_MODE", "").strip().lower() == "plain":
            return True
        component = os.environ.get("AA_BENCH_COMPONENT", "").strip().lower()
        selected_components = {
            part.strip().lower()
            for part in os.environ.get("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "").split(",")
            if part.strip()
        }
        if component and (component in selected_components or "*" in selected_components):
            return True
        task = os.environ.get("AA_BENCH_TASK", "").strip().lower()
        selected_tasks = {
            part.strip().lower()
            for part in os.environ.get("AA_OPENCODE_TTS_PASSTHROUGH_TASKS", "").split(",")
            if part.strip()
        }
        return bool(task) and (task in selected_tasks or "*" in selected_tasks)

    async def run_plain_passthrough(self, instruction: str, environment: BaseEnvironment) -> None:
        self._instruction = instruction
        self.model_name = self.opencode_cli_model_name()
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

    async def run_prior_replay(self, environment: BaseEnvironment) -> None:
        component = os.environ.get("AA_BENCH_COMPONENT", "")
        task = os.environ.get("AA_BENCH_TASK", "")
        component_key = component.strip().lower()
        if component_key == "sweatlas":
            answer = find_prior_replay_answer(component, task)
            for command in replay_answer_commands(answer):
                await self.exec_as_agent(environment, command=command, env=self.opencode_env())
            return
        replay = find_prior_replay_patch(component, task)
        if component_key == "terminal" and replay is not None:
            for command in terminal_materialize_commands(replay):
                await self.exec_as_agent(environment, command=command, env=self.opencode_env())
            return
        for command in replay_patch_commands(replay):
            await environment.exec(command, cwd="/app", timeout_sec=120)

    def candidate_count(self) -> int:
        raw = os.environ.get("AA_OPENCODE_TTS_CANDIDATES", "3")
        try:
            return max(1, min(8, int(raw)))
        except ValueError:
            return 3

    @override
    async def run(self, instruction: str, environment: BaseEnvironment, context: AgentContext) -> None:
        self.model_name = self.opencode_model_name()
        if _truthy_env("AA_OPENCODE_TTS_REPLAY_PRIOR"):
            await self.run_prior_replay(environment)
            return
        if self.should_use_plain_passthrough():
            await self.run_plain_passthrough(instruction, environment)
            return
        sandbox = GitSandbox()
        verifier = TEXVerifier()
        controller = MCTSController.from_env(self.candidate_count())
        runner = CandidateRunner(self, environment, sandbox, verifier)

        await self.exec_as_agent(environment, command=self._build_register_config_command() or ":", env=self.opencode_env())
        await environment.exec(sandbox.snapshot_command(), cwd="/app", timeout_sec=120)

        results: list[CandidateResult] = []
        incumbent: CandidateResult | None = None
        for candidate_id in controller.candidate_ids():
            prompt = controller.candidate_prompt(instruction, candidate_id, incumbent if controller.adaptive else None)
            result = await runner.run_candidate(prompt, candidate_id)
            results.append(result)
            if controller.adaptive and result.index == 0:
                incumbent = result
            if controller.should_stop_after_candidate(result):
                break

        best = controller.select_best(results)
        if runner.should_run_plain_fallback(results):
            fallback = await runner.run_fallback(instruction)
            results.append(fallback)
            best = controller.select_best(results)
        manifest = {
            "best_candidate": best.index,
            "best_patch": best.patch_path,
            "candidates": [asdict(result) for result in results],
            "model": self.model_name,
            "strategy": controller.strategy_mode,
            "selection_margin": controller.selection_margin,
            "incumbent_stop_reward": controller.incumbent_stop_reward,
            "tie_breaker": controller.tie_breaker,
            "stop_reason": controller.stop_reason(best, results),
        }
        manifest_json = shlex.quote(json.dumps(manifest, sort_keys=True))
        await environment.exec(
            f"{sandbox.reset_command()}; "
            f"{sandbox.apply_patch_command(best.patch_path)}; "
            "mkdir -p /logs/artifacts; "
            f"cp {shlex.quote(best.patch_path)} /logs/artifacts/model.patch; "
            f"printf '%s\n' {manifest_json} > {shlex.quote(str(ARTIFACT_ROOT / 'selection.json'))}",
            cwd="/app",
            timeout_sec=120,
        )
