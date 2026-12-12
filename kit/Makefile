.PHONY: check test eval lint install

check: test

test:
	./tests/run.sh

eval:
	./evals/run.py

lint:
	python3 -m py_compile lib/eng.py agent-hooks/guard.py agent-hooks/claude-guard.py tests/test_eng.py tests/test_claude_guard.py tests/test_guard.py evals/run.py evals/agent/run.py evals/agent/stub_agent.py evals/triggers/run.py
	shellcheck install.sh bin/eng hooks/pre-commit hooks/pre-push
	actionlint ci/agent-verify.yml ci/release-attest.yml

install:
	@echo "usage: ./install.sh --target <repo> [--hooks] [--ci] [--claude-guard]"
