"""Find best tactic: what the app supplies to desktop_best_tactic and reads back from it.

The planner decides which tactics to play. The app lists every change the user allows
(options), tells whether a set of them makes a valid tactic, builds that tactic, and
presents the planner's table.
"""
import copy
import hashlib
import json

import desktop_best_tactic as best
import desktop_role_duty as role_duty
import desktop_tactical_analysis as tactical_analysis

KINDS = ('role', 'position', 'player', 'team')
LAYOUT = 2  # how an experiment's files are laid out on disk; raise it when that changes
VERSION = best.VERSION * 100 + LAYOUT  # an experiment continues only under the planner and layout that began it
MARKING = (34, 35)  # player instruction values that need a chosen opponent; not searched
MENTALITY = 'mentality'  # the group of the mentality options, which belong to neither phase


def copy_cell(cell):
    """A cell of its own. The instruction table is a cell's only nested field, and it is flat."""
    return dict(cell, instructions=dict(cell['instructions']))


def own_tactic(app, team):
    """The parts of the user's tactic that options change, and which cells an imported plan vouches for."""
    source = app.desktop_source_plans.baseline(app, team)
    return {'phases': [[copy_cell(cell) for cell in cells] for cells in team['phases']], 'instructions': dict(team['instructions']),
            'covered': [[app.desktop_source_plans.cell(source, phase, cell) is not None for cell in cells]
                        for phase, cells in enumerate(team['phases'])]}


def described(team):
    """The user's tactic in the planner's form."""
    return {'mentality': team['mentality'],
            'cells': [[[cell['position'], cell['role']] for cell in cells] for cells in team['phases']],
            'team': dict(team['instructions']),
            'player': [[dict(cell['instructions']) for cell in cells] for cells in team['phases']]}


def moved(app, side, phase, slot, cell, position, role):
    """A cell with a new position and role; instructions the role does not allow return to its preset."""
    change = copy_cell(cell)
    change['position'] = position
    role_duty.give(change, role)
    adjustments = tactical_analysis.reset_for_role(app, side, phase, slot, change)
    return change, adjustments


def options(app, scenario, side, kinds, phases, slots, positions):
    """Every change the search may make, as the smallest edit of the user's tactic.

    One factor per player and phase for position with role, one per player, phase and
    instruction, one per team instruction and one for the mentality. ``positions`` lists,
    per phase and player, the places that player may move to in that phase.
    Without phases, {slot: places}, they are the same in every phase.
    """
    if not all(isinstance(chosen, dict) for chosen in positions.values()):
        positions = dict.fromkeys(phases, positions)
    team = scenario['teams'][side]
    found, factors = [], {}

    def add(key, **option):
        option['factor'] = factors.setdefault(key, len(factors))
        found.append(option)

    for phase in phases:
        cells = team['phases'][phase]
        # A place held by a teammate who cannot move is never free.
        taken = {cell['position'] for index, cell in enumerate(cells) if index not in slots or 'position' not in kinds}
        for slot in slots:
            cell = cells[slot]
            name = team['players'][team['lineup'][slot]]['name']
            places = [cell['position']] if 'role' in kinds else []
            if 'position' in kinds and slot:
                places += [position for position in app.POSITIONS
                           if position not in ('GK', cell['position']) and position not in taken
                           and position in positions.get(phase, {}).get(slot, ())]
            shapes = [cell]
            for position in places:
                # Only the moved player's cell is new; the rules read the others.
                shape = list(cells)
                shape[slot] = dict(cell, position=position)
                for role in app.role_options(shape, phase, position):
                    if (position, role) == (cell['position'], cell['role']):
                        continue
                    change, adjustments = moved(app, side, phase, slot, cell, position, role)
                    shapes.append(change)
                    add((phase, slot, 'cell'), kind='cell', phase=phase, slot=slot, player=name, position=position,
                        role=role, group_id=None, value=None, option=app.ROLES[role]['label'],
                        group='位置与角色' if position != cell['position'] else '角色',
                        baseline_option=app.ROLES[cell['role']]['label'], baseline_position=cell['position'],
                        adjustments=adjustments)
            if 'player' not in kinds:
                continue
            policies = [app.cell_policy(side, phase, slot, shape) for shape in shapes]
            for group in app.PIS.values():
                key = str(group['id'])
                if group['phase'] != phase:
                    continue
                for choice in group['options']:
                    value = choice['id']
                    if value == cell['instructions'][key] or value in MARKING:
                        continue
                    # Offered when the user's role or any offered role allows it.
                    if value and all(policy[value] != '0' for policy in policies):
                        continue
                    add((phase, slot, key), kind='player', phase=phase, slot=slot, player=name,
                        position=cell['position'], role=None, group=group['label'], group_id=group['id'],
                        value=value, option=choice['label'], adjustments=[],
                        baseline_option=next(o['label'] for o in group['options']
                                             if o['id'] == cell['instructions'][key]))
    if 'team' in kinds:
        names = {item['id']: item['label'] for item in app.CATALOG['mentalities']}
        for value in sorted(names):
            if value != team['mentality']:
                add(('team', MENTALITY), kind='team', phase=None, slot=None, player=None, position=None, role=None,
                    group='比赛心态', group_id=MENTALITY, value=value, option=names[value], adjustments=[],
                    baseline_option=names[team['mentality']])
        for group in app.GROUPS.values():
            if group['possession_phase'] not in phases:
                continue
            key = str(group['id'])
            current = team['instructions'][key]
            for choice in group['options']:
                if choice['id'] == current or app.team_conflicts({**team['instructions'], key: choice['id']}):
                    continue
                add(('team', key), kind='team', phase=group['possession_phase'], slot=None, player=None,
                    position=None, role=None, group=group['label'], group_id=group['id'], value=choice['id'],
                    option=choice['label'], adjustments=[],
                    baseline_option=next(o['label'] for o in group['options'] if o['id'] == current))
    return found


def forbidden_pairs(app, team, side, found):
    """Pairs that can never be played together. valid() decides everything else."""
    pairs, policies = [], {}
    for a, first in enumerate(found):
        for b in range(a + 1, len(found)):
            second = found[b]
            kinds = {first['kind'], second['kind']}
            if first['factor'] == second['factor']:
                continue
            if MENTALITY in (first['group_id'], second['group_id']):
                clash = False
            elif kinds == {'team'}:
                clash = app.team_conflicts({**team['instructions'], str(first['group_id']): first['value'],
                                            str(second['group_id']): second['value']})
            elif 'team' in kinds or first['phase'] != second['phase']:
                clash = False
            elif kinds == {'cell'}:
                clash = first['position'] == second['position']
            elif kinds == {'cell', 'player'} and first['slot'] == second['slot']:
                cell, instruction = (first, second) if first['kind'] == 'cell' else (second, first)
                index = a if cell is first else b
                if index not in policies:
                    changed, _ = moved(app, side, cell['phase'], cell['slot'],
                                       team['phases'][cell['phase']][cell['slot']], cell['position'], cell['role'])
                    policies[index] = app.cell_policy(side, cell['phase'], cell['slot'], changed)
                clash = bool(instruction['value']) and policies[index][instruction['value']] != '0'
            else:
                clash = False
            if clash:
                pairs.append([a, b])
    return pairs


def build(app, settings, team, chosen, made=None):
    """Apply options to a team: cells first, then player instructions, then team instructions.

    Returns the cells that changed, as (phase, slot). ``made`` remembers the cell each option makes,
    for a caller that always starts from the same team.
    """
    side, changed = settings['side'], set()
    picked = [settings['options'][index] for index in chosen]
    for option in picked:
        if option['kind'] == 'cell':
            phase, slot = option['phase'], option['slot']
            cells = team['phases'][phase]
            key = phase, slot, option['position'], option['role']
            cell = made.get(key) if made is not None else None
            if cell is None:
                cell, _ = moved(app, side, phase, slot, cells[slot], option['position'], option['role'])
                if made is not None:
                    made[key] = cell
            cells[slot] = copy_cell(cell) if made is not None else cell
            changed.add((phase, slot))
    for option in picked:
        if option['kind'] == 'player':
            team['phases'][option['phase']][option['slot']]['instructions'][str(option['group_id'])] = option['value']
            changed.add((option['phase'], option['slot']))
        elif option['group_id'] == MENTALITY:
            team['mentality'] = option['value']
        elif option['kind'] == 'team':
            team['instructions'][str(option['group_id'])] = option['value']
    return changed


_RULES = {}  # id(settings) -> (settings, valid), for the experiments in use
REMEMBERED = 50_000  # answers kept per experiment; when full they are dropped and worked out again


def rules(app, settings):
    """valid(options) for the planner: the app's own rules, as a function of the settings only.

    One function per experiment, because the planner remembers slow steps per function.
    The team instructions and the two phases have no rule in common, so each is checked,
    and its answer remembered, by itself.
    """
    kept = _RULES.get(id(settings))
    if kept and kept[0] is settings:
        return kept[1]
    own, side, listed = settings['tactic'], settings['side'], settings['options']
    parts = [None if option['kind'] == 'team' else option['phase'] for option in listed]
    known, made = {}, {}

    def team_valid(chosen):
        team = {'instructions': dict(own['instructions'])}
        build(app, settings, team, chosen)
        return not app.team_conflicts(team['instructions'])

    def phase_valid(phase, chosen):
        cells = list(own['phases'][phase])
        for slot in {listed[index]['slot'] for index in chosen}:
            cells[slot] = copy_cell(cells[slot])
        changed = build(app, settings, {'phases': {phase: cells}}, chosen, made)
        if len({cell['position'] for cell in cells}) != len(cells):
            return False
        for slot, cell in enumerate(cells):
            touched = (phase, slot) in changed
            # A teammate's role must still exist in the new shape, unless an imported plan vouches for it.
            if ((touched or not own['covered'][phase][slot])
                    and cell['role'] not in app.role_options(cells, phase, cell['position'])):
                return False
            if touched:
                policy = app.cell_policy(side, phase, slot, cell)
                if any(value and policy[value] != '0' for value in cell['instructions'].values()):
                    return False
        return True

    def valid(chosen):
        split = {None: []}
        for index in chosen:
            split.setdefault(parts[index], []).append(index)
        for part, indices in split.items():
            key = part, tuple(indices)
            if key not in known:
                if len(known) >= REMEMBERED:
                    known.clear()
                known[key] = team_valid(indices) if part is None else phase_valid(part, indices)
            if not known[key]:
                return False
        return True
    while len(_RULES) >= 4:
        del _RULES[next(iter(_RULES))]
    _RULES[id(settings)] = settings, valid
    return valid


def own_label(settings, context):
    label = f'T{context}-0'
    assert best.parse_label(settings, label) == ((), context)
    return label


INDEX = 'match-files.json'


def file_stem(label):
    """The name of a tactic's files. A label names every chosen option, so it can be too long for a path."""
    return 'm' + hashlib.sha256(label.encode('utf8')).hexdigest()[:16]


def index_files(directory, labels):
    """Record which tactic each file stem stands for, in a file a person can read."""
    path = directory / INDEX
    known = json.loads(path.read_text(encoding='utf8')) if path.exists() else {}
    new = {file_stem(label): label for label in labels if known.get(file_stem(label)) != label}
    for stem, label in new.items():
        if stem in known:
            raise ValueError('比赛文件名冲突，请新建实验')
    if new:
        known.update(new)
        pending = directory / (INDEX + '.pending')
        pending.write_text(json.dumps(known, indent=1, sort_keys=True), encoding='utf8')
        pending.replace(path)


def depths(settings=None):
    """The search depths on offer, as total matches, and the one chosen by default.

    With settings, also what each depth means for that selection: its search and proof
    matches, or that it is too small.
    """
    if settings is None:
        return list(best.BUDGETS), best.BUDGET_DEFAULT
    minimum, rows = best.minimum_budget(settings), []
    for budget in best.BUDGETS:
        row = {'budget': budget, 'available': budget >= minimum}
        if row['available']:
            sized = {**settings, 'budget': budget}
            best.make_plan(sized)
            # Figures only; the page shows the ones it knows.
            row.update(best.depth(sized))
        rows.append(row)
    return rows


def chosen_places(app, positions, team, kinds, phases, slots):
    """The places each player may move to, as {phase: {slot: places}}.

    A request gives {phase: {slot: places}}; there, a place the player cannot take in that
    phase is refused. The older {slot: places} means the same places in every phase, and
    leaves out those a phase does not allow.
    """
    def listed(chosen):
        places = {}
        for slot, ids in chosen.items():
            if (not isinstance(ids, list) or len(set(ids)) != len(ids)
                    or any(position not in app.POSITIONS or position == 'GK' for position in ids)):
                raise ValueError('请在球场上选择有效的位置')
            places[app.integer(int(slot) if str(slot).isdigit() else slot, 1, 10, '位置')] = ids
        return places

    if not positions or not all(isinstance(chosen, dict) for chosen in positions.values()):
        return dict.fromkeys(phases, listed(positions))
    found = {app.integer(int(phase) if str(phase).isdigit() else phase, 0, 1, '阶段'): listed(chosen)
             for phase, chosen in positions.items()}
    if 'position' in kinds:
        for phase, chosen in found.items():
            held = {cell['position']: slot for slot, cell in enumerate(team['phases'][phase])}
            for slot, ids in chosen.items():
                # Free, or held by a teammate who may move away; never the player's own place.
                if ids and (phase not in phases or slot not in slots or any(
                        position in held and (held[position] == slot or held[position] not in slots) for position in ids)):
                    raise ValueError(f'{"无球" if phase else "有球"}阶段有不可用的位置，请重新选择')
    return found


def plan(app, data, scenario, side, contexts):
    """Check the user's selection and size the experiment.

    Returns (settings, estimate). The settings have no plan when the selection cannot
    be run as it is; estimate['problem'] then says why.
    """
    budgets, default = depths()
    kinds, phases, slots = data.get('kinds'), data.get('phases'), data.get('slots', [])
    positions, budget = data.get('positions', {}), data.get('budget', default)
    if (not isinstance(kinds, list) or not kinds or set(kinds) - set(KINDS) or len(set(kinds)) != len(kinds)
            or not isinstance(phases, list) or not phases or not isinstance(slots, list)
            or not isinstance(positions, dict) or type(budget) is not int or budget not in budgets):
        raise ValueError('请选择要搜索的内容、阶段和球员')
    # The search is proven for roles; anything else has to be asked for as experimental.
    if set(kinds) - {'role'} and data.get('experimental') is not True:
        raise ValueError('角色以外的改动是实验性功能，请先勾选“实验性”')
    phases = sorted({app.integer(value, 0, 1, '阶段') for value in phases})
    slots = sorted({app.integer(value, 0, 10, '位置') for value in slots})
    places = chosen_places(app, positions, scenario['teams'][side], kinds, phases, slots)
    if set(kinds) - {'team'} and not slots:
        raise ValueError('请至少选择一名球员')
    if 'position' in kinds and not any(places.get(phase, {}).get(slot) for phase in phases for slot in slots):
        raise ValueError('请为至少一名球员选择可以改踢的位置')
    found = options(app, scenario, side, kinds, phases, slots, places if 'position' in kinds else {})
    if not found:
        raise ValueError('当前战术没有符合条件的候选项')
    settings = dict(kind='best', best=VERSION, duties=True, side=side, options=found, forbidden=[],
                    contexts=[None] * contexts, budget=budget, sd=best.SD, kinds=kinds, phases=phases, slots=slots,
                    tactic=own_tactic(app, scenario['teams'][side]), own=described(scenario['teams'][side]), design_key='estimate', seed_start=0, seed_step=1)
    estimate = dict(candidates=len(found), limit=best.MAX_OPTIONS, contexts=contexts, budgets=budgets,
                    default=default, budget=budget,
                    counts={kind: sum(option['kind'] == kind for option in found) for kind in ('cell', 'player', 'team')})
    if len(found) > best.MAX_OPTIONS:
        estimate['problem'] = f'可搜索的改动共 {len(found):,} 项，超过上限 {best.MAX_OPTIONS:,} 项；请减少球员、阶段、位置或类别'
        return settings, estimate
    settings['forbidden'] = forbidden_pairs(app, scenario['teams'][side], side, found)
    estimate.update(minimum=best.minimum_budget(settings), depths=depths(settings))
    if estimate['minimum'] > budgets[-1]:
        # Only the number of opponents, matchups and venues can ask for this much.
        estimate['problem'] = f'此选择至少需要 {estimate["minimum"]:,} 场，超过最大搜索深度；请减少对手、对阵方式或场地'
        return settings, estimate
    if budget < estimate['minimum']:
        # The planner asks more of a search of anything but roles, whatever its size.
        estimate['problem'] = (f'角色以外的改动至少需要 {estimate["minimum"]:,} 场；请选择更多场次' if set(kinds) - {'role'} else
                               f'此选择至少需要 {estimate["minimum"]:,} 场；请选择更多场次，或减少可搜索的改动')
        return settings, estimate
    made = best.make_plan(settings, rules(app, settings))
    _RULES.pop(id(settings), None)
    estimate.update(total=made['total'], search=made['search'], proof=made['proof'], looks=len(made['looks']),
                    smallest=best.depth(settings)['smallest'])
    return settings, estimate


def seeds(settings, bases, chosen):
    """Seeds of an experiment, never shared with another one.

    The proof must play fresh matches. With a fixed starting seed for every experiment, a
    tactic found by one experiment would meet, as the next one's own tactic, the very
    matches that made it look good. So the seeds follow from everything that defines the
    experiment: the user's seed, both teams as played, the changes, opponents, venues and
    depth. The result is saved with the experiment, so a resume plays the same matches.
    """
    text = json.dumps([chosen, settings['tactic'], settings['own'], settings['options'], settings['contexts'], settings['budget'], bases],
                      sort_keys=True, ensure_ascii=False)
    key = hashlib.sha256(text.encode('utf8')).hexdigest()
    return dict(seed_start=int(key[:8], 16), seed_step=2654435769, design_key=key[8:24])


def replan(app, settings):
    """The plan for the experiment as it will be saved: its real opponents, venues and seeds."""
    best.make_plan(settings, rules(app, settings))


def supported(settings):
    return settings.get('best') == VERSION


def digest(app, settings):
    return best.design_digest(settings, rules(app, settings))


def table(app, runs, settings):
    """The planner's table, with the final result once the experiment is done."""
    search, proof = best.split_runs(settings, runs)
    result = best.evaluate(settings, search, proof, rules(app, settings))
    if result['stage'] == 'done':
        result['result'] = best.report(settings, result)
    elif result['stage'] in ('proof', 'again') and result['proof']['look']:
        # What the experiment ends with if it stops here: the last completed check.
        result['stopped'] = best.report(settings, result, stopped=True)
    # The page counts matches as the other experiments do: this mode plays exactly its plan.
    result.update(at_most=result['total'], projected=result['total'])
    return result


def more(app, job, kind):
    """Add what the finished experiment offers: a further search or a second proof. The plan is not made again."""
    settings, saved = job['tactical_screen'], job.get('tactical_report')
    if role_duty.missing(settings):
        raise ValueError('此实验改变的角色在比赛中没有职责值，无法继续；请新建实验')
    # The finished experiment's saved table is enough to tell what may be added; working it out again
    # replays the whole search, and this is called while a request waits.
    if not isinstance(saved, dict) or saved.get('stage') != 'done':
        saved = table(app, job['runs'], settings)
    best.add(settings, saved, kind)


def stage_text(result):
    if result['stage'] == 'search':
        return f'搜索最佳战术 · 第 {result["round"]}/{result["rounds"]} 轮'
    if result['stage'] == 'again':
        return '再次验证：新战术对原战术'
    return '验证：新战术对原战术'



def found_scenario(app, settings, base, chosen):
    """A base scenario with the found tactic on the user's side, for export."""
    scenario = copy.deepcopy(base)
    build(app, settings, scenario['teams'][settings['side']], chosen)
    return scenario
