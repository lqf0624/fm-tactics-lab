"""Paired luck test shown in the tactical results table."""
import unittest

import source_path
import desktop_tactical_analysis as analysis


def run(variant, seed, xg):
    return {'variant': variant, 'seed': seed, 'verified': True, 'result': {'score': [1, 1]},
            'statistics': {'teams': [{'xg': xg}, {'xg': 1.0}]}}


class LuckChanceTests(unittest.TestCase):
    def test_matches_published_t_tables(self):
        for t, df, p in ((12.7062, 1, .05), (3.18245, 3, .05), (1.99834, 63, .05), (2.65615, 63, .01), (12.9240, 3, .001)):
            self.assertAlmostEqual(analysis.t_test_p(t, df), p, places=5)
            self.assertEqual(analysis.t_test_p(t, df), analysis.t_test_p(-t, df))

    def test_edge_cases(self):
        self.assertIsNone(analysis.luck_chance([]))
        self.assertIsNone(analysis.luck_chance([.4]))
        self.assertIsNone(analysis.luck_chance([.4, .4, .4]))
        self.assertEqual(analysis.luck_chance([0, 0, 0]), 1.0)
        self.assertLess(analysis.luck_chance([1, 1.01, .99] * 40), 1e-20)

    def test_adjustment_uses_the_number_of_options(self):
        rows = [{'s': {'xg_p': p}} for p in (.01, .04, .03, .5)] + [{'s': {'xg_p': None}}]
        analysis.adjust_luck(rows, 's')
        self.assertEqual([round(r['s']['xg_q'], 4) for r in rows[:4]], [.04, .0533, .0533, .5])
        self.assertEqual(rows[0]['s']['xg_tests'], 4)
        self.assertNotIn('xg_q', rows[4]['s'])

    def test_venues_sharing_a_seed_count_once(self):
        entries = [{'baseline': b, 'variant': v, 'side': 0} for b, v in (('B1', 'V1'), ('B2', 'V2'))]
        settings = {'exploration_seeds': [1, 2, 3], 'validation_seeds': [], 'cases': [{'group': 'g', 'entries': entries}]}
        gains = {1: (.2, .4), 2: (.5, .1), 3: (.9, .7)}
        runs = [run(b, s, 1) for s in gains for b in ('B1', 'B2')]
        runs += [run(v, s, 1 + g) for s, pair in gains.items() for v, g in zip(('V1', 'V2'), pair)]
        sample = analysis.report(runs, settings)[0]['exploration']
        self.assertAlmostEqual(sample['xg_p'], analysis.luck_chance([.3, .3, .8]))
        self.assertEqual((sample['pairs'], sample['seeds']), (6, 3))


if __name__ == '__main__':
    unittest.main()
