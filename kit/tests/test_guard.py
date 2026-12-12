"""Pins agent-hooks/guard.py across harness payload shapes and output protocols."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

HOOKS = Path(__file__).resolve().parents[1] / "agent-hooks"
GUARD = HOOKS / "guard.py"
EVIDENCE_FILE = "/".join([".agents", "evidence", "run.json"])


def call(payload, harness, env=None, raw=None):
    merged = {k: v for k, v in os.environ.items() if not k.startswith("INVINCIBLE_GUARD")}
    merged.update(env or {})
    return subprocess.run([sys.executable, str(GUARD), "--harness", harness],
                          input=raw if raw is not None else json.dumps(payload),
                          capture_output=True, text=True, env=merged)


class ExitCodeHarnessTests(unittest.TestCase):
    """codex, gemini, goose, cursor, generic: deny is exit 2 with the reason on stderr."""

    def assertDenied(self, payload, harness):
        res = call(payload, harness)
        self.assertEqual(res.returncode, 2, (payload, res.stderr))
        self.assertIn("Invincible guard:", res.stderr)
        self.assertEqual(res.stdout, "", "stdout must stay clean for harnesses that parse it as JSON")

    def assertAllowed(self, payload, harness):
        res = call(payload, harness)
        self.assertEqual((res.returncode, res.stdout, res.stderr), (0, "", ""), payload)

    def test_codex_shell_command_as_list(self):
        self.assertDenied({"tool_name": "shell", "tool_input": {"command": ["git", "add", "-A"]}}, "codex")
        self.assertAllowed({"tool_name": "shell", "tool_input": {"command": ["git", "add", "src/a.py"]}}, "codex")

    def test_codex_apply_patch_into_evidence(self):
        patch = f"*** Begin Patch\n*** Add File: {EVIDENCE_FILE}\n+{{}}\n*** End Patch\n"
        self.assertDenied({"tool_name": "apply_patch", "tool_input": {"input": patch}}, "codex")
        self.assertDenied({"tool_name": "shell", "tool_input": {"command": ["apply_patch", patch]}}, "codex")
        ok = "*** Begin Patch\n*** Update File: src/a.py\n@@\n-x\n+y\n*** End Patch\n"
        self.assertAllowed({"tool_name": "apply_patch", "tool_input": {"input": ok}}, "codex")

    def test_codex_patch_without_the_word_apply_patch(self):
        # Codex sends the patch body itself as tool_input.command (amity#23 review).
        cfg = "*** Begin Patch\n*** Update File: .agents/engineering.json\n@@\n-a\n+b\n*** End Patch\n"
        self.assertDenied({"tool_name": "apply_patch", "tool_input": {"command": cfg}}, "codex")  # ask -> deny
        res = call({"tool_name": "apply_patch", "tool_input": {"command": cfg}}, "codex",
                   env={**os.environ, "INVINCIBLE_GUARD_ASK": "allow"})
        self.assertEqual(res.returncode, 0, res.stderr)
        ev = f"*** Begin Patch\n*** Add File: {EVIDENCE_FILE}\n+{{}}\n*** End Patch\n"
        self.assertDenied({"tool_name": "apply_patch", "tool_input": {"command": ev}}, "codex")

    def test_the_word_apply_patch_does_not_disable_shell_checks(self):
        self.assertDenied({"tool_name": "run_shell_command", "tool_input": {"command": "echo apply_patch; git add -A"}}, "gemini")
        heredoc = f"apply_patch <<'EOF'\n*** Begin Patch\n*** Update File: src/a.py\n@@\n-x\n+y\n*** End Patch\nEOF\ngit add -A"
        self.assertDenied({"tool_name": "shell", "tool_input": {"command": heredoc}}, "codex")

    def test_gemini_shell_and_write(self):
        self.assertDenied({"tool_name": "run_shell_command", "tool_input": {"command": "git commit --no-verify -m x"}}, "gemini")
        self.assertDenied({"tool_name": "write_file", "tool_input": {"file_path": EVIDENCE_FILE, "content": "{}"}}, "gemini")
        self.assertAllowed({"tool_name": "read_file", "tool_input": {"absolute_path": EVIDENCE_FILE}}, "gemini")
        self.assertAllowed({"tool_name": "run_shell_command", "tool_input": {"command": "ls"}}, "gemini")

    def test_goose_and_cursor_generic_shapes(self):
        self.assertDenied({"tool": "developer__shell", "arguments": {"command": "git push --no-verify"}}, "goose")
        self.assertDenied({"toolName": "terminal", "toolInput": json.dumps({"command": "git add ."})}, "cursor")
        self.assertDenied({"command": "git add --all"}, "generic")

    def test_ask_becomes_deny_unless_allowed(self):
        payload = {"tool_name": "shell", "tool_input": {"command": "git reset --hard HEAD~1"}}
        res = call(payload, "codex")
        self.assertEqual(res.returncode, 2)
        self.assertIn("ask the user", res.stderr)
        self.assertEqual(call(payload, "codex", {"INVINCIBLE_GUARD_ASK": "allow"}).returncode, 0)

    def test_fallback_evidence_dir_is_protected(self):
        self.assertDenied({"tool_name": "write_file", "tool_input": {"file_path": ".eng-evidence/x.json"}}, "gemini")
        self.assertDenied({"tool_name": "shell", "tool_input": {"command": "rm -rf .eng-evidence"}}, "codex")

    def test_fail_open_by_default_and_closed_on_request(self):
        self.assertEqual(call(None, "codex", raw="garbage").returncode, 0)
        self.assertEqual(call(None, "codex", raw="[1, 2]").returncode, 0)
        closed = call(None, "codex", {"INVINCIBLE_GUARD_FAIL": "closed"}, raw="garbage")
        self.assertEqual(closed.returncode, 2)


class StrictestDecisionTests(unittest.TestCase):
    """A deny anywhere on the line wins over an ask earlier on it (amity#23 review)."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent-hooks"))
        import guard
        self.guard = guard

    def test_deny_after_ask_is_deny(self):
        self.assertEqual(self.guard.check_bash("git stash; git commit --no-verify -m x")[0], "deny")
        self.assertEqual(self.guard.check_bash("git reset --hard && git add -A")[0], "deny")
        self.assertEqual(self.guard.check_bash("git stash")[0], "ask")
        self.assertEqual(self.guard.check_bash("git stash; ls")[0], "ask")
        self.assertEqual(self.guard.check_bash("ls; pwd")[0], None)


class ReviewFindingsPolycore65Tests(unittest.TestCase):
    """Bypasses CodeRabbit found reviewing WCKDai/polycore#65."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent-hooks"))
        import guard
        self.guard = guard

    def test_unquoted_heredoc_expands_substitutions(self):
        self.assertEqual(self.guard.check_bash("cat <<EOF\n$(git add -A)\nEOF")[0], "deny")
        self.assertEqual(self.guard.check_bash("cat <<EOF\n`git commit --no-verify -m x`\nEOF")[0], "deny")
        self.assertIsNone(self.guard.check_bash("cat <<'EOF'\n$(git add -A)\nEOF")[0])

    def test_single_ampersand_separates_commands(self):
        self.assertEqual(self.guard.check_bash("true & git add -A")[0], "deny")
        self.assertIsNone(self.guard.check_bash("make 2>&1 | tee log")[0])
        self.assertIsNone(self.guard.check_bash("cmd &>out; cmd >&2; git add a.txt &")[0])

    def test_patch_move_destination_is_checked(self):
        patch = "*** Begin Patch\n*** Update File: t.txt\n*** Move to: .eng-evidence/x.json\n@@\n-a\n+b\n*** End Patch\n"
        self.assertEqual(self.guard.decide({"tool_name": "apply_patch", "tool_input": {"command": patch}}, "codex")[0], "deny")


class PrintingIsNotWritingTests(unittest.TestCase):
    """Naming the evidence path in printed text is not an edit; redirecting into it is."""

    def setUp(self):
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "agent-hooks"))
        import guard
        self.guard = guard

    def test_printf_into_gitignore_is_allowed_redirect_into_evidence_is_not(self):
        self.assertEqual(self.guard.check_bash("printf '.agents/evidence/\\n' > .gitignore")[0], None)
        self.assertEqual(self.guard.check_bash("echo .agents/evidence/ >> .gitignore")[0], None)
        self.assertEqual(self.guard.check_bash("echo x > .agents/evidence/run.json")[0], "deny")
        self.assertEqual(self.guard.check_bash("printf x >> .agents/evidence/index.jsonl")[0], "deny")

    def test_read_only_git_on_evidence_paths_is_allowed(self):
        """`git check-ignore` on an evidence path was denied (found 2026-12-12)."""
        ev = ".agents/evidence"
        for cmd in (f"git check-ignore -v {ev}/index.jsonl", f"git log -- {ev}", f"git ls-files {ev}",
                    f"git diff {ev}/x.json", f"git -C {ev} status", f"git blame {ev}/x.json"):
            self.assertEqual(self.guard.check_bash(cmd)[0], None, cmd)
        for cmd in (f"git diff --output={ev}/x.json", f"git log -o {ev}/p", f"git rm {ev}/x.json",
                    f"git checkout -- {ev}/x.json", f"git -C {ev} checkout -- x", f"git log > {ev}/x.json",
                    f"rm {ev}/x.json", f"git log -- {ev} && rm {ev}/x.json"):
            self.assertEqual(self.guard.check_bash(cmd)[0], "deny", cmd)


class HeredocTests(unittest.TestCase):
    def decision(self, command):
        res = call({"tool_name": "Bash", "tool_input": {"command": command}}, "claude")
        return json.loads(res.stdout)["hookSpecificOutput"]["permissionDecision"] if res.stdout.strip() else None

    def test_heredoc_body_mentioning_evidence_is_data(self):
        body = f"python3 - <<'EOF'\nprint('{EVIDENCE_FILE}')\nopen('x').write('{EVIDENCE_FILE}')\nEOF\necho done"
        self.assertIsNone(self.decision(body))

    def test_redirect_into_evidence_with_heredoc_is_denied(self):
        self.assertEqual(self.decision(f"cat > {EVIDENCE_FILE} <<EOF\n{{}}\nEOF"), "deny")

    def test_quoted_text_is_one_argument_not_commands(self):
        fallback = ".eng-" + "evidence"
        message = f'git commit -q -m "fix: walk skips {fallback}; and more\n{fallback}; details"'
        self.assertIsNone(self.decision(message))
        self.assertIsNone(self.decision("echo 'a; git add -A; b'"))
        # Real commands next to quoted text are still checked.
        self.assertEqual(self.decision(f'echo "ok"; rm -rf {fallback}'), "deny")
        self.assertEqual(self.decision('git commit -m "x" && git add -A'), "deny")
        self.assertEqual(self.decision('git commit -m "a;b"\ngit add .'), "deny")

    def test_command_substitution_is_checked_as_its_own_command(self):
        ev = "/".join([".agents", "evidence"])
        # Read-only commands inside $(...) or backticks are fine, even in an assignment.
        self.assertIsNone(self.decision(f"f=$(ls -t {ev}/*/0*-test.log | head -1); echo $f"))
        self.assertIsNone(self.decision(f"n=`cat {ev}/index.jsonl | wc -l`"))
        # Destructive ones are caught wherever they hide, quoted or not.
        self.assertEqual(self.decision(f"x=$(rm -rf {ev})"), "deny")
        self.assertEqual(self.decision(f'echo "$(rm -rf {ev})"'), "deny")
        self.assertEqual(self.decision("echo `git add -A`"), "deny")

    def test_parsing_edges_found_by_mutation_testing(self):
        # An escaped quote does not end a quoted message, so what follows is still message text.
        self.assertIsNone(self.decision('git commit -m "say \\" ; git add -A"'))
        # An escaped separator outside quotes is literal text, not a new command.
        self.assertIsNone(self.decision("echo a\\; git add -A"))
        # && and || without spaces still separate commands.
        self.assertEqual(self.decision("git status&&git add -A"), "deny")
        self.assertEqual(self.decision("false||git add -A"), "deny")
        # Wrappers and git global options do not hide the subcommand.
        self.assertEqual(self.decision("sudo git add -A"), "deny")
        self.assertEqual(self.decision("git --no-pager add -A"), "deny")
        # Quoted arguments are unquoted before matching.
        self.assertEqual(self.decision('git add "."'), "deny")
        # Other tools with an `add` command are not git.
        self.assertIsNone(self.decision("pnpm add ."))
        # A heredoc body is data even when it spells a forbidden command, on any of its lines.
        self.assertIsNone(self.decision("cat <<EOF\ngit add -A\nEOF"))
        self.assertIsNone(self.decision("cat <<EOF\nfirst line\ngit add -A\nEOF"))
        # Single quotes do not process backslashes: 'a\' closes, so the next command is real.
        self.assertEqual(self.decision("echo 'a\\' ; git add -A"), "deny")
        # An escaped quote right before the closing quote, then a real command.
        self.assertEqual(self.decision('echo "a\\"" ; git add -A'), "deny")
        # An escaped separator followed by a real separator.
        self.assertEqual(self.decision("echo a\\;; git add -A"), "deny")

    def test_trailing_backslash_does_not_crash(self):
        for command in ('echo "abc\\', "echo abc\\", "cat <<EOF\nno terminator"):
            res = call({"tool_name": "Bash", "tool_input": {"command": command}}, "claude")
            self.assertEqual((res.returncode, res.stdout), (0, ""), (command, res.stderr))

    def test_commands_after_heredoc_are_still_checked(self):
        self.assertEqual(self.decision("cat <<EOF > notes.txt\nhello\nEOF\ngit add -A"), "deny")


class ClaudeWrapperTests(unittest.TestCase):
    def test_wrapper_matches_guard(self):
        payload = json.dumps({"tool_name": "Bash", "tool_input": {"command": "git add -A"}})
        via_wrapper = subprocess.run([sys.executable, str(HOOKS / "claude-guard.py")], input=payload,
                                     capture_output=True, text=True)
        direct = call(json.loads(payload), "claude")
        self.assertEqual(via_wrapper.stdout, direct.stdout)
        self.assertIn('"deny"', via_wrapper.stdout)


if __name__ == "__main__":
    unittest.main()
