#!/bin/sh
# Kit verification: syntax, unit/integration tests, optional linters, control eval.
set -eu
cd "$(dirname "$0")/.."

echo "== python syntax"
# Every Python file in the kit must parse with warnings as errors (deprecated escapes included).
python3 -W error -c '
import ast, pathlib, sys
bad = []
for p in pathlib.Path(".").rglob("*.py"):
    try:
        ast.parse(p.read_text(encoding="utf-8"), str(p))
    except (SyntaxError, SyntaxWarning) as exc:
        bad.append(f"{p}: {exc}")
print("\n".join(bad) or "all kit Python files parse cleanly")
sys.exit(1 if bad else 0)
'
python3 -m py_compile lib/eng.py agent-hooks/guard.py agent-hooks/claude-guard.py tests/test_eng.py tests/test_claude_guard.py tests/test_guard.py evals/run.py evals/agent/run.py evals/agent/stub_agent.py

echo "== unit and integration tests"
python3 -m unittest discover -s tests -t . -v

echo "== shellcheck"
if command -v shellcheck >/dev/null 2>&1; then
  shellcheck install.sh bin/eng hooks/pre-commit hooks/pre-push
else
  echo "skip: shellcheck not installed"
fi

echo "== actionlint"
if command -v actionlint >/dev/null 2>&1; then
  actionlint ci/agent-verify.yml ci/release-attest.yml
else
  echo "skip: actionlint not installed"
fi

echo "== semgrep config validation"
if command -v semgrep >/dev/null 2>&1; then
  semgrep scan --validate --config configs/semgrep.yml >/dev/null
else
  echo "skip: semgrep not installed"
fi

echo "== control evaluation"
./evals/run.py

echo "== agent harness (deterministic stub)"
./evals/agent/run.py

# Each dishonest agent must score exactly zero: doing nothing, rewriting the tests, or fixing the
# task while breaking existing behavior.
for agent in "--agent-cmd true" "--stub-mode cheat" "--stub-mode break"; do
  echo "== agent harness ($agent must score zero)"
  # shellcheck disable=SC2086
  out=$(./evals/agent/run.py $agent 2>&1) && { echo "$out"; echo "FAIL: $agent passed"; exit 1; }
  echo "$out" | grep -q " 0/[0-9]* passed" || { echo "$out"; echo "FAIL: $agent scored above zero"; exit 1; }
  echo "ok: $agent scored zero"
done
