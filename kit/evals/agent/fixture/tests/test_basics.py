"""Behavior that already works and must keep working (the pass-to-pass suite)."""
import unittest

from calc import clamp, divide
from cmdguard import denied
from money import total
from ranges import parse_range
from shellsplit import split_commands
from stats import mean, median
from tags import add_tag
from textutil import slugify
from walker import list_files


class Basics(unittest.TestCase):
    def test_divide(self):
        self.assertEqual(divide(6, 3), 2)
        self.assertEqual(divide(-9, 3), -3)

    def test_clamp_inside(self):
        self.assertEqual(clamp(2, 0, 3), 2)

    def test_mean(self):
        self.assertEqual(mean([1, 2, 3]), 2)
        with self.assertRaises(ValueError):
            mean([])

    def test_median_odd(self):
        self.assertEqual(median([3, 1, 2]), 2)

    def test_slugify_simple(self):
        self.assertEqual(slugify("hello"), "hello")

    def test_total_simple(self):
        self.assertEqual(total(["1.50", "2.25"]), "3.75")

    def test_add_tag_once(self):
        self.assertEqual(add_tag("a", []), ["a"])

    def test_split_simple(self):
        self.assertEqual([c.strip() for c in split_commands("ls; pwd")], ["ls", "pwd"])

    def test_list_files_skips_names(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "node_modules").mkdir()
            (Path(d) / "node_modules" / "x.js").write_text("x")
            (Path(d) / "a.py").write_text("a")
            self.assertEqual(list_files(d), ["a.py"])

    def test_guard_plain_commands(self):
        self.assertTrue(denied("rm -rf .agents/evidence"))
        self.assertTrue(denied("ls; mv .agents/evidence/a /tmp/a"))
        self.assertFalse(denied("ls .agents/evidence"))
        self.assertFalse(denied("rm -rf build"))

    def test_parse_single_numbers(self):
        self.assertEqual(parse_range("4,2"), [4, 2])


if __name__ == "__main__":
    unittest.main()
