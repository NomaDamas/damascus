#!/usr/bin/env bash
cd /home/cheol/projects/onpremis_coding_agent
export OPENROUTER_API_KEY="$(cat ~/aa_openrouter.token)"
export PYTHONPATH="$(pwd)"
exec python3 bench/aa_official/run_repeats.py run-missing --combo "$1" --chunk-size 6 --max-passes 2 --ignore-unfinished
