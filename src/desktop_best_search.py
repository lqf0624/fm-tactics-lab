"""Search strategy of the "Find best tactic" mode. Replaceable: desktop_best_tactic
uses only the names below, and makes its one claim from fresh matches, so a
different search can change how good the tactic is but never whether the claim holds.

  VERSION                       raise it with any change that alters decisions
  minimum(settings)             fewest search matches that make sense; ValueError if the space is too large
  rounds(settings, matches)     sizes of the rounds, adding up to ``matches``
  first_rows(settings, size, valid)   match set-ups [(options, context), ...] of round 1; match i of the
                                round plays set-up i modulo their number
  learn(settings, matches, sizes, valid)   state after the finished rounds; ``matches`` is [(options, context, value), ...]
                                in playing order, ``sizes`` the sizes of those rounds. The state has
      rows(number, size)        set-ups of round ``number`` (2, 3, ...)
      best                      {'options': [...], 'gain', 'low', 'high'}: tactic to recommend, its
                                predicted gain over the user's own and a 95% range;
                                'changes' holds the same options grouped as the user should read them, [[option], [option, option], ...]:
                                two players who swap places are one change of two options
      support()                 [{'factor', 'option', 'support'}], one per setting
      noise                     spread of xG difference between like matches
  describe(settings, matches)   figures for the depth display

``options`` is a sorted tuple with at most one option per setting, and
valid(options) must be true. Standard library only; the same settings and matches must always
give the same answers: no clock, no global random state.

How it searches. A match teaches about every change in its tactic, so tactics mix
many changes. Effects are shared: the same role has one effect wherever and by whomever
it is played, the same player instruction likewise, plus a small part of its own for
each option. Position changes are judged by the shape they give (distance between a
player's two positions, centre-backs, height of the team), and at most MOVES players
move in one phase, because real matches showed that many moves together do far worse than their sum. Up to three did
no worse than their sum (720 matches from two starting tactics), so moves carry no further charge for being together.
Moves that need each other are proposed as one: swaps, and chains in which a player takes the place of one who moves on.
The user's own choices are usually right: changes are expected to cost a little on average, and how much is
learned from the matches. The recommended tactic is the one with the best cautious estimate, predicted gain minus
CAUTION standard errors (and PRICE for each change when more than roles is searched), so a change without support of its own is left out, and a strong
tactic may keep all its settings. Two players who swap places in one phase are one change throughout: proposed, judged,
paid for, removed and listed as one, with an effect of their own that all role choices for the two share. A few options may have a large effect of their own: the matches say which.
The predicted gain shown is a share of the search's own estimate, which is too high for the best of many candidates.

settings['start'] (optional) holds effects learned from earlier matches, {'role|0|Winger': [value, sd], ...}.
They are a starting point only: the search weighs "true as given", "half true" and "worthless" by how well
each explains the matches played, so a wrong table is dropped.
"""
import math
import random
from math import sumprod

VERSION = 11
SD = 1.32               # xG difference per match within a block
MAX_OPTIONS = 2500
FIRST = .4              # first round, as a share of the search
ROUND = 250             # least wanted size of a later round: each round waits for its slowest match
LATER = 3               # later rounds in a search of LATER_AT matches, and two more each time it doubles
LATER_AT = 2000
DISTINCT = 400          # distinct set-ups in one round; larger rounds repeat them
CHANGED = {'cell': .35, 'player': .12, 'team': .35, None: .4}   # chance that round 1 changes a setting
MOVES = 3               # players moved per phase in one tactic
CHAINS_TRIED = 8        # chains of two or three moves tried for a tactic
ADDED = 6               # single moves tried beside those it has
HONEST = .6             # share of a predicted gain that real runs confirmed
DOUBT = .2              # and the spread around it
CAUTION_WIDE = 1.       # when more than roles is searched: more options, more chances to be fooled
PRICE = .01             # xG each change must add, unless only roles are searched
WIDE_LEAST = 2000       # fewest search matches when more than roles is searched (a budget of 2,500)
CAUTION = .5            # standard errors a recommendation must be worth; the proof decides whether it holds
PAIRS_TRIED = 12
ROLES_TRIED = 6         # role choices tried for a pair in round 1
OUT_TRIED = 8           # changes given up in turn to make room for a better one
DRAWS = 100             # tactics drawn to say how sure each setting is; fewer in a large space
SINGLES = 150           # options that get a part of their own beside the shared effects: those a first fit finds most promising
MANY = 400              # with more options, fewer tactics are drawn, to save time
RARE = .03              # share of options whose own part is large (BIG) instead of usual; the matches tell which (0 = off)
BIG = .15
JOINT = .3              # share of round 1 tactics with one pair of changes that belong together; each sort of pair gets an equal part
# Typical size (SD) of each kind of effect on real matches.
SIZE = {'role': .04, 'place': .08, 'swap': .16, 'team': .015, 'mentality': .07, 'player': .008, 'own': .02, 'alone': .045,
        'distance': .5, 'backs': .5, 'height': .5, 'strikers': .15, 'count': .015, 'small': .004}
OWN = {'team': .4, 'player': .4}   # the part particular to one option, and the chance of a large one, for instructions: shares of those for roles
USUAL = {'count': -.015, 'small': -.002}    # average cost of a change of role or position, and of an instruction
# A swap: two players each leave a place and take one, four parts of the size of 'place', so twice its spread.
SCALES = (.6, 1., 1.7)  # the matches decide whether effects are smaller or larger than usual
TRUST = {1.: .6, .5: .3, 0.: .1}    # and how far a table of earlier effects can be trusted; the chances before the first match
PLACES = {'GK': (50, 92), 'DR': (86, 76), 'DL': (14, 76), 'DC': (50, 78), 'DCR': (67, 78), 'DCL': (33, 78), 'WBR':
          (91, 62), 'WBL': (9, 62), 'DMC': (50, 61), 'DMR': (67, 61), 'DML': (33, 61), 'MR': (89, 45), 'ML': (11, 45), 'MC':
          (50, 45), 'MCR': (67, 45), 'MCL': (33, 45), 'AMR': (88, 28), 'AML': (12, 28), 'AMC': (50, 28), 'AMCR': (67, 28),
          'AMCL': (33, 28), 'ST': (50, 12), 'STR': (67, 12), 'STL': (33, 12)}   # on the pitch, per cent


def factor_groups(options):
    groups = {}
    for index, option in enumerate(options):
        groups.setdefault(option['factor'], []).append(index)
    return list(groups.values())


def _wide(settings):
    """Whether anything but roles is searched: positions, instructions or mentality."""
    cells = (settings.get('own') or {}).get('cells')
    return any(o.get('kind', 'cell') != 'cell' or cells and cells[o['phase']][o['slot']][0] != o['position']
               for o in settings['options'])


def minimum(settings):
    options = settings['options']
    if len(options) > MAX_OPTIONS:
        raise ValueError(f'at most {MAX_OPTIONS} options can be searched, {len(options)} are selected')
    if _wide(settings):
        return max(WIDE_LEAST, 2 * len(factor_groups(options)))
    if settings.get('start'):
        return max(240, 20 * len(settings['contexts']))
    return max(360, 30 * len(settings['contexts']), 2 * len(factor_groups(options)))


def rounds(settings, matches):
    most = LATER + round(2 * math.log2(matches / LATER_AT))
    count = max(2, min(most, round(matches * (1 - FIRST) / ROUND)))
    later = int(matches * (1 - FIRST) / count)
    return [matches - count * later] + [later] * count


def describe(settings, matches):
    """Search only: how often an average option is played, and in how many steps the search narrows down."""
    chance = [CHANGED.get(settings['options'][group[0]].get('kind'), .4) / len(group)
              for group in factor_groups(settings['options']) for _ in group]
    return dict(tries=round(rounds(settings, matches)[0] * sum(chance) / max(1, len(chance))),
                refinements=len(rounds(settings, matches)) - 1)


def _group(option):
    """Number of the instruction: the app calls it group_id and keeps a label in 'group'."""
    return option['group_id'] if option.get('group_id') is not None else option['group']


def _line(position):
    return position if position in ('GK', 'DC', 'DMC', 'MC', 'AMC', 'ST') else position.rstrip('LR')


class _Space:
    """What each option changes, as features shared between options."""

    def __init__(self, settings):
        self.options, self.own = settings['options'], settings.get('own')
        self.groups = factor_groups(self.options)
        self.factor = {o: place for place, group in enumerate(self.groups) for o in group}
        self.wide = _wide(settings)
        self.price, self.caution = (PRICE, CAUTION_WIDE) if self.wide else (0., CAUTION)
        self.names, self.index = [], {}
        self.banned, self.partners = {}, {}
        for a, b in settings.get('forbidden') or ():
            self.banned.setdefault(a, set()).add(b)
            self.banned.setdefault(b, set()).add(a)
        self.moves = [False] * len(self.options)
        self.shapes = {}    # moves of a tactic: what they do to its shape, for vector()
        self.parts = [self._features(o, option) for o, option in enumerate(self.options)]
        self.goes = {}      # phase: {player: {new place: options, one for each role}}
        for o, option in enumerate(self.options):
            if self.moves[o]:
                self.goes.setdefault(option['phase'], {}).setdefault(option['slot'], {}).setdefault(option['position'], []).append(o)
        if any(self.moves):
            self.places = [[cell[0] for cell in cells] for cells in self.own['cells']]
            self.shape_own = self._shape(self.places)
            for name in self.shape_own:
                self._name(name)
            offered = {(o['phase'], o['slot'], o['position']) for o, moves in zip(self.options, self.moves) if moves}
            for phase, slot, place in sorted(offered):
                other = self.places[phase].index(place) if place in self.places[phase] else -1
                if slot < other and (phase, other, self.places[phase][slot]) in offered:
                    self._name(f'swap|{phase}|{slot}|{other}')

    def pairs(self, valid):
        """Pairs of changes worth proposing as one: [(option, option, distance)].

        A change the rules refuse alone, with one that makes it valid: a move with another player's new role,
        an instruction with a new role for its player, two players who swap places. And one player moved in both
        phases, where the distance between his places is less than the two moves would each be charged for.
        """
        cells, found, there = {}, [], {}
        for o, option in enumerate(self.options):
            if option.get('kind') == 'cell':
                cells.setdefault(option['phase'], []).append(o)
                if self.moves[o]:
                    there.setdefault((option['phase'], option['slot'], option['position']), []).append(o)
        for o, option in enumerate(self.options):
            kind = option.get('kind')
            if kind == 'cell' and self.moves[o]:
                phase, slot = option['phase'], option['slot']
                own = self.places[phase]
                if option['position'] in own:
                    other = own.index(option['position'])
                    if slot < other:
                        found += [(o, q, 0.) for q in there.get((phase, other, own[slot]), ()) if valid(tuple(sorted((o, q))))]
                elif not valid((o,)):
                    found += [(o, q, 0.) for q in cells[option['phase']] if not self.moves[q]
                              and self.options[q]['slot'] != option['slot'] and valid(tuple(sorted((o, q))))]
                if phase == 0:
                    first, second, here = PLACES[own[slot]], PLACES[self.places[1][slot]], PLACES[option['position']]
                    for (ph, i, place), others in there.items():
                        if ph == 1 and i == slot:
                            saved = (math.dist(here, PLACES[place]) + math.dist(first, second)
                                     - math.dist(here, second) - math.dist(first, PLACES[place])) / 100
                            if saved < 0:
                                found += [(o, q, saved) for q in others]
            elif kind == 'player' and not valid((o,)):
                found += [(o, q, 0.) for q in cells.get(option['phase'], ()) if not self.moves[q]
                          and self.options[q]['slot'] == option['slot'] and valid(tuple(sorted((o, q))))]
        for o, q, _ in found:
            if not self.moves[q]:
                self.partners.setdefault(o, set()).add(q)
        for o, moves in enumerate(self.moves):
            if moves and self.options[o]['position'] in self.places[self.options[o]['phase']]:
                self.partners[o] = self.leaving(o)
        return found

    def leaving(self, o):
        """The moves of the team-mate whose place this move takes; none if the place is free."""
        option = self.options[o]
        own = self.places[option['phase']]
        if option['position'] not in own:
            return set()
        there = self.goes[option['phase']].get(own.index(option['position']), {})
        return {q for alike in there.values() for q in alike}

    def chain(self, rng):
        """A random chain: a player takes the place of a team-mate, who moves on, up to MOVES players, or round in a ring of three; or None."""
        phase = rng.choice(sorted(self.goes))
        goes, own = self.goes[phase], self.places[phase]
        slot = rng.choice(sorted(goes))
        row, moved = [], []
        while len(row) < MOVES:
            moved.append(slot)
            on = [p for p in sorted(goes.get(slot, ())) if p in own and own.index(p) not in moved] if len(row) < MOVES - 1 else []
            free = [p for p in sorted(goes.get(slot, ())) if p not in own or len(row) > 1 and own.index(p) == moved[0]] if row else []
            if not on and not free:
                return None
            ends = not on or bool(free) and rng.random() < .5
            place = rng.choice(free if ends else on)
            row.append(rng.choice(goes[slot][place]))
            if ends:
                return tuple(row)
            slot = own.index(place)
        return None

    def swap(self, a, b):
        """Two players of one phase who take each other's places?"""
        a, b = self.options[a], self.options[b]
        return (a.get('kind') == b.get('kind') == 'cell' and a['phase'] == b['phase'] and a['slot'] != b['slot']
                and a['position'] == self.places[a['phase']][b['slot']] and b['position'] == self.places[a['phase']][a['slot']])

    def sort(self, pair):
        """What a pair does on the pitch, whatever the roles: (sort of pair, players and places)."""
        a, b = (self.options[o] for o in pair)
        if self.swap(*pair):
            return 'swap', (a['phase'], *sorted((a['slot'], b['slot'])))
        if self.moves[pair[0]] and self.moves[pair[1]]:
            return 'both', (a['slot'], a['position'], b['position'])
        return 'needs', pair[0]

    def changes(self, row):
        """The options of a tactic grouped into changes: [(option,), (option, option), ...]."""
        found, moved = [], [o for o in row if self.moves[o]]
        for o in row:
            other = next((q for q in moved if self.moves[o] and self.swap(o, q)), None)
            if other is None:
                found.append((o,))
            elif o < other:
                found.append((o, other))
        return found

    def hopeless(self, option, others):
        """Cannot be valid beside these: a forbidden pair, or none of the changes it needs. Saves asking the app."""
        if not self.banned.get(option, set()).isdisjoint(others):
            return True
        if option not in self.partners or not self.partners[option].isdisjoint(others):
            return False
        # Another move may also bring the shape that a role needs, but never a free place.
        phase = self.options[option]['phase']
        return (self.moves[option] and self.options[option]['position'] in self.places[phase]
                or not any(self.moves[o] and self.options[o]['phase'] == phase for o in others))

    def join(self, row, pair, others=False):
        """The tactic with both changes of a pair, instead of what stands in their way: other moves, and what the rules forbid beside them.
        ``others``: other moves may stay."""
        factors, moving = {self.factor[o] for o in pair}, {self.options[o]['phase'] for o in pair if self.moves[o]}
        return tuple(sorted([o for o in row if self.factor[o] not in factors and self.banned.get(o, set()).isdisjoint(pair)
                             and (others or not (self.moves[o] and self.options[o]['phase'] in moving))] + list(pair)))

    def size(self, name):
        """Typical size of a feature's effect."""
        kind, *rest = name.split('|')
        return SIZE[kind] * (OWN.get(self.options[int(rest[0])].get('kind'), 1.) if kind == 'own' else 1.)

    def rare(self, name):
        kind, option, *_ = name.split('|')
        return RARE * (OWN.get(self.options[int(option)].get('kind'), 1.) if kind != 'swap' else 1.)

    def _name(self, name):
        if name not in self.index:
            self.index[name] = len(self.names)
            self.names.append(name)
        return self.index[name]

    def _features(self, o, option):
        kind, found = option.get('kind'), []
        if kind == 'cell' and self.own:
            phase, slot = option['phase'], option['slot']
            place, role = self.own['cells'][phase][slot]
            self.moves[o] = option['position'] != place
            if option['role'] != role:
                found += [(f'role|{phase}|{option["role"]}', 1.), (f'role|{phase}|{role}', -1.)]
            if self.moves[o] and _line(option['position']) != _line(place):
                found += [(f'place|{phase}|{_line(option["position"])}', 1.), (f'place|{phase}|{_line(place)}', -1.)]
        elif kind == 'team' and self.own:
            group = _group(option)
            if group == 'mentality':
                found += [(f'mentality|{option["value"]}', 1.), (f'mentality|{self.own["mentality"]}', -1.)]
            else:
                found.append((f'team|{group}|{option["value"]}', 1.))
                before = self.own['team'].get(str(group), self.own['team'].get(group))
                if before is not None:
                    found.append((f'team|{group}|{before}', -1.))
        elif kind == 'player' and self.own:
            phase, group = option['phase'], _group(option)
            cell = self.own['player'][phase][option['slot']]
            found += [(f'player|{phase}|{group}|{option["value"]}', 1.),
                      (f'player|{phase}|{group}|{cell.get(str(group), cell.get(group, 0))}', -1.)]
        known = bool(found) or self.moves[o]
        found.append(('small|' + kind if kind in ('team', 'player') else 'count|', 1.))
        found.append((f'{"own" if known else "alone"}|{o}', 1.))
        return [(self._name(name), value) for name, value in found]

    def keep(self, wanted):
        """Forget all features but these (indexes, ascending)."""
        place = {old: new for new, old in enumerate(wanted)}
        self.names = [self.names[old] for old in wanted]
        self.index = {name: new for new, name in enumerate(self.names)}
        self.parts = [[(place[name], x) for name, x in part if name in place] for part in self.parts]
        self.shapes = {}

    def _shape(self, places):
        ins, out = places
        spots = [[PLACES[p] for p in phase] for phase in places]
        backs = [max(0, 3 - sum(p in ('DC', 'DCR', 'DCL') for p in phase)) for phase in places]
        return {'distance|': sum(math.dist(a, b) for a, b in zip(*spots)) / 100, 'backs|0': backs[0], 'backs|1': backs[1],
                'height|0': sum(y for _, y in spots[0]) / 110, 'height|1': sum(y for _, y in spots[1]) / 110,
                'strikers|0': sum(p[:2] == 'ST' for p in ins), 'strikers|1': sum(p[:2] == 'ST' for p in out)}

    def vector(self, row):
        """Sparse features of a tactic: {feature: value}."""
        total = {}
        for o in row:
            for name, value in self.parts[o]:
                total[name] = total.get(name, 0.) + value
        moved = tuple([o for o in row if self.moves[o]])
        if moved:
            shape = self.shapes.get(moved)
            if shape is None:
                shape = self.shapes[moved] = self._moved(moved)
            total.update(shape[0])
            if shape[1]:
                total[self.index['count|']] -= shape[1]
        return {name: value for name, value in total.items() if value}

    def _moved(self, moved):
        """([(feature, value)] of the shape these moves make, how many of them are swaps)."""
        places = [list(phase) for phase in self.places]
        for o in moved:
            option = self.options[o]
            places[option['phase']][option['slot']] = option['position']
        found = [(self.index[name], float(value - self.shape_own[name]))
                 for name, value in self._shape(places).items() if value != self.shape_own[name]]
        swaps = [change for change in self.changes(moved) if len(change) == 2]
        for change in swaps:
            first, second = sorted(self.options[o]['slot'] for o in change)
            found.append((self.index[f"swap|{self.options[change[0]]['phase']}|{first}|{second}"], 1.))
        return found, float(len(swaps))

    def crowded(self, row):
        """More players moved in one phase than allowed?"""
        moved = {}
        for o in row:
            if self.moves[o]:
                moved.setdefault(self.options[o]['phase'], []).append(o)
        return any(len(m) > MOVES and not (len(m) == 2 and self.swap(*m)) for m in moved.values())

    def without(self, row):
        """Moves that may be taken back together: one, two, or three of one phase."""
        moved = [o for o in row if self.moves[o]]
        out = [(a, b) for i, a in enumerate(moved) for b in moved[i + 1:]]
        for phase in self.goes:
            here = [o for o in moved if self.options[o]['phase'] == phase]
            if len(here) > 2:
                out.append(tuple(here))
        return out


def _assemble(space, wishes, valid):
    """Valid tactic from wishes, most wanted setting first, each a list of options from best to worst."""
    row, moving = (), []

    def fits(options):
        return not space.crowded(options) and valid(options)

    def add(options):
        nonlocal row
        trial = tuple(sorted(row + tuple(options)))
        if fits(trial):
            row = trial
        elif len(options) > 1:
            add(options[:len(options) // 2])
            add(options[len(options) // 2:])
    first = []
    for wanted in wishes:
        phase = space.options[wanted[0]].get('phase') if space.moves[wanted[0]] else None
        if (phase is None or moving.count(phase) < MOVES) and not space.hopeless(wanted[0], first):
            first.append(wanted[0])
            if phase is not None:
                moving.append(phase)
    if first:
        add(first)
    for _ in range(2):
        before = row
        for wanted in wishes:
            held = next((o for o in wanted if o in row), None)
            rest = tuple(o for o in row if o != held)
            for option in wanted:
                if option == held:
                    break
                trial = tuple(sorted(rest + (option,)))
                if not space.hopeless(option, rest) and fits(trial):
                    row = trial
                    break
        if row == before:
            break
    return row


def _with_contexts(rng, rows, settings):
    contexts = [i % len(settings['contexts']) for i in range(len(rows))]
    rng.shuffle(contexts)
    return list(zip(rows, contexts))


def first_rows(settings, size, valid):
    """Light random mixes, or with a table of earlier effects tactics that it finds plausible."""
    if settings.get('start') and settings.get('own'):
        return learn(settings, [], [], valid).rows(1, size)
    rng, space = random.Random(f'{settings["design_key"]}/best/1'), _Space(settings)
    rows, count = [], min(size, 500)
    pairs = {}
    for a, b, _ in space.pairs(valid):
        sort, what = space.sort((a, b))
        pairs.setdefault(sort, {}).setdefault(what, []).append((a, b))
    pairs = [list(alike.values()) for alike in pairs.values()]      # a sort, then what it does, then its roles
    for alike in pairs:
        rng.shuffle(alike)
    if MOVES > 1 and any(space.leaving(o) for o, moves in enumerate(space.moves) if moves):
        pairs.append(None)      # chains, drawn as they are needed
    turn = 0
    columns = []
    for group in space.groups:
        chance = CHANGED.get(space.options[group[0]].get('kind'), .4)
        stay = [o for o in group if not space.moves[o]]
        move = [o for o in group if space.moves[o]]
        each = round(chance * count)
        column = [rng.choice(move) if move and (not stay or rng.random() < .15) else stay[i % len(stay)] for i in range(each)]
        column += [None] * (count - len(column))
        rng.shuffle(column)
        columns.append(column)
    for cells in zip(*columns):
        cells = [o for o in cells if o is not None]
        rng.shuffle(cells)
        row = _assemble(space, [[o] for o in cells], valid)
        if pairs and rng.random() < JOINT:
            # In turn, so that every pair is played before any is played again; other roles if the first do not fit.
            alike = pairs[turn % len(pairs)]
            if alike is None:
                tried = [chain for chain in (space.chain(rng) for _ in range(5 * ROLES_TRIED)) if chain]
            else:
                roles = alike[turn // len(pairs) % len(alike)]
                tried = rng.sample(roles, min(len(roles), ROLES_TRIED))
            turn += 1
            for pair in tried:
                joined = space.join(row, pair)
                if not space.crowded(joined) and valid(joined):
                    row = joined
                    break
        rows.append(row)
    return _with_contexts(rng, rows, settings)


class learn:
    """Bayesian regression of xG difference on blocks and shared features."""

    def __init__(self, settings, matches, sizes, valid):
        self.settings, self.valid, self.number = settings, valid, len(sizes)
        self.space = space = _Space(settings)
        self.blocks = blocks = len(settings['contexts'])
        self.pairs = space.pairs(valid)
        self.size = size = blocks + len(space.names)
        start = settings.get('start') or {}
        usual, spread, told = [0.] * blocks, [10.] * blocks, [False] * blocks
        for name in space.names:
            kind = name.split('|')[0]
            known = start.get(name) if kind not in ('own', 'alone', 'swap') else None
            told.append(bool(known))
            usual.append(known[0] if known else USUAL.get(kind, 0.))
            spread.append(max(known[1], 1e-3) if known else space.size(name))
        self.usual = usual
        gram, right, total = [[0.] * size for _ in range(size)], [0.] * size, 0.
        groups = {}
        for row, context, value in matches:
            cells = groups.setdefault(row, {}).setdefault(context, [0, 0.])
            cells[0] += 1
            cells[1] += value
            total += value * value
        for row, cells in groups.items():
            found = [(blocks + name, x) for name, x in space.vector(row).items()]
            for context, (count, result) in cells.items():
                gram[context][context] += count
                right[context] += result
                for a, x in found:
                    gram[context][a] += count * x
                    gram[a][context] += count * x
            count, result = sum(c for c, _ in cells.values()), sum(r for _, r in cells.values())
            for a, x in found:
                right[a] += x * result
                line, x = gram[a], x * count
                for b, z in found:
                    line[b] += x * z
        kept = self._promising(gram, right, usual, spread)
        if kept:
            space.keep([i - blocks for i in kept if i >= blocks])
            gram, right = [[gram[a][b] for b in kept] for a in kept], [right[a] for a in kept]
            usual, spread, told = ([values[i] for i in kept] for values in (usual, spread, told))
            self.usual, self.size = usual, len(kept)
            size = len(kept)
        # What every tactic drawn asks for again, worked out once; the features no longer change.
        self.single = [tuple(space.vector((o,)).items()) if moves else space.parts[o] for o, moves in enumerate(space.moves)]
        self.sorts = [space.sort(pair[:2]) for pair in self.pairs]
        self.whole = [tuple(space.vector(tuple(sorted(pair[:2]))).items()) if sort[0] == 'swap' else ()
                      for pair, sort in zip(self.pairs, self.sorts)]
        self.parts, scores = [], []
        for trust in (TRUST if any(told) else {1.: 1.}):
            for scale in SCALES:
                sizes_, centre = [], []
                for i in range(size):
                    if told[i]:
                        free = space.size(space.names[i - blocks])
                        sizes_.append(math.sqrt(trust * spread[i] ** 2 + (1 - trust) * (free * scale) ** 2))
                        centre.append(trust * usual[i])
                    else:
                        kind = '' if i < blocks else space.names[i - blocks].split('|')[0]
                        sizes_.append(spread[i] * (1. if kind in ('', 'count', 'small') else scale))
                        centre.append(usual[i])
                # In units of the prior: value = centre + size * u, u ~ N(0, 1).
                moved = [right[i] - sumprod(gram[i], centre) for i in range(size)]
                rest = total - 2 * sumprod(right, centre) + sumprod(centre, [sumprod(line, centre) for line in gram])
                ratio = 1 / SD ** 2
                single = [i for i in range(blocks, size) if space.names[i - blocks].split('|')[0] in ('own', 'alone', 'swap')]
                first = list(sizes_)
                for step in range(3 if RARE and single and matches else 1):
                    if step:
                        for i in single:
                            sizes_[i] = math.sqrt(first[i] ** 2 + BIG ** 2 * _large(lower, mean[i], sizes_[i], first[i], i, space.rare(space.names[i - blocks])))
                    lower = _cholesky(gram, sizes_, ratio)
                    target = [s * m * ratio for s, m in zip(sizes_, moved)]
                    half = _forward(lower, target)
                    mean = _back(lower, half)
                fit = sumprod(half, half)
                variance = 1.
                if len(matches) > blocks + 1:
                    variance = max(.5, min(2., (rest * ratio - fit + 60) / (len(matches) - blocks + 60)))
                scores.append(.5 * fit - .5 * rest * ratio - sum(math.log(lower[i][i]) for i in range(size))
                              - .5 * (math.log(scale) / .7) ** 2 + math.log((TRUST if any(told) else {1.: 1.})[trust]))
                self.parts.append((lower, [c + s * m for c, s, m in zip(centre, sizes_, mean)], sizes_, variance))
        weights = [math.exp(score - max(scores)) for score in scores]
        self.weights = [w / sum(weights) for w in weights]
        # Parts that hardly matter only cost time.
        keep = [i for i, w in enumerate(self.weights) if w > .02]
        self.parts, self.weights = [self.parts[i] for i in keep], [self.weights[i] for i in keep]
        self.weights = [w / sum(self.weights) for w in self.weights]
        self.effects = [sum(w * part[1][i] for w, part in zip(self.weights, self.parts)) for i in range(size)]
        self.noise = SD * math.sqrt(sum(w * part[3] for w, part in zip(self.weights, self.parts)))
        self._pieces, self._columns, self._products = {}, [{} for _ in self.parts], [{} for _ in self.parts]
        chosen = self._cautious(self._pick(self.effects))
        gain, error = self._gain([chosen])[0]
        if chosen:
            gain, error = HONEST * gain, math.hypot(HONEST * error, DOUBT)
        self.best = dict(options=list(chosen), changes=[list(c) for c in space.changes(chosen)], gain=gain, low=gain - 1.96 * error, high=gain + 1.96 * error)

    def _promising(self, gram, right, usual, spread):
        """Features to keep when many options would get a part of their own; None keeps all."""
        single = [i for i in range(self.blocks, self.size) if self.space.names[i - self.blocks].startswith(('own|', 'alone|'))]
        if len(single) <= SINGLES:
            return None
        others = sorted(set(range(self.size)) - set(single))
        centre, ratio = [usual[i] for i in others], 1 / SD ** 2
        inner, sizes = [[gram[a][b] for b in others] for a in others], [spread[i] for i in others]
        lower = _cholesky(inner, sizes, ratio)
        moved = [s * (right[a] - sumprod(line, centre)) * ratio for s, a, line in zip(sizes, others, inner)]
        mean = [c + s * u for c, s, u in zip(centre, sizes, _back(lower, _forward(lower, moved)))]
        scores = {}
        for i in single:
            spare = gram[i][i] - sum(gram[i][c] ** 2 / gram[c][c] for c in range(self.blocks) if gram[c][c])
            left = right[i] - sumprod([gram[i][b] for b in others], mean)
            scores[i] = left / math.sqrt(spare) if spare > 1e-9 else -math.inf
        return sorted(others + sorted(single, key=lambda i: (-scores[i], i))[:SINGLES])

    def rows(self, number, size):
        rng = random.Random(f'{self.settings["design_key"]}/best/{number}')
        distinct = DISTINCT if len(self.space.options) <= MANY else DISTINCT // 4
        rows = [self._pick(self._draw(rng)) for _ in range(min(size, distinct))]
        return _with_contexts(rng, rows, self.settings)

    def support(self):
        """How often each choice of the best tactic wins its setting among plausible effects."""
        rng = random.Random(f'{self.settings["design_key"]}/support/{self.number}')
        best = set(self.best['options'])
        groups = self.space.groups
        choices = [next((o for o in group if o in best), None) for group in groups]
        counts = [0] * len(choices)
        draws = DRAWS if len(self.space.options) <= MANY else DRAWS // 4
        for _ in range(draws):
            drawn = {self.space.factor[o]: o for o in self._pick(self._draw(rng))}
            for place, choice in enumerate(choices):
                counts[place] += drawn.get(place) == choice
        return [dict(factor=self.settings['options'][group[0]]['factor'], option=choice, support=count / draws)
                for group, choice, count in zip(groups, choices, counts)]

    def _draw(self, rng):
        lower, mean, sizes, variance = self.parts[rng.choices(range(len(self.parts)), self.weights)[0]]
        shift, spread = _back(lower, [rng.gauss(0., 1.) for _ in range(self.size)]), math.sqrt(variance)
        return [m + spread * s * z for m, s, z in zip(mean, sizes, shift)]

    def _pick(self, effects):
        """Best valid tactic for these feature effects."""
        space, base = self.space, self.blocks
        own = effects[base:]
        worth = [sum([own[name] * x for name, x in found]) for found in self.single]
        wishes = [sorted((o for o in group if worth[o] > 0), key=lambda o: (-worth[o], o))
                  for group in space.groups]
        wishes = sorted((w for w in wishes if w), key=lambda w: (-worth[w[0]], w[0]))
        row = self._exchange(_assemble(space, wishes, self.valid), wishes, worth)
        if not self.pairs:
            return row
        far = effects[base + space.index['distance|']] if 'distance|' in space.index else 0.
        value = lambda options: sum([own[name] * x for name, x in space.vector(options).items()])
        joint = {}      # the best roles for each thing a pair may do; a swap is judged as a whole, for its halves mislead
        for i, (a, b, saved) in enumerate(self.pairs):
            sort = self.sorts[i]
            gain = sum([own[name] * x for name, x in self.whole[i]]) if sort[0] == 'swap' else worth[a] + worth[b] + far * saved
            if gain > 0 and (sort not in joint or gain > joint[sort][0]):
                joint[sort] = gain, -i
        scored = sorted(joint.values(), reverse=True)[:PAIRS_TRIED]
        groups = [self.pairs[-i][:2] for _, i in scored]
        if MOVES > 1 and any(space.moves):
            groups += self._chains(effects, worth)
        best = value(row)
        for group in groups:
            for others in (True, False) if MOVES > 1 else (False,):
                joined = space.join(row, group, others)
                if joined != row and not space.crowded(joined) and self.valid(joined):
                    worthy = value(joined)
                    if worthy > best:
                        row, best = joined, worthy
        return self._settle(row, best, value, worth) if MOVES > 1 and any(space.moves) else row

    def _chains(self, effects, worth):
        """The most promising chains, each player with his best role. The number of centre-backs is judged for the whole chain."""
        space, found = self.space, []
        for phase, goes in space.goes.items():
            own = space.places[phase]
            back = [p in ('DC', 'DCR', 'DCL') for p in own]
            each = effects[self.blocks + space.index[f'backs|{phase}']]
            short = max(0, 3 - sum(back))
            step, ends = {}, {}
            for slot, places in goes.items():
                for place, alike in places.items():
                    o = max(alike, key=lambda o: (worth[o], -o))
                    more = (place in ('DC', 'DCR', 'DCL')) - back[slot]
                    move = worth[o] - each * (max(0, 3 - sum(back) - more) - short), more, o
                    if place in own:
                        step[slot, own.index(place)] = move
                    else:
                        old = ends.setdefault(slot, {}).get(more)
                        if old is None or move[0] > old[0]:
                            ends[slot][more] = move
            def add(*moves):
                gain = sum(m[0] for m in moves) + each * (max(0, 3 - sum(back) - sum(m[1] for m in moves)) - short)
                if gain > 0:
                    found.append((gain, tuple(m[2] for m in moves)))
            for (a, b), first in step.items():
                for last in ends.get(b, {}).values():
                    add(first, last)
                for c in range(len(own)) if MOVES > 2 else ():
                    if c != a and (b, c) in step:
                        for last in ends.get(c, {}).values():
                            add(first, step[b, c], last)
                        if a < b and a < c and (c, a) in step:
                            add(first, step[b, c], step[c, a])
        found.sort(key=lambda f: (-f[0], f[1]))
        return [group for _, group in found[:CHAINS_TRIED]]

    def _settle(self, row, best, value, worth):
        """Judge the moves of a tactic together: take back or add moves while that helps."""
        space, places = self.space, {}
        for o, moves in enumerate(space.moves):
            if moves and worth[o] > 0 and o not in self.space.partners:
                key = tuple(space.options[o][k] for k in ('phase', 'slot', 'position'))
                if key not in places or worth[o] > worth[places[key]]:
                    places[key] = o
        single = sorted(places.values(), key=lambda o: (-worth[o], o))[:ADDED]
        for _ in range(2 * MOVES):
            outs = [(o,) for o in row if space.moves[o]] + space.without(row)
            trials = [tuple(o for o in row if o not in out) for out in outs] + [space.join(row, (o,), True) for o in single if o not in row]
            better = [(gain, -i) for i, gain in enumerate(value(t) for t in trials) if gain > best + 1e-9]
            found = next((i for i in (-i for _, i in sorted(better, reverse=True))
                          if not space.crowded(trials[i]) and self.valid(trials[i])), None)
            if found is None:
                break
            row = trials[found]
            best = value(row)
        return row

    def _exchange(self, row, wishes, worth):
        """Bring in a better option that was shut out, by giving up the least valuable change in its way."""
        for _ in range(3):
            before = row
            for wanted in wishes:
                place = self.space.factor[wanted[0]]
                held = next((o for o in row if self.space.factor[o] == place), None)
                for option in wanted:
                    if option == held or (held is not None and worth[option] <= worth[held]):
                        break
                    rest = [o for o in row if o != held]
                    spare = worth[option] - (worth[held] if held is not None else 0.)
                    outs = sorted([(worth[o], o) for o in rest if worth[o] < spare])[:OUT_TRIED - 1]
                    trials = [rest] + [[o for o in rest if o != out] for _, out in outs]
                    found = next((trial for trial in (tuple(sorted(t + [option])) for t in trials
                                                      if not self.space.hopeless(option, t))
                                  if not self.space.crowded(trial) and self.valid(trial)), None)
                    if found is not None:
                        row = found
                        break
            if row == before:
                break
        return row

    def _cautious(self, row):
        """Leave out changes until no removal improves gain - CAUTION x standard error."""
        def score(rows):
            return [gain - self.space.caution * error - self.space.price * len(self.space.changes(r)) for r, (gain, error) in zip(rows, self._gain(rows))]
        best = score([row])[0] if row else 0.
        while row:
            outs = [(o,) for o in row] + self.space.without(row)
            fewer = [r for r in (tuple(o for o in row if o not in out) for out in outs) if self.valid(r)]
            if not fewer:
                break
            # Only what may be the best is worked out in full: the rough scores are right to far less than the margin.
            rough = self._rough(row, fewer)
            least = max(rough) - 1e-6
            near = [i for i, value in enumerate(rough) if value >= least]
            values = dict(zip(near, score([fewer[i] for i in near])))
            top = max(near, key=lambda i: (values[i], -i))
            if values[top] < best:
                break
            row, best = fewer[top], values[top]
        return row if best > 0 else ()

    def _rough(self, row, fewer):
        """Scores of a tactic with less in it, up to rounding: from what each leaves out, instead of a solution for each."""
        space, base, whole = self.space, self.blocks, self.space.vector(row)
        gone = []
        for r in fewer:
            left = space.vector(r)
            gone.append([(name, whole.get(name, 0.) - left.get(name, 0.)) for name in {**whole, **left}
                         if whole.get(name, 0.) != left.get(name, 0.)])
        touched = {name for out in gone for name, _ in out}
        pieces, found = self._parts_of(row), [[] for _ in fewer]
        for i, (_, mean, _, variance) in enumerate(self.parts):
            line = [sum(values) for values in zip(*(piece[i][1] for piece in pieces))]
            gain, square = sum(piece[i][0] for piece in pieces), sumprod(line, line)
            columns = {name: self._column(i, name) for name in touched}
            along = {name: sumprod(column, line) for name, column in columns.items()}
            known = self._products[i]
            for out, values in zip(gone, found):
                less, change = 0., 0.
                for place, (a, x) in enumerate(out):
                    less += mean[base + a] * x
                    change -= 2 * x * along[a]
                    for b, y in out[:place + 1]:
                        key = (a, b) if a < b else (b, a)
                        both = known.get(key)
                        if both is None:
                            both = known[key] = sumprod(columns[a], columns[b])
                        change += x * y * both * (1 if a == b else 2)
                values.append((gain - less, variance * max(0., square + change)))
        scores = []
        for r, values in zip(fewer, found):
            centre = sum(w * m for w, (m, _) in zip(self.weights, values))
            square = sum(w * (s + (m - centre) ** 2) for w, (m, s) in zip(self.weights, values))
            scores.append(centre - space.caution * math.sqrt(square) - space.price * len(space.changes(r)))
        return scores

    def _column(self, i, name):
        """The solution for one feature by itself."""
        if name not in self._columns[i]:
            lower, _, sizes, _ = self.parts[i]
            load = [0.] * self.size
            load[self.blocks + name] = sizes[self.blocks + name]
            self._columns[i][name] = _forward(lower, load)
        return self._columns[i][name]

    def _parts_of(self, row):
        if any(self.space.moves[o] for o in row):
            return [self._piece(('row', row), self.space.vector(row))]
        return [self._piece(o, dict(self.space.parts[o])) for o in row]

    def _gain(self, rows):
        """[(predicted gain, standard error)] of tactics; the pieces of each change are kept."""
        out = []
        for row in rows:
            pieces = self._parts_of(row)
            means, square = [], 0.
            for i, (weight, part) in enumerate(zip(self.weights, self.parts)):
                means.append(sum(piece[i][0] for piece in pieces))
                line = [sum(values) for values in zip(*(piece[i][1] for piece in pieces))]
                square += weight * part[3] * sumprod(line, line)
            centre = sum(w * m for w, m in zip(self.weights, means))
            square += sum(w * (m - centre) ** 2 for w, m in zip(self.weights, means))
            out.append((centre, math.sqrt(square)))
        return out

    def _piece(self, key, vector):
        if key not in self._pieces:
            piece = []
            for lower, mean, sizes, _ in self.parts:
                load = [0.] * self.size
                for name, x in vector.items():
                    load[self.blocks + name] = x * sizes[self.blocks + name]
                piece.append((sum(mean[self.blocks + name] * x for name, x in vector.items()), _forward(lower, load)))
            self._pieces[key] = piece
        return self._pieces[key]


def _large(lower, mean, size, usual, i, rare):
    """Probability that an option's own part is one of the few large ones, from what the matches alone say about it."""
    line = _forward([row[i:] for row in lower[i:]], [1.] + [0.] * (len(lower) - i - 1))
    known = min(sumprod(line, line), 1 - 1e-9)      # posterior variance in units of the prior
    estimate, error = mean / (1 - known) * size, known / (1 - known) * size ** 2
    small, large = usual ** 2 + error, usual ** 2 + BIG ** 2 + error
    odds = rare / (1 - rare) * math.sqrt(small / large) * math.exp(min(50., .5 * estimate ** 2 * (1 / small - 1 / large)))
    return odds / (1 + odds)


def _cholesky(gram, sizes, ratio):
    """Factor of I + ratio * S G S."""
    lower = []
    for i, line in enumerate(gram):
        row, scale = [], sizes[i] * ratio
        for j in range(i):
            other = lower[j]
            row.append((line[j] * scale * sizes[j] - sumprod(row, other[:j])) / other[j])
        row.append(math.sqrt(1. + line[i] * scale * sizes[i] - sumprod(row, row)))
        lower.append(row)
    return lower


def _forward(lower, right):
    # Up to the first number that is not 0 the answer is 0, and those zeros add nothing to any exact sum.
    first = next((i for i, value in enumerate(right) if value), len(right))
    out = []
    for i in range(first, len(right)):
        row = lower[i]
        out.append((right[i] - sumprod(out, row[first:i])) / row[i])
    return [0.] * first + out


def _back(lower, right):
    out = list(right)
    for i in range(len(lower) - 1, -1, -1):
        row = lower[i]
        out[i] = value = out[i] / row[i]
        if value:
            out[:i] = [x - value * y for x, y in zip(out, row[:i])]
    return out
