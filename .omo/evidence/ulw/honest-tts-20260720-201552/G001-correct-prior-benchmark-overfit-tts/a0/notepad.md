# ULW notepad

Goal: honest TTS over opencode, no replay/hardcode, beat aa_mini9 v2 baseline 5/9 if achievable.


## Bootstrap
- Skills: omo:ulw-loop, omo:programming, ultrawork.
- Tier: HEAVY (benchmark optimization, external agent integration, user explicitly demanded correction).
- Criteria: C1 no replay/hardcode env in fresh combo; C2 compileall+pytest pass; C3 fresh aa_mini9 validTasks=9 score > 0.555556; C4 if not improved, report failed principles with task diagnostics.
- Stop: stop when honest fresh TTS beats v2, or after bounded generic strategies fail with evidence.

## Results
- v21_fresh fresh aa_mini9: 6/9 = 0.6666666666666666, validTasks=9.
- v2 baseline: 5/9 = 0.5555555555555556.
- Improvement: +1 task, +0.1111111111111111.
- Component deltas: terminal +1 (2/3 vs 1/3), deepswe 0 (2/3 vs 2/3), sweatlas 0 (2/3 vs 2/3).
- DeepSWE task swap: ipython failed->solved; kea solved->failed; returns solved->solved.
- Invalid excluded result: v20 replay 6/9, not counted.
