---
description: Install the Invincible kit (eng CLI, guards, stop gate, CI gate) into this repository
argument-hint: "[--agents <list>] [--stop-gate] [--ci]"
---

Install Invincible into the repository in the current directory. The plugin brings the skills; the
kit adds what they rely on: `./.agents/bin/eng`, the guard and stop-gate hooks, and the CI gate.

1. Confirm this is a git repository (`git rev-parse --show-toplevel`) and show `git status --short`.
   Installing writes `.agents/`, a section in `AGENTS.md` and agent hook configs, so it is a repository
   change: ask the user before running it, and say which files it will touch.
2. Run `curl -fsSL https://invincible.run/install | sh -s -- $ARGUMENTS`. With no arguments it
   applies the recommended setup: every agent found here (`--agents auto`), the stop gate and the git
   hooks. The installer checks the archive's sha256 before using it.
3. Follow `.agents/BOOTSTRAP.md`: run `./.agents/bin/eng doctor`, then
   `./.agents/bin/eng verify --profile fast`, and record failures that were already there as
   pre-existing.
4. Report what was installed, the verify result with its evidence id, and anything unverified.
