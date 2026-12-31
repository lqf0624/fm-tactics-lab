import unittest
import source_path
import desktop_best_search as search


class RoundSizes(unittest.TestCase):
    def test_tested_plans(self):
        for matches, later in ((2004, 3), (4008, 5), (8032, 7)):
            sizes = search.rounds({}, matches)
            self.assertEqual((len(sizes) - 1, sum(sizes)), (later, matches))
            self.assertEqual(len(set(sizes[1:])), 1)
            self.assertAlmostEqual(sizes[0] / matches, .4, delta=.01)

    def test_every_size(self):
        last = 0
        for matches in range(200, 20001, 4):
            sizes = search.rounds({}, matches)
            self.assertEqual(sum(sizes), matches)
            self.assertGreaterEqual(len(sizes), max(3, last))
            self.assertGreater(min(sizes), 0)
            last = len(sizes)
