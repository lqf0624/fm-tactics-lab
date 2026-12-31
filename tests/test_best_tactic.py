import copy
import json
import random
import unittest
import unittest.mock

import source_path
import desktop_best_rating as rating
import desktop_best_search
import desktop_best_tactic as best


def make(budget=1000, contexts=4, sizes=(2, 3, 1, 4), forbidden=(), key='k'):
    options = [{'factor': f} for f, n in enumerate(sizes) for _ in range(n)]
    s = dict(options=options, forbidden=[list(p) for p in forbidden], budget=budget, design_key=key, seed_start=77,
             seed_step=2654435769, contexts=[{'side': c % 2} for c in range(contexts)])
    best.make_plan(s)
    return json.loads(json.dumps(s))


def play(s, needs, effects):
    """A simulated engine: the same label and seed always give the same match."""
    runs = []
    for label, seed in needs:
        options, context = best.parse_label(s, label)
        rng = random.Random(f'{options}/{context}/{seed}')
        gap = -.8 + .3 * context + sum(effects[o] for o in options) + rng.gauss(0, 1.285)
        teams = [{'xg': 2.}, {'xg': 2.}]
        teams[s['contexts'][context]['side']]['xg'] += gap
        runs.append(dict(variant=label, seed=seed, verified=True, statistics={'teams': teams}))
    return runs


def finish(s, effects, runs=(), valid=None):
    runs, tables = list(runs), []
    while True:
        table = best.evaluate(s, *best.split_runs(s, runs), valid)
        tables.append(table)
        if not table['needs']:
            return runs, tables
        runs += play(s, table['needs'], effects)


EFFECTS = [.4, -.3, -.2, .5, .0, -.4, .1, .0, .45, -.1]


class Plan(unittest.TestCase):
    def test_budget_is_spent_exactly_and_blocks_are_equal(self):
        for budget in best.BUDGETS:
            for contexts in (1, 5, 12):
                p = make(budget, contexts)['plan']
                self.assertEqual(sum(p['rounds']), p['search'])
                self.assertEqual(p['search'] + p['proof'], budget)
                self.assertEqual(p['proof'], 2 * contexts * p['per_block'])
                self.assertEqual(p['per_block'] % best.LOOKS, 0)
                self.assertEqual(p['looks'][-1], p['proof'])

    def test_too_small_a_budget_is_refused(self):
        with self.assertRaises(ValueError):
            make(best.BUDGET_MINIMUM - 100)
        s = make(40000, 100)
        least = best.minimum_budget(s)
        self.assertGreater(least, best.BUDGET_MINIMUM)
        s['budget'] = least
        best.make_plan(s)
        s['budget'] = least - 100
        self.assertRaises(ValueError, best.make_plan, s)


class Flow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s = make()
        cls.runs, cls.tables = finish(cls.s, EFFECTS)

    def test_finds_and_proves_a_better_tactic(self):
        r = best.report(self.s, self.tables[-1])
        self.assertEqual(r['verdict'], 'better')
        self.assertLessEqual({0, 3, 8}, set(r['options']))
        truth = sum(EFFECTS[o] for o in r['options'])
        self.assertTrue(r['low'] < truth < r['high'])
        self.assertEqual(best.parse_label(self.s, r['label']), (tuple(r['options']), 0))

    def test_spends_the_budget_and_never_repeats_a_match(self):
        self.assertEqual(len(self.runs), self.s['budget'])
        self.assertEqual(len({(r['variant'], r['seed']) for r in self.runs}), len(self.runs))
        self.assertEqual(self.tables[-1]['matches'], self.s['budget'])

    def test_stages_and_live_fields(self):
        self.assertIsNone(self.tables[0]['best'])
        rounds = len(self.s['plan']['rounds'])
        self.assertEqual([t['stage'] for t in self.tables], ['search'] * rounds + ['proof'] * 4 + ['done'])
        self.assertEqual([t['proof']['look'] for t in self.tables[rounds:]], [0, 1, 2, 3, 4])
        json.dumps(self.tables)

    def test_any_interruption_resumes_to_the_same_matches(self):
        everything = {(r['variant'], r['seed']) for r in self.runs}
        for keep in (1, 308, 316, 450, 620, 700, 999):
            part = self.runs[:keep]
            random.Random(keep).shuffle(part)
            best._KEPT.clear()
            runs, tables = finish(self.s, EFFECTS, part)
            self.assertEqual({(r['variant'], r['seed']) for r in runs}, everything)
            self.assertEqual(tables[-1], self.tables[-1])

    def test_incomplete_step_decides_nothing(self):
        table = best.evaluate(self.s, *best.split_runs(self.s, self.runs[:-1]))
        self.assertEqual(table['needs'], [(self.runs[-1]['variant'], self.runs[-1]['seed'])])
        self.assertEqual(table['proof']['look'], 3)

    def test_unverified_matches_are_not_used(self):
        self.assertEqual(best.split_runs(self.s, [dict(r, verified=False) for r in self.runs]), ({}, {}))

    def test_proof_seeds_are_fresh_and_shared_by_both_tactics(self):
        seeds = {'S': set(), (): set(), 'new': set()}
        for r in self.runs:
            options, context = best.parse_label(self.s, r['variant'])
            seeds['S' if r['variant'][0] == 'S' else 'new' if options else ()].add((r['seed']))
        self.assertFalse(seeds['S'] & seeds['new'])
        self.assertEqual(seeds[()], seeds['new'])

    def changed(self, place, edit):
        runs = copy.deepcopy(self.runs)
        edit(runs[place])
        return runs

    def test_proof_stays_with_its_tactic(self):
        search, proof = best.split_runs(self.s, self.runs)
        found, last = self.tables[-1]['best']['options'], self.s['plan']['rounds'][-1]
        # The last search round, altered after the proof, now speaks against one of the found changes.
        first = self.s['plan']['search'] - last
        altered = {i: (o, c, v - 9 * (found[0] in o) if i >= first else v) for i, (o, c, v) in search.items()}
        self.assertNotEqual(best.evaluate(self.s, altered, {})['best']['options'], found)
        with self.assertRaises(ValueError):
            best.evaluate(self.s, altered, proof)
        with self.assertRaises(ValueError):  # a search match vanished after the proof began
            best.evaluate(self.s, *best.split_runs(self.s, self.runs[1:]))

    def test_bad_records_are_refused(self):
        def xg(value):
            return lambda run: run['statistics']['teams'][0].update(xg=value)
        for place in (5, -1):
            for value in (float('nan'), float('inf'), None, 'x'):
                with self.assertRaises(ValueError):
                    best.split_runs(self.s, self.changed(place, xg(value)))
            with self.assertRaises(ValueError):
                best.split_runs(self.s, self.changed(place, lambda run: run['statistics']['teams'][0].pop('xg')))
            with self.assertRaises(ValueError):
                best.split_runs(self.s, self.changed(place, lambda run: run.update(seed=run['seed'] + 1)))
            twice = self.changed(place, xg(9.))[place]
            with self.assertRaises(ValueError):
                best.split_runs(self.s, self.runs + [twice])
            self.assertEqual(best.split_runs(self.s, self.runs + [self.runs[place]]), best.split_runs(self.s, self.runs))
        label = next(r['variant'] for r in self.runs if r['variant'][1:3] == self.runs[5]['variant'][1:3]
                     and r['variant'] != self.runs[5]['variant'] and r['variant'][0] == 'S')
        with self.assertRaises(ValueError):
            best.evaluate(self.s, *best.split_runs(self.s, self.changed(5, lambda run: run.update(variant=label))))

    def test_results_can_be_changed_by_the_caller(self):
        data = best.split_runs(self.s, self.runs)
        table = best.evaluate(self.s, *data)
        table['best']['options'].clear()
        table['history'][0]['options'].clear()
        table['settings'][0].clear()
        best.report(self.s, self.tables[-1])['matches'].clear()
        self.assertEqual(best.evaluate(self.s, *data), self.tables[-1])

    def test_finish_with_the_last_completed_look(self):
        table = best.evaluate(self.s, *best.split_runs(self.s, self.runs[:-1]))
        self.assertRaises(ValueError, best.report, self.s, table)
        r = best.report(self.s, table, stopped=True)
        self.assertEqual((r['look'], r['gain'], r['low']), (3, table['proof']['gain'], table['proof']['low']))
        for early in self.tables[:len(self.s['plan']['rounds']) + 1]:
            self.assertRaises(ValueError, best.report, self.s, early, stopped=True)

    def test_kept_results_are_small(self):
        self.assertLess(max(len(repr(value)) for value in best._KEPT.values()), 100_000)
        self.assertFalse(any(isinstance(value, desktop_best_search.learn) for kept in best._KEPT.values()
                             for value in (kept.values() if isinstance(kept, dict) else [kept])))

    def test_depth(self):
        s = make()
        d = best.depth(s)
        self.assertEqual((d['options'], d['search'] + d['proof'], d['blocks']),
                         (len(s['options']), s['budget'], len(s['contexts'])))
        self.assertAlmostEqual(d['smallest'], best.BOUND * best.SD * (4 / d['proof']) ** .5)

    def test_own_tactic_is_part_of_the_design(self):
        s, other = make(), make()
        s['own'], other['own'] = dict(mentality=3), dict(mentality=4)
        self.assertNotEqual(best.design_digest(s), best.design_digest(other))

    def test_labels_stay_short(self):
        # about the whole game: 22 cells, 110 player instructions, 25 team instructions
        sizes = (90,) * 22 + (2,) * 110 + (3,) * 25
        s = dict(options=[{'factor': f} for f, size in enumerate(sizes) for _ in range(size)])
        rng = random.Random(1)
        starts = [sum(sizes[:f]) for f in range(len(sizes))]
        for chance in (0, .1, .5, 1, 1):
            chosen = tuple(start + rng.randrange(size) for start, size in zip(starts, sizes) if rng.random() < chance)
            label = best._label(s, 'T', chosen, 11)
            self.assertLessEqual(len(label), 84)
            self.assertEqual(best.parse_label(s, label), (chosen, 11))
        last = tuple(start + size - 1 for start, size in zip(starts, sizes))
        self.assertEqual(best.parse_label(s, best._label(s, 'S', last, 0)), (last, 0))
        self.assertRaises(ValueError, best.parse_label, s, 'S0-' + 'v' * 90)

    def test_no_change_worth_trying_needs_no_proof(self):
        s, runs = make(), []
        finished = best._finished_round
        nothing = {'options': [], 'gain': 0., 'low': 0., 'high': 0.}
        best._KEPT.clear()
        with unittest.mock.patch.object(best, '_finished_round', lambda *a: dict(finished(*a), best=nothing)):
            runs, tables = finish(s, EFFECTS)
        best._KEPT.clear()
        self.assertEqual((tables[-1]['stage'], len(runs)), ('done', s['plan']['search']))
        self.assertEqual(best.report(s, tables[-1])['verdict'], 'none')

    def test_saved_effects_are_part_of_the_design(self):
        s = make()
        before = best.design_digest(s)
        s['start'] = {'role|0|Winger': [.1, .05]}
        self.assertNotEqual(best.design_digest(s), before)

    def test_design_digest(self):
        self.assertEqual(best.design_digest(self.s), best.design_digest(json.loads(json.dumps(self.s, sort_keys=True))))
        self.assertNotEqual(best.design_digest(self.s), best.design_digest(make(key='other')))
        # Settings read back from disk may list these in another order.
        own, start = {'team': {'2': 1, '1': 0}, 'mentality': 4}, {'role|1|B': [.1, .05], 'role|0|A': [.2, .05]}
        turned = dict(own=dict(reversed(own.items()), team={'1': 0, '2': 1}), start=dict(reversed(start.items())))
        self.assertEqual(best.design_digest({**self.s, 'own': own, 'start': start}), best.design_digest({**self.s, **turned}))


class Rules(unittest.TestCase):
    def test_forbidden_pairs_and_one_option_per_setting(self):
        s = make(forbidden=((0, 3), (3, 8)))
        runs, _ = finish(s, EFFECTS)
        groups = desktop_best_search.factor_groups(s['options'])
        for run in runs:
            row = set(best.parse_label(s, run['variant'])[0])
            self.assertFalse({0, 3} <= row or {3, 8} <= row)
            self.assertTrue(all(len(row & set(g)) <= 1 for g in groups))

    def test_app_rules_are_always_kept(self):
        # Option 5 needs option 0 (an instruction that needs a new role); at most three changes in all.
        def valid(options):
            return (5 not in options or 0 in options) and len(options) <= 3
        s = make()
        effects = [.3, -.3, -.2, -.2, .0, .5, .1, .0, .2, -.1]
        runs, tables = finish(s, effects, valid=valid)
        self.assertTrue(all(valid(best.parse_label(s, r['variant'])[0]) for r in runs))
        self.assertLessEqual({0, 5}, set(best.report(s, tables[-1])['options']))
        self.assertEqual(best.design_digest(s, valid), best.design_digest(s, valid))
        with self.assertRaises(ValueError):
            best.make_plan(s, lambda options: False)

    def test_live_updates_do_not_repeat_slow_work(self):
        s = make(key='live')
        runs = play(s, best.evaluate(s, {}, {})['needs'], EFFECTS)
        data = best.split_runs(s, runs)
        first = best.evaluate(s, *data)
        learn, desktop_best_search.learn = desktop_best_search.learn, None
        try:
            self.assertEqual(best.evaluate(s, *data), first)
        finally:
            desktop_best_search.learn = learn

    def test_experiments_with_equal_settings_keep_their_own_rules(self):
        s = make(key='same')
        for banned in (0, 3, 8):
            def valid(options, banned=banned):
                return banned not in options
            for label, _ in best.evaluate(s, {}, {}, valid)['needs']:
                self.assertNotIn(banned, best.parse_label(s, label)[0])

    def test_too_many_options_are_refused(self):
        with self.assertRaises(ValueError):
            make(sizes=(5,) * (best.MAX_OPTIONS // 5 + 1))

    def test_verdicts(self):
        s = make()
        for shift, verdict in ((-1., 'worse'), (0., 'unclear'), (1., 'better')):
            proof = {(t, k, i): (shift if t else 0) + (i % 4 - 1.5) for t in ((), (0,))
                     for k in range(4) for i in range(s['plan']['per_block'])}
            self.assertEqual(best.proof_look(s, (0,), proof, 4)['verdict'], verdict)

    def test_nothing_to_try(self):
        s = make(sizes=(1,))
        _, tables = finish(s, [-3.])
        self.assertEqual((tables[-1]['stage'], best.report(s, tables[-1])['verdict']), ('done', 'none'))

    def test_one_block(self):
        self.assertEqual(finish(make(contexts=1), EFFECTS)[1][-1]['stage'], 'done')


NOTHING = {'options': [], 'gain': 0., 'low': 0., 'high': 0.}


class Additions(unittest.TestCase):
    """Proving again after an unclear proof, and searching further after nothing was found."""

    def setUp(self):
        best._KEPT.clear()
        self.addCleanup(best._KEPT.clear)

    def unclear(self, gain=.1, key='u'):
        """A finished experiment whose proof measured exactly this gain."""
        s = make(key=key)
        runs, tables = finish(s, EFFECTS)
        while tables[-1]['proof']['verdict'] != 'unclear':
            shift = gain - tables[-1]['proof']['gain']
            runs = [copy.deepcopy(r) for r in runs]
            for r in runs:
                options, context = best.parse_label(s, r['variant'])
                if r['variant'][0] == 'T' and options:
                    r['statistics']['teams'][s['contexts'][context]['side']]['xg'] += shift
            tables = finish(s, EFFECTS, runs)[1]
        return s, runs, tables[-1]

    def test_second_proof_is_offered_only_when_unclear_and_in_favour(self):
        s, runs, table = self.unclear(.1)
        offered = best.report(s, table)['offer']
        self.assertEqual((offered['kind'], offered['search'], offered['matches']), ('proof', 0, offered['proof']))
        self.assertIsNone(best.offer(s, self.unclear(-.1)[2]))
        s = make()
        table = finish(s, EFFECTS)[1][-1]
        self.assertEqual(table['proof']['verdict'], 'better')
        self.assertIsNone(best.offer(s, table))
        self.assertRaises(ValueError, best.add, s, table, 'proof')
        self.assertNotIn('more', s)

    def test_second_proof_stands_alone(self):
        s, runs, table = self.unclear()
        digest, first = best.design_digest(s), best.report(s, table)
        self.assertRaises(ValueError, best.add, s, table, 'search')
        offered = best.add(s, table, 'proof')
        s = json.loads(json.dumps(s))
        self.assertEqual(best.design_digest(s), digest)
        waiting = best.evaluate(s, *best.split_runs(s, runs))
        self.assertEqual((waiting['stage'], waiting['matches'], waiting['total']), ('again', 1000, 1000 + offered['proof']))
        # Until its first look there is nothing new to judge.
        self.assertEqual({**best.report(s, waiting, stopped=True), 'offer': None}, {**first, 'offer': None})
        everything, tables = finish(s, EFFECTS, runs)
        fresh = everything[len(runs):]
        self.assertEqual(len(fresh), offered['proof'])
        self.assertFalse({r['seed'] for r in fresh} & {r['seed'] for r in runs})
        self.assertEqual([t['again']['look'] for t in tables], [0, 1, 2, 3, 4])
        result = best.report(s, tables[-1])
        self.assertEqual({key: result['first'][key] for key in ('gain', 'low', 'verdict')}, {key: first[key] for key in ('gain', 'low', 'verdict')})
        self.assertEqual(sum(result['matches'].values()), offered['proof'])
        self.assertIsNone(result['offer'])
        # The figures come from the fresh matches only.
        mean = {}
        for r in fresh:
            options, context = best.parse_label(s, r['variant'])
            mean.setdefault((bool(options), context), []).append(best._value(r, s['contexts'][context]['side']))
        blocks = range(len(s['contexts']))
        average = [sum(sum(mean[new, c]) / len(mean[new, c]) for c in blocks) / len(blocks) for new in (False, True)]
        self.assertAlmostEqual(result['gain'], average[1] - average[0])
        # Interrupted anywhere, it goes on to the same matches and result.
        for keep in (1001, 1000 + offered['proof'] // 3, len(everything) - 1):
            again, ends = finish(s, EFFECTS, everything[:keep])
            self.assertEqual({(r['variant'], r['seed']) for r in again}, {(r['variant'], r['seed']) for r in everything})
            self.assertEqual(ends[-1], tables[-1])
        # Changed records of the first proof are noticed.
        cut = [r for r in everything if r is not runs[-1]]
        self.assertRaises(ValueError, best.evaluate, s, *best.split_runs(s, cut))
        # Without the addition its matches belong to nothing.
        self.assertRaises(ValueError, best.split_runs, {**s, 'more': []}, everything)

    def test_second_proof_can_be_stopped_after_a_look(self):
        s, runs, table = self.unclear()
        size = best.add(s, table, 'proof')['proof']
        everything, tables = finish(s, EFFECTS, runs)
        part = best.evaluate(s, *best.split_runs(s, everything[:1000 + size // 2]))
        self.assertRaises(ValueError, best.report, s, part)
        result = best.report(s, part, stopped=True)
        self.assertEqual((result['look'], result['gain'], result['offer']), (2, tables[2]['again']['gain'], None))
        self.assertIsNotNone(result['first'])

    def test_second_proof_has_its_size_and_never_less_than_the_first(self):
        for budget in (5000, 10000, 20000):
            for contexts in (1, 2, 5, 12, 20, 24):
                s = make(budget, contexts)
                block, step = best._again_block(s), 2 * contexts * best.LOOKS
                self.assertEqual(block % best.LOOKS, 0)
                size = 2 * contexts * block
                self.assertTrue(size == s['plan']['proof'] >= 2400 or 2400 <= size < 2400 + step)

    def test_both_proofs_use_the_same_bound(self):
        self.assertEqual(best.BOUND, 2.024)
        s, runs, table = self.unclear()
        offered = best.add(s, table, 'proof')
        self.assertAlmostEqual(offered['smallest'], 2.024 * best.SD * 2 / offered['proof'] ** .5)
        final = finish(s, EFFECTS, runs)[1][-1]
        for proof, bound, begin, size in ((final['proof'], 2.024, 0, s['plan']['per_block']),
                                          (final['again'], 2.024, s['plan']['per_block'], best._again_block(s))):
            everything = best.split_runs(s, finish(s, EFFECTS, runs)[0])[1]
            groups = [[value for (o, c, n), value in everything.items() if o == options and c == context and begin <= n < begin + size]
                      for options in ((), tuple(final['best']['options'])) for context in range(len(s['contexts']))]
            self.assertEqual({len(group) for group in groups}, {size})
            freedom = len(groups) * (size - 1)
            squares = sum(sum((v - sum(g) / size) ** 2 for v in g) for g in groups)
            error = (squares / freedom * 2 / (size * len(s['contexts']))) ** .5
            self.assertAlmostEqual(proof['high'] - proof['gain'], best._t_bound(bound, freedom) * error)
        self.assertEqual(final['proof'], table['proof'])

    def further(self, last, key='n'):
        """Nothing found in the planned search; ``last`` is what the further search ends with (None: the real search decides)."""
        s, learn = make(key=key), best._finished_round
        planned = len(s['plan']['rounds'])

        def finished(settings, matches, sizes, number, valid):
            state = learn(settings, matches, sizes, number, valid)
            return state if number > planned and last is None else dict(state, best=last if number > planned else NOTHING)
        patch = unittest.mock.patch.object(best, '_finished_round', finished)
        patch.start()
        self.addCleanup(patch.stop)
        return s, *finish(s, EFFECTS)

    def test_search_further_then_prove(self):
        s, runs, tables = self.further(None)
        plan, digest = s['plan'], best.design_digest(s)
        offered = best.report(s, tables[-1])['offer']
        self.assertEqual((offered['kind'], offered['search'], offered['proof']), ('search', plan['proof'], plan['proof']))
        best.add(s, tables[-1], 'search')
        self.assertEqual(best.design_digest(s), digest)
        everything, tables = finish(s, EFFECTS, runs)
        self.assertEqual(len(everything), plan['total'] + plan['proof'])
        self.assertEqual(len({(r['variant'], r['seed']) for r in everything}), len(everything))
        stages = [t['stage'] for t in tables]
        self.assertEqual(stages[0], 'search')
        self.assertEqual(stages[-5:], ['proof'] * 4 + ['done'])
        self.assertEqual((tables[-1]['total'], tables[-1]['matches']), (len(everything),) * 2)
        self.assertEqual(tables[-1]['history'][-1]['matches'], plan['search'] + plan['proof'])
        self.assertEqual(best.report(s, tables[-1])['verdict'], 'better')
        proof = {r['seed'] for r in everything if r['variant'][0] == 'T'}
        self.assertFalse(proof & {r['seed'] for r in everything if r['variant'][0] == 'S'})
        for keep in (len(runs) + 5, len(runs) + plan['proof'] + 9):
            again, ends = finish(s, EFFECTS, everything[:keep])
            self.assertEqual({(r['variant'], r['seed']) for r in again}, {(r['variant'], r['seed']) for r in everything})
            self.assertEqual(ends[-1], tables[-1])

    def test_search_further_can_find_nothing_again(self):
        s, runs, tables = self.further(NOTHING)
        best.add(s, tables[-1], 'search')
        everything, tables = finish(s, EFFECTS, runs)
        self.assertEqual((len(everything), tables[-1]['stage']), (s['plan']['search'] + s['plan']['proof'], 'done'))
        result = best.report(s, tables[-1])
        self.assertEqual((result['verdict'], result['offer']), ('none', None))
        self.assertRaises(ValueError, best.add, s, tables[-1], 'search')

    def test_both_additions(self):
        s, runs, tables = self.further({**NOTHING, 'options': [6], 'gain': .1})  # a true gain of .1: rarely proven at this size
        best.add(s, tables[-1], 'search')
        runs, tables = finish(s, EFFECTS, runs)
        shift = .1 - tables[-1]['proof']['gain']
        for r in runs:
            options, context = best.parse_label(s, r['variant'])
            if r['variant'][0] == 'T' and options:
                r['statistics']['teams'][s['contexts'][context]['side']]['xg'] += shift
        table = best.evaluate(s, *best.split_runs(s, runs))
        size = best.add(s, table, 'proof')['proof']
        self.assertEqual(s['more'], ['search', 'proof'])
        everything, tables = finish(s, EFFECTS, runs)
        self.assertEqual(len(everything), s['plan']['total'] + s['plan']['proof'] + size)
        self.assertEqual(len({(r['variant'], r['seed']) for r in everything}), len(everything))
        self.assertIsNone(best.offer(s, tables[-1]))

    def test_a_false_addition_is_refused(self):
        s = make()
        runs, tables = finish(s, EFFECTS)
        for more in (['proof'], ['search'], ['proof', 'proof'], ['other']):
            changed = {**s, 'more': more}
            with self.assertRaises(ValueError, msg=more):
                best.evaluate(changed, *best.split_runs(changed, runs))


def rated(tactics=5, contexts=4, size=48, key='r'):
    s = dict(options=[{'factor': 0, 'kind': 'tactic'} for _ in range(tactics - 1)], forbidden=[], design_key=key, rating=size,
             seed_start=77, seed_step=2654435769, contexts=[{'side': c % 2} for c in range(contexts)])
    best.make_plan(s)
    return json.loads(json.dumps(s))


class Rating(unittest.TestCase):
    """Starting from the best of several tactics."""
    STRENGTH = [.6, 1.4, 1.1, -.5]  # over the user's own

    def test_rates_picks_and_proves(self):
        s = rated()
        runs, tables = finish(s, self.STRENGTH)
        self.assertEqual((len(runs), s['budget']), (s['plan']['total'],) * 2)
        result = best.report(s, tables[-1])
        self.assertEqual((result['options'], result['verdict'], result['offer'], result['small']), ([1], 'better', None, False))
        rating = result['rating']
        self.assertEqual({row['option'] for row in rating['rows']}, {None, 0, 1, 2, 3})
        self.assertEqual(rating['rows'][0]['option'], 1)
        self.assertEqual(sum(row['matches'] for row in rating['rows']), s['plan']['search'])
        self.assertGreaterEqual(rating['short'], 0)
        json.dumps(tables)
        for keep in (100, 700, len(runs) - 3):
            best._KEPT.clear()
            again, ends = finish(s, self.STRENGTH, runs[:keep])
            self.assertEqual({(r['variant'], r['seed']) for r in again}, {(r['variant'], r['seed']) for r in runs})
            self.assertEqual(ends[-1], tables[-1])

    def test_clearly_worse_tactics_drop_out_and_never_come_back(self):
        s = rated()
        runs, tables = finish(s, self.STRENGTH)
        first = s['plan']['rounds'][0]
        dropped = [row['option'] for row in tables[1]['rating']['rows'] if row['out'] == 1]
        self.assertIn(3, dropped)
        for r in runs[first:s['plan']['search']]:
            self.assertNotIn(best.parse_label(s, r['variant'])[0], [(option,) for option in dropped if option is not None])
        self.assertTrue(all(row['out'] is None or row['matches'] < first for row in tables[-1]['rating']['rows']))

    def test_the_users_own_tactic_can_be_the_pick(self):
        s = rated()
        runs, tables = finish(s, [-1.5, -1.2, -2., -1.8])
        result = best.report(s, tables[-1])
        self.assertEqual((result['verdict'], result['options'], result['offer']), ('none', [], None))
        self.assertEqual(len(runs), s['plan']['search'])

    def test_sizes(self):
        for tactics, contexts, size, total in ((10, 12, 48, 1440), (2, 12, 48, 384), (12, 12, 48, 1632), (20, 12, 24, 1200)):
            s = rated(tactics, contexts, size)
            self.assertEqual((s['plan']['search'], s['plan']['proof']), (total, 960))
        for contexts in range(1, 41):
            plan = rated(3, contexts)['plan']
            self.assertEqual(plan['per_block'] % best.LOOKS, 0)
            self.assertTrue(all(size % (3 * contexts) == 0 for size in plan['rounds'][:2]))
        for wrong in (dict(tactics=1), dict(tactics=21), dict(size=50)):
            self.assertRaises(ValueError, rated, **wrong)

    def test_a_tactic_the_app_refuses_is_refused_before_the_start(self):
        s = rated()
        self.assertRaises(ValueError, best.make_plan, s, lambda options: options != (2,))

    def test_an_unclear_proof_can_be_repeated(self):
        s = rated(3)
        runs, tables = finish(s, [.08, .0])
        table = tables[-1]
        if table['best']['options']:
            shift = .08 - table['proof']['gain']
            for r in runs:
                options, context = best.parse_label(s, r['variant'])
                if r['variant'][0] == 'T' and options:
                    r['statistics']['teams'][s['contexts'][context]['side']]['xg'] += shift
            table = best.evaluate(s, *best.split_runs(s, runs))
        self.assertEqual(best.offer(s, table)['kind'], 'proof')
        best.add(s, table, 'proof')
        self.assertEqual(finish(s, [.08, .0], runs)[1][-1]['stage'], 'done')

    def test_the_statement_about_the_pick_holds(self):
        rng, true = random.Random(3), 0
        for case in range(100):
            strength = [0.] + [rng.gauss(0, .15) for _ in range(5)]
            s = dict(options=[{'factor': 0}] * 5, contexts=[None] * 4, rating=24)
            sizes, matches = rating.rounds(s), []
            rows = rating.first_rows(s, sizes[0], None)
            for number, size in enumerate(sizes, 1):
                matches += [(o, c, strength[o[0] + 1 if o else 0] + rng.gauss(0, 1.3)) for o, c in (rows[i % len(rows)] for i in range(size))]
                state = rating.learn(s, matches, sizes[:number], None)
                rows = state.rows(number + 1, 0)
            true += max(strength) - strength[state.pick[0] + 1 if state.pick else 0] <= state.short + 1e-9
        self.assertGreaterEqual(true, 95)


class Small(unittest.TestCase):
    def test_a_proven_gain_that_may_be_small_is_marked(self):
        s = make()
        table = finish(s, EFFECTS)[1][-1]
        for verdict, low, small in (('better', .01, True), ('better', .099, True), ('better', .1, False), ('unclear', -.1, False)):
            table['proof'].update(verdict=verdict, low=low, gain=.2)
            self.assertEqual(best.report(s, table)['small'], small)


if __name__ == '__main__':
    unittest.main()
