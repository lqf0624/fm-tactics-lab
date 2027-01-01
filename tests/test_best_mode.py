"""Find best tactic, app side: options, validity, sizing, the match loop, resume and export input."""
import copy
import json
import pathlib
import random
import unittest
import unittest.mock

from server_inputs import app
import desktop_best_mode as mode
import desktop_role_duty as role_duty
import desktop_tactical_analysis as tactical

best = mode.best
SCENARIO = app.validate_scenario(copy.deepcopy(app.DEFAULT))


def request(**changes):
    data = dict(plan='best', scenario=SCENARIO, side=0, home_away=True, opponents='current',
                kinds=['role', 'team'], phases=[0, 1], slots=[7, 8, 9, 10], budget=2500, experimental=True)
    data.update(changes)
    return data


def planned(**changes):
    _, details, estimate = app.tactical_screen_plan(request(**changes), copy.deepcopy(SCENARIO))
    return details, estimate


def started(**changes):
    """Settings and scenarios as a started experiment has them."""
    data = request(**{'seed_mode': 'fixed', 'first_seed': 7, **changes})
    _, details, *_ = app.prepare_tactical_screen(data, copy.deepcopy(data['scenario']))
    return details, details.pop('_planned')


def match(settings, label, seed, value):
    _, context = best.parse_label(settings, label)
    teams = [{'xg': 5 + value}, {'xg': 5}]
    return {'variant': label, 'seed': seed, 'verified': True,
            'statistics': {'teams': teams if settings['contexts'][context]['side'] == 0 else teams[::-1]}}


def made_up_tactics(count=15):
    """Legal tactics made from the sample by random changes of role, position and instruction."""
    found = {}
    for number in range(count):
        rng, scenario = random.Random(100 + number), copy.deepcopy(SCENARIO)
        for _ in range(4):
            options = mode.options(app, scenario, 0, mode.KINDS, [0, 1], list(range(1, 11)),
                                   {5: ['DMC', 'MC'], 6: ['DMC', 'MC', 'AMC'], 8: ['AMC', 'MC'], 9: ['ST', 'AMC']})
            settings = {'side': 0, 'options': options, 'tactic': mode.own_tactic(app, scenario['teams'][0])}
            valid = mode.rules(app, settings)
            for index in rng.sample(range(len(options)), 12):
                changed = copy.deepcopy(scenario)
                if valid((index,)):
                    mode.build(app, settings, changed['teams'][0], (index,))
                    scenario = app.validate_scenario(changed)
                    break
        for cells in scenario['teams'][0]['phases']:
            for slot in rng.sample(range(1, 11), 4):
                changed = copy.deepcopy(cells[slot])
                policy = app.cell_policy(0, cells is scenario['teams'][0]['phases'][1], slot, changed)
                free = [(group['id'], option['id']) for group in app.PIS.values() for option in group['options']
                        if group['phase'] == (cells is scenario['teams'][0]['phases'][1]) and group['id'] != 14
                        and option['id'] and policy[option['id']] == '0']
                if free:
                    group, value = rng.choice(free)
                    cells[slot]['instructions'][str(group)] = value
        team = app.validate_scenario(scenario)['teams'][0]
        found[f'made up {number}'] = {key: team[key] for key in ('mentality', 'instructions', 'phases')}
    return found


def whole_valid(settings, chosen):
    """The rules applied to the whole built tactic at once, remembering nothing: what rules() must agree with."""
    own, side, listed = settings['tactic'], settings['side'], settings['options']
    team = {'phases': copy.deepcopy(own['phases']), 'instructions': dict(own['instructions'])}
    changed = mode.build(app, settings, team, chosen)
    if app.team_conflicts(team['instructions']):
        return False
    for phase, cells in enumerate(team['phases']):
        if not any(place[0] == phase for place in changed):
            continue
        if len({cell['position'] for cell in cells}) != len(cells):
            return False
        for slot, cell in enumerate(cells):
            touched = (phase, slot) in changed
            if (touched or not own['covered'][phase][slot]) and cell['role'] not in app.role_options(cells, phase, cell['position']):
                return False
            if touched:
                policy = app.cell_policy(side, phase, slot, cell)
                if any(value and policy[value] != '0' for value in cell['instructions'].values()):
                    return False
    return True


class OptionTests(unittest.TestCase):
    def test_kinds_phases_players_and_positions_choose_the_options(self):
        details, estimate = planned(kinds=['team'], slots=[], phases=[0])
        self.assertEqual({option['kind'] for option in details['options']}, {'team'})
        self.assertEqual({option['phase'] for option in details['options']}, {0, None})  # None: the mentality
        details, estimate = planned(kinds=['role', 'position', 'player'], slots=[8, 9], phases=[1],
                                    positions={'8': ['AMC', 'MC'], '9': []})
        self.assertEqual({option['slot'] for option in details['options']}, {8, 9})
        self.assertEqual({option['phase'] for option in details['options']}, {1})
        moves = {(option['slot'], option['position']) for option in details['options']
                 if option['kind'] == 'cell' and option['position'] != option['baseline_position']}
        self.assertEqual({slot for slot, _ in moves}, {8})
        self.assertLessEqual({position for _, position in moves}, {'AMC', 'MC'})
        self.assertEqual(estimate['counts']['cell'] + estimate['counts']['player'], estimate['candidates'])
        # One setting per player and phase for position with role; nothing repeats the user's own choice.
        cells = [option for option in details['options'] if option['kind'] == 'cell']
        self.assertEqual(len({option['factor'] for option in cells}), 2)
        team = SCENARIO['teams'][0]
        for option in cells:
            own = team['phases'][1][option['slot']]
            self.assertNotEqual((option['position'], option['role']), (own['position'], own['role']))
        self.assertFalse(any(option['value'] in mode.MARKING for option in details['options']))

    def test_kinds_other_than_roles_are_experimental_and_need_depth(self):
        # Roles alone do not need the tick. The release offers no depth below 2,500.
        self.assertEqual(best.BUDGETS, (2500, 5000, 10000))
        self.assertEqual(best.BUDGET_DEFAULT, 5000)
        with self.assertRaisesRegex(ValueError, '请选择'):
            planned(kinds=['role'], experimental=False, budget=1000)
        _, estimate = planned(kinds=['role'], experimental=False, budget=2500)
        self.assertNotIn('problem', estimate)
        self.assertTrue(estimate['depths'][0]['available'])
        for kinds in (['role', 'team'], ['player'], ['position'], ['team']):
            extra = dict(positions={'8': ['MCR']}) if 'position' in kinds else {}
            for tick in (False, None, 1):
                with self.assertRaisesRegex(ValueError, '实验性'):
                    planned(kinds=kinds, experimental=tick, **extra)
            self.assertEqual([row['available'] for row in estimate['depths']], [budget >= 2500 for budget in best.BUDGETS])
            self.assertNotIn('problem', planned(kinds=kinds, budget=2500, **extra)[1])

    def test_mentality_is_a_team_option_and_reaches_the_built_tactic(self):
        own = SCENARIO['teams'][0]['mentality']
        details, estimate = planned(kinds=['team'], slots=[], phases=[1])
        offered = [(index, option) for index, option in enumerate(details['options']) if option['group_id'] == mode.MENTALITY]
        # Six other mentalities whichever phase is searched, as alternatives of one setting, counted with the team instructions.
        self.assertEqual(sorted(option['value'] for _, option in offered), [value for value in range(1, 8) if value != own])
        self.assertEqual(len({option['factor'] for _, option in offered}), 1)
        self.assertEqual({(option['kind'], option['phase'], option['slot'], option['group']) for _, option in offered}, {('team', None, None, '比赛心态')})
        names = {item['id']: item['label'] for item in app.CATALOG['mentalities']}
        self.assertEqual(len(set(names.values())), 7)
        for _, option in offered:
            self.assertEqual((option['option'], option['baseline_option']), (names[option['value']], names[own]))
        self.assertEqual(estimate['counts']['team'], estimate['candidates'])
        self.assertEqual(details['own']['mentality'], own)
        self.assertFalse([pair for pair in details['forbidden'] if {index for index, _ in offered} & set(pair)])
        valid = mode.rules(app, details)
        for index, option in offered:
            self.assertTrue(valid((index,)))
            # Read back from the tactic that is built for play and for export, after the app's full validation.
            found = app.validate_scenario(mode.found_scenario(app, details, SCENARIO, (index,)))
            self.assertEqual(found['teams'][0]['mentality'], option['value'])
            self.assertEqual(found['teams'][0]['instructions'], SCENARIO['teams'][0]['instructions'])
            self.assertEqual(found['teams'][1]['mentality'], SCENARIO['teams'][1]['mentality'])
        self.assertEqual(SCENARIO['teams'][0]['mentality'], own)
        self.assertFalse([option for option in planned(kinds=['role'], slots=[8])[0]['options'] if option['group_id'] == mode.MENTALITY])

    def test_places_are_chosen_and_checked_per_phase(self):
        def moves(details):
            return {(o['phase'], o['slot'], o['position']) for o in details['options']
                    if o['kind'] == 'cell' and o['position'] != o['baseline_position']}
        # Player 8 stands elsewhere out of possession.
        scenario = copy.deepcopy(SCENARIO)
        cells = scenario['teams'][0]['phases']
        own, place = (phase[8]['position'] for phase in cells)
        self.assertNotEqual(own, place)
        mates = [phase[5]['position'] for phase in cells]
        used = {cell['position'] for phase in cells for cell in phase}
        spare = next(position for position in app.POSITIONS if position not in used)
        def plan(positions, **changes):
            data = request(kinds=['position'], slots=[8, 9], positions=positions, scenario=scenario, **changes)
            return mode.plan(app, data, scenario, 0, 2)
        # Each phase has its own current place, free in the other one.
        details, estimate = plan({'0': {'8': [place]}, '1': {'8': [own, spare]}})
        self.assertEqual(moves(details), {(0, 8, place), (1, 8, own), (1, 8, spare)})
        self.assertEqual(estimate['counts']['cell'], len(details['options']))
        self.assertLess(plan({'0': {'8': [place]}, '1': {}})[1]['candidates'], estimate['candidates'])
        # Places in either phase are enough.
        self.assertEqual({move[0] for move in moves(plan({'0': {}, '1': {'8': [spare]}})[0])}, {1})
        # A bad place in one phase only is refused, and the message names the phase.
        for phase, bad in ((0, own), (1, place), (0, mates[0]), (1, mates[1])):
            positions = {'0': {'8': [spare]}, '1': {'8': [spare]}}
            positions[str(phase)]['8'].append(bad)
            with self.assertRaisesRegex(ValueError, '^' + ('无球' if phase else '有球')):
                plan(positions)
        for positions in ({'0': {'8': ['GK']}, '1': {'8': [spare]}}, {'0': {}, '1': {}}, {'2': {'8': [spare]}},
                          {'0': {'8': [spare]}, '8': [spare]}, {'0': {'7': [spare]}}):
            with self.assertRaises(ValueError, msg=positions):
                plan(positions)
        with self.assertRaises(ValueError):
            plan({'0': {'8': [spare]}, '1': {'8': [spare]}}, phases=[0])
        # The older single list: the same places in both phases, without those a phase does not allow.
        old, old_estimate = plan({'8': [own, place, spare]})
        new, new_estimate = plan({'0': {'8': [place, spare]}, '1': {'8': [own, spare]}})
        self.assertEqual((old, old_estimate), (new, new_estimate))
        self.assertNotIn('positions', old)
        for slot in (0, 1):  # a player number is not taken for a phase
            with self.assertRaises(ValueError):
                plan({str(slot): []})

    def test_bad_selections_are_refused_in_plain_words(self):
        for changes in (dict(kinds=[]), dict(kinds=['tempo']), dict(slots=[]), dict(budget=1234),
                        dict(kinds=['position'], positions={}), dict(kinds=['position'], positions={'8': ['GK']})):
            with self.assertRaises(ValueError, msg=changes):
                planned(**changes)

    def test_too_many_options_are_reported_not_planned(self):
        every = [position for position in app.POSITIONS if position != 'GK']
        wide = dict(kinds=list(mode.KINDS), slots=list(range(11)), positions={str(slot): every for slot in range(1, 11)})
        limit, best.MAX_OPTIONS = best.MAX_OPTIONS, 2000  # the search file sets the limit; this selection has 2,432
        self.addCleanup(setattr, best, 'MAX_OPTIONS', limit)
        details, estimate = planned(**wide)
        self.assertGreater(estimate['candidates'], estimate['limit'])
        self.assertEqual(estimate['limit'], best.MAX_OPTIONS)
        self.assertIn(f"{estimate['candidates']:,}", estimate['problem'])
        self.assertNotIn('plan', details)
        with self.assertRaises(ValueError):
            app.prepare_tactical_screen(request(**wide), copy.deepcopy(SCENARIO))
        details, estimate = planned()
        self.assertEqual((estimate['total'], estimate['search'] + estimate['proof']), (2500, 2500))
        self.assertEqual(estimate['budgets'], list(best.BUDGETS))
        # Every depth says what it costs for this selection.
        self.assertEqual([row['budget'] for row in estimate['depths']], list(best.BUDGETS))
        for row in estimate['depths']:
            self.assertEqual(row['available'], row['budget'] >= estimate['minimum'])
            if row['available']:
                self.assertEqual(row['search'] + row['proof'], row['budget'])
                self.assertGreater(row['smallest'], 0)
        self.assertEqual(estimate['smallest'], next(row for row in estimate['depths'] if row['budget'] == estimate['budget'])['smallest'])
        team = SCENARIO['teams'][0]
        self.assertEqual(details['own']['mentality'], team['mentality'])
        self.assertEqual(details['own']['cells'][1][9], [team['phases'][1][9]['position'], team['phases'][1][9]['role']])
        self.assertEqual(details['own']['team'], team['instructions'])
        self.assertNotIn('problem', estimate)

    def test_valid_agrees_with_the_full_validation(self):
        details, _ = planned(kinds=['role', 'position', 'player'], slots=[6, 8, 9],
                             positions={'8': ['AMC', 'MCR', 'DMC'], '9': ['AMC', 'ST'], '6': ['DC', 'MC']})
        valid, rng = mode.rules(app, details), random.Random(1)
        self.assertIs(valid, mode.rules(app, details))
        self.assertTrue(valid(()))
        groups = {}
        for index, option in enumerate(details['options']):
            groups.setdefault(option['factor'], []).append(index)
        pairs = {frozenset(pair) for pair in details['forbidden']}
        accepted = refused = 0
        for _ in range(300):
            chosen = tuple(sorted(rng.choice(group) for group in rng.sample(list(groups.values()), rng.randint(1, 5))))
            team = copy.deepcopy(SCENARIO)
            mode.build(app, details, team['teams'][0], chosen)
            try:
                app.validate_scenario(team)
                real = True
            except ValueError:
                real = False
            if any(frozenset((a, b)) in pairs for a in chosen for b in chosen if a < b):
                # A forbidden pair is never a valid tactic.
                self.assertFalse(real and valid(chosen), chosen)
            elif valid(chosen):
                self.assertTrue(real, chosen)
                accepted += 1
            else:
                refused += 1
        self.assertGreater(accepted, 30)
        self.assertGreater(refused, 0)

    def test_quick_cell_copies_match_full_copies_on_varied_tactics(self):
        """Cells are copied one level deep. That is only right while 'instructions' is a cell's one nested field."""
        tactics = made_up_tactics()
        self.assertGreater(sum(any(value for cell in cells for value in cell['instructions'].values())
                               for tactic in tactics.values() for cells in tactic['phases']), 10)
        quick, rng = mode.copy_cell, random.Random(4)
        for name, tactic in list(tactics.items())[:6]:
            scenario = copy.deepcopy(SCENARIO)
            scenario['teams'][0].update(copy.deepcopy(tactic))
            scenario = app.validate_scenario(scenario)
            team = scenario['teams'][0]
            for cells in team['phases']:
                for cell in cells:
                    nested = {key for key, value in cell.items() if isinstance(value, (dict, list, set))}
                    self.assertEqual(nested, {'instructions'}, name)
                    self.assertFalse(any(isinstance(value, (dict, list, set)) for value in cell['instructions'].values()), name)
            results = []
            for copier in (quick, copy.deepcopy):
                mode.copy_cell = copier
                try:
                    options = mode.options(app, scenario, 0, mode.KINDS, [0, 1], [2, 6, 8, 9],
                                           {6: ['DMC', 'MC'], 8: ['AMC', 'MC'], 9: ['ST', 'AMC']})
                    settings = {'side': 0, 'options': options, 'tactic': mode.own_tactic(app, team)}
                    stored, valid = copy.deepcopy(settings['tactic']), mode.rules(app, settings)
                    picks = random.Random(5).sample(range(len(options)), min(len(options), 60))
                    chosen = [tuple(sorted(picks[i:i + 1 + i % 4])) for i in range(0, len(picks) - 4)]
                    answers = [valid(pick) for pick in chosen]
                    # Judging a tactic leaves the stored one as it was.
                    self.assertEqual(settings['tactic'], stored, name)
                    built = copy.deepcopy(team)
                    changed = mode.build(app, settings, built, chosen[3])
                    results.append((options, mode.forbidden_pairs(app, team, 0, options), answers, sorted(changed), built['phases']))
                finally:
                    mode.copy_cell = quick
            self.assertEqual(results[0], results[1], name)
            self.assertIn(True, results[0][2])
            self.assertIn(False, results[0][2])

    def test_rules_by_part_agree_with_the_whole_tactic_on_varied_tactics(self):
        tactics = made_up_tactics()
        limit, seen = mode.REMEMBERED, {True: 0, False: 0}
        try:
            for number, (name, tactic) in enumerate(tactics.items()):
                scenario = copy.deepcopy(SCENARIO)
                scenario['teams'][0].update(copy.deepcopy(tactic))
                scenario = app.validate_scenario(scenario)
                team = scenario['teams'][0]
                options = mode.options(app, scenario, 0, mode.KINDS, [0, 1], [1, 5, 6, 8, 9, 10],
                                       {5: ['DMC', 'MC'], 6: ['DMC', 'MC', 'AMC'], 8: ['AMC', 'MC', 'ST'], 9: ['ST', 'AMC']})
                self.assertTrue(any(option['group_id'] == mode.MENTALITY for option in options))
                settings = {'side': 0, 'options': options, 'tactic': mode.own_tactic(app, team)}
                groups, rng = {}, random.Random(number)
                for index, option in enumerate(options):
                    groups.setdefault(option['factor'], []).append(index)
                # A small memory on every other tactic: answers must not depend on what is remembered.
                mode.REMEMBERED = 5 if number % 2 else limit
                valid = mode.rules(app, settings)
                picks = [()] + [(index,) for index in rng.sample(range(len(options)), 40)]
                picks += [tuple(sorted(rng.choice(group) for group in rng.sample(list(groups.values()), rng.randint(2, 10)))) for _ in range(120)]
                for chosen in picks + picks[::3]:
                    answer = valid(chosen)
                    self.assertEqual(answer, whole_valid(settings, chosen), (name, chosen))
                    seen[answer] += 1
        finally:
            mode.REMEMBERED = limit
        self.assertGreater(min(seen.values()), 200)

    def test_remembered_answers_are_limited_and_belong_to_one_experiment(self):
        details, _ = planned(kinds=['team'], slots=[], phases=[0, 1])
        valid, limit = mode.rules(app, details), mode.REMEMBERED
        known = valid.__closure__[valid.__code__.co_freevars.index('known')].cell_contents
        self.assertEqual(known, {})
        try:
            mode.REMEMBERED = 7
            for index in range(len(details['options'])):
                valid((index,))
                self.assertLessEqual(len(known), 7)
            self.assertGreater(len(known), 0)
        finally:
            mode.REMEMBERED = limit
        # Another experiment, even with equal settings, has a function and a memory of its own; at most four are kept.
        other = copy.deepcopy(details)
        self.assertIsNot(mode.rules(app, other), valid)
        for _ in range(6):
            mode.rules(app, copy.deepcopy(details))
        self.assertLessEqual(len(mode._RULES), 4)


class DutyTests(unittest.TestCase):
    def test_experiments_played_without_duties(self):
        option = {'kind': 'cell', 'role': 'CentreBack'}
        old = {'best': mode.VERSION, 'options': [option]}
        self.assertTrue(role_duty.missing(old))
        self.assertFalse(role_duty.missing({**old, 'duties': True}))
        self.assertFalse(role_duty.missing({**old, 'options': [{'kind': 'team'}]}))
        self.assertTrue(role_duty.missing({'options': [{'cell': {'role': 'CentreBack', 'duty': '0'}}]}))
        with self.assertRaisesRegex(ValueError, '没有职责值'):
            mode.more(app, {'tactical_screen': old, 'tactical_report': {'stage': 'done'}}, 'prove')
        with self.assertRaisesRegex(ValueError, '没有职责值'):
            app.resume_job({'tactical_screen': old}, 1)


class ExperimentTests(unittest.TestCase):
    def test_the_whole_experiment_runs_and_resumes_to_the_same_table(self):
        settings, scenarios = started()
        self.assertTrue(tactical.planned(settings))
        self.assertTrue(tactical.supported(settings))
        rng, runs, stages, built = random.Random(2), [], [], set()
        while True:
            table = tactical.automatic_table(runs, settings, app)
            stages.append(table['stage'])
            self.assertEqual((table['at_most'], table['projected']), (2500, 2500))
            if not table['needs']:
                break
            self.assertTrue(tactical.progress(settings, table)[0])
            self.assertEqual(len(set(table['needs'])), len(table['needs']))
            for label, seed in table['needs']:
                active, context = best.parse_label(settings, label)
                if label not in built and len(built) < 40:
                    # Every requested tactic is one the app accepts.
                    built.add(label)
                    app.validate_scenario(copy.deepcopy(scenarios.scenario(label)))
                runs.append(match(settings, label, seed, .3 * (3 in active) + rng.gauss(0, 1.2)))
        self.assertEqual(stages[0], 'search')
        self.assertIn('proof', stages)
        self.assertEqual(len(runs), 2500)
        self.assertEqual(len({(run['variant'], run['seed']) for run in runs}), 2500)
        result = table['result']
        self.assertIn(result['verdict'], ('better', 'worse', 'unclear', 'none'))
        json.dumps(table)
        # A resume reads the settings back from disk: same digest, same table.
        again = json.loads(json.dumps(settings))
        self.assertEqual(tactical.design_digest(app, again), settings['design_sha256'])
        half = runs[:700]
        first = tactical.automatic_table(half, settings, app)
        second = tactical.automatic_table(list(half), again, app)
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))
        # The tactic to save is the proof tactic the user's side played.
        if result['verdict'] != 'none':
            found = mode.found_scenario(app, settings, scenarios.bases[0], table['best']['options'])
            played = scenarios.scenario(result['label'])
            self.assertEqual(found['teams'][0]['phases'], played['teams'][0]['phases'])
            self.assertEqual(found['teams'][0]['instructions'], played['teams'][0]['instructions'])
            self.assertEqual(found['teams'][0]['mentality'], played['teams'][0]['mentality'])
            app.validate_scenario(found)

    def test_another_plan_version_is_not_read(self):
        settings, _ = started()
        old = {**settings, 'best': mode.VERSION - 1}
        self.assertFalse(tactical.supported(old))
        self.assertTrue(tactical.planned(old))
        with self.assertRaises(ValueError):
            tactical.automatic_table([], old, app)
        # Neither Resume nor added matches continue it; both say why.
        with self.assertRaisesRegex(ValueError, '由早期版本生成，此版本无法继续'):
            app.resume_job({'tactical_screen': old}, 1)
        # The automatic labs are untouched by the new mode.
        self.assertTrue(tactical.supported({'automatic': tactical.sampling_plan.VERSION}))
        self.assertFalse(tactical.planned({'kind': 'role'}))

    def test_the_other_labs_never_reach_the_new_mode(self):
        calls, keep = [], mode.plan
        mode.plan = lambda *a, **k: calls.append(a) or keep(*a, **k)
        try:
            for kind, extra in (('role', {}), ('team', {'slots': [0]}), ('player', {}),
                                ('position', {'positions': ['AMC']})):
                for plan in ('automatic', 'manual'):
                    data = dict(scenario=SCENARIO, kind=kind, side=0, home_away=True, opponents='current', phases=[0],
                                slots=[9], groups=[], plan=plan, target=.3, confidence=.9, direction='improve',
                                interactions='flag', exploration_count=8, validation_count=32, validate_all=False)
                    data.update(extra)
                    _, details, estimate = app.tactical_screen_plan(data, copy.deepcopy(SCENARIO))
                    self.assertNotIn('best', details)
                    self.assertEqual(details['kind'], kind)
                    self.assertEqual(tactical.planned(details), plan == 'automatic')
                    self.assertNotIn('depths', estimate)
        finally:
            mode.plan = keep
        self.assertEqual(calls, [])
        self.assertEqual({key: tactical.LABELS[key] for key in ('role', 'team', 'player', 'position')},
                         {'role': '角色实验室', 'team': '球队指令实验室', 'player': '个人指令实验室', 'position': '位置与角色实验室'})

    def test_experiments_never_share_matches(self):
        def seeds(settings):
            search, proof, runs, rng = set(), set(), [], random.Random(5)
            while True:
                table = tactical.automatic_table(runs, settings, app)
                if not table['needs']:
                    return search, proof
                for label, seed in table['needs']:
                    (proof if label.startswith('T') else search).add(seed)
                    active, _ = best.parse_label(settings, label)
                    runs.append(match(settings, label, seed, 2. * (3 in active) + rng.gauss(0, 1)))
        small = dict(kinds=['team'], slots=[], phases=[0])
        first, _ = started(**small)
        search, proof = seeds(first)
        # Inside one experiment the proof never replays a search seed.
        self.assertTrue(proof)
        self.assertFalse(search & proof)
        # The same request gives the same experiment, so a resume plays the same matches.
        again, _ = started(**small)
        self.assertEqual((again['seed_start'], again['design_key']), (first['seed_start'], first['design_key']))
        # Another own tactic, depth or starting seed gives matches of its own.
        other = copy.deepcopy(SCENARIO)
        group = next(group for group in app.GROUPS.values() if group['possession_phase'] == 0)
        key = str(group['id'])
        other['teams'][0]['instructions'][key] = next(
            choice['id'] for choice in group['options'] if choice['id'] != other['teams'][0]['instructions'][key]
            and not app.team_conflicts({**other['teams'][0]['instructions'], key: choice['id']}))
        for changes in (dict(scenario=app.validate_scenario(other)), dict(budget=5000), dict(first_seed=8)):
            data = request(**{'seed_mode': 'fixed', 'first_seed': 7, **small, **changes})
            _, details, *_ = app.prepare_tactical_screen(data, copy.deepcopy(data['scenario']))
            details.pop('_planned')
            theirs = seeds(details)
            self.assertFalse((search | proof) & (theirs[0] | theirs[1]), changes)

    def test_a_finished_experiment_can_be_searched_or_proven_further_once(self):
        def play(settings, runs, effect, seed):
            rng = random.Random(seed)
            while True:
                table = tactical.automatic_table(runs, settings, app)
                if not table['needs']:
                    return table
                for label, number in table['needs']:
                    active, _ = best.parse_label(settings, label)
                    runs.append(match(settings, label, number, effect * (3 in active) + rng.gauss(0, 1)))
        small = dict(kinds=['team'], slots=[], phases=[0])
        seen = set()
        for effect in (0., .12):
            for seed in range(6):  # until each kind of offer has come up once
                if len(seen) == 2:
                    break
                settings, _ = started(**small)
                digest, job = mode.digest(app, settings), {'tactical_screen': settings, 'runs': []}
                table = play(settings, job['runs'], effect, seed)
                offer = table['result']['offer']
                if not offer or offer['kind'] in seen:
                    continue
                seen.add(offer['kind'])
                self.assertEqual(table['result']['verdict'], 'none' if offer['kind'] == 'search' else 'unclear')
                with self.assertRaises(ValueError):
                    mode.more(app, job, 'proof' if offer['kind'] == 'search' else 'search')
                played = len(job['runs'])
                # The saved table, as read back from disk, is what tells what may be added: the search is not replayed.
                job['tactical_report'] = json.loads(json.dumps({key: value for key, value in table.items() if key != 'needs'}))
                with unittest.mock.patch.object(mode, 'table', side_effect=AssertionError('the search must not be replayed here')):
                    mode.more(app, job, offer['kind'])
                # Only the settings change; the plan and its fingerprint stay, and matches are needed again.
                self.assertEqual(settings['more'], [offer['kind']])
                self.assertEqual(mode.digest(app, settings), digest)
                table = tactical.automatic_table(job['runs'], settings, app)
                self.assertTrue(table['needs'])
                self.assertEqual(table['stage'], 'search' if offer['kind'] == 'search' else 'again')
                self.assertEqual(mode.stage_text(table), '再次验证：新战术对原战术' if offer['kind'] == 'proof' else mode.stage_text(table))
                if offer['kind'] == 'proof':
                    # Stopped before the second proof's first check, the result is still the first proof's.
                    self.assertEqual(table['stopped']['verdict'], 'unclear')
                    self.assertIsNone(table['stopped']['first'])
                table = play(settings, job['runs'], effect, seed + 100)
                self.assertGreater(len(job['runs']), played)
                # Each kind once: the same is not offered again.
                self.assertNotEqual((table['result']['offer'] or {}).get('kind'), offer['kind'])
                if offer['kind'] == 'proof':
                    self.assertIsNotNone(table['result']['first'])
                    self.assertIsNotNone(table['again'])
        self.assertEqual(seen, {'search', 'proof'})

    def test_a_resume_request_never_replays_the_search(self):
        settings, _ = started()
        job = {'tactical_screen': settings, 'runs': [], 'status': 'cancelled', '_dir': None, 'tactical_report': {'stage': 'search'}}
        with unittest.mock.patch.object(tactical, 'automatic_table', side_effect=AssertionError('too slow for a request')), \
                unittest.mock.patch.object(tactical, 'PlannedScenarios', return_value=unittest.mock.Mock(scenario=None)), \
                unittest.mock.patch.object(tactical, 'design_digest', return_value=settings['design_sha256']):
            self.assertIs(app.resume_automatic_plan(job, {'sampling_bases': []}, []), job['_planned'])
            # A finished one is still refused, from its saved table.
            job.update(status='complete', tactical_report={'stage': 'done'})
            with self.assertRaisesRegex(ValueError, '该实验已经完成'):
                app.resume_automatic_plan(job, {'sampling_bases': []}, [])
            # Unless matches were just added to it.
            job['_more_added'] = True
            app.resume_automatic_plan(job, {'sampling_bases': []}, [])
            self.assertNotIn('_more_added', job)

    def test_match_files_have_short_names_and_a_readable_index(self):
        import tempfile
        settings, _ = started()
        labels = {label for label, _ in tactical.automatic_table([], settings, app)['needs']}
        long = 'S1-' + 'v' * 400
        stems = {mode.file_stem(label) for label in labels | {long}}
        self.assertEqual(len(stems), len(labels) + 1)
        self.assertTrue(all(len(stem) == 17 and stem.isalnum() for stem in stems))
        with tempfile.TemporaryDirectory() as folder:
            folder = pathlib.Path(folder)
            mode.index_files(folder, labels)
            mode.index_files(folder, {long} | labels)
            index = json.loads((folder / mode.INDEX).read_text(encoding='utf8'))
            self.assertEqual(set(index.values()), labels | {long})
            self.assertEqual(index[mode.file_stem(long)], long)

    def test_the_version_covers_the_planner_and_the_file_layout(self):
        settings, _ = started()
        self.assertEqual(settings['best'], mode.VERSION)
        self.assertNotEqual(mode.VERSION, best.VERSION)
        self.assertFalse(tactical.supported({**settings, 'best': best.VERSION}))

if __name__ == '__main__':
    unittest.main()
