import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from simulate_season import book


class YellowCardThresholds(unittest.TestCase):
    rules = [[5, 19, 1], [10, 32, 2], [15, 38, 3]]

    def test_last_eligible_round_is_inclusive(self):
        for before, last, ban in self.rules:
            with self.subTest(threshold=before):
                self.assertEqual(book(before-1, 1, last, self.rules), (before, ban))
                self.assertEqual(book(before-1, 1, last+1, self.rules), (before, 0))

    def test_same_threshold_is_not_charged_twice(self):
        self.assertEqual(book(5, 0, 12, self.rules), (5, 0))
        self.assertEqual(book(5, 1, 12, self.rules), (6, 0))
        self.assertEqual(book(9, 1, 31, self.rules), (10, 2))
