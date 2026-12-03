#!/usr/bin/env bash
# Session-aware terminal 1.0x re-run for Claude combos on account B (aa_acct2).
# Loops: probe account; if not session-limited, run one rerun pass over
# opus48+sonnet45 terminal timeout tasks; else wait for reset.
cd /home/cheol/projects/onpremis_coding_agent
LOG=bench/aa_official/repeat_logs/claude_terminal_rerun.log
export AA_TERMINAL_AGENT_TIMEOUT_MULTIPLIER=1.0
export PYTHONPATH="$(pwd)"
TOK="$(cat ~/aa_acct2.token)"
remaining() {
python3 - <<'PY'
import json,pathlib
R={'agent_timeout','agent_nonzero_exit','agent_exception','monitor_interrupted'}
tot=0
for k in ('opus48','sonnet45'):
    for r in (1,2,3):
        t=pathlib.Path('bench/aa_official/results')/f'balanced48_r{r}_{k}_terminal_taxonomy.json'
        if t.exists():
            d=json.loads(t.read_text()); tot+=sum(1 for x in d['rows'] if (x.get('score') or 0)<1.0 and x.get('status') in R)
print(tot)
PY
}
while true; do
  rem=$(remaining 2>/dev/null)
  [ "$rem" = "0" ] && { echo "$(date -u +%FT%TZ) COMPLETE claude terminal rerun" >>"$LOG"; break; }
  p=$(timeout 90 env CLAUDE_CONFIG_DIR=/tmp/ctr-probe CLAUDE_FORCE_OAUTH=1 CLAUDE_CODE_OAUTH_TOKEN="$TOK" claude --print OK 2>&1 | head -c 140); rm -rf /tmp/ctr-probe
  if echo "$p" | grep -qiE "session limit|rate limit|too many requests|429"; then
    echo "$(date -u +%FT%TZ) LIMITED rem=$rem :: $p" >>"$LOG"; sleep 600; continue
  fi
  echo "$(date -u +%FT%TZ) PASS rem=$rem" >>"$LOG"
  AA_CLAUDE_OAUTH_TOKEN="$TOK" python3 bench/aa_official/rerun_terminal.py opus48 sonnet45 >> "$LOG" 2>&1
  sleep 30
done
