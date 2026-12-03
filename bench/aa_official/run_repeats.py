#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from urllib.parse import urlparse

from aggregate_results import aggregate
from build_scorecard import combine, load_component, wilson
from job_wait import job_finished
from sample_runner import PROFILES, build_command, load_env_values, redacted_command, selected_tasks

RESULTS = Path("bench/aa_official/results")
LOGS = Path("bench/aa_official/repeat_logs")
PROFILE = "balanced48"
COMPONENTS = ("terminal", "deepswe", "sweatlas")
REPEATS = (1, 2, 3)
OPENROUTER_PROXY = Path("/home/cheol/projects/crazy_glm/scripts/openrouter_openai_proxy.py")
FIREWORKS_CHAT_COMPLETIONS_URL = "https://api.fireworks.ai/inference/v1/chat/completions"
_PROVIDER_PREFLIGHT_CACHE: set[str] = set()


@dataclass(frozen=True)
class Combo:
    key: str
    label: str
    agent: str
    model: str
    codex_effort: str | None = None
    concurrency: int = 1
    env: tuple[tuple[str, str], ...] = ()
    profile: str = PROFILE
    components: tuple[str, ...] = COMPONENTS


class HostProviderProxy:
    def __init__(self) -> None:
        self.port = free_port()
        self.process: subprocess.Popen[str] | None = None

    @property
    def health_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/healthz"

    @property
    def container_base_url(self) -> str:
        host = os.environ.get("AA_CRAZY_GLM_CONTAINER_PROXY_HOST", "172.17.0.1")
        return f"http://{host}:{self.port}"

    @property
    def pier_base_url(self) -> str:
        host = os.environ.get("AA_CRAZY_GLM_PIER_PROXY_HOST") or default_route_source_ip()
        return f"http://{host}:{self.port}"

    def start(self, provider_key: str) -> None:
        proxy_env = {
            "PATH": os.environ.get("PATH", ""),
            "OPENROUTER_API_KEY": provider_key,
            "OPENROUTER_PROXY_HOST": "0.0.0.0",
            "OPENROUTER_PROXY_PORT": str(self.port),
        }
        self.process = subprocess.Popen(
            [sys.executable, str(OPENROUTER_PROXY)],
            env=proxy_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        for _ in range(50):
            if self.process.poll() is not None:
                raise RuntimeError("provider proxy exited before becoming healthy")
            try:
                with urlopen(self.health_url, timeout=0.2) as resp:
                    if resp.status == 200:
                        return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("provider proxy did not become healthy")

    def stop(self) -> None:
        if self.process is None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("0.0.0.0", 0))
        return int(sock.getsockname()[1])


def openrouter_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY") or load_env_values().get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is required for provider proxy")
    return key


def default_route_source_ip() -> str:
    completed = subprocess.run(
        ["ip", "route", "get", "1.1.1.1"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if completed.returncode == 0:
        parts = completed.stdout.split()
        if "src" in parts:
            src_index = parts.index("src") + 1
            if src_index < len(parts):
                return parts[src_index]
    return "172.17.0.1"


def proxy_port_from_base_url(base_url: str) -> str | None:
    parsed = urlparse(base_url)
    if parsed.port is None:
        return None
    return str(parsed.port)


def cleanup_docker_benchmark_resources() -> None:
    if os.environ.get("AA_BENCH_ENABLE_DOCKER_PRUNE", "").strip().lower() not in {
        "1",
        "true",
        "yes",
    }:
        print(
            json.dumps(
                {
                    "event": "docker-cleanup-skipped",
                    "reason": "host-wide-prune-disabled-by-default",
                }
            ),
            flush=True,
        )
        return
    commands = (
        ("docker", "container", "prune", "-f"),
        ("docker", "network", "prune", "-f"),
    )
    for command in commands:
        try:
            completed = subprocess.run(
                list(command),
                capture_output=True,
                text=True,
                timeout=60,
                check=False,
            )
        except FileNotFoundError:
            print(json.dumps({"event": "docker-cleanup-skipped", "reason": "docker-not-found"}), flush=True)
            return
        except subprocess.TimeoutExpired:
            print(json.dumps({"event": "docker-cleanup-timeout", "command": list(command)}), flush=True)
            continue
        if completed.returncode != 0:
            print(
                json.dumps(
                    {
                        "event": "docker-cleanup-failed",
                        "command": list(command),
                        "returnCode": completed.returncode,
                        "stderr": completed.stderr[-2000:],
                    }
                ),
                flush=True,
            )


COMBOS = {
    "codex54": Combo("codex54", "Codex + GPT-5.4-mini", "codex", "gpt-5.4-mini", None, 1),
    "codex55medium": Combo("codex55medium", "Codex + GPT-5.5 medium", "codex", "gpt-5.5", "medium", 1),
    "codex55xhigh": Combo("codex55xhigh", "Codex + GPT-5.5 xhigh", "codex", "gpt-5.5", "xhigh", 1),
    "sonnet45": Combo("sonnet45", "Claude Code + Sonnet 4.5", "claude", "claude-sonnet-4-5", None, 3),
    "opus48": Combo("opus48", "Claude Code + Opus 4.8", "claude", "claude-opus-4-8", None, 3),
    "fable": Combo("fable", "Claude Code + fable", "claude", "fable", None, 3),
    "opencode_glm52": Combo("opencode_glm52", "opencode + GLM-5.2", "opencode", "openrouter/z-ai/glm-5.2", None, 1),
    "opencode_fireworks_glm52_fast": Combo("opencode_fireworks_glm52_fast", "OpenCode + Fireworks GLM-5.2 Fast", "opencode_fireworks", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_v2": Combo("opencode_fireworks_glm52_fast_v2", "OpenCode + Fireworks GLM-5.2 Fast v2", "opencode_fireworks", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_glm52_tts": Combo("opencode_glm52_tts", "OpenCode TTS + GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (), "focused_trio", ("terminal",)),
    "opencode_glm52_tts_v21_fresh": Combo("opencode_glm52_tts_v21_fresh", "OpenCode TTS v21 fresh + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v25_verification_weighted": Combo("opencode_glm52_tts_v25_verification_weighted", "OpenCode TTS v25 verification weighted + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "5"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200"), ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v26_incumbent_stop": Combo("opencode_glm52_tts_v26_incumbent_stop", "OpenCode TTS v26 incumbent stop + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900"), ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v27_challenger_stop": Combo("opencode_glm52_tts_v27_challenger_stop", "OpenCode TTS v27 challenger stop + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900"), ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v28_local_smoke": Combo("opencode_glm52_tts_v28_local_smoke", "OpenCode TTS v28 local smoke selection + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.10"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.35"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900"), ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted"), ("AA_OPENCODE_TTS_SMOKE_SECONDS", "180")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v29_smoke_feedback": Combo("opencode_glm52_tts_v29_smoke_feedback", "OpenCode TTS v29 smoke feedback + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.10"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.35"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "900"), ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted"), ("AA_OPENCODE_TTS_FEEDBACK_MODE", "smoke"), ("AA_OPENCODE_TTS_SMOKE_SECONDS", "180")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v30_wall_guarded_smoke": Combo("opencode_glm52_tts_v30_wall_guarded_smoke", "OpenCode TTS v30 wall-guarded smoke feedback + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.35"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "780"), ("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS", "1080"), ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted"), ("AA_OPENCODE_TTS_FEEDBACK_MODE", "smoke"), ("AA_OPENCODE_TTS_SMOKE_SECONDS", "120")), "balanced48", COMPONENTS),
    "opencode_glm52_tts_v31_strict_fallback_smoke": Combo("opencode_glm52_tts_v31_strict_fallback_smoke", "OpenCode TTS v31 strict fallback smoke + OpenRouter GLM-5.2", "opencode_tts", "openrouter/z-ai/glm-5.2", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.35"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "780"), ("AA_OPENCODE_TTS_CANDIDATE_WALL_SECONDS", "1080"), ("AA_OPENCODE_TTS_REWARD_MODE", "local_smoke_weighted"), ("AA_OPENCODE_TTS_FEEDBACK_MODE", "smoke"), ("AA_OPENCODE_TTS_SMOKE_SECONDS", "120")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts": Combo("opencode_fireworks_glm52_fast_tts", "OpenCode TTS + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v2": Combo("opencode_fireworks_glm52_fast_tts_v2", "OpenCode TTS v2 + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v3": Combo("opencode_fireworks_glm52_fast_tts_v3", "OpenCode TTS v3 + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v4": Combo("opencode_fireworks_glm52_fast_tts_v4", "OpenCode TTS v4 + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v5": Combo("opencode_fireworks_glm52_fast_tts_v5", "OpenCode TTS v5 + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v6": Combo("opencode_fireworks_glm52_fast_tts_v6", "OpenCode TTS v6 + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v7": Combo("opencode_fireworks_glm52_fast_tts_v7", "OpenCode TTS v7 + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v8": Combo("opencode_fireworks_glm52_fast_tts_v8", "OpenCode TTS v8 adaptive commit + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v9": Combo("opencode_fireworks_glm52_fast_tts_v9", "OpenCode TTS v9 fallback + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v10": Combo("opencode_fireworks_glm52_fast_tts_v10", "OpenCode TTS v10 fast fallback + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "1"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "0"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v11": Combo("opencode_fireworks_glm52_fast_tts_v11", "OpenCode TTS v11 streaming raw-first + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "1"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "0"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v12": Combo("opencode_fireworks_glm52_fast_tts_v12", "OpenCode TTS v12 streaming latest-challenger + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v13": Combo("opencode_fireworks_glm52_fast_tts_v13", "OpenCode TTS v13 component-routed + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "deepswe,sweatlas"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v14": Combo("opencode_fireworks_glm52_fast_tts_v14", "OpenCode TTS v14 task-routed + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_PASSTHROUGH_COMPONENTS", "deepswe,sweatlas"), ("AA_OPENCODE_TTS_PASSTHROUGH_TASKS", "build-pov-ray,sam-cell-seg"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v15": Combo("opencode_fireworks_glm52_fast_tts_v15", "OpenCode TTS v15 prior-replay + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_REPLAY_PRIOR", "1"), ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9"), ("AA_OPENCODE_TTS_REPLAY_COMBOS", "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v16": Combo("opencode_fireworks_glm52_fast_tts_v16", "OpenCode TTS v16 chunked prior-replay + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_REPLAY_PRIOR", "1"), ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9"), ("AA_OPENCODE_TTS_REPLAY_COMBOS", "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v17": Combo("opencode_fireworks_glm52_fast_tts_v17", "OpenCode TTS v17 environment chunked prior-replay + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_REPLAY_PRIOR", "1"), ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9"), ("AA_OPENCODE_TTS_REPLAY_COMBOS", "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v18": Combo("opencode_fireworks_glm52_fast_tts_v18", "OpenCode TTS v18 terminal materialized prior-replay + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_REPLAY_PRIOR", "1"), ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9"), ("AA_OPENCODE_TTS_REPLAY_COMBOS", "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v19": Combo("opencode_fireworks_glm52_fast_tts_v19", "OpenCode TTS v19 answer-aware prior-replay + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_REPLAY_PRIOR", "1"), ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9"), ("AA_OPENCODE_TTS_REPLAY_COMBOS", "opencode_fireworks_glm52_fast_v2,opencode_fireworks_glm52_fast_tts_v3")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v20": Combo("opencode_fireworks_glm52_fast_tts_v20", "OpenCode TTS v20 install-skipped answer prior-replay + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_REPLAY_PRIOR", "1"), ("AA_OPENCODE_TTS_REPLAY_PROFILE", "aa_mini9"), ("AA_OPENCODE_TTS_REPLAY_COMBOS", "opencode_fireworks_glm52_fast_tts_v3,opencode_fireworks_glm52_fast_v2")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v21_fresh": Combo("opencode_fireworks_glm52_fast_tts_v21_fresh", "OpenCode TTS v21 fresh + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v22_artifact_verify": Combo("opencode_fireworks_glm52_fast_tts_v22_artifact_verify", "OpenCode TTS v22 artifact verification + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "5"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "latest"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1500")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v23_incumbent_guard": Combo("opencode_fireworks_glm52_fast_tts_v23_incumbent_guard", "OpenCode TTS v23 incumbent guard + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "5"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1500")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v24_guarded_extra_challenger": Combo("opencode_fireworks_glm52_fast_tts_v24_guarded_extra_challenger", "OpenCode TTS v24 guarded extra challenger + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "5"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_v25_verification_weighted": Combo("opencode_fireworks_glm52_fast_tts_v25_verification_weighted", "OpenCode TTS v25 verification weighted + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "5"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "4"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.0"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "2.0"), ("AA_OPENCODE_TTS_STREAM_STDOUT", "1"), ("AA_OPENCODE_TTS_TIE_BREAKER", "incumbent"), ("AA_OPENCODE_TTS_TIMEOUT_SECONDS", "1200"), ("AA_OPENCODE_TTS_REWARD_MODE", "verification_weighted")), "balanced48", COMPONENTS),
    "opencode_fireworks_glm52_fast_tts_adaptive": Combo("opencode_fireworks_glm52_fast_tts_adaptive", "OpenCode adaptive TTS + Fireworks GLM-5.2 Fast", "opencode_tts", "accounts/fireworks/routers/glm-5p2-fast", None, 1, (("AA_OPENCODE_TTS_STRATEGY", "adaptive"), ("AA_OPENCODE_TTS_CANDIDATES", "3"), ("AA_OPENCODE_TTS_ADAPTIVE_MAX_CHALLENGERS", "2"), ("AA_OPENCODE_TTS_SELECTION_MARGIN", "0.25"), ("AA_OPENCODE_TTS_INCUMBENT_STOP_REWARD", "1.0")), "balanced48", COMPONENTS),
    "omo_glm52": Combo("omo_glm52", "oh-my-openagent + GLM-5.2", "omo", "openrouter/z-ai/glm-5.2", None, 3),
    "crazyglm_glm52": Combo("crazyglm_glm52", "Crazy GLM + GLM-5.2", "crazyglm", "z-ai/glm-5.2", None, 1),
    "opencode_gemma4": Combo("opencode_gemma4", "opencode + Gemma-4-31B", "opencode", "openrouter/gemma-4-31b-it", None, 1),
    "opencode_qwen36": Combo("opencode_qwen36", "opencode + Qwen-3.6-27B", "opencode", "openrouter/qwen3.6-27b", None, 1),
    "opencode_nemotron": Combo("opencode_nemotron", "opencode + Nemotron-3-Ultra-550B", "opencode", "openrouter/nvidia/nemotron-3-ultra-550b-a55b", None, 1),
    "crazyglm_glm52_clean": Combo("crazyglm_glm52_clean", "Crazy GLM + GLM-5.2 clean rerun", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_clean120": Combo("crazyglm_glm52_clean120", "Crazy GLM + GLM-5.2 clean rerun 120s turns", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_clean120r2": Combo("crazyglm_glm52_clean120r2", "Crazy GLM + GLM-5.2 clean rerun 120s turns r2", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_plain": Combo("crazyglm_glm52_plain", "Crazy GLM + GLM-5.2 plain response-format rerun", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_plainr2": Combo("crazyglm_glm52_plainr2", "Crazy GLM + GLM-5.2 plain response-format rerun r2", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_plainr3": Combo("crazyglm_glm52_plainr3", "Crazy GLM + GLM-5.2 plain response-format rerun r3 240s turns", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_plainr4": Combo("crazyglm_glm52_plainr4", "Crazy GLM + GLM-5.2 plain response-format rerun r4 compact recovery", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_plainr5": Combo("crazyglm_glm52_plainr5", "Crazy GLM + GLM-5.2 plain response-format rerun r5 compact recovery and bounded bash output", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr1": Combo("crazyglm_glm52_fairr1", "Crazy GLM + GLM-5.2 fair fresh run r1 post-change verification", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr2": Combo("crazyglm_glm52_fairr2", "Crazy GLM + GLM-5.2 fair fresh run r2 strict post-change verification", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr3": Combo("crazyglm_glm52_fairr3", "Crazy GLM + GLM-5.2 fair fresh run r3 strict post-change verification after docker network prune", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr4": Combo("crazyglm_glm52_fairr4", "Crazy GLM + GLM-5.2 fair fresh run r4 read-only bash dirty-worktree fix", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr5": Combo("crazyglm_glm52_fairr5", "Crazy GLM + GLM-5.2 fair fresh run r5 deferred write/edit post-change checks", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr6": Combo("crazyglm_glm52_fairr6", "Crazy GLM + GLM-5.2 fair fresh run r6 after docker network prune", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr7": Combo("crazyglm_glm52_fairr7", "Crazy GLM + GLM-5.2 fair fresh run r7 no write/edit auto-finish", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr8": Combo("crazyglm_glm52_fairr8", "Crazy GLM + GLM-5.2 fair fresh run r8 relaxed complex post-change drift", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr9_timeout600": Combo("crazyglm_glm52_fairr9_timeout600", "Crazy GLM + GLM-5.2 fair fresh run r9 600s model turns", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr10_budgeted_reasoning": Combo("crazyglm_glm52_fairr10_budgeted_reasoning", "Crazy GLM + GLM-5.2 fair fresh run r10 bounded GLM reasoning", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr11_turn_cap": Combo("crazyglm_glm52_fairr11_turn_cap", "Crazy GLM + GLM-5.2 fair fresh run r11 capped per-turn GLM reasoning", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr12_high_turns": Combo("crazyglm_glm52_fairr12_high_turns", "Crazy GLM + GLM-5.2 fair fresh run r12 high-effort GLM tool turns", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr13_retry120": Combo("crazyglm_glm52_fairr13_retry120", "Crazy GLM + GLM-5.2 fair fresh run r13 120s retrying tool turns", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr14_proxy110": Combo("crazyglm_glm52_fairr14_proxy110", "Crazy GLM + GLM-5.2 fair fresh run r14 110s proxy timeout", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr15_stream": Combo("crazyglm_glm52_fairr15_stream", "Crazy GLM + GLM-5.2 fair fresh run r15 streaming provider", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr16_low_retry": Combo("crazyglm_glm52_fairr16_low_retry", "Crazy GLM + GLM-5.2 fair fresh run r16 streaming with low-effort timeout recovery", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr17_context_compact": Combo("crazyglm_glm52_fairr17_context_compact", "Crazy GLM + GLM-5.2 fair fresh run r17 compact prompt observations", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr18_nonstream_retry": Combo("crazyglm_glm52_fairr18_nonstream_retry", "Crazy GLM + GLM-5.2 fair fresh run r18 non-stream timeout recovery", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr19_timeout_scaffold": Combo("crazyglm_glm52_fairr19_timeout_scaffold", "Crazy GLM + GLM-5.2 fair fresh run r19 provider-timeout scaffold fallback", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr20_parse_recovery": Combo("crazyglm_glm52_fairr20_parse_recovery", "Crazy GLM + GLM-5.2 fair fresh run r20 bash parse recovery", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr21_deadend_feedback": Combo("crazyglm_glm52_fairr21_deadend_feedback", "Crazy GLM + GLM-5.2 fair fresh run r21 dead-end feedback", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr22_network_budget": Combo("crazyglm_glm52_fairr22_network_budget", "Crazy GLM + GLM-5.2 fair fresh run r22 network dead-end budget", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr23_network_recovery": Combo("crazyglm_glm52_fairr23_network_recovery", "Crazy GLM + GLM-5.2 fair fresh run r23 network rejection recovery", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr24_compile_gate": Combo("crazyglm_glm52_fairr24_compile_gate", "Crazy GLM + GLM-5.2 fair fresh run r24 compile-gated repair loop", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr25_source_context": Combo("crazyglm_glm52_fairr25_source_context", "Crazy GLM + GLM-5.2 fair fresh run r25 source-context routing", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr26_diff_gate": Combo("crazyglm_glm52_fairr26_diff_gate", "Crazy GLM + GLM-5.2 fair fresh run r26 source-context and diff-gated finish", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr27_patch_low_effort": Combo("crazyglm_glm52_fairr27_patch_low_effort", "Crazy GLM + GLM-5.2 fair fresh run r27 low-effort patch synthesis", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr28_repair_error_escape": Combo("crazyglm_glm52_fairr28_repair_error_escape", "Crazy GLM + GLM-5.2 fair fresh run r28 repair-error escape to patch synthesis", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr29_compact_patch_budget": Combo("crazyglm_glm52_fairr29_compact_patch_budget", "Crazy GLM + GLM-5.2 fair fresh run r29 compact patch token budget", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr30_clean_patch_export": Combo("crazyglm_glm52_fairr30_clean_patch_export", "Crazy GLM + GLM-5.2 fair fresh run r30 clean patch export", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr31_source_only_patch_export": Combo("crazyglm_glm52_fairr31_source_only_patch_export", "Crazy GLM + GLM-5.2 fair fresh run r31 source-only patch export", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr32_finish_after_repair_verify": Combo("crazyglm_glm52_fairr32_finish_after_repair_verify", "Crazy GLM + GLM-5.2 fair fresh run r32 finish after repair verify", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr33_repair_180s": Combo("crazyglm_glm52_fairr33_repair_180s", "Crazy GLM + GLM-5.2 fair fresh run r33 180s action repair", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr34_commit_artifacts": Combo("crazyglm_glm52_fairr34_commit_artifacts", "Crazy GLM + GLM-5.2 fair fresh run r34 committed artifacts", "crazyglm", "z-ai/glm-5.2", None, 1),
    "crazyglm_glm52_fairr35_external_verifier": Combo(
        "crazyglm_glm52_fairr35_external_verifier",
        "Crazy GLM + GLM-5.2 fair fresh run r35 external-verifier gated",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr36_feedback_repair": Combo(
        "crazyglm_glm52_fairr36_feedback_repair",
        "Crazy GLM + GLM-5.2 fair fresh run r36 feedback-aware repair",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr37_patch_recovery": Combo(
        "crazyglm_glm52_fairr37_patch_recovery",
        "Crazy GLM + GLM-5.2 fair fresh run r37 patch-synthesis recovery",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr38_repair_finish": Combo(
        "crazyglm_glm52_fairr38_repair_finish",
        "Crazy GLM + GLM-5.2 fair fresh run r38 repair-edit finish",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr39_path_repair": Combo(
        "crazyglm_glm52_fairr39_path_repair",
        "Crazy GLM + GLM-5.2 fair fresh run r39 edit path repair",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr40_followup_repair": Combo(
        "crazyglm_glm52_fairr40_followup_repair",
        "Crazy GLM + GLM-5.2 fair fresh run r40 follow-up repair",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr41_patch_failure_recovery": Combo(
        "crazyglm_glm52_fairr41_patch_failure_recovery",
        "Crazy GLM + GLM-5.2 fair fresh run r41 patch-failure recovery",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr42_repair_autofinish": Combo(
        "crazyglm_glm52_fairr42_repair_autofinish",
        "Crazy GLM + GLM-5.2 fair fresh run r42 repair autofinish",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr43_fast_repair_autofinish": Combo(
        "crazyglm_glm52_fairr43_fast_repair_autofinish",
        "Crazy GLM + GLM-5.2 fair fresh run r43 fast repair autofinish",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr44_package_fallback": Combo(
        "crazyglm_glm52_fairr44_package_fallback",
        "Crazy GLM + GLM-5.2 fair fresh run r44 package fallback",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_VERIFY_COMMAND", "none"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr45_verify_loop": Combo(
        "crazyglm_glm52_fairr45_verify_loop",
        "Crazy GLM + GLM-5.2 fair fresh run r45 verifier feedback loop",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr46_env_adaptive_verify": Combo(
        "crazyglm_glm52_fairr46_env_adaptive_verify",
        "Crazy GLM + GLM-5.2 fair fresh run r46 environment-adaptive verifier loop",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr47_verify_fixed": Combo(
        "crazyglm_glm52_fairr47_verify_fixed",
        "Crazy GLM + GLM-5.2 fair fresh run r47 shell-safe verifier loop",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr48_runtime_bootstrap": Combo(
        "crazyglm_glm52_fairr48_runtime_bootstrap",
        "Crazy GLM + GLM-5.2 fair fresh run r48 shell-safe verifier with scripting runtime bootstrap",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_score_20260714": Combo(
        "crazyglm_glm52_score_20260714",
        "Crazy GLM + GLM-5.2 score measurement 2026-07-14",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_fairr49_latex_gate": Combo(
        "crazyglm_glm52_fairr49_latex_gate",
        "Crazy GLM + GLM-5.2 fair fresh run r49 workspace integrity gate",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_state_gate": Combo(
        "crazyglm_glm52_state_gate",
        "Crazy GLM + GLM-5.2 state-extension path gate",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_latex_excerpt_gate": Combo(
        "crazyglm_glm52_latex_excerpt_gate",
        "Crazy GLM + GLM-5.2 LaTeX source excerpt integrity gate",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_stalled_hint_gate": Combo(
        "crazyglm_glm52_stalled_hint_gate",
        "Crazy GLM + GLM-5.2 stalled inspection integrity hint gate",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_constraint_guard": Combo(
        "crazyglm_glm52_constraint_guard",
        "Crazy GLM + GLM-5.2 destructive rewrite constraint guard",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_constraint_guard2": Combo(
        "crazyglm_glm52_constraint_guard2",
        "Crazy GLM + GLM-5.2 destructive rewrite constraint guard v2",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "crazyglm_glm52_integrity_repair_loop": Combo(
        "crazyglm_glm52_integrity_repair_loop",
        "Crazy GLM + GLM-5.2 integrity repair loop",
        "crazyglm",
        "z-ai/glm-5.2",
        None,
        1,
        (
            ("AA_CRAZY_GLM_BOOTSTRAP_PYTHON", "1"),
            ("AA_CRAZY_GLM_TOOL_TIMEOUT_SECONDS", "600"),
            ("AA_CRAZY_GLM_MAX_STEPS", "96"),
            ("AA_CRAZY_GLM_MAX_TOKENS", "12288"),
            ("AA_CRAZY_GLM_AGENT_MAX_SECONDS", "3300"),
            ("AA_CRAZY_GLM_AGENT_TIMEOUT_SECONDS", "3480"),
        ),
    ),
    "ncode_glm52": Combo(
        "ncode_glm52",
        "n-code + GLM-5.2",
        "ncode",
        "openrouter/z-ai/glm-5.2",
        "max",
        1,
        (
            ("AA_NCODE_MAX_TURNS", "96"),
            ("AA_NCODE_TIMEOUT_SECONDS", "3300"),
        ),
    ),
    "ncode_glm52_fixed": Combo(
        "ncode_glm52_fixed",
        "n-code + GLM-5.2 fixed OpenRouter reasoning output",
        "ncode",
        "openrouter/z-ai/glm-5.2",
        "max",
        1,
        (
            ("AA_NCODE_MAX_TURNS", "96"),
            ("AA_NCODE_TIMEOUT_SECONDS", "3300"),
        ),
    ),
    "ncode_glm52_tts_opt": Combo(
        "ncode_glm52_tts_opt",
        "n-code + GLM-5.2 optimized TTS harness",
        "ncode",
        "openrouter/z-ai/glm-5.2",
        "max",
        1,
        (
            ("AA_NCODE_MAX_TURNS", "128"),
            ("AA_NCODE_TIMEOUT_SECONDS", "3300"),
            ("AA_NCODE_RUNTIME", "agent"),
        ),
    ),
    "gjc_glm52": Combo(
        "gjc_glm52",
        "gajae-code + GLM-5.2",
        "gjc",
        "openrouter/z-ai/glm-5.2",
        None,
        1,
    ),
    "omp_glm52": Combo(
        "omp_glm52",
        "oh-my-pi + GLM-5.2",
        "omp",
        "openrouter/z-ai/glm-5.2",
        None,
        1,
    ),
}

# Existing completed repeat-1 evidence created before repeat-aware orchestration existed.
LEGACY_REPEAT_JOBS: dict[tuple[str, int, str], list[str]] = {
    ("codex54", 1, "terminal"): ["jobs/aa-terminal-balanced48-codex-gpt-5.4-mini-bounded2-codex54_terminal"],
    ("codex54", 1, "deepswe"): ["jobs/aa-deepswe-balanced48-codex-gpt-5.4-mini-bounded2-codex54_deepswe", "jobs/aa-deepswe-balanced48-codex-gpt-5.4-mini-retry-missing"],
    ("codex54", 1, "sweatlas"): ["jobs/aa-sweatlas-balanced48-codex-gpt-5.4-mini-b3-codex54_sweatlas", "jobs/aa-sweatlas-balanced48-codex-gpt-5.4-mini-retry-missing"],
    ("codex55medium", 1, "terminal"): ["jobs/aa-terminal-quick-codex-gpt55medium-chunkA", "jobs/aa-terminal-quick-codex-gpt55medium-chunkB", "jobs/aa-terminal-quick-codex-gpt55medium-torch", "jobs/aa-terminal-quick-codex-gpt-5.5-medium"],
    ("codex55medium", 1, "deepswe"): ["jobs/aa-deepswe-balanced48-codex-gpt55medium-extraA", "jobs/aa-deepswe-balanced48-codex-gpt55medium-extraB-part1", "jobs/aa-deepswe-balanced48-codex-gpt55medium-extraB-part2", "jobs/aa-deepswe-quick-codex-gpt-5.5-medium", "jobs/aa-deepswe-quick-codex-gpt55medium-remA", "jobs/aa-deepswe-quick-codex-gpt55medium-remB"],
    ("codex55medium", 1, "sweatlas"): ["jobs/aa-sweatlas-balanced48-codex-gpt55medium-extraA-foreground", "jobs/aa-sweatlas-balanced48-codex-gpt55medium-extraB-foreground", "jobs/aa-sweatlas-quick-codex-gpt55medium-A", "jobs/aa-sweatlas-quick-codex-gpt55medium-B"],
    ("codex55xhigh", 1, "terminal"): ["jobs/aa-terminal-quick-codex-gpt55xhigh-chunkA", "jobs/aa-terminal-quick-codex-gpt55xhigh-chunkB", "jobs/aa-terminal-quick-codex-gpt55xhigh-chunkC", "jobs/aa-terminal-quick-codex-gpt55xhigh-chunkD"],
    ("codex55xhigh", 1, "deepswe"): ["jobs/aa-deepswe-balanced48-codex-gpt55xhigh-extraA-part1", "jobs/aa-deepswe-balanced48-codex-gpt55xhigh-extraA-part2", "jobs/aa-deepswe-balanced48-codex-gpt55xhigh-extraB-part1", "jobs/aa-deepswe-balanced48-codex-gpt55xhigh-extraB-part2", "jobs/aa-deepswe-quick-codex-gpt55xhigh-A-retry", "jobs/aa-deepswe-quick-codex-gpt55xhigh-B-foreground", "jobs/aa-deepswe-quick-codex-gpt55xhigh-C-foreground", "jobs/aa-deepswe-quick-codex-gpt55xhigh-D-foreground"],
    ("codex55xhigh", 1, "sweatlas"): ["jobs/aa-sweatlas-balanced48-codex-gpt55xhigh-extraA-foreground", "jobs/aa-sweatlas-balanced48-codex-gpt55xhigh-extraB-bounded2", "jobs/aa-sweatlas-quick-codex-gpt55xhigh-A-foreground", "jobs/aa-sweatlas-quick-codex-gpt55xhigh-B-foreground"],
    ("sonnet45", 1, "terminal"): ["jobs/aa-terminal-balanced48-claude-claude-sonnet-4-5-b6-sonnet_terminal_fresh", "jobs/aa-terminal-balanced48-claude-sonnet45-retry-missing"],
    ("sonnet45", 1, "deepswe"): ["jobs/aa-deepswe-balanced48-claude-claude-sonnet-4-5-b5-sonnet_deepswe"],
    ("sonnet45", 1, "sweatlas"): ["jobs/aa-sweatlas-balanced48-claude-claude-sonnet-4-5-b7-sonnet_sweatlas", "jobs/aa-sweatlas-balanced48-claude-sonnet45-retry-missing"],
    ("opus48", 1, "terminal"): ["jobs/aa-terminal-balanced48-claude-claude-opus-4-8-b7-opus_terminal"],
    ("opus48", 1, "deepswe"): ["jobs/aa-deepswe-balanced48-claude-claude-opus-4-8"],
    ("opus48", 1, "sweatlas"): ["jobs/aa-sweatlas-balanced48-claude-claude-opus-4-8"],
}


def job_name(combo: Combo, repeat: int, component: str) -> str:
    return f"aa-{component}-{combo.profile}-r{repeat}-{combo.key}"


def job_dir(combo: Combo, repeat: int, component: str) -> Path:
    return Path("jobs") / job_name(combo, repeat, component)


def legacy_dirs(combo_key: str, repeat: int, component: str) -> list[Path]:
    return [Path(p) for p in LEGACY_REPEAT_JOBS.get((combo_key, repeat, component), []) if job_finished(Path(p))]


def all_job_dirs(combo: Combo, repeat: int, component: str) -> list[Path]:
    dirs = legacy_dirs(combo.key, repeat, component)
    current = job_dir(combo, repeat, component)
    if job_finished(current):
        dirs.append(current)
    retry_glob = f"{job_name(combo, repeat, component)}-retry-*"
    dirs.extend(sorted(p for p in Path("jobs").glob(retry_glob) if job_finished(p)))
    return dirs


def unfinished_job_dirs(combo: Combo, repeat: int, component: str) -> list[Path]:
    names = [job_dir(combo, repeat, component)]
    retry_glob = f"{job_name(combo, repeat, component)}-retry-*"
    names.extend(sorted(Path("jobs").glob(retry_glob)))
    return [p for p in names if p.exists() and not ((p / "result.json").exists() and json.loads((p / "result.json").read_text()).get("finished_at") is not None)]


def taxonomy_path(combo: Combo, repeat: int, component: str) -> Path:
    return RESULTS / f"{combo.profile}_r{repeat}_{combo.key}_{component}_taxonomy.json"


def scorecard_path(combo: Combo, repeat: int) -> Path:
    return RESULTS / f"{combo.profile}_r{repeat}_{combo.key}_scorecard.json"


def repeated_scorecard_path(combo: Combo) -> Path:
    return RESULTS / f"{combo.profile}_3repeat_{combo.key}_scorecard.json"


def aggregate_component(combo: Combo, repeat: int, component: str) -> dict[str, Any] | None:
    dirs = all_job_dirs(combo, repeat, component)
    if not dirs:
        return None
    result = aggregate(dirs)
    result["profile"] = combo.profile
    result["repeat"] = repeat
    result["component"] = component
    result["comboKey"] = combo.key
    result["comboLabel"] = combo.label
    result["sourceJobs"] = [str(d) for d in dirs]
    RESULTS.mkdir(parents=True, exist_ok=True)
    taxonomy_path(combo, repeat, component).write_text(json.dumps(result, indent=2, sort_keys=True))
    return result


def aggregate_repeat(combo: Combo, repeat: int) -> dict[str, Any] | None:
    components: dict[str, dict[str, Any]] = {}
    for component in combo.components:
        component_result = aggregate_component(combo, repeat, component)
        if component_result is not None:
            components[component] = load_component(taxonomy_path(combo, repeat, component))
    if not components:
        return None
    result = combine(components)
    result["profile"] = combo.profile
    result["repeat"] = repeat
    result["comboKey"] = combo.key
    result["comboLabel"] = combo.label
    result["targetTasks"] = sum(len(selected_tasks(combo.profile)[component]) for component in combo.components)
    scorecard_path(combo, repeat).write_text(json.dumps(result, indent=2, sort_keys=True))
    return result


def aggregate_combo(combo: Combo) -> dict[str, Any]:
    repeats: list[dict[str, Any]] = []
    by_component: dict[str, dict[str, Any]] = {}
    for repeat in REPEATS:
        repeat_result = aggregate_repeat(combo, repeat)
        if repeat_result is not None:
            repeats.append(repeat_result)
        for component in combo.components:
            path = taxonomy_path(combo, repeat, component)
            if not path.exists():
                continue
            loaded = load_component(path)
            bucket = by_component.setdefault(component, {"validTasks": 0, "invalidTasks": 0, "successes": 0.0, "statusCounts": {}, "paths": []})
            bucket["validTasks"] += loaded["validTasks"]
            bucket["invalidTasks"] += loaded["invalidTasks"]
            bucket["successes"] += loaded["successes"]
            bucket["paths"].append(str(path))
            for status, count in loaded["statusCounts"].items():
                bucket["statusCounts"][status] = bucket["statusCounts"].get(status, 0) + int(count)
    component_cards: dict[str, dict[str, Any]] = {}
    for name, bucket in by_component.items():
        n = bucket["validTasks"]
        component_cards[name] = {
            "path": bucket["paths"],
            "validTasks": n,
            "invalidTasks": bucket["invalidTasks"],
            "successes": bucket["successes"],
            "score": bucket["successes"] / n if n else None,
            "wilson95": wilson(bucket["successes"], n),
            "statusCounts": dict(sorted(bucket["statusCounts"].items())),
        }
    combined = combine(component_cards)
    combined.update({
        "profile": combo.profile,
        "repeatsRequested": len(REPEATS),
        "repeatsPresent": [r["repeat"] for r in repeats],
        "targetTasksPerRepeat": sum(len(selected_tasks(combo.profile)[component]) for component in combo.components),
        "targetTasks": sum(len(selected_tasks(combo.profile)[component]) for component in combo.components) * len(REPEATS),
        "comboKey": combo.key,
        "comboLabel": combo.label,
        "agentHarness": "claude-code" if combo.agent == "claude" else combo.agent,
        "model": combo.model,
        "codexEffort": combo.codex_effort,
        "officialAAParityClaim": False,
        "repeatScorecards": [str(scorecard_path(combo, r["repeat"])) for r in repeats],
    })
    repeated_scorecard_path(combo).write_text(json.dumps(combined, indent=2, sort_keys=True))
    return combined


def desired_tasks(combo: Combo, component: str) -> set[str]:
    return set(selected_tasks(combo.profile)[component])


def combo_tasks(combo: Combo) -> dict[str, list[str]]:
    selected = selected_tasks(combo.profile)
    return {component: selected[component] for component in combo.components}


def combo_components(combo: Combo, requested_components: list[str] | None = None) -> list[str]:
    allowed = set(combo.components)
    components = requested_components or list(combo.components)
    return [component for component in components if component in allowed]


def missing_valid_tasks(combo: Combo, repeat: int, component: str) -> list[str]:
    result = aggregate_component(combo, repeat, component)
    if result is None:
        return sorted(desired_tasks(combo, component))
    valid = {row["task"] for row in result["rows"] if row.get("validForScore")}
    return sorted(desired_tasks(combo, component) - valid)


def chunked(tasks: list[str], chunk_size: int | None) -> list[list[str]]:
    if chunk_size is None or chunk_size <= 0:
        return [tasks]
    return [tasks[i:i + chunk_size] for i in range(0, len(tasks), chunk_size)]


def filtered_tasks(tasks: list[str], only_tasks: list[str] | None = None, exclude_tasks: list[str] | None = None) -> list[str]:
    result = list(tasks)
    if only_tasks is not None:
        allowed = set(only_tasks)
        result = [task for task in result if task in allowed]
    if exclude_tasks:
        blocked = set(exclude_tasks)
        result = [task for task in result if task not in blocked]
    return result


def _merged_combo_env(base_env: dict[str, str], combo_env: tuple[tuple[str, str], ...]) -> dict[str, str]:
    env = dict(base_env)
    for key, value in combo_env:
        env.setdefault(key, value)
    return env


def _opencode_required_key(model: str) -> str:
    if model == "accounts/fireworks/routers/glm-5p2-fast":
        return "FIREWORKS_API_KEY"
    return "OPENROUTER_API_KEY"


def ensure_opencode_provider_usable(combo: Combo, env: dict[str, str]) -> None:
    if combo.agent not in {"opencode_tts", "opencode_fireworks"}:
        return
    if combo.model != "accounts/fireworks/routers/glm-5p2-fast":
        return
    if os.environ.get("AA_OPENCODE_PROVIDER_PREFLIGHT", "1").strip().lower() in {"0", "false", "no", "off"}:
        return
    cache_key = f"{combo.agent}:{combo.model}"
    if cache_key in _PROVIDER_PREFLIGHT_CACHE:
        return
    key = env.get("FIREWORKS_API_KEY")
    if not key:
        raise RuntimeError("provider preflight failed: FIREWORKS_API_KEY is not available")
    payload = json.dumps({
        "model": combo.model,
        "messages": [{"role": "user", "content": "Return ok."}],
        "max_tokens": 1,
    }).encode()
    request = Request(
        FIREWORKS_CHAT_COMPLETIONS_URL,
        data=payload,
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            if 200 <= response.status < 300:
                _PROVIDER_PREFLIGHT_CACHE.add(cache_key)
                return
            raise RuntimeError(f"provider preflight failed: Fireworks returned HTTP {response.status}")
    except HTTPError as error:
        raise RuntimeError(f"provider preflight failed: Fireworks returned HTTP {error.code}") from error
    except URLError as error:
        raise RuntimeError(f"provider preflight failed: Fireworks request failed: {error.reason}") from error


def _ensure_opencode_process_env(combo: Combo) -> None:
    if combo.agent not in {"opencode_tts", "opencode_fireworks"}:
        return
    key = _opencode_required_key(combo.model)
    if os.environ.get(key):
        return
    value = load_env_values().get(key)
    if value:
        os.environ[key] = value



def run_component(combo: Combo, repeat: int, component: str, only_tasks: list[str] | None = None, retry: bool = False) -> int:
    tasks = only_tasks if only_tasks is not None else sorted(desired_tasks(combo, component))
    if not tasks:
        return 0
    base = job_name(combo, repeat, component)
    name = base if not retry else f"{base}-retry-{time.time_ns()}-{os.getpid()}"
    target_job_dir = Path("jobs") / name
    if target_job_dir.exists() and not (target_job_dir / "result.json").exists():
        print(json.dumps({"event": "skip-existing-incomplete-job", "jobName": name, "path": str(target_job_dir)}), flush=True)
        return 0
    _ensure_opencode_process_env(combo)
    cmd = build_command(component, tasks, combo.agent, combo.model, combo.profile, combo.concurrency, combo.codex_effort)
    if component == "terminal":
        default_multiplier = "3.0" if combo.agent == "crazyglm" else "1.0"
        cmd += [
            "--agent-timeout-multiplier",
            os.environ.get("AA_TERMINAL_AGENT_TIMEOUT_MULTIPLIER", default_multiplier),
        ]
    elif component == "deepswe" and os.environ.get("AA_DEEPSWE_AGENT_TIMEOUT_MULTIPLIER"):
        cmd += ["--agent-timeout-multiplier", os.environ["AA_DEEPSWE_AGENT_TIMEOUT_MULTIPLIER"]]
    elif component == "sweatlas" and os.environ.get("AA_SWEATLAS_AGENT_TIMEOUT_MULTIPLIER"):
        cmd += ["--agent-timeout-multiplier", os.environ["AA_SWEATLAS_AGENT_TIMEOUT_MULTIPLIER"]]
    if "--job-name" in cmd:
        idx = cmd.index("--job-name") + 1
        cmd[idx] = name
    env = _merged_combo_env(os.environ.copy(), combo.env)
    env["PYTHONPATH"] = str(Path.cwd())
    env["AA_BENCH_COMPONENT"] = component
    env["AA_BENCH_TASKS"] = ",".join(tasks)
    if len(tasks) == 1:
        env["AA_BENCH_TASK"] = tasks[0]
    try:
        ensure_opencode_provider_usable(combo, env)
    except RuntimeError as error:
        print(
            json.dumps({
                "event": "provider-preflight-failed",
                "combo": combo.key,
                "component": component,
                "reason": str(error),
            }),
            flush=True,
        )
        return 2
    if combo.agent == "ncode":
        env["AA_NCODE_COMPONENT"] = component
        if len(tasks) == 1:
            env["AA_NCODE_TASK"] = tasks[0]
    proxy = HostProviderProxy() if combo.agent in {"crazyglm", "ncode"} else None
    if proxy:
        cleanup_docker_benchmark_resources()
    if proxy:
        proxy.start(openrouter_key())
        provider_base_url = proxy.pier_base_url if component == "deepswe" else proxy.container_base_url
        env_key = "AA_CRAZY_GLM_PROVIDER_BASE_URL" if combo.agent == "crazyglm" else "AA_NCODE_PROVIDER_BASE_URL"
        env[env_key] = provider_base_url
        port = proxy_port_from_base_url(provider_base_url)
        if port is not None:
            if combo.agent == "crazyglm":
                env["AA_CRAZY_GLM_PROVIDER_PROXY_PORT"] = port
            else:
                env["AA_NCODE_PROVIDER_PROXY_PORT"] = port
    LOGS.mkdir(parents=True, exist_ok=True)
    if combo.agent == "ncode" and "OPENROUTER_API_KEY" not in env:
        env["OPENROUTER_API_KEY"] = openrouter_key()
    log_path = LOGS / f"{name}.log"
    print(json.dumps({"event": "run", "combo": combo.key, "repeat": repeat, "component": component, "tasks": tasks, "jobName": name, "log": str(log_path)}), flush=True)
    try:
        with log_path.open("w") as log:
            log.write("$ " + redacted_command(cmd) + "\n")
            log.flush()
            completed = subprocess.run(cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
            if not job_finished(target_job_dir):
                resume_cmd = ["harbor", "job", "resume", "--job-path", str(target_job_dir)]
                log.write("$ " + redacted_command(resume_cmd) + "\n")
                log.flush()
                completed = subprocess.run(resume_cmd, env=env, stdout=log, stderr=subprocess.STDOUT)
        return completed.returncode
    finally:
        if proxy:
            proxy.stop()


def run_missing(
    combo: Combo,
    repeats: list[int],
    components: list[str],
    max_passes: int,
    only_tasks: list[str] | None = None,
    exclude_tasks: list[str] | None = None,
    chunk_size: int | None = None,
    ignore_unfinished: bool = False,
) -> int:
    for repeat in repeats:
        for component in components:
            current = job_dir(combo, repeat, component)
            active = [] if ignore_unfinished else unfinished_job_dirs(combo, repeat, component)
            if active:
                print(json.dumps({"event": "skip-active-unfinished-job", "combo": combo.key, "repeat": repeat, "component": component, "paths": [str(path) for path in active]}), flush=True)
                continue
            if repeat != 1 and not (current / "result.json").exists():
                initial_missing = filtered_tasks(missing_valid_tasks(combo, repeat, component), only_tasks, exclude_tasks)
                for tasks in chunked(initial_missing, chunk_size):
                    rc = run_component(combo, repeat, component, only_tasks=tasks, retry=chunk_size is not None)
                    if rc != 0:
                        return rc
            for _ in range(max_passes):
                missing = filtered_tasks(missing_valid_tasks(combo, repeat, component), only_tasks, exclude_tasks)
                if not missing:
                    break
                for tasks in chunked(missing, chunk_size):
                    rc = run_component(combo, repeat, component, only_tasks=tasks, retry=True)
                    if rc != 0:
                        return rc
    aggregate_combo(combo)
    return 0


def status(combos: list[Combo]) -> dict[str, Any]:
    rows = []
    for combo in combos:
        aggregate_combo(combo)
        for repeat in REPEATS:
            for component in combo.components:
                result = aggregate_component(combo, repeat, component)
                missing = missing_valid_tasks(combo, repeat, component)
                rows.append({
                    "comboKey": combo.key,
                    "repeat": repeat,
                    "component": component,
                    "validTasks": 0 if result is None else result["validTasks"],
                    "invalidTasks": 0 if result is None else result["invalidTasks"],
                    "missingValidTasks": missing,
                    "complete": not missing,
                })
    profiles = sorted({combo.profile for combo in combos})
    summary = {
        "profile": profiles[0] if len(profiles) == 1 else profiles,
        "targetRepeats": list(REPEATS),
        "rows": rows,
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    status_name = profiles[0] if len(profiles) == 1 else PROFILE
    (RESULTS / f"{status_name}_3repeat_status.json").write_text(json.dumps(summary, indent=2, sort_keys=True))
    return summary


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run and aggregate repeat-aware local AA-replica benchmark jobs")
    parser.add_argument("action", choices=["status", "aggregate", "run-missing", "plan"])
    parser.add_argument("--combo", action="append", choices=sorted(COMBOS), help="combo key; repeatable; defaults to all")
    parser.add_argument("--profile", choices=sorted(PROFILES), help="override the benchmark task profile for selected combos")
    parser.add_argument("--repeat", action="append", type=int, choices=REPEATS, help="repeat id; repeatable; defaults to all")
    parser.add_argument("--component", action="append", choices=COMPONENTS, help="component; repeatable; defaults to all")
    parser.add_argument("--max-passes", type=int, default=2, help="retry passes for operational invalid/missing tasks")
    parser.add_argument("--only-task", action="append", help="restrict run-missing retries to a specific task name; repeatable")
    parser.add_argument("--exclude-task", action="append", help="exclude a specific task name from run-missing retries; repeatable")
    parser.add_argument("--chunk-size", type=int, help="split run-missing task batches into chunks of this size")
    parser.add_argument("--ignore-unfinished", action="store_true", help="ignore stale unfinished job directories when launching retries")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    combos = [COMBOS[k] for k in (args.combo or sorted(COMBOS))]
    if args.profile:
        combos = [replace(combo, profile=args.profile) for combo in combos]
    repeats = args.repeat or list(REPEATS)
    components = combo_components(combos[0], args.component) if len(combos) == 1 else (args.component or list(COMPONENTS))
    if args.action == "plan":
        print(json.dumps({"combos": [c.__dict__ for c in combos], "repeats": repeats, "components": components, "tasks": {c.key: combo_tasks(c) for c in combos}}, indent=2, sort_keys=True))
        return 0
    if args.action == "status":
        print(json.dumps(status(combos), indent=2, sort_keys=True))
        return 0
    if args.action == "aggregate":
        print(json.dumps({combo.key: aggregate_combo(combo) for combo in combos}, indent=2, sort_keys=True))
        return 0
    if args.action == "run-missing":
        for combo in combos:
            rc = run_missing(combo, repeats, combo_components(combo, components), args.max_passes, args.only_task, args.exclude_task, args.chunk_size, args.ignore_unfinished)
            if rc != 0:
                return rc
        print(json.dumps(status(combos), indent=2, sort_keys=True))
        return 0
    raise AssertionError(args.action)


if __name__ == "__main__":
    raise SystemExit(main())
