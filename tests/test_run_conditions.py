"""Team quality, tactic familiarity and venues of the whole-match run."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server_inputs import app, scenario
import desktop_lab_conditions as lab
import fm27_tactic_pool as pools

EXECUTION = [{'understanding': 100, 'buy_in': 70, 'opposition': 70}, {'understanding': 30, 'buy_in': 60, 'opposition': 50}]


class RunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (patch.object(app, 'RUNS', Path(folder.name)), patch.object(app, 'JOBS', {}),
                        patch.object(app, 'execution_available', lambda: True),
                        patch.object(app.POOL, 'submit', self.submitted),
                        patch.dict(app.ENGINE_COMPATIBILITY, can_simulate=True)):
            patcher.start()
            self.addCleanup(patcher.stop)
        required = patch.object(app.desktop_engine, 'require_available')
        required.start()
        self.addCleanup(required.stop)

    def submitted(self, function, job, variants, seeds):
        self.variants = dict(variants)

    def run_job(self, value=None, **data):
        app.JOBS.clear()
        api = app.TacticsApi('/api/run')
        api.send = lambda value, status=200, kind=None: (value, status, kind)
        reply, status, _ = api.post({'scenario': value or scenario(), 'workers': 1, 'seed_mode': 'fixed',
                                  'first_seed': 3, 'count': 2, **copy.deepcopy(data)})
        if status != 202:
            raise ValueError(reply['error'])
        return app.JOBS[reply['id']]

    @staticmethod
    def inputs(job):
        return {path.name: path.read_bytes() for path in job['_dir'].glob('*.bin')}

    def ca(self, team):
        return {player['native_profile']['current_ability'] for player in team['players'][:team['roster_size']]}

    def pooled(self):
        value = scenario()
        entries = [pools.entry_from_team(value['teams'][1], f'Pool {n}') for n in range(2)]
        for entry, mentality in zip(entries, (2, 6)):
            entry['tactic']['mentality'] = mentality
        value['away_tactic_pool'] = pools.normalize({'enabled': True, 'entries': entries})
        return value

    def test_unchanged_inputs_are_the_edited_teams_byte_for_byte(self):
        reference = scenario('Other', 2)
        job = self.run_job(reference=reference)
        self.assertEqual(self.inputs(job), {'A.bin': app.encode_scenario(reference), 'B.bin': app.encode_scenario(scenario())})
        self.assertEqual(job['total'], 4)
        self.assertFalse({'run_conditions', 'schedule'} & set(job))
        explicit = self.run_job(reference=reference, matchup=None, home_away=False)
        self.assertEqual(self.inputs(explicit), self.inputs(job))
        self.assertEqual(explicit['comparison_context'], job['comparison_context'])

    def three_at_the_back(self):
        """A mix whose tactics use positions the sample opponents cannot play."""
        value = self.pooled()
        shapes = (['GK', 'DCR', 'DC', 'DCL', 'MR', 'MCR', 'MCL', 'ML', 'AMR', 'AML', 'ST'],
                  ['GK', 'DR', 'DCR', 'DC', 'DCL', 'DL', 'MCR', 'MC', 'MCL', 'STR', 'STL'])
        for entry, shape in zip(value['away_tactic_pool']['entries'], shapes):
            for cells in entry['tactic']['phases']:
                for cell, position in zip(cells, shape):
                    cell['position'] = position
        value['rules'] = 'lab'
        return value

    def test_mixed_opponents_are_automatic_and_the_tested_team_is_not_touched(self):
        edited = self.three_at_the_back()
        own = edited['teams'][0]
        own['roster_size'] = 21
        for matchup, opponent_ca in ((None, 138), ('underdog', 169)):
            for home_away in (False, True):
                with self.subTest(matchup=matchup, home_away=home_away):
                    job = self.run_job(edited, reference=scenario('Other', 2, rules='lab'), home_away=home_away,
                                       **({'matchup': matchup} if matchup else {}))
                    self.assertEqual(job['run_conditions'].get('opponent_ca'), None if matchup else 138)
                    self.assertEqual(len(job['_pool_variants']), 4 if home_away else 2)
                    for label, items in job['_pool_variants'].items():
                        side = int(label.endswith('_0_A'))
                        for index, item in enumerate(items):
                            data = (job['_dir'] / f'{label}_pool{index}.bin').read_bytes()
                            self.assertEqual(data, app.encode_scenario(item))
                            tested, opponent = item['teams'][side], item['teams'][1 - side]
                            size = opponent['roster_size']
                            self.assertEqual(size, 21 if label[0] == 'B' or matchup else 23)
                            self.assertEqual(self.ca(opponent), {opponent_ca})
                            self.assertEqual(len({str(p['attributes'][15:]) for p in opponent['players'][:size]}), 1)
                            for cells in opponent['phases']:
                                for cell, player in zip(cells, opponent['lineup']):
                                    values = opponent['players'][player]['attributes']
                                    self.assertEqual(values[pools.POSITION_ATTRIBUTE_INDEX[cell['position']]], 20)
                                    self.assertEqual(values[0], 20 if cell['position'] == 'GK' else 1)
                            keepers = [n for n, p in enumerate(opponent['players'][:size]) if p['attributes'][0] == 20]
                            self.assertEqual(len(keepers), 2)
                            if matchup:
                                self.assertEqual(self.ca(tested), {138})
                            elif label[0] == 'B' and not home_away:
                                self.assertEqual(tested, app.validate_scenario(edited)['teams'][0])
                            elif label[0] == 'B':
                                self.assertEqual([p['attributes'] for p in tested['players'][:21]],
                                                 [p['attributes'] for p in own['players'][:21]])

    def test_each_matchup_sets_both_tactics_alike(self):
        for name, opponent in lab.MATCHUPS.items():
            job = self.run_job(reference=scenario('Other', 2), matchup=name)
            self.assertEqual(set(self.variants), {'A', 'B'})
            for item in self.variants.values():
                self.assertEqual(self.ca(item['teams'][0]), {lab.LEVELS['mid']['ca']})
                self.assertEqual(self.ca(item['teams'][1]), {lab.LEVELS[opponent]['ca']})
            a, b = self.variants['A'], self.variants['B']
            self.assertEqual(a['teams'][0]['players'], b['teams'][0]['players'])
            self.assertEqual(a['teams'][1], b['teams'][1])
            self.assertEqual(a['teams'][0]['mentality'], 2)
            self.assertEqual(job['run_conditions']['matchup']['id'], name)

    def test_team_quality_leaves_match_settings_alone(self):
        self.run_job(scenario(experimental_execution=EXECUTION), matchup='even')
        self.assertEqual(self.variants['B']['experimental_execution'], EXECUTION)
        self.run_job(matchup='even')
        self.assertNotIn('experimental_execution', self.variants['B'])

    def test_both_venues_swap_teams_and_familiarity(self):
        job = self.run_job(scenario(experimental_execution=EXECUTION), reference=scenario('Other', 2),
                           matchup='underdog', home_away=True)
        self.assertEqual(set(self.variants), {'A_0_H', 'A_0_A', 'B_0_H', 'B_0_A'})
        self.assertEqual(job['total'], 8)
        home, away = self.variants['B_0_H'], self.variants['B_0_A']
        self.assertEqual([self.ca(t) for t in home['teams']], [{138}, {169}])
        self.assertEqual([self.ca(t) for t in away['teams']], [{169}, {138}])
        self.assertEqual(home['experimental_execution'], EXECUTION)
        self.assertEqual(away['experimental_execution'], EXECUTION[::-1])
        self.assertEqual(home['teams'][0]['phases'], away['teams'][1]['phases'])
        self.assertEqual(set(job['tactic_snapshots']), {'A', 'B'})

    def test_venues_keep_edited_players(self):
        self.run_job(home_away=True)
        edited, home, away = scenario(), self.variants['B_0_H'], self.variants['B_0_A']
        for side in (0, 1):
            size = home['teams'][side].get('roster_size', len(home['teams'][side]['players']))
            self.assertLessEqual(size, app.VENUE_SQUAD)
            attributes = [p['attributes'] for p in edited['teams'][side]['players']]
            for player in home['teams'][side]['players'][:size]:
                self.assertIn(player['attributes'], attributes)
            self.assertEqual([p['attributes'] for p in home['teams'][side]['players'][:size]],
                             [p['attributes'] for p in away['teams'][1 - side]['players'][:size]])

    @staticmethod
    def engine_players(team, side):
        """Every input the engine has for each player: what is written, over the sample player in that place."""
        rows = []
        for index, player in enumerate(team['players'][:team.get('roster_size', len(team['players']))]):
            sample = app.SNAPSHOT['teams'][side]['players'][index]
            assert player['native_id'] == sample['id']
            rows.append((player['attributes'], {**app.profiles.SAMPLES[sample['id']], **player['native_profile']}))
        return rows

    def check_venues(self, value, **data):
        job = self.run_job(value, home_away=True, **data)
        for group in ('A', 'B') if 'reference' in data else ('B',):
            home, away = self.variants[f'{group}_0_H'], self.variants[f'{group}_0_A']
            for side in (0, 1):
                rows = self.engine_players(home['teams'][side], side)
                self.assertEqual(rows, self.engine_players(away['teams'][1 - side], 1 - side))
                for _, profile in rows:
                    self.assertEqual(set(profile), set(app.profiles.FIELDS))
        return job

    def test_sample_players_are_the_same_at_both_venues(self):
        self.check_venues(scenario(), reference=scenario('Other', 2))
        tested = self.variants['B_0_A']['teams'][1]['players']
        self.assertEqual([p['native_profile']['current_ability'] for p in tested[:4]], [170, 144, 155, 174])
        # Home inputs leave the sample's own values to the engine, as before.
        self.assertEqual(set(self.variants['B_0_H']['teams'][0]['players'][0]['native_profile']),
                         set(app.profiles.CONTROLLED_START))

    def test_loaded_players_are_the_same_at_both_venues(self):
        """Players from a save carry their own profile, but no weight and sometimes no age or traits."""
        value = scenario()
        for side, team in enumerate(value['teams']):
            for index, player in enumerate(team['players']):
                player['source_uid'] = 1000 * (side + 1) + index
                player['native_profile'].update(current_ability=100 + index, height_cm=170 + index, home_reputation=3000 + index,
                                                current_reputation=3100 + index, world_reputation=2000 + index, professionalism=1 + index % 20)
                if index % 2:
                    player['native_profile'].update(age=20 + index % 9, traits_low=1 << index, traits_high=index)
        value = app.validate_scenario(value)
        self.check_venues(value)
        away = self.variants['B_0_A']['teams'][1]['players']
        self.assertEqual([p['native_profile']['current_ability'] for p in away[:3]], [100, 101, 102])
        self.assertEqual(away[1]['native_profile']['traits_low'], 2)

    def test_starter_outside_the_shortened_squad_keeps_its_values(self):
        value = scenario()
        value['teams'][1]['lineup'][4] = 25
        value = app.validate_scenario(value)
        rows = self.engine_players(value['teams'][1], 1)
        self.check_venues(value)
        away = self.variants['B_0_H']['teams'][1]
        place = away['lineup'][4]
        self.assertLess(place, app.VENUE_SQUAD)
        shortened = self.engine_players(away, 1)
        self.assertEqual(shortened[place], rows[25])
        self.assertEqual([row for index, row in enumerate(shortened) if index != place],
                         [row for index, row in enumerate(rows[:app.VENUE_SQUAD]) if index != place])
        # The substitute who gave up the place keeps its own values too.
        lab.limit_squad(value['teams'], 1, app.VENUE_SQUAD)
        value['teams'][1].pop('roster_size')
        self.assertEqual(self.engine_players(value['teams'][1], 1)[25], rows[place])

    def test_moving_a_team_back_and_forth_keeps_its_players(self):
        team = scenario()['teams'][0]
        back = app.transplant_team(app.transplant_team(team, 1), 0)
        self.assertEqual(self.engine_players(back, 0), self.engine_players(team, 0))
        self.assertEqual(app.transplant_team(team, 0)['players'], team['players'])

    def test_pool_tactics_follow_the_opponent(self):
        job = self.run_job(self.pooled(), matchup='favourite', home_away=True)
        for label, opponent in (('B_0_H', 1), ('B_0_A', 0)):
            self.assertEqual([item['teams'][opponent]['mentality'] for item in job['_pool_variants'][label]], [2, 6])
            for item in job['_pool_variants'][label]:
                self.assertEqual(self.ca(item['teams'][opponent]), {119})

    def test_mixed_opponents_with_saved_player_states(self):
        """The tested team keeps its saved condition; the opponents all start alike."""
        value = self.three_at_the_back()
        states = {}
        for side, team in enumerate(value['teams']):
            for index, player in enumerate(team['players'][:team.get('roster_size', len(team['players']))]):
                player['source_uid'] = 1000 * (side + 1) + index
                states[str(player['source_uid'])] = {'condition': 7000 + index, 'morale': 8}
        value['save_player_state'] = states
        self.run_job(value)
        for item in app.JOBS[next(iter(app.JOBS))]['_pool_variants']['B']:
            got = item['save_player_state']
            self.assertEqual({(got[uid]['condition'], got[uid]['morale']) for uid in got if uid[0] == '2'}, {(10000, 20)})
            self.assertEqual({got[uid]['condition'] for uid in got if uid[0] == '1'},
                             {state['condition'] for uid, state in states.items() if uid[0] == '1'})

    def test_uniform_setting_of_earlier_versions_is_ignored(self):
        got = []
        for uniform in (None, {'enabled': True, 'attribute_value': 15}):
            value = self.pooled()
            if uniform:
                value['away_tactic_pool']['uniform'] = uniform
            job = self.run_job(value)
            self.assertNotIn('uniform', job['tactic_pool'])
            got.append(self.inputs(job))
        self.assertEqual(got[0], got[1])

    def other_reference(self):
        """A saved reference that differs from the current setup in everything."""
        value = scenario('Other', 2, experimental_execution=EXECUTION[::-1])
        own, opponent = value['teams']
        own['name'], opponent['name'] = 'Old name', 'Old opponent'
        own['roster_size'], opponent['roster_size'] = 21, 18
        own['lineup'] = [11, 2, 1, 3, 4, 5, 6, 7, 8, 9, 20]
        own['captains'] = [20, 1]
        own['takers']['penalties'] = [20, 2]
        own['opposition']['players'][3]['press'] = 2
        opponent['lineup'][3], opponent['lineup'][12 - 2] = 10, 3
        opponent['mentality'] = 6
        for team in value['teams']:
            for player in team['players']:
                player['attributes'][15:] = [40] * 54
        return app.validate_scenario(value)

    def test_team_quality_leaves_only_the_tactic_different(self):
        """A takes B's teams, opponent and settings, and keeps its own tactic."""
        fields = ('tactic_name', 'mentality', 'instructions', 'native_extra_team_bits', 'phases',
                  'setpieces', 'takers', 'captains', 'opposition')
        for pooled in (False, True):
            for home_away in (False, True):
                with self.subTest(pooled=pooled, home_away=home_away):
                    current = self.pooled() if pooled else scenario()
                    current['experimental_execution'] = EXECUTION
                    job = self.run_job(current, reference=self.other_reference(), matchup='underdog', home_away=home_away)
                    variants = job.get('_pool_variants') or {label: [item] for label, item in self.variants.items()}
                    for label in [label for label in variants if label[0] == 'A']:
                        side = int(label.endswith('_0_A'))
                        for a, b in zip(variants[label], variants['B' + label[1:]]):
                            self.assertEqual(a['teams'][side]['mentality'], 2)
                            self.assertNotEqual(app.encode_scenario(a), app.encode_scenario(b))
                            a = copy.deepcopy(a)
                            for field in fields:
                                a['teams'][side][field] = b['teams'][side][field]
                            self.assertEqual(app.encode_scenario(a), app.encode_scenario(b))
                            self.assertEqual(a, b)

    def test_team_quality_keeps_the_reference_duties_by_place(self):
        """Takers, captains and opposition instructions follow the shirt, not the player number."""
        self.run_job(reference=self.other_reference(), matchup='even')
        a = self.variants['A']['teams'][0]
        self.assertEqual(a['lineup'], list(range(11)))
        self.assertEqual(a['captains'], [10, 2])
        self.assertEqual(a['takers']['penalties'], [10, 1])
        self.assertEqual([index for index, row in enumerate(a['opposition']['players']) if row['press'] == 2], [10])

    def test_unchanged_quality_keeps_each_saved_setup(self):
        reference = self.other_reference()
        job = self.run_job(reference=reference)
        self.assertEqual(self.inputs(job)['A.bin'], app.encode_scenario(reference))

    def test_pool_shares_are_exact_and_shared_by_both_tactics_and_venues(self):
        value = self.pooled()
        for entry, percent in zip(value['away_tactic_pool']['entries'], (70, 30)):
            entry['weight'] = percent
        job = self.run_job(value, reference=scenario('Other', 2), home_away=True, count=10)
        self.assertEqual(set(self.variants), {'A_0_H', 'A_0_A', 'B_0_H', 'B_0_A'})
        self.assertEqual(sorted(job['_pool_draws'].values()), [0] * 7 + [1] * 3)
        self.assertEqual(job['tactic_pool']['matches'], {'planned': [28, 12], 'played': [0, 0]})
        saved = json.loads((job['_dir'] / 'provenance.json').read_text(encoding='utf8'))
        self.assertEqual(saved['pool']['draws'], job['_pool_draws'])
        again = self.run_job(value, count=10)
        self.assertEqual(again['_pool_draws'], job['_pool_draws'])

    def test_resume_keeps_the_saved_assignment(self):
        value = self.pooled()
        job = self.run_job(value, count=6)
        draws, expanded = dict(job['_pool_draws']), job['_pool_variants']
        saved = json.loads((job['_dir'] / 'provenance.json').read_text(encoding='utf8'))
        seed = str(job['_dir'] and list(draws)[0])
        for changed in (False, True):
            if changed:  # an assignment saved by an earlier version is continued as it was
                saved['pool']['draws'][seed] = draws[seed] = 1 - draws[seed]
                (job['_dir'] / 'provenance.json').write_text(json.dumps(saved), encoding='utf8')
            job.pop('_pool_draws', None), job.pop('_pool_variants', None)
            job['status'] = 'cancelled'
            with patch.object(app.POOL, 'submit'):
                app.resume_job(job, 1)
            self.assertEqual(job['_pool_draws'], draws)
            self.assertEqual(job['_pool_variants'], expanded)

    def test_results_count_the_tested_team(self):
        job = self.run_job(reference=scenario('Other', 2), home_away=True, event_details=False)
        teams = [{'xg': 1, 'possession': .5, 'shots': 9, 'completed_passes': 5, 'passes': 10}] * 2
        scores = {'A_0_H': [0, 0], 'A_0_A': [0, 0], 'B_0_H': [2, 0], 'B_0_A': [0, 3]}
        job['runs'] = [{'variant': label, 'seed': seed, 'result': {'score': score}, 'statistics': {'teams': teams}}
                       for seed in (3, 4) for label, score in scores.items()]
        app.update_metrics(job, list(self.variants.items()))
        self.assertEqual((job['metrics']['B']['wins'], job['metrics']['B']['goals_for']), (4, 2.5))
        self.assertEqual(job['paired'], {'n': 4, 'goal_difference_delta': 2.5})

    QUALITIES = ['underdog', 'even', 'favourite']

    def test_one_quality_in_a_list_is_the_old_single_choice(self):
        for home_away in (False, True):
            for value in (None, self.pooled()):
                old = self.run_job(value, reference=scenario('Other', 2), matchup='even', home_away=home_away)
                new = self.run_job(value, reference=scenario('Other', 2), matchups=['even'], home_away=home_away)
                self.assertEqual(self.inputs(new), self.inputs(old))
                for key in ('run_conditions', 'schedule', 'total', 'comparison_context', 'variant_names'):
                    self.assertEqual(new.get(key), old.get(key))
                self.assertNotIn('matchups', new['run_conditions'])
        empty = self.run_job(matchups=[])
        self.assertEqual(self.inputs(empty), {'B.bin': app.encode_scenario(scenario())})
        self.assertNotIn('run_conditions', empty)

    def test_several_qualities_play_the_single_quality_inputs_on_the_same_seeds(self):
        for pooled in (False, True):
            for compare in (False, True):
                for home_away in (False, True):
                    with self.subTest(pooled=pooled, compare=compare, home_away=home_away):
                        value = self.pooled() if pooled else scenario()
                        data = {'home_away': home_away, **({'reference': self.other_reference()} if compare else {})}
                        job = self.run_job(value, matchups=self.QUALITIES[::-1], **data)
                        self.assertEqual([row['id'] for row in job['run_conditions']['matchups']], self.QUALITIES)
                        self.assertEqual(job['total'], 2 * 3 * (1 + compare) * (1 + home_away))
                        got, labels, draws = self.inputs(job), set(self.variants), job.get('_pool_draws')
                        self.assertEqual(set(job['schedule']), labels)
                        for index, name in enumerate(self.QUALITIES):
                            single = self.run_job(value, matchup=name, **data)
                            self.assertEqual(single.get('_pool_draws'), draws)
                            for file, content in self.inputs(single).items():
                                label, _, entry = file[:-4].partition('_pool')
                                venue = label[-1] if home_away else 'H'
                                many = f'{label[0]}_{index}_{venue}'
                                self.assertEqual(job['schedule'][many]['matchup'], name)
                                self.assertEqual(got[many + (f'_pool{entry}' if entry else '') + '.bin'], content)

    def played(self, job, scores):
        teams = [{'xg': 1, 'possession': .5, 'shots': 9, 'completed_passes': 5, 'passes': 10}] * 2
        return [{'variant': label, 'seed': seed, 'result': {'score': score}, 'statistics': {'teams': teams}}
                for (label, seed), score in scores.items()]

    def test_combined_metrics_weight_the_qualities_equally(self):
        job = self.run_job(reference=scenario('Other', 2), matchups=['underdog', 'favourite'], event_details=False)
        scores = {(f'A_{q}_H', seed): [0, 0] for q in (0, 1) for seed in (3, 4)}
        scores |= {('B_0_H', 3): [0, 1], ('B_1_H', 3): [3, 0], ('B_1_H', 4): [3, 0]}
        job['runs'] = self.played(job, scores)
        app.update_metrics(job, list(self.variants.items()))
        b = job['metrics']['B']
        self.assertEqual((b['n'], b['wins'], b['losses'], b['win_rate'], b['goals_for'], b['points']), (3, 2, 1, .5, 1.5, 1.5))
        self.assertEqual(b['win_interval'], app.win_interval(.5, 4 / 1.5))
        self.assertEqual(job['paired'], {'n': 3, 'goal_difference_delta': 1})
        job['runs'] = self.played(job, {**scores, ('B_0_H', 4): [0, 1]})
        app.update_metrics(job, list(self.variants.items()))
        self.assertEqual(job['metrics']['B'], {**app.metrics([{'result': {'score': s}} for s in ([0, 1], [0, 1], [3, 0], [3, 0])]),
                                               **{k: job['metrics']['B'][k] for k in ('xg', 'xga', 'possession', 'shots', 'pass_completion')}})

    def test_several_qualities_resume_and_retry_with_the_saved_inputs(self):
        for value in (scenario(), self.pooled()):
            job = self.run_job(value, reference=scenario('Other', 2), matchups=self.QUALITIES, home_away=True)
            expanded, started = job.pop('_pool_variants', None), self.variants
            draws = job.pop('_pool_draws', None)
            job.update(status='error', failures=[{'variant': 'B_2_A', 'seed': 4, 'failed': True}])
            with patch.object(app.POOL, 'submit') as submit:
                app.resume_job(job, 1)
            function, same, scenarios, seeds, planned = submit.call_args.args
            self.assertEqual((dict(scenarios), job.get('_pool_variants'), job.get('_pool_draws')), (started, expanded, draws))
            self.assertEqual((job['status'], job['failures'], len(job['failure_history'])), ('queued', [], 1))
            self.assertEqual(len(scenarios), 12)

    def test_several_qualities_play_to_the_end_after_a_cancel(self):
        """The real run loop with a stand-in engine: cancelled part way, then resumed; every match once."""
        job = self.run_job(self.pooled(), reference=scenario('Other', 2), matchups=self.QUALITIES, event_details=False)
        variants, pooled, draws, seen = self.variants, job['_pool_variants'], job['_pool_draws'], []
        self.assertEqual(job['workers'], 1)
        test = self

        class Runner:
            counted_sessions = True
            def __init__(self, *args, **kwargs):
                self.stop = app.threading.Event()
            def cancel(self):
                self.stop.set()
            def run(self, tasks, result, progress):
                for task in tasks:
                    if len(seen) == 5:
                        seen.append(None)
                        return self.stop.set()
                    seen.append((task['variant'], task['seed']))
                    test.assertEqual(task['scenario'], pooled[task['variant']][draws[str(task['seed'])]])
                    test.assertEqual(task['config'].read_bytes(), app.encode_scenario(task['scenario']))
                    task['path'].write_text('log')
                    result({**test.played(job, {(task['variant'], task['seed']): [1, 0]})[0], 'log': task['path'].name})

        with patch.object(app, 'DesktopWarmRunner', Runner):
            app.execute(job, list(variants.items()), [3, 4])
            self.assertEqual((job['status'], job['completed'], job['total']), ('cancelled', 5, 12))
            with patch.object(app.POOL, 'submit') as submit:
                app.resume_job(job, 1)
            app.execute(job, submit.call_args.args[2], submit.call_args.args[3])
        self.assertEqual((job['status'], job['completed']), ('complete', 12))
        matches = [row for row in seen if row]
        self.assertEqual((len(matches), len(set(matches))), (12, 12))
        self.assertEqual({(r['variant'], r['seed']) for r in job['runs']}, set(matches))
        self.assertEqual(job['metrics']['B']['n'], 6)
        self.assertEqual(sum(job['tactic_pool']['matches']['played']), 12)
        # The saved record holds what the page and the export need.
        api = app.TacticsApi(f"/api/jobs/{job['id']}/export")
        api.send = lambda value, status=200, kind=None: (status, value)
        status, package = api.get()
        self.assertEqual((status, len(package['scenarios']), len(package['summary']['runs'])), (200, 6, 12))
        self.assertEqual(package['summary']['run_conditions'], job['run_conditions'])

    def test_history_only_matches_the_same_conditions(self):
        settings = {self.run_job(**data)['comparison_context']['settings'] for data in
                    ({}, {'matchup': 'even'}, {'matchup': 'underdog'}, {'home_away': True},
                     {'matchups': ['underdog', 'even']}, {'matchups': self.QUALITIES})}
        self.assertEqual(len(settings), 6)

    def test_invalid_options(self):
        for data in ({'matchup': 'giants'}, {'matchup': ['even']}, {'matchups': 'even'}, {'matchups': ['even', 'even']},
                     {'matchups': ['even', 'giants']}, {'matchups': [['even']]}, {'home_away': 'yes'}):
            with self.assertRaises(ValueError):
                self.run_job(**data)


if __name__ == '__main__':
    unittest.main()
