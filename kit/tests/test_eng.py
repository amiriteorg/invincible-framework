"""Integration tests for the eng kit. Each test builds a disposable git repository."""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
import unittest.mock
import importlib.util
from pathlib import Path

KIT = Path(__file__).resolve().parents[1]
ENG = KIT / "bin" / "eng"
CONFIGS = KIT / "configs"

sys.path.insert(0, str(KIT / "lib"))
_eng_spec = importlib.util.spec_from_file_location("eng_kit", KIT / "lib" / "eng.py")
assert _eng_spec is not None and _eng_spec.loader is not None
eng_lib = importlib.util.module_from_spec(_eng_spec)
_eng_spec.loader.exec_module(eng_lib)


def run(cmd, cwd, timeout=180):
    return subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True, timeout=timeout)


def eng(root, *args, timeout=180):
    return run([str(ENG), "--root", str(root), *args], cwd=root, timeout=timeout)


class Repo:
    def __init__(self, root: Path):
        self.root = root

    def git(self, *args):
        res = run(["git", *args], cwd=self.root)
        if res.returncode != 0:
            raise AssertionError(f"git {' '.join(args)} failed: {res.stderr}")
        return res

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(content), encoding="utf-8")

    def init(self):
        self.git("init", "-q")
        self.git("config", "user.email", "eng@example.invalid")
        self.git("config", "user.name", "eng test")
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")

    def stage(self, *names):
        self.git("add", *names)


class EngTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="eng-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = Repo(self.tmp)

    def install_config(self, commands, security=None, parallel=None):
        cfg = {
            "schema": "eng-config/v1",
            "project": "fixture",
            "commands": commands,
            "security": security or {"required": [], "optional": []},
            "parallel": parallel or {"max_worktrees": 2},
        }
        self.repo.write(".agents/engineering.json", json.dumps(cfg, indent=2))
        (self.tmp / ".agents" / "config").mkdir(parents=True, exist_ok=True)
        for name in ("semgrep.yml", "gitleaks.toml", "guard-allow.txt"):
            shutil.copy2(CONFIGS / name, self.tmp / ".agents" / "config" / name)

    def init_basic(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b\n")
        self.repo.write("tests/test_lib.py", "from src.lib import add\n\ndef test_add():\n    assert add(1, 2) == 3\n")
        self.repo.init()
        self.install_config({"fast": [{"name": "check", "run": "make check"}],
                             "full": [{"name": "check", "run": "make check"}]})
        self.repo.git("add", "-A")
        self.repo.git("commit", "-qm", "config")


class DetectTests(EngTestCase):
    def test_detects_python_and_tests(self):
        self.init_basic()
        res = eng(self.tmp, "detect", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertIn("Python", [s["language"] for s in data["stacks"]])
        self.assertGreaterEqual(data["tests"]["count"], 1)
        self.assertIn("check", data["build"]["make_targets"])
        self.assertTrue(data["git"]["present"])

    def test_non_git_directory_still_inventories(self):
        self.repo.write("src/lib.py", "print('x')\n")
        res = eng(self.tmp, "detect", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertFalse(data["git"]["present"])
        self.assertEqual(data["file_count"], 1)


class GuardTests(EngTestCase):
    def test_detects_staged_secret(self):
        self.repo.write("clean.py", "print('ok')\n")
        self.repo.init()
        self.repo.write("leak.py", 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')
        self.repo.stage("leak.py")
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("aws-access-key", res.stdout)

    def test_clean_staged_files_pass(self):
        self.repo.write("clean.py", "print('ok')\n")
        self.repo.init()
        self.repo.write("second.py", "print('second')\n")
        self.repo.stage("second.py")
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_sensitive_filename_blocks(self):
        self.repo.write("README.md", "x\n")
        self.repo.init()
        self.repo.write(".env", "TOKEN=not-a-real-token\n")
        self.repo.stage(".env")
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 1)
        self.assertIn("sensitive-file", res.stdout)

    def test_allowlist_is_path_scoped(self):
        self.repo.write("README.md", "x\n")
        self.repo.init()
        self.repo.write(".agents/config/guard-allow.txt", "tests/fixtures/fake.py\n")
        self.repo.write("tests/fixtures/fake.py", 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')
        self.repo.stage(".agents/config/guard-allow.txt", "tests/fixtures/fake.py")
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 0, res.stdout)


    # Hardening found in WCKDai/platform's fork of the kit (LAB-1): scan what is committed, not the disk.
    def test_staged_secret_is_found_even_when_the_disk_copy_is_clean(self):
        self.repo.write("README.md", "x\n")
        self.repo.init()
        self.repo.write("leak.py", 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')
        self.repo.stage("leak.py")
        self.repo.write("leak.py", "KEY = None\n")  # disk is clean; the index still holds the secret
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("aws-access-key", res.stdout)

    def test_clean_index_passes_even_when_the_disk_copy_is_dirty(self):
        self.repo.write("README.md", "x\n")
        self.repo.init()
        self.repo.write("ok.py", "KEY = None\n")
        self.repo.stage("ok.py")
        self.repo.write("ok.py", 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')  # not staged, so not committed
        self.assertEqual(eng(self.tmp, "guard", "staged").returncode, 0)

    def test_symlink_that_becomes_a_file_is_scanned(self):
        self.repo.write("README.md", "x\n")
        os.symlink("README.md", self.tmp / "link")
        self.repo.init()
        (self.tmp / "link").unlink()
        self.repo.write("link", 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')
        self.repo.stage("link")
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 1, res.stdout)

    def test_all_scans_tracked_files_in_build_like_directories(self):
        self.repo.write("README.md", "x\n")
        self.repo.init()
        for path in ("dist/config.js", "node_modules/pkg/config.txt", "target/env.txt"):
            self.repo.write(path, 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')
            self.repo.git("add", "-f", path)
        res = eng(self.tmp, "guard", "--all")
        self.assertEqual(res.returncode, 1, res.stdout)
        for path in ("dist/config.js", "node_modules/pkg/config.txt", "target/env.txt"):
            self.assertIn(path, res.stdout)

    def test_unreadable_index_fails_closed(self):
        self.repo.write("README.md", "x\n")
        self.repo.init()
        self.repo.write("a.py", "x = 1\n")
        self.repo.stage("a.py")
        (self.tmp / ".git" / "index").write_bytes(b"garbage")
        res = eng(self.tmp, "guard", "staged")
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)


class VerifyTests(EngTestCase):
    def test_pass_writes_verifiable_evidence(self):
        self.init_basic()
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        path = next((self.tmp / ".agents" / "evidence").glob("*.json"))
        data = json.loads(path.read_text())
        self.assertEqual(data["verdict"]["status"], "pass")
        self.assertEqual(data["commands"][0]["status"], "pass")
        self.assertEqual(data["schema"], "eng-evidence/v1")
        check = eng(self.tmp, "evidence", "verify")
        self.assertEqual(check.returncode, 0, check.stdout)

    def test_failure_is_recorded_not_hidden(self):
        self.init_basic()
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "false", "run": "false"}], "full": [{"name": "false", "run": "false"}]},
            "security": {"required": [], "optional": []},
        }))
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 1)
        data = json.loads(next((self.tmp / ".agents" / "evidence").glob("*.json")).read_text())
        self.assertEqual(data["verdict"]["status"], "fail")
        self.assertIn("command:false", data["verdict"]["required_failures"])
        self.assertEqual(data["commands"][0]["exit_code"], 1)

    def test_output_is_redacted_in_logs(self):
        self.init_basic()
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "print-secret",
                                    "run": "python3 -c \"print('AKIAQ7Z2X4M9P1L8V3N6')\""}],
                          "full": [{"name": "true", "run": "true"}]},
            "security": {"required": [], "optional": []},
        }))
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        log = next((self.tmp / ".agents" / "evidence").glob("*/00-print-secret.log"))
        text = log.read_text()
        self.assertNotIn("AKIAQ7Z2X4M9P1L8V3N6", text)
        self.assertIn("REDACTED:aws-access-key", text)

    def test_tampering_is_detected(self):
        self.init_basic()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 0)
        path = next((self.tmp / ".agents" / "evidence").glob("*.json"))
        data = json.loads(path.read_text())
        data["verdict"]["status"] = "pass"
        data["commands"] = []
        path.write_text(json.dumps(data, indent=2))
        res = eng(self.tmp, "evidence", "verify")
        self.assertEqual(res.returncode, 1)
        self.assertIn("hash mismatch", res.stdout)

    def test_missing_required_scanner_blocks(self):
        self.init_basic()
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "true", "run": "true"}],
                          "full": [{"name": "true", "run": "true"}]},
            "security": {"required": ["eng-no-such-scanner"], "optional": []},
        }))
        res = eng(self.tmp, "verify", "--profile", "full")
        self.assertEqual(res.returncode, 2, res.stdout)
        data = json.loads(next((self.tmp / ".agents" / "evidence").glob("*.json")).read_text())
        self.assertEqual(data["verdict"]["status"], "blocked")
        self.assertTrue(any("eng-no-such-scanner" in u for u in data["verdict"]["unverified"]))


class ActionPinTests(EngTestCase):
    def workflow(self, ref):
        self.repo.write(".github/workflows/test.yml",
                        f"name: t\non: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n      - uses: {ref}\n")
        self.repo.init()

    # Shapes from WCKDai/platform's fail-closed audit (LAB-1): each hid `owner/action@v1` from the old
    # line-based reader, which then reported clean.
    HIDDEN = [
        '      - "uses": "owner/action@v1"\n',
        "      - 'uses': 'owner/action@v1'\n",
        '      - "u\\u0073es": "owner/action@v1"\n',
        "      - uses:\n          owner/action@v1\n",
        "      - uses: >-\n          owner/action@v1\n",
        "      - {uses: owner/action@v1}\n",
        "      - uses: !!str owner/action@v1\n",
        "      - &step {uses: owner/action@v1}\n",
        "      - *step\n",
        "      - <<: {uses: owner/action@v1}\n",
    ]

    def test_hidden_uses_is_an_error_not_clean(self):
        head = "name: t\non: [push]\njobs:\n  t:\n    runs-on: ubuntu-latest\n    steps:\n"
        for i, step in enumerate(self.HIDDEN):
            with self.subTest(step=step):
                self.repo.write(".github/workflows/test.yml", head + step)
                res = eng(self.tmp, "audit-actions")
                self.assertEqual(res.returncode, 2, res.stdout)
                self.assertIn("not clean", res.stdout)

    def test_more_documents_bad_encoding_and_symlinks_are_errors(self):
        self.workflow("actions/checkout@11d5960a326750d5838078e36cf38b85af677262")
        wf = self.tmp / ".github" / "workflows" / "test.yml"
        good = wf.read_text()
        wf.write_text(good + "---\nname: second\n")
        self.assertEqual(eng(self.tmp, "audit-actions").returncode, 2)
        wf.write_bytes(b"\xff\xfe" + good.encode())
        self.assertEqual(eng(self.tmp, "audit-actions").returncode, 2)
        wf.write_text(good)
        (self.tmp / ".github" / "workflows" / "linked.yml").symlink_to(wf)
        self.assertEqual(eng(self.tmp, "audit-actions").returncode, 2)

    def test_shell_text_and_expressions_are_not_yaml(self):
        self.repo.write(".github/workflows/test.yml",
                        "name: t\non: [push]\njobs:\n  t:\n    if: ${{ !cancelled() && !github.event.pull_request.draft }}\n"
                        "    runs-on: ubuntu-latest\n    steps:\n"
                        "      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262 # v4\n"
                        "      - run: |\n          case \"$x\" in *KEY) echo &x ;; esac\n          uses: not/a@step\n"
                        "      - name: \"uses: in a string\"\n")
        self.repo.init()
        res = eng(self.tmp, "audit-actions")
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_pinned_sha_passes(self):
        self.workflow("actions/checkout@11d5960a326750d5838078e36cf38b85af677262")
        res = eng(self.tmp, "audit-actions")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("clean", res.stdout)

    def test_mutable_tag_fails(self):
        self.workflow("actions/checkout@v4")
        res = eng(self.tmp, "audit-actions")
        self.assertEqual(res.returncode, 1)
        self.assertIn("mutable ref", res.stdout)

    def test_local_action_passes(self):
        self.workflow("./.github/actions/local")
        res = eng(self.tmp, "audit-actions")
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_docker_digest_passes(self):
        self.workflow("docker://alpine@sha256:" + "a" * 64)
        res = eng(self.tmp, "audit-actions")
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_reviewed_exception_passes(self):
        self.repo.write(".agents/config/actions-allow.txt", "actions/checkout@v4\n")
        self.workflow("actions/checkout@v4")
        res = eng(self.tmp, "audit-actions")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("exception", res.stdout)


GOOD_WORKFLOW = """name: ci
on: [pull_request]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09
      - name: Greet
        env:
          TITLE: ${{ github.event.pull_request.title }}
        run: echo "$TITLE"
"""

BAD_WORKFLOW = """name: triage
on:
  pull_request_target:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@fbc6f3992d24b796d5a048ff273f7fcc4a7b6c09
        with:
          ref: ${{ github.event.pull_request.head.sha }}
      - run: |
          echo "${{ github.event.pull_request.title }}"
          echo ok
      - run: echo ${{ github.head_ref }}
"""


class WorkflowAuditTests(EngTestCase):
    def audit(self, text):
        self.repo.write(".github/workflows/w.yml", text)
        self.repo.init()
        res = eng(self.tmp, "audit-workflows", "--json")
        return res.returncode, json.loads(res.stdout)

    def test_clean_workflow_passes(self):
        code, data = self.audit(GOOD_WORKFLOW)
        self.assertEqual((code, data["findings"]), (0, []))

    def test_dangerous_workflow_is_reported(self):
        code, data = self.audit(BAD_WORKFLOW)
        self.assertEqual(code, 1)
        kinds = sorted({f["check"] for f in data["findings"]})
        self.assertEqual(kinds, ["pull-request-target-checkout", "script-injection", "token-permissions"])
        injections = [f["line"] for f in data["findings"] if f["check"] == "script-injection"]
        self.assertEqual(injections, [12, 14])

    def test_write_all_is_reported(self):
        code, data = self.audit(GOOD_WORKFLOW.replace("permissions:\n  contents: read", "permissions: write-all"))
        self.assertEqual([f["check"] for f in data["findings"]], ["token-permissions"])

    def test_no_workflows_is_not_a_failure(self):
        self.repo.write("README.md", "x")
        self.repo.init()
        self.assertEqual(eng(self.tmp, "audit-workflows").returncode, 0)


class ReleaseTests(EngTestCase):
    def prepare_release(self):
        self.init_basic()
        self.repo.write(".gitignore", ".agents/evidence/\n")
        self.repo.write("CHANGELOG.md", "## 1.2.3\n\n- test release\n")
        self.repo.write("notes.md", "Release 1.2.3 notes\n")
        self.repo.write("rollback.md", "Restore the previous artifact and rerun migrations.\n")
        self.repo.write("dist/app.txt", "artifact\n")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-qm", "release fixture")

    def test_artifact_hash(self):
        self.repo.write("dist/app.txt", "artifact\n")
        res = eng(self.tmp, "artifact", "dist/app.txt", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["artifacts"][0]["size"], 9)
        self.assertEqual(len(data["artifacts"][0]["sha256"]), 64)

    def test_release_requires_passing_full_evidence(self):
        self.prepare_release()
        res = eng(self.tmp, "release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                  "--notes", "notes.md", "--rollback", "rollback.md")
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("passing full evidence", res.stdout)

    def test_release_passes_and_records_evidence(self):
        self.prepare_release()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        res = eng(self.tmp, "release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                  "--notes", "notes.md", "--rollback", "rollback.md")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("PASS", res.stdout)
        self.assertIn("release evidence", res.stdout)
        self.assertEqual(eng(self.tmp, "evidence", "verify").returncode, 0)

    def test_changelog_location_comes_from_config(self):
        self.prepare_release()
        self.repo.git("mv", "CHANGELOG.md", "kit-CHANGELOG.md")
        self.repo.git("commit", "-qm", "move changelog")
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        args = ("release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                "--notes", "notes.md", "--rollback", "rollback.md")
        line = lambda out: next(l for l in out.splitlines() if "changelog names version" in l).split()[0]
        self.assertEqual(line(eng(self.tmp, *args).stdout), "FAIL")
        for name, ok in (("kit-CHANGELOG.md", True), ("../outside.md", False)):
            cfg = json.loads((self.tmp / ".agents/engineering.json").read_text())
            cfg["release"] = {"changelog": name}
            self.repo.write(".agents/engineering.json", json.dumps(cfg))
            self.repo.git("add", ".agents/engineering.json")
            self.repo.git("commit", "-qm", f"changelog {name}")
            self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
            self.assertEqual(line(eng(self.tmp, *args).stdout), "ok" if ok else "FAIL", name)

    def test_attest_writes_slsa_provenance_that_verifies(self):
        self.prepare_release()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        res = eng(self.tmp, "release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                  "--notes", "notes.md", "--rollback", "rollback.md", "--attest", "dist/provenance.intoto.json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        statement = json.loads((self.tmp / "dist" / "provenance.intoto.json").read_text())
        self.assertEqual(statement["_type"], "https://in-toto.io/Statement/v1")
        self.assertEqual(statement["predicateType"], "https://slsa.dev/provenance/v1")
        self.assertEqual(statement["subject"][0]["name"], "dist/app.txt")
        self.assertEqual(statement["subject"][0]["digest"]["sha256"], eng_lib.sha256_file(self.tmp / "dist" / "app.txt"))
        deps = statement["predicate"]["buildDefinition"]["resolvedDependencies"]
        self.assertEqual(deps[0]["digest"]["gitCommit"], self.repo.git("rev-parse", "HEAD").stdout.strip())
        ok = eng(self.tmp, "provenance", "verify", "dist/provenance.intoto.json", "dist/app.txt")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        # A downloaded copy lives elsewhere (found verifying a real release): the digest decides.
        downloads = self.tmp.parent / f"{self.tmp.name}-downloads"
        downloads.mkdir()
        self.addCleanup(shutil.rmtree, downloads, ignore_errors=True)
        shutil.copy(self.tmp / "dist" / "app.txt", downloads / "app.txt")
        ok = eng(self.tmp, "provenance", "verify", "dist/provenance.intoto.json", str(downloads / "app.txt"))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        (downloads / "other.txt").write_text("not released\n")
        stranger = eng(self.tmp, "provenance", "verify", "dist/provenance.intoto.json", str(downloads / "other.txt"))
        self.assertIn("not a subject", stranger.stdout)
        (self.tmp / "dist" / "app.txt").write_text("swapped\n")
        bad = eng(self.tmp, "provenance", "verify", "dist/provenance.intoto.json", "dist/app.txt")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("dist/app.txt", bad.stdout)

    # Hardening from WCKDai/platform's fork (LAB-1): only intact, clean, full, passing evidence of HEAD.
    def release(self, *extra):
        return eng(self.tmp, "release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                   "--notes", "notes.md", "--rollback", "rollback.md", *extra)

    def test_release_evidence_must_be_intact_and_named_safely(self):
        self.prepare_release()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        record = next((self.tmp / ".agents" / "evidence").glob("*.json"))
        self.assertEqual(self.release().returncode, 0)
        self.assertEqual(self.release("--evidence", record.stem).returncode, 0)
        self.assertEqual(self.release("--evidence", "../../outside").returncode, 1)
        data = json.loads(record.read_text())
        data["profile"] = "full"
        data["commands"] = []  # an edit that keeps the claimed hash
        record.write_text(json.dumps(data))
        self.assertEqual(self.release().returncode, 1)
        self.assertEqual(self.release("--evidence", record.stem).returncode, 1)

    def test_index_entry_outside_the_evidence_directory_is_ignored(self):
        self.prepare_release()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        evidence = self.tmp / ".agents" / "evidence"
        record = next(evidence.glob("*.json"))
        outside = self.tmp.parent / f"{self.tmp.name}-planted.json"  # outside the repo: tree stays clean
        self.addCleanup(lambda: outside.unlink(missing_ok=True))
        outside.write_text(record.read_text())
        index = evidence / "index.jsonl"
        entry = json.loads(index.read_text().splitlines()[-1])
        record.unlink()
        entry["file"] = f"../{outside.name}"
        index.write_text(json.dumps(entry) + "\n")
        self.assertEqual(self.release().returncode, 1)

    def test_evidence_of_uncommitted_bytes_cannot_release_the_commit(self):
        self.prepare_release()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a - b\n")  # dirty during the run
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        self.repo.git("checkout", "--", "src/lib.py")  # clean afterwards; HEAD unchanged
        res = self.release()
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("passing full evidence for HEAD", res.stdout)

    def test_full_run_without_security_is_blocked_and_cannot_release(self):
        self.prepare_release()
        res = eng(self.tmp, "verify", "--profile", "full", "--skip-security")
        self.assertEqual(res.returncode, 2, res.stdout)
        record = json.loads(next((self.tmp / ".agents" / "evidence").glob("*.json")).read_text())
        self.assertEqual(record["verdict"]["status"], "blocked")
        self.assertIn("full-profile security checks were skipped", record["verdict"]["unverified"])
        self.assertEqual(self.release().returncode, 1)
        self.assertEqual(self.release("--evidence", record["id"]).returncode, 1)

    def test_failed_release_writes_no_attestation(self):
        self.prepare_release()
        res = eng(self.tmp, "release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                  "--notes", "notes.md", "--rollback", "rollback.md", "--attest", "dist/p.json")
        self.assertEqual(res.returncode, 1)
        self.assertFalse((self.tmp / "dist" / "p.json").exists())

    def test_release_refuses_a_performance_regression(self):
        self.prepare_release()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        evidence = self.tmp / ".agents" / "evidence"
        base = evidence / "base.json"
        cur = evidence / "current.json"
        base.write_text(json.dumps({"schema": "eng-perf/v1", "metrics": {"score": {"value": 100, "direction": "higher"}}}))
        cur.write_text(json.dumps({"schema": "eng-perf/v1", "metrics": {"score": {"value": 60, "direction": "higher"}}}))
        res = eng(self.tmp, "release-check", "--version", "1.2.3", "--artifact", "dist/app.txt",
                  "--notes", "notes.md", "--rollback", "rollback.md",
                  "--performance-baseline", str(base), "--performance-current", str(cur))
        self.assertEqual(res.returncode, 1, res.stdout)
        self.assertIn("performance comparison", res.stdout)

    def test_release_refuses_dirty_tree_and_wrong_version(self):
        self.prepare_release()
        self.assertEqual(eng(self.tmp, "verify", "--profile", "full").returncode, 0)
        self.repo.write("notes.md", "Release 9.9.9 notes\n")
        res = eng(self.tmp, "release-check", "--version", "9.9.9", "--artifact", "dist/app.txt",
                  "--notes", "notes.md", "--rollback", "rollback.md")
        self.assertEqual(res.returncode, 1)
        self.assertIn("clean tree", res.stdout)
        self.assertIn("changelog names version", res.stdout)


class PerfTests(EngTestCase):
    def write_perf(self, name, metrics):
        path = self.tmp / ".agents" / "evidence" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"schema": "eng-perf/v1", "metrics": metrics}))
        return path

    def test_higher_and_lower_metrics_pass(self):
        base = self.write_perf("base.json", {
            "score": {"value": 100, "direction": "higher", "unit": "score"},
            "p95_ms": {"value": 10, "direction": "lower", "unit": "ms"},
        })
        cur = self.write_perf("current.json", {
            "score": {"value": 101, "direction": "higher", "unit": "score"},
            "p95_ms": {"value": 10.4, "direction": "lower", "unit": "ms"},
        })
        res = eng(self.tmp, "perf-check", "--baseline", str(base), "--current", str(cur), "--max-regression", "5")
        self.assertEqual(res.returncode, 0, res.stdout)

    def test_a_regression_fails(self):
        base = self.write_perf("base.json", {"score": {"value": 100, "direction": "higher"}})
        cur = self.write_perf("current.json", {"score": {"value": 80, "direction": "higher"}})
        res = eng(self.tmp, "perf-check", "--baseline", str(base), "--current", str(cur))
        self.assertEqual(res.returncode, 1)
        self.assertIn("FAIL", res.stdout)


class ImpactTests(EngTestCase):
    def test_references_and_tests_are_found(self):
        self.repo.write("lib.py", "def divide(a, b):\n    return a / b\n")
        self.repo.write("use.py", "from lib import divide\nprint(divide(1, 0))\n")
        self.repo.write("tests/test_lib.py", "from lib import divide\n\ndef test_divide():\n    assert divide(4, 2) == 2\n")
        self.repo.init()
        self.repo.write("lib.py", "def divide(a, b):\n    if b == 0:\n        raise ValueError('zero')\n    return a / b\n")
        res = eng(self.tmp, "impact", "--base", "HEAD", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(data["symbols"][0]["name"], "divide")
        refs = {r["file"] for r in data["references"]}
        self.assertIn("use.py", refs)
        self.assertIn("tests/test_lib.py", refs)
        self.assertTrue(data["heuristic"])

    def test_skills_for_changed_paths(self):
        self.repo.write("App/ContentView.swift", "import SwiftUI\n")
        self.repo.write("api/user.proto", "syntax = \"proto3\";\n")
        self.repo.write("README.md", "hi\n")
        self.repo.init()
        self.repo.write("App/ContentView.swift", "import SwiftUI\n// changed\n")
        self.repo.write("api/user.proto", "syntax = \"proto3\";\n// changed\n")
        data = json.loads(eng(self.tmp, "impact", "--base", "HEAD", "--json").stdout)
        self.assertIn("apple-platforms", data["skills"])
        self.assertIn("contract-guardian", data["skills"])
        self.assertIn("ui-ux", data["skills"])
        self.assertNotIn("release-verifier", data["skills"])
        text = eng(self.tmp, "impact", "--base", "HEAD").stdout
        self.assertIn("skills to load:", text)

    def test_dependents_come_from_the_reference_graph(self):
        self.repo.write("core/money.py", "class Money:\n    pass\n\n\ndef parse_amount(t):\n    return Money()\n")
        self.repo.write("billing/invoice.py", "from core.money import Money, parse_amount\n\ndef total(x):\n    return parse_amount(x)\n")
        self.repo.write("billing/refund.py", "from core.money import Money\n\ndef refund():\n    return Money()\n")
        self.repo.write("reports/summary.py", "def summary():\n    return 1\n")
        self.repo.init()
        self.repo.write("core/money.py", "class Money:\n    pass\n\n\ndef parse_amount(t):\n    return Money()  # changed\n")
        data = json.loads(eng(self.tmp, "impact", "--base", "HEAD", "--json").stdout)
        dependents = [d["file"] for d in data["dependents"]]
        self.assertEqual(sorted(dependents), ["billing/invoice.py", "billing/refund.py"])
        self.assertEqual(dependents[0], "billing/invoice.py")  # uses two of its names
        self.assertIn("dependents:", eng(self.tmp, "impact", "--base", "HEAD").stdout)

    def test_python_and_js_dependents_require_an_import(self):
        self.repo.write("core/money.py", "class Money:\n    pass\n")
        self.repo.write("billing/invoice.py", "from core.money import Money\n\ndef total():\n    return Money()\n")
        self.repo.write("billing/rel.py", "from ..core import money\n\ndef f():\n    return money.Money()\n")
        self.repo.write("docs_gen/notes.py", "# Money is mentioned here but never imported\nTEXT = 'Money'\n")
        self.repo.write("web/format.ts", "export function formatPrice(n: number) { return String(n) }\n")
        self.repo.write("web/cart.ts", "import { formatPrice } from './format'\nexport const label = formatPrice(1)\n")
        self.repo.write("web/other.ts", "// formatPrice is a word here, not an import\nexport const x = 'formatPrice'\n")
        self.repo.init()
        self.repo.write("core/money.py", "class Money:\n    pass  # changed\n")
        self.repo.write("web/format.ts", "export function formatPrice(n: number) { return String(n) } // changed\n")
        data = json.loads(eng(self.tmp, "impact", "--base", "HEAD", "--json").stdout)
        self.assertEqual(sorted(d["file"] for d in data["dependents"]),
                         ["billing/invoice.py", "billing/rel.py", "web/cart.ts"])

    def test_rust_dependents_respect_crate_dependencies(self):
        self.repo.write("Cargo.toml", '[workspace]\nmembers = ["crates/*"]\n')
        self.repo.write("crates/ui/Cargo.toml", '[package]\nname = "ui"\n\n[dependencies]\nengine = { path = "../engine" }\n')
        self.repo.write("crates/ui/src/panel.rs", "pub struct Panel;\npub fn draw_panel() {}\n")
        self.repo.write("crates/ui/src/app.rs", "use crate::panel::Panel;\nfn run() { let _p = Panel; }\n")
        self.repo.write("crates/engine/Cargo.toml", '[package]\nname = "engine"\n')
        self.repo.write("crates/engine/src/lib.rs", "// The Panel word appears here but engine cannot depend on ui.\npub fn Panel_count() -> usize { 0 }\n")
        self.repo.write("crates/ui/src/panel_tests.rs", "use super::Panel;\n")
        self.repo.init()
        self.repo.write("crates/ui/src/panel.rs", "pub struct Panel;\npub fn draw_panel() {} // changed\n")
        self.repo.write("crates/ui/src/panel_tests.rs", "use super::Panel; // changed\n")
        data = json.loads(eng(self.tmp, "impact", "--base", "HEAD", "--json").stdout)
        self.assertEqual([d["file"] for d in data["dependents"]], ["crates/ui/src/app.rs"])
        self.assertEqual(data["dependents"][0]["uses"], ["crates/ui/src/panel.rs"])

    def test_skill_path_globs_parse(self):
        skills = eng_lib.skill_paths(KIT / "skills")
        self.assertIn("*.swift", skills["apple-platforms"])
        self.assertTrue(all(isinstance(p, str) for globs in skills.values() for p in globs))

    def test_unknown_base_is_an_error(self):
        self.init_basic()
        res = eng(self.tmp, "impact", "--base", "does-not-exist")
        self.assertEqual(res.returncode, 2)
        self.assertIn("cannot diff", res.stderr)


class WorktreeTests(EngTestCase):
    def test_create_list_remove(self):
        self.init_basic()
        res = eng(self.tmp, "worktree", "create", "task-a", "--owner", "agent-a")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        path = self.tmp / ".worktrees" / "task-a"
        self.assertTrue((path / "Makefile").exists())
        handoff = (self.tmp / ".worktrees" / "task-a.handoff.md").read_text()
        self.assertIn("Owner: agent-a", handoff)
        for field in ("acceptance criteria", "Decisions", "Checks run", "Next action"):
            self.assertIn(field, handoff)
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0, "handoff notes must not dirty the tree")
        listing = eng(self.tmp, "worktree", "list", "--json")
        self.assertEqual(listing.returncode, 0)
        items = json.loads(listing.stdout)
        self.assertEqual(items[0]["owner"], "agent-a")
        removed = eng(self.tmp, "worktree", "remove", "task-a")
        self.assertEqual(removed.returncode, 0, removed.stderr)
        self.assertFalse(path.exists())

    def test_dirty_tree_refused(self):
        self.init_basic()
        self.repo.write("scratch.txt", "uncommitted\n")
        res = eng(self.tmp, "worktree", "create", "task-b")
        self.assertEqual(res.returncode, 2)
        self.assertIn("dirty", res.stderr)

    def test_traversal_name_refused(self):
        self.init_basic()
        res = eng(self.tmp, "worktree", "remove", "../../etc")
        self.assertEqual(res.returncode, 2)
        self.assertIn("invalid", res.stderr)


class InitTests(EngTestCase):
    def test_init_is_idempotent_and_preserves_policy(self):
        self.repo.write("AGENTS.md", "# Policy\n\nKeep this invariant.\n")
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.init()
        first = run([str(KIT / "install.sh"), "--target", str(self.tmp)], cwd=KIT)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        second = run([str(KIT / "install.sh"), "--target", str(self.tmp)], cwd=KIT)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        text = (self.tmp / "AGENTS.md").read_text()
        self.assertIn("Keep this invariant.", text)
        self.assertEqual(text.count("<!-- eng:begin -->"), 1)
        self.assertTrue((self.tmp / ".agents" / "engineering.json").exists())
        self.assertTrue((self.tmp / ".agents" / "README.md").exists())
        self.assertTrue((self.tmp / ".agents" / "skills" / "repo-intelligence" / "SKILL.md").exists())
        self.assertTrue((self.tmp / ".claude" / "skills").is_symlink())
        self.assertTrue((self.tmp / ".opencode" / "skills").is_symlink())

    def test_install_without_agents_uses_template(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.init()
        res = run([str(KIT / "install.sh"), "--target", str(self.tmp)], cwd=KIT)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        text = (self.tmp / "AGENTS.md").read_text()
        self.assertIn("Engineering controls", text)
        self.assertIn("make check", text)
        self.assertNotIn("{{PROJECT}}", text)

    def test_hook_blocks_staged_secret(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.init()
        res = run([str(KIT / "install.sh"), "--target", str(self.tmp), "--hooks"], cwd=KIT)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.repo.write("leak.py", 'KEY = "AKIAQ7Z2X4M9P1L8V3N6"\n')
        self.repo.stage("leak.py")
        commit = run(["git", "commit", "-m", "should be blocked"], cwd=self.tmp)
        self.assertNotEqual(commit.returncode, 0)
        self.assertIn("aws-access-key", commit.stdout + commit.stderr)


class PluginManifestTests(unittest.TestCase):
    """The Claude Code plugin ships the kit's own skills at the kit's version."""

    def test_skill_frontmatter_is_strict_yaml(self):
        """A ': ' in an unquoted value is invalid YAML. Claude Code tolerated it in web-platform, but
        `npx skills` (a strict parser) silently dropped that skill."""
        for path in sorted((KIT / "skills").glob("*/SKILL.md")):
            front = path.read_text().split("---")[1]
            for line in front.strip().splitlines():
                key, _, value = line.partition(": ")
                value = value.strip()
                if value[:1] in ("'", '"', "["):
                    continue
                self.assertNotIn(": ", value, f"{path.parent.name}: {key} needs quoting or rewording")
                self.assertNotIn(" #", value, f"{path.parent.name}: {key} would lose a comment")

    def test_plugin_version_and_skills(self):
        plugin = json.loads((KIT / ".claude-plugin" / "plugin.json").read_text())
        self.assertEqual(plugin["version"], (KIT / "VERSION").read_text().strip())
        self.assertEqual(plugin["skills"], ["./skills/"])
        self.assertNotIn("email", json.dumps(plugin))
        market = json.loads((KIT.parent / ".claude-plugin" / "marketplace.json").read_text())
        self.assertEqual([(p["name"], p["source"]) for p in market["plugins"]], [("invincible", "./kit")])
        gemini = json.loads((KIT.parent / "gemini-extension.json").read_text())
        self.assertEqual((gemini["name"], gemini["version"]), ("invincible", plugin["version"]))
        self.assertEqual(os.readlink(KIT.parent / "skills"), "kit/skills", "Gemini reads skills/ at the root")
        codex = json.loads((KIT.parent / ".codex-plugin" / "plugin.json").read_text())
        self.assertEqual((codex["name"], codex["version"], codex["skills"]), ("invincible", plugin["version"], "./kit/skills/"))
        codex_market = json.loads((KIT.parent / ".agents" / "plugins" / "marketplace.json").read_text())
        self.assertEqual(codex_market["plugins"][0]["source"]["url"], "https://github.com/amiriteorg/invincible-framework.git")
        command = (KIT / "commands" / "install.md").read_text()
        self.assertIn("curl -fsSL https://invincible.run/install | sh", command)
        self.assertIn("ask the user", command)


class TriggerEvalTests(unittest.TestCase):
    """kit/evals/triggers/run.py, driven by a fake agent so it runs offline."""

    RUN = KIT / "evals" / "triggers" / "run.py"

    def fake(self, body):
        tmp = Path(tempfile.mkdtemp(prefix="eng-fake-agent-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        (tmp / "agent.py").write_text(body)
        return tmp, f"{sys.executable} {tmp / 'agent.py'} {{prompt}}"

    def test_cases_name_only_real_skills_and_cover_every_skill(self):
        cases = json.loads((KIT / "evals" / "triggers" / "cases.json").read_text())["cases"]
        named = {s for c in cases for s in c["skills"]}
        skills = {p.parent.name for p in (KIT / "skills").glob("*/SKILL.md")}
        self.assertLessEqual(named, skills)
        self.assertEqual(skills - named, set(), "every skill needs at least one trigger case")
        self.assertTrue(any(not c["skills"] for c in cases), "near-miss cases that need no skill")

    def test_a_perfect_agent_passes_and_a_wrong_one_fails(self):
        cases = json.loads((KIT / "evals" / "triggers" / "cases.json").read_text())["cases"]
        tmp, perfect = self.fake(
            "import json, sys\n"
            f"cases = json.load(open({str(KIT / 'evals' / 'triggers' / 'cases.json')!r}))['cases']\n"
            "prompt = sys.argv[1]\n"
            "hit = next(c for c in cases if c['query'] in prompt)\n"
            "print('I would load ' + (hit['skills'][0] if hit['skills'] else 'none'))\n")
        res = run([sys.executable, str(self.RUN), "--agent", perfect, "--runs", "1", "--pass", "1", "--json"], cwd=tmp)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertEqual(json.loads(res.stdout)["failed"], 0)
        _, wrong = self.fake("print('code-review')\n")
        res = run([sys.executable, str(self.RUN), "--agent", wrong, "--runs", "1", "--pass", "1"], cwd=tmp)
        self.assertEqual(res.returncode, 1)
        self.assertIn("confused", res.stdout)
        self.assertGreater(len(cases), 20)

    def test_answer_parsing(self):
        sys.path.insert(0, str(self.RUN.parent))
        import run as triggers
        names = {"safe-refactor", "code-review"}
        self.assertEqual(triggers.answer("safe-refactor", names), "safe-refactor")
        self.assertEqual(triggers.answer("Not code-review; I'd pick **safe-refactor**.", names), "safe-refactor")
        self.assertEqual(triggers.answer("None.", names), "none")
        self.assertIsNone(triggers.answer("<error: exit 1>", names))


class RedGreenTests(EngTestCase):
    """`eng redgreen`: changed tests must fail without the fix and pass with it."""

    BUGGY = "def is_adult(age):\n    return age > 18\n"
    FIXED = "def is_adult(age):\n    return age >= 18\n"
    TEST = ("import unittest\n\nfrom calc import is_adult\n\n\nclass T(unittest.TestCase):\n"
            "    def test_eighteen(self):\n        self.assertTrue(is_adult({age}))\n")
    CMD = f"{sys.executable} -m unittest discover -s tests -t ."

    def setUp(self):
        super().setUp()
        self.repo.write("calc.py", self.BUGGY)
        self.repo.write("tests/__init__.py", "")
        self.repo.init()
        self.base = self.repo.git("rev-parse", "HEAD").stdout.strip()

    def redgreen(self, *extra):
        return eng(self.tmp, "redgreen", "--base", self.base, "--test", self.CMD, "--json", *extra)

    def test_fix_with_a_test_that_catches_it_is_proven(self):
        self.repo.write("calc.py", self.FIXED)
        self.repo.write("tests/test_calc.py", self.TEST.format(age=18))
        res = self.redgreen()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        self.assertTrue(data["proven"])
        self.assertEqual((data["tests"], data["fix"]), (["tests/test_calc.py"], ["calc.py"]))
        self.assertNotEqual(data["red_exit"], 0)
        self.assertEqual(self.tmp.joinpath("calc.py").read_text(), self.FIXED, "the checkout is untouched")

    def test_committed_fix_is_compared_with_the_merge_base(self):
        self.repo.write("calc.py", self.FIXED)
        self.repo.write("tests/test_calc.py", self.TEST.format(age=18))
        self.repo.git("add", "calc.py", "tests/test_calc.py")
        self.repo.git("commit", "-qm", "fix")
        self.assertEqual(self.redgreen().returncode, 0)

    def test_a_test_that_passes_without_the_fix_proves_nothing(self):
        self.repo.write("calc.py", self.FIXED)
        self.repo.write("tests/test_calc.py", self.TEST.format(age=30))
        res = self.redgreen()
        self.assertEqual(res.returncode, 1)
        self.assertIn("pass without the fix", " ".join(json.loads(res.stdout)["problems"]))

    def test_a_fix_that_does_not_pass_its_test(self):
        self.repo.write("calc.py", "def is_adult(age):\n    return False\n")
        self.repo.write("tests/test_calc.py", self.TEST.format(age=18))
        res = self.redgreen()
        self.assertEqual(res.returncode, 1)
        self.assertIn("fail with the fix", " ".join(json.loads(res.stdout)["problems"]))

    def test_a_fix_in_a_new_file_is_removed_for_the_red_run(self):
        self.repo.write("calc.py", "from rules import is_adult  # noqa: F401\n")
        self.repo.write("rules.py", self.FIXED)
        self.repo.write("tests/test_calc.py", self.TEST.format(age=18))
        res = self.redgreen()
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(sorted(json.loads(res.stdout)["fix"]), ["calc.py", "rules.py"])

    def test_needs_both_a_test_and_a_fix(self):
        self.repo.write("calc.py", self.FIXED)
        self.assertEqual(self.redgreen().returncode, 2)
        self.repo.git("checkout", "--", "calc.py")
        self.repo.write("tests/test_calc.py", self.TEST.format(age=30))
        self.assertEqual(self.redgreen().returncode, 2)

    def test_custom_test_globs(self):
        self.repo.write("calc.py", self.FIXED)
        self.repo.write("checks/eighteen.py", self.TEST.format(age=18))
        cmd = f"{sys.executable} -m unittest checks/eighteen.py"
        res = eng(self.tmp, "redgreen", "--base", self.base, "--test", cmd, "--tests", "checks/*")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("PROVEN", res.stdout)

    def test_recognized_test_paths(self):
        for path in ("tests/a.py", "pkg/test_a.py", "a_test.go", "src/a.test.ts", "web/a.spec.jsx",
                     "AppTests/AppTests.swift", "src/FooTest.kt", "spec/a_spec.rb", "src/__tests__/a.js"):
            self.assertTrue(eng_lib.TEST_PATH.search(path), path)
        for path in ("src/contest.py", "src/latest.ts", "src/attestation.go", "Sources/App/Testing.swift"):
            self.assertFalse(eng_lib.TEST_PATH.search(path), path)


class MutateTests(EngTestCase):
    """`eng mutate`: do the tests notice when the code is wrong?"""

    # Every mutant here changes behavior (no equivalent mutants), so strong tests can kill them all.
    CODE = "def is_adult(age):\n    return age >= 18\n\n\ndef total(a, b):\n    return a + b\n"
    HEAD = "import unittest\n\nfrom calc import is_adult, total\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n"
    WEAK = HEAD + "        self.assertTrue(is_adult(30))\n"
    STRONG = HEAD + ("        self.assertTrue(is_adult(18))\n        self.assertFalse(is_adult(17))\n"
                     "        self.assertEqual(total(2, 3), 5)\n")
    TEST_CMD = f"{sys.executable} -m unittest discover -s tests -t ."

    def setup_repo(self, test_body):
        self.repo.write("calc.py", self.CODE)
        self.repo.write("tests/__init__.py", "")
        self.repo.write("tests/test_calc.py", test_body)
        self.repo.init()

    def mutate(self):
        res = eng(self.tmp, "mutate", "calc.py", "--test", self.TEST_CMD, "--json")
        return res.returncode, json.loads(res.stdout)

    def test_weak_tests_leave_survivors(self):
        self.setup_repo(self.WEAK)
        code, data = self.mutate()
        self.assertEqual(code, 1)
        self.assertGreater(data["survived"], 0)
        self.assertTrue(all("line" in m and "mutation" in m for m in data["survivors"]))

    def test_strong_tests_kill_every_mutant_and_tree_is_untouched(self):
        self.setup_repo(self.STRONG)
        code, data = self.mutate()
        self.assertEqual((code, data["survived"]), (0, 0), data)
        self.assertEqual(data["killed"], 3)  # >= -> >, 18 -> 19, + -> -
        self.assertEqual((self.tmp / "calc.py").read_text(), self.CODE)

    def test_c_family_skips_strings_comments_generics_and_unary(self):
        ts = ('// a < b in a comment\nconst s = "x < y && z", t = `a ${b} c`;\n'
              'function f(a: Array<number>, b: number): boolean {\n'
              '  if (a.length > 0 && b <= 10) return true;\n  return a[0] === b - 1 || -b > 2;\n}\n')
        found = [(line, desc) for _, _, _, line, desc in eng_lib.c_mutation_sites(ts, ".ts")]
        self.assertEqual(found, [(4, "> -> >="), (4, "0 -> 1"), (4, "&& -> ||"), (4, "<= -> <"), (4, "10 -> 11"),
                                 (4, "true -> false"), (5, "0 -> 1"), (5, "=== -> !=="), (5, "- -> +"),
                                 (5, "1 -> 2"), (5, "|| -> &&"), (5, "> -> >="), (5, "2 -> 3")])
        rs = "fn f<'a>(x: &'a str) -> bool { let c = 'x'; let r = r#\"a < b\"#; x.len() > 3 && c != 'y' }\n"
        self.assertEqual([d for *_, d in eng_lib.c_mutation_sites(rs, ".rs")],
                         ["> -> >=", "3 -> 4", "&& -> ||", "!= -> =="])
        swift = 'let s = """\n a < b\n"""\nlet ok = n >= 1\n'
        self.assertEqual([d for *_, d in eng_lib.c_mutation_sites(swift, ".swift")], [">= -> >", "1 -> 2"])

    def test_javascript_file_end_to_end(self):
        if not shutil.which("node"):
            self.skipTest("node not installed")
        self.repo.write("calc.mjs", "export const isAdult = (age) => age >= 18;\n"
                                    "export function total(a, b) { return a + b; }\n")
        self.repo.write("test.mjs", "import assert from 'node:assert';\nimport { isAdult, total } from './calc.mjs';\n"
                                    "assert.ok(isAdult(18)); assert.ok(!isAdult(17)); assert.equal(total(2, 3), 5);\n")
        self.repo.init()
        res = eng(self.tmp, "mutate", "calc.mjs", "--test", "node test.mjs", "--json")
        data = json.loads(res.stdout)
        self.assertEqual((res.returncode, data["killed"], data["survived"]), (0, 3, 0), data)
        self.repo.write("test.mjs", "import assert from 'node:assert';\nimport { isAdult } from './calc.mjs';\n"
                                    "assert.ok(isAdult(30));\n")
        res = eng(self.tmp, "mutate", "calc.mjs", "--test", "node test.mjs", "--json")
        data = json.loads(res.stdout)
        self.assertEqual(res.returncode, 1)
        self.assertEqual({m["mutation"] for m in data["survivors"]}, {">= -> >", "18 -> 19", "+ -> -"})

    def test_every_mutation_kind_produces_valid_changed_code(self):
        import ast
        src = "def f(a, b, c):\n    if not a and b == 2:\n        return a * 3\n    return c is None or True\n"
        outputs = [eng_lib.mutated_source(src, i) for i in range(len(eng_lib.mutation_sites(ast.parse(src))))]
        kinds = {desc for _, (_, desc) in outputs}
        self.assertTrue({"drop not", "and <-> or", "Eq -> NotEq", "Mult -> Div", "Is -> IsNot",
                         "True -> False", "2 -> 3"} <= kinds, kinds)
        for text, _ in outputs:
            ast.parse(text)
            self.assertNotEqual(ast.dump(ast.parse(text)), ast.dump(ast.parse(src)))

    def test_baseline_must_pass(self):
        self.setup_repo(self.HEAD + "        self.assertTrue(False)\n")
        res = eng(self.tmp, "mutate", "calc.py", "--test", self.TEST_CMD)
        self.assertEqual(res.returncode, 2)
        self.assertIn("baseline", res.stdout + res.stderr)


class DemandsTests(EngTestCase):
    """`eng demands`: what the owner asks of every change, each with a check or something to look at."""

    def demands(self, body):
        self.repo.write(".agents/DEMANDS.md", "# Demands\n\n## Quality\n\n" + body + "\n")
        self.repo.init()

    def test_template_holds_no_demand_until_written(self):
        self.repo.write(".agents/DEMANDS.md", (KIT / "templates" / "DEMANDS.md").read_text())
        self.repo.init()
        res = eng(self.tmp, "demands")
        self.assertEqual(res.returncode, 1)
        self.assertIn("no demands", res.stdout)

    def test_missing_file_is_not_a_pass(self):
        self.repo.write("a.txt", "x\n")
        self.repo.init()
        res = eng(self.tmp, "demands", "--run")
        self.assertEqual(res.returncode, 2)
        self.assertIn("DEMANDS.md", res.stderr)

    def test_a_demand_needs_a_check_or_something_to_look_at(self):
        self.demands("- Totals are exact — verify: `true`\n- It feels fast")
        res = eng(self.tmp, "demands")
        self.assertEqual(res.returncode, 1)
        self.assertIn("It feels fast", res.stdout)
        self.assertNotIn("Totals are exact", res.stdout)

    def test_run_fails_on_a_broken_demand_and_never_passes_a_review(self):
        self.demands("- Tests pass — verify: `true`\n- Looks calm on a phone, light\n  and dark — review: the changed screens")
        res = eng(self.tmp, "demands", "--run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertRegex(res.stdout, r"(?m)^  pass +Tests pass")
        self.assertRegex(res.stdout, r"(?m)^  LOOK +Looks calm on a phone, light and dark: the changed screens")
        self.assertIn("1/1 checked demands met; 1 needs a person to look", res.stdout)
        self.repo.write(".agents/DEMANDS.md", "## Speed\n\n- Quick — verify: `echo 900 ms; exit 3`\n")
        res = eng(self.tmp, "demands", "--run")
        self.assertEqual(res.returncode, 1)
        self.assertIn("900 ms", res.stdout)
        self.assertIn("0/1", res.stdout)

    def test_a_check_that_runs_the_demands_again_fails_instead_of_looping(self):
        self.demands(f"- Everything passes — verify: `{ENG} demands --run`")
        res = eng(self.tmp, "demands", "--run", timeout=60)
        self.assertEqual(res.returncode, 1)
        self.assertIn("runs the demands again", res.stdout)

    def test_a_demand_can_have_both_a_check_and_something_to_look_at(self):
        self.demands("- Works by keyboard — verify: `true` — review: tab through each screen")
        res = eng(self.tmp, "demands", "--run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertRegex(res.stdout, r"(?m)^  pass +Works by keyboard$")
        self.assertRegex(res.stdout, r"(?m)^  LOOK +Works by keyboard: tab through each screen$")

    def test_a_review_keeps_its_own_brackets_and_loses_only_the_pair_around_it(self):
        self.demands("- Quick — review: a phone run (none installed here)\n"
                     "- Keyboard — verify: `true` (also review: tab through it (all screens))")
        out = eng(self.tmp, "demands", "--run").stdout
        self.assertRegex(out, r"(?m)^  LOOK +Quick: a phone run \(none installed here\)$")
        self.assertRegex(out, r"(?m)^  LOOK +Keyboard: tab through it \(all screens\)$")

    def test_a_demand_not_met_yet_is_reported_without_failing_the_gate(self):
        self.demands("- Quick — verify: `false`")
        self.install_config({"fast": [{"name": "demands", "run": f"{ENG} demands --run", "required": False}], "full": []})
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("optional command:demands fail", res.stdout)

    def test_a_check_may_run_another_repositorys_demands(self):
        other = Path(tempfile.mkdtemp(prefix="eng-other-"))
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        (other / ".agents").mkdir(parents=True)
        run(["git", "init", "-q"], cwd=other)
        (other / ".agents" / "DEMANDS.md").write_text("## Quality\n\n- Fine — verify: `true`\n")
        self.demands(f"- The other one passes — verify: `{ENG} --root {other} demands --run`")
        res = eng(self.tmp, "demands", "--run")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_verify_reports_what_a_person_must_look_at_and_a_gate_that_skips_the_demands(self):
        self.demands("- Tests pass — verify: `true`\n- Looks calm — review: the changed screens")
        self.install_config({"fast": [{"name": "t", "run": "true"}], "full": []})
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("this profile does not run `eng demands --run`", res.stdout)
        self.install_config({"fast": [{"name": "demands", "run": f"{ENG} demands --run"}], "full": []})
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotIn("does not run", res.stdout)
        self.assertIn("demand needs a person to look: Looks calm: the changed screens", res.stdout)


class DetectStackTests(EngTestCase):
    def test_the_installed_kit_is_not_the_projects_language(self):
        self.repo.write(".agents/lib/eng.py", "X = 1\n")
        self.repo.write("server.mjs", "export const a = 1\n")
        self.repo.init()
        stacks = json.loads(eng(self.tmp, "detect", "--json").stdout)["stacks"]
        self.assertEqual([s["language"] for s in stacks], ["JavaScript"])


class TaskCheckTests(EngTestCase):
    """`eng task check`: every acceptance criterion names a check, and --run executes them."""

    def task(self, criteria):
        self.repo.write("TASK.md", "# T-1 — Demo\n\n## Objective\n\nx\n\n## Acceptance criteria\n\n"
                        + "\n".join(criteria) + "\n\n## Scope and non-goals\n\nnone\n")
        self.repo.init()

    def test_template_is_rejected_until_filled(self):
        self.repo.write("TASK.md", (KIT / "templates" / "TASK.md").read_text())
        self.repo.init()
        res = eng(self.tmp, "task", "check", "TASK.md")
        self.assertEqual(res.returncode, 1)
        self.assertIn("placeholder", res.stdout)

    def test_criterion_without_check_fails(self):
        self.task(["- [ ] AC1: totals are exact — verify: `true`", "- [ ] AC2: docs updated"])
        res = eng(self.tmp, "task", "check", "TASK.md")
        self.assertEqual(res.returncode, 1)
        self.assertIn("AC2", res.stdout)

    def test_run_executes_checks(self):
        self.task(["- [x] AC1: passes — verify: `true`", "- [ ] AC2: fails — verify: `false`"])
        self.assertEqual(eng(self.tmp, "task", "check", "TASK.md").returncode, 0)
        res = eng(self.tmp, "task", "check", "TASK.md", "--run")
        self.assertEqual(res.returncode, 1)
        self.assertIn("AC2", res.stdout)
        self.task(["- [x] AC1: passes — verify: `true`", "- [ ] AC2: also passes — verify: `test -f TASK.md`"])
        self.assertEqual(eng(self.tmp, "task", "check", "TASK.md", "--run").returncode, 0)

    def test_no_criteria_section_fails(self):
        self.repo.write("TASK.md", "# T\n\nNothing here.\n")
        self.repo.init()
        self.assertEqual(eng(self.tmp, "task", "check", "TASK.md").returncode, 1)


class RepoMapTests(EngTestCase):
    """`eng map`: Aider-style ranked repository map."""

    def build(self):
        self.repo.write("core/money.py", "class Money:\n    def add(self, other):\n        return other\n\n\ndef parse_amount(text):\n    return Money()\n")
        self.repo.write("billing/invoice.py", "from core.money import Money, parse_amount\n\ndef total(lines):\n    return parse_amount(lines[0])\n")
        self.repo.write("billing/refund.py", "from core.money import Money\n\ndef refund(m):\n    return Money().add(m)\n")
        self.repo.write("reports/summary.py", "from billing.invoice import total\nfrom core.money import parse_amount\n\ndef summary(x):\n    return total(x)\n")
        self.repo.write("tools/orphan.go", "package tools\n\nfunc Lonely() int { return 1 }\n")
        self.repo.init()

    def test_most_used_file_ranks_first_with_its_definitions(self):
        self.build()
        data = json.loads(eng(self.tmp, "map", "--json").stdout)
        files = [f["file"] for f in data["files"]]
        self.assertEqual(files[0], "core/money.py")
        self.assertLess(files.index("billing/invoice.py"), files.index("tools/orphan.go"))
        names = {d["name"] for d in data["files"][0]["definitions"]}
        self.assertTrue({"Money", "parse_amount", "add"} <= names)
        go = next(f for f in data["files"] if f["file"] == "tools/orphan.go")
        self.assertEqual([d["name"] for d in go["definitions"]], ["Lonely"])

    def test_token_budget_limits_output(self):
        self.build()
        small = eng(self.tmp, "map", "--tokens", "40").stdout
        large = eng(self.tmp, "map", "--tokens", "4000").stdout
        self.assertLess(len(small), len(large))
        self.assertIn("core/money.py", small)
        self.assertLessEqual(len(small) // 4, 40 + 30)

    def test_focus_pulls_in_neighbours(self):
        self.build()
        data = json.loads(eng(self.tmp, "map", "--json", "--focus", "reports/summary.py").stdout)
        files = [f["file"] for f in data["files"]]
        self.assertLess(files.index("billing/invoice.py"), files.index("billing/refund.py"))


class CheckFileTests(EngTestCase):
    """`eng check-file`: fast per-file syntax checks after an edit."""

    def test_builtin_checks_catch_syntax_errors(self):
        self.repo.write("ok.py", "x = 1\n")
        self.repo.write("bad.py", "def f(:\n")
        self.repo.write("ok.json", '{"a": 1}')
        self.repo.write("bad.json", '{"a": }')
        self.repo.write("bad.toml", "a = = 1\n")
        self.repo.write("bad.sh", "if then fi\n")
        self.repo.init()
        ok = eng(self.tmp, "check-file", "ok.py", "ok.json")
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        for name in ("bad.py", "bad.json", "bad.toml", "bad.sh"):
            res = eng(self.tmp, "check-file", name)
            self.assertEqual(res.returncode, 1, name)
            self.assertIn(name, res.stdout + res.stderr)

    def test_unknown_and_missing_files_are_not_failures(self):
        self.repo.write("notes.txt", "anything")
        self.repo.init()
        self.assertEqual(eng(self.tmp, "check-file", "notes.txt", "gone.py").returncode, 0)

    def test_configured_glob_command(self):
        self.init_basic()
        cfg = json.loads((self.tmp / ".agents" / "engineering.json").read_text())
        cfg["file_checks"] = {"*.txt": "grep -q ok {file}"}
        self.repo.write(".agents/engineering.json", json.dumps(cfg))
        self.repo.write("a.txt", "ok\n")
        self.repo.write("b.txt", "no\n")
        self.assertEqual(eng(self.tmp, "check-file", "a.txt").returncode, 0)
        self.assertEqual(eng(self.tmp, "check-file", "b.txt").returncode, 1)

    def test_hook_reports_on_stderr_with_exit_2(self):
        self.repo.write("bad.py", "def f(:\n")
        self.repo.init()
        hook = KIT / "agent-hooks" / "check-edit.py"
        payload = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(self.tmp / "bad.py")}})
        res = subprocess.run([sys.executable, str(hook)], cwd=self.tmp, input=payload, capture_output=True, text=True,
                             env={**os.environ, "INVINCIBLE_ENG": str(ENG)})
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn("bad.py", res.stderr)
        clean = json.dumps({"tool_name": "Write", "tool_input": {"file_path": str(self.tmp / "ok.py")}})
        self.repo.write("ok.py", "x = 1\n")
        res = subprocess.run([sys.executable, str(hook)], cwd=self.tmp, input=clean, capture_output=True, text=True,
                             env={**os.environ, "INVINCIBLE_ENG": str(ENG)})
        self.assertEqual((res.returncode, res.stderr), (0, ""))


@unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen not installed")
class SignedEvidenceTests(EngTestCase):
    """`eng evidence sign` and `verify --allowed-signers`: records tied to an SSH key."""

    def keypair(self, name, principal):
        keys = self.tmp.parent / f"{self.tmp.name}-keys"
        keys.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, keys, ignore_errors=True)
        key = keys / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", principal, "-f", str(key)], check=True)
        return key, f'{principal} namespaces="eng-evidence" {(keys / (name + ".pub")).read_text().strip()}\n'

    def setUp(self):
        super().setUp()
        self.init_basic()
        self.key, line = self.keypair("good", "agent@example.test")
        self.allowed = self.tmp.parent / f"{self.tmp.name}-allowed"
        self.allowed.write_text(line)
        self.addCleanup(lambda: self.allowed.unlink(missing_ok=True))

    def verify(self, *extra):
        return eng(self.tmp, "evidence", "verify", "--allowed-signers", str(self.allowed), *extra)

    def records(self):
        return sorted((self.tmp / ".agents" / "evidence").glob("*.json"))

    def test_sign_then_verify(self):
        eng(self.tmp, "verify", "--profile", "fast")
        res = eng(self.tmp, "evidence", "sign", "--key", str(self.key))
        self.assertEqual(res.returncode, 0, res.stderr)
        res = self.verify("--require-signed")
        self.assertEqual(res.returncode, 0, res.stdout)
        self.assertIn("1 signed, 0 unsigned", res.stdout)

    def test_unsigned_fails_only_when_required(self):
        eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(self.verify().returncode, 0)
        res = self.verify("--require-signed")
        self.assertEqual(res.returncode, 1)
        self.assertIn("unsigned", res.stdout)

    def test_unknown_key_and_swapped_signature_fail(self):
        eng(self.tmp, "verify", "--profile", "fast")
        eng(self.tmp, "verify", "--profile", "full")
        first, second = self.records()
        other, _ = self.keypair("other", "intruder@example.test")
        eng(self.tmp, "evidence", "sign", first.stem, "--key", str(other))
        res = self.verify()
        self.assertEqual(res.returncode, 1)
        self.assertIn("not in the allowed signers", res.stdout)
        eng(self.tmp, "evidence", "sign", second.stem, "--key", str(self.key))
        Path(str(first) + ".sig").write_bytes(Path(str(second) + ".sig").read_bytes())
        res = self.verify()
        self.assertEqual(res.returncode, 1)
        self.assertIn(f"{first.stem}: bad signature", res.stdout)

    def test_configured_key_signs_every_run(self):
        cfg_path = self.tmp / ".agents" / "engineering.json"
        cfg = json.loads(cfg_path.read_text())
        cfg["evidence"] = {"signing_key": str(self.key)}
        cfg_path.write_text(json.dumps(cfg))
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 0)
        self.assertEqual(self.verify("--require-signed").returncode, 0)

    def test_no_key_is_a_clear_error(self):
        self.repo.git("config", "gpg.format", "openpgp")  # don't pick up the machine's git SSH signing key
        eng(self.tmp, "verify", "--profile", "fast")
        res = eng(self.tmp, "evidence", "sign")
        self.assertEqual(res.returncode, 2)
        self.assertIn("no signing key", res.stderr)


class ReviewPolycore65Tests(EngTestCase):
    """Findings from CodeRabbit's review of WCKDai/polycore#65."""

    def test_failed_git_diff_is_not_a_clean_tree(self):
        self.init_basic()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a * b\n")
        self.repo.git("config", "diff.external", "false")  # the external diff tool fails, printing nothing
        snap = eng_lib.git_snapshot(self.tmp)
        self.assertTrue(snap["changed"])
        self.assertEqual(eng(self.tmp, "evidence", "fresh", "--hook").returncode, 2)

    def test_mode_change_after_verify_is_stale(self):
        self.init_basic()
        self.repo.write("tool.sh", "echo hi\n")
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 0)
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)
        (self.tmp / "tool.sh").chmod(0o755)
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 1)

    def test_crlf_rewrite_after_verify_is_stale_under_eol_normalization(self):
        self.init_basic()
        self.repo.write(".gitattributes", "*.txt text eol=lf\n")
        self.repo.git("add", ".gitattributes")
        self.repo.git("commit", "-qm", "attrs")
        self.repo.write("notes.txt", "a\nb\n")
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 0)
        (self.tmp / "notes.txt").write_bytes(b"a\r\nb\r\n")
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 1)

    def test_stop_gate_lets_go_when_evidence_cannot_be_written(self):
        self.init_basic()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 9\n")
        with unittest.mock.patch.object(eng_lib, "_writable", return_value=False):
            args = argparse.Namespace(root=str(self.tmp), action="fresh", id=None, require_head=False, hook=True,
                                      key=None, allowed_signers=None, require_signed=False)
            with contextlib.redirect_stderr(io.StringIO()) as err:
                code = eng_lib.cmd_evidence(args)
        self.assertEqual(code, 0)
        self.assertIn("cannot be written", err.getvalue())

    def test_gofmt_preset_fails_when_gofmt_is_missing(self):
        self.repo.write("go.mod", "module x\n")
        self.repo.init()
        fast, _, _ = eng_lib.detect_commands(self.tmp)
        cmd = next(c["run"] for c in fast if c["name"] == "gofmt")
        res = subprocess.run(["/bin/sh", "-c", cmd], cwd=self.tmp, capture_output=True, text=True,
                             env={**os.environ, "PATH": "/nonexistent"})
        self.assertNotEqual(res.returncode, 0)

    def test_provenance_without_dependencies_still_reports(self):
        self.repo.write("a.txt", "x\n")
        self.repo.init()
        statement = {"_type": "https://in-toto.io/Statement/v1", "predicateType": "https://slsa.dev/provenance/v1",
                     "subject": [{"name": "a.txt", "digest": {"sha256": eng_lib.sha256_file(self.tmp / "a.txt")}}],
                     "predicate": {"buildDefinition": {"resolvedDependencies": []}}}
        (self.tmp / "s.json").write_text(json.dumps(statement))
        res = eng(self.tmp, "provenance", "verify", "s.json", "a.txt")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_mutant_that_does_not_build_is_invalid_not_killed(self):
        self.repo.write("calc.py", "def f(x):\n    return x + 1\n")
        self.repo.init()
        res = eng(self.tmp, "mutate", "calc.py", "--test", "true", "--build", "false", "--json")
        data = json.loads(res.stdout)
        self.assertEqual((data["killed"], data["survived"]), (0, 0))
        self.assertEqual(data["invalid"], data["mutants"])
        self.assertIsNone(data["score"])


class FreshEvidenceTests(EngTestCase):
    """`eng evidence fresh`: has the current working state been through the gate?"""

    def test_clean_tree_is_fresh_unless_head_is_required(self):
        self.init_basic()
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)
        self.assertEqual(eng(self.tmp, "evidence", "fresh", "--require-head").returncode, 1)
        eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(eng(self.tmp, "evidence", "fresh", "--require-head").returncode, 0)

    def test_edit_after_verify_is_stale_until_verified_again(self):
        self.init_basic()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 0\n")
        stale = eng(self.tmp, "evidence", "fresh")
        self.assertEqual(stale.returncode, 1)
        self.assertIn("verify", stale.stdout + stale.stderr)
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 0)
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)
        self.repo.write("src/lib.py", "def add(a, b):\n    return b + a\n")
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 1)

    def with_remote(self):
        bare = self.tmp.parent / f"{self.tmp.name}-origin.git"
        subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True)
        self.addCleanup(shutil.rmtree, bare, ignore_errors=True)
        self.repo.git("remote", "add", "origin", str(bare))
        self.repo.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.repo.git("fetch", "-q", "origin")

    def test_committing_unverified_work_does_not_pass_the_stop_gate(self):
        # amity#23 review: a clean tree used to pass even when the agent had committed unverified edits.
        self.init_basic()
        self.with_remote()
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)  # HEAD is on the remote
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 1\n")
        self.repo.git("commit", "-qam", "unverified")
        stale = eng(self.tmp, "evidence", "fresh", "--hook")
        self.assertEqual(stale.returncode, 2)
        self.assertIn("local commit", stale.stderr)
        self.repo.git("push", "-q", "origin", "HEAD:refs/heads/main")
        self.repo.git("fetch", "-q", "origin")
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)  # shared now; CI owns it

    def test_verify_then_commit_stays_fresh(self):
        self.init_basic()
        self.with_remote()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 2\n")
        self.repo.write("src/new.py", "N = 1\n")
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 0)
        self.repo.git("add", "src/lib.py", "src/new.py")
        self.repo.git("commit", "-qm", "verified")
        res = eng(self.tmp, "evidence", "fresh", "--hook")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 3\n")
        self.repo.git("commit", "-qam", "changed after verify")
        self.assertEqual(eng(self.tmp, "evidence", "fresh", "--hook").returncode, 2)

    def test_without_a_remote_a_clean_tree_passes(self):
        self.init_basic()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 4\n")
        self.repo.git("commit", "-qam", "local")
        self.assertEqual(eng(self.tmp, "evidence", "fresh", "--hook").returncode, 0)

    def test_untracked_file_content_counts(self):
        self.init_basic()
        self.repo.write("src/new.py", "X = 1\n")
        eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)
        self.repo.write("src/new.py", "X = 2\n")
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 1)

    def test_failing_run_still_counts_as_verified(self):
        self.init_basic()
        self.repo.write("Makefile", "check:\n\t@false\n")
        self.assertEqual(eng(self.tmp, "verify", "--profile", "fast").returncode, 1)
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)

    def test_hook_mode_exits_2_with_reason(self):
        self.init_basic()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a - b\n")
        res = eng(self.tmp, "evidence", "fresh", "--hook")
        self.assertEqual(res.returncode, 2)
        self.assertIn("eng verify", res.stderr)

    def test_read_only_evidence_dir_falls_back_and_stays_fresh(self):
        """Codex's workspace sandbox makes .agents/ read-only; evidence goes to .eng-evidence/."""
        self.init_basic()
        default = self.tmp / ".agents" / "evidence"
        default.mkdir(parents=True, exist_ok=True)
        default.chmod(0o555)
        self.addCleanup(default.chmod, 0o755)
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 0\n")
        res = eng(self.tmp, "verify", "--profile", "fast")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue(list((self.tmp / ".eng-evidence").glob("*.json")))
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)
        default.chmod(0o755)
        # Outside the sandbox the default is writable again; the fallback record still counts.
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 0)
        self.assertEqual(eng(self.tmp, "evidence", "verify").returncode, 0)

    def test_unwritable_log_does_not_crash_the_gate(self):
        """A full disk once killed eng verify with a traceback; the command's result must survive."""
        self.init_basic()
        missing = self.tmp / "no-such-dir" / "logs"
        result = eng_lib.run_command(self.tmp, {"name": "check", "run": "echo hello"}, missing, 0)
        self.assertEqual(result["status"], "pass")
        self.assertIn("hello", result["tail"])
        self.assertIn("log_error", result)

    def test_unwritable_record_blocks_instead_of_crashing(self):
        self.init_basic()
        full = OSError(28, "No space left on device")
        with unittest.mock.patch.object(eng_lib, "write_evidence", side_effect=full), \
                unittest.mock.patch("sys.stderr") as err, unittest.mock.patch("sys.stdout"):
            code = eng_lib.main(["--root", str(self.tmp), "verify", "--profile", "fast"])
        self.assertEqual(code, 2)
        written = "".join(str(c.args[0]) for c in err.write.call_args_list if c.args)
        self.assertIn("could not be written", written)

    def test_tampered_record_does_not_count(self):
        self.init_basic()
        self.repo.write("src/lib.py", "def add(a, b):\n    return a + b + 0\n")
        eng(self.tmp, "verify", "--profile", "fast")
        record = sorted((self.tmp / ".agents" / "evidence").glob("*.json"))[-1]
        data = json.loads(record.read_text())
        data["verdict"]["status"] = "pass"
        data["profile"] = "full"
        record.write_text(json.dumps(data))
        self.assertEqual(eng(self.tmp, "evidence", "fresh").returncode, 1)


class PresetTests(unittest.TestCase):
    """`eng init` starter commands: only each ecosystem's standard commands, only when its manifest exists."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="eng-preset-"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def runs(self, profile="fast"):
        fast, full, _ = eng_lib.detect_commands(self.root)
        return [c["run"] for c in (fast if profile == "fast" else full)]

    def test_go_adds_vet_and_gofmt(self):
        self.write("go.mod", "module x\n")
        self.assertEqual(self.runs(), ['out=$(gofmt -l .) && test -z "$out"', "go vet ./...", "go test ./..."])

    def test_gradle_wrapper_runs_check(self):
        self.write("build.gradle.kts")
        self.write("gradlew", "#!/bin/sh\n")
        self.assertEqual(self.runs(), ["./gradlew check"])

    def test_maven_prefers_wrapper(self):
        self.write("pom.xml", "<project/>")
        self.assertEqual(self.runs(), ["mvn -q verify"])
        self.write("mvnw", "#!/bin/sh\n")
        self.assertEqual(self.runs(), ["./mvnw -q verify"])

    def test_dotnet_solution(self):
        self.write("App.sln")
        self.assertEqual(self.runs(), ["dotnet test"])

    def test_elixir_and_ruby(self):
        self.write("mix.exs")
        self.assertEqual(self.runs(), ["mix format --check-formatted", "mix test"])
        shutil.rmtree(self.root); self.root.mkdir()
        self.write("Gemfile"); self.write("Rakefile")
        self.assertEqual(self.runs(), ["bundle exec rake"])

    def test_deno(self):
        self.write("deno.json", "{}")
        self.assertEqual(self.runs(), ["deno lint", "deno test"])

    def test_bun_text_lockfile_and_typescript_without_script(self):
        self.write("package.json", json.dumps({"scripts": {"test": "x"}, "devDependencies": {"typescript": "5"}}))
        self.write("bun.lock", "{}")
        self.write("tsconfig.json", "{}")
        self.assertEqual(self.runs(), ["bun run test", "bunx tsc --noEmit"])

    def test_typescript_script_is_not_duplicated(self):
        self.write("package.json", json.dumps({"scripts": {"typecheck": "tsc", "test": "x"}, "devDependencies": {"typescript": "5"}}))
        self.write("tsconfig.json", "{}")
        self.assertEqual(self.runs(), ["npm run typecheck", "npm run test"])

    def test_uv_project_runs_pytest_through_uv(self):
        self.write("pyproject.toml", "[project]\nname='x'\n[tool.pytest.ini_options]\n")
        self.write("uv.lock")
        self.write("tests/test_x.py", "def test_x():\n    pass\n")
        self.assertIn("uv run pytest -q", self.runs())

    def test_nothing_detected_is_empty(self):
        self.write("README.md", "hi")
        self.assertEqual(self.runs(), [])


class InvincibleInstallTests(EngTestCase):
    def install(self, *flags):
        res = run([str(KIT / "install.sh"), "--target", str(self.tmp), *flags], cwd=KIT)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def test_install_ships_standard_templates_and_guard(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.init()
        self.install()
        agents = self.tmp / ".agents"
        self.assertEqual((agents / "STANDARD.md").read_text(), (KIT / "STANDARD.md").read_text())
        for name in ("AGENTS.md", "TASK.md", "ADR.md", "pull_request_template.md"):
            self.assertTrue((agents / "templates" / name).exists(), name)
        self.assertTrue((agents / "agent-hooks" / "claude-guard.py").exists())
        self.assertIn(".agents/STANDARD.md", (self.tmp / "AGENTS.md").read_text())
        self.assertFalse((self.tmp / ".claude" / "settings.json").exists())

    def test_claude_guard_merges_settings_once(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.write(".claude/settings.json", json.dumps({"model": "keep-me", "hooks": {"Stop": []}}))
        self.repo.init()
        self.install("--claude-guard")
        self.install("--claude-guard")
        settings = json.loads((self.tmp / ".claude" / "settings.json").read_text())
        self.assertEqual(settings["model"], "keep-me")
        self.assertEqual(settings["hooks"]["Stop"], [])
        guards = [h for e in settings["hooks"]["PreToolUse"] for h in e["hooks"] if "claude-guard.py" in h["command"]]
        self.assertEqual(len(guards), 1)

    def test_claude_guard_refuses_unparseable_settings(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.write(".claude/settings.json", "{ not json")
        self.repo.init()
        res = run([str(KIT / "install.sh"), "--target", str(self.tmp), "--claude-guard"], cwd=KIT)
        self.assertNotEqual(res.returncode, 0)
        self.assertEqual((self.tmp / ".claude" / "settings.json").read_text(), "{ not json")

    def test_installed_guard_blocks_evidence_edits(self):
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.init()
        self.install()
        target = "/".join([".agents", "evidence", "x.json"])
        payload = json.dumps({"tool_name": "Write", "tool_input": {"file_path": target}})
        out = subprocess.run([sys.executable, str(self.tmp / ".agents" / "agent-hooks" / "claude-guard.py")],
                             input=payload, capture_output=True, text=True)
        self.assertEqual(json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"], "deny")


def _sim(name, kind, udid, state="Shutdown"):
    return {"name": name, "udid": udid, "state": state, "isAvailable": True,
            "deviceTypeIdentifier": f"com.apple.CoreSimulator.SimDeviceType.{kind}"}


SIMS = {"devices": {
    "com.apple.CoreSimulator.SimRuntime.iOS-26-1": [_sim("iPhone 17 Pro", "iPhone-17-Pro", "old-phone")],
    "com.apple.CoreSimulator.SimRuntime.iOS-27-0": [
        _sim("Phren iPhone 17 Pro", "iPhone-17-Pro", "personal-phone"),
        _sim("iPhone 18 Pro", "iPhone-18-Pro", "std-phone"),
        _sim("iPad Pro 13-inch (M6)", "iPad-Pro-13-inch-M6", "std-pad"),
    ],
    "com.apple.CoreSimulator.SimRuntime.watchOS-27-2": [_sim("Apple Watch Ultra 4 (49mm)", "Apple-Watch-Ultra-4-49mm", "watch")],
}}


class AppleTests(unittest.TestCase):
    """`eng apple`: simulator choice, destinations and platform detection from Xcode projects."""

    def test_ios_prefers_newest_runtime_and_standard_names(self):
        self.assertEqual(eng_lib.choose_simulator(SIMS, "ios")["udid"], "std-phone")

    def test_dedicated_eng_simulator_wins(self):
        sims = json.loads(json.dumps(SIMS))
        sims["devices"]["com.apple.CoreSimulator.SimRuntime.iOS-27-0"].append(_sim("eng iPhone", "iPhone-17-Pro", "eng-phone"))
        self.assertEqual(eng_lib.choose_simulator(sims, "ios")["udid"], "eng-phone")

    def test_ipados_needs_an_ipad_and_watchos_its_runtime(self):
        self.assertEqual(eng_lib.choose_simulator(SIMS, "ipados")["udid"], "std-pad")
        self.assertEqual(eng_lib.choose_simulator(SIMS, "watchos")["udid"], "watch")
        no_pad = {"devices": {k: [d for d in v if "iPad" not in d["name"]] for k, v in SIMS["devices"].items()}}
        self.assertIsNone(eng_lib.choose_simulator(no_pad, "ipados"))
        self.assertIsNone(eng_lib.choose_simulator(SIMS, "visionos"))

    def test_deployment_target_excludes_older_runtimes(self):
        self.assertEqual(eng_lib.choose_simulator(SIMS, "ios", (26, 1))["udid"], "std-phone")
        self.assertIsNone(eng_lib.choose_simulator(SIMS, "ios", (27, 2)))
        self.assertEqual(eng_lib.choose_simulator(SIMS, "ios", (26, 0), )["udid"], "std-phone")

    def test_deployment_target_from_pbxproj(self):
        root = Path(tempfile.mkdtemp(prefix="eng-apple-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "A.xcodeproj").mkdir()
        (root / "A.xcodeproj" / "project.pbxproj").write_text(
            "IPHONEOS_DEPLOYMENT_TARGET = 17.0;\nIPHONEOS_DEPLOYMENT_TARGET = 18.2;\nMACOSX_DEPLOYMENT_TARGET = 14.0;\n")
        self.assertEqual(eng_lib.apple_deployment_target(root, "ios"), (18, 2))
        self.assertEqual(eng_lib.apple_deployment_target(root, "macos"), (14, 0))
        self.assertIsNone(eng_lib.apple_deployment_target(root, "watchos"))

    def test_destinations(self):
        self.assertEqual(eng_lib.apple_destination("macos", None), "platform=macOS")
        self.assertEqual(eng_lib.apple_destination("ios", {"udid": "abc"}), "platform=iOS Simulator,id=abc")
        self.assertEqual(eng_lib.apple_destination("ipados", {"udid": "p"}), "platform=iOS Simulator,id=p")
        self.assertEqual(eng_lib.apple_destination("watchos", {"udid": "w"}), "platform=watchOS Simulator,id=w")

    def test_platforms_from_pbxproj(self):
        root = Path(tempfile.mkdtemp(prefix="eng-apple-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        proj = root / "App.xcodeproj"
        proj.mkdir()
        (proj / "project.pbxproj").write_text(
            'SDKROOT = iphoneos;\nTARGETED_DEVICE_FAMILY = "1,2";\n'
            'SUPPORTED_PLATFORMS = "macosx iphoneos iphonesimulator";\nSDKROOT = macosx;\n')
        self.assertEqual(eng_lib.apple_platforms(root), ["ios", "ipados", "macos"])

    def test_xcode_presets_use_eng_apple(self):
        root = Path(tempfile.mkdtemp(prefix="eng-apple-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "App.xcodeproj").mkdir()
        (root / "App.xcodeproj" / "project.pbxproj").write_text('SDKROOT = iphoneos;\nTARGETED_DEVICE_FAMILY = "1,2";\n')
        fast, _, _ = eng_lib.detect_commands(root)
        self.assertEqual([c["run"] for c in fast],
                         ["./.agents/bin/eng apple test --platform ios",
                          "./.agents/bin/eng apple test --platform ipados"])

    def test_swift_package_builds_then_tests(self):
        root = Path(tempfile.mkdtemp(prefix="eng-apple-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        (root / "Package.swift").write_text("// swift-tools-version:6.0\n")
        fast, _, _ = eng_lib.detect_commands(root)
        self.assertEqual([c["run"] for c in fast], ["swift build", "swift test"])


class HarnessHookTests(EngTestCase):
    """`--guard` writes each harness's hook config, and the commands written there actually work."""

    def setUp(self):
        super().setUp()
        self.repo.write("Makefile", "check:\n\t@true\n")
        self.repo.init()

    def install(self, *flags, ok=True):
        res = run([str(KIT / "install.sh"), "--target", str(self.tmp), *flags], cwd=KIT)
        if ok:
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        return res

    def config(self, rel_path):
        return json.loads((self.tmp / rel_path).read_text())

    def commands(self, rel_path, event):
        return [h["command"] for e in self.config(rel_path)["hooks"].get(event, []) for h in e["hooks"]]

    def test_all_harnesses_and_stop_gate_once(self):
        self.install("--guard", "claude,codex,gemini,goose", "--stop-gate")
        self.install("--guard", "claude,codex,gemini,goose", "--stop-gate")
        self.assertEqual(len(self.commands(".claude/settings.json", "PreToolUse")), 1)
        self.assertEqual(len(self.commands(".claude/settings.json", "Stop")), 1)
        self.assertEqual(len(self.commands(".claude/settings.json", "PostToolUse")), 1)
        self.assertEqual(len(self.commands(".codex/hooks.json", "PreToolUse")), 1)
        self.assertEqual(len(self.commands(".codex/hooks.json", "Stop")), 1)
        gemini = self.config(".gemini/settings.json")
        self.assertEqual(sorted(gemini["hooks"]), ["AfterAgent", "AfterTool", "BeforeTool"])
        self.assertEqual(gemini["hooks"]["BeforeTool"][0]["matcher"], "run_shell_command|write_file|replace")
        self.assertEqual(gemini["context"]["fileName"], ["AGENTS.md", "GEMINI.md"])
        self.assertEqual(len(self.commands(".agents/plugins/invincible/hooks/hooks.json", "Stop")), 1)
        claude_md = (self.tmp / "CLAUDE.md").read_text()
        self.assertEqual(claude_md.count("@AGENTS.md"), 1)

    def test_instruction_wiring_keeps_existing_content(self):
        self.repo.write("CLAUDE.md", "# Team rules\nBe kind.\n")
        self.repo.write(".gemini/settings.json", json.dumps({"context": {"fileName": "CONTEXT.md"}, "theme": "x"}))
        self.install("--agents", "claude,gemini")
        self.install("--agents", "claude,gemini")
        text = (self.tmp / "CLAUDE.md").read_text()
        self.assertTrue(text.startswith("# Team rules\nBe kind.\n"))
        self.assertEqual(text.count("@AGENTS.md"), 1)
        settings = self.config(".gemini/settings.json")
        self.assertEqual(settings["context"]["fileName"], ["AGENTS.md", "CONTEXT.md"])
        self.assertEqual(settings["theme"], "x")

    def test_native_agents_need_nothing_installed(self):
        res = self.install("--agents", "agy")
        self.assertIn("Antigravity reads AGENTS.md", res.stdout)
        self.assertFalse((self.tmp / ".gemini").exists())
        self.assertTrue((self.tmp / ".agents" / "skills" / "apple-platforms" / "SKILL.md").exists())

    def test_opencode_rules_go_last_once_and_keep_user_rules(self):
        mine = {"action": "shell", "resource": "npm *", "effect": "allow"}
        allow_all = {"action": "shell", "resource": "*", "effect": "allow"}
        self.repo.write(".opencode/opencode.json", json.dumps({"theme": "x", "permissions": [mine]}))
        self.install("--agents", "opencode")
        cfg = self.config(".opencode/opencode.json")
        ours = eng_lib.opencode_rules()
        self.assertEqual(cfg["theme"], "x")
        self.assertEqual(cfg["permissions"], [mine] + ours)
        # A later allow-all would win (last match wins), so a rerun moves the rules back to the end.
        cfg["permissions"].append(allow_all)
        (self.tmp / ".opencode" / "opencode.json").write_text(json.dumps(cfg))
        res = self.install("--agents", "opencode")
        self.assertEqual(self.config(".opencode/opencode.json")["permissions"], [mine, allow_all] + ours)
        res = self.install("--agents", "opencode")
        self.assertIn("already has the Invincible rules", res.stdout)

    def test_cursor_hooks_are_flat_once_and_keep_user_hooks(self):
        mine = {"command": "./my-hook.sh"}
        self.repo.write(".cursor/hooks.json", json.dumps({"hooks": {"preToolUse": [mine], "stop": [mine]}}))
        res = self.install("--agents", "cursor", "--stop-gate")
        self.install("--agents", "cursor", "--stop-gate")
        cfg = self.config(".cursor/hooks.json")
        self.assertEqual(cfg["version"], 1)
        self.assertEqual(cfg["hooks"]["stop"], [mine], "Cursor gets no stop gate")
        self.assertEqual(cfg["hooks"]["preToolUse"][0], mine)
        self.assertEqual(len(cfg["hooks"]["preToolUse"]), 2)
        self.assertEqual(set(cfg["hooks"]["preToolUse"][1]), {"command"})
        self.assertIn("no blocking stop event", res.stdout)

    def test_written_cursor_guard_blocks_the_payloads_cursor_sends(self):
        """Payload shapes captured from cursor-agent 2026.12.10 preToolUse (cwd is empty)."""
        self.install("--agents", "cursor")
        cmd = self.config(".cursor/hooks.json")["hooks"]["preToolUse"][0]["command"]
        base = {"hook_event_name": "preToolUse", "cwd": "", "workspace_roots": [str(self.tmp)]}
        cases = [({"tool_name": "Shell", "tool_input": {"command": "git add -A", "cwd": ""}}, 2),
                 ({"tool_name": "Write", "tool_input": {"file_path": str(self.tmp / ".agents/evidence/x.json"),
                                                        "content": "{}"}}, 2),
                 ({"tool_name": "Shell", "tool_input": {"command": "git reset --hard", "cwd": ""}}, 2),
                 ({"tool_name": "Read", "tool_input": {"file_path": str(self.tmp / ".agents/evidence/x.json")}}, 0),
                 ({"tool_name": "Shell", "tool_input": {"command": "git add a.txt", "cwd": ""}}, 0),
                 ({"tool_name": "Write", "tool_input": {"file_path": str(self.tmp / "notes.txt"), "content": "ok"}}, 0)]
        for payload, code in cases:
            res = subprocess.run(["sh", "-c", cmd], cwd=self.tmp, input=json.dumps({**base, **payload}),
                                 capture_output=True, text=True)
            self.assertEqual(res.returncode, code, (payload, res.stderr))

    def test_auto_detects_cursor_by_its_cli_or_rules(self):
        env = self.fake_path("cursor-agent")
        res = subprocess.run([str(KIT / "install.sh"), "--target", str(self.tmp), "--agents", "auto"],
                             cwd=KIT, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((self.tmp / ".cursor" / "hooks.json").exists())

    def test_opencode_jsonc_is_not_edited(self):
        self.repo.write(".opencode/opencode.jsonc", "{ // mine\n}\n")
        res = self.install("--agents", "opencode", ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("opencode.jsonc", res.stderr)
        self.assertFalse((self.tmp / ".opencode" / "opencode.json").exists())

    def test_opencode_rules_agree_with_the_guard(self):
        """Evaluate the rules the way OpenCode 2.4.5 did live (`*` = any text, last match wins)."""
        sys.path.insert(0, str(KIT / "agent-hooks"))
        import guard

        def opencode(action, resource):
            effect = None
            for rule in eng_lib.opencode_rules():
                pattern = re.escape(rule["resource"]).replace(r"\*", ".*")
                if rule["action"] == action and re.fullmatch(pattern, resource, re.S):
                    effect = rule["effect"]
            return effect

        commands = ["git add -A", "git add -A .", "git add .", "git add --all", "git add src -u",
                    "git commit -m x --no-verify", "git commit -n -m x", "git push --no-verify origin main",
                    "git stash", "git stash push -m x", "git reset --hard HEAD~1", "git clean -fd",
                    "git checkout .", "git restore .", "git push --force origin x", "git push -f",
                    "git push --force-with-lease origin x", "git -C ../other add -A",
                    "git -C sub commit --no-verify -m x", "git -C sub reset --hard", "git -C sub add a.txt",
                    "git add a.txt", "git add .gitignore", "git stash list", "git commit -m 'note -n'",
                    "git push origin main", "git push --follow-tags", "git reset --soft HEAD~1",
                    "git clean -n", "git checkout main", "git restore src/a.py"]
        for command in commands:
            self.assertEqual(opencode("shell", command), guard.check_bash(command)[0], command)
        for path in (".agents/evidence/x.json", "/r/.agents/evidence/a/b.json", "/r/.eng-evidence/x",
                     ".agents/engineering.json", "src/a.py", ".agents/evidence.md"):
            self.assertEqual(opencode("edit", path), guard.check_write(path)[0], path)

    def test_written_post_edit_commands_report_syntax_errors(self):
        self.install("--agents", "claude,gemini")
        self.repo.write("bad.py", "def f(:\n")
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.tmp)}
        for path, event in ((".claude/settings.json", "PostToolUse"), (".gemini/settings.json", "AfterTool")):
            cmd = self.commands(path, event)[0]
            payload = json.dumps({"tool_name": "Edit", "tool_input": {"file_path": str(self.tmp / "bad.py")}})
            res = subprocess.run(["sh", "-c", cmd], cwd=self.tmp, env=env, input=payload, capture_output=True, text=True)
            self.assertEqual(res.returncode, 2, (path, res.stderr))
            self.assertIn("bad.py", res.stderr)

    def fake_path(self, *clis):
        bindir = self.tmp.parent / f"{self.tmp.name}-bin"
        bindir.mkdir(exist_ok=True)
        self.addCleanup(shutil.rmtree, bindir, ignore_errors=True)
        for cli in clis:
            (bindir / cli).write_text("#!/bin/sh\nexit 0\n")
            (bindir / cli).chmod(0o755)
        # Keep only system tools on PATH so the user's real agent CLIs don't leak into the test.
        return {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin:/usr/sbin:/sbin"}

    def test_auto_wires_agents_found_on_path_or_in_repo(self):
        self.repo.write("GEMINI.md", "rules\n")
        env = self.fake_path("codex")
        res = subprocess.run([str(KIT / "install.sh"), "--target", str(self.tmp), "--agents", "auto", "--stop-gate"],
                             cwd=KIT, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertTrue((self.tmp / ".codex" / "hooks.json").exists())
        self.assertTrue((self.tmp / ".gemini" / "settings.json").exists())
        self.assertFalse((self.tmp / "CLAUDE.md").exists(), "claude was neither installed nor configured")
        self.assertIn("auto-detected", res.stdout)

    def test_auto_with_nothing_found_wires_nothing(self):
        env = self.fake_path()
        res = subprocess.run([str(KIT / "install.sh"), "--target", str(self.tmp), "--agents", "auto"],
                             cwd=KIT, env=env, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("no agents detected", res.stdout)
        self.assertFalse((self.tmp / ".codex").exists())

    def test_install_copies_no_bytecode_and_ignores_it(self):
        kit = Path(tempfile.mkdtemp(prefix="eng-kit-")) / "kit"
        self.addCleanup(shutil.rmtree, kit.parent, ignore_errors=True)
        shutil.copytree(KIT, kit, ignore=shutil.ignore_patterns("__pycache__"))
        for sub in ("agent-hooks", "lib"):
            (kit / sub / "__pycache__").mkdir()
            (kit / sub / "__pycache__" / "guard.cpython-311.pyc").write_bytes(b"x")
        res = run([str(kit / "install.sh"), "--target", str(self.tmp)], cwd=kit)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertEqual(list((self.tmp / ".agents").rglob("__pycache__")), [])
        self.assertIn(".agents/**/__pycache__/", (self.tmp / ".gitignore").read_text().splitlines())

    def test_bootstrap_checklist_is_installed(self):
        self.install()
        text = (self.tmp / ".agents" / "BOOTSTRAP.md").read_text()
        for step in ("eng doctor", "eng verify --profile fast", "AGENTS.md", "eng map", "DEMANDS.md"):
            self.assertIn(step, text)

    def test_claude_guard_flag_is_an_alias(self):
        self.install("--claude-guard")
        self.assertIn("claude-guard.py", self.commands(".claude/settings.json", "PreToolUse")[0])

    def test_unknown_harness_and_stop_gate_alone_are_errors(self):
        self.assertEqual(self.install("--guard", "vim", ok=False).returncode, 2)
        self.assertEqual(self.install("--stop-gate", ok=False).returncode, 2)

    def test_written_guard_commands_block_from_a_subdirectory(self):
        self.install("--guard", "codex,gemini,goose")
        sub = self.tmp / "src"
        sub.mkdir(exist_ok=True)
        payload = json.dumps({"tool_name": "shell", "tool_input": {"command": ["git", "add", "-A"]}})
        for path, event in ((".codex/hooks.json", "PreToolUse"), (".gemini/settings.json", "BeforeTool"),
                            (".agents/plugins/invincible/hooks/hooks.json", "PreToolUse")):
            cmd = self.commands(path, event)[0]
            res = subprocess.run(["sh", "-c", cmd], cwd=sub, input=payload, capture_output=True, text=True)
            self.assertEqual(res.returncode, 2, (path, res.stderr))

    def test_written_stop_commands_enforce_fresh_evidence(self):
        self.install("--guard", "claude,codex,gemini", "--stop-gate")
        self.repo.write("src/new.py", "X = 1\n")
        env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.tmp)}
        for path, event in ((".claude/settings.json", "Stop"), (".codex/hooks.json", "Stop"),
                            (".gemini/settings.json", "AfterAgent")):
            cmd = self.commands(path, event)[0]
            stale = subprocess.run(["sh", "-c", cmd], cwd=self.tmp, env=env, capture_output=True, text=True)
            self.assertEqual(stale.returncode, 2, (path, stale.stdout, stale.stderr))
            self.assertIn("eng verify", stale.stderr)
        eng(self.tmp, "verify", "--profile", "fast")
        for path, event in ((".claude/settings.json", "Stop"), (".codex/hooks.json", "Stop"),
                            (".gemini/settings.json", "AfterAgent")):
            cmd = self.commands(path, event)[0]
            fresh = subprocess.run(["sh", "-c", cmd], cwd=self.tmp, env=env, capture_output=True, text=True)
            self.assertEqual(fresh.returncode, 0, (path, fresh.stdout, fresh.stderr))


class SkillTests(unittest.TestCase):
    def test_skills_have_frontmatter_and_required_sections(self):
        skills = sorted((KIT / "skills").glob("*/SKILL.md"))
        self.assertEqual(len(skills), 17)
        for path in skills:
            text = path.read_text(encoding="utf-8")
            self.assertTrue(text.startswith("---\n"), path)
            front, body = text.split("---", 2)[1], text.split("---", 2)[2]
            self.assertIn("name:", front, path)
            self.assertIn("description:", front, path)
            self.assertIn(f"name: {path.parent.name}", front, path)
            self.assertLessEqual(len(text.splitlines()), 150, path)
            for heading in ("## Activate when", "## Permissions", "## Verification", "## Done when"):
                self.assertIn(heading, body, f"{path} missing {heading}")

    def test_scanner_configs_exist(self):
        self.assertTrue((CONFIGS / "semgrep.yml").exists())
        self.assertTrue((CONFIGS / "gitleaks.toml").exists())
        self.assertTrue((KIT / "ci" / "agent-verify.yml").exists())


class ScannerTests(EngTestCase):
    def setUp(self):
        super().setUp()
        if not shutil.which("semgrep"):
            self.skipTest("semgrep not installed")
        self.init_basic()

    def test_semgrep_finds_shell_true(self):
        self.repo.write("bad.py", "import subprocess\nsubprocess.run('echo x', shell=True)\n")
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "true", "run": "true"}], "full": [{"name": "true", "run": "true"}]},
            "security": {"required": ["semgrep"], "optional": []},
        }))
        res = eng(self.tmp, "security", "--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        semgrep = next(r for r in data["results"] if r["tool"] == "semgrep")
        self.assertEqual(semgrep["status"], "findings")
        self.assertGreaterEqual(semgrep["findings"], 1)

    def test_new_rules_have_positive_and_negative_fixtures(self):
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "true", "run": "true"}], "full": [{"name": "true", "run": "true"}]},
            "security": {"required": ["semgrep"], "optional": []},
        }))
        positive = KIT / "evals" / "security-fixtures" / "positive"
        negative = KIT / "evals" / "security-fixtures" / "negative"
        for path in positive.iterdir():
            shutil.copy2(path, self.tmp / path.name)
        res = eng(self.tmp, "security", "--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        semgrep = next(r for r in data["results"] if r["tool"] == "semgrep")
        self.assertGreaterEqual(semgrep["findings"], 3)
        for path in (self.tmp / p.name for p in positive.iterdir()):
            path.unlink()
        for path in negative.iterdir():
            shutil.copy2(path, self.tmp / path.name)
        res = eng(self.tmp, "security", "--json")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        semgrep = next(r for r in data["results"] if r["tool"] == "semgrep")
        self.assertEqual(semgrep["status"], "pass")


class GitleaksTests(EngTestCase):
    def setUp(self):
        super().setUp()
        if not shutil.which("gitleaks"):
            self.skipTest("gitleaks not installed")
        self.init_basic()

    def test_gitleaks_finds_tracked_secret(self):
        self.repo.write("leak.py", 'KEY = "ghp_7Qm2Kd9Xp4Vb8Nz3Rc6Tf1Lw5Hs0Jg2Yd4Ae"\n')
        self.repo.stage("leak.py")
        self.repo.git("commit", "-qm", "leak")
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "true", "run": "true"}], "full": [{"name": "true", "run": "true"}]},
            "security": {"required": ["gitleaks"], "optional": []},
        }))
        res = eng(self.tmp, "security", "--json")
        self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        gl = next(r for r in data["results"] if r["tool"] == "gitleaks")
        self.assertEqual(gl["status"], "findings")
        self.assertGreaterEqual(gl["findings"], 1)


    # Hardening from WCKDai/platform's fork (LAB-1).
    def config_gitleaks_only(self):
        self.repo.write(".agents/engineering.json", json.dumps({
            "schema": "eng-config/v1",
            "commands": {"fast": [{"name": "true", "run": "true"}], "full": [{"name": "true", "run": "true"}]},
            "security": {"required": ["gitleaks"], "optional": []},
        }))

    def test_tracked_build_paths_are_scanned_and_no_copy_is_left_in_evidence(self):
        self.repo.write("dist/config.js", 'const k = "ghp_7Qm2Kd9Xp4Vb8Nz3Rc6Tf1Lw5Hs0Jg2Yd4Ae";\n')
        self.repo.git("add", "-f", "dist/config.js")
        self.repo.git("commit", "-qm", "built file")
        self.repo.write("dist/config.js", "const k = null;\n")  # disk clean; the commit still holds it
        self.config_gitleaks_only()
        res = eng(self.tmp, "security", "--json")
        gl = next(r for r in json.loads(res.stdout)["results"] if r["tool"] == "gitleaks")
        self.assertEqual(gl["status"], "findings", gl)
        evidence = self.tmp / ".agents" / "evidence"
        self.assertEqual(list(evidence.rglob("gitleaks-tree")), [])
        self.assertEqual([p for p in evidence.rglob("config.js")], [])
        report = next(evidence.rglob("gitleaks.json"))
        self.assertEqual({f["File"] for f in json.loads(report.read_text())}, {"dist/config.js"})

    def test_unreadable_index_is_an_error_not_a_pass(self):
        self.config_gitleaks_only()
        (self.tmp / ".git" / "index").write_bytes(b"garbage")
        res = eng(self.tmp, "security", "--json")
        gl = next(r for r in json.loads(res.stdout)["results"] if r["tool"] == "gitleaks")
        self.assertEqual(gl["status"], "error", gl)


class LockfileDiscovery(unittest.TestCase):
    """osv-scanner is driven by explicit lockfiles so a worktree checkout still scans."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="eng-lock-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = Repo(self.tmp)

    def test_finds_project_lockfiles_and_skips_vendored_trees(self):
        self.repo.write("Cargo.lock", "[[package]]\nname = \"fixture\"\n")
        self.repo.write("web/package-lock.json", "{\"lockfileVersion\": 3}\n")
        self.repo.write("README.md", "# fixture\n")
        self.repo.write(".gitignore", "generated/\n")
        # Vendored, generated and evidence copies of a lockfile are not project inputs.
        self.repo.write("web/node_modules/dep/package-lock.json", "{}\n")
        self.repo.write(".worktrees/task/Cargo.lock", "x\n")
        self.repo.write(".agents/evidence/run/gitleaks-tree/Cargo.lock", "x\n")
        self.repo.init()
        # Untracked but real lockfiles count; ignored ones do not.
        self.repo.write("svc/uv.lock", "version = 1\n")
        self.repo.write("generated/pnpm-lock.yaml", "lockfileVersion: 9\n")
        self.assertEqual(eng_lib.lockfiles(self.tmp), ["Cargo.lock", "svc/uv.lock", "web/package-lock.json"])

    def test_empty_repository_falls_back_to_a_source_scan(self):
        self.repo.write("README.md", "# fixture\n")
        self.repo.init()
        self.assertEqual(eng_lib.lockfiles(self.tmp), [])

    def test_scan_args_keep_the_walk_then_fall_back_to_lockfiles(self):
        self.repo.write("Cargo.lock", "[[package]]\nname = \"fixture\"\n")
        # A colon in a directory name must not read as an explicit parser type.
        self.repo.write("services/api:v2/package-lock.json", "{\"lockfileVersion\": 3}\n")
        self.repo.init()
        out = self.tmp / "out.json"
        walk = eng_lib.osv_scan_args("osv-scanner", self.tmp, out)
        self.assertIn("--recursive", walk)
        self.assertEqual(walk[-1], str(self.tmp))
        self.assertNotIn("-L", walk, "the walk must stay the first pass, unfiltered")

        fallback = eng_lib.osv_lockfile_args("osv-scanner", self.tmp, out)
        explicit = [fallback[i + 1] for i, a in enumerate(fallback) if a == "-L"]
        self.assertEqual(explicit, [":Cargo.lock", ":services/api:v2/package-lock.json"])
        self.assertNotIn(str(self.tmp), fallback, "the fallback must not re-run the walk")


class NoGitWalk(unittest.TestCase):
    """A copy without git (an archive, a synced folder) is walked: it skips what a checkout's file list
    skips. Ported from CREED 283f79c, plus the .eng-evidence fallback location."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="eng-nogit-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.repo = Repo(self.tmp)
        # No repository above the copy may answer for it either.
        ceiling = unittest.mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.tmp.parent)})
        ceiling.start()
        self.addCleanup(ceiling.stop)
        self.repo.write("src/app.py", "print('hi')\n")
        self.repo.write(".agents/engineering.json", "{}\n")
        # An earlier run's evidence: its gitleaks scan tree holds hard links of what that run scanned.
        earlier = "/".join([".agents", "evidence", "20261127T000547Z-nogit"])
        self.repo.write(f"{earlier}/gitleaks-tree/src/app.py", "print('hi')\n")
        self.repo.write(f"{earlier}/gitleaks.json", "[]\n")
        self.repo.write(".eng-evidence/20261127T000600Z-nogit.json", "{}\n")
        self.repo.write("web/node_modules/dep/index.js", "x\n")
        self.assertFalse(eng_lib.git(self.tmp, "rev-parse", "--git-dir").ok, "the copy must have no git")

    def test_earlier_evidence_is_not_walked_again(self):
        self.assertEqual(sorted(eng_lib.tracked_files(self.tmp)), [".agents/engineering.json", "src/app.py"])

    def test_a_scan_tree_holds_no_earlier_scan_tree(self):
        dest = self.tmp / ".agents" / "evidence" / "20261127T010000Z-nogit" / "gitleaks-tree"
        eng_lib.make_tracked_tree(self.tmp, dest)
        found = sorted(p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file())
        self.assertEqual(found, [".agents/engineering.json", "src/app.py"])


if __name__ == "__main__":
    unittest.main()
