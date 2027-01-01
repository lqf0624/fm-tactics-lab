import itertools, math, random, unittest
import source_path
import desktop_best_search as m, desktop_best_tactic as best
PL = [p for p in m.PLACES if p != 'GK']
FLAT = ['GK', 'DL', 'DCL', 'DCR', 'DR', 'MCL', 'MCR', 'AML', 'AMR', 'AMC', 'ST']
THREE = ['GK', 'DCL', 'DC', 'DCR', 'WBL', 'WBR', 'MCL', 'MCR', 'AMC', 'STL', 'STR']


def make(own, moves, more=(), forbidden=()):
    options = [dict(factor=f'{p}/{i}', kind='cell', phase=p, slot=i, position=q, role=r) for p, i, q, r in moves]
    return dict(options=options + list(more), own=dict(mentality=4, cells=[[[p, 'R'] for p in o] for o in own], team={}, player=[[{}] * 11] * 2),
                forbidden=list(forbidden), budget=2500, design_key='m', seed_start=1, seed_step=2654435769, contexts=[{'side': 0}])


def rules(s):
    def ok(row):
        places = [[c[0] for c in p] for p in s['own']['cells']]
        for o in row:
            x = s['options'][o]
            if x['kind'] == 'cell':
                places[x['phase']][x['slot']] = x['position']
        banned = {tuple(p) for p in s['forbidden']}
        return all(len(set(p)) == 11 for p in places) and not any(p in banned for p in itertools.combinations(row, 2))
    return ok


def run(s, effect, n=1200, seed=1, sd=1.31):
    s['design_key'], ok, g = str(seed), rules(s), random.Random(seed)
    rows = m.first_rows(s, n, ok)
    return rows, m.learn(s, [(o, c, effect(o) + g.gauss(0, sd)) for o, c in rows], [n], ok)


class V12(unittest.TestCase):
    def test_every_pair_is_scored_exactly_in_any_shape(self):
        g, backs = random.Random(5), set()
        for trial in range(60):
            own = [['GK'] + g.sample(PL, 10) for _ in (0, 1)]
            if trial % 3 == 0:
                own[0] = list(THREE)
            moves = [(p, i, q, r) for p in (0, 1) for i in g.sample(range(1, 11), 6) for q in PL
                     if q != own[p][i] and (q in own[p] or g.random() < .3) for r in ('R', 'Q')]
            s = make(own, moves); ok = rules(s); seen = {}
            class Spy(m.learn):
                def _pick(self, effects):
                    return super()._pick(effects)
            st = Spy(s, [], [], ok); sp = st.space
            e = [g.gauss(0, 1) for _ in range(st.size)]
            far = e[st.blocks + sp.index['distance|']]
            value = lambda row: sum(e[st.blocks + n] * x for n, x in sp.vector(row).items())
            for i, (a, b, saved) in enumerate(st.pairs):
                row = tuple(sorted((a, b)))
                used = sum(e[st.blocks + n] * x for n, x in st.whole[i]) if st.sorts[i][0] == 'swap' else value((a,)) + value((b,)) + far * saved
                self.assertAlmostEqual(used, value(row), 9)
                if st.sorts[i][0] == 'swap':
                    self.assertFalse([n for n in sp.vector(row) if sp.names[n].split('|')[0] in ('backs', 'height', 'strikers', 'place')
                                      and abs(sp.vector(row)[n]) > 1e-9])
                    backs.add(sum(x[:2] == 'DC' for x in own[s['options'][a]['phase']]))
        self.assertTrue({0, 1, 2, 3} <= backs, backs)

    def test_centre_back_swap_is_recommended(self):
        s = make([THREE] * 2, [(0, 2, 'MCL', 'R'), (0, 6, 'DC', 'R'), (0, 8, 'MC', 'R'), (1, 4, 'ML', 'R'), (0, 1, 'DMC', 'R'), (0, 3, 'DMR', 'R'), (1, 1, 'DMC', 'R'), (1, 3, 'DMR', 'R')])
        sp = m._Space(s)
        short = lambda o: sum(sp.vector(o).get(sp.index[f'backs|{p}'], 0) for p in (0, 1))
        good = sum({0, 1} <= set(run(s, lambda o: .35 * ({0, 1} <= set(o)) - .8 * short(o), seed=k)[1].best['options']) for k in range(20))
        bad = sum({0, 1} <= set(run(s, lambda o: -.3 * ({0, 1} <= set(o)) - .8 * short(o), seed=k)[1].best['options']) for k in range(20))
        print('three centre-backs, swap +.35 recommended', good, 'of 20; swap -.30', bad, 'of 20')
        self.assertGreater(good, 8); self.assertLessEqual(bad, 2)     # one round only; the proof is the guard

    def test_a_swap_is_one_change_everywhere(self):
        s = make([FLAT] * 2, [(0, 7, 'AMR', 'R'), (0, 8, 'AML', 'R'), (0, 5, 'DMC', 'R'), (1, 5, 'DMC', 'R')])
        sp = m._Space(s); name = lambda row: {sp.names[n]: x for n, x in sp.vector(row).items()}
        self.assertEqual(name((0, 1))['count|'], 1.); self.assertEqual(name((0, 1))['swap|0|7|8'], 1.)
        self.assertEqual(name((2, 3))['count|'], 2.)
        rows, st = run(s, lambda o: 1.2 * ({0, 1} <= set(o)), 600)
        self.assertLessEqual({0, 1}, set(st.best['options'])); self.assertIn([0, 1], st.best['changes'])
        self.assertEqual(sorted(o for c in st.best['changes'] for o in c), st.best['options'])
        gain, error = st._gain([(0, 1)])[0]
        self.assertEqual(st.space.price * len(st.space.changes((0, 1))), m.PRICE)
        for o, _ in rows + st.rows(2, 200):
            self.assertIn(len({0, 1} & set(o)), (0, 2)); self.assertTrue(rules(s)(o))
        _, st = run(s, lambda o: -1.2 * ({0, 1} <= set(o)), 600)
        self.assertEqual(st._cautious((0, 1)), ()); self.assertEqual(st._cautious((0, 1, 3)) in ((), (3,)), True)
        self.assertEqual([st.best['changes'], st.best['options']], [[[o] for o in st.best['options']], st.best['options']])
        self.assertEqual(sorted(o for c in st.space.changes((0, 1, 3)) for o in c), [0, 1, 3])

    def test_a_swap_displaces_instructions_the_new_role_forbids(self):
        moves = [(0, 7, 'AMR', 'R'), (0, 8, 'AML', 'R')]
        s = make([FLAT] * 2, moves, [dict(factor='i', kind='player', phase=0, slot=7, group='g', group_id=5, value=1)], [[0, 2]])
        sp = m._Space(s); sp.pairs(rules(s))
        self.assertEqual(sp.join((2,), (0, 1)), (0, 1))
        _, st = run(s, lambda o: .5 * (2 in o) + 1.5 * ({0, 1} <= set(o)), 900)
        self.assertEqual(st.best['options'], [0, 1])

    def test_each_sort_of_pair_is_proposed(self):
        """Few swaps beside thousands of two-phase moves, many role choices each."""
        roles = 'RABCD'
        moves = [(p, i, q, r) for p in (0, 1) for i in range(1, 11) for q in PL if q != FLAT[i] and (q in FLAT[max(1, i - 1):i + 2] or q in ('DMC', 'MC', 'STL')) for r in roles]
        s = make([FLAT] * 2, moves); ok = rules(s); sp = m._Space(s); pairs = sp.pairs(ok)
        rows = m.first_rows(s, 1000, ok)
        kinds = [{sp.sort(c) for c in sp.changes(o) if len(c) == 2} for o, _ in rows]
        have = {k for x in kinds for k in x}; allk = {sp.sort(p[:2]) for p in pairs if sp.swap(*p[:2])}
        print('pairs', len(pairs), 'swaps', sum(sp.swap(*p[:2]) for p in pairs), 'rows with a swap', sum(map(bool, kinds)), 'of', len(rows), 'physical swaps played', len(have), 'of', len(allk))
        self.assertGreater(sum(map(bool, kinds)), .05 * len(rows)); self.assertGreater(len(have), .9 * len(allk))
        h = [(o, c, random.Random(i).gauss(0, 1.3)) for i, (o, c) in enumerate(rows)]
        st = m.learn(s, h, [1000], ok)
        self.assertTrue(all(f'swap|{"|".join(map(str, k[1]))}' in st.space.index for k in allk))

    def test_three_moves_chains_and_a_swap_with_one_more(self):
        own = FLAT
        moves = [(0, 7, 'AMR', 'R'), (0, 8, 'AML', 'R'), (0, 5, 'DMC', 'R'),       # swap, and a free place
                 (0, 9, 'MCR', 'R'), (0, 6, 'ST', 'R'), (0, 10, 'STL', 'R'), (0, 10, 'AMC', 'R')]     # 9 to 6 to 10 to free; or round in a ring
        s = make([own] * 2, moves); ok = rules(s)
        sp = m._Space(s); sp.pairs(ok)
        for row, fine in (((0, 1, 2), True), ((3, 4, 5), True), ((3, 4, 6), True), ((0, 1, 2, 5), False), ((2, 5), True)):
            self.assertEqual((not sp.crowded(row)) and ok(row), fine, row)
        self.assertFalse(ok((3, 4)) or ok((3,)) or ok((4,)) or ok((0,)) or ok((3, 5)))        # illegal shapes
        self.assertEqual(sp.changes((0, 1, 2)), [(0, 1), (2,)]); self.assertEqual(sp.changes((3, 4, 6)), [(3,), (4,), (6,)])
        for goal in ((0, 1, 2), (3, 4, 5), (3, 4, 6)):
            worth = (lambda o: 1. * ({0, 1} <= set(o)) + .8 * (2 in o)) if goal == (0, 1, 2) else lambda o: 1.5 * (set(goal) <= set(o))
            rows, st = run(s, worth, 1500, sd=1.)
            following = st.rows(2, 200)
            self.assertTrue(all(ok(o) and not sp.crowded(o) for o, _ in rows + following))
            self.assertLessEqual(set(goal), set(st.best['options']), goal)
            self.assertTrue(ok(tuple(st.best['options'])))
            _, st = run(s, lambda o: -1.5 * (set(goal) <= set(o)), 1500, sd=1.)
            left = st._cautious(goal)
            self.assertTrue(ok(left)); self.assertNotEqual(left, goal)

    def test_unselected_players_stay(self):
        s = make([FLAT] * 2, [(0, 7, 'AMR', 'R'), (0, 5, 'DMC', 'R')]); sp = m._Space(s); sp.pairs(rules(s))
        self.assertEqual(sp.partners[0], set()); self.assertTrue(sp.hopeless(0, (1,)))
        rows, st = run(s, lambda o: 1. * (0 in o))
        self.assertFalse([o for o, _ in rows + st.rows(2, 100) if 0 in o])

    def test_nothing_skipped_and_version(self):
        self.assertEqual(m.VERSION, 11); self.assertFalse(hasattr(m, 'WORTH')); self.assertFalse(hasattr(m.learn, '_open'))
        self.assertEqual(best.VERSION, 11005)


if __name__ == '__main__':
    unittest.main()
