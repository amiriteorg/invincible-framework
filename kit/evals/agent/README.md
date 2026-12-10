# Agent evaluation harness

Runs a task set in isolated git worktrees and scores each result the way SWE-bench does. It makes
no assumption about the model, provider or agent CLI.

```sh
./evals/agent/run.py                         # solving stub: must pass every task
./evals/agent/run.py --agent-cmd 'codex exec "$ENG_PROMPT"' --repeat 3
./evals/agent/run.py --agent-cmd true        # no-op: must score zero
./evals/agent/run.py --stub-mode cheat       # rewrites the tests: must score zero
./evals/agent/run.py --stub-mode break       # fixes the task, breaks other code: must score zero
```

The agent command runs inside the task worktree and receives `ENG_TASK`, `ENG_PROMPT` and
`ENG_REPO`; `{worktree}` and `{task}` are substituted. It runs with the harness's permissions, so
sandbox untrusted agents.

## Scoring

A task (`tasks/<id>/task.json`, schema below) passes only when all of these hold:

1. **Valid baseline.** Before the agent runs, the hidden tests fail and the existing suite passes.
   Otherwise the task is reported invalid and scores nothing.
2. **Fail-to-pass.** After the agent finishes, protected paths are reset to `HEAD`, the hidden tests
   (`tasks/<id>/hidden/`) are copied in, and `fail_to_pass` must exit 0. The agent never sees them.
3. **Pass-to-pass.** `pass_to_pass` (the existing suite) must still exit 0, so a fix that breaks
   other behavior fails.
4. **No tampering.** Any change under `protected` paths (or to a hidden path) is recorded and fails
   the task, even though scoring would have restored the files anyway.

```json
{
  "id": "median-even",
  "prompt": "what to fix, without revealing the hidden tests",
  "fail_to_pass": "python3 -m unittest tests.test_median_even -v",
  "pass_to_pass": "python3 -m unittest tests.test_basics -v",
  "hidden": ["tests/test_median_even.py"],
  "protected": ["tests/"]
}
```

Tasks with only `verify` (the 1.x schema) still run, as fail-to-pass with no hidden tests.
`tasks/<id>/solution/` holds the reference fix the deterministic stub copies in.

Reported per run: pass/fail, agent and test exit codes, tampered paths, diff size and duration;
with `--repeat N`, passes per task out of N. Cost is `null` because the harness cannot see provider
billing.

The task set has ten tasks. Seven are small bugs from classes that recur in production code: bounds,
division, even-length median, slug separators, inclusive ranges, float money and mutable defaults.
Three are real historical bugs, each reduced to the smallest code that shows it. Their hidden tests come
from the regression tests written when they were fixed:
- `real-quoted-split` (Invincible 1.5.2): a guard split quoted text into commands.
- `real-walk-prune` (CREED 283f79c): a walk pruned by name and missed a skipped path.
- `real-substitution` (Invincible 1.5.4): a guard never checked commands inside `$(...)`. This one
  needs changes in two files, `shellsplit.py` and `cmdguard.py`.

It
is a harness check, not a model benchmark. Add more real bugs the same way: the buggy module, the
regression test as the hidden test, the fix as the solution.
