# AA-like local pilot report

Generated with `bench/aa_proxy.py` on 2026-06-29.

## What was built

- `bench/aa_proxy.py`: repo-native AA-like runner with three components:
  - `implementation`: hidden-check programming tasks, standing in for DeepSWE's implementation/verifier axis.
  - `terminal`: safe local terminal/file tasks from `bench/terminal/tasks.json`, standing in for Terminal-Bench 2.0.
  - `qna`: repository Q&A run from a scrubbed temporary checkout with deterministic rubric keywords, standing in for SWE-Atlas-QnA.
- `docs/AA_LOCAL_PROXY.md`: local parity guide and official-harness runbook for DeepSWE, Terminal-Bench 2.0, and SWE-Atlas-QnA.

## Honesty properties

- Executable-task expected answers are computed inside `run_tests.py`; static expected outputs/case JSON are not written into the agent workspace.
- Guard files are hashed before/after the agent run. Missing or modified guard files are scored as tampering/failure instead of success.
- Q&A runs from a scrubbed temp copy that excludes `bench/aa_proxy.py`, `bench/aa_proxy/`, `.gjc`, `.git`, and `target`, so agents cannot inspect the local benchmark rubric/result files.
- The pilot remains small and non-discriminating; it validates adapter surfaces and aggregation, not official AA ranking.

## Pilot command

```bash
set -a; . /home/cheol/.hermes/.env; set +a
python3 bench/aa_proxy.py smoke \
  --configs damascus:n2,codexmini,sonnet45,opus48 \
  --per-component 2 \
  --out bench/aa_proxy/results/pilot_p2_final.jsonl \
  --timeout 420
python3 bench/aa_proxy.py summarize bench/aa_proxy/results/pilot_p2_final.jsonl
```

## Pilot result

| Variant | implementation | terminal | qna | Index | avg s/task |
|---|---:|---:|---:|---:|---:|
| Damascus n2 / Gemma 4 31B | 100% (2/2) | 100% (2/2) | 100% (2/2) | 100% | 21.9 |
| Codex GPT-5.4 mini | 100% (2/2) | 100% (2/2) | 100% (2/2) | 100% | 49.2 |
| Claude Code Sonnet 4.5 | 100% (2/2) | 100% (2/2) | 100% (2/2) | 100% | 41.5 |
| Claude Code Opus 4.8 | 100% (2/2) | 100% (2/2) | 100% (2/2) | 100% | 26.3 |

Raw artifact: `bench/aa_proxy/results/pilot_p2_final.jsonl`.

## Interpretation

This pilot is a harness smoke/pilot, not a discriminating benchmark. It proves the three local AA-like surfaces work for Damascus and the previously compared frontier/native baselines, but the tasks are intentionally too few and too easy to rank models. All variants solved all 6 tasks.

The useful signal is operational:

- Damascus can run across implementation, terminal, and read-only Q&A modes.
- Frontier/native agents can run through the same local aggregation path.
- Result schema includes per-component pass/fail, timing, agent return code, and tamper guards for executable tasks.

For a credible ranking, scale to the official/public task pools:

- DeepSWE: 113 tasks, preferably 3 repeats through Pier.
- Terminal-Bench 2.0: AA's 84-task subset, 3 repeats through Harbor.
- SWE-Atlas-QnA: 124 tasks, 3 repeats with a pinned rubric judge route.
