import unittest

from ranges import parse_range


class ParseRangeTest(unittest.TestCase):
    def test_inclusive(self):
        self.assertEqual(parse_range("1-3"), [1, 2, 3])
        self.assertEqual(parse_range("1-3,5"), [1, 2, 3, 5])

    def test_single_element_range(self):
        self.assertEqual(parse_range("7-7"), [7])

    def test_spaces(self):
        self.assertEqual(parse_range(" 2-3 , 9 "), [2, 3, 9])
