import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from simulate_season import interval_morale


class IntervalMoraleTests(unittest.TestCase):
    def test_unobserved_intervals_carry(self):
        for hours in (None, 0, 62.9, 337.1):
            self.assertEqual(interval_morale(11, hours), 11)

    def test_one_week_retains_half_the_distance(self):
        self.assertEqual(interval_morale(12, 168), 15)
        self.assertEqual(interval_morale(20, 168), 19)
        self.assertEqual(interval_morale(18, 168), 18)

    def test_range_and_direction(self):
        for finished in range(1, 21):
            distances = [abs(interval_morale(finished, hours) - 18)
                         for hours in (63, 72, 96, 168, 240, 337)]
            self.assertEqual(distances, sorted(distances, reverse=True))
            self.assertLessEqual(distances[0], abs(finished - 18))
