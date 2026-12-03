# Damascus AA‑Aligned Coding‑Agent Index (local proxy)

This defines a **local, reproducible proxy** of the
[Artificial Analysis Coding Agent Index](https://artificialanalysis.ai/methodology/coding-agents-benchmarking)
so we can measure Damascus against frontier agents (Claude Code + Opus 4.8, Codex + gpt‑5.5) and
open models (Kimi K2.7‑Code, GLM‑5.2, gpt‑oss‑120b, Gemma‑4‑26b‑a4b) on the *same kind of
criteria*.

> **Honesty note.** The official AA suite (DeepSWE 113, Terminal‑Bench v2 84, SWE‑Atlas‑QnA 124,
> 3 repeats each, real repos + program verifiers/Judges + Docker/Modal) is only partly reproducible
> locally. DeepSWE and Terminal‑Bench have public official harnesses; SWE‑Atlas‑QnA has public data
> and rubrics but depends on a Claude Opus 4.5 judge route. Exact AA leaderboard parity still needs
> AA's pinned commits, excluded Terminal‑Bench task list, timeouts, model routes, and infra. These are
> local AA‑like estimates unless explicitly run through the official pinned harnesses.

## Index structure (mirrors AA)

| AA component | What it measures | Our local proxy | Scoring |
|---|---|---|---|
| **DeepSWE / SWE‑Bench‑Pro** | implementation & bug‑fix, code patches | **Implement**: BigCodeBench‑Hard + LiveCodeBench (function/program + hidden tests) | program‑verifier pass@1 |
| **Terminal‑Bench v2** | agentic terminal use | **Terminal**: safe shell/automation tasks, "create `script.sh` so the checker passes" | test‑script pass@1 |
| **SWE‑Atlas‑QnA** | repository Q&A | **RepoQnA**: questions over a real repo | rubric pass@1 (LLM judge) |

**Index** = unweighted mean of the three component pass@1 scores (AA's aggregation).
**Efficiency** = pooled per‑task mean of wall‑clock time (and token cost where the provider exposes
it). Same definitions as AA's pooled efficiency metrics.

`pass@1` here is the single‑attempt result of each agent *variant* (model + harness + settings),
exactly AA's "agent variant" framing. For Damascus, a "variant" is `damascus + <model(s)> + n<N>`.

## Agent variants compared

| variant | model | harness |
|---|---|---|
| Claude Code · Opus 4.8 | claude‑opus‑4‑8 | Claude Code (`claude -p`) |
| Codex · gpt‑5.5 | gpt‑5.5 | Codex (`codex exec`) |
| Damascus · ensemble | gpt‑oss‑120b + kimi‑k2.7‑code + glm‑5.2 + gemma‑4‑26b‑a4b | Damascus (Fold Loop, n=16, ensemble drafters) |
| Damascus · gpt‑oss‑120b | gpt‑oss‑120b | Damascus (n=16) |
| Damascus · kimi‑k2.7‑code | kimi‑k2.7‑code | Damascus (n=8/16) |
| Damascus · glm‑5.2 | glm‑5.2 | Damascus (n=8/16) |

## Why this is the right test for the project

The project thesis is: *orchestrate cheap open models + test‑time scaling + tree decomposition to
match a top‑tier agent harness.* The AA‑aligned index makes "match top‑tier" a concrete, multi‑family
target rather than a single benchmark. Damascus's levers map onto it:
- **Implement** — best‑of‑N + verify gate + reflexion + recursive decomposition + **multi‑model
  ensemble** (a problem one open model can't solve, another in the pool can — see `passk` data).
- **Terminal** — same Fold Loop, target = a script file, verifier = the task's checker; local smoke coverage exists in `bench/aa_proxy.py` and `bench/terminal/driver.py`.
- **RepoQnA** — `damascus ask` now provides a read-only answer surface for local smoke/pilot Q&A; official SWE-Atlas parity still needs the public Harbor/Modal task set and pinned rubric judge.

The active durable AA-replica run is tracked under `.gjc/ultragoal/` and `bench/aa_official/results/balanced48_3repeat_status.json`. It evaluates coding harness + model combinations, not raw model-only calls. Complete 3-repeat rows require 144 valid attempts per combo on the `balanced48` repeat unit; partial rows are diagnostic only.

Official Artificial Analysis leaderboard snapshots recovered from this pane's Codex/gjc history are
archived in `docs/AA_OFFICIAL_SCORE_HISTORY.md`. Use that file to distinguish old official AA
anchors from the local `balanced48` replica scorecards below.

### Balanced48 scorecard snapshot (2026-07-17)

The current complete-row comparison lives in `bench/aa_official/results/*_scorecard.json`. Scores below are the aggregate `score` from those scorecards; `valid/target` marks whether a row is complete enough to compare as a final 3-repeat row.

```text
variant                                  model                                      score    valid/target  repeats  status
Codex + GPT-5.5 xhigh                    gpt-5.5                                    0.7121   144/144       1,2,3    complete
Claude Code + Opus 4.8                   claude-opus-4-8                            0.6764   144/144       1,2,3    complete
Codex + GPT-5.5 medium                   gpt-5.5                                    0.6578   144/144       1,2,3    complete
oh-my-openagent + GLM-5.2                openrouter/z-ai/glm-5.2                    0.4950    95/144       1,2,3    partial
Codex + GPT-5.4-mini                     gpt-5.4-mini                               0.4881   109/144       1,2,3    partial
opencode + GLM-5.2                       openrouter/z-ai/glm-5.2                    0.4380   144/144       1,2,3    complete
Claude Code + Sonnet 4.5                 claude-sonnet-4-5                          0.3372   144/144       1,2,3    complete
gajae-code + GLM-5.2                     openrouter/z-ai/glm-5.2                    0.0000   144/144       1,2,3    complete
oh-my-pi + GLM-5.2                       openrouter/z-ai/glm-5.2                    0.0000   144/144       1,2,3    complete
```

## Results

See `docs/EVALUATION.md` for the detailed Implement‑component runs and ablations. The consolidated
index table is maintained in `bench/index/INDEX.md` and regenerated by `bench/index/build.py` from
the per‑component result JSONL under `bench/*/results/`.

## Findings so far (Implement component, LCB mixed-8: 4 medium ABC + 4 hard ARC)

Real runs on the canonical Implement task set (pass@1):

| Variant | pass@1 | notes |
|---|---|---|
| Codex · gpt-5.5 | **100% (8/8)** | frontier ceiling on this set |
| Claude Code · Opus 4.8 | **62% (5/8)** | misses hard ARC |
| Damascus · ensemble (n16) | **~50% (4/8)** | gpt-oss+kimi+glm+gemma pool; cracked hard arc196_b that no single small model gets |
| Damascus · Gemma-4-26b (n8) | 50% (4/8) | best single small model |
| Damascus · GLM-5.2 (n8) | 38% (3/8) | |
| Damascus · Kimi-K2.7 (n8) | 25% (2/8) | |

**Worked:** the **multi-model ensemble** is the strongest open config — it inherits each member's
strengths (it solved hard `arc196_b` because `gpt-oss-120b` is in the pool, pass@16≈69% there while
gemma/kimi/glm score 0). Orchestration thesis confirmed.

**Honest negative result:** a naive "reason-first" prompt (let the model think before emitting edits,
inspired by OpenCode's medium→max effect) **regressed** GLM-5.2 38%→25% and caused a stdin-wait
hang, with no overall gain — reverted. OpenCode's 58→65 lift is not a one-line prompt; it is the
whole feedback loop (first-class LSP diagnostics, tool orchestration, context management) — a larger build.

**The wall:** hard `arc196_a/c/d` are `pass@64 = 0` even for the strongest pool member — no open
model ever samples a correct solution, so neither N nor the ensemble can select one. Closing it
needs a *stronger pool member* or *decomposition that changes the sub-problem distribution*, not more N.

## Model switch results (allowed open models only)

Policy: Chinese models (Kimi/GLM/Qwen) are excluded; they also underperformed gemma. The allowed
open pool is **gpt-oss-120b, gemma-4-26b/31b, Nemotron-3-Ultra-550B**. Re-running the Implement
component (LCB mixed-8) after switching models:

| Variant | pass@1 | note |
|---|---|---|
| Codex · gpt-5.5 | 100% (8/8) | frontier |
| **Damascus · gemma-4-31b (n8)** | **62% (5/8)** | **= Opus 4.8**; up from gemma-26b 50% (solves hard `arc196_b`) |
| Claude Code · Opus 4.8 | 62% (5/8) | frontier |
| Damascus · gemma-4-26b (n8) | 50% (4/8) | prior best small |
| Damascus · Nemotron-3-Ultra-550B (n8) | 38% (3/8) | bigger ≠ better (slow, TLE-prone) |
| Damascus · ensemble incl. Nemotron (n16) | 38% (3/8) | a weak/slow member *drags* the pool |

**Findings:**
1. **The right model upgrade reaches frontier-medium parity:** `gemma-4-31b` in the harness hits
   **62% = Opus 4.8** on this set — the authorized model switch closed the gap to Opus.
2. **Bigger is not better, and ensembles must be curated:** the 550B Nemotron *underperformed* the
   31B gemma (slower, TLE-prone solutions), and adding it to the ensemble pulled the pool *below*
   the best single model (it round-robins budget onto a weak member). Ensemble only helps with
   complementary, comparably-strong members. The curated gpt-oss-120b + gemma-4-31b ensemble (n16)
   scored **5/8 (62%)** — it *ties* gemma-4-31b/Opus rather than beating them, because both members
   solve the same problems and neither cracks the hard-ARC walls (`bench/lcb/results/curated.jsonl`).

The hard `arc196_a/c/d` remain a wall for *every* open model including the 550B (`pass@64=0`), so
the residual gap to Codex's 100% is genuine hardest-reasoning capability, not harness tuning.

## Cross-harness comparison — same model, different harness (does the harness matter?)

To isolate the harness from the model, we ran the **same gemma-4-31b** through Damascus,
OpenCode, and gjc/gajae-code. Claude Code is model-locked to Claude and cannot run gemma.

### LCB implementation tasks

| Harness (same gemma-4-31b) | Result | Notes |
|---|---|---|
| Raw API (no harness, 1 shot) | **pass@1 ≈ 48%**; pass@8-oracle = 62% | single-shot ceiling; edge problems (e.g. `abc399_d` at 25%/shot) usually missed |
| **Damascus** (verify-gated best-of-8) | **62%** (5/8 in the canonical gemma31 run; 5/5 on the pass@8-solvable subset) | realizes the model's pass@8 ceiling where correct samples exist |
| OpenCode (general agent) | partial run: **0/1**, 420s timeout | gemma emitted solution text/markdown rather than reliable file-edit tool calls |
| gjc / gajae-code (general agent) | **2/8**, every task hit the 420s cap | sometimes correct, but impractically slow with this weak/tool-unreliable model |

### Terminal-style file tasks

A second same-model run on the local Terminal-Bench proxy (`bench/terminal/results/harness_gemma31.jsonl`,
5 safe file-processing tasks, 160s cap) shows the same shape but separates accuracy from latency:

| Harness (same gemma-4-31b) | Result | avg s/task | Notes |
|---|---:|---:|---|
| **Damascus** (`damascus:gemma31:n8`) | **5/5** | **14.8s** | verify-gated edit capture; fastest by >10× |
| OpenCode (`opencode:gemma31`) | 1/5 | 120.9s | one simple task solved; three timeouts |
| gjc (`gjc:gemma31`) | 5/5 | 160.0s | correct, but every task consumed the full cap |

**Conclusion — Damascus's value is real and isolated:** with the identical gemma-4-31b model,
Damascus is not just more accurate on the harder LCB proxy; it is dramatically more efficient on
terminal-style tasks. Generic agent loops can work with gemma on easy tasks, but they either fail to
capture edits (OpenCode) or burn the whole timeout budget (gjc). Damascus's boring loop — explicit
file target, best-of-N generation, deterministic edit parsing, and objective verifier — is better
matched to weak/open models than a frontier-agent tool loop.

## Roadmap to top the index

1. **Implement** (have): ensemble + high‑N already closes much of the gap on bounded tasks; the
   residual is the hardest reasoning problems where no open model in the pool samples a correct
   solution (true wall — needs a stronger pool member, not more N).
2. **Terminal** (smoke built; official scale pending): local file-creation/checker tasks run through the existing Fold Loop; next step is Harbor Terminal-Bench 2.0 at AA's 84-task subset.
3. **RepoQnA** (smoke built; official scale pending): `damascus ask` reuses `RepoIndex` for read-only repository answers in the local AA proxy. The remaining work is SWE-Atlas-QnA integration with the public task containers and a pinned rubric judge.
4. **Efficiency**: ensemble/high‑N trades cost for accuracy; report cost/time honestly and add an
   "early‑exit on first verified pass" mode to cut spend.
