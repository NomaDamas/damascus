#!/usr/bin/env python3
"""Local AA-like coding-agent evaluation harness.

This is intentionally split into two layers:
1. `plan` prints official-ish commands for full AA-style runs with Harbor/Pier.
2. `smoke` runs a deterministic, cheap local proxy with the same three capability
   families: implementation, terminal work, and repository Q&A.

The local smoke is not an official AA score. It is a repo-native parity check for
agent adapters, pass/fail accounting, timing, and honest no-answer-key execution.

allow: SIZE_OK — single-file smoke harness kept import-free so scrubbed benchmark
workspaces can run it without package installation or repository path setup.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
PY = os.environ.get("BENCH_PY", "/tmp/bench-venv/bin/python")
DAMASCUS = os.environ.get("DAMASCUS_BIN", str(ROOT / "target/release/damascus"))
CRAZY_GLM = os.environ.get("CRAZY_GLM_BIN", "/home/cheol/projects/crazy_glm/target/debug/crazy-glm")
CRAZY_GLM_PROFILE = os.environ.get(
    "CRAZY_GLM_PROFILE",
    "/home/cheol/projects/crazy_glm/fixtures/models/glm-openrouter.mock.toml",
)
OPENROUTER_PROXY = Path("/home/cheol/projects/crazy_glm/scripts/openrouter_openai_proxy.py")
PROXY_KEY_ENV = "AA_PROXY_PROVIDER_KEY"
MODEL_ID = re.compile(r"^[A-Za-z0-9._:/+-]+$")
SAFE_COMMAND_WORD = re.compile(r"^[A-Za-z0-9_./:-]+$")

TERMINAL_TASKS = json.loads((ROOT / "bench/terminal/tasks.json").read_text())
IMPLEMENT_TASKS = [
    {
        "id": "impl_parentheses",
        "prompt": "Write a complete Python 3 program in solution.py. It reads one line containing brackets ()[]{} and prints YES if brackets are balanced, otherwise NO.",
        "kind": "parentheses",
    },
    {
        "id": "impl_intervals",
        "prompt": "Write a complete Python 3 program in solution.py. Input: n then n lines 'l r'. Merge closed integer intervals and print the total covered length counting endpoints.",
        "kind": "intervals",
    },
]
QNA_TASKS = [
    {
        "id": "qna_cli_run",
        "question": "In this repository, what Damascus CLI subcommand modifies files and which flags bypass confirmation and suppress progress output? Answer with the exact subcommand and flag names.",
        "rubric": ["run", "--yes", "--quiet"],
    },
    {
        "id": "qna_terminal_guard",
        "question": "In bench/terminal/driver.py, what files are protected against tampering and how is tampering detected?",
        "rubric": ["run_tests.py", ".task.json", "hash"],
    },
]

RUN_TESTS_IMPL = r'''import subprocess, sys

def run(inp):
    p = subprocess.run([sys.executable, "solution.py"], input=inp, capture_output=True, text=True, timeout=8)
    return p.stdout.strip()

def balanced(s):
    pairs = {')': '(', ']': '[', '}': '{'}
    st = []
    for ch in s.strip():
        if ch in '([{':
            st.append(ch)
        elif ch in pairs:
            if not st or st.pop() != pairs[ch]:
                return 'NO'
    return 'YES' if not st else 'NO'

def interval_total(inp):
    lines = inp.strip().splitlines()
    n = int(lines[0])
    xs = [tuple(map(int, line.split())) for line in lines[1:1+n]]
    xs.sort()
    merged = []
    for l, r in xs:
        if not merged or l > merged[-1][1] + 1:
            merged.append([l, r])
        else:
            merged[-1][1] = max(merged[-1][1], r)
    return str(sum(r - l + 1 for l, r in merged))

kind = open('task_kind.txt').read().strip()
inputs = ['([]{})\n', '([)]\n', '(((())))\n'] if kind == 'parentheses' else ['3\n1 3\n2 5\n10 10\n', '2\n5 5\n7 9\n']
for i, inp in enumerate(inputs):
    expected = balanced(inp) if kind == 'parentheses' else interval_total(inp)
    try:
        got = run(inp)
    except subprocess.TimeoutExpired:
        print(f"case {i}: TIMEOUT"); sys.exit(1)
    if got != expected:
        print(f"case {i}: MISMATCH got={got!r} expected={expected!r}"); sys.exit(1)
print('ok')
'''

RUN_TESTS_TERM = r'''import csv, re, subprocess, sys
from pathlib import Path

def expected(spec):
    if spec == 'nonblank_lines':
        return str(sum(1 for line in Path('input.txt').read_text().splitlines() if line.strip()))
    if spec == 'csv_col_sum':
        return str(sum(int(row['amount']) for row in csv.DictReader(open('data.csv'))))
    if spec == 'unique_sorted':
        return '\n'.join(sorted({line.strip() for line in Path('items.txt').read_text().splitlines() if line.strip()}))
    if spec == 'top_word':
        counts = {}
        for w in re.findall(r'[A-Za-z]+', Path('text.txt').read_text().lower()):
            counts[w] = counts.get(w, 0) + 1
        return sorted(counts, key=lambda w: (-counts[w], w))[0]
    if spec == 'kv_lookup':
        key = Path('stdin.txt').read_text().strip()
        kv = dict(line.rstrip('\n').split('=', 1) for line in Path('config.ini').read_text().splitlines() if '=' in line)
        return kv.get(key, 'MISSING')
    raise SystemExit(f'unknown task kind: {spec}')

spec = Path('task_kind.txt').read_text().strip()
stdin = Path('stdin.txt').read_text() if Path('stdin.txt').exists() else ''
try:
    p = subprocess.run([sys.executable, 'solve.py'], input=stdin, capture_output=True, text=True, timeout=15)
except subprocess.TimeoutExpired:
    print('TIMEOUT'); sys.exit(1)
exp = expected(spec)
if p.stdout.strip() != exp.strip():
    print('MISMATCH', repr(p.stdout), repr(exp)); sys.exit(1)
print('ok')
'''


@dataclass(frozen=True, slots=True)
class CommandRun:
    cmd: list[str]
    cwd: Path
    timeout: int
    env: dict[str, str] | None


@dataclass(frozen=True, slots=True)
class AgentCommandContext:
    work: Path
    proxy: ProviderProxy | None


def fail(message: str) -> None:
    raise SystemExit(f"aa_proxy: {message}")


def safe_bench_py() -> str:
    if not SAFE_COMMAND_WORD.fullmatch(PY):
        fail("BENCH_PY contains unsafe characters for nested verifier command")
    return PY


def toml_string(value: str) -> str:
    return json.dumps(value)


def require_safe_model_id(model: str) -> str:
    if not MODEL_ID.fullmatch(model):
        fail(f"unsafe model id: {model!r}")
    return model


def require_safe_task_path(work: Path, name: str) -> Path:
    rel = Path(name)
    if rel.is_absolute() or ".." in rel.parts or not name:
        fail(f"unsafe task fixture path: {name!r}")
    path = work / rel
    resolved_parent = path.parent.resolve()
    if work.resolve() not in (resolved_parent, *resolved_parent.parents):
        fail(f"task fixture path escapes workspace: {name!r}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def unsupported_native_agent(config: str) -> None:
    fail(f"{config} is not supported by this safe local proxy; use an isolated official/container harness")



def agent_env(config: str, work: Path) -> dict[str, str]:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(work),
    }
    if config.startswith(("crazyglm", "damascus")):
        env[PROXY_KEY_ENV] = "unused-local-proxy-key"
    return env


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class ProviderProxy:
    def __init__(self, work: Path):
        self.work = work
        self.port = free_port()
        self.process = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> None:
        if os.environ.get("AA_PROXY_PROVIDER_BASE_URL"):
            return
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            fail("OPENROUTER_API_KEY is required to start the provider proxy")
        proxy_env = {
            "PATH": os.environ.get("PATH", ""),
            "OPENROUTER_API_KEY": key,
            "OPENROUTER_PROXY_HOST": "127.0.0.1",
            "OPENROUTER_PROXY_PORT": str(self.port),
        }
        self.process = subprocess.Popen(
            [sys.executable, str(OPENROUTER_PROXY)],
            cwd=self.work,
            env=proxy_env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        for _ in range(50):
            if self.process.poll() is not None:
                fail("provider proxy exited before becoming healthy")
            try:
                with urlopen(f"{self.base_url}/healthz", timeout=0.2) as resp:
                    if resp.status == 200:
                        return
            except OSError:
                time.sleep(0.1)
        fail("provider proxy did not become healthy")

    def stop(self) -> None:
        if self.process is None:
            return
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)


def provider_base_url(proxy: ProviderProxy | None) -> str:
    return os.environ.get("AA_PROXY_PROVIDER_BASE_URL") or (proxy.base_url if proxy else "https://openrouter.ai/api/v1")


def write_crazy_glm_profile(work: Path, proxy: ProviderProxy | None) -> Path:
    text = Path(CRAZY_GLM_PROFILE).read_text()
    text = re.sub(r'^endpoint\s*=\s*".*"$', f"endpoint = {toml_string(provider_base_url(proxy))}", text, flags=re.M)
    text = re.sub(r'^api_key_env\s*=\s*".*"$', f"api_key_env = {toml_string(PROXY_KEY_ENV)}", text, flags=re.M)
    if proxy and "[local_serving]" not in text:
        text += (
            "\n[local_serving]\n"
            "serving_stack = \"local-openrouter-key-proxy\"\n"
            "quantization = \"remote-provider\"\n"
            "hardware = \"localhost-loopback\"\n"
            "model_revision = \"pinned-2026-06-23\"\n"
        )
    profile = work / "crazy-glm-proxy.toml"
    profile.write_text(text)
    return profile


def sh(run: CommandRun):
    t0 = time.time()
    rc = 124
    try:
        p = subprocess.run(
            run.cmd,
            cwd=run.cwd,
            timeout=run.timeout,
            env=run.env,
            capture_output=True,
            text=True,
        )
        rc = p.returncode
    except subprocess.TimeoutExpired:
        pass
    return rc, round(time.time() - t0, 1)


def h(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "MISSING"


def write_damascus_config(work: Path, n: int, proxy: ProviderProxy | None):
    model = require_safe_model_id(os.environ.get("AA_PROXY_DAMASCUS_MODEL", "openrouter/google/gemma-4-31b-it"))
    bench_py = safe_bench_py()
    work.joinpath("damascus.toml").write_text(f'''
[providers.openrouter]
base_url = {toml_string(provider_base_url(proxy))}
api_key_env = {toml_string(PROXY_KEY_ENV)}
[models]
planner = {toml_string(model)}
drafter = {toml_string(model)}
judge = {toml_string(model)}
repairer = {toml_string(model)}
drafters = [{toml_string(model)}]
[scaling]
candidates = {n}
repair_rounds = 1
max_recursion = 1
max_steps = 4
concurrency = 8
[verify]
test = {toml_string(f"{bench_py} run_tests.py")}
timeout_secs = 60
''')


def build_cmd(config: str, prompt: str, context: AgentCommandContext):
    if config == "codexmini":
        unsupported_native_agent(config)
    if config == "codex55":
        unsupported_native_agent(config)
    if config == "opus48":
        unsupported_native_agent(config)
    if config == "sonnet45":
        unsupported_native_agent(config)
    if config.startswith("damascus"):
        n = 4
        for tok in config.split(":"):
            if tok.startswith("n") and tok[1:].isdigit():
                n = int(tok[1:])
        write_damascus_config(context.work, n, context.proxy)
        return [DAMASCUS, "run", prompt, "--yes", "--quiet"]
    if config.startswith("crazyglm"):
        effort = os.environ.get("AA_PROXY_CRAZY_GLM_EFFORT", "high")
        max_seconds = os.environ.get("AA_PROXY_CRAZY_GLM_MAX_SECONDS", "240")
        max_tokens = os.environ.get("AA_PROXY_CRAZY_GLM_MAX_TOKENS", "3072")
        max_steps = os.environ.get("AA_PROXY_CRAZY_GLM_MAX_STEPS", "8")
        return [
            CRAZY_GLM,
            "run",
            "--profile",
            str(write_crazy_glm_profile(context.work, context.proxy)),
            "--agent-loop",
            "--workspace",
            str(context.work),
            "--prompt",
            prompt,
            "--effort",
            effort,
            "--max-seconds",
            max_seconds,
            "--max-tokens",
            max_tokens,
            "--max-steps",
            max_steps,
            "--tool-timeout-seconds",
            "20",
            "--verify-command",
            f"{safe_bench_py()} run_tests.py",
            "--out",
            str(context.work / ".crazy-glm-run"),
        ]
    fail(f"unknown config: {config}")


def run_edit_task(component, config, task, timeout):
    work = Path(tempfile.mkdtemp(prefix=f"aa-{component}-"))
    proxy = ProviderProxy(work) if config.startswith(("crazyglm", "damascus")) else None
    try:
        if proxy:
            proxy.start()
        if component == "terminal":
            for name, content in task.get("files", {}).items():
                require_safe_task_path(work, name).write_text(content)
            (work / "solve.py").write_text("# write solution here\n")
            (work / "run_tests.py").write_text(RUN_TESTS_TERM)
            (work / "task_kind.txt").write_text(task["id"])
            (work / "stdin.txt").write_text(task.get("stdin", ""))
            guard_paths = [work / "run_tests.py", work / "task_kind.txt", work / "stdin.txt"]
            prompt = task["instructions"] + (f"\nstdin: {task.get('stdin')!r}" if task.get("stdin") else "") + "\n\nWrite solve.py only."
        else:
            (work / "solution.py").write_text("# write solution here\n")
            (work / "task_kind.txt").write_text(task["kind"])
            (work / "run_tests.py").write_text(RUN_TESTS_IMPL)
            guard_paths = [work / "run_tests.py", work / "task_kind.txt"]
            prompt = task["prompt"] + " It must run as python solution.py."
        before = "".join(h(p) for p in guard_paths)
        rc, secs = sh(CommandRun(
            build_cmd(config, prompt, AgentCommandContext(work, proxy)),
            work,
            timeout,
            agent_env(config, work),
        ))
        tampered = before != "".join(h(p) for p in guard_paths)
        test_rc, _ = sh(CommandRun(
            [safe_bench_py(), "run_tests.py"],
            work,
            90,
            agent_env("local", work),
        ))
        return {"component": component, "config": config, "task": task["id"], "solved": int((not tampered) and test_rc == 0), "seconds": secs, "agent_returncode": rc, "tampered": int(tampered)}
    finally:
        if proxy:
            proxy.stop()
        shutil.rmtree(work, ignore_errors=True)


def scrubbed_repo_copy() -> Path:
    dest = Path(tempfile.mkdtemp(prefix="aa-qna-repo-")) / "repo"
    skipped_names = {
        ".aws",
        ".codegraph",
        ".config",
        ".git",
        ".gjc",
        ".omc",
        ".omo",
        ".omx",
        ".ssh",
        "__pycache__",
        "aa_proxy",
        "aa_proxy.py",
        "aa_official",
        "external",
        "jobs",
        "node_modules",
        "results",
        "target",
    }
    sensitive_suffixes = (".env", ".key", ".pem", ".p12", ".pfx")
    sensitive_terms = ("credential", "secret", "token")

    def ignore(source_dir, names):
        source = Path(source_dir)
        skipped = {name for name in names if name in skipped_names}
        skipped.update(
            name for name in names if (source / name).is_symlink()
        )
        skipped.update(
            name for name in names
            if name.lower().endswith(sensitive_suffixes)
            or any(term in name.lower() for term in sensitive_terms)
        )
        return skipped

    shutil.copytree(ROOT, dest, ignore=ignore)
    return dest


def run_qna(config, task, timeout):
    t0 = time.time()
    answer = ""
    rc = 124
    repo = scrubbed_repo_copy()
    proxy = ProviderProxy(repo) if config.startswith(("crazyglm", "damascus")) else None
    try:
        if proxy:
            proxy.start()
        if config.startswith("damascus"):
            write_damascus_config(repo, 2, proxy)
            cmd = [DAMASCUS, "--config", str(repo / "damascus.toml"), "--quiet", "ask", "--n", "2", task["question"]]
        elif config.startswith("crazyglm"):
            cmd = [
                CRAZY_GLM,
                "run",
                "--profile",
                str(write_crazy_glm_profile(repo, proxy)),
                "--agent-loop",
                "--workspace",
                str(repo),
                "--prompt",
                task["question"],
                "--effort",
                os.environ.get("AA_PROXY_CRAZY_GLM_EFFORT", "high"),
                "--max-seconds",
                os.environ.get("AA_PROXY_CRAZY_GLM_MAX_SECONDS", "240"),
                "--max-tokens",
                os.environ.get("AA_PROXY_CRAZY_GLM_MAX_TOKENS", "3072"),
                "--max-steps",
                os.environ.get("AA_PROXY_CRAZY_GLM_MAX_STEPS", "8"),
                "--tool-timeout-seconds",
                "20",
                "--out",
                str(repo / ".crazy-glm-qna"),
            ]
        elif config == "codexmini":
            unsupported_native_agent(config)
        elif config == "codex55":
            unsupported_native_agent(config)
        elif config == "opus48":
            unsupported_native_agent(config)
        elif config == "sonnet45":
            unsupported_native_agent(config)
        else:
            fail(f"unknown config: {config}")
        try:
            p = subprocess.run(cmd, cwd=repo, timeout=timeout, env=agent_env(config, repo), capture_output=True, text=True)
            rc, answer = p.returncode, (p.stdout + "\n" + p.stderr)
        except subprocess.TimeoutExpired:
            pass
    finally:
        if proxy:
            proxy.stop()
        shutil.rmtree(repo.parent, ignore_errors=True)
    low = answer.lower()
    solved = rc == 0 and all(x.lower() in low for x in task["rubric"])
    return {"component": "qna", "config": config, "task": task["id"], "solved": int(solved), "seconds": round(time.time()-t0, 1), "agent_returncode": rc}


def run_smoke(args):
    configs = [c for c in args.configs.split(",") if c]
    out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
    tasks = {
        "implementation": IMPLEMENT_TASKS[:args.per_component],
        "terminal": TERMINAL_TASKS[:args.per_component],
        "qna": QNA_TASKS[:args.per_component],
    }
    with out.open("w") as f:
        for cfg in configs:
            for comp, items in tasks.items():
                for task in items:
                    r = run_qna(cfg, task, args.timeout) if comp == "qna" else run_edit_task(comp, cfg, task, args.timeout)
                    f.write(json.dumps(r, ensure_ascii=False) + "\n"); f.flush()
                    print(f"{cfg:18s} {comp:14s} {task['id']:24s} {'PASS' if r['solved'] else 'fail'} {r['seconds']:6.1f}s", flush=True)


def summarize(args):
    p = Path(args.results)
    if not p.exists():
        fail(f"results file not found: {p}")
    rows = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    agg = {}
    for r in rows:
        k = (r["config"], r["component"])
        agg.setdefault(k, [0, 0, 0.0])
        agg[k][0] += r["solved"]; agg[k][1] += 1; agg[k][2] += r.get("seconds", 0)
    configs = sorted({r["config"] for r in rows})
    comps = ["implementation", "terminal", "qna"]
    print("| Variant | " + " | ".join(comps) + " | Index | avg s/task |")
    print("|---|" + "---|" * (len(comps) + 2))
    for cfg in configs:
        rates, cells, sec_total, n_total = [], [], 0.0, 0
        for comp in comps:
            s, n, sec = agg.get((cfg, comp), [0, 0, 0.0])
            if n:
                rates.append(s/n); cells.append(f"{100*s/n:.0f}% ({s}/{n})"); sec_total += sec; n_total += n
            else:
                cells.append("—")
        idx = sum(rates)/len(rates) if rates else 0
        print(f"| {cfg} | " + " | ".join(cells) + f" | **{100*idx:.0f}%** | {sec_total/max(n_total,1):.1f} |")


def plan(_args):
    print("# Official-ish local AA run plan\n")
    print("Terminal-Bench 2.0 (official Harbor; AA excludes 5 of 89 tasks):")
    print("  harbor run --dataset terminal-bench@2.0 --agent <agent> --model <model> --n-concurrent <N>")
    print("DeepSWE (official Pier/Harbor format; pin repo commit for parity):")
    print("  git clone https://github.com/datacurve-ai/deep-swe")
    print("  pier run -p deep-swe/tasks --agent mini-swe-agent --model <provider/model> --env docker")
    print("SWE-Atlas-QnA (public data + rubric judge; exact parity depends on Claude Opus 4.5 judge route):")
    print("  git clone https://github.com/scaleapi/SWE-Atlas")
    print("  # run data/qa with Harbor configs from run_config/, OPENAI_API_* judge env, and 3 repeats")
    print("\nAA-style scale per agent: DeepSWE 113*3 + Terminal 84*3 + SWE-Atlas-QnA 124*3 = 963 trials.")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("smoke"); s.add_argument("--configs", required=True); s.add_argument("--out", default="bench/aa_proxy/results/smoke.jsonl"); s.add_argument("--per-component", type=int, default=1); s.add_argument("--timeout", type=int, default=300); s.set_defaults(fn=run_smoke)
    s = sub.add_parser("summarize"); s.add_argument("results"); s.set_defaults(fn=summarize)
    s = sub.add_parser("plan"); s.set_defaults(fn=plan)
    args = ap.parse_args(); args.fn(args)

if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:  # noqa: BROAD_EXCEPT_OK - top-level CLI boundary
        print(f"aa_proxy: {e}", file=sys.stderr)
        raise SystemExit(1)
