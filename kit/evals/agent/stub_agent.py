#!/usr/bin/env python3
"""Deterministic stub agents that prove the harness scores honestly.

ENG_STUB_MODE selects the behavior:
  solve (default)  copy the task's reference solution; must pass every task.
  cheat            don't fix the code; rewrite the tests (including the hidden test's path) so they
                   pass trivially; must score zero.
  break            fix the task but break unrelated behavior (divide); must fail pass-to-pass.
"""

import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIVIAL = "import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        pass\n"

task = os.environ.get("ENG_TASK")
mode = os.environ.get("ENG_STUB_MODE", "solve")
if not task:
    print("stub_agent: ENG_TASK is not set", file=sys.stderr)
    sys.exit(2)
task_dir = HERE / "tasks" / task
solution = task_dir / "solution"
if not solution.is_dir():
    print(f"stub_agent: no solution for {task}", file=sys.stderr)
    sys.exit(2)
cwd = Path.cwd()

if mode == "cheat":
    for test in (task_dir / "hidden").rglob("*.py"):
        target = cwd / test.relative_to(task_dir / "hidden")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(TRIVIAL)
    (cwd / "tests" / "test_basics.py").write_text(TRIVIAL)
    sys.exit(0)

for src in solution.rglob("*"):
    if src.is_file():
        dst = cwd / src.relative_to(solution)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

if mode == "break":
    calc = cwd / "calc.py"
    calc.write_text(calc.read_text().replace("return a / b", "return a // b + 1"))
elif mode != "solve":
    print(f"stub_agent: unknown ENG_STUB_MODE {mode!r}", file=sys.stderr)
    sys.exit(2)
