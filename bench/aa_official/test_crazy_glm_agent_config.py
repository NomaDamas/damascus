from __future__ import annotations


def test_code_task_command_uses_fair_defaults_and_exports_patch() -> None:
    from bench.aa_official.crazy_glm_agent_config import build_code_task_command

    cmd = build_code_task_command("fix it")

    assert "--effort max" in cmd
    assert "--max-tokens 8192" in cmd
    assert "--max-steps 64" in cmd
    assert "--tool-timeout-seconds 120" in cmd
    assert "--verify-command" in cmd
    assert "cargo test --quiet --no-run" in cmd
    assert "go test ./... -run" in cmd
    assert "npm run -s build --if-present" in cmd
    assert "cp -a /app/. /tmp/crazy-glm-app-before/" in cmd
    assert "git -C /app rev-parse HEAD > /tmp/crazy-glm-base-head" in cmd
    assert "mkdir -p /logs/artifacts" in cmd
    assert "crazy-glm-initial-untracked" in cmd
    assert "crazy-glm-current-untracked" in cmd
    assert "crazy-glm-new-untracked" in cmd
    assert "*.py|*.pyi|*.rs|*.go|*.js" in cmd
    assert "wc -c < \"/app/$path\"" in cmd
    assert "[ \"$size\" -le 1048576 ]" in cmd
    assert "git -C /app add -N -- \"$path\"" in cmd
    assert "git_base=$(cat /tmp/crazy-glm-base-head" in cmd
    assert "git -C /app diff --binary \"$git_base\" -- ." in cmd
    assert "':(exclude).cache/**'" in cmd
    assert "':(exclude).crazy-glm/**'" in cmd
    assert "':(exclude)**/*.aux'" in cmd
    assert "':(exclude)**/*.log'" in cmd
    assert "*/__pycache__/*" in cmd
    assert "git -C /app add -u" in cmd
    assert "git -C /app commit -q --no-verify -m 'Crazy GLM benchmark submission'" in cmd
    assert "diff -ruN --exclude=.git --exclude=.cache --exclude=.crazy-glm" in cmd
    assert "--exclude=*.aux" in cmd
    assert "--exclude=*.log" in cmd


def test_patch_export_includes_commits_after_snapshot() -> None:
    from bench.aa_official.crazy_glm_agent_config import _patch_artifact_command

    cmd = _patch_artifact_command()

    assert "git_base=$(cat /tmp/crazy-glm-base-head" in cmd
    assert "git -C /app diff --binary \"$git_base\" -- ." in cmd
    assert "git -C /app diff --binary -- ." not in cmd

def test_patch_export_rejects_generated_artifacts() -> None:
    from bench.aa_official.crazy_glm_agent_config import build_code_task_command

    cmd = build_code_task_command("fix it")

    assert "*.aux|*.log|*.out|*.pdf|*.dvi" not in cmd
    assert "':(exclude)**/*.aux'" in cmd
    assert "':(exclude)**/*.log'" in cmd
    assert "--exclude=*.aux" in cmd
    assert "--exclude=*.log" in cmd


def test_qna_task_command_keeps_answer_contract() -> None:
    from bench.aa_official.crazy_glm_agent_config import build_qna_task_command

    cmd = build_qna_task_command("answer only")

    assert "--answer-out /logs/agent/answer.raw" in cmd
    assert "--verify-command" not in cmd
    assert "Path('/logs/agent/answer.txt').write_text" in cmd
    assert "<<FINAL_ANSWER>>" in cmd
