#!/usr/bin/env bash
# Per-account fable supervisor scoped to a single repeat (zero-overlap split).
# Args: LABEL TOKENFILE(or '-') REPEAT
cd /home/cheol/projects/onpremis_coding_agent
LABEL="$1"; TOKFILE="$2"; REPEAT="$3"
LOG="bench/aa_official/repeat_logs/fable_sup_${LABEL}.log"
tok(){ [ "$TOKFILE" != "-" ] && [ -f "$TOKFILE" ] && cat "$TOKFILE"; }
rem(){
python3 - "$REPEAT" <<PY
import json,subprocess,sys
rep=int(sys.argv[1])
d=json.loads(subprocess.run(["python3","bench/aa_official/run_repeats.py","status","--combo","fable","--repeat",str(rep)],capture_output=True,text=True).stdout)
print(sum(len(r['missingValidTasks']) for r in d['rows'] if r['comboKey']=='fable' and r['repeat']==rep))
PY
}
while true; do
  r=$(rem 2>/dev/null)
  if [ "$r" = "0" ]; then echo "$(date -u +%FT%TZ) COMPLETE fable r$REPEAT" >>"$LOG"; break; fi
  if pgrep -f "run-missing --combo fable --repeat $REPEAT " >/dev/null; then sleep 150; continue; fi
  T=$(tok)
  if [ -n "$T" ]; then
    p=$(timeout 90 env CLAUDE_CONFIG_DIR="/tmp/fp-$LABEL" CLAUDE_FORCE_OAUTH=1 CLAUDE_CODE_OAUTH_TOKEN="$T" claude --print OK 2>&1|head -c 140); rm -rf "/tmp/fp-$LABEL"
  else
    p=$(timeout 90 claude --print OK 2>&1|head -c 140)
  fi
  if echo "$p"|grep -qiE "session limit|rate limit|too many requests|429"; then echo "$(date -u +%FT%TZ) LIMITED fable r$REPEAT rem=$r :: $p" >>"$LOG"; sleep 600; continue; fi
  ts=$(date +%s); echo "$(date -u +%FT%TZ) LAUNCH fable r$REPEAT rem=$r" >>"$LOG"
  setsid nohup env ${T:+AA_CLAUDE_OAUTH_TOKEN=$T} python3 bench/aa_official/run_repeats.py run-missing --combo fable --repeat $REPEAT --chunk-size 6 --max-passes 1 --ignore-unfinished > "bench/aa_official/repeat_logs/fable_r${REPEAT}_${LABEL}_${ts}.out" 2>&1 </dev/null &
  sleep 300
done
