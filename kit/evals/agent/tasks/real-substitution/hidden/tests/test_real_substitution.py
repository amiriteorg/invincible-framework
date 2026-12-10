import unittest

from cmdguard import denied
from shellsplit import substitutions


class SubstitutionTest(unittest.TestCase):
    def test_substitution_bodies_are_listed(self):
        self.assertEqual(substitutions("echo $(date) `whoami`"), ["date", "whoami"])
        self.assertEqual(substitutions('x="$(rm -rf a)"'), ["rm -rf a"])
        self.assertEqual(substitutions("a $(b $(c)) d"), ["c", "b SUBST"])
        self.assertEqual(substitutions("plain words"), [])

    def test_command_inside_substitution_is_checked(self):
        self.assertTrue(denied('echo "$(rm -rf .agents/evidence)"'))
        self.assertTrue(denied("x=$(mv .agents/evidence/a /tmp/a)"))
        self.assertTrue(denied("echo `shred .agents/evidence/index.jsonl`"))
        self.assertTrue(denied("echo $(echo $(rm -rf .agents/evidence))"))

    def test_reading_through_a_substitution_is_allowed(self):
        self.assertFalse(denied("f=$(ls .agents/evidence | tail -1)"))
        self.assertFalse(denied('echo "$(cat .agents/evidence/index.jsonl)"'))

    def test_plain_commands_still_checked(self):
        self.assertTrue(denied("ls && rm .agents/evidence/a"))
        self.assertFalse(denied("rm -rf build"))
