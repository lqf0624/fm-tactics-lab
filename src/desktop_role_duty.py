"""A role's own duty: the value the game writes beside that role in every tactic.

tactics_ui/role_duties.json holds the values and the kinds of source each was read from.
The page reads the same table from the catalogue (giveRole in app.js).
"""
import copy
import json
from pathlib import Path

DUTIES = {role: row['duty'] for role, row in json.loads(
    (Path(__file__).resolve().parent/'tactics_ui/role_duties.json').read_text(encoding='utf8')).items()}
UNKNOWN = '0'  # the game never writes it; used only for a role missing from the table


def of(role):
    return DUTIES.get(role, UNKNOWN)


def give(cell, role):
    """Change a cell's role together with its duty. Do this before instructions are reset or rules checked.

    A role that stays keeps its stored duty.
    """
    if role != cell['role']:
        cell.update(role=role, duty=of(role))


def unknown(scenarios, settings=None):
    """Roles that an experiment plays without a known duty, sorted."""
    roles = {cell['role'] for scenario in scenarios for team in scenario['teams']
             for cells in team['phases'] for cell in cells if cell['duty'] == UNKNOWN}
    for option in (settings or {}).get('options', ()):
        roles.add(option['cell']['role'] if option.get('cell') else option.get('role'))
    return sorted(role for role in roles if role and role not in DUTIES)


def missing(settings):
    """Whether an experiment made before duties were set played changed roles without them."""
    if 'best' in settings:
        return not settings.get('duties') and any(option['kind'] == 'cell' for option in settings['options'])
    return any(option.get('cell') and option['cell']['duty'] == UNKNOWN and option['cell']['role'] in DUTIES
               for option in settings.get('options', ()))


def _tactics(scenario):
    """Every tactic in a scenario with the side it plays on: both teams and the opponent mix."""
    pool = scenario.get('away_tactic_pool') or {}
    return [*enumerate(scenario['teams']), *((1, entry['tactic']) for entry in pool.get('entries', ()))]


def _has_unset(scenario):
    try:
        return any(str(cell.get('duty')) == UNKNOWN for _, tactic in _tactics(scenario)
                   for cells in tactic['phases'] for cell in cells)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False  # not a scenario; validation names the fault


def _correct_cell(app, side, phase, slot, cell):
    """Give a cell with duty 0 its role's own. Returns the instructions that duty rules out, or None if unchanged."""
    if cell['duty'] != UNKNOWN or cell['role'] not in DUTIES:
        return None
    cell['duty'] = DUTIES[cell['role']]
    checked = copy.deepcopy(cell)
    adjustments = app.tactical_analysis.reset_for_role(app, side, phase, slot, checked)
    if adjustments:
        cell.update(checked)
    return adjustments


def correct(app, data):
    """Correct the duty 0 that older versions of this app wrote on changed roles.

    For tactics that are loaded for editing, for a new experiment or for export, before their rules are checked.
    Never for the record of a finished experiment. Returns the scenario and what changed, or the same object and None.
    """
    plain = app.phase_inputs.unpack(data, app.CATALOG)
    if not _has_unset(plain):
        return data, None
    scenario = app.validate_scenario({**plain, 'rules': 'lab'})
    if plain.get('schema') == 3:
        scenario['rules'] = plain.get('rules')
    roles, instructions = [], []
    for number, (side, tactic) in enumerate(_tactics(scenario)):
        source = app.desktop_source_plans.baseline(app, tactic)
        for phase, cells in enumerate(tactic['phases']):
            for slot, cell in enumerate(cells):
                adjustments = _correct_cell(app, side, phase, slot, cell)
                if adjustments is not None:
                    place = f"{number}:{tactic.get('tactic_name', '')}:{phase}:{slot}:{cell['role']}"
                    roles.append(place)
                    instructions += [f'{place}:{label}' for label in adjustments]
        if source is not None:
            # The signed copy of an imported tactic is corrected alike, so the cell still counts as imported.
            source = copy.deepcopy(source)
            changed = [_correct_cell(app, side, phase, slot, cell)
                       for phase, cells in enumerate(source['phases']) for slot, cell in enumerate(cells)]
            if any(item is not None for item in changed):
                app.desktop_source_plans.sign_value(app, tactic, source)
    return scenario, {'roles': roles, 'instructions': instructions} if roles else None


def on_side(change, side):
    """What correct() changed in one team's own tactic, or None."""
    change = {key: [place for place in places if place.startswith(f'{side}:')] for key, places in (change or {}).items()}
    return change if change.get('roles') else None
