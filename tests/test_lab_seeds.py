"""Lab experiments play matches of their own; saved experiments and plain runs keep their seeds."""
import copy
import json
import unittest

from server_inputs import app
import desktop_tactical_analysis as tactical

SCENARIO = app.validate_scenario(copy.deepcopy(app.DEFAULT))


def other_tactic():
    """The sample scenario with one team instruction of the tested team changed."""
    scenario = copy.deepcopy(SCENARIO)
    own = scenario['teams'][0]['instructions']
    group = next(group for group in app.GROUPS.values() if group['possession_phase'] == 1)
    key = str(group['id'])
    own[key] = next(choice['id'] for choice in group['options']
                    if choice['id'] != own[key] and not app.team_conflicts({**own, key: choice['id']}))
    return app.validate_scenario(scenario)


def prepared(plan, **changes):
    data = dict(scenario=SCENARIO, kind='role', side=0, home_away=True, opponents='current', phases=[0], slots=[9],
                groups=[], plan=plan, target=.3, confidence=.9, direction='improve', interactions='flag',
                exploration_count=8, validation_count=32, validate_all=False, seed_mode='fixed', first_seed=42)
    data.update(changes)
    _, details, _, mode, seeds, _ = app.prepare_tactical_screen(data, copy.deepcopy(data['scenario']))
    details.pop('_planned', None)
    return details, mode, seeds


def first_seeds(details):
    return {seed for _, seed in tactical.automatic_table([], details)['needs']}


DIFFERENT = (dict(scenario=None), dict(first_seed=43), dict(slots=[10]), dict(home_away=False))


class LabSeedTests(unittest.TestCase):
    def changed(self):
        for changes in DIFFERENT:
            yield {**changes, **({'scenario': other_tactic()} if 'scenario' in changes else {})}

    def test_an_automatic_experiment_has_seeds_of_its_own(self):
        details, mode, _ = prepared('automatic')
        again, _, _ = prepared('automatic')
        self.assertEqual(mode, 'fixed')
        self.assertEqual((details['seed_start'], details['seed_step'], details['design_key']),
                         (again['seed_start'], again['seed_step'], again['design_key']))
        self.assertTrue(details['design_key'].startswith('fixed-'))
        self.assertEqual(details['seed_step'] % 2, 1)
        mine = first_seeds(details)
        self.assertEqual(mine, first_seeds(json.loads(json.dumps(details))))
        for changes in self.changed():
            theirs, _, _ = prepared('automatic', **changes)
            self.assertNotEqual(theirs['seed_start'], details['seed_start'], changes)
            self.assertFalse(mine & first_seeds(theirs), changes)
        target, _, _ = prepared('automatic', target=.4)
        self.assertNotEqual(target['seed_start'], details['seed_start'])

    def test_a_manual_experiment_has_seeds_of_its_own(self):
        details, mode, seeds = prepared('manual')
        _, _, again = prepared('manual')
        self.assertEqual((mode, seeds), ('fixed', again))
        self.assertEqual(len(set(seeds)), 40)
        self.assertEqual(details['exploration_seeds'] + details['validation_seeds'], seeds)
        for changes in self.changed():
            _, _, theirs = prepared('manual', **changes)
            self.assertFalse(set(seeds) & set(theirs), changes)

    def test_random_seeds_stay_random(self):
        first, mode, _ = prepared('automatic', seed_mode='random')
        second, _, _ = prepared('automatic', seed_mode='random')
        self.assertEqual(mode, 'random')
        self.assertNotEqual((first['seed_start'], first['design_key']), (second['seed_start'], second['design_key']))
        self.assertFalse(first['design_key'].startswith('fixed-'))
        _, mode, seeds = prepared('manual', seed_mode='random')
        self.assertEqual((mode, len(set(seeds))), ('random', 40))

    def test_a_saved_experiment_keeps_the_seeds_it_was_planned_with(self):
        # As saved before this change: the user's seed, step 1. Nothing recomputes them.
        details, _, _ = prepared('automatic')
        saved = json.loads(json.dumps({**details, 'seed_start': 42, 'seed_step': 1, 'design_key': 'fixed-42'}))
        seeds = first_seeds(saved)
        self.assertEqual(min(seeds), 42)
        self.assertLess(max(seeds), 42 + 10 * len(seeds))
        self.assertTrue(tactical.supported(saved))
        self.assertEqual(saved['automatic'], tactical.sampling_plan.VERSION)

    def test_an_attribute_experiment_has_seeds_of_its_own(self):
        def prepared(scenario=SCENARIO, first=42, mode='fixed', **changes):
            data = {**dict(side=0, slots=[9], exploration_count=4, opponents='current', seed_mode=mode), **changes}
            _, seeds = app.match_seeds({'seed_mode': 'fixed', 'first_seed': first, 'count': 8})
            _, details, stored = app.prepare_attribute_screen(data, copy.deepcopy(scenario), seeds)
            return details, app.attribute_seeds(data, details, stored, seeds)
        details, seeds = prepared()
        self.assertEqual(seeds, prepared()[1])
        self.assertEqual(len(set(seeds)), 8)
        self.assertEqual(details['exploration_seeds'] + details['validation_seeds'], seeds)
        self.assertEqual(len(details['exploration_seeds']), 4)
        for changes in (dict(scenario=other_tactic()), dict(first=43), dict(slots=[10]), dict(attribute_increase=2)):
            self.assertFalse(set(seeds) & set(prepared(**changes)[1]), list(changes))
        # Random seeds, and a saved experiment's own list, are used as they are.
        details, seeds = prepared(mode='random')
        self.assertEqual(seeds, list(range(42, 50)))
        self.assertEqual(details['exploration_seeds'] + details['validation_seeds'], seeds)

    def test_plain_and_ab_runs_keep_the_seeds_as_entered(self):
        self.assertEqual(app.match_seeds({'seed_mode': 'fixed', 'first_seed': 42, 'count': 5}),
                         ('fixed', [42, 43, 44, 45, 46]))
        self.assertEqual(app.match_seeds({'seeds': [9, 3, 7]}), ('fixed', [9, 3, 7]))


if __name__ == '__main__':
    unittest.main()
