#!/usr/bin/env python3
"""Frontier-agent reference on the SAME SWE-bench instances: clone the repo @
base_commit, let the native agent (codex / claude) edit it from the issue, emit
the git diff. Evaluated by the same official swebench evaluator for apples-to-apples.

AGENT=codex|claude  MODEL=gpt-5.5|claude-opus-4-8|claude-sonnet-4-5
"""
import json, os, subprocess, tempfile, shutil

AGENT = os.environ.get("AGENT", "codex")
MODEL = os.environ.get("MODEL", "gpt-5.5")
OUT = os.environ.get("SWE_OUT", "/tmp/swe_preds_frontier.jsonl")
GOLD = os.environ.get("SWE_GOLD", "/tmp/swe_gold.json")


def run(cmd, cwd=None, timeout=900):
    return subprocess.run(cmd, cwd=cwd, timeout=timeout, capture_output=True, text=True,
                          env=dict(os.environ))


def agent_cmd(prompt):
    if AGENT == "codex":
        return ["codex", "exec", "--skip-git-repo-check",
                "--dangerously-bypass-approvals-and-sandbox", "-m", MODEL, prompt]
    if AGENT == "claude":
        return ["claude", "-p", "--model", MODEL, "--permission-mode", "bypassPermissions", prompt]
    raise ValueError(AGENT)


def main():
    insts = json.load(open(GOLD))
    preds = []
    for inst in insts:
        iid = inst["instance_id"]
        print(f"=== {iid} ({inst['repo']}) [{AGENT}/{MODEL}] ===", flush=True)
        work = tempfile.mkdtemp(prefix=f"swef-{iid}-")
        repo = os.path.join(work, "repo")
        try:
            run(["git", "clone", "--quiet", f"https://github.com/{inst['repo']}.git", repo], timeout=600)
            run(["git", "checkout", "-q", inst["base_commit"]], cwd=repo, timeout=120)
            run(["git", "config", "user.email", "a@b.c"], cwd=repo)
            run(["git", "config", "user.name", "d"], cwd=repo)
            prompt = ("Fix the following GitHub issue by editing the source code in this repository. "
                      "Make the minimal change needed. Do not edit tests.\n\nIssue:\n" + inst["problem_statement"][:8000])
            run(agent_cmd(prompt), cwd=repo, timeout=900)
            patch = run(["git", "diff"], cwd=repo, timeout=120).stdout
            print(f"  patch: {len(patch)} bytes", flush=True)
            preds.append({"instance_id": iid, "model_name_or_path": f"{AGENT}-{MODEL}", "model_patch": patch})
        except Exception as e:
            print("  ERROR", repr(e)[:200], flush=True)
            preds.append({"instance_id": iid, "model_name_or_path": f"{AGENT}-{MODEL}", "model_patch": ""})
        finally:
            shutil.rmtree(work, ignore_errors=True)
    with open(OUT, "w") as f:
        for p in preds:
            f.write(json.dumps(p) + "\n")
    print("wrote", OUT, "patches:", sum(1 for p in preds if p["model_patch"]))


if __name__ == "__main__":
    main()
