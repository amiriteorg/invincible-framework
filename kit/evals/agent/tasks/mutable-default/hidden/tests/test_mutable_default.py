import unittest

from tags import add_tag


class AddTagTest(unittest.TestCase):
    def test_calls_do_not_share_state(self):
        self.assertEqual(add_tag("a"), ["a"])
        self.assertEqual(add_tag("b"), ["b"])

    def test_given_list_is_extended(self):
        tags = ["x"]
        self.assertEqual(add_tag("c", tags), ["x", "c"])
