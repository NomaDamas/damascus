# Local AA-like coding-agent evaluation

This repository cannot claim official Artificial Analysis Coding Agent Index scores locally. It can run an AA-like evaluation with the same three capability families and, where feasible, the official public harnesses.

## Official components and local parity

| AA component | Official shape | Local path | Parity judgement |
|---|---:|---|---|
| DeepSWE | 113 tasks × 3 repeats, code patches, program verifiers | `datacurve-ai/deep-swe` + `datacurve-pier` | High if the exact DeepSWE commit, Pier version, mini-swe-agent config, timeouts, and model route are pinned. Docker vs Modal can still affect timeouts. |
| Terminal-Bench 2.0 | 84 of 89 tasks × 3 repeats, terminal tasks, tests | `harbor run --dataset terminal-bench@2.0` | High. The remaining gap is AA's exact 5-task exclusion list plus infra/timeouts. |
| SWE-Atlas-QnA | 124 tasks × 3 repeats, open answers, Claude Opus 4.5 rubric judge | `scaleapi/SWE-Atlas` / `ScaleAI/SWE-Atlas-QnA` | Medium-high. Prompts, Docker images, rubrics are public; exact score parity depends on judge model/version/endpoint/retry behavior. |

## Repo-native smoke/pilot runner

`bench/aa_proxy.py` provides a cheap local proxy for adapter and regression testing:

```bash
python3 bench/aa_proxy.py plan
python3 bench/aa_proxy.py smoke \
  --configs damascus:n4,codexmini,opus48,sonnet45 \
  --per-component 1 \
  --out bench/aa_proxy/results/smoke.jsonl
python3 bench/aa_proxy.py summarize bench/aa_proxy/results/smoke.jsonl
```

The smoke runner deliberately mirrors the AA families rather than the official task pools:

- `implementation`: small hidden-test programming tasks, analogous to DeepSWE's patch/verifier axis but much smaller.
- `terminal`: safe local file/terminal tasks from `bench/terminal/tasks.json`, analogous to Terminal-Bench.
- `qna`: read-only repository questions with simple deterministic rubric keywords, analogous to SWE-Atlas-QnA.

This smoke score is not an official AA score. It verifies that an agent can operate through the three surfaces without oracle access and that result aggregation works.

Executable smoke checks compute expected values inside harness-side verifiers rather than writing static answer keys into the agent prompt. Q&A runs from a scrubbed temporary checkout so the agent cannot inspect `bench/aa_proxy.py`, local rubrics, or prior result artifacts.

## Full local AA-like execution plan

### Terminal-Bench 2.0

```bash
uv tool install harbor
harbor run --dataset terminal-bench@2.0 \
  --agent <agent> \
  --model <model> \
  --n-concurrent <N>
```

For AA-style reporting, run 3 repeats and restrict to the 84 tasks AA evaluates once the exact exclusion list is pinned.

### DeepSWE

```bash
git clone https://github.com/datacurve-ai/deep-swe
uv tool install datacurve-pier
pier run -p deep-swe/tasks \
  --agent mini-swe-agent \
  --model <provider/model> \
  --env docker
```

For parity, record the DeepSWE commit, Pier version, agent config, timeout, network policy, model route, and 3 repeat seeds.

### SWE-Atlas-QnA

```bash
git clone https://github.com/scaleapi/SWE-Atlas
# configure Harbor/Modal or Docker, answer agent, and rubric judge env
export OPENAI_API_KEY=<judge-key>
export OPENAI_API_BASE=<judge-endpoint>
```

Use `data/qa` and the repository's `run_config/` examples. Treat results as judge-version scoped because the grader is an LLM judge, not a deterministic program verifier.

## Aggregation

For an AA-like index:

```text
component_score = pass@1 over tasks/repeats
index = mean(DeepSWE, Terminal-Bench, SWE-Atlas-QnA)
efficiency = pooled mean wall-clock seconds per task
```

Report component scores separately. Do not use a single composite score to hide failures in one task family.
