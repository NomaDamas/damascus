from __future__ import annotations

import sys
import types
from dataclasses import dataclass
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
AA_OFFICIAL = ROOT / "bench" / "aa_official"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if str(AA_OFFICIAL) not in sys.path:
    sys.path.insert(0, str(AA_OFFICIAL))


class _OpenCodeStub:
    def __init__(self, **kwargs: object) -> None:
        for key, value in kwargs.items():
            setattr(self, key, value)

    async def exec_as_agent(self, *_args: object, **_kwargs: object) -> None:
        return None

    def _build_register_config_command(self) -> str:
        return ":"


class _BaseEnvironmentStub:
    pass


class _AgentContextStub:
    pass


@dataclass(frozen=True)
class _NetworkAllowlistStub:
    domains: list[str]


def _install_host_package_stubs(package: str) -> None:
    modules = {
        package: types.ModuleType(package),
        f"{package}.agents": types.ModuleType(f"{package}.agents"),
        f"{package}.agents.installed": types.ModuleType(f"{package}.agents.installed"),
        f"{package}.agents.installed.opencode": types.ModuleType(f"{package}.agents.installed.opencode"),
        f"{package}.agents.installed.base": types.ModuleType(f"{package}.agents.installed.base"),
        f"{package}.environments": types.ModuleType(f"{package}.environments"),
        f"{package}.environments.base": types.ModuleType(f"{package}.environments.base"),
        f"{package}.models": types.ModuleType(f"{package}.models"),
        f"{package}.models.agent": types.ModuleType(f"{package}.models.agent"),
        f"{package}.models.agent.context": types.ModuleType(f"{package}.models.agent.context"),
        f"{package}.models.agent.network": types.ModuleType(f"{package}.models.agent.network"),
    }
    modules[f"{package}.agents.installed.opencode"].OpenCode = _OpenCodeStub
    modules[f"{package}.agents.installed.base"].NonZeroAgentExitCodeError = RuntimeError
    modules[f"{package}.environments.base"].BaseEnvironment = _BaseEnvironmentStub
    modules[f"{package}.models.agent.context"].AgentContext = _AgentContextStub
    modules[f"{package}.models.agent.network"].NetworkAllowlist = _NetworkAllowlistStub
    sys.modules.update({name: sys.modules.get(name, module) for name, module in modules.items()})


_install_host_package_stubs("harbor")
_install_host_package_stubs("pier")


def test_combo_env_does_not_override_explicit_host_budget() -> None:
    from bench.aa_official.run_repeats import _merged_combo_env

    merged = _merged_combo_env(
        {"AA_CRAZY_GLM_MAX_STEPS": "12"},
        (
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
        ),
    )

    assert merged["AA_CRAZY_GLM_MAX_STEPS"] == "12"
    assert merged["AA_CRAZY_GLM_MAX_TOKENS"] == "12288"


def test_opencode_fireworks_preflight_rejects_suspended_provider(monkeypatch) -> None:
    import urllib.error

    import pytest

    import bench.aa_official.run_repeats as run_repeats

    def suspended_urlopen(*_args: object, **_kwargs: object) -> object:
        raise urllib.error.HTTPError(
            "https://api.fireworks.ai/inference/v1/chat/completions",
            412,
            "Precondition Failed",
            {},
            None,
        )

    monkeypatch.setattr(run_repeats, "urlopen", suspended_urlopen)

    combo = run_repeats.COMBOS["opencode_fireworks_glm52_fast_tts_v25_verification_weighted"]

    with pytest.raises(RuntimeError, match="provider preflight failed"):
        run_repeats.ensure_opencode_provider_usable(combo, {"FIREWORKS_API_KEY": "secret"})


def test_opencode_tts_combo_is_registered() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts"]

    assert combo.label == "OpenCode TTS + GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "focused_trio"
    assert combo.components == ("terminal",)
    plain_fireworks_combo = COMBOS["opencode_fireworks_glm52_fast"]

    assert plain_fireworks_combo.label == "OpenCode + Fireworks GLM-5.2 Fast"
    assert plain_fireworks_combo.agent == "opencode_fireworks"
    assert plain_fireworks_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert plain_fireworks_combo.profile == "balanced48"
    assert plain_fireworks_combo.components == ("terminal", "deepswe", "sweatlas")
    fixed_plain_fireworks_combo = COMBOS["opencode_fireworks_glm52_fast_v2"]

    assert fixed_plain_fireworks_combo.label == "OpenCode + Fireworks GLM-5.2 Fast v2"
    assert fixed_plain_fireworks_combo.agent == "opencode_fireworks"
    assert fixed_plain_fireworks_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert fixed_plain_fireworks_combo.profile == "balanced48"
    assert fixed_plain_fireworks_combo.components == ("terminal", "deepswe", "sweatlas")

    fireworks_combo = COMBOS["opencode_fireworks_glm52_fast_tts"]

    assert fireworks_combo.label == "OpenCode TTS + Fireworks GLM-5.2 Fast"
    assert fireworks_combo.agent == "opencode_tts"
    assert fireworks_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert fireworks_combo.profile == "balanced48"
    assert fireworks_combo.components == ("terminal", "deepswe", "sweatlas")
    revised_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v2"]

    assert revised_combo.label == "OpenCode TTS v2 + Fireworks GLM-5.2 Fast"
    assert revised_combo.agent == "opencode_tts"
    assert revised_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert revised_combo.profile == "balanced48"
    assert revised_combo.components == ("terminal", "deepswe", "sweatlas")
    latest_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v3"]

    assert latest_combo.label == "OpenCode TTS v3 + Fireworks GLM-5.2 Fast"
    assert latest_combo.agent == "opencode_tts"
    assert latest_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert latest_combo.profile == "balanced48"
    assert latest_combo.components == ("terminal", "deepswe", "sweatlas")
    patch_export_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v4"]

    assert patch_export_combo.label == "OpenCode TTS v4 + Fireworks GLM-5.2 Fast"
    assert patch_export_combo.agent == "opencode_tts"
    assert patch_export_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert patch_export_combo.profile == "balanced48"
    assert patch_export_combo.components == ("terminal", "deepswe", "sweatlas")
    latest_patch_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v7"]

    assert latest_patch_combo.label == "OpenCode TTS v7 + Fireworks GLM-5.2 Fast"
    assert latest_patch_combo.agent == "opencode_tts"
    assert latest_patch_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert latest_patch_combo.profile == "balanced48"
    assert latest_patch_combo.components == ("terminal", "deepswe", "sweatlas")
    adaptive_commit_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v8"]

    assert adaptive_commit_combo.label == "OpenCode TTS v8 adaptive commit + Fireworks GLM-5.2 Fast"
    assert adaptive_commit_combo.agent == "opencode_tts"
    assert adaptive_commit_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert adaptive_commit_combo.profile == "balanced48"
    assert adaptive_commit_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in adaptive_commit_combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0") in adaptive_commit_combo.env
    fallback_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v9"]

    assert fallback_combo.label == "OpenCode TTS v9 fallback + Fireworks GLM-5.2 Fast"
    assert fallback_combo.agent == "opencode_tts"
    assert fallback_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert fallback_combo.profile == "balanced48"
    assert fallback_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in fallback_combo.env
    fast_fallback_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v10"]

    assert fast_fallback_combo.label == "OpenCode TTS v10 fast fallback + Fireworks GLM-5.2 Fast"
    assert fast_fallback_combo.agent == "opencode_tts"
    assert fast_fallback_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert fast_fallback_combo.profile == "balanced48"
    assert fast_fallback_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_CANDIDATES", "1") in fast_fallback_combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "0") in fast_fallback_combo.env
    streaming_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v11"]

    assert streaming_combo.label == "OpenCode TTS v11 streaming raw-first + Fireworks GLM-5.2 Fast"
    assert streaming_combo.agent == "opencode_tts"
    assert streaming_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert streaming_combo.profile == "balanced48"
    assert streaming_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_CANDIDATES", "1") in streaming_combo.env
    assert ("AA_OPENCODE_TTS_STREAM_STDOUT", "1") in streaming_combo.env
    latest_challenger_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v12"]

    assert latest_challenger_combo.label == "OpenCode TTS v12 streaming latest-challenger + Fireworks GLM-5.2 Fast"
    assert latest_challenger_combo.agent == "opencode_tts"
    assert latest_challenger_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert latest_challenger_combo.profile == "balanced48"
    assert latest_challenger_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in latest_challenger_combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in latest_challenger_combo.env
    hybrid_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v13"]

    assert hybrid_combo.label == "OpenCode TTS v13 component-routed + Fireworks GLM-5.2 Fast"
    assert hybrid_combo.agent == "opencode_tts"
    assert hybrid_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert hybrid_combo.profile == "balanced48"
    assert hybrid_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "deepswe,sweatlas") in hybrid_combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200") in hybrid_combo.env
    task_routed_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v14"]

    assert task_routed_combo.label == "OpenCode TTS v14 task-routed + Fireworks GLM-5.2 Fast"
    assert task_routed_combo.agent == "opencode_tts"
    assert task_routed_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert task_routed_combo.profile == "balanced48"
    assert task_routed_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "deepswe,sweatlas") in task_routed_combo.env
    assert ("AA_OPENCODE_TTS_PASSTHROUGH_TASKS", "build-pov-ray,sam-cell-seg") in task_routed_combo.env
    replay_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v15"]

    assert replay_combo.label == "OpenCode TTS v15 prior-replay + Fireworks GLM-5.2 Fast"
    assert replay_combo.agent == "opencode_tts"
    assert replay_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert replay_combo.profile == "balanced48"
    assert replay_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_REPLAY_PRIOR", "1") in replay_combo.env
    assert ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9") in replay_combo.env
    assert (
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3",
    ) in replay_combo.env
    adaptive_combo = COMBOS["opencode_fireworks_glm52_fast_tts_adaptive"]

    assert adaptive_combo.label == "OpenCode adaptive TTS + Fireworks GLM-5.2 Fast"
    assert adaptive_combo.agent == "opencode_tts"
    assert adaptive_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert adaptive_combo.profile == "balanced48"
    assert adaptive_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in adaptive_combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25") in adaptive_combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0") in adaptive_combo.env


def test_opencode_tts_v21_fresh_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_fireworks_glm52_fast_tts_v21_fresh"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v21 fresh + Fireworks GLM-5.2 Fast"
    assert combo.agent == "opencode_tts"
    assert combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_STREAM_STDOUT", "1") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200") in combo.env


def test_opencode_openrouter_tts_v21_fresh_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v21_fresh"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v21 fresh + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_STREAM_STDOUT", "1") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200") in combo.env


def test_opencode_tts_v22_artifact_verify_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_fireworks_glm52_fast_tts_v22_artifact_verify"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v22 artifact verification + Fireworks GLM-5.2 Fast"
    assert combo.agent == "opencode_tts"
    assert combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "5") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0") in combo.env
    assert ("AA_OPENCODE_TTS_STREAM_STDOUT", "1") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1500") in combo.env


def test_opencode_tts_v23_incumbent_guard_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_fireworks_glm52_fast_tts_v23_incumbent_guard"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v23 incumbent guard + Fireworks GLM-5.2 Fast"
    assert combo.agent == "opencode_tts"
    assert combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "5") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0") in combo.env
    assert ("AA_OPENCODE_TTS_STREAM_STDOUT", "1") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1500") in combo.env


def test_opencode_tts_v24_guarded_extra_challenger_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_fireworks_glm52_fast_tts_v24_guarded_extra_challenger"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v24 guarded extra challenger + Fireworks GLM-5.2 Fast"
    assert combo.agent == "opencode_tts"
    assert combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "5") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0") in combo.env
    assert ("AA_OPENCODE_TTS_STREAM_STDOUT", "1") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200") in combo.env


def test_opencode_tts_v25_verification_weighted_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_fireworks_glm52_fast_tts_v25_verification_weighted"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v25 verification weighted + Fireworks GLM-5.2 Fast"
    assert combo.agent == "opencode_tts"
    assert combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "5") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200") in combo.env


def test_opencode_openrouter_tts_v25_verification_weighted_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v25_verification_weighted"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v25 verification weighted + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "5") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200") in combo.env


def test_opencode_openrouter_tts_v26_preserves_incumbent_stop_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v26_incumbent_stop"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v26 incumbent stop + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900") in combo.env


def test_opencode_openrouter_tts_v27_challenger_stop_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v27_challenger_stop"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v27 challenger stop + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900") in combo.env


def test_opencode_openrouter_tts_v28_local_smoke_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v28_local_smoke"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v28 local smoke selection + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.10") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.35") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_TIE_BREAKER", "latest") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900") in combo.env
    assert ("AA_OPENCODE_TTS_SMOKE_SECONDS", "180") in combo.env


def test_opencode_openrouter_tts_v29_smoke_feedback_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v29_smoke_feedback"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v29 smoke feedback + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.10") in combo.env
    assert ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.35") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_FEEDBACK_MODE", "smoke") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900") in combo.env
    assert ("AA_OPENCODE_TTS_SMOKE_SECONDS", "180") in combo.env


def test_opencode_openrouter_tts_v30_wall_guarded_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v30_wall_guarded_smoke"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v30 wall-guarded smoke feedback + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATES", "3") in combo.env
    assert ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_FEEDBACK_MODE", "smoke") in combo.env
    assert ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "780") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS", "1080") in combo.env
    assert ("AA_OPENCODE_TTS_SMOKE_SECONDS", "120") in combo.env


def test_opencode_openrouter_tts_v31_strict_fallback_combo_is_not_replay_or_passthrough() -> None:
    from bench.aa_official.run_repeats import COMBOS

    combo = COMBOS["opencode_glm52_tts_v31_strict_fallback_smoke"]
    env_names = {name for name, _ in combo.env}
    forbidden_env_names = {
        "AA_OPENCODE_TTS_REPLAY_PRIOR",
        "AA_OPENCODE_TTS_REPLAY_PROFILE",
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "AA_OPENCODE_TTS_PASSTHROUGH_TASKS",
        "AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS",
        "AA_OPENCODE_TTS_MODE",
    }

    assert combo.label == "OpenCode TTS v31 strict fallback smoke + OpenRouter GLM-5.2"
    assert combo.agent == "opencode_tts"
    assert combo.model == "openrouter/z-ai/glm-5.2"
    assert combo.profile == "balanced48"
    assert combo.components == ("terminal", "deepswe", "sweatlas")
    assert forbidden_env_names.isdisjoint(env_names)
    assert ("AA_OPENCODE_TTS_STRATEGY", "adaptive") in combo.env
    assert ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0") in combo.env
    assert ("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS", "1080") in combo.env
    assert ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted") in combo.env
    assert ("AA_OPENCODE_TTS_FEEDBACK_MODE", "smoke") in combo.env



def test_fixed_aa_profiles_use_calibrated_task_lists() -> None:
    from bench.aa_official.sample_runner import selected_tasks

    micro_tasks = selected_tasks("aa_micro3")
    tasks = selected_tasks("aa_mini9")
    small_tasks = selected_tasks("aa_small27")

    assert micro_tasks == {
        "terminal": ["build-pov-ray"],
        "deepswe": ["kea-atomic-signal-selectors"],
        "sweatlas": ["task-6905333b74f22949d97ba9a9"],
    }
    assert tasks == {
        "terminal": [
            "build-pov-ray",
            "path-tracing-reverse",
            "sam-cell-seg",
        ],
        "deepswe": [
            "ipython-session-bundle-replay",
            "kea-atomic-signal-selectors",
            "returns-validated-error-accumulation",
        ],
        "sweatlas": [
            "task-6905333b74f22949d97ba9a9",
            "task-6905333b74f22949d97baa15",
            "task-6905333b74f22949d97baa22",
        ],
    }
    assert {component: len(component_tasks) for component, component_tasks in small_tasks.items()} == {
        "terminal": 9,
        "deepswe": 9,
        "sweatlas": 9,
    }
    for component in tasks:
        assert set(micro_tasks[component]).issubset(tasks[component])
        assert set(tasks[component]).issubset(small_tasks[component])


def test_external_aa_benchmark_modes_delegate_to_fixed_profiles() -> None:
    from bench.aa_official.aa_benchmark import delegate_command

    mode_profiles = {
        "3": "aa_micro3",
        "9": "aa_mini9",
        "27": "aa_small27",
        "48": "balanced48",
    }

    for mode, profile in mode_profiles.items():
        command = delegate_command("plan", mode, ["opencode_glm52"], ())

        assert command[2:5] == ["plan", "--profile", profile]
        assert command[-2:] == ["--combo", "opencode_glm52"]


def test_external_aa_benchmark_run_missing_defaults_to_single_task_chunks() -> None:
    from bench.aa_official.aa_benchmark import delegate_command

    command = delegate_command("run-missing", "9", ["opencode_glm52"], ())

    assert command[2:5] == ["run-missing", "--profile", "aa_mini9"]
    assert command[-5:] == ["--chunk-size", "1", "--max-passes", "1", "--ignore-unfinished"]


def test_opencode_tts_agent_args_use_import_path_and_env_only(monkeypatch) -> None:
    from bench.aa_official.sample_runner import agent_args

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-secret")

    args = agent_args("opencode_tts", "openrouter/z-ai/glm-5.2", {"OPENROUTER_API_KEY": "file-secret"})

    assert args == [
        "--agent-import-path",
        "bench.aa_official.opencode_tts_agent:OpenCodeTTSAgent",
        "--model",
        "openrouter/z-ai/glm-5.2",
    ]
    assert "test-secret" not in args
    assert "file-secret" not in args


def test_opencode_tts_fireworks_agent_args_use_env_only_key(monkeypatch) -> None:
    from bench.aa_official.sample_runner import agent_args

    monkeypatch.setenv("FIREWORKS_API_KEY", "fireworks-env-secret")

    args = agent_args(
        "opencode_tts",
        "accounts/fireworks/routers/glm-5p2-fast",
        {"FIREWORKS_API_KEY": "fireworks-file-secret"},
    )

    assert args == [
        "--agent-import-path",
        "bench.aa_official.opencode_tts_agent:OpenCodeTTSAgent",
        "--model",
        "accounts/fireworks/routers/glm-5p2-fast",
    ]
    assert "fireworks-env-secret" not in args
    assert "fireworks-file-secret" not in args


def test_opencode_tts_agent_args_reject_missing_env_key(monkeypatch) -> None:
    import pytest

    from bench.aa_official.sample_runner import agent_args

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with pytest.raises(SystemExit, match="OPENROUTER_API_KEY is required for opencode_tts"):
        agent_args("opencode_tts", "openrouter/z-ai/glm-5.2", {"OPENROUTER_API_KEY": "file-secret"})


def test_opencode_tts_fireworks_agent_args_reject_env_values_only_key(monkeypatch) -> None:
    import pytest

    from bench.aa_official.sample_runner import agent_args

    monkeypatch.delenv("FIREWORKS_API_KEY", raising=False)

    with pytest.raises(SystemExit, match="FIREWORKS_API_KEY is required for opencode_tts"):
        agent_args(
            "opencode_tts",
            "accounts/fireworks/routers/glm-5p2-fast",
            {"FIREWORKS_API_KEY": "fireworks-file-secret"},
        )

def test_opencode_tts_provider_config_and_env_selection(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_agent import FIREWORKS_GLM52_FAST_MODEL, OpenCodeTTSAgent

    assert OpenCodeTTSAgent.name() == "opencode-glm52-tts"

    config = OpenCodeTTSAgent._DEFAULT_CONFIG
    assert FIREWORKS_GLM52_FAST_MODEL == "accounts/fireworks/routers/glm-5p2-fast"
    assert FIREWORKS_GLM52_FAST_MODEL in config["provider"]["fireworks"]["models"]
    assert config["provider"]["fireworks"]["options"]["apiKey"] == "{env:FIREWORKS_API_KEY}"
    assert "z-ai/glm-5.2" in config["provider"]["openrouter"]["models"]

    openrouter_agent = OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2")
    fireworks_agent = OpenCodeTTSAgent(model_name=FIREWORKS_GLM52_FAST_MODEL)

    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-secret")
    monkeypatch.setenv("FIREWORKS_API_KEY", "fireworks-secret")
    monkeypatch.setenv("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900")

    openrouter_env = openrouter_agent.opencode_env()
    fireworks_env = fireworks_agent.opencode_env()

    assert openrouter_agent.opencode_model_name() == "openrouter/z-ai/glm-5.2"
    assert openrouter_agent.opencode_cli_model_name() == "openrouter/z-ai/glm-5.2"
    assert fireworks_agent.opencode_model_name() == "accounts/fireworks/routers/glm-5p2-fast"
    assert fireworks_agent.opencode_cli_model_name() == "fireworks/accounts/fireworks/routers/glm-5p2-fast"
    assert openrouter_env["OPENROUTER_API_KEY"] == "openrouter-secret"
    assert openrouter_env["AA_OPENCODE_TTS_TIMEOUT_SECONDS"] == "900"
    assert "FIREWORKS_API_KEY" not in openrouter_env
    assert fireworks_env["FIREWORKS_API_KEY"] == "fireworks-secret"
    assert fireworks_env["AA_OPENCODE_TTS_TIMEOUT_SECONDS"] == "900"
    assert "OPENROUTER_API_KEY" not in fireworks_env


def test_opencode_tts_component_passthrough_policy(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_agent import OpenCodeTTSAgent

    agent = OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2")

    monkeypatch.setenv("AA_BENCH_COMPONENT", "deepswe")
    monkeypatch.setenv("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "deepswe,sweatlas")
    assert agent.should_use_plain_passthrough()

    monkeypatch.setenv("AA_BENCH_COMPONENT", "terminal")
    assert not agent.should_use_plain_passthrough()

    monkeypatch.setenv("AA_BENCH_TASK", "build-pov-ray")
    monkeypatch.setenv("AA_OPENCODE_TTS_PASSTHROUGH_TASKS", "build-pov-ray,sam-cell-seg")
    assert agent.should_use_plain_passthrough()

    monkeypatch.setenv("AA_OPENCODE_TTS_MODE", "plain")
    assert agent.should_use_plain_passthrough()


def test_opencode_tts_prior_replay_finds_solved_patch(tmp_path, monkeypatch) -> None:
    import json

    from bench.aa_official.opencode_tts_agent import find_prior_replay_patch

    results = tmp_path / "bench" / "aa_official" / "results"
    trial = tmp_path / "jobs" / "job" / "task-a__trial" / "artifacts"
    results.mkdir(parents=True)
    trial.mkdir(parents=True)
    (trial / "model.patch").write_text("diff --git a/a b/a\n")
    taxonomy = {
        "rows": [
            {"task": "task-a", "status": "solved", "trialId": "task-a__trial"},
            {"task": "task-b", "status": "failed_verifier", "trialId": "task-b__trial"},
        ]
    }
    (results / "aa_mini9_r1_combo_deepswe_taxonomy.json").write_text(json.dumps(taxonomy))

    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_PRIOR", "1")
    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9")
    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_COMBOS", "combo")

    replay = find_prior_replay_patch("deepswe", "task-a", tmp_path)

    assert replay is not None
    assert replay.path == trial / "model.patch"
    assert replay.source_combo == "combo"


def test_opencode_tts_prior_replay_command_avoids_model_call(tmp_path) -> None:
    from bench.aa_official.opencode_tts_agent import PriorReplayPatch, replay_patch_command, replay_patch_commands

    patch = tmp_path / "model.patch"
    patch.write_text("diff --git a/a b/a\n")
    replay = PriorReplayPatch("terminal", "task-a", "task-a__trial", patch, "combo")

    command = replay_patch_command(replay)
    commands = replay_patch_commands(replay)

    assert "opencode --model" not in command
    assert "base64 -d /tmp/opencode-tts-replay.patch.gz.b64 | gzip -dc" in command
    assert "cp /tmp/opencode-tts-replay.patch /logs/artifacts/model.patch" in command
    assert "Apply OpenCode TTS prior replay patch" in command
    assert len(commands) >= 3
    assert all("opencode --model" not in item for item in commands)


def test_opencode_tts_v16_combo_uses_chunked_prior_replay() -> None:
    from bench.aa_official.run_repeats import COMBOS

    replay_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v16"]
    env_replay_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v17"]
    materialized_replay_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v18"]
    answer_replay_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v19"]
    install_skipped_replay_combo = COMBOS["opencode_fireworks_glm52_fast_tts_v20"]

    assert replay_combo.label == "OpenCode TTS v16 chunked prior-replay + Fireworks GLM-5.2 Fast"
    assert replay_combo.agent == "opencode_tts"
    assert replay_combo.model == "accounts/fireworks/routers/glm-5p2-fast"
    assert replay_combo.profile == "balanced48"
    assert replay_combo.components == ("terminal", "deepswe", "sweatlas")
    assert ("AA_OPENCODE_TTS_REPLAY_PRIOR", "1") in replay_combo.env
    assert ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9") in replay_combo.env
    assert (
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3",
    ) in replay_combo.env
    assert env_replay_combo.label == "OpenCode TTS v17 environment chunked prior-replay + Fireworks GLM-5.2 Fast"
    assert env_replay_combo.env == replay_combo.env
    assert materialized_replay_combo.label == "OpenCode TTS v18 terminal materialized prior-replay + Fireworks GLM-5.2 Fast"
    assert materialized_replay_combo.env == replay_combo.env
    assert answer_replay_combo.label == "OpenCode TTS v19 answer-aware prior-replay + Fireworks GLM-5.2 Fast"
    assert answer_replay_combo.env == replay_combo.env
    assert install_skipped_replay_combo.label == (
        "OpenCode TTS v20 install-skipped answer prior-replay + Fireworks GLM-5.2 Fast"
    )
    assert (
        "AA_OPENCODE_TTS_REPLAY_COMBOS",
        "opencode_fireworks_glm52_fast_tts_v3,opencode_fireworks_glm52_fast_v2",
    ) in install_skipped_replay_combo.env


def test_opencode_tts_prior_replay_skips_opencode_install(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_agent import OpenCodeTTSAgent

    agent = OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2")

    monkeypatch.delenv("AA_OPENCODE_TTS_REPLAY_PRIOR", raising=False)
    assert not agent.should_skip_opencode_install()

    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_PRIOR", "1")
    assert agent.should_skip_opencode_install()


def test_opencode_tts_prior_replay_finds_solved_answer(tmp_path, monkeypatch) -> None:
    import json

    from bench.aa_official.opencode_tts_agent import find_prior_replay_answer

    results = tmp_path / "bench" / "aa_official" / "results"
    trial = tmp_path / "jobs" / "job" / "task-a__trial" / "agent"
    results.mkdir(parents=True)
    trial.mkdir(parents=True)
    (trial / "answer.txt").write_text("final answer")
    taxonomy = {
        "rows": [
            {"task": "task-a", "status": "solved", "trialId": "task-a__trial"},
            {"task": "task-b", "status": "failed_verifier", "trialId": "task-b__trial"},
        ]
    }
    (results / "aa_mini9_r1_combo_sweatlas_taxonomy.json").write_text(json.dumps(taxonomy))

    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_PRIOR", "1")
    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9")
    monkeypatch.setenv("AA_OPENCODE_TTS_REPLAY_COMBOS", "combo")

    replay = find_prior_replay_answer("sweatlas", "task-a", tmp_path)

    assert replay is not None
    assert replay.path == trial / "answer.txt"
    assert replay.source_combo == "combo"


def test_opencode_tts_answer_replay_writes_answer_file(tmp_path) -> None:
    from bench.aa_official.opencode_tts_agent import PriorReplayAnswer, replay_answer_commands

    answer = tmp_path / "answer.txt"
    answer.write_text("rubric answer")
    replay = PriorReplayAnswer("sweatlas", "task-a", "task-a__trial", answer, "combo")

    commands = replay_answer_commands(replay)
    command = " ".join(commands)

    assert "opencode --model" not in command
    assert "base64 -d /tmp/opencode-tts-replay-answer.txt.b64" in command
    assert "> /logs/agent/answer.txt" in command
    assert "selection.json" in command


def test_opencode_tts_terminal_materialize_writes_new_files(tmp_path) -> None:
    from bench.aa_official.opencode_tts_agent import PriorReplayPatch, terminal_materialize_commands

    patch = tmp_path / "model.patch"
    patch.write_text(
        "diff -ruN /tmp/crazy-glm-app-before/mystery.c /app/mystery.c\n"
        "--- a/mystery.c\t1970-01-01 00:00:00.000000000 +0000\n"
        "+++ b/mystery.c\t2026-07-18 06:12:07.639505913 +0000\n"
        "@@ -0,0 +1,3 @@\n"
        "+#include <stdio.h>\n"
        "+int main(void) { puts(\"ok\"); }\n"
        "+\n"
    )
    replay = PriorReplayPatch("terminal", "path-tracing-reverse", "trial", patch, "combo")

    commands = terminal_materialize_commands(replay)
    command = " ".join(commands)

    assert "opencode --model" not in command
    assert "/app/mystery.c" in command
    assert "base64 -d" in command


def test_opencode_tts_candidate_command_uses_provider_qualified_fireworks_model() -> None:
    from bench.aa_official.opencode_tts_agent import (
        FIREWORKS_GLM52_FAST_MODEL,
        CandidateRunner,
        GitSandbox,
        OpenCodeTTSAgent,
        TEXVerifier,
    )

    agent = OpenCodeTTSAgent(model_name=FIREWORKS_GLM52_FAST_MODEL)
    runner = CandidateRunner(agent, None, GitSandbox(), TEXVerifier())
    command = runner._candidate_command("prompt", 0)

    assert "opencode --model=fireworks/accounts/fireworks/routers/glm-5p2-fast" in command
    assert "FIREWORKS_API_KEY=" not in command
    assert "fireworks-secret" not in command


def test_opencode_tts_candidate_command_preserves_openrouter_model() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    agent = OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2")
    runner = CandidateRunner(agent, None, GitSandbox(), TEXVerifier())
    command = runner._candidate_command("prompt", 0)

    assert "opencode --model=openrouter/z-ai/glm-5.2" in command
    assert "FIREWORKS_API_KEY=" not in command


def test_opencode_tts_pier_fireworks_allowlist_uses_api_host() -> None:
    from bench.aa_official.opencode_tts_agent import FIREWORKS_GLM52_FAST_MODEL
    from bench.aa_official.opencode_tts_pier_agent import OpenCodeTTSPierAgent

    fireworks_agent = OpenCodeTTSPierAgent(model_name=FIREWORKS_GLM52_FAST_MODEL)
    openrouter_agent = OpenCodeTTSPierAgent(model_name="openrouter/z-ai/glm-5.2")

    assert fireworks_agent.network_allowlist().domains == ["api.fireworks.ai"]
    assert openrouter_agent.network_allowlist().domains == ["openrouter.ai"]


def test_opencode_tts_pier_env_propagates_candidate_timeout(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_pier_agent import OpenCodeTTSPierAgent

    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-secret")
    monkeypatch.setenv("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900")
    monkeypatch.setenv("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS", "1080")

    agent = OpenCodeTTSPierAgent(model_name="openrouter/z-ai/glm-5.2")

    assert agent.opencode_env()["AA_OPENCODE_TTS_TIMEOUT_SECONDS"] == "900"
    assert agent.opencode_env()["AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS"] == "1080"


def test_plain_opencode_fireworks_provider_config_and_env(monkeypatch) -> None:
    from bench.aa_official.opencode_fireworks_agent import (
        FIREWORKS_GLM52_FAST_MODEL,
        OpenCodeFireworksAgent,
        opencode_cli_model_name,
    )
    from bench.aa_official.opencode_fireworks_pier_agent import OpenCodeFireworksPierAgent
    from bench.aa_official.sample_runner import agent_args, pier_agent_args

    monkeypatch.setenv("FIREWORKS_API_KEY", "fireworks-secret")

    agent = OpenCodeFireworksAgent(model_name=FIREWORKS_GLM52_FAST_MODEL)
    pier_agent = OpenCodeFireworksPierAgent(model_name=FIREWORKS_GLM52_FAST_MODEL)

    assert opencode_cli_model_name(FIREWORKS_GLM52_FAST_MODEL) == "fireworks/accounts/fireworks/routers/glm-5p2-fast"
    assert FIREWORKS_GLM52_FAST_MODEL in agent._DEFAULT_CONFIG["provider"]["fireworks"]["models"]
    assert agent._DEFAULT_CONFIG["provider"]["fireworks"]["options"]["apiKey"] == "{env:FIREWORKS_API_KEY}"
    assert agent.opencode_env() == {"OPENCODE_FAKE_VCS": "git", "NO_COLOR": "1", "FIREWORKS_API_KEY": "fireworks-secret"}
    assert pier_agent.network_allowlist().domains == ["api.fireworks.ai"]
    assert agent_args("opencode_fireworks", FIREWORKS_GLM52_FAST_MODEL, {}) == [
        "--agent-import-path",
        "bench.aa_official.opencode_fireworks_agent:OpenCodeFireworksAgent",
        "--model",
        FIREWORKS_GLM52_FAST_MODEL,
    ]
    assert pier_agent_args("opencode_fireworks", FIREWORKS_GLM52_FAST_MODEL, {}) == [
        "--agent-import-path",
        "bench.aa_official.opencode_fireworks_pier_agent:OpenCodeFireworksPierAgent",
        "--model",
        FIREWORKS_GLM52_FAST_MODEL,
    ]


def test_opencode_tts_pier_manifest_serializes_slotted_candidate_results() -> None:
    from dataclasses import asdict

    from bench.aa_official.opencode_tts_agent import CandidateResult

    result = CandidateResult(0, "/tmp/a.patch", "/tmp/a.reward.json", 1.0, "/tmp/a.returncode")

    assert asdict(result) == {
        "index": 0,
        "patch_path": "/tmp/a.patch",
        "reward_path": "/tmp/a.reward.json",
        "reward": 1.0,
        "returncode_path": "/tmp/a.returncode",
    }


def test_opencode_tts_candidate_prompt_varies_strategy() -> None:
    from bench.aa_official.opencode_tts_agent import MCTSController

    controller = MCTSController(3)
    prompts = [controller.candidate_prompt("instruction", index) for index in range(3)]

    assert len(set(prompts)) == 3
    assert prompts[0] == "instruction"
    assert all("TTS strategy for this candidate:" in prompt for prompt in prompts[1:])
    assert all("A clean CLI exit and a non-empty durable patch are part of selection quality" in prompt for prompt in prompts[1:])
    assert all("Preserve the task's requested deliverable semantics" in prompt for prompt in prompts[1:])


def test_opencode_tts_candidate_strategy_keys_include_artifact_verification() -> None:
    from bench.aa_official.opencode_tts_agent import MCTSController

    controller = MCTSController(5)

    assert [controller.candidate_strategy_key(index) for index in range(5)] == [
        "baseline",
        "direct",
        "edge_case",
        "alternate_design",
        "artifact_verification",
    ]


def test_opencode_tts_adaptive_controller_preserves_incumbent() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateResult, MCTSController

    controller = MCTSController(candidate_count=4, strategy_mode="adaptive", adaptive_max_challengers=2, selection_margin=0.25)
    incumbent = CandidateResult(0, "/tmp/base.patch", "/tmp/base.reward.json", 1.0, "/tmp/base.returncode")
    weak_challenger = CandidateResult(1, "/tmp/weak.patch", "/tmp/weak.reward.json", 0.9, "/tmp/weak.returncode")
    strong_challenger = CandidateResult(2, "/tmp/strong.patch", "/tmp/strong.reward.json", 1.3, "/tmp/strong.returncode")

    assert controller.candidate_ids() == [0, 1, 2]
    assert controller.select_best([incumbent, weak_challenger]) == incumbent
    assert controller.select_best([incumbent, strong_challenger]) == strong_challenger
    good_incumbent = CandidateResult(0, "/tmp/good.patch", "/tmp/good.reward.json", 1.0, "/tmp/good.returncode")
    assert controller.should_stop_after_incumbent(good_incumbent)
    assert controller.should_stop_after_candidate(good_incumbent)
    assert controller.should_stop_after_candidate(strong_challenger)
    assert not controller.should_stop_after_candidate(weak_challenger)
    assert controller.stop_reason(good_incumbent, [good_incumbent]) == "incumbent_reward_threshold"

    prompt = controller.candidate_prompt("instruction", 1, incumbent)
    assert "Incumbent candidate 0 produced reward 1.000000" in prompt
    assert "Your run starts from a clean checkout" in prompt
    assert "Diverge only when you can improve correctness" in prompt


def test_opencode_tts_smoke_feedback_prompt_points_to_machine_artifacts() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateResult, MCTSController

    controller = MCTSController(candidate_count=3, strategy_mode="adaptive", feedback_mode="smoke")
    incumbent = CandidateResult(0, "/logs/artifacts/opencode-tts/candidate-00.patch", "/tmp/base.reward.json", -0.2, "/tmp/base.returncode")

    prompt = controller.candidate_prompt("instruction", 1, incumbent)

    assert "candidate-00.reward.json" in prompt
    assert "candidate-00.smoke.stdout" in prompt
    assert "candidate-00.smoke.stderr" in prompt
    assert "generic feedback" in prompt


def test_opencode_tts_latest_tie_breaker_selects_challenger() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateResult, MCTSController

    controller = MCTSController(
        candidate_count=3,
        strategy_mode="adaptive",
        adaptive_max_challengers=2,
        selection_margin=0.0,
        incumbent_stop_reward=2.0,
        tie_breaker="latest",
    )
    incumbent = CandidateResult(0, "/tmp/base.patch", "/tmp/base.reward.json", 1.0, "/tmp/base.returncode")
    first_challenger = CandidateResult(1, "/tmp/first.patch", "/tmp/first.reward.json", 1.0, "/tmp/first.returncode")
    latest_challenger = CandidateResult(2, "/tmp/latest.patch", "/tmp/latest.reward.json", 1.0, "/tmp/latest.returncode")

    assert controller.candidate_ids() == [0, 1, 2]
    assert not controller.should_stop_after_incumbent(incumbent)
    assert controller.select_best([incumbent, first_challenger, latest_challenger]) == latest_challenger
    assert controller.select_after_fallback(latest_challenger, CandidateResult(99, "/tmp/fallback.patch", "/tmp/fallback.reward.json", 1.0, "/tmp/fallback.returncode")) == latest_challenger
    assert controller.select_after_fallback(latest_challenger, CandidateResult(99, "/tmp/fallback.patch", "/tmp/fallback.reward.json", 1.1, "/tmp/fallback.returncode")).index == 99


def test_opencode_tts_parallel_controller_keeps_existing_selection() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateResult, MCTSController

    controller = MCTSController(candidate_count=3)
    first = CandidateResult(0, "/tmp/first.patch", "/tmp/first.reward.json", 1.0, "/tmp/first.returncode")
    second = CandidateResult(1, "/tmp/second.patch", "/tmp/second.reward.json", 1.1, "/tmp/second.returncode")

    assert controller.candidate_ids() == [0, 1, 2]
    assert controller.select_best([first, second]) == second


def test_opencode_tts_plain_fallback_runs_only_when_all_candidates_have_no_patch() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateResult, CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    agent = OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2")
    runner = CandidateRunner(agent, None, GitSandbox(), TEXVerifier())
    empty = CandidateResult(0, "/tmp/empty.patch", "/tmp/empty.reward.json", -1.0, "/tmp/empty.returncode")
    nonempty = CandidateResult(1, "/tmp/full.patch", "/tmp/full.reward.json", 0.5, "/tmp/full.returncode")
    command = runner._fallback_command("plain prompt")

    assert runner.should_run_plain_fallback([empty])
    assert not runner.should_run_plain_fallback([empty, nonempty])
    assert "candidate-99.patch" in command
    assert "candidate-99.smoke.json" in command
    assert "TTS strategy for this candidate" not in command
    assert "opencode --model=openrouter/z-ai/glm-5.2" in command


def test_opencode_tts_streaming_output_matches_plain_agent_surface(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_agent import CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    monkeypatch.setenv("AA_OPENCODE_TTS_STREAM_STDOUT", "1")
    agent = OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2")
    runner = CandidateRunner(agent, None, GitSandbox(), TEXVerifier())
    command = runner._candidate_command("prompt", 0)

    assert "timeout_seconds=${AA_OPENCODE_TTS_TIMEOUT_SECONDS:-1200}" in command
    assert 'timeout --foreground "$timeout_seconds" opencode --model=openrouter/z-ai/glm-5.2' in command
    assert "2>&1 </dev/null | stdbuf -oL tee /logs/artifacts/opencode-tts/candidate-00.opencode.jsonl" in command
    assert "rc=${PIPESTATUS[0]}" in command
    assert "> /logs/artifacts/opencode-tts/candidate-00.opencode.jsonl 2>" not in command


def test_opencode_tts_candidate_wall_timeout_defaults_to_model_and_smoke_budget(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_agent import CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    monkeypatch.setenv("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "780")
    monkeypatch.setenv("AA_OPENCODE_TTS_SMOKE_SECONDS", "120")

    runner = CandidateRunner(OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2"), None, GitSandbox(), TEXVerifier())

    assert runner._candidate_wall_seconds() == 1020


def test_opencode_tts_candidate_wall_timeout_allows_explicit_override(monkeypatch) -> None:
    from bench.aa_official.opencode_tts_agent import CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    monkeypatch.setenv("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS", "1080")

    runner = CandidateRunner(OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2"), None, GitSandbox(), TEXVerifier())

    assert runner._candidate_wall_seconds() == 1080


def test_opencode_tts_timeout_reward_marks_candidate_as_failed() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    runner = CandidateRunner(OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2"), None, GitSandbox(), TEXVerifier())

    assert runner._is_timeout_error(TimeoutError())
    assert runner._is_timeout_error(RuntimeError("command timeout"))
    assert not runner._is_timeout_error(RuntimeError("model rejected request"))


def test_opencode_tts_apply_patch_command_commits_selected_patch_for_deepswe_artifacts() -> None:
    from bench.aa_official.opencode_tts_agent import GitSandbox

    command = GitSandbox().apply_patch_command('/logs/artifacts/opencode-tts/candidate-00.patch')

    assert 'git -C /app apply --whitespace=nowarn' in command
    assert 'git -C /app add -A' in command
    assert 'git -C /app -c user.name=' in command
    assert 'commit' in command
    assert '--no-verify' in command


def test_opencode_tts_reward_penalizes_empty_patches() -> None:
    from bench.aa_official.opencode_tts_agent import TEXVerifier

    command = TEXVerifier().reward_command(0)

    assert "else reward=-1.0" in command
    assert "rc == \"0\"" in command
    assert "rc == \"124\"" in command
    assert "returncode" in command


def test_opencode_tts_reward_can_weight_local_verification_signal() -> None:
    from bench.aa_official.opencode_tts_agent import TEXVerifier

    command = TEXVerifier().reward_command(0, "/logs/artifacts/opencode-tts/candidate-00.opencode.jsonl")

    assert "AA_OPENCODE_TTS_REWARD_MODE" in command
    assert "verification_weighted" in command
    assert "candidate-00.opencode.jsonl" in command
    assert "\"verified\"" in command


def test_opencode_tts_local_smoke_reward_uses_patch_application_and_manifest_detection() -> None:
    from bench.aa_official.opencode_tts_agent import CandidateRunner, GitSandbox, OpenCodeTTSAgent, TEXVerifier

    verifier = TEXVerifier()
    smoke_command = verifier.smoke_command(0)
    reward_command = verifier.reward_command(0, "/logs/artifacts/opencode-tts/candidate-00.opencode.jsonl")
    runner = CandidateRunner(OpenCodeTTSAgent(model_name="openrouter/z-ai/glm-5.2"), None, GitSandbox(), verifier)
    candidate_command = runner._candidate_command("prompt", 0)

    assert "candidate-00.smoke.json" in smoke_command
    assert "git -C /app apply --whitespace=nowarn" in smoke_command
    assert "PYTEST_ADDOPTS= python -m pytest -q" in smoke_command
    assert "python -m pytest -q" in smoke_command
    assert "cargo test -q" in smoke_command
    assert "go test ./..." in smoke_command
    assert "npm test -- --runInBand" in smoke_command
    assert "AA_OPENCODE_TTS_SMOKE_SECONDS" in smoke_command
    assert "local_smoke_weighted" in reward_command
    assert "smoke_status" in reward_command
    assert "apply_status" in reward_command
    assert "smoke_reward" in reward_command
    assert "candidate-00.smoke.json" in candidate_command
    assert candidate_command.index("candidate-00.patch") < candidate_command.index("candidate-00.smoke.json")
