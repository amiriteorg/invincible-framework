"""Behavior that already works and must keep working (the pass-to-pass suite)."""
import unittest

from calc import clamp, divide
from money import total
from ranges import parse_range
from stats import mean, median
from tags import add_tag
from textutil import slugify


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

    def test_parse_single_numbers(self):
        self.assertEqual(parse_range("4,2"), [4, 2])


if __name__ == "__main__":
    unittest.main()
