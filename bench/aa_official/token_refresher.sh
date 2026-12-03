#!/usr/bin/env bash
# Keeps ~/.claude/.credentials.json accessToken fresh so the AA harness (which
# injects the static token as CLAUDE_CODE_OAUTH_TOKEN) does not hit 401s mid-run.
LOG="${1:-bench/aa_official/repeat_logs/token_refresher.log}"
while true; do
  out=$(timeout 90 claude --print "reply with OK" 2>&1 | head -c 200)
  exp=$(python3 -c "import json;print(json.load(open('$HOME/.claude/.credentials.json'))['claudeAiOauth']['expiresAt'])" 2>/dev/null)
  echo "$(date -u +%FT%TZ) refresh: ${out:0:40} expiresAt=$exp" >> "$LOG"
  sleep 1500
done
