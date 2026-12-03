# Next-Harness Playbook — making a weak LLM punch at frontier level

A distilled, evidence-based reference for building the **next** coding harness, based on everything
learned building & benchmarking **Damascus** (a verify-gated harness that folds many cheap-model
passes into frontier-grade code). Every claim here is backed by a real run on this machine — where a
number appears, it is measured, not aspirational. Read this before starting the next harness so you
inherit the wins, skip the dead ends, and attack the still-open problems directly.

Source docs this builds on: `docs/ARCHITECTURE.md`, `docs/STRATEGIES.md`, `docs/EVALUATION.md`,
`README.md`, and the `bench/` result sets (`bcb/`, `lcb/`, `crazy_glm/`).

---

## 0. The one-sentence thesis

> **Quality comes from the process, not the model.** Spend *inference and structure* (many cheap
> passes + deterministic machinery) instead of model size, and gate every acceptance on an
> **objective verifier** the model cannot talk its way past.

The headline evidence: on the 60-field `codex-local-hard-v6` set, a naive single-shot **gemma-3
scored 10/60**; the *same model inside the harness* reached **34–37/60**, within striking distance of
frontier agents (Codex/gpt-5.4-mini 42, Sonnet-4.5 40, Opus-4.8 39). The lift was **~3.5×, and it
came from the harness, not the model.**

---

## 1. Start from the right worker profile (this is the whole game)

Frontier harnesses (Claude Code, Codex) assume a **slow, expensive, very smart, huge-context** model
and build around one or two careful shots. Cheap/local/open models (Gemma, Qwen, GLM, gpt-oss,
DeepSeek) have the **opposite** profile:

| | Frontier model | Cheap/OSS model (our target) |
|---|---|---|
| Cleverness/shot | very high | slightly lower, **unreliable per call** |
| Context window | 200K, uses it well | narrow; **accuracy decays as context grows** |
| Speed & cost | slow, expensive | **astonishingly fast, 10×+ cheaper** |

**Design consequence — invert the playbook.** Do not ask the weak model to be smart once. Ask it to
be a fast, cheap *sample generator* and let deterministic machinery do the judging. Four subsystems
fall out of this inversion, and they are the load-bearing structure of any next harness:

1. **Context isolation & compression** — never hand a whole file/repo; hand the smallest slice.
2. **High-throughput generation** — cheap+fast means best-of-N (8/32/64) is affordable.
3. **Deterministic multi-stage filter** — triage dozens of candidates *fast, without an LLM*.
4. **Harness-owned goal tree** — the model submits a micro-patch to one leaf; it never owns the plan.

---

## 2. What actually worked — validated strategies (with measured deltas)

Keep these. They are the proven accuracy/throughput drivers.

| Strategy | What it does | Measured effect |
|---|---|---|
| **AST sub-file slicing** | give the model only the target `def` + dependency *signatures*, capped ~3.5K tokens | **+16 pts** (ablation, BigCodeBench-Hard) — a top-2 accuracy driver |
| **Recursive decomposition** | split a hard step into smaller verifiable sub-steps | **+16 pts** (ablation) — the other top-2 driver |
| **Best-of-N sampling** | N candidate edit-sets per leaf, concurrent | realizes the model's pass@N ceiling; core lever |
| **Objective verify gate** | accept only if build/check/lint pass in a throwaway sandbox | the forcing function; no self-certification |
| **Deterministic 3-stage filter** | `apply → syntax(tree-sitter) → contract` before any sandbox | rejects garbage in microseconds, no LLM; throughput + safety (test-tamper block) |
| **Two-track (even-spread) temperature** | lower half of N exploits `t`, upper half explores `explore_t` | fixed a bug where high-N piled hot samples and *regressed* |
| **Reflexion repair** | feed the failure log back, resample | turns near-misses into passes |
| **Sequential refinement** | repair includes the closest failing attempt + "diagnose the cause" | builds on nearest miss instead of resampling cold |
| **Confirm-winner re-verify** | re-verify the selected candidate in a fresh sandbox before commit | kills flaky single-pass selection; never commit an unconfirmed candidate |
| **Early-exit on first pass** | stop once one candidate clears the objective gate | big time/cost cut, no quality loss on objective gates |
| **Deterministic selection ladder** | fewest diagnostics → smallest diff → **LLM judge only as tie-break** | keep the LLM out of the decision wherever a deterministic signal exists |
| **pass@k measurement** | quantify whether a correct sample exists in the model's distribution | diagnostic that revealed the true walls (below) |

**Principle behind all of them:** *concentration over volume* (tiny context), *throughput over
cleverness* (many samples), *determinism over trust* (machine gates before any LLM judgment).

---

## 3. What was tested and **rejected** — negative results worth their weight in gold

These are the expensive lessons. Do **not** re-run these experiments in the next harness expecting a
different outcome unless the model landscape has changed.

| Rejected idea | Why it failed |
|---|---|
| **Reason-first / inline CoT prompt** | Regressed GLM 38%→25% and caused a stdin-wait hang. A one-line "think step by step" is *not* the lift — the feedback loop is. Reverted. |
| **Bigger model (Nemotron-3-Ultra-550B)** | *Worse* than gemma-4-31b (38% vs 62%): slow, timeout-prone. **Bigger ≠ better** for this harness. |
| **Ensemble with a weak/slow member** | Dragged the pool *below* the best single model — round-robin wastes budget on the weak member. Ensembles help **only** with complementary, comparably-strong members. |
| **Raising N past ~8 (on these sets)** | Plateaus. Residual failures are `pass@64=0` — no sample is ever correct, so more N cannot help. N raises reliability on `p>0` problems; it never crosses `p=0`. |
| **MoA (mixture-of-agents) draft fusion** | Fusing diverse model drafts behind the gate **regressed to 18/60** vs 32–34 for the single-model self-verify path. Kept in the codebase but **off by default**. |

---

## 4. The newest experimental lanes (built on top of the Fold Loop)

These were the "make a weak model act stronger" devices explored most recently. All are **opt-in,
disabled by default** (`src/config.rs`: `aggregate=false`, `code_exec=false`, `code_exec_first=false`;
`self_verify=true`). Honest results below are from `crazy_glm` (60-field `codex-local-hard-v6`,
gemma-3, **no answer-key gate**).

### 4a. Code-exec solver lane — `scaling.code_exec` / `scaling.code_exec_first` (the promising one)
- **Mechanism**: for a single-file leaf, the model writes a *small Python helper that prints the
  complete corrected target file*. The printed output becomes a normal full-file candidate and must
  pass the **same objective verifier** as any edit. `code_exec_first` makes it a **router fast-path**:
  try the code-exec candidate *before* the edit-draft loop; if it verifies, commit immediately, else
  fall through to the normal loop.
- **Result**: honest self-verify **32/60 → 34/60** (net **+2**). Recovered `python_slices`,
  `json_patch_error`, `roman_numerals`, `url_resolved`; regressed two fields. "Direction has value
  but is not yet frontier-level."
- **Verdict**: **keep and develop.** This is the most promising net-positive new lever — it lets the
  model *compute* an answer instead of *hand-editing* it, which suits weak models on computational
  tasks. The best honest score (34) came from this router.

### 4b. Self-verify (honest mode) — `scaling.self_verify` (default ON)
- **Mechanism**: the harness must **synthesize its own check** instead of borrowing an answer-key /
  `score.py` gate. Forces the harness to stand on its own verification, not on a leaked oracle.
- **Result / the key discipline it exposed — "gate inflation"**: same task, three gates:
  - oracle-gated (answer key as the test): **42/60**
  - blind reimplementation: **37–38/60**
  - honest self-verify (synthesizes its own check): **32–34/60**
  - The 42→34 gap is *the harness grading itself with the answer key*. **Always report the honest
    number.** A benchmark that lets the harness peek at the oracle overstates capability by ~8–10 pts.
- **Verdict**: **non-negotiable discipline.** Keep self-verify on; keep the oracle out of the
  worktree while solving (`score.py` is hidden during honest runs).

### 4c. MoA draft fusion — `scaling.aggregate` (default OFF) — see §3; regressed, kept only as opt-in.

### 4d. Cheap→escalate router (designed, deferred)
- Sound in general, but **deferred because there was nothing stronger to escalate to**: no allowed
  open model beat gemma-4-31b (the 550B was *worse*). Add this **only when a genuinely stronger tier
  exists**; do not refactor a working harness for zero gain. (The `code_exec_first` router is a
  *different-lane* fast-path, not a model-tier escalation.)

**Safety gates that had to be added for the code-exec lane** (bake these in from day one if you allow
model-generated execution):
- **opt-in only**, documented as a *local-code-execution* lane, **not a security sandbox**.
- generated Python bounded by a **10s timeout** and a **cleared environment**.
- **temp-dir cleanup on timeout** (no leaks).
- `code_exec_first` winners must pass the **same confirmation re-verify** as normal candidates.
- **hide the grader** (`score.py`) from the worktree during honest solving.
- record **per-field return codes** in stage rows (don't let the last field's code masquerade as the
  stage status) — a *measurement-honesty* fix as much as a safety one.

---

## 5. The hard walls the harness cannot break (know these before you over-invest)

Test-time scaling raises the **floor on solvable tasks**; it cannot manufacture a capability the model
doesn't have. Measured walls:

1. **`pass@k=0` problems (genuinely hard reasoning).** On LiveCodeBench hard-ARC, **every** open
   model scored **0/4** at n=8; only Codex (4/4) and Opus (1/4) solved any. If the model never emits
   a correct candidate, the verifier has nothing to select. **More N does nothing.** This is a
   *model-capability* wall, not a harness gap.
2. **Repo-scale / agentic tasks (SWE-bench class).** Damascus targets `file::symbol` leaves and has
   **no code-search / localization** subsystem — it cannot find *where* to edit in a large unfamiliar
   repo. This needs a **new retrieval/navigation subsystem**, not a tuning knob. *(This is the single
   biggest missing piece and the highest-value thing to build next — see §7.)*
3. **"Frontier" is not one target.** Codex-5.5 (100%) vs Opus-4.8 (62%) on LiveCodeBench is a 38-pt
   spread. "Reach frontier" must name *which* frontier. Near-parity with the *weaker* frontier on
   *bounded* tasks is already real; parity with the *strongest* on the hardest tasks is not, with
   today's open models.
4. **Selection-reliability ceiling under flaky tests.** With nondeterministic tests, high-N can
   *select* a lucky single-pass candidate that then fails. Mitigated (not eliminated) by
   confirm-winner re-verify; the residual is intrinsic test nondeterminism, addressable only by
   multi-run/statistical gating.

**Rule of thumb:** if `pass@64 = 0`, stop adding harness. The lever is now *model-side* (a stronger
allowed model) or *a general decomposition that provably raises p* — an open research problem, not a
knob.

---

## 6. Measurement discipline (the harness is only as honest as its benchmark)

The project's benchmarks got progressively *harder on purpose* because easy sets hid the truth. Bake
this discipline into the next harness's eval from the start:

- **Reject ceiling-effect benchmarks.** aider-polyglot was abandoned: Opus solved the *hard* Python
  set 10/10 — memorized katas can't discriminate at the top.
- **Pick sets that spread even the frontier.** LiveCodeBench (recent, low-contamination AtCoder)
  separated Codex 100% from Opus 62% — only then can you trust relative rankings.
- **Always run ablations.** "It's 83%" is meaningless; "slicing = +16, decomposition = +16, filter =
  0 on accuracy (its value is throughput/safety)" is actionable. **Ablate every subsystem.**
- **Report the honest gate, expose gate inflation** (§4b): oracle-gated 42 vs honest 34 — publish the
  34.
- **Cheating guards.** Enforce the test file is byte-identical after the agent runs (test-tamper
  block lives in the deterministic filter's contract stage, and in the benchmark driver).
- **Small-sample humility.** On an 8-task set, a "stronger" model under-performing a weaker one is
  more likely routing/format variance than a real ranking. State the caveat.

---

## 7. Forward-looking priorities for the next harness (ranked)

What to build, in value order, given everything above:

1. **A retrieval / localization subsystem (highest value).** This is the one wall that is a *missing
   subsystem*, not a model limit. To touch repo-scale (SWE-bench-class) tasks you must find *where*
   to edit before the Fold Loop can run. Candidates: symbol-graph + embedding retrieval feeding the
   `plan_leaf` step, an LSP-driven navigator, or an agentic search sub-loop that is itself
   verify-gated. **Build this first.**
2. **Develop the code-exec lane** (§4a) — the only net-positive *new* lever. Extend "model writes a
   program that produces the answer" beyond single-file leaves; it suits weak models on computational
   tasks where editing is fragile but computing is robust. Keep the 10s/cleared-env/re-verify safety.
3. **LSP-diagnostic feedback tool** (deferred, high value). OpenCode's edge is a tight
   compiler-feedback loop. Today the user `verify` command surfaces compiler output into repair; a
   first-class LSP diagnostics tool would tighten it. Bigger build, worth it.
4. **Stronger objective gate via test-generation** — general, but can reject correct solutions;
   medium value, needs care (pair with confirm-winner so a bad generated test can't silently veto).
5. **Cascade/model-router** — only if a **genuinely stronger allowed open model** appears. Wiring is
   sound; today there's nothing to escalate to. Revisit when the model tier changes, not before.
6. **A general (non-overfitting) hard-decomposition method** — the only harness lever that could cross
   a `pass@0` wall. A per-problem version is forbidden (overfitting); a *generic* one is an open
   research problem. High-risk, high-reward research track, not a product task.

**Anti-goals (do not do these):** per-benchmark tuning or peeking at test internals (overfitting is
the cardinal sin); one-line "reason first" prompt hacks; bigger-model-for-its-own-sake; ensembles
with a weak/slow member; raising N when `pass@k=0`; MoA fusion on-by-default.

---

## 8. Reusable config surface (knobs that mattered)

From `damascus.toml` / `src/config.rs` — the levers a next harness should expose, and the defaults
that were actually validated:

```toml
[scaling]
candidates = 8            # best-of-N; 8 is the sweet spot on these sets, raise to 16/32 only if pass@k>0
repair_rounds = 2         # reflexion retries when nothing passes
max_recursion = 2         # how deep a hard leaf may be re-decomposed
max_steps = 40            # global runaway guard
temperature = 0.3         # focus-track base
temperature_step = 0.2    # focus-track ramp
explore_temperature = 0.9 # explore-track (the diverse half) — two-track fixes high-N hot-pile regression
concurrency = 8           # requests in flight; the throughput knob

# experimental lanes — all OPT-IN (validated defaults):
aggregate = false         # MoA fusion: regressed, keep off
code_exec = false         # model-generated Python execution lane (NOT a security sandbox)
code_exec_first = false   # router fast-path: try code-exec candidate before the edit loop
self_verify = true        # honest mode: harness synthesizes its own check (keep ON)

[verify]                  # the forcing functions — the whole point; set per stack
build = "cargo build"
test  = "cargo test"
lint  = "cargo clippy -- -D warnings"
timeout_secs = 600
```

Slice budget: **~3.5K tokens** (`DEFAULT_MAX_CHARS`) — small referenced types inlined in full, large
ones reduced to `signature { … }`. Context concentration is a top-2 accuracy driver; do not inflate
this.

---

## 9. The module shape that paid off (MECE, worth reusing)

`provider` (OpenAI-compatible + mock) · `config` (roles/scaling/verify) · `ast` (tree-sitter:
detect/syntax-check/symbol-extract) · `slice` (RepoIndex + dependency-signature slicing) · `edits`
(search/replace blocks — **not fragile unified diffs**) · `filter` (apply→syntax→contract) · `tree`
(leaf plan + Contract) · `sandbox` (throwaway per-candidate copies) · `verify` (objective gate) ·
`generate` (two-track concurrent best-of-N) · `select` (diagnostics→diff→judge) · `plan` (task→atoms)
· `orchestrator` (the Fold Loop; owns budgets + changed-file ledger) · `ledger` (durable run state) ·
`ui` (funnel). Keep the **model out of the plan**: it only ever submits a micro-patch for one leaf,
and only a patch that provably parses, honors its contract, builds, and passes tests is merged.

---

## 10. TL;DR for the next build

- **Invert the playbook** for the cheap/fast/narrow worker: tiny context, many samples, deterministic
  gates, harness-owned plan.
- **The proven accuracy engine** = AST slicing (+16) + recursive decomposition (+16) + best-of-N
  behind an objective verifier. Everything else is throughput, safety, or reliability polish.
- **The best new lever** = the code-exec solver/router (34/60 honest, the top honest score). Develop it.
- **The biggest missing subsystem** = retrieval/localization for repo-scale tasks. Build it first.
- **The unbreakable wall** = `pass@k=0` reasoning problems. No harness trick crosses it; it's
  model-side.
- **Be honest**: ablate everything, expose gate inflation (oracle 42 vs honest 34), never overfit to
  a benchmark.

*Naive gemma 10 → harnessed 34–37, against a 39–42 frontier. The structure did that. Build the
structure.*
