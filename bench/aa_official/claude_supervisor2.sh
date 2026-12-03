#!/usr/bin/env bash
# Per-account/per-combo supervisor. Args: LABEL COMBO [TOKEN_FILE]
# Launches run-missing only when that account is NOT session-limited.
cd /home/cheol/projects/onpremis_coding_agent
LABEL="$1"; COMBO="$2"; TOKFILE="${3:-}"
LOG="bench/aa_official/repeat_logs/supervisor_${LABEL}.log"
tok() { [ -n "$TOKFILE" ] && [ -f "$TOKFILE" ] && cat "$TOKFILE"; }
rem() {
python3 - "$COMBO" <<'PY'
import json,subprocess,sys
c=sys.argv[1]
d=json.loads(subprocess.run(["python3","bench/aa_official/run_repeats.py","status","--combo",c],capture_output=True,text=True).stdout)
print(sum(len(r['missingValidTasks']) for r in d['rows'] if r['comboKey']==c))
PY
}
while true; do
  r=$(rem 2>/dev/null)
  if [ "$r" = "0" ]; then echo "$(date -u +%FT%TZ) COMPLETE $COMBO" >>"$LOG"; break; fi
  if pgrep -f "run_repeats.py run-missing --combo $COMBO --chunk" >/dev/null; then sleep 180; continue; fi
  T=$(tok)
  if [ -n "$T" ]; then
    p=$(timeout 90 env CLAUDE_CONFIG_DIR="/tmp/probe-$LABEL" CLAUDE_FORCE_OAUTH=1 CLAUDE_CODE_OAUTH_TOKEN="$T" claude --print "OK" 2>&1 | head -c 140); rm -rf "/tmp/probe-$LABEL"
  else
    p=$(timeout 90 claude --print "OK" 2>&1 | head -c 140)
  fi
  if echo "$p" | grep -qiE "session limit|rate limit|too many requests|429"; then
    echo "$(date -u +%FT%TZ) LIMITED $COMBO rem=$r :: $p" >>"$LOG"; sleep 600; continue
  fi
  ts=$(date +%s)
  echo "$(date -u +%FT%TZ) LAUNCH $COMBO rem=$r" >>"$LOG"
  setsid nohup env ${T:+AA_CLAUDE_OAUTH_TOKEN=$T} python3 bench/aa_official/run_repeats.py run-missing --combo "$COMBO" --chunk-size 6 --max-passes 1 --ignore-unfinished > "bench/aa_official/repeat_logs/rerun_${LABEL}_${ts}.out" 2>&1 </dev/null &
  sleep 300
done
