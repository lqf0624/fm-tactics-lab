"""Find best tactic: search for a better tactic, then prove it on fresh matches.

Stage 1 (search) makes no claims. How it searches is up to desktop_best_search.

With settings['rating'] stage 1 is a rating of several whole tactics instead
(desktop_best_rating), and everything after it is the same.

Stage 2 (proof) plays the tactic found against the user's own, in equal numbers
in every block (opponent and venue), on matches the search never used. Its size is
fixed in advance. The range shown after look k of 4 is the estimate +/-
2.024 * sqrt(4 / k) standard errors (O'Brien-Fleming repeated confidence
intervals): with 95% confidence all four ranges contain the true gain, so the user
may stop after any look and the last range still holds. The proof does not stop by
itself: stopping at the first clear answer would save few matches, widen the range
and overstate the gain.

Afterwards the user may, once each, search further when nothing was found, or prove the
tactic again when the proof was unclear but in its favour. The second proof is judged on
its own fresh matches alone, never pooled with the first, and by the same rule: each proof
has its own 95% range. It is a second chance to be lucky: a tactic that gains nothing is
called better in about 3.2% of cases with two proofs.

Every decision is a pure function of the settings and the recorded matches. Rounds
and looks only use matches assigned to them in advance, so an interrupted
experiment resumes to exactly the same decisions.
"""
import copy
import hashlib
import json
import math

import desktop_best_rating as rating_strategy
import desktop_best_search as search_strategy

VERSION = 1000 * search_strategy.VERSION + 5  # a new search must not continue an old experiment
BUDGETS = (2500, 5000, 10000)  # on offer; experiments already saved keep their own
BUDGET_DEFAULT = 5000
BUDGET_MINIMUM = 1000
SD = search_strategy.SD
MAX_OPTIONS = search_strategy.MAX_OPTIONS
PROOF_SHARE = .2
PROOF_MINIMUM = 384
LOOKS = 4
BOUND = 2.024           # O'Brien-Fleming constant: four equal looks, two-sided 5%
RATING_PROOF = 960      # proof matches after a rating
SMALL = .1              # a proven gain whose range begins below this may be small
AGAIN_MATCHES = 2400    # the second proof's size, or the first proof's if that is larger
SEEDS = 1 << 32


# Plan ----------------------------------------------------------------------

def _strategy(settings):
    return rating_strategy if settings.get('rating') else search_strategy


def _per_block(settings, budget):
    """Proof matches per tactic and block: a multiple of the looks, at least two at the first look."""
    step = 2 * len(settings['contexts']) * LOOKS
    within = int(PROOF_SHARE * budget / step)  # stay within the share, so that round depths can be used with any number of blocks
    if within < 2 or within * step < PROOF_MINIMUM:
        within = max(2, round(max(PROOF_MINIMUM, PROOF_SHARE * budget) / step))
    return LOOKS * within


def minimum_budget(settings):
    budget = BUDGET_MINIMUM
    while budget - 2 * len(settings['contexts']) * _per_block(settings, budget) < search_strategy.minimum(settings):
        budget += 100
    return budget


def make_plan(settings, valid=None):
    """Divide the budget between the stages. Adds the plan to settings.

    A rating has no budget to divide: its size follows from the number of tactics, and settings['budget'] is set to it.
    """
    allowed, rating = _rules(settings, valid), None
    if settings.get('rating'):
        rating = rating_strategy.rounds(settings)
        if not all(allowed((index,)) for index in range(len(settings['options']))):
            raise ValueError('a tactic to be rated is not valid')
        block = LOOKS * max(2, round(RATING_PROOF / (2 * len(settings['contexts']) * LOOKS)))
        settings['budget'] = sum(rating) + 2 * len(settings['contexts']) * block
    budget = settings['budget']
    if type(budget) is not int or not settings['options'] or not settings['contexts']:
        raise ValueError('budget, options and contexts are required')
    if not allowed(()):
        raise ValueError("the user's own tactic is not valid")
    if not rating:
        if budget < minimum_budget(settings):
            raise ValueError(f'at least {minimum_budget(settings)} matches are needed')
        block = _per_block(settings, budget)
    proof = 2 * len(settings['contexts']) * block
    settings['plan'] = dict(search=budget - proof, proof=proof, total=budget, per_block=block,
                            rounds=rating or search_strategy.rounds(settings, budget - proof),
                            looks=[proof * (look + 1) // LOOKS for look in range(LOOKS)])
    return settings['plan']


def _again_block(settings):
    """Matches per tactic and block of the second proof; never fewer than in the first."""
    step = 2 * len(settings['contexts']) * LOOKS
    return max(settings['plan']['per_block'], LOOKS * math.ceil(AGAIN_MATCHES / step))


def _layout(settings):
    """The plan together with what the user added: round sizes, and where each part's seeds begin.

    Order of the seeds: search, first proof, further search, second proof. Each part keeps its place
    whether or not the others are played, so nothing already recorded moves.
    """
    plan, more = settings['plan'], settings.get('more') or []
    if len(set(more)) != len(more) or set(more) - {'search', 'proof'}:
        raise ValueError('unknown addition to the experiment')
    count = max(1, round(plan['proof'] / plan['rounds'][-1]))
    size = plan['proof'] // count
    extra = [plan['proof'] - size * (count - 1)] + [size] * (count - 1)
    further = plan['search'] + len(settings['contexts']) * plan['per_block']
    return dict(rounds=plan['rounds'] + (extra if 'search' in more else []), proof=plan['search'],
                further=further, again=further + plan['proof'], again_block=_again_block(settings) if 'proof' in more else 0)


def offer(settings, table):
    """What the user may add to a finished experiment, or None.

    search: nothing was found. ``search`` more matches, those the proof did not need; then a proof of
            ``proof`` matches if a tactic is found.
    proof:  the proof was unclear and in favour of the new tactic. ``proof`` fresh matches, judged alone.
    """
    more, contexts = settings.get('more') or [], len(settings['contexts'])
    if table['stage'] != 'done':
        return None
    if not table['proof']:
        if 'search' in more or settings.get('rating'):
            return None
        kind, search, proof = 'search', settings['plan']['proof'], settings['plan']['proof']
    elif 'proof' not in more and table['proof']['verdict'] == 'unclear' and table['proof']['gain'] > 0:
        kind, search, proof = 'proof', 0, 2 * contexts * _again_block(settings)
    else:
        return None
    return dict(kind=kind, search=search, proof=proof, matches=search + proof,
                smallest=BOUND * SD * 2 / math.sqrt(proof))


def add(settings, table, kind):
    """Add what offer() offers. Changes settings['more'] only; save the settings, then evaluate again."""
    offered = offer(settings, table)
    if not offered or offered['kind'] != kind:
        raise ValueError('this cannot be added to the experiment')
    settings['more'] = [*(settings.get('more') or []), kind]
    return offered


def depth(settings):
    """What a plan covers, for the set-up screen: figures only, no forecast of the gain."""
    plan, options = settings['plan'], settings['options']
    factors = len({option['factor'] for option in options})
    result = dict(settings=factors, options=len(options), search=plan['search'], proof=plan['proof'],
                  rounds=len(plan['rounds']), blocks=len(settings['contexts']),
                  # expected range half-width at the last look; a smaller measured gain stays unclear
                  smallest=BOUND * SD * 2 / math.sqrt(plan['proof']))
    describe = getattr(_strategy(settings), 'describe', None)
    if describe:
        result.update({key: value for key, value in describe(settings, plan['search']).items() if key not in result})
    return result


def _rated(settings):
    return (rating_strategy.VERSION, settings['rating']) if settings.get('rating') else None


def _rules(settings, valid):
    """The app's validity check, remembered per tactic, together with the forbidden pairs."""
    banned = {}
    for a, b in settings.get('forbidden') or ():
        banned.setdefault(a, set()).add(b)
        banned.setdefault(b, set()).add(a)
    known = {}

    def allowed(options):
        if options not in known:
            chosen = set(options)
            known[options] = all(o not in banned or banned[o].isdisjoint(chosen) for o in options) and (valid is None or bool(valid(options)))
        return known[options]
    return allowed


# Labels and seeds ------------------------------------------------------------

def _alternatives(settings):
    """The options of each setting; one tactic takes at most one of each."""
    groups = {}
    for index, option in enumerate(settings['options']):
        groups.setdefault(option['factor'], []).append(index)
    return list(groups.values())


def _label(settings, stage, options, context, groups=None):
    """Stage, context and the tactic as one base-32 number with a digit per setting (0 = the user's own).

    Labels end up in file names. Their length is limited by the choices on offer, not by how many are taken:
    76 role options need about 10 characters, every position, role and instruction of the game about 80.
    """
    chosen, number, digits = set(options), 0, ''
    for group in reversed(groups or _alternatives(settings)):
        number = number * (len(group) + 1) + next((place for place, o in enumerate(group, 1) if o in chosen), 0)
    while number:
        digits = '0123456789abcdefghijklmnopqrstuv'[number % 32] + digits
        number //= 32
    return f'{stage}{context}-{digits or 0}'


def parse_label(settings, label, groups=None):
    """(options, context) of any match in this plan; () is the user's own tactic."""
    context, number = label[1:].split('-')
    number, options = int(number, 32), []
    for group in groups or _alternatives(settings):
        number, place = divmod(number, len(group) + 1)
        if place:
            options.append(group[place - 1])
    if number:
        raise ValueError(f'label {label} does not belong to these settings')
    return tuple(sorted(options)), int(context)


def seed_at(settings, index):
    return (settings['seed_start'] + index * settings['seed_step']) % SEEDS


def _value(run, side):
    """xG difference of one match for the user's side; refuses anything that is not a real result."""
    try:
        teams = run['statistics']['teams']
        value = float(teams[side]['xg']) - float(teams[1 - side]['xg'])
    except (KeyError, IndexError, TypeError, ValueError):
        value = math.nan
    if not math.isfinite(value):
        raise ValueError(f'match {run["variant"]} with seed {run["seed"]} has no valid xG')
    return value


def split_runs(settings, runs):
    """Recorded matches as search {index: (options, context, value)} and
    proof {(options, context, number): value}; value is xG difference for the user's side.

    Raises ValueError for a verified match that is not part of this plan, has no valid xG,
    or appears twice with different results.
    """
    inverse = pow(settings['seed_step'], -1, SEEDS)
    plan, layout, search, proof = settings['plan'], _layout(settings), {}, {}
    contexts, groups, tactics = len(settings['contexts']), _alternatives(settings), {}
    for run in runs:
        if not run.get('verified'):
            continue
        label, seed = run['variant'], run['seed']
        if label not in tactics:
            tactics[label] = parse_label(settings, label, groups)
        options, context = tactics[label]
        index = (seed - settings['seed_start']) * inverse % SEEDS
        if label[0] == 'S':
            later = index >= plan['search']
            number = index - (layout['further'] - plan['search'] if later else 0)
            place, key = search, number
            fits = not later or plan['search'] <= number < sum(layout['rounds'])
        else:
            later = index >= layout['again']
            number, at = divmod(index - (layout['again'] if later else layout['proof']), contexts)
            place, key = proof, (options, context, number + (plan['per_block'] if later else 0))
            fits = label[0] == 'T' and at == context and 0 <= number < (layout['again_block'] if later else plan['per_block'])
        if not fits or context >= contexts:
            raise ValueError(f'match {label} with seed {seed} does not belong to this plan')
        value = _value(run, settings['contexts'][context]['side'])
        value = (options, context, value) if place is search else value
        if place.setdefault(key, value) != value:
            raise ValueError(f'match {label} with seed {seed} is recorded twice with different results')
    return search, proof


# Search ----------------------------------------------------------------------

_KEPT = {}


def _kept(key, make):
    """Result of a slow step; kept, because every live update of the page asks for it again."""
    if key not in _KEPT:
        while len(_KEPT) >= 64:
            _KEPT.pop(next(iter(_KEPT)))
        _KEPT[key] = make()
    return _KEPT[key]


def _rows(source, valid):
    rows = source()
    if not all(valid(options) for options, _ in rows):
        raise RuntimeError('the search proposed a tactic that is not allowed')
    return rows


def _finished_round(settings, matches, sizes, number, valid):
    """What a finished round leaves behind: small results only, the model itself is not kept."""
    state = _strategy(settings).learn(settings, matches, sizes[:number], valid)
    if not valid(tuple(state.best['options'])):
        raise RuntimeError('the search proposed a tactic that is not allowed')
    following = _rows(lambda: state.rows(number + 1, sizes[number]), valid) if number < len(sizes) else []
    return dict(best=state.best, support=state.support(), noise=state.noise, rows=following,
                rating=state.rating() if settings.get('rating') else None)


def replay_search(settings, search, rule=None):
    """Replay every round: the finished rounds, and what the current one still needs."""
    layout, planned_search = _layout(settings), settings['plan']['search']
    sizes = layout['rounds']
    valid = _rules(settings, rule)
    # Everything a decision depends on. The rule itself is part of every key: two experiments can have
    # equal settings and still start from different tactics.
    base = repr((VERSION, _rated(settings), settings['design_key'], settings['options'], settings.get('forbidden'), settings.get('own'), settings.get('start'),
                 len(settings['contexts'])))
    rows = _kept(('first', base, sizes[0], rule), lambda: _rows(lambda: _strategy(settings).first_rows(settings, sizes[0], valid), valid))
    history, offset, last = [], 0, None
    for number, size in enumerate(sizes, 1):
        planned = range(offset, offset + size)
        for i in planned:
            if i in search and search[i][:2] != tuple(rows[(i - offset) % len(rows)]):
                raise ValueError(f'search match {i} was played with another tactic than planned')
        missing = [i for i in planned if i not in search]
        if missing:
            if any(i >= offset + size for i in search):
                raise ValueError('matches of an earlier round are missing')
            groups = _alternatives(settings)
            labels = [_label(settings, 'S', *row, groups) for row in rows]
            needs = [(labels[(i - offset) % len(rows)],
                      seed_at(settings, i if i < planned_search else i - planned_search + layout['further'])) for i in missing]
            return dict(needs=needs, history=history, last=last, round=number)
        offset += size
        matches = [search[i] for i in range(offset)]
        key = hashlib.sha256(repr((base, sizes[:number + 1], matches)).encode()).digest()
        last = _kept((key, rule), lambda: _finished_round(settings, matches, sizes, number, valid))
        rows = last['rows']
        history.append(dict(round=number, matches=offset, **last['best']))
        if offset == planned_search and number < len(sizes) and last['best']['options']:
            raise ValueError('the search was continued although it now finds a tactic')
    return dict(needs=[], history=history, last=last, round=len(history))


# Proof -------------------------------------------------------------------------

def _t_bound(z, freedom):
    """Student t point with the same tail as a normal z (Cornish-Fisher)."""
    return (z + (z ** 3 + z) / (4 * freedom) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * freedom ** 2)
            + (3 * z ** 7 + 19 * z ** 5 + 17 * z ** 3 - 15 * z) / (384 * freedom ** 3))


def proof_look(settings, options, proof, look, again=0):
    """Result after this look, from exactly the matches planned for it.

    ``again``: matches per tactic and block of the second proof, which uses none of the first one's matches.
    """
    begin = settings['plan']['per_block'] if again else 0
    count = (again or settings['plan']['per_block']) * look // LOOKS
    blocks, squares = [], 0.
    for context in range(len(settings['contexts'])):
        means = []
        for tactic in ((), options):
            values = [proof[tactic, context, begin + number] for number in range(count)]
            means.append(math.fsum(values) / count)
            squares += math.fsum((value - means[-1]) ** 2 for value in values)
        blocks.append(dict(context=context, own=means[0], new=means[1], gain=means[1] - means[0], matches=2 * count))
    freedom = 2 * len(blocks) * (count - 1)
    error = math.sqrt(squares / freedom * 2 / (count * len(blocks)))
    own, new = (math.fsum(block[key] for block in blocks) / len(blocks) for key in ('own', 'new'))
    reach = _t_bound(BOUND * math.sqrt(LOOKS / look), freedom) * error
    gain = new - own
    return dict(look=look, looks=LOOKS, matches=dict(own=count * len(blocks), new=count * len(blocks)), gain=gain,
                low=gain - reach, high=gain + reach, own=own, new=new, blocks=blocks,
                verdict='better' if gain > reach else 'worse' if gain < -reach else 'unclear')


def _proof(settings, options, proof, again=0):
    """(result of the last complete look, matches the next look still needs)"""
    plan, contexts = settings['plan'], len(settings['contexts'])
    start, begin, size = ((_layout(settings)['again'], plan['per_block'], again) if again else
                          (plan['search'], 0, plan['per_block']))
    result = dict(look=0, looks=LOOKS, matches=dict(own=0, new=0), gain=None, low=None, high=None,
                  own=None, new=None, blocks=[], verdict='unclear')
    labels = {(tactic, context): _label(settings, 'T', tactic, context)
              for tactic in ((), options) for context in range(contexts)}
    for look in range(1, LOOKS + 1):
        needs = [(labels[tactic, context], seed_at(settings, start + number * contexts + context))
                 for number in range(size * look // LOOKS) for context in range(contexts)
                 for tactic in ((), options) if (tactic, context, begin + number) not in proof]
        if needs:
            return result, needs
        result = proof_look(settings, options, proof, look, again)
    return result, []


# Interface ---------------------------------------------------------------------

def evaluate(settings, search, proof, valid=None):
    """Everything the experiment currently knows, and the matches it needs next.

    ``valid(options)`` tells whether the app allows the tactic with these options; it must depend on
    the experiment only. No match is ever requested for a tactic it refuses. Pass the same function object
    throughout a run: slow steps are remembered per function.
    """
    plan, layout = settings['plan'], _layout(settings)
    again = layout['again_block']
    progress = replay_search(settings, search, valid)
    last = progress['last']
    table = dict(stage='search', needs=progress['needs'], round=progress['round'], rounds=len(layout['rounds']),
                 matches=len(search), total=sum(layout['rounds']) + plan['proof'] + 2 * len(settings['contexts']) * again, best=None, history=copy.deepcopy(progress['history']),
                 settings=[], noise=None, proof=None, again=None, rating=None)
    if last:
        table.update(best=copy.deepcopy(last['best']), settings=copy.deepcopy(last['support']), noise=last['noise'],
                     rating=copy.deepcopy(last['rating']))
    options = tuple(last['best']['options']) if last and not progress['needs'] else None
    # The proof belongs to one tactic. If the search records no longer lead to it, they were changed.
    if any(options is None or tactic not in ((), options) for tactic, _, _ in proof):
        raise ValueError('the proof matches belong to another tactic than the search now finds')
    if progress['needs']:
        return table
    if not options:
        # Nothing looks better than the user's own tactic: there is nothing to prove.
        if again:
            raise ValueError('a second proof was added, but the search now finds no tactic')
        table.update(stage='done', total=table['matches'])
        return table
    table['proof'], table['needs'] = _proof(settings, options, proof)
    table['stage'] = 'proof' if table['needs'] else 'done'
    if again:
        if table['needs'] or table['proof']['verdict'] != 'unclear' or table['proof']['gain'] <= 0:
            raise ValueError('a second proof was added, but the first is now not complete, unclear and in favour of the new tactic')
        table['again'], table['needs'] = _proof(settings, options, proof, again)
        table['stage'] = 'again' if table['needs'] else 'done'
    table['matches'] += len(proof)
    return table


def report(settings, table, stopped=False):
    """Final result; the verdict is 'none' when the search found nothing to try.

    ``stopped``: finish during a proof with the last completed look, because the user stopped or a
    match cannot be played. The range of that look holds; matches after it are not used.

    With a second proof every figure is the second one's and ``first`` holds the first proof's. Before its
    first look is complete there is nothing to judge, and the result is still the first proof's.
    ``small``: proven, but the range begins so low that the gain may be small.
    """
    best, first, proof = table['best'], None, table['proof']
    if table['again'] and table['again']['look']:
        first, proof = proof, table['again']
    if table['stage'] != 'done' and not (stopped and proof and proof['look']):
        raise ValueError('the experiment has no result yet')
    result = dict(options=list(best['options']), label=_label(settings, 'T', best['options'], 0), verdict='none', gain=None,
                  low=None, high=None, own=None, new=None, matches=None, look=0, looks=LOOKS,
                  predicted={key: best[key] for key in ('gain', 'low', 'high')})
    def figures(proof):
        return dict({key: proof[key] for key in ('verdict', 'gain', 'low', 'high', 'own', 'new', 'look')},
                    matches=dict(proof['matches']))
    if proof:
        result.update(figures(proof))
    result.update(first=figures(first) if first else None, offer=offer(settings, table), rating=copy.deepcopy(table['rating']),
                  small=result['verdict'] == 'better' and result['low'] < SMALL)
    return result


def design_digest(settings, valid=None):
    """Fingerprint of the plan and the first round, to check that a resume reproduces them.

    settings['more'] is left out, so it stays the same when the user adds to the experiment.
    """
    first = _strategy(settings).first_rows(settings, settings['plan']['rounds'][0], _rules(settings, valid))
    design = [VERSION, _rated(settings), settings.get('own'), settings.get('start'), settings['plan'], first]
    # Sorted keys: settings read back from disk may list them in another order.
    return hashlib.sha256(json.dumps(design, sort_keys=True).encode()).hexdigest()
