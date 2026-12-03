# Official AA-component smoke status

This is the current official-harness preparation status after continuing past the local `bench/aa_proxy.py` pilot. These are local official-harness smokes, not official AA leaderboard scores.

## Tooling / environment

- `harbor` upgraded to 0.16.1.
- `datacurve-pier` is 0.3.0.
- `modal` CLI installed, but local Docker is the path used here.
- Docker server available: 29.1.3, linux/x86_64.
- Repos cloned locally:
  - `external/deep-swe` from `https://github.com/datacurve-ai/deep-swe`
  - `external/SWE-Atlas` from `https://github.com/scaleapi/SWE-Atlas`
- `musl-tools` installed and `target/x86_64-unknown-linux-musl/release/damascus` built so the local Damascus binary can run inside older benchmark containers without the host GLIBC 2.39 requirement.

## Local Damascus adapters

Two minimal custom agents now exist:

- `bench/aa_official/damascus_agent.py` for Harbor tasks.
- `bench/aa_official/damascus_pier_agent.py` for Pier/DeepSWE tasks.

They upload the static Damascus binary into the task container, generate `/tmp/damascus-agent/damascus.toml`, and write logs under `/logs/agent/`. Provider credentials must be injected only at the harness/provider boundary; do not mount broad host secrets or session directories into benchmark task workspaces. Harbor Q&A mode writes `/logs/agent/answer.txt` with `<<FINAL_ANSWER>>` tags.

Adapter import/compile check passed:

```bash
uv run --with harbor --with datacurve-pier python -m py_compile \
  bench/aa_official/damascus_agent.py \
  bench/aa_official/damascus_pier_agent.py
```

## Smoke runs completed

| Component | Harness | Agent/model | Job | Result | Notes |
|---|---|---|---|---|---|
| Terminal-Bench 2.0 | Harbor dataset `terminal-bench@2.0` | oracle | `jobs/aa-terminal-oracle-smoke/result.json` | 1/1, mean 1.0 | Official dataset and Docker path work. |
| Terminal-Bench 2.0 | Harbor | codex / `openai/gpt-5.4-mini` | `jobs/aa-terminal-codexmini-smoke/result.json` | 0/1, agent error | Codex inside Harbor hit proxy websocket auth 401. Needs Codex provider config override before usable. |
| Terminal-Bench 2.0 | Harbor | mini-swe-agent / `openrouter/google/gemma-4-31b-it` | `jobs/aa-terminal-miniswe-gemma-smoke/result.json` | 0/1, no exception | Real official agent smoke ran. It sampled hard `gpt2-codegolf` and failed. |
| Terminal-Bench 2.0 | Harbor custom adapter | Damascus / `openrouter/google/gemma-4-31b-it` | `jobs/aa-terminal-damascus-smoke-final2/result.json` | 0/1, no exception | Damascus official-harness adapter ran end-to-end; sampled task failed. |
| DeepSWE | Pier local path `external/deep-swe/tasks` | oracle | `jobs/aa-deepswe-oracle-smoke/result.json` | reward 1.0 | Official DeepSWE Docker/verifier path works. |
| DeepSWE | Pier | mini-swe-agent / `openrouter/google/gemma-4-31b-it` | `jobs/aa-deepswe-miniswe-gemma-smoke/result.json` | reward 0.0, partial 0.9436 | Real official agent smoke ran; no exception. |
| DeepSWE | Pier custom adapter | Damascus / host glibc binary | `jobs/aa-deepswe-damascus-smoke2/result.json` | agent error | Confirmed host release binary failed in older container: missing `GLIBC_2.39`. Fixed by building musl binary. |
| DeepSWE | Pier custom adapter | Damascus / musl binary | `jobs/aa-deepswe-damascus-smoke-final/result.json` | reward 0.0, partial 0.9436, no exception | Damascus official-harness adapter ran end-to-end. It attempted the sampled task, failed to fix F2P tests, and verifier scored it normally. |
| SWE-Atlas-QnA | Harbor local path `external/SWE-Atlas/data/qa` | oracle | `jobs/aa-sweatlas-qa-oracle-smoke/result.json` | env startup error | Prebuilt images have `/bin/bash` entrypoint that conflicts with Harbor prebuilt command locally. |
| SWE-Atlas-QnA | Harbor + entrypoint override | oracle + default judge env | `jobs/aa-sweatlas-qa-oracle-smoke2/result.json` | verifier timeout | Container started, but default `OPENAI_API_BASE`/key route returned judge auth 401 until timeout. |
| SWE-Atlas-QnA | Harbor + entrypoint override | oracle + OpenRouter GPT-5.4 mini judge | `jobs/aa-sweatlas-qa-oracle-smoke-openrouter/result.json` | 1/1, mean 1.0 | Official task/container works locally with explicit OpenRouter judge env. |
| SWE-Atlas-QnA | Harbor + entrypoint override | mini-swe-agent / `openrouter/google/gemma-4-31b-it`, OpenRouter GPT-5.4 mini judge | `jobs/aa-sweatlas-qa-miniswe-gemma-smoke/result.json` | 0/1, no exception | Real official agent smoke ran. |
| SWE-Atlas-QnA | Harbor custom adapter + entrypoint override | Damascus / `openrouter/google/gemma-4-31b-it`, OpenRouter GPT-5.4 mini judge | `jobs/aa-sweatlas-qa-damascus-smoke-final/result.json` | 0/1, no exception | Damascus Q&A adapter ran end-to-end and produced answer artifact; judge scored it 0. |

Raw structured summary: `bench/aa_official/smoke_summary.json`.

## Damascus p5 subset results

These are still local official-harness subset runs, not AA scores.

| Component | Job | Trials | Exceptions | Score summary | Notes |
|---|---|---:|---:|---|---|
| Terminal-Bench 2.0 | `jobs/aa-terminal-damascus-p5/result.json` | 5 | 1 | mean 0.0 | One `AgentTimeoutError` on `write-compressor`; other sampled tasks completed and scored 0. |
| DeepSWE | `jobs/aa-deepswe-damascus-p5/result.json` | 5 | 0 | reward 0.0, F2P 0.0, P2P 1.0, partial 0.7146 | Harness path is stable; Damascus did not solve F2P deltas on the sampled tasks. |
| SWE-Atlas-QnA | `jobs/aa-sweatlas-qa-damascus-p5/result.json` | 5 | 0 | mean 0.0 | Adapter produced answer artifacts and judge ran; answers all scored 0 with the OpenRouter GPT-5.4 mini judge. |

## Fixed sampled benchmark

A fixed-size, seed-stable local estimate profile is now available through `bench/aa_official/sample_runner.py`. It samples across each public task pool instead of only taking the first tasks, and `summarize` reports a Wilson 95% interval so the number is useful as a full-benchmark estimate rather than only a smoke pass/fail.

| Profile | Terminal-Bench | DeepSWE | SWE-Atlas-QnA | Total |
|---|---:|---:|---:|---:|
| `smoke` | 4 | 1 | 1 | 6 |
| `quick` | 16 | 8 | 8 | 32 |
| `standard` | 28 | 14 | 14 | 56 |
| `estimate` | 32 | 16 | 16 | 64 |

Example commands:

```bash
python3 bench/aa_official/sample_runner.py plan --profile estimate --component all --agent codex --model gpt-5.5 --seed 20260630
python3 bench/aa_official/sample_runner.py run --profile estimate --component terminal --agent codex --model gpt-5.5 --seed 20260630
python3 bench/aa_official/sample_runner.py summarize --result jobs/<job-name>/result.json
```

Current Codex GPT-5.5 Terminal partial quick result is recorded at `bench/aa_official/results/terminal_quick_codex_gpt55.json`:

- Profile: legacy first-12 Terminal-Bench quick tasks, before the seed-stable estimator was added.
- Source jobs: `aa-terminal84-codex-gpt55-chunk01`, `aa-terminal84-codex-gpt55-chunk02`, `aa-terminal84-codex-gpt55-chunk03`.
- Result: 11 successes, 1 timeout (`caffe-cifar-10`) out of 12 tasks.
- Score counting timeout as failure: 91.67%.

For estimating a full run, prefer `estimate`: 64 total tasks = 32 Terminal-Bench + 16 DeepSWE + 16 SWE-Atlas-QnA. That is about 20% of the 321-task one-repeat local replica and gives component-level uncertainty bands instead of a binary smoke signal.

## Discriminating sampled-results policy

Result aggregation now uses `bench/aa_official/aggregate_results.py`, and `sample_runner.py summarize` embeds the same taxonomy for single-job summaries. Scores are reported as `solved / valid benchmark attempts`; operational invalid attempts are excluded and must be retried or disclosed separately.

Operational hardening notes:

- `sample_runner.py plan` and `run` now redact values passed via `--agent-env` and verifier `--ve` before printing commands, while still passing the real values to the harness process.
- Fixed profiles now fail loudly if a requested component sample size exceeds the available public task pool instead of silently degrading an `estimate` or `standard` run into a smaller sample.
- The taxonomy classifier covers observed Codex/Claude/OpenRouter/Nomadamas/Pier/Harbor operational strings including 401/auth failures, refresh-token/OAuth problems, provider/session/rate limits, Docker network exhaustion, Docker daemon/storage failures, and verifier startup/timeouts.

Scored benchmark outcomes:

- `solved`: score 1.
- `failed_verifier`: score 0.
- `agent_timeout`: score 0, but reported separately as a benchmark-policy timeout.
- `agent_nonzero_exit` / `agent_exception`: score 0, but reported separately from verifier failures.

Operational invalid outcomes, excluded from model score:

- `provider_limit`
- `auth_error`
- `harness_error`
- `monitor_interrupted`

Current `balanced48` taxonomy artifacts use 16 seed-stable tasks per component: Terminal-Bench, DeepSWE, and SWE-Atlas-QnA. Scores are `solved / valid benchmark attempts`; operational invalids are retried or disclosed rather than counted as model failures.

| Variant | Terminal | DeepSWE | SWE-Atlas-QnA | Combined | Invalid/retry-needed | Artifact |
|---|---:|---:|---:|---:|---:|---|
| Codex `gpt-5.4-mini` | 7/16 = 43.75% | 3/16 = 18.75% | 7/16 = 43.75% | 17/48 = 35.42%, macro 35.42% | 0 | `bench/aa_official/results/balanced48_codex_gpt54mini_scorecard.json` |
| Codex `gpt-5.5` medium | 12/16 = 75.00% | 10/16 = 62.50% | 8/16 = 50.00% | 30/48 = 62.50%, macro 62.50% | 0 | `bench/aa_official/results/balanced48_codex_gpt55_medium_scorecard.json` |
| Codex `gpt-5.5` xhigh | 12/16 = 75.00% | 10/16 = 62.50% | 9/16 = 56.25% | 31/48 = 64.58%, macro 64.58% | 0 | `bench/aa_official/results/balanced48_codex_gpt55_xhigh_scorecard.json` |
| Claude Sonnet 4.5 | 4/16 = 25.00% | 0/2 valid = 0.00% | 1/16 = 6.25% | 5/34 valid = 14.71%, macro 10.42% | 14 DeepSWE harness invalid | `bench/aa_official/results/balanced48_claude_sonnet45_scorecard.json` |
| Claude Opus 4.8 | 1/4 Terminal partial = 25.00% | not valid | not valid | not comparable | pending retries | `bench/aa_official/results/terminal_quick_claude_opus48_partial_taxonomy.json` |

Machine-readable rolling status: `bench/aa_official/results/sampled_benchmark_status.json`.
Machine-readable comparison summary: `bench/aa_official/results/quick_comparison_summary.json`.

The apples-to-apples `balanced48` comparison now covers three Codex variants with 48 valid tasks and zero invalid attempts. Claude Sonnet has valid Terminal and SWE-Atlas coverage after retries, but DeepSWE remains mostly harness-invalid and is not directly comparable to the Codex rows. Claude Opus still needs balanced retries.

## AA-like 3-repeat execution ledger

The durable `/skill:ultragoal` continuation is tracking the requested AA-like 3-repeat expansion. The repeat unit is the same seed-stable `balanced48` profile (16 Terminal-Bench + 16 DeepSWE + 16 SWE-Atlas-QnA = 48 tasks/repeat). A row is a complete 3-repeat result only at `validTasks == 144` with operational invalids either retried away or disclosed.

Machine-readable repeat artifacts:

- Repeat status: `bench/aa_official/results/balanced48_3repeat_status.json`
- Repeat comparison: `bench/aa_official/results/balanced48_3repeat_comparison_summary.json`
- Per-combo repeat scorecards: `bench/aa_official/results/balanced48_3repeat_<combo>_scorecard.json`

Current 3-repeat status is in-progress, not a final leaderboard row: repeat 1 is complete for the three Codex variants, partial/diagnostic for Claude rows, and repeat 2/3 execution has started. Operational invalids (`provider_limit`, `auth_error`, `harness_error`, `monitor_interrupted`) remain excluded from model scores and drive retry queues rather than being counted as failures.

## Current confidence and blockers

Use only rows with the same scope/denominator for direct ranking. The completed apples-to-apples comparison is currently Codex `gpt-5.4-mini` vs Codex `gpt-5.5` medium vs Codex `gpt-5.5` xhigh on the same seed-stable 48-task, three-component balanced profile.

| Comparable group | Row | Scope | Valid score | Wilson 95% | Invalid/retry-needed | Use |
|---|---|---|---:|---:|---:|---|
| 3-component balanced48 | Codex `gpt-5.4-mini` | Terminal 16 + DeepSWE 16 + SWE-Atlas 16 | 17/48 = 35.42% | 23.43–49.56% | 0 | Directly comparable with Codex medium/xhigh. |
| 3-component balanced48 | Codex `gpt-5.5` medium | Terminal 16 + DeepSWE 16 + SWE-Atlas 16 | 30/48 = 62.50% | 48.36–74.78% | 0 | Directly comparable with Codex mini/xhigh. |
| 3-component balanced48 | Codex `gpt-5.5` xhigh | Terminal 16 + DeepSWE 16 + SWE-Atlas 16 | 31/48 = 64.58% | 50.44–76.57% | 0 | Directly comparable with Codex mini/medium. |
| Partial balanced48 | Claude Sonnet 4.5 | Terminal 16 + DeepSWE 2 valid + SWE-Atlas 16 | 5/34 = 14.71% | 6.45–30.13% | 14 DeepSWE harness invalid | Diagnostic only; not comparable to 48-valid Codex rows. |
| Terminal-only diagnostic | Claude Opus 4.8 | Terminal partial | 1/4 = 25.00% | 4.56–69.94% | pending retries | Diagnostic only. |

Confidence verdict:

- The `balanced48` benchmark is now discriminating: Codex `gpt-5.5` medium/xhigh are far ahead of Codex `gpt-5.4-mini` on the same 48-task denominator.
- Codex `gpt-5.5` xhigh still only edges medium by one task; their Wilson intervals overlap heavily, so this is a small local-sample advantage rather than a strong ranking claim.
- Claude Sonnet and Opus remain blocked by harness/provider behavior, especially DeepSWE/SWE-Atlas runs, and should not be compared as leaderboard rows yet.
- Remaining full-confidence blockers are full official judge parity for SWE-Atlas, larger `estimate`/full-replica sample size, and reliable Claude provider/session execution.

Machine-readable final comparison: `bench/aa_official/results/quick_comparison_summary.json`.


## Required local overrides discovered

### Custom agent import path

Harbor/Pier custom adapters need the repo on `PYTHONPATH`:

```bash
PYTHONPATH=$PWD harbor run ... --agent-import-path bench.aa_official.damascus_agent:DamascusAgent ...
PYTHONPATH=$PWD pier run ... --agent-import-path bench.aa_official.damascus_pier_agent:DamascusPierAgent ...
```

### Static Damascus binary

Official containers may have older libc than the host. Use the musl binary by default:

```bash
cargo build --release --target x86_64-unknown-linux-musl
```

The adapters default to `target/x86_64-unknown-linux-musl/release/damascus`. Override with `DAMASCUS_BIN=/path/to/damascus` when needed.

### SWE-Atlas Docker entrypoint override

Create/use this compose overlay:

```yaml
services:
  main:
    entrypoint: []
```

Current file used: `/tmp/swe-atlas-entrypoint-override.yaml`.

Reason: at least one SWE-Atlas image has `Entrypoint=["/bin/bash"]`; Harbor's prebuilt compose supplies `command: ["sh", "-c", "sleep infinity"]`, which becomes bash arguments and exits 126 unless the entrypoint is cleared.

### SWE-Atlas judge env

The local `OPENAI_API_BASE`/`OPENAI_API_KEY` route produced 401 for the SWE-Atlas evaluator. This explicit OpenRouter judge env worked:

```bash
# Set EVAL_API_KEY through the runner's credential boundary; do not expose host env wholesale.
--ve EVAL_API_KEY="<provider-key-from-secret-store>" \
--ve EVAL_BASE_URL=https://openrouter.ai/api/v1 \
--ve EVAL_MODEL=openai/gpt-5.4-mini
```

This is not official AA judge parity. Official parity still needs the Claude Opus 4.5 judge route used by Scale/AA.

## Current blockers to full benchmark

1. **SWE-Atlas official judge parity remains unresolved.** OpenRouter GPT-5.4 mini judge works for smoke, but official AA uses Claude Opus 4.5 judge. For local replica use, keep the chosen judge fixed and report it clearly.
2. **Damascus adapter is smoke-only.** It runs, but it uses a permissive local `true` verification command and relies on official verifiers after the agent exits. Before larger Damascus runs, it should be hardened with task-aware verification, better Q&A prompting, and ATIF/trajectory capture.
3. **Full run scale is large.** Official AA style is 963 trials per agent variant: DeepSWE 113×3 + Terminal 84×3 + SWE-Atlas 124×3. Use the fixed `quick`/`standard` sampled profiles for iteration.
4. **Provider limits can interrupt baselines.** Claude Code hit a session limit; Codex GPT-5.5 works through Nomadamas proxy but long tasks can still timeout.

## Next concrete implementation task

Harden the Damascus official-harness adapter before larger runs:

1. Add timeout-aware Damascus invocation so Terminal-Bench tasks do not become harness exceptions when the agent times out.
2. Replace the adapter's permissive `true` local verifier with task-aware safe checks when the harness exposes a usable test command.
3. Improve SWE-Atlas Q&A prompting/output extraction; current `damascus ask` path writes valid artifacts but scored 0/5 on the p5 subset.
4. Add trajectory/ATIF capture so failed official-harness trials can be analyzed without scraping stderr/stdout only.

After that, rerun p5 for all three components. Do not launch full 963-trial-per-agent runs until p5 has nonzero signal and no harness exceptions.
