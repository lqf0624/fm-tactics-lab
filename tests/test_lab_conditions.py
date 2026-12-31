"""Lab conditions: team quality, familiarity, opponents, positions and the sampling plan."""
import copy
import random
import unittest
from unittest.mock import patch

from server_inputs import app
import desktop_lab_conditions as lab
import desktop_sampling_plan as plan
import desktop_tactical_analysis as tactical
import fm27_profiles as profiles
import fm27_tactic_pool as pools

OUTFIELD = [1, 1] + [20] * 13
SAVE = 'a' * 16
KEEPER = [20] + [1] * 14


def request(**changes):
    value = dict(kind='role', side=0, phases=[0], slots=[5], plan='automatic', target=.6, confidence=.95,
                 opponents=['current'], seed_mode='fixed', first_seed=7, home_away=True)
    return {**value, **changes}


def with_pool(count):
    scenario = copy.deepcopy(app.DEFAULT)
    entries = []
    for number in range(count):
        entry = pools.entry_from_team(scenario['teams'][1], f'Pool {number}')
        # Six mentalities differ from the current tactic's.
        entry['tactic']['mentality'] = [m for m in range(1, 8) if m != scenario['teams'][1]['mentality']][number % 6]
        entry['tactic']['instructions'] = dict(entry['tactic']['instructions'])
        entries.append(entry)
    scenario['away_tactic_pool'] = pools.normalize({'entries': entries})
    return scenario


def prepare(scenario, **changes):
    data = request(**changes)
    variants, details, _, _, _, _ = app.prepare_tactical_screen(data, app.validate_scenario(scenario))
    return variants, details


class TeamTests(unittest.TestCase):
    def assert_identical(self, team, level):
        size = team['roster_size']
        used = team['players'][:size]
        keepers = [i for i, p in enumerate(used) if p['attributes'][:15] == KEEPER]
        self.assertEqual(len(keepers), 2)
        self.assertIn(team['lineup'][0], keepers)
        for index, player in enumerate(used):
            if index not in keepers:
                self.assertEqual(player['attributes'][:15], OUTFIELD)
            self.assertEqual(player['attributes'][15:], used[0]['attributes'][15:])
            self.assertEqual(player['native_profile'], used[0]['native_profile'])
        self.assertEqual(set(used[0]['native_profile']), set(profiles.FIELDS))
        self.assertEqual(used[0]['native_profile']['current_ability'], lab.LEVELS[level]['ca'])
        self.assertEqual(used[0]['attributes'][49], lab.LEVELS[level]['attribute'])

    def test_every_matchup_at_both_venues(self):
        variants, details = prepare(app.DEFAULT, matchups=['favourite', 'underdog', 'even'])
        self.assertEqual([row['id'] for row in details['matchups']], ['underdog', 'even', 'favourite'])
        self.assertEqual(len(variants), 6)
        for (_, scenario), context in zip(variants, details['contexts']):
            tested = context['side']
            self.assertEqual(tested, int(context['reverse']))
            self.assert_identical(scenario['teams'][tested], 'mid')
            self.assert_identical(scenario['teams'][1 - tested], lab.MATCHUPS[context['matchup']])

    def test_away_team_can_be_the_tested_team(self):
        variants, details = prepare(app.DEFAULT, side=1, matchups=['underdog'])
        for (_, scenario), context in zip(variants, details['contexts']):
            self.assert_identical(scenario['teams'][context['side']], 'mid')
            self.assert_identical(scenario['teams'][1 - context['side']], 'world')

    def test_non_quality_attributes_do_not_change_with_ca(self):
        variants, _ = prepare(app.DEFAULT, matchups=['underdog', 'favourite'])
        names = {row['name']: row['id'] for row in app.CATALOG['attributes']}
        fixed = [names[n] for n in ('Dirtiness', 'InjuryProneness', 'Eccentricity', 'TendencyToPunch')]
        self.assertEqual(sorted(fixed), sorted(lab.NEUTRAL_ATTRIBUTES))
        for _, scenario in variants:
            for team in scenario['teams']:
                self.assertEqual({p['attributes'][i] for p in team['players'][:23] for i in fixed}, {50})

    def test_outfield_goalkeeper_familiarity_is_always_corrected(self):
        scenario = copy.deepcopy(app.DEFAULT)
        for player in scenario['teams'][0]['players']:
            player['attributes'][0] = 20
        for team in scenario['teams']:
            team['roster_size'] = 23
        for players in ('automatic', 'edited'):
            variants, _ = prepare(scenario, players=players)
            for _, item in variants:
                for team in item['teams']:
                    for slot, index in enumerate(team['lineup']):
                        self.assertEqual(team['players'][index]['attributes'][:15], OUTFIELD if slot else KEEPER)
                    bench = [p for i, p in enumerate(team['players'][:23]) if i not in team['lineup']]
                    keepers = [p for p in bench if p['attributes'][:15] == KEEPER]
                    # The sample benches have no goalkeeper; automatic setup makes one.
                    self.assertEqual(len(keepers), 1 if players == 'automatic' else 0)
                    self.assertTrue(all(p['attributes'][:15] in (KEEPER, OUTFIELD) for p in bench))

    def test_bench_goalkeepers_are_recognised(self):
        team = copy.deepcopy(app.DEFAULT['teams'][0])
        original = copy.deepcopy(team['players'])
        self.assertEqual(lab.goalkeepers(team, original), {0})
        original[14]['attributes'][:15] = KEEPER
        for player in team['players']:
            player['attributes'][0] = 20
        self.assertEqual(lab.goalkeepers(team, original), {0, 14})

    def test_edited_teams_keep_everything_but_familiarity(self):
        scenario = copy.deepcopy(app.DEFAULT)
        scenario['teams'][1]['roster_size'] = 23
        scenario['teams'][0]['players'][3]['attributes'][49] = 97
        variants, details = prepare(scenario, players='edited')
        self.assertEqual((details['players'], details['matchups'], len(variants)), ('edited', [], 2))
        home = variants[0][1]['teams'][0]['players']
        for before, after in zip(scenario['teams'][0]['players'], home):
            self.assertEqual(before['attributes'][15:], after['attributes'][15:])
            self.assertEqual(before['native_profile'], after['native_profile'])

    def test_match_settings_are_equal_and_importance_is_left_to_the_engine(self):
        scenario = copy.deepcopy(app.DEFAULT)
        scenario['match_importance'] = 19
        scenario['experimental_execution'] = [90, 10]
        variants, _ = prepare(scenario)
        for _, item in variants:
            self.assertNotIn('match_importance', item)
            self.assertEqual(item['experimental_execution'], [lab.EXECUTION, lab.EXECUTION])
            self.assertEqual({t['roster_size'] for t in item['teams']}, {23})
            self.assertEqual({p['native_profile']['team_cohesion'] for t in item['teams'] for p in t['players'][:23]}, {80})

    def test_the_board_is_never_changed(self):
        scenario = app.validate_scenario(copy.deepcopy(app.DEFAULT))
        before = copy.deepcopy(scenario)
        app.prepare_tactical_screen(request(), scenario)
        self.assertEqual(scenario, before)

    def test_shorter_squad_keeps_a_late_starter(self):
        scenario = copy.deepcopy(app.DEFAULT)
        away = scenario['teams'][1]
        away['lineup'][4], away['captains'] = 25, [25, 24, 4]
        away['takers']['penalties'] = [25, 4]
        name = away['players'][25]['name']
        scenario['teams'][0]['phases'][1][3].update(target_player=25)
        scenario['teams'][0]['phases'][1][3]['instructions']['14'] = 34
        teams = lab.apply(scenario, 0, app.DEFAULT['teams'], 'even')['teams']
        away = teams[1]
        self.assertLess(max(away['lineup']), 23)
        self.assertEqual(len(set(away['lineup'])), 11)
        self.assertEqual(away['players'][away['lineup'][4]]['name'], name)
        self.assertEqual(away['captains'], [away['lineup'][4], 4])
        self.assertEqual(away['takers']['penalties'], [away['lineup'][4], 4])
        self.assertEqual([p['native_id'] for p in away['players']],
                         [p['native_id'] for p in app.DEFAULT['teams'][1]['players']])
        self.assertEqual(teams[0]['phases'][1][3]['target_player'], 255)
        app.encode_scenario(scenario)

    def test_marking_targets_follow_the_player_when_a_squad_is_shortened(self):
        scenario = copy.deepcopy(app.DEFAULT)
        away = scenario['teams'][1]
        away['lineup'][4] = 25
        order = lab.squad_order(away)
        names = {}
        for slot in range(1, 11):
            target = 9 + slot
            scenario['teams'][0]['phases'][1][slot]['target_player'] = target
            names[slot] = away['players'][order[target]]['name']
        scenario['teams'][0]['phases'][1][1]['target_player'] = order.index(24)
        lab.apply(scenario, 0, app.DEFAULT['teams'], limit=23)
        order = lab.squad_order(away)
        for slot in range(2, 11):
            target = scenario['teams'][0]['phases'][1][slot]['target_player']
            self.assertEqual(away['players'][order[target]]['name'], names[slot])
        self.assertEqual(scenario['teams'][0]['phases'][1][1]['target_player'], 255)

    def test_edited_teams_are_shortened_only_when_venues_swap(self):
        scenario = app.validate_scenario(copy.deepcopy(app.DEFAULT))
        before = copy.deepcopy(scenario)
        for home_away, sizes in ((True, {23}), (False, {23, 26})):
            variants, details = prepare(scenario, players='edited', home_away=home_away)
            self.assertEqual({t.get('roster_size', len(t['players'])) for _, s in variants for t in s['teams']}, sizes)
            data = dict(side=0, slots=[5], event_details=False, exploration_count=4, attribute_scope='roles',
                        opponents=['current'], players='edited', home_away=home_away)
            variants, _, _ = app.prepare_attribute_screen(data, scenario, list(range(6)))
            self.assertEqual({t.get('roster_size', len(t['players'])) for _, s in variants for t in s['teams']}, sizes)
        self.assertEqual(scenario, before)

    def test_attribute_lab_uses_the_same_teams(self):
        data = dict(side=0, slots=[5], event_details=False, exploration_count=4, attribute_scope='roles',
                    opponents=['current'], matchups=['underdog', 'favourite'], home_away=True)
        variants, details, _ = app.prepare_attribute_screen(data, copy.deepcopy(app.DEFAULT), list(range(6)))
        self.assertEqual(len(variants), 4 * 5)
        variants = dict(variants)
        for case in details['cases']:
            self.assertEqual(case['side'], case['reverse'])
            self.assertEqual((case['before'], case['after']), (63, 78))
            base = variants[case['baseline']]['teams']
            self.assert_identical(base[case['side']], 'mid')
            self.assert_identical(base[1 - case['side']], lab.MATCHUPS[case['matchup']])


class OpponentTests(unittest.TestCase):
    def test_ticked_tactics_become_contexts_and_are_named(self):
        scenario = with_pool(6)
        for keys, names in ((['current'], ['当前对手']), ([3], ['Pool 3']), (['current', 0, 5], ['当前对手', 'Pool 0', 'Pool 5'])):
            variants, details = prepare(scenario, opponents=keys, matchups=['even', 'underdog'])
            self.assertEqual(details['opponent_names'], names)
            self.assertEqual(len(variants), len(keys) * 4)
            for (_, item), context in zip(variants, details['contexts']):
                expected = scenario['teams'][1]['mentality'] if context['opponent'] == '当前对手' else (
                    scenario['away_tactic_pool']['entries'][int(context['opponent'][5:])]['tactic']['mentality'])
                self.assertEqual(item['teams'][1 - context['side']]['mentality'], expected)

    def test_away_tested_team_faces_the_ticked_tactic_at_home(self):
        scenario = with_pool(2)
        variants, details = prepare(scenario, side=1, opponents=[1])
        for (_, item), context in zip(variants, details['contexts']):
            self.assertEqual(item['teams'][1 - context['side']]['mentality'],
                             scenario['away_tactic_pool']['entries'][1]['tactic']['mentality'])

    def test_invalid_choices_are_refused(self):
        scenario = app.validate_scenario(with_pool(2))
        for changes in (dict(opponents=[]), dict(opponents=[2]), dict(opponents=[0, 0]), dict(matchups=[]),
                        dict(matchups=['other']), dict(players='identical')):
            with self.subTest(changes), self.assertRaises(ValueError):
                app.tactical_screen_plan(request(**changes), scenario)

    def test_the_same_tactic_twice_is_refused(self):
        scenario = with_pool(1)
        scenario['away_tactic_pool']['entries'][0]['tactic']['mentality'] = scenario['teams'][1]['mentality']
        with self.assertRaisesRegex(ValueError, '战术相同'):
            app.tactical_screen_plan(request(opponents=['current', 0]), app.validate_scenario(scenario))

    def test_manual_plan_size_is_limited_before_it_is_prepared(self):
        with self.assertRaisesRegex(ValueError, '套比赛输入'):
            app.require_prepared_inputs(app.MAX_PREPARED_INPUTS + 1)


class SaveTests(unittest.TestCase):
    """A simulated save: the library is replaced, the rest is the real path."""
    def plan(self, opponent_size=23, target=None, **changes):
        scenario = copy.deepcopy(app.DEFAULT)
        if target is not None:
            cell = scenario['teams'][0]['phases'][1][5]
            cell['target_player'] = target
            cell['instructions']['14'] = 34
        for side, team in enumerate(scenario['teams']):
            team['roster_size'] = opponent_size if side else 23
            for index, player in enumerate(team['players']):
                player['source_uid'] = 1000 * (side + 1) + index
            team['roster_source'] = {'id': SAVE, 'club_uid': side + 1}
            team['squad'] = [{**copy.deepcopy(player), 'initial_attributes': list(player['attributes'])}
                             for player in team['players']]
        scenario = app.validate_scenario(scenario)
        opponent = scenario['teams'][1]
        library = unittest.mock.MagicMock()
        library.folder.return_value.is_dir.return_value = True
        library.inspect_opponents.return_value = {'opponents': [
            dict(key='k', name='Club', available=True, club_uid=2, side=1)]}
        library.opponent_team.side_effect = lambda *args: copy.deepcopy(opponent)
        data = request(save_id=SAVE, club_uid=1, opponents=['k'], **changes)
        with patch.object(app, 'SAVE_LIBRARY', library), patch.object(app, 'match_opposition'):
            variants, details, *_ = app.prepare_tactical_screen(data, scenario)
        return variants, details

    def test_real_squads_by_default_with_perfect_familiarity(self):
        variants, details = self.plan()
        self.assertEqual((details['players'], details['opponent_names'], len(variants)), ('edited', ['Club'], 2))
        for _, item in variants:
            for team in item['teams']:
                self.assertGreater(len({tuple(p['attributes'][15:]) for p in team['players'][:23]}), 5)
                for slot, index in enumerate(team['lineup']):
                    self.assertEqual(team['players'][index]['attributes'][:15], OUTFIELD if slot else KEEPER)

    def test_candidates_and_baseline_have_the_same_marking_targets(self):
        for size, target, players, expected in ((18, 20, 'automatic', 255), (18, 14, 'automatic', 14), (23, 20, 'edited', 20)):
            for plan_mode in ('manual', 'automatic'):
                variants, details = self.plan(size, 20 if target == 20 else 14, players=players, plan=plan_mode,
                                              phases=[1], home_away=False)
                scenarios = [item for _, item in variants]
                if plan_mode == 'automatic':
                    planned = details['_planned']
                    scenarios += [planned.scenario(plan.cell_label((index,), 0)) for index in range(len(details['options']))]
                self.assertGreater(len(scenarios), 1)
                cells = [item['teams'][0]['phases'][1][5] for item in scenarios]
                kept = [cell for cell in cells if cell['instructions']['14'] == 34 or expected == 255]
                self.assertEqual({cell['target_player'] for cell in kept}, {expected})

    def test_automatic_setup_replaces_the_real_squads(self):
        variants, details = self.plan(players='automatic', matchups=['underdog'])
        self.assertEqual(details['players'], 'automatic')
        for (_, item), context in zip(variants, details['contexts']):
            for side, team in enumerate(item['teams']):
                level = 'mid' if side == context['side'] else 'world'
                self.assertEqual({p['native_profile']['current_ability'] for p in team['players'][:23]},
                                 {lab.LEVELS[level]['ca']})


class PositionTests(unittest.TestCase):
    def plan(self, positions, scenario=None, **changes):
        data = request(kind='position', positions=positions, **changes)
        return app.tactical_screen_plan(data, app.validate_scenario(scenario or copy.deepcopy(app.DEFAULT)))

    def test_every_allowed_role_in_every_position(self):
        cells = app.DEFAULT['teams'][0]['phases'][0]
        changes, details, estimate = self.plan(['DMC', 'WBL', 'AMC'])
        found = {}
        for change in changes:
            found.setdefault(change['position'], set()).add(change['option'])
        for position in ('DMC', 'WBL', 'AMC'):
            moved = copy.deepcopy(cells)
            moved[5]['position'] = position
            roles = {app.ROLES[r]['label'] for r in app.role_options(moved, 0, position)
                     if (position, r) != (cells[5]['position'], cells[5]['role'])}
            self.assertEqual(found[position], roles)
        self.assertEqual((details['plan']['mode'], estimate['left_out']), ('direct', []))

    def test_every_candidate_is_a_valid_input(self):
        variants, details = prepare(app.DEFAULT, kind='position', positions=['DMC', 'WBR', 'STR'], slots=[5], matchups=['underdog'])
        planned = details['_planned']
        for index, option in enumerate(details['options']):
            for context, where in enumerate(details['contexts']):
                scenario = planned.scenario(plan.cell_label((index,), context))
                self.assertEqual(scenario['teams'][where['side']]['phases'][0][5]['position'], option['position'])
                app.encode_scenario(scenario)

    def test_a_position_that_breaks_a_teammates_role_is_left_out(self):
        scenario = copy.deepcopy(app.DEFAULT)
        cells = scenario['teams'][0]['phases'][0]
        # Three centre-backs, one of them in a role that needs all three.
        app_positions = ['GK', 'DR', 'DCR', 'DCL', 'DL', 'DC', 'MCR', 'MCL', 'AMR', 'AML', 'ST']
        for cell, position in zip(cells, app_positions):
            cell['position'] = position
        cells[2].update(role='WideCentreBack', duty='0')
        for cell in cells:
            if cell['role'] not in app.role_options(cells, 0, cell['position']):
                cell.update(role=app.role_options(cells, 0, cell['position'])[0], duty='0')
            cell['instructions'] = {key: 0 for key in cell['instructions']}
        with self.assertRaisesRegex(ValueError, '队友的角色不可用'):
            self.plan(['DMC'], scenario)
        changes, details, _ = self.plan(['DC', 'DMC'], scenario)
        self.assertEqual({c['position'] for c in changes}, {'DC'})
        self.assertEqual([(row['position'], row['role']) for row in details['left_out']],
                         [('DMC', app.ROLES['WideCentreBack']['label'])])

    def test_refusals(self):
        for positions, changes in ((['DR'], {}), (['GK'], {}), ([], {}), (['DMC'], dict(slots=[0])),
                                   (['AMC'], dict(phases=[0, 1])), (['AMC'], dict(slots=[4, 5]))):
            with self.subTest(positions, **changes), self.assertRaises(ValueError):
                self.plan(positions, **changes)

    def test_forbidden_instructions_are_reset(self):
        scenario = copy.deepcopy(app.DEFAULT)
        for group in app.PIS.values():
            for option in group['options']:
                if group['phase'] != 0 or not option['id']:
                    continue
                trial = copy.deepcopy(scenario)
                trial['teams'][0]['phases'][0][5]['instructions'][str(group['id'])] = option['id']
                try:
                    app.validate_scenario(trial)
                except ValueError:
                    continue
                for change in self.plan(['AMC', 'WBL'], trial)[0]:
                    if change['adjustments']:
                        self.assertEqual(change['cell']['instructions'][str(group['id'])], 0)
                        self.assertIn(group['label'], change['adjustments'])
                        return
        self.fail('no instruction needed a reset')


class SamplingTests(unittest.TestCase):
    def settings(self, contexts, matchups=(), target=.6, confidence=.8, options=1):
        value = dict(options=[{'factor': 0}] * options, direction='improve', interactions='flag', target=target, sd=1.11,
                     confidence=confidence, design_key='k', seed_start=5, seed_step=2654435769, forbidden=[],
                     contexts=[dict(side=0, **({'matchup': matchups[i % len(matchups)]} if matchups else {}))
                               for i in range(contexts)])
        if matchups:
            value['matchups'] = lab.matchup_details(matchups)
        plan.make_plan(value)
        return value

    def play(self, value, effect):
        rng, runs = random.Random(3), []
        while True:
            table = tactical.automatic_table(runs, value)
            if not table['needs']:
                return table, runs
            for label, seed in table['needs']:
                active, context = plan.parse_label(value, label)
                xg = 5 + effect(active, value['contexts'][context]) + rng.gauss(0, 1.1)
                runs.append({'variant': label, 'seed': seed, 'verified': True, 'result': {'score': [0, 0]},
                             'statistics': {'teams': [{'xg': xg}, {'xg': 5}]}})

    def test_many_contexts_can_be_judged(self):
        """The first check needs two matches per context in every cell, or it has no spread to judge by."""
        for contexts in (24, 48, 192):
            value = self.settings(contexts)
            first = plan.retest_sizes(value, 1, 0, screened=False)['first']
            self.assertGreaterEqual(min(first.values()), 2 * contexts)
            table, _ = self.play(value, lambda active, context: 1.5 * len(active))
            self.assertEqual(table['options'][0]['retest']['state'], 'real')

    def test_effects_are_split_by_matchup(self):
        value = self.settings(6, ('underdog', 'even', 'favourite'), target=.3, options=2)
        effect = lambda active, context: 1.0 if active == (0,) and context['matchup'] == 'underdog' else 0
        table, _ = self.play(value, effect)
        split = table['options'][0]['matchups']
        self.assertEqual({row['stage'] for row in split.values()}, {'retest'})
        # Each matchup shows its own effect: 1 for the underdog, 0 for the others, and so a gap of 1 between them.
        # Every bound is four of the split's own standard errors, so it holds whatever matches the plan happens to play.
        self.assertAlmostEqual(split['underdog']['delta'], 1, delta=4 * split['underdog']['error'])
        for name in ('even', 'favourite'):
            self.assertAlmostEqual(split[name]['delta'], 0, delta=4 * split[name]['error'])
            both = (split['underdog']['error'] ** 2 + split[name]['error'] ** 2) ** .5
            self.assertAlmostEqual(split['underdog']['delta'] - split[name]['delta'], 1, delta=4 * both)
        # The errors are small enough for the split to mean something.
        self.assertLess(max(row['error'] for row in split.values()), .5)
        # The spread is measured within each of two contexts, for the option and the original tactic.
        for row in split.values():
            self.assertGreaterEqual(row['df'], row['matches'] - 2)

    def test_screened_out_options_show_the_screen_split(self):
        value = self.settings(3, ('underdog', 'even', 'favourite'), target=.5)
        value['options'] = [{'factor': i // 2} for i in range(30)]
        plan.make_plan(value)
        self.assertEqual(value['plan']['mode'], 'pooled')
        table, _ = self.play(value, lambda active, context: .9 * (0 in active))
        out = [row for row in table['options'] if 'retest' not in row]
        self.assertTrue(out)
        self.assertTrue(all(row['matchups']['even']['stage'] == 'screen' for row in out))
        self.assertTrue(all(row['matchups']['even']['df'] > 0 for row in out))

    def test_older_settings_have_no_split(self):
        value = self.settings(6)
        table, _ = self.play(value, lambda active, context: 0)
        self.assertNotIn('matchups', table['options'][0])


if __name__ == '__main__':
    unittest.main()
