"""Generate and compare one-change tactical variants on paired match inputs."""
import copy
from collections import defaultdict
import math
import pickle
from statistics import mean, stdev
import threading

import desktop_role_duty as role_duty
import desktop_sampling_plan as sampling_plan

LABELS = {'role': '角色实验室', 'team': '球队指令实验室', 'player': '个人指令实验室',
          'position': '位置与角色实验室', 'best': '寻找最佳战术'}
DETAIL_MINIMUM = 10  # matches per cell before a matchup's own effect is shown


def reset_for_role(app, side, phase, slot, change):
    """Return a cell to the role's preset where its instructions are not allowed."""
    policy = app.cell_policy(side, phase, slot, change)
    adjustments = []
    for group in app.PIS.values():
        key = str(group['id'])
        value = change['instructions'][key]
        if value and (group['phase'] != phase or policy[value] != '0'):
            change['instructions'][key] = 0
            adjustments.append(group['label'])
    if change['instructions']['14'] not in (34, 35):
        change.update(target_player=255, target_position=0)
    return adjustments


def moved_cells(app, scenario, side, phase, slot, position):
    """The phase with one player moved, and the teammate whose role that rules out."""
    team = scenario['teams'][side]
    cells = copy.deepcopy(team['phases'][phase])
    cells[slot]['position'] = position
    if scenario['rules'] == 'game':
        source = app.desktop_source_plans.baseline(app, team)
        for index, cell in enumerate(cells):
            if (index != slot and app.desktop_source_plans.cell(source, phase, cell) is None
                    and cell['role'] not in app.role_options(cells, phase, cell['position'])):
                return cells, index
    return cells, None


def position_candidates(app, scenario, side, phase, slot, positions):
    """Every allowed role in every chosen position, and the positions left out."""
    team = scenario['teams'][side]
    current = team['phases'][phase][slot]
    changes, left_out = [], []
    for position in positions:
        cells, blocked = moved_cells(app, scenario, side, phase, slot, position)
        if blocked is not None:
            left_out.append({'position': position, 'player': team['players'][team['lineup'][blocked]]['name'],
                             'role': app.ROLES[cells[blocked]['role']]['label']})
            continue
        for role in app.role_options(cells, phase, position):
            if (position, role) == (current['position'], current['role']):
                continue
            change = copy.deepcopy(cells[slot])
            role_duty.give(change, role)
            adjustments = reset_for_role(app, side, phase, slot, change)
            changes.append({'phase': phase, 'slot': slot, 'position': position,
                            'player': team['players'][team['lineup'][slot]]['name'],
                            'group': LABELS['position'], 'option': app.ROLES[role]['label'],
                            'baseline_option': app.ROLES[current['role']]['label'],
                            'baseline_position': current['position'],
                            'cell': change, 'adjustments': adjustments})
    return changes, left_out


def candidates(app, scenario, side, kind, phases, slots, groups, mark_position, mark_player):
    team = scenario['teams'][side]
    if kind == 'team':
        for group in app.GROUPS.values():
            if group['possession_phase'] not in phases or groups and group['id'] not in groups:
                continue
            current = team['instructions'][str(group['id'])]
            for option in group['options']:
                if option['id'] == current:
                    continue
                instructions = {**team['instructions'], str(group['id']): option['id']}
                if not app.team_conflicts(instructions):
                    yield {'group': group['label'], 'option': option['label'],
                           'baseline_option': next(o['label'] for o in group['options'] if o['id'] == current),
                           'phase': group['possession_phase'], 'slot': None,
                           'instructions': instructions, 'adjustments': []}
        return

    for phase in phases:
        cells = team['phases'][phase]
        for slot in slots:
            cell = cells[slot]
            context = {'phase': phase, 'slot': slot, 'position': cell['position'],
                       'player': team['players'][team['lineup'][slot]]['name']}
            if kind == 'role':
                for role in app.role_options(cells, phase, cell['position']):
                    if role == cell['role']:
                        continue
                    change = copy.deepcopy(cell)
                    role_duty.give(change, role)
                    adjustments = reset_for_role(app, side, phase, slot, change)
                    yield {**context, 'group': LABELS[kind], 'option': app.ROLES[role]['label'],
                           'baseline_option': app.ROLES[cell['role']]['label'],
                           'cell': change, 'adjustments': adjustments}
            else:
                policy = app.cell_policy(side, phase, slot, cell)
                for group in app.PIS.values():
                    if group['phase'] != phase or groups and group['id'] not in groups:
                        continue
                    if not any(o['id'] and policy[o['id']] == '0' for o in group['options']):
                        continue
                    key = str(group['id'])
                    for option in group['options']:
                        value = option['id']
                        if value == cell['instructions'][key] or value and policy[value] != '0':
                            continue
                        if (value == 34 and mark_player is None) or (value == 35 and not mark_position):
                            continue
                        change = copy.deepcopy(cell)
                        change['instructions'][key] = value
                        if group['id'] == 14:
                            change.update(target_player=mark_player if value == 34 else 255,
                                          target_position=mark_position if value == 35 else 0)
                        yield {**context, 'group': group['label'], 'option': option['label'],
                               'baseline_option': next(o['label'] for o in group['options']
                                                       if o['id'] == cell['instructions'][key]),
                               'cell': change, 'adjustments': []}


def orient(app, scenario, reverse):
    if reverse:
        teams = scenario['teams']
        scenario['teams'] = [app.transplant_team(teams[1], 0), app.transplant_team(teams[0], 1)]
        if 'experimental_execution' in scenario:
            scenario['experimental_execution'].reverse()
    return app.validate_scenario(scenario)


def smallest_edit(team, change):
    """Only what a candidate changes, so the rest follows each match's own baseline."""
    if change['slot'] is None:
        before, after = team['instructions'], change['instructions']
        return {'instructions': {k: v for k, v in after.items() if before[k] != v}}
    before, after = team['phases'][change['phase']][change['slot']], change['cell']
    return {'cell': {k: v for k, v in after.items() if k != 'instructions' and before.get(k) != v},
            'instructions': {k: v for k, v in after['instructions'].items() if before['instructions'][k] != v}}


def apply_edit(team, option):
    edit = option['edit']
    if option['slot'] is None:
        team['instructions'].update(edit['instructions'])
    else:
        cell = team['phases'][option['phase']][option['slot']]
        cell.update(copy.deepcopy(edit['cell']))
        cell['instructions'].update(edit['instructions'])


def variants(app, opponents, side, changes, home_away):
    cases = [{key: value for key, value in edit.items() if key not in ('cell', 'instructions', 'edit')}
             | {'entries': []} for edit in changes]
    variants = []
    for index, (opponent, matchup, base) in enumerate(opponents):
        for reverse in range(2 if home_away else 1):
            prefix = f'T{index:03d}{reverse}'
            tested_side = side ^ reverse

            baseline = prefix + 'B'
            variants.append((baseline, orient(app, copy.deepcopy(base), reverse)))
            for number, (edit, case) in enumerate(zip(changes, cases)):
                changed = copy.deepcopy(base)
                apply_edit(changed['teams'][side], edit)
                label = f'{prefix}V{number:03d}'
                variants.append((label, orient(app, changed, reverse)))
                case['entries'].append({'baseline': baseline, 'variant': label,
                                        'side': tested_side, 'opponent': opponent,
                                        **({'matchup': matchup} if matchup else {})})
    return variants, cases


def automatic_options(app, scenario, side, changes):
    """Describe each candidate as the smallest edit, so several can be combined."""
    team = scenario['teams'][side]
    factors, options = {}, []
    for change in changes:
        key = (change['phase'], change['slot'], change['group'])
        option = {name: value for name, value in change.items() if name not in ('cell', 'instructions')}
        option['factor'] = factors.setdefault(key, len(factors))
        options.append(option)
    forbidden = []
    for a, first in enumerate(options):
        for b in range(a + 1, len(options)):
            second = options[b]
            if first['slot'] is None and first['factor'] != second['factor'] and app.team_conflicts(
                    {**team['instructions'], **first['edit']['instructions'], **second['edit']['instructions']}):
                forbidden.append([a, b])
    return options, forbidden


def shared_copy(value, reference):
    """The same data, reusing unchanged parts of ``reference`` to save memory."""
    if value == reference:
        return reference
    if isinstance(value, dict) and isinstance(reference, dict):
        return {k: shared_copy(v, reference.get(k)) for k, v in value.items()}
    if isinstance(value, list) and isinstance(reference, list) and len(value) == len(reference):
        return [shared_copy(a, b) for a, b in zip(value, reference)]
    return value


def best_mode():
    import desktop_best_mode
    return desktop_best_mode


def planned(settings):
    """Whether a plan decides the matches as it goes: the automatic labs and Find best tactic."""
    return bool(settings.get('automatic') or 'best' in settings)


def planner(settings):
    return best_mode().best if 'best' in settings else sampling_plan


def own_label(settings, context):
    """The label of the user's own tactic in a context."""
    return best_mode().own_label(settings, context) if 'best' in settings else sampling_plan.cell_label((), context)


def design_digest(app, settings):
    """What a resume must reproduce, or None where the plan has nothing to check."""
    if 'best' in settings:
        return best_mode().digest(app, settings)
    return sampling_plan.design_digest(settings) if settings['plan']['mode'] == 'pooled' else None


def progress(settings, table):
    """(stage text, matches at most, matches projected), counted as the table counts its matches."""
    if 'best' in settings:
        return best_mode().stage_text(table), table['at_most'], table['projected']
    stage = f'组合初筛 · 第 {table["round"]} 轮' if table['stage'] == 'screen' else '独立复测'
    return stage, table['at_most'], table['projected']


def copied(value):
    """copy.deepcopy for match inputs, which hold plain data only: the same result, many times faster."""
    return pickle.loads(pickle.dumps(value, pickle.HIGHEST_PROTOCOL))


class PlannedScenarios:
    """Builds the match input behind any label of an automatic plan."""

    def __init__(self, app, settings, bases):
        self.app, self.settings, self.bases = app, settings, bases
        self.ready, self.written = {}, set()
        self.lock = threading.Lock()

    def scenario(self, label):
        if label not in self.ready:
            active, context = planner(self.settings).parse_label(self.settings, label)
            self.ready[label] = self.build(active, context)
        return self.ready[label]

    def build(self, active, context):
        where = self.settings['contexts'][context]
        side = self.settings['side']
        scenario = copied(self.bases[where['base']])
        team = scenario['teams'][side]
        if 'best' in self.settings:
            best_mode().build(self.app, self.settings, team, active)
        else:
            for index in active:
                apply_edit(team, self.settings['options'][index])
        scenario = orient(self.app, scenario, where['reverse'])
        baseline = self.ready.get(own_label(self.settings, context))
        return shared_copy(scenario, baseline) if baseline else scenario


_screens = {}


def screen_by_matchup(settings, screen, rounds, matchup):
    """The finished screen fitted again on one matchup's matches."""
    key = settings['design_key'], matchup, hash(tuple(sorted(screen.items())))
    if key not in _screens:
        contexts = settings['contexts']
        part = [row for row in sampling_plan._collect(settings, rounds, screen)
                if contexts[row[1]]['matchup'] == matchup]
        fit = sampling_plan.fit_screen(settings, part)
        while len(_screens) >= 12:
            _screens.pop(next(iter(_screens)))
        _screens[key] = [effect and {**{name: effect[name] for name in ('delta', 'error', 'matches')}, 'df': fit['df']}
                         for effect in fit['effects']] if fit else None
    return _screens[key]


def retest_by_matchup(settings, option, base, matchup):
    """Change from the original tactic, averaged over the matchup's contexts."""
    count = len(settings['contexts'])
    deltas, spread, squares, df, played = [], 0., 0., 0, [0, 0]
    for context, details in enumerate(settings['contexts']):
        if details['matchup'] != matchup:
            continue
        averages = []
        for number, cell in enumerate((option, base)):
            part = [value for index, value in cell.items() if index % count == context]
            if not part:
                return None
            averages.append(math.fsum(part) / len(part))
            squares += math.fsum((value - averages[-1]) ** 2 for value in part)
            df += len(part) - 1
            spread += 1 / len(part)
            played[number] += len(part)
        deltas.append(averages[0] - averages[1])
    if min(played) < DETAIL_MINIMUM or not df:
        return None
    return dict(delta=math.fsum(deltas) / len(deltas), matches=played[0], df=df,
                error=math.sqrt(squares / df * spread) / len(deltas))


def add_matchups(table, settings, screen, rounds, cells):
    """Each option's effect within each matchup. Detail only: no claim rests on it."""
    names = [row['id'] for row in settings.get('matchups', [])]
    if len(names) < 2:
        return
    screened = settings['plan']['mode'] == 'pooled' and table['stage'] != 'screen'
    for name in names:
        fitted = screen_by_matchup(settings, screen, rounds, name) if screened else None
        for index, option in enumerate(table['options']):
            retest = (retest_by_matchup(settings, cells[(index,)], cells[()], name)
                      if cells.get((index,)) and cells.get(()) else None)
            effect = dict(retest, stage='retest') if retest else (
                dict(fitted[index], stage='screen') if fitted and fitted[index] else None)
            option.setdefault('matchups', {})[name] = effect


def supported(settings):
    """Whether this version can read the experiment's sampling plan."""
    if 'best' in settings:
        return best_mode().supported(settings)
    return settings.get('automatic') in (None, sampling_plan.VERSION)


def add_screen_progress(table, progress):
    """Screen rounds so far, and which options left the screen or the retest shortlist."""
    rounds = progress['rounds']
    table.update(rounds_limit=sampling_plan.MAX_ROUNDS,
                 screen_rounds=[dict(matches=size, options=len(active)) for _, size, _, active in rounds])
    screening = table['stage'] == 'screen'
    staying = set(rounds[-1][3]) if screening else {who[0] for who, _ in progress['final'] if len(who) == 1}
    for index, option in enumerate(table['options']):
        if 'retest' in option:
            continue
        if index not in staying:
            option['out'] = True
        elif not screening:
            # Passed the screen but was over the retest limit.
            option['spare'] = True


def retest_claims(settings, cells, progress):
    """The retest's claims as evaluate() replays them, for the display figures below."""
    sized, singles, pairs, briefs = settings, list(range(len(settings['options']))), [], None
    if progress:
        singles, found = progress['shortlist'][:2]
        pairs = [row['pair'] for row in found]
        low, high = sampling_plan.SD_LIMITS
        sized = {**settings, 'sd': min(high, max(low, math.sqrt(progress['fit']['variance'])))}
        briefs = sampling_plan.screen_briefs(sized, progress['fit'], found, singles, pairs)
    claims, _, look, sizes = sampling_plan.retest(sized, singles, pairs, cells, briefs)
    return claims, look, sizes


def first_share(claim):
    """The first check's share of a full check, as the claim itself records it."""
    return claim.get('first', 1.)


def add_ranges(table, claims):
    """The plan's 95% range for every retested change, under the name the results page reads.

    After a check it is the range of that check, or of the stopped claim; between checks,
    the range of the running estimate from every match so far.
    """
    if not claims:
        return
    entries = [row.get('retest') for row in table['options']] + [row['retest'] for row in table['pairs']]
    for entry in filter(None, entries):
        if 'low' in entry:
            entry['range'] = [entry['low'], entry['high']]
        live = entry.get('live')
        if live:
            live['range'] = [live['low'], live['high']]


def add_totals(table, settings, screen, cells, progress, claims=None):
    """Matches in the whole experiment: the most possible, and the best current guess.

    For display only. During the screen the guess is the plan's typical total at the
    measured noise. During the retest it is the matches the current check still needs
    plus, for later checks, the share of the full sizes expected to be played: each
    running claim's chance of reaching each later check, taken from its stopping rule
    for no effect and for a target-size effect, mixed by how its last check looked.
    """
    played = len(screen) + sum(len(cell) for cell in cells.values())
    plan, needs = settings['plan'], len(table['needs'])
    if table['stage'] == 'screen':
        table.update(at_most=max(plan['maximum'], played + needs),
                     projected=played + max(needs, table['remaining']))
    elif table['stage'] == 'retest':
        full, share = max(needs, table['remaining']), 0.
        if full > needs:
            claims, look, sizes = claims
            running = [claim for claim in claims if claim['state'] == 'running']
            later, expected = range(look + 1, sizes['looks']), 0.
            for claim in running:
                rule, real = claim['rule'], 1 / len(claims)
                if claim['path']:
                    z = claim['path'][-1] * claim['sign'] if claim['sign'] else abs(claim['path'][-1])
                    drift = rule['drift'] * math.sqrt(sampling_plan.look_times(sizes['looks'], first_share(claim))[len(claim['path']) - 1])
                    odds = real / (1 - real + 1e-9) * math.exp(min(50., max(-50., z * drift - drift * drift / 2)))
                    real = odds / (1 + odds)
                reach = lambda played: sum(played[index] for index in later) / max(played[look], 1e-9)
                expected += claim['information'] * (real * reach(rule['played_real']) + (1 - real) * reach(rule['played_null']))
            whole = sum(claim['information'] for claim in running) * len(later)
            share = min(1., expected / whole) if whole else 0.
        most = played + full
        if not progress and table['look'] == 0:
            # Without a screen, later checks are re-sized from the first one's spread.
            most = max(most, plan['maximum'])
        table.update(at_most=most, projected=played + needs + round((full - needs) * share))
    else:
        table.update(at_most=played, projected=played)
    if not played:
        # Nothing measured yet: the plan's own figure.
        table['projected'] = max(needs, plan['typical'])
    table.update(matches=played, projected=max(played, min(table['at_most'], table['projected'])))


def automatic_table(runs, settings, app=None):
    if not supported(settings):
        raise ValueError('由早期版本生成，此版本无法显示')
    if 'best' in settings:
        return best_mode().table(app, runs, settings)
    screen, cells = sampling_plan.split_runs(settings, runs)
    pooled = settings['plan']['mode'] == 'pooled'
    progress = sampling_plan.replay_screen(settings, screen) if pooled else None
    table = sampling_plan.evaluate(settings, screen, cells, progress)
    if pooled:
        add_screen_progress(table, progress)
    claims = retest_claims(settings, cells, progress) if table['stage'] != 'screen' else None
    add_totals(table, settings, screen, cells, progress, claims)
    if claims:
        add_ranges(table, claims[0])
    add_matchups(table, settings, screen, progress and progress['rounds'], cells)
    add_goals(table, settings, runs, claims[0] if claims else [])
    if claims and 'have' in (claims[2] or ()):
        # The check now being played: how many of its own matches each running option needs for it.
        for claim in claims[0]:
            if claim['kind'] == 'option' and claim['state'] == 'running' and 'used' in claim:
                table['options'][claim['id'][0]]['retest']['check_at'] = claim['used']
    return table


def add_goals(table, settings, runs, claims):
    """Goal difference and points beside each retested option, from the matches its xG figure uses.

    They are shown for context; the test itself uses xG difference, which needs far fewer
    matches for the same certainty. A running option uses every match so far, as its running
    estimate does. A stopped one keeps the matches of its last check: the user's own tactic
    goes on being played for the other options, and those later matches are not its evidence.
    """
    inverse_step, first = pow(settings['seed_step'], -1, 1 << 32), settings['plan']['screen']
    scores = {}
    for run in runs:
        if run.get('verified') and run['variant'][0] == 'C':
            cell, context = sampling_plan.parse_label(settings, run['variant'])
            side, score = settings['contexts'][context]['side'], run['result']['score']
            index = ((run['seed'] - settings['seed_start']) * inverse_step) % (1 << 32) - first
            scores.setdefault(cell, {})[index] = score[side] - score[1 - side]

    def average(cell, count):
        played = scores.get(cell, {})
        goals = [played[index] for index in (played if count is None else range(count)) if index in played]
        if not goals or count is None and len(goals) < sampling_plan.LIVE_MINIMUM:
            return None
        return sum(goals) / len(goals), sum(3 if x > 0 else int(x == 0) for x in goals) / len(goals)

    counts = {claim['id']: claim.get('counts') for claim in claims if claim['kind'] == 'option' and claim['state'] != 'running'}
    for index, option in enumerate(table['options']):
        if 'retest' not in option:
            continue
        used = counts.get((index,)) or {}
        tested, base = average((index,), used.get((index,))), average((), used.get(()))
        if tested and base:
            option['retest'].update(goals=tested[0] - base[0], points=tested[1] - base[1])


def values(run, side):
    score = run['result']['score']
    outcome = score[side] - score[1 - side]
    teams = run['statistics']['teams']
    return int(outcome > 0), 3 if outcome > 0 else int(outcome == 0), teams[side]['xg'] - teams[1 - side]['xg']


def t_test_p(t, df):
    """Two-sided p-value of Student's t, by the incomplete beta fraction."""
    if not t:
        return 1.0
    x = df / (df + t * t)
    a, b = df / 2, .5
    swap = x > (a + 1) / (a + b + 2)
    if swap:
        a, b, x = b, a, t * t / (df + t * t)
    front = math.exp(math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b)
                     + a * math.log(x) + b * math.log1p(-x)) / a
    tiny = 1e-300
    c, d = 1.0, 1 / ((1 - (a + b) * x / (a + 1)) or tiny)
    result = d
    for m in range(1, 500):
        for numerator in (m * (b - m) * x / ((a + 2 * m - 1) * (a + 2 * m)),
                          -(a + m) * (a + b + m) * x / ((a + 2 * m) * (a + 2 * m + 1))):
            d = 1 / ((1 + numerator * d) or tiny)
            c = (1 + numerator / c) or tiny
            result *= c * d
        if abs(c * d - 1) < 1e-12:
            break
    p = front * result
    return min(1.0, max(0.0, 1 - p if swap else p))


def luck_chance(changes):
    """Paired t-test: how often luck alone gives a mean change this large.

    Uses one value per seed, because matches sharing a seed are not separate
    evidence. Returns None when there are too few seeds to judge.
    """
    n = len(changes)
    if n < 2:
        return None
    if not any(changes):
        return 1.0
    average = math.fsum(changes) / n
    variance = math.fsum((value - average) ** 2 for value in changes) / (n - 1)
    if variance <= 1e-18:
        return None
    return t_test_p(average / math.sqrt(variance / n), n - 1)


def adjust_luck(rows, stage):
    """Benjamini-Hochberg: allow for comparing many options at once."""
    tested = sorted((row[stage] for row in rows if row[stage].get('xg_p') is not None),
                    key=lambda sample: sample['xg_p'], reverse=True)
    lowest = 1.0
    for index, sample in enumerate(tested):
        lowest = min(lowest, sample['xg_p'] * len(tested) / (len(tested) - index))
        sample.update(xg_q=lowest, xg_tests=len(tested))


def report(runs, settings):
    indexed = {(run['variant'], run['seed']): run for run in runs if run.get('verified')}
    rows = []
    for case in settings['cases']:
        row = {key: value for key, value in case.items() if key != 'entries'}
        matchups = {entry['matchup'] for entry in case['entries'] if 'matchup' in entry}
        for stage in ('exploration', 'validation'):
            pairs = []
            seed_changes = []
            xg_changes = []
            by_matchup = {name: [] for name in matchups}
            for seed in settings[f'{stage}_seeds']:
                block = []
                for context in case['entries']:
                    base = indexed.get((context['baseline'], seed))
                    changed = indexed.get((context['variant'], seed))
                    if base is not None and changed is not None:
                        side = context['side']
                        block.append((values(base, side), values(changed, side)))
                # An incomplete opponent or venue block must not change its weight.
                if len(block) == len(case['entries']):
                    pairs.extend(block)
                    seed_changes.append(mean(b[0] - a[0] for a, b in block))
                    xg_changes.append(math.fsum(b[2] - a[2] for a, b in block) / len(block))
                    for name, changes in by_matchup.items():
                        changes.append(mean(b[2] - a[2] for (a, b), entry in zip(block, case['entries'])
                                            if entry['matchup'] == name))
            result = {'pairs': len(pairs), 'seeds': len(seed_changes)}
            if pairs:
                result.update(win_rate=mean(b[0] for a, b in pairs),
                              baseline_win_rate=mean(a[0] for a, b in pairs),
                              win_delta=mean(seed_changes), points=mean(b[1] for a, b in pairs),
                              points_delta=mean(b[1] - a[1] for a, b in pairs),
                              xg_difference=mean(b[2] for a, b in pairs),
                              xg_delta=mean(b[2] - a[2] for a, b in pairs),
                              win_error=(1.96 * stdev(seed_changes) / len(seed_changes)**.5
                                         if len(seed_changes) > 1 and any(seed_changes) else None),
                              xg_p=luck_chance(xg_changes))
            row[stage] = result
            if len(matchups) > 1 and len(seed_changes) > 1:
                row['matchups'] = {name: dict(stage=stage, delta=mean(changes), seeds=len(changes),
                                              df=len(changes) - 1, error=stdev(changes) / len(changes) ** .5)
                                   for name, changes in by_matchup.items()}
        rows.append(row)
    for stage in ('exploration', 'validation'):
        adjust_luck(rows, stage)
    return rows


def shortlist(rows):
    grouped = defaultdict(list)
    for index, row in enumerate(rows):
        sample = row['exploration']
        if sample['pairs']:
            grouped[(row['phase'], row['slot'], row['group'])].append(index)
    ranking = lambda i: (rows[i]['exploration']['points_delta'], rows[i]['exploration']['xg_delta'])
    return {index for group in grouped.values() for index in sorted(group, key=ranking, reverse=True)[:2]}
