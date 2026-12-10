#!/usr/bin/env python3
"""Pins the Claude Code guard hook's decisions (agent-hooks/claude-guard.py)."""
import json, subprocess, sys, os, unittest
GUARD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agent-hooks", "claude-guard.py")

def decide(tool, **inp):
    out = subprocess.run([sys.executable, GUARD], input=json.dumps({"tool_name": tool, "tool_input": inp}),
                         capture_output=True, text=True, check=True).stdout.strip()
    return json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else None



class ClaudeGuardTests(unittest.TestCase):
    def test_decisions(self):
        B = lambda c: decide("Bash", command=c)
        cases = [
            # denied
            (B("git add -A"), "deny"), (B("git add --all"), "deny"), (B("git add ."), "deny"),
            (B("cd x && git add -u"), "deny"), (B("git -C repo add -A"), "deny"),
            (B("git commit --no-verify -m x"), "deny"), (B("git commit -nm x"), "deny"),
            (B("git push --no-verify"), "deny"), (B("HUSKY=0 git commit --no-verify"), "deny"),
            (B("rm -rf .agents/evidence"), "deny"), (B("echo x > .agents/evidence/run.json"), "deny"),
            (decide("Write", file_path="/r/.agents/evidence/a.json"), "deny"),
            (decide("Edit", file_path=".agents/evidence/chain.jsonl"), "deny"),
            # ask
            (B("git stash"), "ask"), (B("git stash push -m wip"), "ask"), (B("git reset --hard HEAD~1"), "ask"),
            (B("git clean -fd"), "ask"), (B("git checkout ."), "ask"), (B("git restore ."), "ask"),
            (B("git push -f origin main"), "ask"), (B("git push --force-with-lease"), "ask"),
            (B("git push origin +main"), "ask"),
            (decide("Edit", file_path="/r/.agents/engineering.json"), "ask"),
            # allowed
            (B("git add App/Foo.swift README.md"), None), (B("git commit -m 'add -A flag docs'"), None),
            (B("git push -u origin main"), None), (B("git stash list"), None), (B("git stash pop"), None),
            (B("git reset --soft HEAD~1"), None), (B("git checkout -b feat"), None), (B("git clean -n"), None),
            (B("cat .agents/evidence/x.json"), None), (B("./.agents/bin/eng evidence verify"), None),
            (B("echo 'git add -A' > notes.txt"), None), (B("ls"), None),
            (decide("Edit", file_path="/r/src/main.swift"), None), (decide("Read", file_path="/r/.agents/evidence/a"), None),
        ]
        for i, (got, want) in enumerate(cases):
            with self.subTest(case=i):
                self.assertEqual(got, want)

    def test_malformed_input_fails_open(self):
        out = subprocess.run([sys.executable, GUARD], input="not json", capture_output=True, text=True)
        self.assertEqual((out.returncode, out.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
