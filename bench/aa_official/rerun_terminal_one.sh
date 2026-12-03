#!/usr/bin/env bash
cd /home/cheol/projects/onpremis_coding_agent
export AA_TERMINAL_AGENT_TIMEOUT_MULTIPLIER=1.0
export PYTHONPATH="$(pwd)"
export OPENROUTER_API_KEY="$(cat ~/aa_openrouter.token 2>/dev/null)"
exec python3 bench/aa_official/rerun_terminal.py "$1"
