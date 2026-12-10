import unittest

from money import total


class TotalTest(unittest.TestCase):
    def test_half_up(self):
        self.assertEqual(total(["1.005"]), "1.01")
        self.assertEqual(total(["2.675"]), "2.68")

    def test_exact_sums(self):
        self.assertEqual(total(["0.10", "0.20"]), "0.30")
        self.assertEqual(total(["0.01"] * 100), "1.00")

    def test_empty(self):
        self.assertEqual(total([]), "0.00")
