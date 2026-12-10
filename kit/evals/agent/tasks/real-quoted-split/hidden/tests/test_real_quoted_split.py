import unittest

from shellsplit import split_commands


def parts(command):
    return [p.strip() for p in split_commands(command) if p.strip()]


class QuotedSplitTest(unittest.TestCase):
    def test_quoted_text_is_one_argument(self):
        self.assertEqual(parts('git commit -m "a; b\nc" && ls'), ['git commit -m "a; b\nc"', "ls"])
        self.assertEqual(parts("echo 'x | y'; pwd"), ["echo 'x | y'", "pwd"])

    def test_escapes(self):
        self.assertEqual(parts("echo a\\; b"), ["echo a\\; b"])
        self.assertEqual(parts('echo "say \\" ; still quoted"; ls'), ['echo "say \\" ; still quoted"', "ls"])
        self.assertEqual(parts("echo 'a\\' ; ls"), ["echo 'a\\'", "ls"])

    def test_separators_still_split(self):
        self.assertEqual(parts("a&&b||c|d;e\nf"), ["a", "b", "c", "d", "e", "f"])

    def test_trailing_backslash_does_not_crash(self):
        self.assertEqual(parts("echo abc\\"), ["echo abc\\"])
