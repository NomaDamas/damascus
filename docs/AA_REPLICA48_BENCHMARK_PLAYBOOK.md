# AA Replica 48 Benchmark Playbook

This document is the handoff guide for running and accumulating AA 48-replica benchmark results from a clean session or another project checkout.

## Goal

Run a balanced 48-task AA benchmark for a chosen agent/model profile, collect per-task `jobs/*/result.json`, and keep an external progress artifact that can be compared across runs.

Use this when the current GJC session is too noisy or hard-guard limited. The benchmark runner should run in a fresh terminal/session and write compact status files instead of streaming large logs into the assistant context.

## Fast fixed profiles

Use the fixed 3/9/27/48 profiles when the goal is a repeatable local AA estimate. The profile
number is the total task count per repeat. Because the repeat runner defaults to 3 repeats, the total
attempts are 3x that number:

```text
profile      tasks/repeat  tasks/component  default attempts  use
aa_micro3    3             1 each           9                 smoke only
aa_mini9     9             3 each           27                standard fast estimate
aa_small27   27            9 each           81                stronger estimate before balanced48
balanced48   48            16 each          144               final local score
```

All three keep the Artificial Analysis structure of equal DeepSWE, Terminal-Bench v2, and
SWE-Atlas-QnA weighting. `aa_mini9` reduces a full 3-repeat run from 144 attempts to 27 attempts.
It was calibrated against the
local completed `balanced48` history for `codex55xhigh`, `codex55medium`, `opus48`, `sonnet45`,
`fable`, `opencode_glm52`, `opencode_gemma4`, `opencode_qwen36`, `opencode_nemotron`,
`gjc_glm52`, and `omp_glm52`. On those complete rows it preserves the full `balanced48` rank order
with zero rank inversions and RMSE about `0.0136`. This is an estimate profile, not a replacement
for final `balanced48` publication.

`aa_small27` is a nested expansion of `aa_mini9`; on the same completed rows it preserves the full
`balanced48` rank order with zero rank inversions and RMSE about `0.0046`. `aa_micro3` is nested
inside `aa_mini9`, but it is too small for ranking: use it only to check that a harness/model route
works.

### External entrypoint

From any other project, call the external-friendly wrapper by absolute path. It automatically changes
to this repository root, sets `PYTHONPATH`, and maps numeric modes to the pinned profiles:

```bash
AA=/home/cheol/projects/onpremis_coding_agent/bench/aa_official/aa_benchmark.py

python3 "$AA" plan --mode 3 --combo opencode_glm52
python3 "$AA" plan --mode 9 --combo opencode_glm52
python3 "$AA" plan --mode 27 --combo opencode_glm52
python3 "$AA" plan --mode 48 --combo opencode_glm52
```

Run missing work the same way:

```bash
python3 "$AA" run-missing --mode 9 --combo opencode_glm52
```

`run-missing` defaults to single-task chunks with one retry pass and ignores stale unfinished job
directories. Pass normal `run_repeats.py` flags after the wrapper flags when you need overrides:

```bash
python3 "$AA" run-missing --mode 27 --combo opencode_glm52 --repeat 1 --component terminal
```

The numeric mode mapping is fixed:

```text
--mode 3   -> aa_micro3
--mode 9   -> aa_mini9
--mode 27  -> aa_small27
--mode 48  -> balanced48
```

### Direct runner

Inside this repository, run a fixed mode by adding `--profile` to the normal repeat runner:

```bash
python3 bench/aa_official/run_repeats.py plan \
  --profile aa_mini9 \
  --combo opencode_glm52

python3 bench/aa_official/run_repeats.py run-missing \
  --profile aa_mini9 \
  --combo opencode_glm52 \
  --chunk-size 1 \
  --max-passes 1 \
  --ignore-unfinished
```

Replace `aa_mini9` with `aa_micro3`, `aa_small27`, or `balanced48` for the other fixed modes. Output
scorecards are written under `bench/aa_official/results/<profile>_*`. Promote a row to the main
scoreboard only after a full `balanced48` run; use the fixed profiles to decide whether a model or
harness is worth that expensive run.

## Repository

```bash
cd /home/cheol/projects/onpremis_coding_agent
```

## Naming convention

Use a stable label for every run:

```text
aa-<suite>-balanced48-r<round>-<profile>-retry-<timestamp>-<pid>
```

Examples seen in this workspace:

```text
aa-deepswe-balanced48-r3-gjc_glm52-retry-...
aa-deepswe-balanced48-r3-omp_glm52-retry-...
aa-sweatlas-balanced48-r1-opencode_glm52_tts_v30_wall_guarded_smoke-retry-...
```

For the original comparison target, keep these profile names unchanged:

```text
gjc_glm52
omp_glm52
```

## Preflight

Run these before starting a 48-replica batch:

```bash
python3 bench/aa_official/docker_maintenance.py prune-safe >/tmp/aa-prune-safe.log 2>&1
python3 bench/aa_official/run_repeats.py --help >/tmp/aa-run-repeats-help.txt 2>&1
```

Confirm the help text in `/tmp/aa-run-repeats-help.txt` for the exact flags supported by the checkout. Do not guess flags if the runner has changed.

## Safe Docker maintenance wrapper

Use a quiet wrapper so benchmark monitoring does not flood the session:

```bash
cat >/tmp/prune_safe_quiet.sh <<'SH'
#!/usr/bin/env bash
set -u
cd /home/cheol/projects/onpremis_coding_agent || exit 2
log=/tmp/prune-safe.log
status=/tmp/prune-safe.status
if python3 bench/aa_official/docker_maintenance.py prune-safe >"$log" 2>&1; then
  {
    echo "exit=0"
    python3 - <<'PY'
from pathlib import Path
s = Path('/tmp/prune-safe.log').read_text(errors='replace')
for needle in ['"networkPruneBlockers"', '"safeNetworkPrune"', 'Total reclaimed space', 'Deleted', 'reclaimed']:
    for line in s.splitlines():
        if needle in line:
            print(line[:300])
PY
  } >"$status"
else
  code=$?
  {
    echo "exit=$code"
    python3 - <<'PY'
from pathlib import Path
lines = Path('/tmp/prune-safe.log').read_text(errors='replace').splitlines()
for line in lines[-40:]:
    print(line[:300])
PY
  } >"$status"
  exit "$code"
fi
SH
chmod +x /tmp/prune_safe_quiet.sh
/tmp/prune_safe_quiet.sh
```

Only report `/tmp/prune-safe.status`, not the full prune log.

## Smoke run

Before launching 48 replicas, run a tiny smoke for each profile. Use the exact flags from `run_repeats.py --help`.

Template:

```bash
python3 bench/aa_official/run_repeats.py \
  --suite <deepswe-or-sweatlas> \
  --profile gjc_glm52 \
  --count 1 \
  --label aa-terminal-gjc-glm52-cli-smoke

python3 bench/aa_official/run_repeats.py \
  --suite <deepswe-or-sweatlas> \
  --profile omp_glm52 \
  --count 1 \
  --label aa-terminal-omp-glm52-cli-smoke
```

If this checkout uses different flag names, adapt the command from `--help` but keep the same intent:

- suite/dataset: selected AA suite
- profile/agent: `gjc_glm52` or `omp_glm52`
- task count: `1`
- label prefix: clear smoke label

## Full 48-replica run

Launch the full balanced 48 run from a terminal/tmux pane, not inside a chat turn.

Template for `gjc_glm52`:

```bash
python3 bench/aa_official/run_repeats.py \
  --suite <deepswe-or-sweatlas> \
  --profile gjc_glm52 \
  --count 48 \
  --balanced \
  --round r1 \
  --label aa-<suite>-balanced48-r1-gjc_glm52
```

Template for `omp_glm52`:

```bash
python3 bench/aa_official/run_repeats.py \
  --suite <deepswe-or-sweatlas> \
  --profile omp_glm52 \
  --count 48 \
  --balanced \
  --round r1 \
  --label aa-<suite>-balanced48-r1-omp_glm52
```

Again, verify the exact flag names with `--help`. The required semantics are:

- exactly 48 selected tasks
- balanced task selection
- one profile per run
- stable run label
- writes jobs under `jobs/`
- writes each task result to `result.json`

## Monitoring without flooding output

Use compact Python summaries instead of printing full trees/logs:

```bash
python3 - <<'PY'
from pathlib import Path
import json, time
root = Path('/home/cheol/projects/onpremis_coding_agent/jobs')
patterns = ['*gjc_glm52*', '*omp_glm52*']
for pat in patterns:
    jobs = sorted(root.glob(pat), key=lambda p: p.stat().st_mtime, reverse=True)[:10]
    print(f'## {pat}')
    for j in jobs:
        r = j / 'result.json'
        status = 'no-result'
        if r.exists():
            try:
                data = json.loads(r.read_text())
                status = data.get('status') or data.get('outcome') or data.get('result') or 'result-present'
            except Exception:
                status = 'result-present-unparsed'
        age_min = int((time.time() - j.stat().st_mtime) / 60)
        print(f'{j.name}\tage_min={age_min}\t{status}')
PY
```

A run is active if new matching job directories continue appearing or existing matching `result.json` files continue updating.

## Progress artifact

Write an external summary artifact per run. Recommended path:

```text
artifacts/aa-<suite>-balanced48-r<round>-<profile>-progress.json
```

Minimum schema:

```json
{
  "suite": "<suite>",
  "round": "r1",
  "profile": "gjc_glm52",
  "target_count": 48,
  "jobs_seen": 0,
  "results_seen": 0,
  "succeeded": 0,
  "failed": 0,
  "running_or_pending": 0,
  "latest_job": null,
  "latest_update": null,
  "notes": []
}
```

Update it with compact scripts. Do not paste all result JSON into chat.

## Completion criteria

A 48-replica run is complete when:

1. There are 48 matching job directories for the run label/profile.
2. All 48 have `result.json`.
3. No lock indicates an actively running task, or the runner process has exited.
4. The progress artifact records the final succeeded/failed counts.
5. Any invalid run is marked invalid in notes with the reason, not mixed into final scores.

## Invalid run handling

Mark a run invalid when any of these are true:

- wrong profile name
- wrong suite
- fewer or more than 48 target tasks unless explicitly partial
- runner code changed mid-run
- repeated auth/environment failures across the batch
- result files are from old smoke jobs or a different project/profile

Do not combine invalid jobs with the final comparison.

## Hard-guard prevention rules

- Use a fresh session for benchmark orchestration.
- Do not paste full workspace trees.
- Do not stream Docker prune logs.
- Do not stream full benchmark logs.
- Report only:
  - prune-safe exit code
  - latest matching job names and ages
  - count of jobs/results/succeeded/failed
  - progress artifact path

## Operator checklist

1. `cd /home/cheol/projects/onpremis_coding_agent`
2. Run `/tmp/prune_safe_quiet.sh` or create it from this document.
3. Confirm `bench/aa_official/run_repeats.py --help`.
4. Run one smoke for `gjc_glm52`.
5. Run one smoke for `omp_glm52`.
6. Launch 48 balanced run for `gjc_glm52`.
7. Launch 48 balanced run for `omp_glm52`.
8. Update progress artifacts.
9. Report compact counts only.
