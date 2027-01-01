"""Automatic sampling plan for the tactics lab.

Stage 1 (screen): every match changes many settings at once and a regression
separates the options. It runs in rounds. After each round, options that can no
longer be a target-size effect leave the design, the others get their matches,
and the screen stops as soon as retesting the survivors is cheaper than
screening on.
Stage 2 (retest): the surviving options and pairs are played on fresh matches
against the unchanged tactic, sharing one large baseline, with early stopping.

Only stage 2 makes claims, from matches stage 1 never used, so nothing stage 1
does, however adaptive, can raise the share of false claims, and the screen may
set each claim's direction and size. What stage 1 can do is lose a real option,
so every round spends part of a fixed miss budget.

Promise: of the claims reported as real, at most 1 - confidence are false on
average (false discovery rate). Every claim has a sequential p-value: the smallest
error budget at which its own early-stopping test (2 to 8 looks, budget spent
evenly, Hwang-Shih-DeCani gamma 0) would have stopped for success by now. It can
only fall from look to look, and is a valid p-value whenever the claim stops.
The Benjamini-Hochberg step-up is applied to these p-values at every look, so
claims only ever join the real ones. Futility is non-binding. Each look divides
the next matches between the baseline and the claims still running. Sizes are for
a target-size effect at the level a claim meets when no other claim is real, so a
lone target-size effect is still confirmed as often as promised.

Every decision is a pure function of the settings and the recorded matches.
Each round and each look only uses matches assigned to it in advance, never
"whatever finished first", so an interrupted experiment resumes to exactly the
same decisions.
"""
import bisect
import hashlib
import math
import random
from functools import lru_cache
from statistics import NormalDist

VERSION = 7
TARGETS = (.05, .1, .15, .2, .25, .3, .4, .5, .6)
CONFIDENCES = (.8, .9, .95, .99)
CONFIDENCE = .95       # experiments saved before the choice existed
LIVE_MINIMUM = 30      # matches per cell before a running estimate is shown
SD = 1.3               # xG difference per match on healthy teams; each run measures its own
MAX_DESIGNS = 1000     # distinct combined tactics; larger screens repeat them
MAX_OPTIONS = 24       # retest at most this many options
MAX_PAIRS = 4
MAX_SIZED_PAIRS = 8    # the same when the screen is sized for pairs
MAX_ROUNDS = 3         # screen rounds; each extra one restarts the simulators
RESTART = 80           # matches that could be played during one restart
SCREEN_MISS = .65      # share of the miss budget the screen may use
MARGIN = 1.            # share of that budget the screen spends
FIRST = .85            # first round, as a share of the best one-round screen
FIRST_SIZED = 1.       # the same when the screen is sized for pairs
STEP_SHARE = 1.        # later rounds, as a share of the best final round
SPEND = (.1, .3, .5, .7)  # shares of the unspent miss budget a continuing round may use
CAP = 3.               # longest screen, as a multiple of the best one-round screen; noisy matches need it
SMALL = .5             # assumed size of ordinary effects, as a share of the target
LARGE = 3.             # the same for effects that look large
LARGE_Z = 1.5          # effects above this many standard errors look large
KEEP_LIKELY = 0.       # above 0: never drop an option whose chance from luck is below this share of 1 - confidence
SCREEN_SENSITIVITY = .9   # the screen is sized, and judges options, for this share of the target, like the retest
PAIR_FALSE = .1        # flagged pairs expected by luck, when the screen is not sized for pairs
PRIOR_REAL = 1.       # options expected at target size, and as many at half of it
SD_RANGE = (.1, 4.)    # measured spread used when costing the retest during the screen
PILOT = 300            # matches of the opening block that only measures the spread (at least 2 per option)
PILOT_LIMIT = 1.2      # nor when the design needs a block more than this many times PILOT
PILOT_SHARE = .4       # no such block when it would be more than this share of the first round
GRID = tuple(1.1 ** k for k in range(20, 150))
GAMMA_SUCCESS = 0.     # error budget spent evenly over the looks
GAMMA_FUTILITY = 1.    # half-way through, 62% of the miss budget is spent
LOOK_STEPS = ((300, 2), (700, 3), (1300, 4), (3000, 5), (5000, 6), (math.inf, 8))
FIRST_LOOK = 2         # matches per context and cell at the first look: fewer show no spread
BASELINE_WEIGHT = .8   # baseline matches are reused at later looks, so count them as cheaper
KEEP_MISS = .93        # part of the miss budget the rules use; re-dividing matches costs the rest
SENSITIVITY = .9       # retests are sized for this share of the target; lower finds smaller effects with more matches
PAIR_SHRINK = .7       # flagged pairs look larger in the screen than they are
SD_LIMITS = (.1, 4.)    # sanity only: a spread outside these is a data problem, not a size to plan for
NORMAL = NormalDist()


def error_budget(settings):
    """(chance of any false claim, chance that the retest misses a target effect)."""
    risk = round(1 - settings.get('confidence', CONFIDENCE), 6)
    return risk, risk * (1 - SCREEN_MISS)


def screen_miss(settings):
    """Chance that the screen loses a target-size effect."""
    return round(1 - settings.get('confidence', CONFIDENCE), 6) * SCREEN_MISS * MARGIN


def size_target(settings, claim):
    """Effect the retest of this claim is sized for."""
    return claim['target'] * settings.get('sensitivity', SENSITIVITY)


def z_value(tail):
    return NORMAL.inv_cdf(1 - tail)


# Early stopping ------------------------------------------------------------
# B(t) = Z sqrt(t) has independent increments, so boundary probabilities follow
# from repeated one-dimensional integration.

def _spend(total, t, gamma):
    if t >= 1:
        return total
    return total * (t if not gamma else (1 - math.exp(-gamma * t)) / (1 - math.exp(-gamma)))


def _grid(low, high, step):
    n = max(8, 2 * math.ceil((high - low) / step / 2))
    d = (high - low) / n
    return ([low + i * d for i in range(n + 1)],
            [d / 3 * (1 if i in (0, n) else 4 if i % 2 else 2) for i in range(n + 1)])


def _advance(points, mass, dt, drift, targets):
    scale, k, shift, exp = 1 / math.sqrt(2 * math.pi * dt), -.5 / dt, drift * dt, math.exp
    return [scale * sum(f * exp(k * (y - x - shift) ** 2) for x, f in zip(points, mass)) for y in targets]


def _above(points, mass, dt, drift, bound):
    s, shift, erfc = math.sqrt(2 * dt), drift * dt, math.erfc
    return .5 * sum(f * erfc((bound - x - shift) / s) for x, f in zip(points, mass))


def _solve(function, low, high, rounds=45):
    """Root of a decreasing function."""
    for _ in range(rounds):
        middle = (low + high) / 2
        if function(middle) > 0:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def look_times(looks, first=1.):
    """Share of the final information at each look. ``first`` is the first look's
    information as a share of its plan: below 1 when a retest without a screen
    found more spread than assumed and enlarged the later looks."""
    return (first / looks,) + tuple((k + 1) / looks for k in range(1, looks))


@lru_cache(None)
def success_bounds(alpha, looks, first=1.):
    """One-sided Z needed at each look. The budget spent by each look is the planned one."""
    times = look_times(looks, first)
    points, mass, used, bounds, before = [0.], [1.], 0., [], 0.
    for i, t in enumerate(times):
        extra = _spend(alpha, (i + 1) / looks, GAMMA_SUCCESS) - used
        used += extra
        root, step = math.sqrt(t), t - before
        bound = _solve(lambda y: _above(points, mass, step, 0, y) - extra, -1, 9 * root, 34)
        bounds.append(bound / root)
        if i < looks - 1:
            ys, weights = _grid(-7 * root, bound, .3 * math.sqrt(min(step, times[i + 1] - t)))
            mass = [p * w for p, w in zip(_advance(points, mass, step, 0, ys), weights)]
            points = ys
        before = t
    return tuple(bounds)


def _path(upper, drift, lower=None, miss=None, first=1.):
    """Chances of success and futility per look, and the futility bounds."""
    looks = len(upper)
    times = look_times(looks, first)
    points, mass, success, futile, bounds, used, before = [0.], [1.], [], [], [], 0., 0.
    for i, t in enumerate(times):
        root, step = math.sqrt(t), t - before
        high = upper[i] * root
        total = sum(mass)
        if i == looks - 1:
            low = high
        elif lower is not None:
            low = min(lower[i] * root, high)
        elif miss is None:
            low = drift * t - 8 * root
        else:
            extra = _spend(miss, (i + 1) / looks, GAMMA_FUTILITY) - used
            low = min(high, _solve(lambda y: extra - (total - _above(points, mass, step, drift, y)),
                                   drift * t - 9 * root, drift * t + 9 * root, 34))
        up = _above(points, mass, step, drift, high)
        down = total - _above(points, mass, step, drift, low)
        used += down
        success.append(up)
        futile.append(down)
        bounds.append(low / root)
        if i < looks - 1:
            if high - low < 1e-9:
                rest = looks - 1 - i
                return success + [0.] * rest, futile + [0.] * rest, bounds + list(upper[i + 1:])
            ys, weights = _grid(max(low, drift * t - 8 * root), high, .3 * math.sqrt(min(step, times[i + 1] - t)))
            mass = [p * w for p, w in zip(_advance(points, mass, step, drift, ys), weights)]
            points = ys
        before = t
    return success, futile, bounds


def _played(success, futile):
    """Chance that each look is reached."""
    reached, left = [], 1.
    for a, b in zip(success, futile):
        reached.append(left)
        left = max(0., left - a - b)
    return reached


@lru_cache(None)
def stopping_rule(alpha, miss, looks, first=1.):
    """Drift and futility bounds that miss a target-size effect this rarely."""
    upper = success_bounds(alpha, looks, first)
    fixed = z_value(alpha) + z_value(miss)
    drift = _solve(lambda d: sum(_path(upper, d, miss=miss, first=first)[1]) - miss, fixed * .97, fixed * 1.6, 16)
    success, futile, lower = _path(upper, drift, miss=miss, first=first)
    quiet = _path(upper, 0, lower=lower, first=first)
    return dict(upper=upper, lower=tuple(lower), drift=drift,
                played_real=_played(success, futile), played_null=_played(*quiet[:2]))


@lru_cache(None)
def _alpha_table(looks, first=1.):
    alphas = [10 ** (-9 + 8.69 * i / 102) for i in range(103)]
    return [math.log(a) for a in alphas], [success_bounds(a, looks, first) for a in alphas]


def sequential_p(path, looks, first=1.):
    """Smallest one-sided error budget at which this path would have stopped."""
    logs, table = _alpha_table(looks, first)
    best = 1.
    for look, z in enumerate(path):
        # Bounds fall as the budget rises, so search them in reverse order.
        column = [-row[look] for row in table]
        place = bisect.bisect_left(column, -z)
        if place == len(column):
            continue
        if place == 0:
            p = math.exp(logs[0])
        else:
            a, b = column[place - 1], column[place]
            share = 0 if b == a else (-z - a) / (b - a)
            p = math.exp(logs[place - 1] + share * (logs[place] - logs[place - 1]))
        best = min(best, p)
    return best


@lru_cache(4096)
def corrected_estimate(z, look, alpha, miss, looks, first=1.):
    """Drift whose median outcome is this one; removes most early-stop optimism."""
    rule = stopping_rule(alpha, miss, looks, first)

    def more_extreme(drift):
        upper = list(rule['upper'])
        upper[look] = min(upper[look], z) if look == looks - 1 else z
        return sum(_path(upper, drift, lower=rule['lower'][:look] + tuple(
            min(x, z) for x in rule['lower'][look:]), first=first)[0][:look + 1])
    centre = z / math.sqrt(look_times(looks, first)[look])
    return _solve(lambda d: .5 - more_extreme(d), centre - 8, centre + 4, 24)


def student_to_z(t, df):
    return math.copysign((8 * df + 1) / (8 * df + 3) * math.sqrt(df * math.log1p(t * t / df)), t)


# Planning ------------------------------------------------------------------

def factor_groups(options):
    groups = {}
    for index, option in enumerate(options):
        groups.setdefault(option['factor'], []).append(index)
    return list(groups.values())


def screen_target(settings):
    """Effect the screen is sized for and judges options against."""
    return settings['target'] * SCREEN_SENSITIVITY


def shares(count, sized=False):
    """(each option, unchanged) share of matches within one setting.

    Minimises the variance of every option-minus-unchanged difference, or of
    the interactions when the screen is sized for pairs.
    """
    if sized:
        return 1 / (count + 1), 1 / (count + 1)
    root = math.sqrt(count)
    return 1 / (count + root), 1 / (1 + root)


def option_cost(count, sized=False):
    """Matches x this / SD^2 is the variance of one option's estimate."""
    each, unchanged = shares(count, sized)
    return 1 / each + 1 / unchanged


def pair_cost(a, b, sized=False):
    """The same for an interaction, given no other interaction with either option."""
    x, y = shares(a, sized)[0], shares(b, sized)[0]
    return 1 / (x * (1 - x) * y * (1 - y))


def brief(kind, miss, target, sign=0):
    """What a claim is tested for. Sign 0 means both directions."""
    return dict(kind=kind, miss=miss, target=target, sign=sign)


def claim_level(settings, briefs):
    """One-sided error budget a claim is sized for: the level it meets when no
    other claim is real. A claim in both directions counts twice."""
    return error_budget(settings)[0] / sum(1 if b['sign'] else 2 for b in briefs)


def look_count(settings, briefs):
    """More looks save matches; each costs a restart."""
    level = claim_level(settings, briefs)
    size = lambda b: (settings['sd'] / size_target(settings, b) * (z_value(level) + z_value(b['miss']))) ** 2
    total = sum(size(b) * (9 if b['kind'] == 'pair' else 1) for b in briefs)
    largest = max(map(size, briefs))
    total = (math.sqrt(total) + math.sqrt(largest)) ** 2
    looks = next(looks for limit, looks in LOOK_STEPS if total < limit)
    # With many contexts, every look of the largest claim should still bring new matches.
    return max(2, min(looks, int(largest / (FIRST_LOOK * len(settings['contexts'])))))


def _divide(live, have, baseline, block):
    """Matches per cell so that every live claim reaches its information."""
    whole = (lambda n: max(FIRST_LOOK, math.ceil(n / block - 1e-9)) * block) if block else (lambda n: n)
    need, use = dict(have), {}
    for claim, information in live:
        if claim['kind'] == 'option':
            count = max(whole(1 / (1 / information - 1 / baseline)), claim['used'])
            use[claim['id']] = count
            need[claim['id']] = max(need.get(claim['id'], 0), count)
    for claim, information in live:
        if claim['kind'] == 'pair':
            left, arms = 1 / information - 1 / baseline, [claim['id'], claim['id'][:1], claim['id'][1:]]
            arms.sort(key=lambda cell: -need.get(cell, 0))
            while arms and need.get(arms[0], 0) * left >= len(arms):
                left -= 1 / need[arms.pop(0)]
            for cell in arms:
                need[cell] = max(need.get(cell, 0), whole(len(arms) / left))
    return need, use


def allocate(live, have, block):
    """Cheapest matches per cell for the next look, given those already played.

    ``live`` holds (claim, information). Returns totals per cell and, for each
    option claim, how many of its cell's matches it uses.
    """
    top = max(information for _, information in live) * 1.02
    weight = sum(9 if claim['kind'] == 'pair' else 1 for claim, _ in live)
    played = have.get((), 0)
    arms = {cell: n for cell, n in have.items() if cell}
    base = sum(arms.values())
    cost = lambda b: BASELINE_WEIGHT * b + sum(_divide(live, arms, b, 0)[0].values()) - base
    low = max(played, top)
    high = max(low, top * (1.5 + 1.5 * math.sqrt(weight)))
    for _ in range(18):
        a, b = low + (high - low) * .382, low + (high - low) * .618
        if cost(a) <= cost(b):
            high = b
        else:
            low = a
    baseline = (low + high) / 2
    if played > top and cost(played) <= cost(baseline):
        baseline = played
    baseline = max(played, max(FIRST_LOOK, math.ceil(baseline / block - 1e-9)) * block)
    need, use = _divide(live, arms, baseline, block)
    need[()] = baseline
    return need, use


def _claims(settings, singles, pairs, briefs):
    """Claims with their stopping rules and final information."""
    if not briefs:
        return [], None
    level, looks = claim_level(settings, briefs), look_count(settings, briefs)
    claims = []
    for cell, job in zip([(a,) for a in singles] + list(pairs), briefs):
        cells = {cell: 1, (): -1} if job['kind'] == 'option' else {cell: 1, cell[:1]: -1, cell[1:]: -1, (): 1}
        miss = KEEP_MISS * job['miss']
        rule = stopping_rule(level, miss, looks)
        claims.append(dict(job, id=cell, miss=miss, cells=cells, rule=rule, used=0,
                           information=(settings['sd'] * rule['drift'] / size_target(settings, job)) ** 2))
    return claims, dict(alpha=level, looks=looks)


def plain_briefs(settings, options, pairs, screened=None):
    """Claims without screen evidence. Without a screen the retest has the whole
    miss budget and, unless only improvements are wanted, tests both directions."""
    if screened is None:
        screened = settings.get('plan', {}).get('mode') != 'direct'
    risk, miss = error_budget(settings)
    miss = miss if screened else risk
    sign = 1 if screened or settings['direction'] == 'improve' else 0
    return ([brief('option', miss, settings['target'], sign)] * options
            + [brief('pair', miss, settings['target'], sign)] * pairs)


def full_sizes(settings, briefs):
    """Matches per cell if no claim stops early."""
    options = sum(b['kind'] == 'option' for b in briefs)
    pairs = [(1000 + 2 * i, 1001 + 2 * i) for i in range(len(briefs) - options)]
    claims, sizes = _claims(settings, range(options), pairs, briefs)
    if not claims:
        return None
    need, _ = allocate([(c, c['information']) for c in claims], {}, len(settings['contexts']))
    each = [need[c['id']] for c in claims if c['kind'] == 'option']
    pair = [need[c['id']] for c in claims if c['kind'] == 'pair']
    return dict(sizes, each=max(each, default=0), pair=max(pair, default=0), baseline=need[()],
                total=sum(need.values()), claims=claims)


def brief_cost(settings, briefs, real):
    """Expected (matches, looks); the first ``real`` claims have their target effect."""
    if not briefs:
        return 0, 0
    claims, sizes = _claims(settings, range(len(briefs)), [(0, 1)] * len(briefs), [dict(b, kind='option') for b in briefs])
    for claim, job in zip(claims, briefs):
        claim['weight'] = 9 if job['kind'] == 'pair' else 1
        claim['played'] = claim['rule']['played_real' if claims.index(claim) < real else 'played_null']
    matches = baseline = looks = 0.
    for look in range(sizes['looks']):
        t = (look + 1) / sizes['looks']
        any_live = 1 - math.prod(1 - c['played'][look] for c in claims)
        live = sum(c['weight'] * c['information'] * c['played'][look] for c in claims) / max(any_live, 1e-9)
        top = max(c['information'] for c in claims)
        ratio = max(1., math.sqrt(live / top))
        grown = max(baseline, top * t * (1 + ratio))
        matches += any_live * (grown - baseline + live * (1 + 1 / ratio) / sizes['looks'])
        baseline, looks = grown, looks + any_live
    return matches, looks


def retest_sizes(settings, options, pairs, screened=True):
    """Matches per option cell, per pair cell and for the baseline if no claim
    stops early, and per cell at the first look."""
    briefs = plain_briefs(settings, options, pairs, screened)
    full = full_sizes(settings, briefs)
    if full is None:
        return None
    first, _ = allocate([(c, c['information'] / full['looks']) for c in full['claims']], {}, len(settings['contexts']))
    return dict(each=full['each'], pair=full['pair'], baseline=full['baseline'], looks=full['looks'],
                total=full['total'], first=first)


def retest_cost(settings, options, pairs, real, screened=True):
    """(expected matches when ``real`` claims have the target effect, most matches possible)."""
    briefs = plain_briefs(settings, options, pairs, screened)
    if not briefs:
        return 0, 0
    # The retest is re-sized from the measured spread (the screen's, or its own first look's), up to the limit.
    widest = {**settings, 'sd': settings['sd'] * CEILING}
    return brief_cost(settings, briefs, real)[0], full_sizes(widest, briefs)['total']


def pair_counts(settings):
    groups = factor_groups(settings['options'])
    sizes = [len(g) for g in groups]
    total = sum(sizes)
    pairs = (total * total - sum(n * n for n in sizes)) // 2 - len(settings.get('forbidden', []))
    weights = {}
    for i, a in enumerate(sizes):
        for b in sizes[i + 1:]:
            cost = pair_cost(a, b, settings['interactions'] == 'size')
            weights[cost] = weights.get(cost, 0) + a * b
    return pairs, weights


def pair_matches(weights, sd2, target, tail, found):
    """Matches so that a target-size interaction is found this often on average."""
    need, total = z_value(tail), sum(weights.values())
    power = lambda n: sum(w * NORMAL.cdf(target * math.sqrt(n / (cost * sd2)) - need)
                          for cost, w in weights.items()) / total
    return _solve(lambda n: found - power(n), 0, 2 * max(weights) * sd2 * ((need + 5) / target) ** 2, 60)


# Expected cost of retesting a (fractional) number of surviving claims.
COUNTS = (0, 1, 2, 3, 4, 6, 8, 12, 16, 24)
PAIR_COUNTS = (0, 1, 2, 4, 8)


@lru_cache(None)
def _retest_cost_at(key, options, pairs):
    confidence, direction, target, sd, contexts = key
    settings = dict(confidence=confidence, direction=direction, target=target, sd=sd, contexts=range(contexts))
    return retest_cost(settings, options, pairs, 1)[0]


def _between(knots, value, function):
    """Linear interpolation, in proportion beyond the last knot."""
    if value > knots[-1]:
        return function(knots[-1]) * value / knots[-1]
    place = min(max(1, bisect.bisect_left(knots, value)), len(knots) - 1)
    low, high = knots[place - 1], knots[place]
    share = (value - low) / (high - low)
    a = function(low)
    return a if share <= 0 else a + share * (function(high) - a)


def expected_retest(settings, options, pairs):
    key = (settings.get('confidence', CONFIDENCE), settings['direction'], settings['target'], settings['sd'],
           len(settings['contexts']))
    return _between(PAIR_COUNTS, pairs, lambda p: _between(COUNTS, options, lambda o: _retest_cost_at(key, o, p)))


# Which options may still be real -------------------------------------------
# For an option with information I (1/variance), evidence = estimate x target x I
# is normal with mean and variance J = target^2 I if the effect has target size.
# It leaves the screen once its evidence is lower than a target-size effect
# would ever produce, except with the chance spent on that round.

@lru_cache(100000)
def _slack(roots, spends):
    """How many standard errors below target the evidence may be this round."""
    points, mass, before, alive = [0.], [1.], 0., 1.
    for i, (root, spend) in enumerate(zip(roots, spends)):
        now = root * root
        dt = max(now - before, 1e-3)
        low = _solve(lambda y: spend - (alive - _above(points, mass, dt, 1, y)), now - 7 * root - 1, now + 3 * root + 1, 34)
        if i == len(roots) - 1:
            return (now - low) / root
        ys, weights = _grid(max(low, now - 6 * root), now + 6 * root, .4 * math.sqrt(dt))
        mass = [p * w for p, w in zip(_advance(points, mass, dt, 1, ys), weights)]
        points, before, alive = ys, now, sum(mass)


def likely_z(settings):
    """Z at which an option's chance from luck falls below 1 - confidence."""
    if not KEEP_LIKELY:
        return math.inf
    return z_value(KEEP_LIKELY * error_budget(settings)[0] / (1 if settings['direction'] == 'improve' else 2))


@lru_cache(100000)
def _rounded(path):
    """Information path rounded so that similar options share one boundary."""
    roots, last = [], 0.
    for value in path:
        last = max(last + .05, round(math.sqrt(value) * 10) / 10)
        roots.append(round(last, 2))
    return tuple(roots)


def passes(evidence, path, spends, likely=math.inf):
    """Could this evidence still come from a target-size effect, or is it likely real anyway?"""
    root = math.sqrt(path[-1])
    if evidence >= likely * root:
        return True
    roots = _rounded(path)
    return roots[-1] < .3 or evidence >= path[-1] - _slack(roots, spends) * root


def lookahead(settings, groups, unit, left, most):
    """Best size for one last round: (matches, matches plus retest).

    ``groups`` holds [evidence, information now, cost per match, weight, is pair].
    """
    miss, likely = z_value(left), (likely_z(settings), math.inf)
    weight_all = sum(g[3] for g in groups)
    prepared = []
    for evidence, now, cost, weight, pair in groups:
        mix = [(1 - 2 * (share := min(.2, PRIOR_REAL / weight_all)), 0.), (share, .5), (share, 1.)]
        mix = [(p * math.exp(min(60, d * evidence - d * d * now / 2)), d) for p, d in mix]
        whole = sum(p for p, _ in mix)
        prepared.append((evidence, now, 1 / (cost * unit), pair, [(weight * .5 * p / whole, d) for p, d in mix]))
    best = None
    for size in GRID:
        if size > most:
            break
        counts = [0., 0.]
        for evidence, now, rate, pair, mix in prepared:
            gain = size * rate
            then = now + gain
            root = math.sqrt(then)
            short = min(then - miss * root, likely[pair] * root) - evidence
            scale = 1 / math.sqrt(2 * gain)
            counts[pair] += sum([p * math.erfc((short - d * gain) * scale) for p, d in mix])
        total = size + RESTART + expected_retest(settings, *counts)
        if best is None or total < best[1]:
            best = (size, total)
        elif size > best[1]:
            break
    return best


def _whole(settings, size):
    contexts = len(settings['contexts'])
    return max(1, math.ceil(size / contexts)) * contexts


def make_plan(settings):
    """Choose the cheapest plan that keeps both guarantees. Adds it to settings.

    Sizes assume the noise in settings['sd']; evaluate() updates the typical
    count from the measured noise once screen matches exist.
    """
    options, groups = settings['options'], factor_groups(settings['options'])
    m, contexts = len(options), len(settings['contexts'])
    one_sided = settings['direction'] == 'improve'
    risk, _ = error_budget(settings)
    sd2, target = settings['sd'] ** 2, screen_target(settings)
    direct = retest_cost(settings, m, 0, min(1, m), screened=False)
    pair_total, pair_costs = pair_counts(settings) if len(groups) > 1 else (0, {})
    size_pairs = settings['interactions'] == 'size'
    if size_pairs and not pair_total:
        raise ValueError('组合效应至少需要两项不同的设置')
    best = dict(mode='direct', screen=0, first=0, typical=direct[0], maximum=direct[1])
    if len(groups) > 1:
        sides = 1 if one_sided else 2
        singles = {}
        for group in groups:
            cost = option_cost(len(group), size_pairs)
            singles[cost] = singles.get(cost, 0) + len(group) * sides
        start = [[0., 0., cost, weight, 0] for cost, weight in singles.items()]
        if size_pairs:
            start += [[0., 0., cost, weight * sides, 1] for cost, weight in pair_costs.items()]
        size, total = lookahead(settings, start, sd2 / target ** 2, screen_miss(settings), math.inf)
        total -= RESTART
        # Every option must be seen a few times before anything is dropped.
        least = 5 / min(shares(len(g), size_pairs)[0] for g in groups)
        first = _whole(settings, max(size * (FIRST_SIZED if size_pairs else FIRST), least, contexts * 4))
        cap = max(first, _whole(settings, size * CAP))
        if size_pairs or total < best['typical']:
            worst = retest_cost(settings, min(m, MAX_OPTIONS), MAX_SIZED_PAIRS if size_pairs else MAX_PAIRS, 1)[1]
            best = dict(mode='pooled', screen=cap, first=first, typical=total, maximum=cap + worst)
            # A short opening block measures this run's spread; the rest of the first round is then
            # sized for it. ``first`` is that block, ``sized_first`` the round at the assumed spread.
            # Its tactics come out of the first round's, so it is not used when the design needs a larger one.
            pilot = _whole(settings, max(PILOT, 2 * m, least, contexts * 4))
            if PILOT and pilot <= PILOT_SHARE * first and pilot <= PILOT_LIMIT * PILOT:
                best.update(first=pilot, sized_first=first, pilot=pilot)
            tail = .25 / max(1, pair_total) / sides
            best['pair_target'] = _solve(lambda x: pair_matches(pair_costs, sd2, x, tail, 1 - .8 * risk) - size, .001, 20, 40)
    best['typical'], best['maximum'] = round(best['typical']), round(best['maximum'])
    # One option at a time, each with its own baseline and no early stopping.
    tail = risk / m / (1 if one_sided else 2)
    best['separate'] = round(4 * m * sd2 * ((z_value(tail) + z_value(risk)) / settings['target']) ** 2)
    # ``typical`` and ``maximum`` are for this spread until the run has measured its own.
    best['assumed_sd'] = settings['sd']
    settings['plan'] = best
    return best


class _Prices(dict):
    def __init__(self, sized):
        self.sized = sized

    def __missing__(self, counts):
        self[counts] = (option_cost if len(counts) == 1 else pair_cost)(*counts, self.sized)
        return self[counts]


def next_step(settings, state, stats):
    """What to do after a finished round.

    ``state`` holds the hypotheses still alive, {(options, sign): information so
    far}, the miss chances spent and the matches used. ``stats`` maps options (or
    pairs) to (estimate, standard error). Returns the new state with either
    ``stop`` and the shortlist, or the active options and size of the next round.
    """
    target = screen_target(settings)
    left = screen_miss(settings) - sum(state['spent'])
    plan_sd2 = settings['sd'] ** 2
    # The retest will be sized from the measured spread, so cost it with that too.
    settings = {**settings, 'sd': min(SD_RANGE[1], max(SD_RANGE[0], round(20 * math.sqrt(state['sd2'])) / 20))}
    plan = settings['plan']
    if state.get('pilot'):
        # Nothing is dropped after the opening block: it only sets the size of the first round.
        size = _whole(settings, plan['sized_first'] * state['sd2'] / plan_sd2) - plan['pilot']
        if size >= RESTART:
            return dict(stop=False, alive=state['alive'], spent=state['spent'], active=state['active'],
                        size=min(plan['screen'] - plan['pilot'], size))
    now = {}
    for (who, sign), path in state['alive'].items():
        if who in stats:
            estimate, error = stats[who][:2]
            info = (target / error) ** 2
            now[who, sign] = (sign * estimate / target * info, path + (info,))
        else:
            now[who, sign] = (0., path + (path[-1] if path else 0.,))
    likely = (likely_z(settings), math.inf)
    final = {key for key, value in now.items() if passes(*value, state['spent'] + (left,), likely[len(key[0]) - 1])}
    rounds = len(state['spent']) + 1
    chosen = lambda pair: len({who for who, _ in final if (len(who) == 2) == pair})
    stop = dict(stop=True, final=final, evidence={key: now[key][0] for key in final})
    room = settings['plan']['screen'] - state['used']
    if not final or rounds >= MAX_ROUNDS or room < len(settings['contexts']):
        return stop
    best = None
    sized = settings['interactions'] == 'size'
    for share in SPEND:
        # Spending more now concentrates the next round; spending less keeps it safer.
        spend = left * share
        keep = {key: value for key, value in now.items()
                if passes(*value, state['spent'] + (spend,), likely[len(key[0]) - 1])}
        active = sorted({option for who, _ in keep for option in who})
        groups = {}
        for option in active:
            groups.setdefault(settings['options'][option]['factor'], []).append(option)
        count = {option: len(g) for g in groups.values() for option in g}
        prices = _Prices(sized)
        bins = {}
        for (who, _), (evidence, path) in keep.items():
            price = prices[tuple(count[o] for o in who)]
            key = (evidence, path[-1], price, len(who) - 1)
            if len(keep) > 400:
                key = (round(evidence * 2) / 2, round(path[-1] * 2) / 2, float(round(price)), len(who) - 1)
            bins[key] = bins.get(key, 0) + 1
        step = lookahead(settings, [[e, j, c, w, p] for (e, j, c, p), w in bins.items()],
                         state['sd2'] / target ** 2, left - spend, room)
        if step and (best is None or step[1] < best[0]):
            best = (step[1], step[0], spend, keep, active)
    if best is None or best[0] >= expected_retest(settings, chosen(False), chosen(True)):
        return stop
    _, size, spend, keep, active = best
    if rounds + 1 < MAX_ROUNDS:
        size = max(size * STEP_SHARE, min(size, RESTART))
    return dict(stop=False, alive={key: path for key, (_, path) in keep.items()}, spent=state['spent'] + (spend,),
                active=tuple(active), size=min(room, _whole(settings, size)))


# Pooled design -------------------------------------------------------------

@lru_cache(16)
def _design(key, size, contexts, factors, forbidden, sized):
    rng = random.Random(key)
    columns = []
    for group in factors:
        each, _ = shares(len(group), sized)
        count = min(size // len(group), max(1, round(each * size)))
        column = [option for option in group for _ in range(count)]
        column += [None] * (size - len(column))
        rng.shuffle(column)
        columns.append(column)
    banned = {}
    for a, b in forbidden:
        banned.setdefault(a, set()).add(b)
        banned.setdefault(b, set()).add(a)

    def allowed(row):
        chosen = set(row)
        return not any(banned.get(option, chosen) & chosen for option in chosen if option in banned)

    rows = []
    for cells in zip(*columns):
        cells = list(cells)
        attempts = 0
        while not allowed([c for c in cells if c is not None]):
            attempts += 1
            for place, group in enumerate(factors):
                each, _ = shares(len(group), sized)
                draw = rng.random()
                cells[place] = group[int(draw / each)] if draw < each * len(group) and attempts < 500 else None
        rows.append(tuple(c for c in cells if c is not None))
    order = [i % contexts for i in range(size)]
    rng.shuffle(order)
    return tuple(rows), tuple(order)


def _rows(settings, number, count, active):
    """Combined tactics of one round: ``count`` distinct ones over ``active``."""
    groups = {}
    for option in active:
        groups.setdefault(settings['options'][option]['factor'], []).append(option)
    return _design(settings['design_key'] if number == 0 else f'{settings["design_key"]}/{number}', count,
                   len(settings['contexts']), tuple(tuple(g) for g in groups.values()),
                   tuple(tuple(p) for p in settings.get('forbidden', [])),
                   settings['interactions'] == 'size')


def distinct(number, size, pilot=0):
    """Distinct tactics in a round; all rounds together stay within the limit.

    With an opening block of ``pilot`` matches, the round after it is the large one.
    """
    later = MAX_DESIGNS // 10
    if pilot:
        number -= 1
    if number < 0:
        return min(size, pilot)
    return max(1, min(size, later if number else MAX_DESIGNS - later * (MAX_ROUNDS - 1) - pilot))


def design(settings):
    """Active options and match context for every tactic of the first round."""
    return _rows(settings, 0, distinct(0, settings['plan']['first'], settings['plan'].get('pilot', 0)), range(len(settings['options'])))


def design_digest(settings):
    return hashlib.sha256(repr(design(settings)).encode()).hexdigest()


# Labels and seeds ----------------------------------------------------------

def seed_at(settings, index):
    return (settings['seed_start'] + index * settings['seed_step']) % (1 << 32)


def cell_label(cell, context):
    return 'C' + '-'.join(f'{option:03d}' for option in cell) + f'x{context:03d}'


def round_label(number, row, count, active):
    """Later rounds depend on results, so their labels carry the active options."""
    if number == 0:
        return f'P{row:05d}'
    return f'P{row:05d}-{number}-{count}-{sum(1 << option for option in active):x}'


def parse_label(settings, label):
    """(active options, context) of any match configuration in this plan."""
    if label[0] == 'P':
        parts = label[1:].split('-')
        if len(parts) == 1:
            rows, contexts = design(settings)
        else:
            mask = int(parts[3], 16)
            rows, contexts = _rows(settings, int(parts[1]), int(parts[2]),
                                   tuple(o for o in range(len(settings['options'])) if mask >> o & 1))
        return rows[int(parts[0])], contexts[int(parts[0])]
    cell, context = label[1:].split('x')
    return tuple(int(part) for part in cell.split('-') if part), int(context)


def retest_match(settings, cell, index):
    """Match ``index`` of every cell has the same seed. In this engine a seed shared by different
    tactics gives unrelated matches (correlation .003 over 9,500 recorded matches), so the retest
    treats cells as independent."""
    return (cell_label(cell, index % len(settings['contexts'])),
            seed_at(settings, settings['plan']['screen'] + index))


# Screen analysis -----------------------------------------------------------

def _inverse(matrix):
    """Inverse of a positive definite matrix (Gauss-Jordan, in place)."""
    rows = [row[:] for row in matrix]
    for i in range(len(rows)):
        lead = rows[i]
        factor = 1 / lead[i]
        lead[i] = 1.
        lead = rows[i] = [value * factor for value in lead]
        for j, row in enumerate(rows):
            value = row[i]
            if j != i and value:
                row[i] = 0.
                rows[j] = [a - value * b for a, b in zip(row, lead)]
    return rows


def _rescale(inverse, place, change):
    """Inverse after adding ``change`` to one diagonal entry."""
    line = inverse[place][:]
    factor = change / (1 + change * line[place])
    return [[a - factor * x * b for a, b in zip(row, line)] if x else row for row, x in zip(inverse, line)]


def fit_screen(settings, data):
    """Regression of every screen match on its active options and context.

    ``data`` lists (active options, context, matches, sum, sum of squares) per
    distinct tactic. The other options are treated as small random effects
    unless they look large. That costs far less precision than estimating all
    of them freely, and each option's own estimate is still not shrunk.
    """
    contexts, m = len(settings['contexts']), len(settings['options'])
    width = contexts + m
    n = sum(item[2] for item in data)
    if n < 10 + contexts:
        return None
    sd2 = settings['sd'] ** 2
    small, large = sd2 / (SMALL * settings['target']) ** 2, sd2 / (LARGE * settings['target']) ** 2
    ridge = [1e-3] * contexts + [small] * m
    gram, right = [[0.] * width for _ in range(width)], [0.] * width
    actives, squares = [], 0.
    centre = math.fsum(item[3] for item in data) / n
    totals = [total - count * centre for _, _, count, total, _ in data]
    for (row, context, count, total, square), value in zip(data, totals):
        active = [context] + [contexts + option for option in row]
        actives.append(active)
        squares += square - 2 * centre * total + count * centre * centre
        for a in active:
            right[a] += value
            line = gram[a]
            for b in active:
                line[b] += count
    matches = [gram[i][i] for i in range(width)]
    for i in range(width):
        gram[i][i] += ridge[i]
    inverse = _inverse(gram)
    beta = [sum(a * b for a, b in zip(line, right)) for line in inverse]

    def own(place):
        """The option's information and estimate without its own prior."""
        info = 1 / inverse[place][place] - ridge[place]
        return info, beta[place] / inverse[place][place] / info if info > 1e-6 else 0.
    # Variance from this first fit, where every other option has the same prior, so the fit is
    # linear in the results. Divisor n - 2 tr(H) + tr(H^2) is then unbiased when the other
    # options do nothing, and real effects among them can only raise it. (n - tr(H), or a fit
    # that frees the options that look large, reads too low when options are many.)
    explained = sum(b * (2 * r) for b, r in zip(beta, right)) - sum(
        item[2] * sum(beta[a] for a in active) ** 2 for item, active in zip(data, actives))
    df = max(1., n - width + sum(a * a * ridge[j] * r for line, r in zip(inverse, ridge) for j, a in enumerate(line)))
    variance = max(1e-9, (squares - explained) / df)
    if small > large:
        for option in range(m):
            place = contexts + option
            info, estimate = own(place)
            if matches[place] and estimate * estimate * info > LARGE_Z ** 2 * sd2:
                inverse = _rescale(inverse, place, large - ridge[place])
                ridge[place] = large
                beta = [sum(a * b for a, b in zip(line, right)) for line in inverse]
    residual = [value - item[2] * sum(beta[a] for a in active) for item, active, value in zip(data, actives, totals)]
    effects = []
    for option in range(m):
        place = contexts + option
        info, estimate = own(place)
        if matches[place] < 2 or info < .5:
            effects.append(None)
            continue
        error = math.sqrt(variance / info)
        effects.append(dict(delta=estimate, error=error, z=student_to_z(estimate / error, df), matches=int(matches[place])))
    return dict(actives=actives, residual=residual, inverse=inverse, variance=variance, df=df, effects=effects,
                contexts=contexts, matches=n, counts=[item[2] for item in data])


def chance(z, one_sided):
    return .5 * math.erfc(z / math.sqrt(2)) if one_sided else math.erfc(abs(z) / math.sqrt(2))


def pair_effects(settings, fit, wanted=None, least=0., exact=200):
    """{pair: (estimate, error, matches)} of two-factor interactions.

    A pair's information is computed exactly for the ``exact`` strongest pairs.
    For the rest it is taken from the pair's own two options, corrected by the
    average ratio in a sample. Pairs weaker than ``least`` map to None.
    """
    options, contexts, counts = settings['options'], fit['contexts'], fit['counts']
    m, n = len(options), fit['matches']
    members = [set() for _ in range(m)]
    for row, active in enumerate(fit['actives']):
        for place in active[1:]:
            members[place - contexts].add(row)
    each = [sum([counts[row] for row in rows]) for rows in members]
    residual, inverse, variance = fit['residual'], fit['inverse'], fit['variance']
    if wanted is None:
        wanted = [(a, b) for a in range(m) for b in range(a + 1, m) if options[a]['factor'] != options[b]['factor']]

    def information(a, b):
        cross = {}
        for row in members[a] & members[b]:
            count = counts[row]
            for place in fit['actives'][row]:
                cross[place] = cross.get(place, 0) + count
        explained = 0.
        for i, x in cross.items():
            line = inverse[i]
            explained += x * sum([line[j] * y for j, y in cross.items()])
        return cross[contexts + a] - explained

    rough, result = {}, {}
    for a, b in wanted:
        if fit['effects'][a] is None or fit['effects'][b] is None:
            continue
        shared = members[a] & members[b]
        matches = sum([counts[row] for row in shared])
        if matches < 8:
            continue
        total = math.fsum([residual[row] for row in shared])
        if abs(total) < least * math.sqrt(variance * matches):
            result[a, b] = None
            continue
        # Information left after the averages of the two options.
        x, y = each[a], each[b]
        inner = matches - x * y / n
        spread = (x - x * x / n) * (y - y * y / n) - inner * inner
        if spread <= 0:
            continue
        u, v = matches - matches * x / n, matches - matches * y / n
        left = matches - matches * matches / n - (
            u * u * (y - y * y / n) + v * v * (x - x * x / n) - 2 * u * v * inner) / spread
        if left > .01:
            rough[a, b] = (total, left, matches)
    order = sorted(rough, key=lambda pair: (-abs(rough[pair][0]) / math.sqrt(rough[pair][1]), pair))
    precise = {pair: information(*pair) for pair in order[:exact]}
    rest = order[exact:]
    sample = rest[::max(1, len(rest) // 50)]
    ratio = sum(information(*pair) / rough[pair][1] for pair in sample) / len(sample) if sample else 1.
    for pair, (total, left, matches) in rough.items():
        left = precise.get(pair, left * ratio)
        if left >= 2:
            result[pair] = (total / left, math.sqrt(variance / left), matches)
    return result


def find_pairs(settings, fit):
    """Two-factor interactions strong enough in the screen to deserve a retest.

    Half the budget goes to pairs with a promising parent, half to all others,
    so a pair whose options look harmless alone can still be found.
    """
    one_sided = settings['direction'] == 'improve'
    parent = [e is not None and chance(e['z'], False) < .05 for e in fit['effects']]
    # Weaker sums cannot pass: a pair keeps at least a third of its matches.
    effects = pair_effects(settings, fit, least=1.14)
    kinds = [0, 0]
    for a, b in effects:
        kinds[0 if parent[a] or parent[b] else 1] += 1
    found = []
    for (a, b), effect in effects.items():
        if effect is None:
            continue
        kind = 0 if parent[a] or parent[b] else 1
        p = chance(student_to_z(effect[0] / effect[1], fit['df'] - 1), one_sided)
        if p * kinds[kind] < PAIR_FALSE / 2:
            found.append(dict(pair=(a, b), delta=effect[0], error=effect[1], p=p, matches=effect[2], rank=p * kinds[kind]))
    return sorted(found, key=lambda row: (row['rank'], row['pair'])), sum(kinds)


# Retest analysis -----------------------------------------------------------

def _adjust(claims):
    """False-discovery-rate adjusted value of every claim (Benjamini-Hochberg).

    ``tails`` of a claim maps each direction it may be claimed in to its
    p-value, so a claim tested both ways is two directional claims, and claiming
    the wrong direction counts as a false claim. Directional claims of one kind
    and direction form a group: their estimates share the baseline with the same
    sign, so they rise and fall together, which the step-up needs. In a group
    the j-th smallest p becomes p * (all directional claims) / j, then no larger
    than the next one's. That is the step-up at level risk * group / all in each
    group; the false share of all claims is at most the sum of the groups', so
    at most risk * (true nulls) / all whatever the dependence between groups.
    Sets ``q`` per direction, ``adjusted`` (the smaller) and ``side`` (its direction).
    """
    total = sum(len(claim['tails']) for claim in claims)
    groups = {}
    for number, claim in enumerate(claims):
        claim['q'] = {}
        for sign, p in claim['tails'].items():
            groups.setdefault((claim['kind'], sign), []).append((p, number, sign))
    for group in groups.values():
        group.sort(reverse=True)
        value = 1.
        for place, (p, number, sign) in enumerate(group):
            value = min(value, p * total / (len(group) - place))
            claims[number]['q'][sign] = value
    for claim in claims:
        claim['side'], claim['adjusted'] = min(claim['q'].items(), key=lambda item: (item[1], -item[0]))


def screen_briefs(settings, fit, found, singles, pairs):
    """Direction and size of each shortlisted claim, from the screen alone.

    ``fit['effects'][option]['delta']`` and the ``found`` rows (pair, delta) are
    the screen's estimates.
    """
    _, miss = error_budget(settings)
    target = settings['target']
    jobs = [brief('option', miss, target, 1 if fit['effects'][option]['delta'] >= 0 else -1) for option in singles]
    rows = {row['pair']: row for row in found}
    for pair in pairs:
        row, size = rows[pair], target
        if settings['interactions'] != 'size':
            # An unsized screen only flags large interactions: retest for most of the size it reported.
            size = max(target, min(PAIR_SHRINK * abs(row['delta']), settings['plan']['pair_target']))
        jobs.append(brief('pair', miss, size, 1 if row['delta'] >= 0 else -1))
    return jobs


CEILING = 1.25         # the 'at most' count allows for a spread this many times the current one
RESIZE_MINIMUM = 30    # degrees of freedom a spread needs before sizes follow it
SHARE_TOLERANCE = .25  # a later look this far above its planned share of the information is tested by the simple rule
FIRST_SHARES = (.1, 1.9)  # range of the first look's information, as a share of its plan, that the bounds follow
SPREAD_CHANGE = .15    # a claim's measured spread this far from the sized one is flagged
RANGE_LEVEL = .975     # ranges shown are always 95%
RANGE_Z = 1.959964


def look_budget(look, looks):
    """Share of a claim's error budget that look ``look`` may spend on its own."""
    return _spend(1., (look + 1) / looks, GAMMA_SUCCESS) - (_spend(1., look / looks, GAMMA_SUCCESS) if look else 0.)


def claim_bounds(claim, level, looks):
    """One-sided Z needed at each look. From the first look whose information was not
    the planned share (``loose``), each look has its own part of the budget: together
    they cannot spend more than the whole, whatever the information at each look."""
    bounds = list(success_bounds(level, looks, claim['first']))
    if claim['loose'] is not None:
        for look in range(claim['loose'], looks):
            bounds[look] = z_value(level * look_budget(look, looks))
    return bounds


def claim_p(claim, sign, looks):
    """Smallest one-sided error budget at which this claim's path would have been a success."""
    path = [x * sign for x in claim['path']]
    exact = len(path) if claim['loose'] is None else claim['loose']
    best = sequential_p(path[:exact], looks, claim['first']) if exact else 1.
    for look in range(exact, len(path)):
        best = min(best, chance(path[look], True) / look_budget(look, looks))
    return best


def retest(settings, singles, pairs, cells, briefs=None):
    """Replay every look. Returns claims, matches still needed and the look."""
    if briefs is None:
        briefs = plain_briefs(settings, len(singles), len(pairs))
    claims, sizes = _claims(settings, singles, pairs, briefs)
    for claim in claims:
        claim.update(path=[], estimates=[], tails={sign: 1. for sign in ((claim['sign'],) if claim['sign'] else (1, -1))},
                     p=1., adjusted=1., state='running', look=None, delta=None, error=None)
        claim.update(side=max(claim['tails']), level=sizes['alpha'], first=1., loose=None, spread=None, short=False, share=math.inf)
    if not claims:
        return claims, [], 0, sizes
    contexts, looks = len(settings['contexts']), sizes['looks']
    risk, _ = error_budget(settings)
    total = sum(len(claim['tails']) for claim in claims)
    have = {}
    for look in range(looks):
        active = [claim for claim in claims if claim['state'] == 'running']
        if not active:
            return claims, [], look, sizes
        have, use = allocate([(c, c['information'] * (look + 1) / looks) for c in active], have, contexts)
        for claim in active:
            claim['used'] = use.get(claim['id'], 0)
        missing = []
        for cell in sorted(have):
            waiting = [index for index in range(have[cell]) if index not in cells.get(cell, {})]
            missing += [((place + 1) / len(waiting), cell, index) for place, index in enumerate(waiting)]
        if missing:
            # Every cell advances together, so numbers shown between looks are comparable.
            return claims, [(cell, index) for _, cell, index in sorted(missing)], look, dict(sizes, have=have)
        # Each cell has its own spread, within opponent and venue: options may be noisier than the baseline.
        # Cells are independent: a seed shared by different tactics gives unrelated matches in this engine.
        spread = {}
        for cell, count in have.items():
            data, squares, df = cells[cell], 0., 0
            for context in range(contexts):
                part = [data[i] for i in range(context, count, contexts)]
                average = math.fsum(part) / len(part)
                squares += math.fsum((x - average) ** 2 for x in part)
                df += len(part) - 1
            spread[cell] = (squares / df if df else 0., df)
        common_df = sum(df for _, df in spread.values())
        common = sum(value * df for value, df in spread.values()) / max(1, common_df)
        for claim in active:
            delta, parts, thin = 0., [], 0.
            for cell, weight in claim['cells'].items():
                count = claim['used'] if claim['kind'] == 'option' and cell else have[cell]
                claim.setdefault('counts', {})[cell] = count  # the matches behind the claim's latest estimate, for display
                delta += weight * math.fsum(cells[cell][i] for i in range(count)) / count
                parts.append((spread[cell][0] / count, spread[cell][1]))
                thin += 1 / count
            variance = sum(part for part, _ in parts)
            error = math.sqrt(variance)
            # Welch-Satterthwaite degrees of freedom; no spread at all is no evidence.
            df = variance ** 2 / sum(part ** 2 / df for part, df in parts if part) if variance > 0 else 0
            z = student_to_z(delta / error, df) if df > 0 else 0.
            claim['path'].append(z)
            # The error that makes estimate / error the normal score the bounds are for.
            claim['estimates'].append((delta, abs(delta / z) if z else error))
            # Spread per match that gives this error with these counts. It depends on the spreads
            # within cells only, not on any average, so letting sizes and rules follow it does not
            # favour either direction.
            goal = size_target(settings, claim)
            claim['spread'] = math.sqrt(variance / thin)
            claim['short'] = False
            if df < RESIZE_MINIMUM:
                # Too few matches for the claim's own spread: size from every cell's together.
                variance = common * thin if common_df >= RESIZE_MINIMUM else 0.
            if variance > 0:
                if look == 0:
                    # The first look's real share of the information replaces the planned one, and
                    # every later bound is worked out again for it (rounded down, the cautious side:
                    # later looks are then taken to add more than they do). The new rule needs
                    # slightly different information, which moves the share again.
                    for _ in range(2):
                        share = looks * (goal / claim['rule']['drift']) ** 2 / variance
                        claim['first'] = min(FIRST_SHARES[1], max(FIRST_SHARES[0], math.floor(10 * share) / 10))
                        claim['rule'] = stopping_rule(sizes['alpha'], claim['miss'], looks, claim['first'])
                share = (goal / claim['rule']['drift']) ** 2 / variance / look_times(looks, claim['first'])[look]
                if look:
                    # The bounds stay valid while no look has a larger share of its planned
                    # information than an earlier one had: the looks then overlap more than
                    # planned, which can only lower the chance of a false success.
                    claim['short'] = share < 1 - SHARE_TOLERANCE
                    if claim['loose'] is None and share > claim['share'] * (1 + SHARE_TOLERANCE):
                        claim['loose'] = look
                claim['share'] = min(claim['share'], share)
                # Later looks are sized for the spread measured so far, up or down.
                claim['information'] = min(variance / thin, SD_LIMITS[1] ** 2) * (claim['rule']['drift'] / goal) ** 2
            for sign in claim['tails']:
                claim['tails'][sign] = claim_p(claim, sign, looks)
            claim['p'] = min(1., len(claim['tails']) * min(claim['tails'].values()))
            claim.update(delta=delta, error=error, look=look)
        _adjust(claims)
        for claim in active:
            z = claim['path'][-1]
            strength = z * claim['sign'] if claim['sign'] else abs(z)
            # A claim short of its planned information is not stopped for weak evidence: its next
            # look is larger and catches up.
            if look == looks - 1 or strength < claim['rule']['lower'][look] and not claim['short']:
                claim['state'] = 'unproven'
        # p-values never rise, so a real claim stays real; one that stopped
        # unproven is still admitted once enough others are real.
        real = {}
        for claim in claims:
            for sign, q in claim['q'].items():
                if q <= risk:
                    real[claim['kind'], sign] = real.get((claim['kind'], sign), 0) + 1
            if claim['adjusted'] <= risk:
                claim['state'] = 'real'
        for claim in claims:
            # The level this claim's group is tested at, given how many of it are real.
            claim['level'] = risk * max(1, real.get((claim['kind'], claim['side']), 0)) / total
    return claims, [], looks, sizes


def running_estimate(claim, cells, sd, contexts=1):
    """Estimate from every match so far, with the spread measured in those matches
    (``sd`` until a cell has enough of them). For display: decisions use the looks only."""
    counts = {cell: len(cells.get(cell, {})) for cell in claim['cells']}
    if min(counts.values()) < LIVE_MINIMUM:
        return None
    delta, variance = 0., 0.
    for cell, weight in claim['cells'].items():
        values, squares, df = list(cells[cell].values()), 0., 0
        delta += weight * math.fsum(values) / counts[cell]
        for context in range(contexts):
            part = values[context::contexts]
            if len(part) > 1:
                average = math.fsum(part) / len(part)
                squares += math.fsum((x - average) ** 2 for x in part)
                df += len(part) - 1
        variance += (squares / df if df >= LIVE_MINIMUM - contexts else sd ** 2) / counts[cell]
    error = math.sqrt(variance)
    if not error:
        return None
    return dict(delta=delta, error=error, low=delta - RANGE_Z * error, high=delta + RANGE_Z * error,
                p=chance(delta / error * claim['sign'], True) if claim['sign'] else chance(delta / error, False))


def _average(upper, lower, drift, first=1.):
    """Mean of a claim's estimate (score over the square root of its information share)
    over every way the rule can stop, for this drift."""
    looks, times = len(upper), look_times(len(upper), first)
    points, mass, before, mean = [0.], [1.], 0., 0.
    for i, t in enumerate(times):
        root, step = math.sqrt(t), t - before
        high, wide = upper[i] * root, math.sqrt(step)
        low = high if i == looks - 1 else min(lower[i] * root, high)
        for x, weight in zip(points, mass):
            centre = x + drift * step
            up, down = (high - centre) / wide, (low - centre) / wide
            above, below = .5 * math.erfc(up / math.sqrt(2)), .5 * math.erfc(-down / math.sqrt(2))
            density = (math.exp(-.5 * up * up) - math.exp(-.5 * down * down)) / math.sqrt(2 * math.pi)
            mean += weight * (centre * (above + below) + wide * density) / t
        if high - low < 1e-9:
            break
        ys, weights = _grid(max(low, drift * t - 8 * root), high, .3 * math.sqrt(min(step, times[i + 1] - t)))
        mass = [p * w for p, w in zip(_advance(points, mass, step, drift, ys), weights)]
        points, before = ys, t
    return mean


def _beyond(z, look, rule, drift, first):
    """Chance of an outcome above this one: success at an earlier look, or a higher score at this look."""
    upper = list(rule['upper'])
    upper[look] = z
    lower = rule['lower'][:look] + tuple(min(x, z) for x in rule['lower'][look:])
    return sum(_path(upper, drift, lower=lower, first=first)[0][:look + 1])


@lru_cache(4096)
def shown_estimate(z, look, alpha, miss, looks, first=1.):
    """(estimate, low, high) of a stopped claim, as drifts: times the error at full information
    they are effects.

    A rule that stops on strong evidence makes the plain estimate read high. The estimate
    shown is the drift at which the plain estimate, averaged over every way the rule can
    stop, equals the one seen. The range is the 95% one of the outcome's place among all
    outcomes of the rule (earlier success above later, then by score), so it holds 95% of
    the time whatever the stopping.
    """
    rule = stopping_rule(alpha, miss, looks, first)
    centre = z / math.sqrt(look_times(looks, first)[look])
    low, high = (_solve(lambda d: share - _beyond(z, look, rule, d, first), centre - 8, centre + 8, 26)
                 for share in (1 - RANGE_LEVEL, RANGE_LEVEL))
    middle = _solve(lambda d: centre - _average(rule['upper'], rule['lower'], d, first), centre - 8, centre + 8, 26)
    return middle, low, high


def claim_entry(settings, claim, sizes, cells):
    """What the table shows for one retested claim.

    p: chance of evidence this strong by now if the claim had no effect (in its
    direction; doubled when both are tested). adjusted: the smallest share of
    false claims the user could have asked for and still see this claim as real.
    raw: the estimate at its last look. delta, low, high: the estimate and 95% range
    to show (see shown_estimate); for a claim whose looks left their planned sizes
    by more than the tolerance, the plain estimate and range of its last look.
    """
    entry = dict(state=claim['state'], look=claim['look'], p=claim['p'], adjusted=claim['adjusted'],
                 side=claim['side'], matches=len(cells.get(claim['id'], {})))
    if claim['state'] == 'running':
        entry['live'] = running_estimate(claim, cells, settings['sd'], len(settings['contexts']))
    if claim['delta'] is None:
        return entry
    # The tests use the spread measured in the claim's own matches at every look; the sizes were
    # first worked out for settings['sd'] and follow the measured spread from then on.
    entry.update(spread=claim['spread'], spread_changed=abs(claim['spread'] / settings['sd'] - 1) > SPREAD_CHANGE,
                 spread_problem=claim['spread'] > SD_LIMITS[1])
    looks, sign, level, look = sizes['looks'], claim['side'], round(claim['level'], 9), claim['look']
    delta, error = claim['estimates'][-1]
    entry.update(raw=delta, delta=delta, low=delta - RANGE_Z * error, high=delta + RANGE_Z * error)
    # With no spread at all there is no error to scale by: the plain estimate stays.
    if claim['state'] != 'running' and claim['loose'] is None and error:
        z = sign * claim['path'][-1]
        full = error * math.sqrt(look_times(looks, claim['first'])[look])
        middle, low, high = (sign * full * x for x in shown_estimate(
            round(z, 3), look, level, claim['miss'], looks, claim['first']))
        entry.update(delta=middle, low=min(low, high), high=max(low, high))
    return entry


# Whole experiment ----------------------------------------------------------

def split_runs(settings, runs):
    """Sort recorded matches into the screen and the retest cells."""
    inverse_step = pow(settings['seed_step'], -1, 1 << 32)
    screen, cells = {}, {}
    first = settings['plan']['screen']
    context_side = [context['side'] for context in settings['contexts']]
    for run in runs:
        if not run.get('verified'):
            continue
        index = ((run['seed'] - settings['seed_start']) * inverse_step) % (1 << 32)
        label, teams = run['variant'], run['statistics']['teams']
        cell, context = parse_label(settings, label)
        side = context_side[context]
        value = teams[side]['xg'] - teams[1 - side]['xg']
        if label[0] == 'P':
            screen[index] = value
        else:
            cells.setdefault(cell, {})[index - first] = value
    return screen, cells


def start_state(settings):
    signs = (1,) if settings['direction'] == 'improve' else (1, -1)
    options = settings['options']
    alive = {((o,), sign): () for o in range(len(options)) for sign in signs}
    if settings['interactions'] == 'size':
        banned = {tuple(sorted(p)) for p in settings.get('forbidden', [])}
        for a in range(len(options)):
            for b in range(a + 1, len(options)):
                if options[a]['factor'] != options[b]['factor'] and (a, b) not in banned:
                    for sign in signs:
                        alive[(a, b), sign] = ()
    return dict(alive=alive, spent=(), used=0, sd2=settings['sd'] ** 2, pilot=bool(settings['plan'].get('pilot')),
                active=tuple(range(len(options))))


def _collect(settings, rounds, values):
    """Matches per distinct tactic over all rounds, for the regression."""
    data = []
    for number, (offset, size, count, active) in enumerate(rounds):
        rows, order = _rows(settings, number, count, active)
        cells = [[0, 0., 0.] for _ in rows]
        for i in range(size):
            value = values.get(offset + i)
            if value is not None:
                cell = cells[i % count]
                cell[0] += 1
                cell[1] += value
                cell[2] += value * value
        data += [(row, context, *cell) for row, context, cell in zip(rows, order, cells) if cell[0]]
    return data


@lru_cache(64)
def _after_round(key):
    """Decision after the last of these rounds; computed once per process."""
    settings, rounds, values, state = _PENDING[key]
    fit = fit_screen(settings, _collect(settings, rounds, values))
    stats = {(o,): (e['delta'], e['error']) for o, e in enumerate(fit['effects']) if e}
    if settings['interactions'] == 'size':
        wanted = sorted({who for who, _ in state['alive'] if len(who) == 2})
        stats.update(pair_effects(settings, fit, wanted))
    # ``used`` counts the round just played, so the screen cannot outgrow its seeds.
    step = next_step(settings, {**state, 'sd2': fit['variance'], 'used': rounds[-1][0] + rounds[-1][1]}, stats)
    return fit, stats, step


_PENDING = {}


def _finish(settings, fit, stats, step):
    """Shortlist for the retest: (options, pairs, screen rows of the pairs, options left out)."""
    order = sorted(step['final'], key=lambda key: (-step['evidence'][key], key))
    singles = list(dict.fromkeys(who[0] for who, _ in order if len(who) == 1))
    if settings['interactions'] == 'size':
        one_sided = settings['direction'] == 'improve'
        pairs = list(dict.fromkeys(who for who, _ in order if len(who) == 2))[:MAX_SIZED_PAIRS]
        found = [dict(pair=who, delta=stats[who][0], error=stats[who][1], matches=stats[who][2],
                      p=chance(stats[who][0] / stats[who][1], one_sided)) for who in pairs if who in stats]
        tested = pair_counts(settings)[0]
    else:
        found, tested = find_pairs(settings, fit)
        found = found[:MAX_PAIRS]
    return sorted(singles[:MAX_OPTIONS]), found, tested, max(0, len(singles) - MAX_OPTIONS)


def replay_screen(settings, values):
    """Replay every round. Returns the fit so far, and either the missing
    matches of the current round or the finished shortlist.

    ``left`` holds, for each option that left the design after a round, its
    result at that moment. That is the result to show: later rounds do not
    play the option, and it is the result the decision was made on.
    """
    plan = settings['plan']
    state = start_state(settings)
    rounds, active, size = [], tuple(range(len(settings['options']))), plan['first']
    base = repr((settings['design_key'], plan, settings['direction'], settings['interactions'], settings['target'],
                 settings.get('confidence')))
    fit, left = None, {}
    while True:
        number, offset = len(rounds), state['used']
        count = distinct(number, size, plan.get('pilot', 0))
        rounds.append((offset, size, count, active))
        missing = [i for i in range(offset, offset + size) if i not in values]
        if missing:
            needs = [(round_label(number, (i - offset) % count, count, active), seed_at(settings, i)) for i in missing]
            if len(missing) < size or fit is None:
                fit = fit_screen(settings, _collect(settings, rounds, values)) or fit
            return dict(fit=fit, needs=needs, rounds=rounds, left=left)
        done = tuple(values[i] for i in range(offset + size))
        key = hashlib.sha256(repr((base, rounds, done)).encode()).hexdigest()
        _PENDING[key] = (settings, tuple(rounds), values, state)
        try:
            fit, stats, step = _after_round(key)
        finally:
            _PENDING.pop(key, None)
        if step['stop']:
            return dict(fit=fit, needs=[], rounds=rounds, shortlist=_finish(settings, fit, stats, step),
                        final=sorted(step['final']), left=left)
        for option in set(active) - set(step['active']):
            left[option] = fit['effects'][option]
        state = dict(alive=step['alive'], spent=step['spent'], used=offset + size, sd2=fit['variance'])
        active, size = step['active'], step['size']


def evaluate(settings, screen, cells, progress=None):
    """Everything the experiment currently knows, and the matches it needs next.

    ``progress`` is a replay_screen result for the same matches, to avoid replaying.
    """
    plan = settings['plan']
    m = len(settings['options'])
    result = dict(stage='screen', needs=[], options=[{} for _ in range(m)], pairs=[], look=0,
                  pairs_tested=0, not_retested=0, remaining=0)
    one_sided = settings['direction'] == 'improve'
    singles, pairs, found, briefs = list(range(m)), [], [], None
    if plan['mode'] == 'pooled':
        progress = progress or replay_screen(settings, screen)
        fit = progress['fit']
        result['round'] = len(progress['rounds'])
        for option, effect in enumerate(fit['effects'] if fit else []):
            effect = progress['left'].get(option, effect)
            if effect:
                result['options'][option]['screen'] = dict(
                    delta=effect['delta'], error=effect['error'], matches=effect['matches'],
                    p=chance(effect['z'], one_sided))
        if progress['needs']:
            result['needs'] = progress['needs']
            # The plan assumed typical noise; the matches needed grow with the measured variance.
            noise = min(2., max(.8, math.sqrt(fit['variance']))) ** 2 / settings['sd'] ** 2 if fit else 1.
            result['typical'] = round(plan['typical'] * noise)
            result['remaining'] = max(len(progress['needs']), result['typical'] - len(screen))
            return result
        singles, found, result['pairs_tested'], result['not_retested'] = progress['shortlist']
        # Why an option that looks unlikely to be luck is not retested: 'limit' when it is weaker
        # than the MAX_OPTIONS chosen, else 'weak': too weak in the screen for an effect of target size.
        chosen = {who[0] for who, _ in progress['final'] if len(who) == 1}
        risk = error_budget(settings)[0]
        for option, row in enumerate(result['options']):
            if option not in singles and row.get('screen', {}).get('p', 1.) < risk:
                row['screen']['skipped'] = 'limit' if option in chosen else 'weak'
        pairs = [row['pair'] for row in found]
        result['screen_sd'] = math.sqrt(fit['variance'])
        # Sized from the screen, which the retest does not reuse.
        settings = {**settings, 'sd': min(SD_LIMITS[1], max(SD_LIMITS[0], result['screen_sd']))}
        briefs = screen_briefs(settings, fit, found, singles, pairs)
    claims, missing, look, sizes = retest(settings, singles, pairs, cells, briefs)
    result.update(stage='retest' if missing else 'done', look=look,
                  needs=[retest_match(settings, cell, index) for cell, index in missing])
    if missing:
        full, _ = allocate([(c, c['information']) for c in claims if c['state'] == 'running'], sizes['have'], len(settings['contexts']))
        result['remaining'] = sum(max(0, count - len(cells.get(cell, {}))) for cell, count in full.items())
        # ``remaining`` is what is left if no claim stops early, at the spread measured so far.
        # The projection scales the looks after this one by the plan's share of them that is
        # usually played; the ceiling allows for CEILING times the measured spread.
        played = len(screen) + sum(len(values) for values in cells.values())
        usual, _ = retest_cost(settings, len(singles), len(pairs), min(1, len(singles)), plan['mode'] == 'pooled')
        whole = full_sizes(settings, briefs or plain_briefs(settings, len(singles), len(pairs)))
        start = whole['total'] / whole['looks']
        later = min(1., max(0., (usual - start) / max(1., whole['total'] - start)))
        now = len(result['needs'])
        result.update(projected=played + now + round(later * (result['remaining'] - now)),
                      maximum=played + now + round(CEILING ** 2 * (result['remaining'] - now)))
    found = {row['pair']: row for row in found}
    for claim in claims:
        entry = claim_entry(settings, claim, sizes, cells)
        if claim['kind'] == 'option':
            result['options'][claim['id'][0]]['retest'] = entry
        else:
            row = found[claim['id']]
            result['pairs'].append(dict(a=claim['id'][0], b=claim['id'][1], retest=entry, screen=dict(
                delta=row['delta'], error=row['error'], p=row['p'], matches=row['matches'])))
    if sizes:
        result['baseline_matches'] = len(cells.get((), {}))
        full = full_sizes(settings, briefs or plain_briefs(settings, len(singles), len(pairs)))
        result['retest_sizes'] = {key: full[key] for key in ('each', 'pair', 'baseline', 'looks')}
    return result
