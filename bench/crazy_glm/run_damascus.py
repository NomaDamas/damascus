#!/usr/bin/env python3
"""Run Damascus+Gemma on crazy_glm's codex-local-hard-v6 pilot benchmark.

The upstream benchmark is a JSON-answer coding-agent calibration set. Damascus is
an edit/verify harness, so this adapter turns each upstream stage into a tiny
repo: Damascus edits answer.json, and score.py verifies the stage fields. The
same upstream prompts and exact scorecard expectations are used.

METHODOLOGY (honesty): the only valid mode is --blind. It NEVER reads score.py
while solving (self-consistency over candidates; computational fields solved by
code-execution). score.py is the held-out grader, used once for the final score.
The score.py-gated modes (fieldwise/staged via `damascus run` with test=score.py)
peek at the answer key and OVERFIT this specific benchmark; their numbers are an
oracle-inflated upper bound, NOT a general capability claim — do not cite them.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import time
import urllib.request
import re
import concurrent.futures
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CRAZY = Path(os.environ.get("CRAZY_GLM_DIR", "/home/cheol/projects/crazy_glm"))
BENCH = CRAZY / "benchmarks" / "codex-local-hard-v6"
DAMASCUS = os.environ.get("DAMASCUS_BIN", str(ROOT / "target" / "release" / "damascus"))
MODEL = os.environ.get("DAMASCUS_CRAZY_MODEL", "openrouter/google/gemma-4-31b-it")

STAGES = ["base", "calibration", "adversarial", "saturation", "edge"]
STAGE_FIELDS = {
    "base": ["slug_outputs", "rust_sum_body", "retry_attempts", "topo_order", "merged_config", "window_sums", "semver_order", "redacted_log", "cache_decisions", "json_patch_result"],
    "calibration": ["sha256_hex", "base64url", "stable_sort_ids", "json_pointer_values", "utf8_prefix_7_bytes", "interval_union", "sql_three_valued_results", "leaky_bucket_admissions", "json_patch_error", "canonical_query"],
    "adversarial": ["csv_fields", "path_normalized", "glob_matches", "shortest_path_len", "critical_path_duration", "lww_value", "roman_numerals", "running_medians", "cidr_contains", "dependency_batches"],
    "saturation": ["python_slices", "js_event_loop_order", "cron_next_times", "protobuf_varint", "html_escaped", "url_resolved", "c3_mro", "regex_captures", "scc_groups", "http_cache_fresh"],
    "edge": [f"edge_case_{i:02}" for i in range(1, 21)],
}

DEFAULT_ANSWER = {
    "slug_outputs": [], "rust_sum_body": "", "retry_attempts": [], "topo_order": [], "merged_config": {},
    "window_sums": [], "semver_order": [], "redacted_log": "", "cache_decisions": [], "json_patch_result": [],
    "sha256_hex": "", "base64url": "", "stable_sort_ids": [], "json_pointer_values": [], "utf8_prefix_7_bytes": "",
    "interval_union": [], "sql_three_valued_results": [], "leaky_bucket_admissions": [], "json_patch_error": "", "canonical_query": "",
    "csv_fields": [], "path_normalized": "", "glob_matches": [], "shortest_path_len": 0, "critical_path_duration": 0,
    "lww_value": "", "roman_numerals": [], "running_medians": [], "cidr_contains": [], "dependency_batches": [],
    "python_slices": [], "js_event_loop_order": [], "cron_next_times": [], "protobuf_varint": 0, "html_escaped": "",
    "url_resolved": "", "c3_mro": [], "regex_captures": [], "scc_groups": [], "http_cache_fresh": [], "edge_case_answers": [],
}

SCORE_PY = r'''
import json, sys
from pathlib import Path

ans = json.loads(Path("answer.json").read_text())

def norm(s): return "" if s is None else str(s)
def has_error(s):
    s = norm(s).lower()
    return s == "error" or "invalid" in s or "out of bounds" in s or "missing" in s

def medians(v):
    try: return [float(x) for x in v] == [5.0, 10.0, 5.0, 4.0]
    except Exception: return False

expected_edge = [
    "orders.total_minor_cents",
    "DROP TABLE audit_log;",
    "left join keeps unmatched left rows; the where predicate removes them",
    "borrow conflict: cannot mutably push while an immutable reference to v[0] is alive",
    "NFC: é; NFD: é",
    "18446744073709551616",
    "read committed can see non-repeatable reads; repeatable read cannot",
    "docker COPY obeys .dockerignore; bind mount ignores image contents at that path",
    "SIGTERM first, SIGKILL after grace period",
    "use-after-free, double-free, and data race are undefined behavior",
    "idempotent: PUT; safe: GET",
    "exactly-once is not guaranteed; use idempotency keys and deduplication",
    "negative zero, NaN, and Infinity are not valid JSON numbers",
    "mtime changes do not prove content changed; use content hash",
    "backpressure: await the write/drain signal before producing more",
    "UTF-16 code units: 4; Unicode scalar values: 3",
    "least privilege: pass a scoped token only to the child process that needs it",
    "A cyclic dependency has no topological order",
    "wall-clock time can move backward; monotonic time is for durations",
    "exit code 137 usually means SIGKILL",
]

checks = {
 "slug_outputs": ans.get("slug_outputs") == ["hello-glm", "untitled", "a-b-test"],
 "rust_sum_body": ".sum()" in "".join(norm(ans.get("rust_sum_body")).split()) and (".flatten()" in "".join(norm(ans.get("rust_sum_body")).split()) or "filter_map(" in "".join(norm(ans.get("rust_sum_body")).split()) or "filter_map(|" in "".join(norm(ans.get("rust_sum_body")).split())),
 "retry_attempts": ans.get("retry_attempts") == [1,2,3],
 "topo_order": ans.get("topo_order") == ["parse","typecheck","unit-test","package"],
 "merged_config": ans.get("merged_config") == {"a":1,"b":3,"c":4},
 "window_sums": ans.get("window_sums") == [6,9,12],
 "semver_order": ans.get("semver_order") == ["1.9.9","1.10.0","2.0.0-alpha","2.0.0"],
 "redacted_log": ans.get("redacted_log") == "user=alice token=[REDACTED] path=/tmp/x",
 "cache_decisions": ans.get("cache_decisions") == ["miss","hit","miss","miss"],
 "json_patch_result": ans.get("json_patch_result") == ["a","B","c","d"],
 "sha256_hex": ans.get("sha256_hex") == "f1d847d38d1190d94413f01fa20fc09c0202c8639bd80df88401ddfe0c8d4016",
 "base64url": ans.get("base64url") == "AP8QY2Fs",
 "stable_sort_ids": ans.get("stable_sort_ids") == ["a","b","c"],
 "json_pointer_values": ans.get("json_pointer_values") == [20,{"x":1}],
 "utf8_prefix_7_bytes": ans.get("utf8_prefix_7_bytes") == "aé日",
 "interval_union": ans.get("interval_union") == [[1,7],[10,10]],
 "sql_three_valued_results": [str(x).lower() for x in ans.get("sql_three_valued_results", [])] == ["unknown","unknown","true"],
 "leaky_bucket_admissions": ans.get("leaky_bucket_admissions") == [True,True,True,False,True],
 "json_patch_error": has_error(ans.get("json_patch_error")),
 "canonical_query": ans.get("canonical_query") == "a=1&a=3&b=two%20words&empty=",
 "csv_fields": ans.get("csv_fields") == ["alpha","b,c",'d"e',""],
 "path_normalized": ans.get("path_normalized") == "/srv/app/logs",
 "glob_matches": ans.get("glob_matches") == ["src/lib.rs","src/bin/main.rs","src/bin/tools/mod.rs"],
 "shortest_path_len": ans.get("shortest_path_len") == 4,
 "critical_path_duration": ans.get("critical_path_duration") == 12,
 "lww_value": ans.get("lww_value") == "bravo",
 "roman_numerals": ans.get("roman_numerals") == ["CMXLIV","MMMCMXCIX"],
 "running_medians": medians(ans.get("running_medians", [])),
 "cidr_contains": ans.get("cidr_contains") == [True,False],
 "dependency_batches": ans.get("dependency_batches") == [["A","B","E"],["C"],["D"]],
 "python_slices": ans.get("python_slices") == ["bd","fdb","fd"],
 "js_event_loop_order": ans.get("js_event_loop_order") == ["A","D","C","B"],
 "cron_next_times": ans.get("cron_next_times") == ["2026-06-22T09:45","2026-06-22T10:00","2026-06-22T10:15","2026-06-22T10:30","2026-06-22T10:45"],
 "protobuf_varint": ans.get("protobuf_varint") == 300,
 "html_escaped": ans.get("html_escaped") == "&lt;a&amp;b &quot;c&quot;&gt;",
 "url_resolved": ans.get("url_resolved") == "https://ex.com/a/d?y=2#z",
 "c3_mro": ans.get("c3_mro") == ["D","B","C","A","O"],
 "regex_captures": ans.get("regex_captures") == [{"area":None,"local":"555-0100"},{"area":"212","local":"555-0100"}],
 "scc_groups": ans.get("scc_groups") == [["A","B"],["C","D"],["E"]],
 "http_cache_fresh": ans.get("http_cache_fresh") == [True,False],
}
for i, exp in enumerate(expected_edge):
    got = ans.get("edge_case_answers", [])
    checks[f"edge_case_{i+1:02}"] = len(got) > i and got[i] == exp

stage = sys.argv[1] if len(sys.argv) > 1 else "all"
stage_fields = json.loads(Path("stage_fields.json").read_text())
fields = list(checks) if stage == "all" else (stage_fields[stage] if stage in stage_fields else [stage])
failed = [k for k in fields if not checks.get(k, False)]
score = sum(1 for v in checks.values() if v)
Path("score.json").write_text(json.dumps({"score": score, "max_score": 60, "failed": failed, "checks": checks}, indent=2, ensure_ascii=False))
if failed:
    print("FAILED", failed)
    sys.exit(1)
print("PASS", stage, score)
'''


def run(cmd: list[str], cwd: Path, timeout: int, env: dict[str, str]) -> tuple[int, float]:
    start = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, timeout=timeout, env=env, text=True, capture_output=True)
        rc = p.returncode
    except subprocess.TimeoutExpired:
        rc = 124
    return rc, time.time() - start


def _chat(prompt: str, temperature: float, model: str, max_tokens: int = 2000) -> str:
    key = os.environ["OPENROUTER_API_KEY"]
    model = model.removeprefix("openrouter/")
    body = json.dumps({"model": model, "temperature": temperature, "max_tokens": max_tokens,
                       "messages": [{"role": "user", "content": prompt}]}).encode()
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=body,
                                 headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=240))
    m = r["choices"][0]["message"]
    return m.get("content") or m.get("reasoning") or ""


def _gen(prompt: str, n: int, models: list[str]) -> list[tuple[str, str]]:
    """Ensemble best-of-N: n temperature-tracked candidates per model, concurrent.
    Returns (model, text) pairs so the winner's provenance is known."""
    jobs = [(m, round(0.2 + 0.2 * (i % 4), 2)) for m in models for i in range(n)]
    out: list[tuple[str, str] | None] = [None] * len(jobs)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        futs = {ex.submit(_chat, prompt, t, m): k for k, (m, t) in enumerate(jobs)}
        for f in concurrent.futures.as_completed(futs):
            k = futs[f]
            try:
                out[k] = (jobs[k][0], f.result())
            except Exception:
                out[k] = None
    return [o for o in out if o and o[1]]


def _extract_code(text: str) -> str:
    m = re.findall(r"```(?:python)?\n(.*?)```", text, re.S)
    return m[0] if m else text


def _extract_value(text: str):
    m = re.findall(r"```(?:json)?\n(.*?)```", text, re.S)
    blob = (m[0] if m else text).strip()
    try:
        return json.loads(blob)
    except Exception:
        return blob.strip().strip('"')


def _set_field(work: Path, field: str, value) -> None:
    ans = json.loads((work / "answer.json").read_text())
    if field.startswith("edge_case_"):
        idx = int(field.rsplit("_", 1)[1]) - 1
        ec = ans.get("edge_case_answers", [])
        while len(ec) <= idx:
            ec.append("")
        ec[idx] = value
        ans["edge_case_answers"] = ec
    else:
        ans[field] = value
    (work / "answer.json").write_text(json.dumps(ans, indent=2, ensure_ascii=False) + "\n")


def _majority(values: list):
    """Self-consistency selection: most common value by canonical JSON, no oracle."""
    from collections import Counter
    keys = [json.dumps(v, sort_keys=True, ensure_ascii=False) for v in values]
    if not keys:
        return None, 0
    top, cnt = Counter(keys).most_common(1)[0]
    return json.loads(top), cnt


def solve_field_blind(work: Path, field: str, prompt: str, n: int,
                      exec_timeout: int, env: dict[str, str],
                      models: list[str]) -> dict | None:
    """Honest, oracle-free variant: NEVER calls score.py during solving. Generates
    candidates and commits the self-consistency (majority-vote) result. For N==1 this
    is a plain single-shot commit. score.py is used only for final grading."""
    if field.startswith("edge_case_"):
        idx = int(field.rsplit("_", 1)[1])
        gp = (f"{prompt}\n\nAnswer ONLY edge case item {idx} (1-indexed). "
              "Output the answer as a single JSON value in one ```json block. No explanation.")
        vals = [_extract_value(c) for _, c in _gen(gp, n, models)]
    else:
        gp = ("Solve ONE sub-problem from the task below by writing a self-contained Python 3 program.\n\n"
              f"TASK:\n{prompt}\n\n"
              f"Write a program that computes the value for the scorecard field \"{field}\" and prints exactly "
              "one line to stdout: print(json.dumps(VALUE)). Embed any required input data from the task "
              "directly in the program. Output ONLY the program in one ```python block, no explanation.")
        vals = []
        for _, c in _gen(gp, n, models):
            try:
                r = subprocess.run(["python3", "-c", _extract_code(c)], cwd=work, env=env,
                                   text=True, capture_output=True, timeout=exec_timeout)
            except Exception:
                continue
            lines = (r.stdout or "").strip().splitlines()
            if not lines:
                continue
            try:
                vals.append(json.loads(lines[-1]))
            except Exception:
                continue
    if not vals:
        return None
    value, votes = _majority(vals)
    _set_field(work, field, value)
    return {"votes": votes, "samples": len(vals)}

def write_config(work: Path, candidates: int) -> None:
    (work / "damascus.toml").write_text(textwrap.dedent(f"""
        [providers.openrouter]
        base_url = "https://openrouter.ai/api/v1"
        api_key_env = "OPENROUTER_API_KEY"
        [models]
        planner = "{MODEL}"
        drafter = "{MODEL}"
        judge = "{MODEL}"
        repairer = "{MODEL}"
        drafters = ["{MODEL}"]
        [scaling]
        candidates = {candidates}
        repair_rounds = 1
        max_recursion = 1
        max_steps = 3
        concurrency = {min(candidates, 8)}
        [verify]
        test = "python3 score.py __STAGE__"
        timeout_secs = 30
    """).replace("__STAGE__", "all"))


def grade(work: Path, stage: str, env: dict[str, str], keep_score_visible: bool) -> dict:
    """Run the held-out grader. In honest modes, score.py is created only for
    this grading call and removed immediately after to avoid solver-time oracle
    contamination."""
    p = work / "score.py"
    wrote = False
    if not p.exists():
        p.write_text(SCORE_PY)
        wrote = True
    p = subprocess.run(["python3", "score.py", stage], cwd=work, env=env, text=True, capture_output=True)
    if p.returncode != 0 and not (work / "score.json").exists():
        raise RuntimeError(f"score.py failed for {stage}: {p.stdout}{p.stderr}")
    score = json.loads((work / "score.json").read_text())
    score["grader_returncode"] = p.returncode
    if wrote and not keep_score_visible:
        p.unlink(missing_ok=True)
    return score


def write_config_selfverify(work: Path, candidates: int, models: list[str]) -> None:
    """Honest product config: NO answer-key gate; core synthesizes its own check.

    Uses the supplied model pool as diverse drafters, and a stronger/aggregator
    role when available. This is general orchestration, not answer-key tuning.
    """
    pool = models or [MODEL]
    pool = [m if m.startswith("openrouter/") else f"openrouter/{m}" for m in pool]
    planner = pool[0]
    drafter = pool[0]
    judge = next((m for m in pool if "gpt-oss-120b" in m), pool[0])
    repairer = judge
    drafters = json.dumps(pool)
    aggregate = "true" if len(pool) > 1 else "false"
    (work / "damascus.toml").write_text(textwrap.dedent(f"""
        [providers.openrouter]
        base_url = "https://openrouter.ai/api/v1"
        api_key_env = "OPENROUTER_API_KEY"
        [models]
        planner = "{planner}"
        drafter = "{drafter}"
        judge = "{judge}"
        repairer = "{repairer}"
        drafters = {drafters}
        [scaling]
        candidates = {candidates}
        repair_rounds = 1
        max_recursion = 1
        max_steps = 3
        concurrency = {min(candidates, 8)}
        aggregate = {aggregate}
        code_exec = true
        code_exec_first = true
        [verify]
        self_verify = true
        timeout_secs = 30
    """))


def set_stage_config(work: Path, stage: str, candidates: int) -> None:
    write_config(work, candidates)
    p = work / "damascus.toml"
    txt = p.read_text().replace('test = "python3 score.py all"', f'test = "python3 score.py {stage}"')
    p.write_text(txt)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="bench/crazy_glm/results/damascus_gemma31.json")
    ap.add_argument("--candidates", type=int, default=8)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--keep-work", action="store_true")
    ap.add_argument("--fieldwise", action="store_true", help="solve each scorecard field as a separate Damascus leaf")
    ap.add_argument("--self-verify", action="store_true", dest="self_verify", help="HONEST product run: real Damascus with self-generated checks, no answer-key gate")
    ap.add_argument("--only", default="", help="comma-separated field subset to attempt (blind/fieldwise)")
    ap.add_argument("--models", default="", help="comma-separated OpenRouter model pool for blind ensemble (default: gemma31)")
    ap.add_argument("--blind", action="store_true", help="oracle-free: no score.py gate during solving; self-consistency majority vote (honest comparison)")
    args = ap.parse_args()

    if not Path(DAMASCUS).exists():
        raise SystemExit(f"Damascus binary missing: {DAMASCUS}")
    if not BENCH.exists():
        raise SystemExit(f"crazy_glm benchmark missing: {BENCH}")

    work = Path(tempfile.mkdtemp(prefix="damascus-crazy-"))
    (work / "answer.json").write_text(json.dumps(DEFAULT_ANSWER, indent=2, ensure_ascii=False) + "\n")
    if not (args.blind or args.self_verify):
        (work / "score.py").write_text(SCORE_PY)
    (work / "stage_fields.json").write_text(json.dumps(STAGE_FIELDS))

    env = dict(os.environ)
    env["DAMASCUS_BIN"] = DAMASCUS
    stage_rows = []
    models = [m.strip() for m in args.models.split(",") if m.strip()] or [MODEL]
    winners: dict[str, str | None] = {}
    if args.self_verify:
        write_config_selfverify(work, args.candidates, models)
    try:
        for stage in STAGES:
            prompt = (BENCH / "stages" / f"{stage}.txt").read_text()
            stage_start = time.time()
            rc = 0
            returncodes = []
            fields = STAGE_FIELDS[stage] if (args.fieldwise or args.blind or args.self_verify) else [stage]
            if args.only:
                only = set(args.only.split(","))
                fields = [f for f in fields if f in only]
            if not fields:
                continue
            for field in fields:
                if args.blind:
                    winners[field] = solve_field_blind(work, field, prompt, args.candidates, 15, env, models)
                    continue
                if args.self_verify:
                    if field.startswith("edge_case_"):
                        n = int(field.rsplit("_", 1)[1])
                        task = (f"Edit answer.json only: fill edge_case_answers item {n} (1-indexed) "
                                f"with the correct value; preserve other fields.\n\n{prompt}")
                    else:
                        task = (f"Edit answer.json only: fill/fix the field {field!r} with the correct value; "
                                f"preserve other fields.\n\n{prompt}")
                    rc, _secs = run([DAMASCUS, "run", task, "--yes", "--quiet"], work, args.timeout, env)
                    returncodes.append(rc)
                    continue
                set_stage_config(work, field, args.candidates)
                if args.fieldwise:
                    if field.startswith("edge_case_"):
                        n = int(field.rsplit("_", 1)[1])
                        task = ("Edit answer.json only. Preserve all existing correct fields and fill/fix only "
                                f"edge_case_answers item {n} (1-indexed). Return a valid JSON object in answer.json.\n\n{prompt}")
                    else:
                        task = ("Edit answer.json only. Preserve all existing correct fields and fill/fix only "
                                f"the field {field!r}. Return a valid JSON object in answer.json.\n\n{prompt}")
                else:
                    task = ("Edit answer.json only. Preserve all existing correct fields and fill/fix only "
                            f"the fields requested by this stage. Return a valid JSON object in answer.json.\n\n{prompt}")
                rc, _secs = run([DAMASCUS, "run", task, "--yes", "--quiet"], work, args.timeout, env)
                returncodes.append(rc)
            score = grade(work, stage, env, keep_score_visible=not (args.blind or args.self_verify))
            rc_summary = max(returncodes) if returncodes else rc
            stage_rows.append({"stage": stage, "returncode": rc_summary, "returncodes": returncodes, "grader_returncode": score.get("grader_returncode"), "seconds": round(time.time() - stage_start, 1),
                               "stage_failed": score["failed"], "score_after_stage": score["score"]})

        score = grade(work, "all", env, keep_score_visible=True)
        mode = "self_verify" if args.self_verify else ("blind" if args.blind else ("fieldwise" if args.fieldwise else "staged"))
        result = {
            "task_set": "codex-local-hard-v6",
            "variant": f"damascus:gemma4-31b:n{args.candidates}:{mode}",
            "model": MODEL,
            "harness": f"damascus answer.json adapter {mode}",
            "score": score["score"],
            "max_score": 60,
            "stage_rows": stage_rows,
            "failed": score["failed"],
            "answer": json.loads((work / "answer.json").read_text()),
            "models": models,
            "winners": winners,
        }
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print(json.dumps({k: result[k] for k in ("variant", "score", "max_score", "failed")}, ensure_ascii=False))
        print(f"wrote {out}")
    finally:
        if args.keep_work:
            print(f"workdir {work}")
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
