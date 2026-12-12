#!/usr/bin/env python3
"""Skill-trigger eval: given only the skill descriptions, does an agent pick the right skill?

After BMAD's bmad-eval trigger and matrix modes: every skill is offered at once, so a description
that collides with another's shows up as a confusion. Each query lists the skills that are a correct
first pick ([] = none fits; near-miss queries guard against over-triggering). A case passes when at
least --pass of --runs answers are correct.

This calls a model, so it is not part of the offline gate. Run it after changing a skill description:
  python3 kit/evals/triggers/run.py                      # Claude Haiku in safe mode
  python3 kit/evals/triggers/run.py --agent 'codex exec {prompt}'
Exit 0 all cases pass, 1 some case fails, 2 setup error.
"""
import argparse
import concurrent.futures
import json
import re
import shlex
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
# A clean context: the user's own skills, CLAUDE.md, hooks and tools would otherwise compete with the
# skills under test (an unisolated run picked a personal skill and over-picked code-review).
DEFAULT_AGENT = ("claude -p --model haiku --safe-mode --tools '' --disable-slash-commands "
                 "--no-session-persistence --system-prompt 'You answer the question directly and briefly.' {prompt}")
SKILLS = HERE.parent.parent / "skills"


def skills(root):
    out = {}
    for path in sorted(root.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        name = re.search(r"^name:\s*(\S+)", text, re.M)
        desc = re.search(r"^description:\s*(.+)$", text, re.M)
        if name and desc:
            out[name.group(1)] = desc.group(1).strip()
    return out


def prompt_for(query, catalog):
    lines = "\n".join(f"- {name}: {desc}" for name, desc in catalog.items())
    return ("A coding agent has these skills available, each with its description:\n\n" + lines +
            "\n\nThe agent receives this request from its user:\n\n" + query +
            "\n\nWhich ONE skill should the agent load first? Load a skill only if its description fits "
            "the request. Answer with the skill name only, or the word none. Do not use any tools.")


def answer(text, names):
    """The skill named in the reply, 'none', or None when the reply names neither."""
    words = re.findall(r"[a-z][a-z-]*", text.lower())
    for word in reversed(words):  # the final answer comes last if the model explains itself
        if word in names or word == "none":
            return word
    return None


def ask(agent, prompt, timeout):
    argv = [prompt if part == "{prompt}" else part for part in shlex.split(agent)]
    if prompt not in argv:
        argv.append(prompt)
    try:
        with tempfile.TemporaryDirectory(prefix="eng-triggers-") as cwd:  # no repository context
            res = subprocess.run(argv, capture_output=True, text=True, timeout=timeout,
                                 stdin=subprocess.DEVNULL, cwd=cwd)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"<error: {exc}>"
    return res.stdout if res.returncode == 0 else f"<error: exit {res.returncode}: {res.stderr[-200:]}>"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--agent", default=DEFAULT_AGENT,
                    help="command that answers a prompt on stdout; {prompt} is replaced (default: %(default)s)")
    ap.add_argument("--cases", default=str(HERE / "cases.json"))
    ap.add_argument("--skills", default=str(SKILLS))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--pass", dest="need", type=int, default=2)
    ap.add_argument("--jobs", type=int, default=6)
    ap.add_argument("--timeout", type=float, default=180)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    catalog = skills(Path(args.skills))
    try:
        cases = json.loads(Path(args.cases).read_text(encoding="utf-8"))["cases"]
    except (OSError, ValueError, KeyError) as exc:
        print(f"triggers: cannot read cases: {exc}", file=sys.stderr)
        return 2
    unknown = sorted({s for c in cases for s in c["skills"]} - set(catalog))
    if not catalog or unknown:
        print(f"triggers: no skills found, or cases name unknown skills: {unknown}", file=sys.stderr)
        return 2
    jobs = [(i, prompt_for(c["query"], catalog)) for i, c in enumerate(cases) for _ in range(args.runs)]
    picks = [[] for _ in cases]
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for i, reply in zip([j[0] for j in jobs], pool.map(lambda j: ask(args.agent, j[1], args.timeout), jobs)):
            picks[i].append(answer(reply, catalog) or "unparsed")
    results, confusions = [], Counter()
    for case, got in zip(cases, picks):
        ok_set = set(case["skills"]) or {"none"}
        correct = sum(p in ok_set for p in got)
        for p in got:
            if p not in ok_set:
                confusions[(" / ".join(sorted(ok_set)), p)] += 1
        results.append({"query": case["query"], "expected": sorted(ok_set), "picks": got,
                        "correct": correct, "passed": correct >= args.need})
    failed = [r for r in results if not r["passed"]]
    if args.json:
        print(json.dumps({"schema": "eng-trigger-results/v1", "agent": args.agent, "runs": args.runs,
                          "cases": results, "failed": len(failed)}, indent=2))
    else:
        for r in results:
            mark = "ok  " if r["passed"] else "FAIL"
            print(f"{mark} {r['correct']}/{args.runs}  {r['query'][:70]:<70}  got {', '.join(r['picks'])}")
        print(f"triggers: {len(results) - len(failed)}/{len(results)} cases pass "
              f"({sum(r['correct'] for r in results)}/{len(results) * args.runs} answers correct)")
        for (want, got), n in confusions.most_common():
            print(f"  confused {n}x: expected {want}, got {got}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
