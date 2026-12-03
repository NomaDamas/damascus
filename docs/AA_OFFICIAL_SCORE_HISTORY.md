# Artificial Analysis Official Coding-Agent Score History

This file records official Artificial Analysis Coding Agent Index snapshots that were recovered from
this pane's Codex/gjc history. These are external AA scores, not local replica results.

## Sources

```text
source kind       timestamp / date            evidence
---------------   -------------------------   ------------------------------------------------------------
AA page snapshot  2026-07-17 18:02:38 KST     ~/.codex/sessions/2026/07/17/rollout-2026-07-17T14-50-59-019f6ea0-cd4b-76e1-96d1-8ea6bcb096f5.jsonl:641,644
user anchor       2026-06-24 00:30:33 KST     ~/.codex/history.jsonl:1012-1013
live recheck      2026-07-18 KST              https://artificialanalysis.ai/agents/coding-agents
```

The 2026-07-17 snapshot was captured by a Codex tool call that ran `curl -L -s
https://artificialanalysis.ai/agents/coding-agents` and printed the embedded structured data. The
page text in that captured output says the index was recently updated to `v1.1`.

The 2026-07-18 live recheck shows the same page now says `v1.2`, so the v1.1 rows below are retained
only as a historical anchor for old local comparisons.

## Official Snapshot - v1.1

Recovered from the 2026-07-17 Codex rollout evidence above.

```text
rank  agent / model                                      codingAgentsIndex
----  -------------------------------------------------  -----------------
1     Codex - GPT-5.6 Sol (max)                          0.8002272295405903
2     Claude Code - Fable 5 (max) (with fallback)        0.7731570275825561
3     Grok Build - Grok 4.5 (high)                       0.7637711373905511
4     Claude Code - Opus 4.8 (max)                       0.7253661427657621
5     Opencode - Muse Spark 1.1 (xhigh)                  0.685515598605579
6     Claude Code - GLM-5.2                              0.5794443281778464
7     Cursor CLI - Composer 2.5 Fast                     0.518225466975208
8     Claude Code - DeepSeek V4 Pro (high)               0.47392763342040917
9     Gemini CLI - Gemini 3.1 Pro (high)                 0.42654930401115004
```

## User-Stated Rounded Anchors

These were supplied in the pane before the exact v1.1 page snapshot was recovered. They are useful
for tracing older discussion, but the exact v1.1 values above should be preferred.

```text
agent / model                                mode       user-stated score
------------------------------------------   --------   -----------------
Claude Code + Fable 5                        max        77.0
Codex + GPT-5.5                              xhigh      76.0
Claude Code + Opus 4.8                       max        73.0
Codex + GPT-5.5                              medium     71.0
local prior + SOTA-testable anchor           n/a        71.7
```

## Current Live Snapshot - v1.2

Live recheck on 2026-07-18 KST from the official page. Keep this section fresh when using current AA
as a calibration target.

```text
rank  agent / model                                      codingAgentsIndex
----  -------------------------------------------------  -----------------
1     Codex - GPT-5.6 Sol (max)                          0.6101429311534935
2     Claude Code - Fable 5 (max) (with fallback)        0.5921621225646345
3     Grok Build - Grok 4.5 (high)                       0.578980299576931
4     Kimi Code CLI - Kimi K3                            0.5676547841834737
5     Claude Code - Opus 4.8 (max)                       0.5489572807585936
6     Opencode - Muse Spark 1.1 (xhigh)                  0.48703454484213826
7     Claude Code - GLM-5.2                              0.39906643416371723
8     Cursor CLI - Composer 2.5 Fast                     0.3375742183192941
9     Gemini CLI - Gemini 3.1 Pro (high)                 0.29173595723695644
10    Claude Code - DeepSeek V4 Pro (high)               0.2848303117358214
```

## Use Rules

- Do not mix official AA rows with local `balanced48` replica scores without labeling them.
- For calibration, use the current live snapshot unless reproducing an old discussion.
- For historical comparisons made before 2026-07-18, prefer the v1.1 exact snapshot over rounded
  user-stated anchors.
- If the official page changes again, append a new dated section instead of overwriting the older
  snapshots.
