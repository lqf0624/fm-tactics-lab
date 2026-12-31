"""Experiments made with another sampling plan version, and the screen's progress in the table."""
import copy
import random
import unittest

from server_inputs import app
import desktop_sampling_plan as plan
import desktop_tactical_analysis as tactical


def settings(count=12, target=.5, **changes):
    value = dict(options=[{'factor': i // 2} for i in range(count)], direction='improve', interactions='flag',
                 target=target, sd=1.11, confidence=.9, design_key='k', seed_start=5, seed_step=2654435769,
                 forbidden=[], contexts=[{'side': 0}, {'side': 1}], automatic=plan.VERSION)
    value.update(changes)
    plan.make_plan(value)
    return value


def match(label, seed, xg):
    return {'variant': label, 'seed': seed, 'verified': True, 'result': {'score': [0, 0]},
            'statistics': {'teams': [{'xg': 5 + xg}, {'xg': 5}]}}


def play(value, effect, seed=3, noise=1.1):
    """Every table on the way to the end, with invented matches."""
    rng, runs, tables = random.Random(seed), [], []
    while True:
        tables.append(tactical.automatic_table(runs, value))
        if not tables[-1]['needs']:
            return tables, runs
        for label, number in tables[-1]['needs']:
            active, context = plan.parse_label(value, label)
            sign = 1 if value['contexts'][context]['side'] == 0 else -1
            runs.append(match(label, number, sign * (effect(active) + rng.gauss(0, noise))))


OLD = dict(automatic=1, kind='role', options=[{'factor': 0}, {'factor': 1}], contexts=[{'side': 0}], direction='improve',
           interactions='flag', target=.6, sd=1.11, design_key='k', seed_start=5, seed_step=1, forbidden=[],
           design_sha256='0' * 64, plan=dict(mode='pooled', screen=40, screen_alpha=.05, typical=90, maximum=300))


class EarlierVersionTests(unittest.TestCase):
    def test_only_the_current_version_is_read(self):
        self.assertTrue(tactical.supported({'automatic': plan.VERSION}))
        self.assertTrue(tactical.supported({'validate_all': True}))
        for version in (1, plan.VERSION + 1):
            self.assertFalse(tactical.supported({'automatic': version}))

    def test_its_table_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, '由早期版本生成，此版本无法显示'):
            app.tactical_table([match('P00000', 5, 0)], copy.deepcopy(OLD))

    def test_opening_keeps_the_saved_table_and_changes_nothing(self):
        saved = {'stage': 'retest', 'options': [{}, {}], 'pairs': []}
        job = {'status': 'interrupted', 'tactical_screen': copy.deepcopy(OLD), 'tactical_report': copy.deepcopy(saved),
               'runs': [match('P00000', 5, 0)], 'completed': 1, 'total': 90}
        before = copy.deepcopy(job)
        app.complete_table(job)
        self.assertTrue(job.pop('_table_current'))
        self.assertEqual(job, before)

    def test_it_cannot_be_continued(self):
        job = {'tactical_screen': copy.deepcopy(OLD), 'runs': []}
        with self.assertRaisesRegex(ValueError, '由早期版本生成，此版本无法继续'):
            app.resume_automatic_plan(job, {'sampling_bases': []}, [])
        self.assertNotIn('_planned', job)


class ScreenProgressTests(unittest.TestCase):
    def test_rounds_and_verdict_marks_follow_the_screen(self):
        value = settings(100, target=.6)
        tables, runs = play(value, lambda active: .6 * (3 in active), seed=2)
        self.assertEqual(tables[0]['screen_rounds'], [dict(matches=value['plan']['first'], options=100)])
        self.assertEqual(tables[0]['rounds_limit'], plan.MAX_ROUNDS)
        self.assertFalse(any('out' in row or 'spare' in row for row in tables[0]['options']))
        screening = [table for table in tables if table['stage'] == 'screen']
        self.assertGreater(len(screening[-1]['screen_rounds']), 1, 'this example should need a second round')
        for table in screening[1:]:
            last = table['screen_rounds'][-1]
            self.assertEqual(sum('out' not in row for row in table['options']), last['options'])
            self.assertEqual(len(table['needs']), last['matches'])
        final = tables[-1]
        self.assertEqual(sum(row['matches'] for row in final['screen_rounds']), sum(r['variant'][0] == 'P' for r in runs))
        for row in final['options']:
            self.assertEqual(('retest' in row) + ('out' in row) + ('spare' in row), 1)
        self.assertIn('retest', final['options'][3])
        self.assertEqual(sum('spare' in row for row in final['options']), final['not_retested'])

    def test_projected_total_stays_between_played_and_the_most_possible(self):
        for value, effect, seed in ((settings(100, target=.6), lambda active: .6 * (3 in active), 2),
                                    (settings(12), lambda active: .5 * (3 in active), 3),
                                    (settings(3, options=[{'factor': 0}] * 3), lambda active: 0, 4)):
            tables, runs = play(value, effect, seed=seed)
            plan_ = value['plan']
            self.assertEqual(tables[0]['projected'], plan_['typical'])
            self.assertEqual(tables[0]['at_most'], plan_['maximum'])
            for table in tables:
                self.assertLessEqual(table['matches'], table['projected'])
                self.assertLessEqual(table['projected'], table['at_most'])
                self.assertGreaterEqual(table['projected'], table['matches'] + len(table['needs']))
            self.assertEqual((tables[-1]['projected'], tables[-1]['at_most']), (len(runs), len(runs)))
            retests = [table for table in tables if table['stage'] == 'retest']
            self.assertTrue(any(table['projected'] < table['at_most'] for table in retests))

    def test_every_retested_change_has_the_plans_95_percent_range(self):
        widths = {}
        for confidence in (.8, .95):
            value = settings(3, options=[{'factor': 0}] * 3, confidence=confidence)
            tables, runs = play(value, lambda active: .5 * (1 in active), seed=5)
            for row in tables[-1]['options']:
                entry = row['retest']
                self.assertEqual(entry['range'], [entry['low'], entry['high']])
                self.assertLess(entry['low'], entry['delta'])
                self.assertLess(entry['delta'], entry['high'])
                # A 95% range whatever confidence the verdict uses: about two standard errors each way or more.
                self.assertGreater((entry['high'] - entry['low']) * (entry['matches'] / 2) ** .5 / 1.1, 2 * 1.96 * .8)
            self.assertEqual(tables[-1]['options'][1]['retest']['state'], 'real')
            # Between checks: the running estimate give or take 1.96 measured standard errors.
            part = runs[:len(tables[0]['needs']) - 3]
            live = next(row['retest']['live'] for row in tactical.automatic_table(part, value)['options'] if row['retest'].get('live'))
            low, high = live['range']
            self.assertAlmostEqual((low + high) / 2, live['delta'])
            self.assertAlmostEqual((high - low) / 2 / 1.96 / live['error'], 1, delta=1e-3)

    def test_outcomes_without_any_spread_show_the_plain_estimate(self):
        value = settings(3, options=[{'factor': 0}] * 3, target=.2, contexts=[{'side': 0}])
        runs = []
        while True:
            table = tactical.automatic_table(runs, value)
            if not table['needs']:
                break
            runs += [match(label, seed, 1. if plan.parse_label(value, label)[0] == (0,) else 0.) for label, seed in table['needs']]
        first, second = (row['retest'] for row in table['options'][:2])
        self.assertEqual([first['raw'], first['delta'], first['range']], [1., 1., [1., 1.]])
        self.assertEqual([second['raw'], second['delta']], [0., 0.])

    def test_a_stopped_options_goals_and_points_stay_on_the_matches_of_its_last_check(self):
        value = settings(3, target=.6, confidence=.8)
        self.assertEqual(value['plan']['mode'], 'direct')
        rng, runs, seen, stopped_early = random.Random(4), [], {}, False
        while True:
            table = tactical.automatic_table(runs, value)
            for index, row in enumerate(table['options']):
                entry = row['retest']
                if entry['state'] != 'running':
                    # Every stopped option has the line, however few matches it stopped with.
                    self.assertIn('goals', entry)
                    stopped_early |= entry['matches'] < plan.LIVE_MINIMUM
                    figures = entry['goals'], entry['points'], entry['delta']
                    # The user's tactic plays on for the others; a stopped option's figures do not move.
                    self.assertEqual(seen.setdefault(index, figures), figures)
            if not table['needs']:
                break
            for label, number in table['needs']:
                active, context = plan.parse_label(value, label)
                side = value['contexts'][context]['side']
                xg = (-.9 if active == (0,) else .35 if active else 0) + rng.gauss(0, 1.1)
                run = match(label, number, xg if side == 0 else -xg)
                goals = rng.choice((0, 1, 2, 3))
                run['result']['score'] = [goals, 1] if side == 0 else [1, goals]
                runs.append(run)
        self.assertEqual(len(seen), 3)
        self.assertTrue(stopped_early)
        self.assertGreater(len({row['retest']['matches'] for row in table['options']}), 1)

    def test_options_over_the_retest_limit_are_marked_spare(self):
        value = settings(60, target=.6)
        tables, _ = play(value, lambda active: 1.5 * len(active))
        final = tables[-1]
        self.assertGreater(final['not_retested'], 0)
        self.assertEqual(sum('spare' in row for row in final['options']), final['not_retested'])
        self.assertEqual(sum('retest' in row for row in final['options']), plan.MAX_OPTIONS)

    def test_a_direct_plan_has_no_screen(self):
        value = settings(1, target=.6)
        tables, _ = play(value, lambda active: 0)
        self.assertNotIn('screen_rounds', tables[-1])
        self.assertIn('retest', tables[-1]['options'][0])

    def test_tables_survive_json(self):
        import json
        value = settings(12)
        tables, _ = play(value, lambda active: 0)
        for table in tables:
            json.dumps(table)


if __name__ == '__main__':
    unittest.main()
