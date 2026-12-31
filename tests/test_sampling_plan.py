"""Automatic sampling plan: boundaries, guarantees, design and resume."""
import itertools
import json
import random
import unittest

import source_path
import desktop_sampling_plan as plan


def settings(sizes, target=.6, direction='improve', interactions='flag', contexts=1, key='test', forbidden=(), confidence=.95):
    options = [{'factor': f} for f, n in enumerate(sizes) for _ in range(n)]
    value = dict(options=options, contexts=[{'side': 0}] * contexts, direction=direction, interactions=interactions,
                 target=target, sd=1.11, design_key=key, seed_start=5, seed_step=2654435769,
                 forbidden=[list(p) for p in forbidden])
    if confidence:
        value['confidence'] = confidence
    plan.make_plan(value)
    return value


def play(value, effect, rng, stop_after=None):
    """Run a whole experiment with invented matches; returns result and runs."""
    runs, played = [], 0
    while True:
        screen, cells = plan.split_runs(value, runs)
        table = plan.evaluate(value, screen, cells)
        if not table['needs']:
            return table, runs
        for label, seed in table['needs']:
            active, context = plan.parse_label(value, label)
            runs.append({'variant': label, 'seed': seed, 'verified': True, 'statistics': {'teams': [
                {'xg': 5 + effect(active) + rng.gauss(0, 1.11)}, {'xg': 5}]}})
            played += 1
            if played == stop_after:
                return None, runs


class StoppingTests(unittest.TestCase):
    def test_boundaries_spend_exactly_the_error_budget(self):
        for looks in (2, 4, 8):
            for alpha in (.05, .01, .001):
                bounds = plan.success_bounds(alpha, looks)
                self.assertAlmostEqual(sum(plan._path(bounds, 0)[0]), alpha, delta=alpha * .002)
                rule = plan.stopping_rule(alpha, .025, looks)
                self.assertAlmostEqual(sum(plan._path(bounds, rule['drift'], lower=rule['lower'])[0]), .975, places=3)

    def test_bounds_for_a_small_first_look_spend_the_same_budget(self):
        for looks, first in ((2, .43), (3, .7), (8, .31)):
            for alpha in (.2, .05, .001):
                bounds = plan.success_bounds(alpha, looks, first)
                spent = plan._path(bounds, 0, first=first)[0]
                planned = plan._path(plan.success_bounds(alpha, looks), 0)[0]
                for a, b in zip(spent, planned):
                    self.assertAlmostEqual(a, b, delta=alpha * .003)
                self.assertAlmostEqual(bounds[0], plan.success_bounds(alpha, looks)[0], places=7)
                # The planned bounds would overspend on this schedule.
                self.assertGreater(sum(plan._path(plan.success_bounds(alpha, looks), 0, first=first)[0]), alpha * 1.005)
                rule = plan.stopping_rule(alpha, .05, looks, first)
                self.assertAlmostEqual(sum(plan._path(bounds, rule['drift'], lower=rule['lower'], first=first)[0]), .95, places=3)
                self.assertAlmostEqual(plan.sequential_p([-3.] * (looks - 1) + [bounds[-1]], looks, first), alpha, delta=alpha * .01)

    def test_boundaries_fall_as_the_budget_grows(self):
        for looks in (2, 8):
            table = plan._alpha_table(looks)[1]
            for tight, loose in zip(table, table[1:]):
                self.assertTrue(all(a > b for a, b in zip(tight, loose)))

    def test_sequential_p_inverts_the_boundary(self):
        for looks in (2, 5, 8):
            for alpha in (.04, .004, .0004):
                for look, bound in enumerate(plan.success_bounds(alpha, looks)):
                    self.assertAlmostEqual(plan.sequential_p([-3.] * look + [bound], looks), alpha, delta=alpha * .01)

    def test_corrected_estimate_shrinks_early_stops(self):
        bound = plan.success_bounds(.01, 5)[1]
        self.assertLess(plan.corrected_estimate(bound + .1, 1, .01, .025, 5), (bound + .1) / .4 ** .5)


class RetestTests(unittest.TestCase):
    def test_every_live_claim_reaches_its_information(self):
        option = dict(kind='option', id=(0,), used=0)
        pair = dict(kind='pair', id=(0, 1), used=0)
        have = {}
        for share in (.25, .5, 1):
            before = have
            have, use = plan.allocate([(option, 200 * share), (pair, 90 * share)], have, 4)
            self.assertTrue(all(have[cell] >= count for cell, count in before.items()))
            self.assertTrue(all(count % 4 == 0 for count in have.values()))
            self.assertLessEqual(1 / use[(0,)] + 1 / have[()], 1 / (200 * share) + 1e-12)
            self.assertLessEqual(sum(1 / have[c] for c in ((), (0,), (1,), (0, 1))), 1 / (90 * share) + 1e-12)
            option['used'] = use[(0,)]


    def test_screen_sets_direction_and_flagged_pair_size(self):
        value = settings([1, 1, 1], direction='all', target=.2)
        value['plan'].update(mode='pooled', screen_alpha=.1, pair_target=.7)
        fit = dict(effects=[dict(z=-4., delta=-.2, error=.05), None, None])
        found = [dict(pair=(1, 2), delta=delta, error=.1, p=1e-4, rank=.01) for delta in (.4,)]
        option, pair = plan.screen_briefs(value, fit, found, [0], [(1, 2)])
        self.assertEqual((option['sign'], option['target']), (-1, .2))
        self.assertEqual((pair['sign'], pair['target']), (1, .4 * plan.PAIR_SHRINK))


    def test_lower_sensitivity_share_plays_more_matches(self):
        value, sizes = settings([2, 2, 3]), []
        for share in (1, .85, .7):
            sizes.append(plan.full_sizes(dict(value, sensitivity=share), [plan.brief('option', .025, .6, 1)] * 3)['total'])
        self.assertEqual(sizes, sorted(set(sizes)))


class FalseShareTests(unittest.TestCase):
    def claims(self, rows):
        return [dict(kind=kind, tails=dict(tails)) for kind, tails in rows]

    def test_adjusted_value_is_the_step_up_within_kind_and_direction(self):
        rng = random.Random(1)
        for _ in range(300):
            rows = []
            for _ in range(rng.randint(1, 7)):
                signs = rng.choice(((1,), (-1,), (1, -1)))
                rows.append((rng.choice(('option', 'pair')), {s: rng.random() ** rng.choice((1, 5)) for s in signs}))
            claims = self.claims(rows)
            plan._adjust(claims)
            total = sum(len(tails) for _, tails in rows)
            for risk in (.01, .05, .2, .6):
                # Plain definition: in each group reject the k smallest, k the largest with p(k) <= k risk / total.
                real = set()
                for group in {(kind, s) for kind, tails in rows for s in tails}:
                    ps = sorted((tails[group[1]], i) for i, (kind, tails) in enumerate(rows) if kind == group[0] and group[1] in tails)
                    k = max([j + 1 for j, (p, _) in enumerate(ps) if p <= (j + 1) * risk / total], default=0)
                    real |= {(i, group[1]) for _, i in ps[:k]}
                for i, claim in enumerate(claims):
                    self.assertEqual({s for s in claim['q'] if claim['q'][s] <= risk}, {s for s in claim['tails'] if (i, s) in real})
                    self.assertEqual(claim['adjusted'], min(claim['q'].values()))

    def test_groups_together_stay_within_the_risk_when_nothing_is_real(self):
        # Four groups of uniform p-values: any claim at all is a false one.
        rng, risk, false, runs = random.Random(2), .2, 0, 20000
        for _ in range(runs):
            claims = self.claims([(kind, {sign: rng.random()}) for kind in ('option', 'pair') for sign in (1, -1) for _ in range(3)])
            plan._adjust(claims)
            false += any(c['adjusted'] <= risk for c in claims)
        self.assertLess(false / runs, risk + 3 * (risk * (1 - risk) / runs) ** .5)

    def run_retest(self, value, draw, singles=(0, 1, 2), pairs=(), briefs=None, stop=None):
        cells, seen = {}, []
        while True:
            claims, missing, look, sizes = plan.retest(value, list(singles), list(pairs), cells, briefs)
            seen.append({c['id'] for c in claims if c['state'] == 'real'})
            if not missing or stop == len(seen):
                return claims, seen, cells, sizes, missing
            for cell, index in missing:
                cells.setdefault(cell, {})[index] = draw(cell)

    def test_real_claims_stay_real_and_ranges_agree(self):
        rng = random.Random(5)
        value = settings([1] * 6, target=.5, contexts=2)
        effect = {0: .6, 1: .5, 2: .45, 3: 0, 4: 0, 5: -.4}
        briefs = [plan.brief('option', .02, .5, 1)] * 4 + [plan.brief('option', .02, .5, 0)] * 2
        claims, seen, cells, sizes, _ = self.run_retest(value, lambda cell: sum(effect[o] for o in cell) + rng.gauss(0, 1.1), range(6), (), briefs)
        for before, after in zip(seen, seen[1:]):
            self.assertLessEqual(before, after)
        self.assertLessEqual({(0,), (1,)}, seen[-1])
        for claim in claims:
            entry = plan.claim_entry(value, claim, sizes, cells)
            self.assertLessEqual(entry['low'], entry['high'])
            if entry['state'] == 'real':
                self.assertGreater(entry['low'] * entry['side'] if entry['side'] > 0 else -entry['high'], -1e-3)
                self.assertLessEqual(abs(entry['delta']), abs(entry['raw']) * 1.001)

    def test_first_look_has_two_matches_per_context_in_every_cell(self):
        for contexts in (1, 2, 12, 36):
            for target in (.6, .15):
                value = settings([2, 2, 3], target=target, contexts=contexts)
                first = plan.retest_sizes(value, 5, 1)['first']
                self.assertTrue(all(count >= 2 * contexts and count % contexts == 0 for count in first.values()), first)
                rng = random.Random(contexts)
                claims, *_ = self.run_retest(value, lambda cell: rng.random(), range(5), [(0, 2)], stop=2)
                # The first look was analysed (later looks too, if they needed no new match).
                self.assertTrue(all(c['look'] is not None and c['error'] > 0 for c in claims))

    def test_identical_results_are_no_evidence_and_no_crash(self):
        value = settings([1, 1, 1], contexts=3)
        claims, *_ = self.run_retest(value, lambda cell: 1.)
        self.assertTrue(all(c['state'] == 'unproven' and c['p'] == 1 for c in claims))

    def test_a_noisy_option_is_judged_by_its_own_spread(self):
        value = settings([1, 1], contexts=1)
        rng = random.Random(3)
        claims, *_ = self.run_retest(value, lambda cell: rng.gauss(0, 4 if cell == (0,) else .5), (0, 1), stop=2)
        noisy, quiet = claims
        self.assertGreater(noisy['estimates'][0][1], 3 * quiet['estimates'][0][1])

    def test_maximum_allows_for_a_wider_spread(self):
        value = settings([2, 2, 3], target=.3)
        wide = dict(value, sd=value['sd'] * plan.CEILING)
        most = plan.full_sizes(wide, plan.plain_briefs(wide, 7, 0, True))['total']
        self.assertEqual(plan.retest_cost(value, 7, 0, 1)[1], most)
        self.assertGreater(most, 1.4 * plan.retest_sizes(value, 7, 0)['total'])
        if value['plan']['mode'] == 'pooled':
            self.assertGreaterEqual(value['plan']['maximum'] - value['plan']['screen'], most)

    def test_later_looks_follow_the_measured_spread(self):
        value = settings([3], target=.2)
        self.assertEqual(value['plan']['mode'], 'direct')
        first, second = {}, {}
        for sd in (.3, plan.SD, 1.7, 9.):
            rng = random.Random(6)
            # After the first look: its matches are played, the second look's are asked for.
            claims, _, cells, sizes, missing = self.run_retest(value, lambda cell: rng.gauss(.1 * sd * len(cell), sd), stop=2)
            first[sd], second[sd] = len(cells[()]), sizes['have'][()] if missing else len(cells[()])
            if sd >= plan.SD:
                self.assertIn('running', [c['state'] for c in claims])
        self.assertEqual(len(set(first.values())), 1)
        self.assertAlmostEqual(second[1.7] / second[plan.SD] / (1.7 / plan.SD) ** 2, 1, delta=.25)
        # A spread beyond the sanity limit is not planned for.
        self.assertAlmostEqual(second[9.] / second[plan.SD] / (plan.SD_LIMITS[1] / plan.SD) ** 2, 1, delta=.3)
        # Quiet results: the first look already holds the information of every look.
        self.assertEqual(second[.3], first[.3])
        self.assertTrue(all(c['state'] != 'running' for c in claims) or sd != .3)

    def test_missing_matches_alternate_between_cells(self):
        value = settings([1, 1, 1])
        _, missing, *_ = plan.retest(value, [0, 1, 2], [], {})
        self.assertGreater(len({cell for cell, _ in missing[:4]}), 2)


class ConfidenceTests(unittest.TestCase):
    def test_each_level_sets_both_risks_and_costs_more(self):
        sizes = []
        for level in plan.CONFIDENCES:
            value = settings([2, 2, 3], confidence=level)
            risk, miss = plan.error_budget(value)
            self.assertAlmostEqual(risk, 1 - level)
            claim, = plan.full_sizes(value, [plan.brief('option', miss, .6, 1)])['claims']
            rule = claim['rule']
            self.assertAlmostEqual(sum(plan._path(rule['upper'], 0)[0]), risk, delta=risk * .003)
            self.assertGreaterEqual(sum(plan._path(rule['upper'], rule['drift'], lower=rule['lower'])[0]), 1 - miss)
            sizes.append(value['plan']['typical'])
        self.assertEqual(sizes, sorted(set(sizes)))

    def test_without_a_screen_the_retest_has_the_whole_miss_budget(self):
        value = settings([1])
        self.assertEqual(value['plan']['mode'], 'direct')
        self.assertAlmostEqual(plan.plain_briefs(value, 1, 0)[0]['miss'], .05)
        self.assertEqual(plan.plain_briefs(dict(value, direction='all'), 1, 0)[0]['sign'], 0)

    def test_experiments_saved_without_a_level_keep_95(self):
        old, new = settings([2, 2, 3], confidence=None), settings([2, 2, 3], confidence=.95)
        self.assertNotIn('confidence', old)
        self.assertEqual(old['plan'], new['plan'])


class ContextTests(unittest.TestCase):
    """Opponents x matchups x venues give 1 to 36 contexts."""

    def test_every_context_count_plans_and_finishes(self):
        for contexts in range(1, 37):
            with self.subTest(contexts=contexts):
                value = settings([2] * 12, contexts=contexts, key=f'c{contexts}')
                made = value['plan']
                self.assertEqual(made['mode'], 'pooled')
                self.assertEqual((made['first'] % contexts, made['screen'] % contexts), (0, 0))
                self.assertLessEqual(made['first'], made['screen'])
                table, runs = play(value, lambda active: 1.2 if 4 in active else 0, random.Random(contexts))
                self.assertEqual(table['stage'], 'done')
                self.assertEqual(len({(r['variant'], r['seed']) for r in runs}), len(runs))
                screen = [r['seed'] for r in runs if r['variant'][0] == 'P']
                self.assertEqual(len(set(screen)), len(screen))
                self.assertFalse(set(screen) & {r['seed'] for r in runs if r['variant'][0] == 'C'})
                used = {plan.parse_label(value, r['variant'])[1] for r in runs if r['variant'][0] == 'P'}
                self.assertEqual(used, set(range(contexts)))
                # Every retest cell is played equally often in every context.
                cells = {}
                for r in runs:
                    if r['variant'][0] == 'C':
                        cell, context = plan.parse_label(value, r['variant'])
                        cells.setdefault(cell, [0] * contexts)[context] += 1
                for counts in cells.values():
                    self.assertEqual(len(set(counts)), 1)

    def test_first_retest_look_has_two_matches_per_context(self):
        for contexts in (1, 12, 24, 36):
            for confidence in plan.CONFIDENCES:
                for claims in (1, 3, 24):
                    for screened in (True, False):
                        value = settings([2, 2, 3], contexts=contexts, confidence=confidence)
                        first = plan.retest_sizes(value, claims, 0, screened)['first']
                        self.assertGreaterEqual(min(first.values()), 2 * contexts)

    def test_a_direct_plan_with_many_contexts_can_be_judged(self):
        value = settings([1], contexts=36, confidence=.8)
        self.assertEqual(value['plan']['mode'], 'direct')
        table, _ = play(value, lambda active: 1.5 * len(active), random.Random(1))
        self.assertEqual(table['options'][0]['retest']['state'], 'real')


class DesignTests(unittest.TestCase):
    def test_rows_respect_factors_balance_and_conflicts(self):
        value = settings([1, 2, 4, 1, 3], forbidden=[(0, 1), (3, 7)])
        rows, _ = plan.design(value)
        for row in rows:
            factors = [value['options'][o]['factor'] for o in row]
            self.assertEqual(len(factors), len(set(factors)))
            self.assertFalse({0, 1} <= set(row) or {3, 7} <= set(row))
        self.assertGreater(min(sum(o in row for row in rows) for o in range(11)), len(rows) * .06)

    def test_design_survives_saving(self):
        value = settings([2, 2, 3], contexts=4)
        self.assertEqual(plan.design_digest(value), plan.design_digest(json.loads(json.dumps(value))))

    def test_screen_and_retest_never_share_a_seed(self):
        value = settings([2, 2, 3])
        screen = {plan.seed_at(value, i) for i in range(value['plan']['screen'])}
        retest = {plan.retest_match(value, (), i)[1] for i in range(5000)}
        self.assertEqual((len(screen), len(retest)), (value['plan']['screen'], 5000))
        self.assertFalse(screen & retest)


class ScreenTests(unittest.TestCase):
    def test_boundary_loses_a_target_effect_as_often_as_planned(self):
        rng, lost, trials = random.Random(5), 0, 20000
        path, spends = (6., 11., 17.), (.01, .02, .03)
        for _ in range(trials):
            evidence, before = 0., 0.
            for look, now in enumerate(path):
                evidence += rng.gauss(now - before, (now - before) ** .5)
                before = now
                if not plan.passes(evidence, path[:look + 1], spends[:look + 1]):
                    lost += 1
                    break
        self.assertAlmostEqual(lost / trials, .06, delta=.007)

    def test_estimates_are_not_shrunk(self):
        value = settings([1, 2, 3, 3] + [2] * 6, target=.6)
        self.assertEqual(value['plan']['mode'], 'pooled')
        rng, total = random.Random(2), [0.] * 21
        for _ in range(40):
            data = []
            for row, context in zip(*plan.design(value)):
                y = .6 * (4 in row) + .1 * (1 in row) + rng.gauss(0, 1.11)
                data.append((row, context, 1, y, y * y))
            for option, effect in enumerate(plan.fit_screen(value, data)['effects']):
                total[option] += effect['delta'] / 40
        for option, average in enumerate(total):
            self.assertAlmostEqual(average, {4: .6, 1: .1}.get(option, 0), delta=.09)

    def test_first_round_variance_is_not_biased_low_with_many_options(self):
        # 100 options on about 160 matches: dividing by n - trace(H) gave about .8 of the truth.
        value = settings([1] * 100)
        rows, order = plan.design(value)
        rng, ratios = random.Random(3), []
        for _ in range(24):
            data = [(rows[i % len(rows)], order[i % len(rows)], 1, y, y * y)
                    for i in range(value['plan']['first']) for y in [rng.gauss(0, 1.11)]]
            ratios.append(plan.fit_screen(value, data)['variance'] / 1.11 ** 2)
        self.assertEqual(value['plan']['mode'], 'pooled')
        self.assertLess(value['plan']['first'], 5 * 100)
        self.assertGreater(sum(ratios) / len(ratios), .9)
        self.assertLess(sum(ratios) / len(ratios), 1.1)

    def test_shortlist_keys_and_reused_replay(self):
        value = settings([2, 2, 1, 1, 1, 1])
        table, runs = play(value, lambda active: .6 * (0 in active), random.Random(5))
        screen, cells = plan.split_runs(value, runs)
        progress = plan.replay_screen(value, screen)
        self.assertIn(((0,), 1), progress['final'])
        self.assertEqual(json.dumps(plan.evaluate(value, screen, cells, progress), sort_keys=True, default=str),
                         json.dumps(plan.evaluate(value, screen, cells), sort_keys=True, default=str))

    def test_unretested_options_that_look_real_say_why(self):
        seen = 0
        for seed in range(3):
            value = settings([1] * 40, target=.6, direction='all', confidence=.8, key=str(seed))
            table, _ = play(value, lambda active: 0., random.Random(seed))
            for row in table['options']:
                shown = row.get('screen')
                if shown and shown['p'] < .2 and 'retest' not in row:
                    seen += 1
                    self.assertIn(shown.get('skipped'), ('weak', 'limit'))
        self.assertGreater(seen, 0)

    def test_remaining_matches_follow_the_measured_noise(self):
        value = settings([2, 2] + [1] * 16, target=.3)
        self.assertEqual(value['plan']['mode'], 'pooled')
        _, runs = play(value, lambda active: 0., random.Random(2), stop_after=value['plan']['first'] // 2)
        for run in runs:
            run['statistics']['teams'][0]['xg'] = 5 + 1.6 * (run['statistics']['teams'][0]['xg'] - 5)
        table = plan.evaluate(value, *plan.split_runs(value, runs))
        self.assertGreater(table['typical'], 1.8 * value['plan']['typical'])

    def test_opening_block_sizes_the_first_round_for_the_measured_spread(self):
        value = settings([3, 3, 4, 4, 2, 2] * 3, target=.3, direction='all')
        plan_ = value['plan']
        self.assertEqual(plan_['first'], plan_['pilot'])
        self.assertLess(plan_['pilot'], plan_['sized_first'])
        sizes = {}
        for spread in (.7, 1.3, 2.):
            rng, values = random.Random(4), {}
            while True:
                progress = plan.replay_screen(value, values)
                rounds = progress['rounds']
                if not progress['needs'] or len(rounds) > 2:
                    break
                if len(rounds) == 2:
                    # Nothing left the design after the opening block.
                    self.assertEqual(rounds[1][3], tuple(range(54)))
                for index, _ in enumerate(progress['needs'], rounds[-1][0]):
                    values[index] = rng.gauss(0, spread)
            sizes[spread] = rounds[0][1] + rounds[1][1]
            self.assertLessEqual(sum(size for _, size, _, _ in rounds), plan_['screen'])
            self.assertLessEqual(sum(count for _, _, count, _ in rounds), plan.MAX_DESIGNS)
        self.assertLess(sizes[.7], .45 * sizes[1.3])
        self.assertGreater(sizes[2.], 1.8 * sizes[1.3])

    def test_many_options_in_one_setting_keep_their_tactics(self):
        # The design then needs a large opening block, which would take the first round's tactics.
        for sizes in ([150, 50], [140, 50]):
            value = settings(sizes)
            self.assertNotIn('pilot', value['plan'])
            rng, values = random.Random(2), {}
            for _ in range(2):
                progress = plan.replay_screen(value, values)
                for index, label in enumerate(progress['needs'], progress['rounds'][-1][0]):
                    plan.parse_label(value, label[0] if isinstance(label, tuple) else label)
                    values[index] = rng.gauss(0, plan.SD)
            counts = [count for _, _, count, _ in progress['rounds']]
            self.assertGreaterEqual(counts[0], 800)
            self.assertTrue(all(count >= 1 for count in counts))
        self.assertEqual(plan.distinct(1, 50, 2000), 1)

    def test_later_rounds_only_play_surviving_options(self):
        value = settings([3, 3, 4, 4, 2, 2], target=.3, direction='all')
        plan.FIRST, before = .6, plan.FIRST
        try:
            plan.make_plan(value)
        finally:
            plan.FIRST = before
        rng = random.Random(1)
        values, seen = {}, []
        while True:
            progress = plan.replay_screen(value, values)
            if not progress['needs']:
                break
            offset, size, _, active = progress['rounds'][-1]
            seen.append((offset, active))
            for index, (label, seed) in enumerate(progress['needs'], offset):
                row, _ = plan.parse_label(value, label)
                self.assertLessEqual(set(row), set(active))
                self.assertEqual(seed, plan.seed_at(value, index))
                values[index] = .3 * (4 in row) + rng.gauss(0, 1.11)
        self.assertGreater(len(seen), 1)
        self.assertLess(len(seen[-1][1]), 18)
        self.assertLessEqual(len(values), value['plan']['screen'])
        self.assertIn(4, progress['shortlist'][0])

    def test_later_round_labels_rebuild_their_tactic_from_the_label_alone(self):
        value = settings([3, 3, 4, 4, 2, 2], target=.3)
        active = (1, 4, 6, 13, 17)
        label = plan.round_label(2, 7, 40, active)
        rows, contexts = plan._rows(value, 2, 40, active)
        self.assertEqual(plan.parse_label(json.loads(json.dumps(value)), label), (rows[7], contexts[7]))
        self.assertNotEqual(label, plan.round_label(2, 7, 40, active[:-1]))
        self.assertRegex(label, r'^[0-9A-Za-z-]+$')


class ExperimentTests(unittest.TestCase):
    def finish(self, value, spread, looks=None):
        """Play an experiment of no effects with this spread; returns the table before each restart."""
        rng, runs, tables = random.Random(3), [], []
        while True:
            screen, cells = plan.split_runs(value, runs)
            tables.append(plan.evaluate(value, screen, cells))
            if not tables[-1]['needs'] or len(tables) == looks:
                return tables
            for label, seed in tables[-1]['needs']:
                runs.append({'variant': label, 'seed': seed, 'verified': True, 'statistics': {'teams': [
                    {'xg': 5 + rng.gauss(0, spread)}, {'xg': 5}]}})

    @unittest.skipUnless(hasattr(plan, 'shown_estimate'), 'needs the retest that reports estimates')
    def test_shown_estimate_removes_the_optimism_of_stopping(self):
        alpha, miss, looks = .01, .05, 3
        rule = plan.stopping_rule(alpha, miss, looks)
        for look in range(looks):
            z = round(rule['upper'][look] + .2, 3)
            plain = z / plan.look_times(looks)[look] ** .5
            estimate, low, high = plan.shown_estimate(z, look, alpha, miss, looks)
            if not look:
                # An early success reads high; a late one need not.
                self.assertLess(estimate, plain)
            self.assertLess(low, estimate)
            self.assertLess(estimate, high)
            # At the estimate, the plain estimate averages the one seen.
            self.assertAlmostEqual(plan._average(rule['upper'], rule['lower'], estimate), plain, delta=.01)
        # With no early stopping there is nothing to remove.
        estimate, low, high = plan.shown_estimate(1., 0, .05, .2, 1)
        self.assertAlmostEqual(estimate, 1., delta=.01)
        self.assertAlmostEqual(high - low, 2 * 1.96, delta=.02)

    @unittest.skipUnless(hasattr(plan, 'shown_estimate'), 'needs the retest that reports estimates')
    def test_running_estimate_uses_the_measured_spread(self):
        rng = random.Random(8)
        cells = {cell: {i: rng.gauss(0, 2.) for i in range(400)} for cell in ((0,), ())}
        live = plan.running_estimate(dict(cells={(0,): 1, (): -1}, sign=0), cells, 1.)
        self.assertAlmostEqual(live['error'], 2. * (2 / 400) ** .5, delta=.015)
        self.assertAlmostEqual(live['high'] - live['low'], 2 * 1.96 * live['error'], delta=1e-4)

    @unittest.skipUnless(hasattr(plan, 'CEILING'), 'needs the retest that follows the measured spread')
    def test_retest_sizes_and_reports_follow_the_measured_spread(self):
        value = settings([1, 1, 1], target=.3, direction='all')
        self.assertEqual(value['plan']['mode'], 'direct')
        base, total = value['sd'], {}
        for spread in (.4 * base, base, 1.6 * base, 6.):
            tables = self.finish(value, spread, looks=None if spread < 6 else 2)
            total[spread] = tables[-1]['maximum'] if tables[-1]['needs'] else sum(
                option['retest']['matches'] for option in tables[-1]['options']) + tables[-1]['baseline_matches']
            entry = tables[1]['options'][0]['retest']
            self.assertAlmostEqual(entry['spread'] / spread, 1, delta=.2)
            self.assertEqual(entry['spread_changed'], spread != base)
            self.assertEqual(entry['spread_problem'], spread > plan.SD_LIMITS[1])
            for table in tables:
                if table['needs']:
                    played = table['baseline_matches'] + sum(o['retest']['matches'] for o in table['options']) if table['look'] else 0
                    self.assertLessEqual(played + len(table['needs']), table['projected'])
                    self.assertLessEqual(table['projected'], table['maximum'])
        first = len(self.finish(value, base, looks=1)[0]['needs'])
        # Quiet results finish on the first look's matches; noisy ones play more, up to the sanity limit.
        self.assertEqual(total[.4 * base], first)
        self.assertGreater(total[1.6 * base], 1.8 * total[base])
        self.assertLess(total[6.], 1.3 * (plan.SD_LIMITS[1] / base) ** 2 * value['plan']['maximum'])

    def test_finds_a_real_option_and_little_else(self):
        rng, found, false = random.Random(3), 0, 0
        for trial in range(12):
            value = settings([2, 2, 2, 1, 3], key=str(trial), contexts=2)
            table, _ = play(value, lambda active: .6 if 4 in active else 0, rng)
            real = [i for i, o in enumerate(table['options']) if o.get('retest', {}).get('state') == 'real']
            found += 4 in real
            false += bool(set(real) - {4})
        self.assertGreaterEqual(found, 10)
        self.assertLessEqual(false, 3)

    def test_finds_an_interaction_when_sized_for_it(self):
        value = settings([1, 1, 1, 1], interactions='size', direction='all')
        table, _ = play(value, lambda active: .9 if {1, 3} <= set(active) else 0, random.Random(8))
        self.assertIn((1, 3), [(p['a'], p['b']) for p in table['pairs'] if p['retest']['state'] == 'real'])

    def test_resume_gives_the_same_answer(self):
        value = settings([2, 2, 2, 1, 3])
        outcome = {}

        def effect(active):
            return .5 if 2 in active else 0
        full, runs = play(value, effect, random.Random(4))
        for cut in (100, value['plan']['first'], len(runs) - 60, len(runs) - 1):
            known = {(r['variant'], r['seed']): r for r in runs}
            kept = random.Random(cut).sample(runs, cut)
            while True:
                table = plan.evaluate(value, *plan.split_runs(value, kept))
                if not table['needs']:
                    break
                kept += [known[need] for need in table['needs']]
            self.assertEqual(table, full)



if __name__ == '__main__':
    unittest.main()
