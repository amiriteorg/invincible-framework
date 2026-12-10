import tempfile
import unittest
from pathlib import Path

from walker import list_files


class WalkPruneTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for rel in ("src/app.py", ".agents/engineering.json",
                    ".agents/evidence/run-1/gitleaks-tree/src/app.py", ".agents/evidence/run-1.json",
                    "web/node_modules/dep/index.js"):
            path = self.root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("x")

    def tearDown(self):
        self.tmp.cleanup()

    def test_skipped_paths_are_not_walked(self):
        self.assertEqual(list_files(self.root), [".agents/engineering.json", "src/app.py"])

    def test_a_similar_name_is_not_skipped(self):
        (self.root / ".agents" / "evidence-notes.md").write_text("keep")
        self.assertIn(".agents/evidence-notes.md", list_files(self.root))
