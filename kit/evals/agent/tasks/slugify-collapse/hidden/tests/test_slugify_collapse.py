import unittest

from textutil import slugify


class SlugifyTest(unittest.TestCase):
    def test_collapses_and_trims(self):
        self.assertEqual(slugify("Hello,  World!"), "hello-world")
        self.assertEqual(slugify("  --A  b--  "), "a-b")

    def test_digits_kept(self):
        self.assertEqual(slugify("Release 2.0"), "release-2-0")

    def test_only_separators(self):
        self.assertEqual(slugify("!!!"), "")
