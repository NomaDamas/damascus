#!/usr/bin/env bash
# Runs the Claude AA-replica re-run only while NOT session-limited.
# Auto-resumes after each max-plan session-limit reset. Bounded passes avoid
# burning retries during a limit window.
cd /home/cheol/projects/onpremis_coding_agent
LOG=bench/aa_official/repeat_logs/supervisor.log
remaining() {
  python3 - <<'PY'
import json,subprocess
d=json.loads(subprocess.run(["python3","bench/aa_official/run_repeats.py","status","--combo","sonnet45","--combo","opus48"],capture_output=True,text=True).stdout)
print(sum(len(r['missingValidTasks']) for r in d['rows']))
PY
}
while true; do
  rem=$(remaining 2>/dev/null)
  if [ "$rem" = "0" ]; then echo "$(date -u +%FT%TZ) COMPLETE remaining=0; supervisor exit" >>$LOG; break; fi
  if pgrep -f 'run_repeats.py run-missing' >/dev/null; then sleep 180; continue; fi
  probe=$(timeout 90 claude --print "reply with OK" 2>&1 | head -c 140)
  if echo "$probe" | grep -qiE "session limit|rate limit|too many requests|429"; then
    echo "$(date -u +%FT%TZ) LIMITED remaining=$rem :: ${probe}" >>$LOG
    sleep 600; continue
  fi
  ts=$(date +%s)
  echo "$(date -u +%FT%TZ) LAUNCH remaining=$rem token_ok" >>$LOG
  setsid nohup python3 bench/aa_official/run_repeats.py run-missing --combo sonnet45 --combo opus48 --chunk-size 6 --max-passes 1 --ignore-unfinished > bench/aa_official/repeat_logs/claude_rerun_sup_${ts}.out 2>&1 < /dev/null &
  sleep 300
done
