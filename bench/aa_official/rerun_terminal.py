#!/usr/bin/env python3
"""Re-run only NON-solved terminal tasks at 1.0x agent-timeout (AA-fidelity fix).
Solved-at-0.25x tasks stay solved (more time can't turn a pass into a fail),
so the merged result equals a clean full-time terminal run.
Usage: python3 rerun_terminal.py <combo> [<combo> ...]
"""
import sys, os
sys.path.insert(0, 'bench/aa_official')
os.environ.setdefault("AA_TERMINAL_AGENT_TIMEOUT_MULTIPLIER", "1.0")
os.environ["PYTHONPATH"] = os.getcwd()
from run_repeats import COMBOS, aggregate_component, run_component, REPEATS

def nonsolved_terminal(combo, repeat):
    res = aggregate_component(combo, repeat, "terminal")
    if not res:
        return []
    # Only re-run tasks the 0.25x limit could have HARMED: agent_timeout (cut off)
    # plus transient crashes. failed_verifier = agent self-terminated wrong and
    # would reproduce the same failure at 1.0x, so keep it (no wasteful re-run).
    import json, pathlib
    RERUN = {"agent_timeout", "agent_nonzero_exit", "agent_exception", "monitor_interrupted"}
    tax = pathlib.Path("bench/aa_official/results") / f"balanced48_r{repeat}_{combo.key}_terminal_taxonomy.json"
    d = json.loads(tax.read_text())
    return sorted(r["task"] for r in d.get("rows", []) if (r.get("score") or 0) < 1.0 and r.get("status") in RERUN)

def main():
    keys = sys.argv[1:] or ["codex55xhigh"]
    for k in keys:
        combo = COMBOS[k]
        for rep in REPEATS:
          try:
            tasks = nonsolved_terminal(combo, rep)
            if not tasks:
                print(f"{k} r{rep}: nothing to rerun", flush=True); continue
            print(f"{k} r{rep}: re-running {len(tasks)} non-solved terminal tasks at 1.0x", flush=True)
            # chunk to keep jobs manageable
            for i in range(0, len(tasks), 8):
                chunk = tasks[i:i+8]
                try:
                    rc = run_component(combo, rep, "terminal", only_tasks=chunk, retry=True)
                    if rc != 0:
                        print(f"  chunk rc={rc}", flush=True)
                except Exception as e:
                    # one bad/errored trial must not kill the whole queue
                    print(f"  chunk EXC {type(e).__name__}: {e}", flush=True)
            # re-aggregate this repeat's terminal taxonomy so the scoreboard reflects
            # the just-completed reruns (previously a no-op; results were left stale).
            res = aggregate_component(combo, rep, "terminal")
            if res:
                print(f"  {k} r{rep} terminal -> {res['score']:.3f} ({int(res['successes'])}/{res['validTasks']})", flush=True)
          except Exception as e:
            print(f"{k} r{rep}: EXC {type(e).__name__}: {e}", flush=True)
    print("done")

if __name__ == "__main__":
    raise SystemExit(main())
