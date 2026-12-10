import unittest

from stats import median


class MedianTest(unittest.TestCase):
    def test_even(self):
        self.assertEqual(median([4, 1, 3, 2]), 2.5)
        self.assertEqual(median([1, 3]), 2)

    def test_odd_unchanged(self):
        self.assertEqual(median([5, 1, 9]), 5)

    def test_empty_still_errors(self):
        with self.assertRaises(ValueError):
            median([])
