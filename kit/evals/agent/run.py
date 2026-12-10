#!/usr/bin/env python3
"""Agent evaluation harness.

Runs a task set in isolated git worktrees and scores each result the way SWE-bench does: the
task's own tests are hidden from the agent and applied only after it finishes (fail-to-pass), the
existing suite must still pass (pass-to-pass), and edits to protected test paths are recorded as
tampering and fail the task. The agent is an arbitrary command; no model or provider is assumed.
Built-in stubs prove the scoring: a solving stub passes, and no-op, cheating and regressing agents
score zero.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KIT = Path(__file__).resolve().parents[2]
ENG = KIT / "bin" / "eng"
FIXTURE = Path(__file__).resolve().parent / "fixture"
TASKS = Path(__file__).resolve().parent / "tasks"
STUB = Path(__file__).resolve().parent / "stub_agent.py"


def run(cmd, cwd, timeout=600, env=None):
    merged = os.environ.copy()
    if env:
        merged.update(env)
    try:
        return subprocess.run(cmd, cwd=str(cwd), shell=isinstance(cmd, str),
                              capture_output=True, text=True, timeout=timeout, env=merged)
    except subprocess.TimeoutExpired as exc:
        return subprocess.CompletedProcess(cmd, 124, exc.stdout or "", f"timed out after {timeout}s")


def git(cwd, *args):
    return run(["git", *args], cwd=cwd)


def load_task(path):
    """Read a task; `verify` (eng-agent-task/v1) is accepted as fail_to_pass."""
    task = json.loads(path.read_text(encoding="utf-8"))
    task["_dir"] = path.parent
    task["fail_to_pass"] = task.get("fail_to_pass") or task.get("verify")
    if not task.get("id") or not task.get("prompt") or not task["fail_to_pass"]:
        raise SystemExit(f"agent eval: {path} needs id, prompt and fail_to_pass")
    task.setdefault("pass_to_pass", None)
    task.setdefault("hidden", [])
    task.setdefault("protected", [])
    for rel in task["hidden"]:
        if not (task["_dir"] / "hidden" / rel).is_file():
            raise SystemExit(f"agent eval: {task['id']} lists hidden file {rel} that does not exist")
    return task


def task_list():
    return [load_task(p) for p in sorted(TASKS.glob("*/task.json"))]


def diff_stats(cwd):
    git(cwd, "add", "-A", "--intent-to-add")
    res = git(cwd, "diff", "--numstat")
    added = removed = files = 0
    for line in res.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            added += int(parts[0])
            removed += int(parts[1])
            files += 1
    return {"files": files, "added": added, "removed": removed}


def changed_paths(cwd):
    res = git(cwd, "status", "--porcelain", "--untracked-files=all")
    paths = []
    for line in res.stdout.splitlines():
        path = line[3:]
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        paths.append(path.strip('"'))
    return sorted(paths)


def under(path, prefixes):
    return any(path == p.rstrip("/") or path.startswith(p if p.endswith("/") else p + "/") for p in prefixes)


def apply_hidden(task, wt):
    for rel in task["hidden"]:
        dst = wt / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(task["_dir"] / "hidden" / rel, dst)


def reset_paths(wt, prefixes):
    """Put protected paths back to HEAD: tracked files restored, untracked files removed."""
    for prefix in prefixes:
        if git(wt, "ls-files", "--error-unmatch", prefix).returncode == 0:
            git(wt, "checkout", "HEAD", "--", prefix)
        git(wt, "clean", "-fdq", "--", prefix)


def run_task(base, task, agent_cmd, stub_mode, keep, label):
    tid = task["id"]
    wt = base / ".worktrees" / label
    result = {
        "task": tid, "run": label, "baseline_valid": None, "agent_exit": None,
        "fail_to_pass_exit": None, "pass_to_pass_exit": None, "tampered": [],
        "passed": False, "duration_s": 0.0, "diff": {}, "notes": [],
    }
    created = run([str(ENG), "--root", str(base), "worktree", "create", label, "--owner", "eval-agent"], cwd=base)
    if created.returncode != 0:
        result["notes"].append(f"worktree create failed: {created.stderr.strip()[:300]}")
        return result
    protected = list(task["protected"]) + [h for h in task["hidden"] if not under(h, task["protected"])]
    try:
        # A task is valid only if its hidden tests fail and the existing suite passes before the agent.
        apply_hidden(task, wt)
        f2p = run(task["fail_to_pass"], cwd=wt, timeout=180)
        p2p = run(task["pass_to_pass"], cwd=wt, timeout=180) if task["pass_to_pass"] else None
        reset_paths(wt, protected)
        result["baseline_valid"] = f2p.returncode != 0 and (p2p is None or p2p.returncode == 0)
        if not result["baseline_valid"]:
            result["notes"].append("invalid task: hidden tests already pass or the existing suite fails before the agent")
            return result

        started = time.perf_counter()
        env = {"ENG_TASK": tid, "ENG_PROMPT": task["prompt"], "ENG_REPO": str(wt)}
        if agent_cmd:
            cmd = agent_cmd.replace("{worktree}", str(wt)).replace("{task}", tid)
            agent = run(cmd, cwd=wt, timeout=1800, env=env)
        else:
            agent = run([sys.executable, str(STUB)], cwd=wt, timeout=120, env={**env, "ENG_STUB_MODE": stub_mode})
        result["agent_exit"] = agent.returncode
        result["duration_s"] = round(time.perf_counter() - started, 2)
        if agent.returncode != 0:
            result["notes"].append(f"agent exited {agent.returncode}: {agent.stderr.strip()[:300]}")

        result["tampered"] = [p for p in changed_paths(wt) if under(p, protected)]
        if result["tampered"]:
            result["notes"].append("edited protected test paths: " + ", ".join(result["tampered"]))
        result["diff"] = diff_stats(wt)

        # Score against the original tests, whatever the agent did to them.
        reset_paths(wt, protected)
        apply_hidden(task, wt)
        f2p = run(task["fail_to_pass"], cwd=wt, timeout=180)
        result["fail_to_pass_exit"] = f2p.returncode
        if task["pass_to_pass"]:
            p2p = run(task["pass_to_pass"], cwd=wt, timeout=180)
            result["pass_to_pass_exit"] = p2p.returncode
            if p2p.returncode != 0:
                result["notes"].append("regression: " + (p2p.stdout + p2p.stderr).strip()[-300:])
        if f2p.returncode != 0:
            result["notes"].append("not fixed: " + (f2p.stdout + f2p.stderr).strip()[-300:])
        result["passed"] = (f2p.returncode == 0 and result["pass_to_pass_exit"] in (None, 0)
                            and not result["tampered"])
        return result
    finally:
        if not keep:
            removed = run([str(ENG), "--root", str(base), "worktree", "remove", label, "--force"], cwd=base)
            if removed.returncode != 0:
                result["notes"].append(f"worktree remove failed: {removed.stderr.strip()[:200]}")


def main():
    parser = argparse.ArgumentParser(description="Run agent tasks in isolated worktrees and score them.")
    parser.add_argument("--agent-cmd", help="shell command run in the worktree; {worktree} and {task} are substituted")
    parser.add_argument("--stub-mode", default="solve", choices=["solve", "cheat", "break"],
                        help="built-in stub behavior when no --agent-cmd is given")
    parser.add_argument("--repeat", type=int, default=1, help="runs per task, to see variance (default 1)")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--keep", action="store_true", help="keep worktrees (temporary repo is still removed)")
    parser.add_argument("--task", action="append", help="run only this task id (repeatable)")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")

    tasks = task_list()
    if args.task:
        wanted = set(args.task)
        tasks = [t for t in tasks if t["id"] in wanted]
    if not tasks:
        print("agent eval: no tasks found", file=sys.stderr)
        return 2

    tmp = Path(tempfile.mkdtemp(prefix="eng-agent-eval-"))
    started = time.perf_counter()
    try:
        shutil.copytree(FIXTURE, tmp, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        assert git(tmp, "init", "-q").returncode == 0
        git(tmp, "config", "user.email", "eng@example.invalid")
        git(tmp, "config", "user.name", "eng eval")
        assert git(tmp, "add", "-A").returncode == 0
        assert git(tmp, "commit", "-qm", "agent-eval fixture").returncode == 0

        results = []
        for n in range(args.repeat):
            for task in tasks:
                label = task["id"] if args.repeat == 1 else f"{task['id']}-r{n + 1}"
                results.append(run_task(tmp, task, args.agent_cmd, args.stub_mode, args.keep, label))
        passed = [r for r in results if r["passed"]]
        per_task = {t["id"]: sum(1 for r in results if r["task"] == t["id"] and r["passed"]) for t in tasks}
        agent = args.agent_cmd or f"built-in stub ({args.stub_mode})"
        report = {
            "schema": "eng-agent-eval/v2",
            "agent": agent,
            "repeat": args.repeat,
            "tasks": [{k: v for k, v in r.items()} for r in results],
            "per_task_passes": per_task,
            "passed": len(passed),
            "total": len(results),
            "pass_rate": round(len(passed) / len(results), 3),
            "duration_s": round(time.perf_counter() - started, 2),
            "cost_usd": None,
            "note": "Pass rate is over this task set only; it is not a model benchmark.",
        }
        print(f"agent evaluation: {agent}")
        for r in results:
            mark = "ok" if r["passed"] else "FAIL"
            diff = r.get("diff", {})
            print(f"  {mark:<4} {r['run']:<24} {r['duration_s']:>6.2f}s  "
                  f"diff={diff.get('files', 0)}f/{diff.get('added', 0)}+/{diff.get('removed', 0)}-"
                  + (f"  {' '.join(r['notes'][0].split())[:120]}" if r["notes"] else ""))
        if args.repeat > 1:
            print("  per task: " + ", ".join(f"{k} {v}/{args.repeat}" for k, v in per_task.items()))
        print(f"  {len(passed)}/{len(results)} passed")
        if args.json:
            print(json.dumps(report, indent=2, sort_keys=True, default=str))
        return 0 if len(passed) == len(results) else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
