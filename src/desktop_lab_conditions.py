"""Player and opponent quality used by the lab experiments.

Automatic setup gives every player on a team the same attributes, and both
teams the same of everything that is not quality. Position familiarity is
always perfect in the lab, for teams used as edited as well.
"""
import copy

import fm27_profiles as profiles

# Average CA of the strongest eleven of real squads, and the uniform attribute
# (1-100) that the game's own CA formula rates at that CA.
LEVELS = {'world': dict(ca=169, attribute=71),   # Real Madrid, Arsenal, PSG
          'mid': dict(ca=138, attribute=63),     # mid-table Bundesliga and Serie A
          'second': dict(ca=119, attribute=59)}  # mid-table 2. Bundesliga and Serie B
TESTED = 'mid'
MATCHUPS = {'underdog': 'world', 'even': 'mid', 'favourite': 'second'}

FAMILIARITIES = 15
GK, SWEEPER = 0, 1  # the game does not use the sweeper position; real players have 1 there
# Eccentricity, TendencyToPunch, Dirtiness, InjuryProneness: not quality.
NEUTRAL_ATTRIBUTES, NEUTRAL_VALUE = (46, 48, 56, 63), 50
PROFILE = {'height_cm': 183, 'weight_kg': 77, 'age': 26,
           **dict.fromkeys(('professionalism', 'loyalty', 'sportsmanship', 'temperament', 'pressure',
                            'ambition', 'adaptability'), 12),
           'traits_low': 0, 'traits_high': 0,
           **dict.fromkeys(('home_reputation', 'current_reputation', 'world_reputation'), 6000),
           **profiles.CONTROLLED_START}
# Tactical execution, the app's own starting values.
NO_INSTRUCTION = {'press': 0, 'mark': 0, 'tackle': 0, 'foot': 0, 'personal': True}
EXECUTION = {'understanding': 70, 'buy_in': 70, 'opposition': 70}


def matchup_details(names):
    return [dict(id=name, tested_ca=LEVELS[TESTED]['ca'], opponent_ca=LEVELS[MATCHUPS[name]]['ca'])
            for name in names]


def set_player(player, keeper, level=None):
    """Perfect familiarity; with a level, also uniform attributes and profile.

    A goalkeeper familiarity of 20 makes an outfield player far worse, so
    outfield players keep 1 there.
    """
    attributes = player['attributes']
    attributes[:FAMILIARITIES] = [20 if index != SWEEPER and (index == GK) == keeper else 1
                                   for index in range(FAMILIARITIES)]
    if level is None:
        return
    quality = LEVELS[level]
    attributes[FAMILIARITIES:] = [quality['attribute']] * (len(attributes) - FAMILIARITIES)
    for index in NEUTRAL_ATTRIBUTES:
        attributes[index] = NEUTRAL_VALUE
    player['native_profile'] = {**PROFILE, 'current_ability': quality['ca']}


def goalkeepers(team, originals):
    """The starting goalkeeper and the substitutes who are goalkeepers.

    Substitutes are judged on their unedited familiarity where it is known,
    because a bulk edit can have given everyone the same goalkeeper value.
    """
    squad = {player['source_uid']: player['initial_attributes'] for player in team.get('squad', [])}
    best, spare = {team['lineup'][0]}, []
    for index, player in enumerate(team['players'][:team.get('roster_size', len(team['players']))]):
        if index in team['lineup']:
            continue
        uid = player.get('source_uid')
        original = originals[index]['attributes'] if uid is None else squad.get(uid)
        source = original or player['attributes']
        lead = source[GK] - max(source[GK + 1:FAMILIARITIES])
        if lead > 0:
            best.add(index)
        elif original is None and source[GK] >= 10:
            spare.append((-lead, index))
    if len(best) == 1 and spare:
        best.add(min(spare)[1])
    return best


def squad_order(team):
    """Player indexes as man-marking targets count them: starters first."""
    count = team.get('roster_size', len(team['players']))
    return team['lineup'] + [index for index in range(count) if index not in team['lineup']]


def limit_squad(teams, side, size):
    """Shorten a match squad, swapping any starter outside it with a kept substitute."""
    team, other = teams[side], teams[1 - side]
    free = [index for index in range(size) if index not in team['lineup']]
    moved, players, rows = {}, team['players'], other['opposition']['players']
    for old in team['lineup']:
        if old < size:
            continue
        new = free.pop()
        moved.update({old: new, new: old})
        a, b = players[old], players[new]
        players[old], players[new] = profiles.move(b, a['native_id']), profiles.move(a, b['native_id'])
        rows[old], rows[new] = rows[new], rows[old]
    before = squad_order(team)

    def renumber(values):
        return [moved.get(value, value) for value in values if moved.get(value, value) < size]
    team['lineup'] = renumber(team['lineup'])
    team['captains'] = renumber(team['captains'])
    team['takers'] = {key: renumber(values) for key, values in team['takers'].items()}
    priorities = team['setpieces']['role_priorities']
    team['setpieces']['role_priorities'] = {key: renumber(values) for key, values in priorities.items()}
    team['roster_size'] = size
    after = squad_order(team)
    for cells in other['phases']:
        for cell in cells:
            target = cell['target_player']
            if target == 255:
                continue
            player = before[target] if target < len(before) else size
            player = moved.get(player, player)
            if player < size:
                cell['target_player'] = after.index(player)
            else:
                cell['target_player'] = 255
                if cell['instructions']['14'] == 34:
                    cell['instructions']['14'] = 0


def with_tactic(scenario, reference):
    """The scenario with the reference's tactic for the home team, and nothing else from it.

    The tactic includes set pieces, takers, captains and opposition instructions.
    Player numbers in them move to whoever fills the same place here.
    """
    result, teams = copy.deepcopy(scenario), copy.deepcopy(reference['teams'])
    orders = []
    for index, team in enumerate(result['teams']):
        size = team.get('roster_size', len(team['players']))
        if size < teams[index].get('roster_size', len(teams[index]['players'])):
            limit_squad(teams, index, size)
        orders.append(dict(zip(squad_order(teams[index]), squad_order(team))))
    own, source = result['teams'][0], teams[0]

    def renumber(values):
        return [orders[0][value] for value in values if value in orders[0]]
    own.pop('native_source_plan', None)
    for key in ('tactic_name', 'mentality', 'instructions', 'native_extra_team_bits', 'phases', 'setpieces',
                'native_source_plan'):
        if key in source:
            own[key] = source[key]
    own['captains'] = renumber(source['captains'])
    own['takers'] = {key: renumber(values) for key, values in source['takers'].items()}
    priorities = own['setpieces']['role_priorities']
    own['setpieces']['role_priorities'] = {key: renumber(values) for key, values in priorities.items()}
    rows = [dict(NO_INSTRUCTION) for _ in own['opposition']['players']]
    for old, new in orders[1].items():
        rows[new] = source['opposition']['players'][old]
    own['opposition'] = {'players': rows, 'positions': source['opposition']['positions']}
    return result


def apply(scenario, side, originals, matchup=None, execution=False, limit=None, familiarity=True):
    """Set up both squads of a lab match in place. No matchup keeps the teams as edited.

    execution: whether this engine build accepts tactical execution values.
    limit: the most players per squad, when the teams swap venues.
    familiarity: whether teams used as edited get perfect position familiarity.
    """
    teams = scenario['teams']
    sizes = [team.get('roster_size', len(team['players'])) for team in teams]
    if matchup is not None:
        for key in ('save_player_state', 'save_morale_fallback', 'match_importance', 'experimental_execution'):
            scenario.pop(key, None)
        if execution:
            scenario['experimental_execution'] = [dict(EXECUTION), dict(EXECUTION)]
        sizes = [min(sizes)] * 2
    elif limit is not None:
        sizes = [min(size, limit) for size in sizes]
    for index, size in enumerate(sizes):
        if matchup is not None or size < teams[index].get('roster_size', len(teams[index]['players'])):
            limit_squad(teams, index, size)
    if 'save_player_state' in scenario:
        kept = {str(player.get('source_uid')) for team, size in zip(teams, sizes) for player in team['players'][:size]}
        scenario['save_player_state'] = {uid: state for uid, state in scenario['save_player_state'].items() if uid in kept}
    if matchup is None and not familiarity:
        return scenario
    for index, team in enumerate(teams):
        if matchup is not None:
            automatic_players(team, originals[index]['players'], TESTED if index == side else MATCHUPS[matchup])
            continue
        keepers = goalkeepers(team, originals[index]['players'])
        for number, player in enumerate(team['players']):
            set_player(player, number in keepers)
    return scenario


def automatic_players(team, original, level):
    """Identical players at a level, with exactly one substitute goalkeeper."""
    keepers = goalkeepers(team, original)
    team.pop('squad', None)
    bench = [player for player in range(team['roster_size']) if player not in team['lineup']]
    keepers = {team['lineup'][0], *([p for p in bench if p in keepers] or bench[::-1])[:1]}
    for number, player in enumerate(team['players']):
        set_player(player, number in keepers, level)


def automatic_opponent(scenario, originals):
    """Identical mid-level players for the away team only, no more than the home team has."""
    teams = scenario['teams']
    limit_squad(teams, 1, min(team.get('roster_size', len(team['players'])) for team in teams))
    automatic_players(teams[1], originals[1]['players'], TESTED)
    if 'save_player_state' in scenario:
        saved = scenario['save_player_state']
        kept = {str(player.get('source_uid')): side for side, team in enumerate(teams)
                for player in team['players'][:team.get('roster_size', len(team['players']))]}
        scenario['save_player_state'] = {
            uid: {key: PROFILE[key] for key in state if key in PROFILE} if kept[uid] else state
            for uid, state in saved.items() if uid in kept}
    return scenario
