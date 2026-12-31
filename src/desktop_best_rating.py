"""Rating stage of "Find best tactic" when it starts from several tactics.

Takes the place of desktop_best_search and has the same names. Each option is one whole
tactic, all options are alternatives of one setting, and () is the user's own tactic.

Every tactic meets the same opponents at the same venues. After each of three rounds a
tactic is dropped if it is clearly worse than the leader; its matches go to the others, so
the number of matches is known in advance. The last round is for the best five. The
highest average is the pick, which the proof then plays against the user's own tactic on
fresh matches. With 95% confidence the pick is at most ``short`` xG a match worse than
the best of the tactics rated; it is never claimed to be the best one.

Tactics do not share seeds: in real matches, results with the same seed but different
tactics are almost unrelated (correlation .02 to .03), so sharing would gain nothing.
"""
from math import sqrt
from statistics import NormalDist

VERSION = 1
SIZES = (24, 48, 96)    # matches per tactic in round 1 on offer
SIZE = 48
MOST = 20               # tactics in one rating, the user's own included
LAST = 5                # tactics in the last round
ROUNDS = 3
SURE = .95


def _tactics(settings):
    return [()] + [(index,) for index in range(len(settings['options']))]


def rounds(settings):
    """Sizes of the rounds: like numbers per tactic twice, then twice that number for the best five."""
    count, contexts = len(settings['options']) + 1, len(settings['contexts'])
    if settings['rating'] not in SIZES or not 2 <= count <= MOST or len({option['factor'] for option in settings['options']}) != 1:
        raise ValueError(f'a rating takes 2 to {MOST} tactics')
    each = contexts * max(2, round(settings['rating'] / contexts))
    return [each * count, each * count, 2 * each * min(LAST, count)]


def _set_ups(settings, tactics):
    return [(options, context) for context in range(len(settings['contexts'])) for options in tactics]


def first_rows(settings, size, valid):
    return _set_ups(settings, _tactics(settings))


class learn:
    """State after the finished rounds."""

    def __init__(self, settings, matches, sizes, valid):
        self.settings, everyone = settings, _tactics(settings)
        contexts, offset = len(settings['contexts']), 0
        # One statement for the whole rating: the best tactic against any other, after any round.
        level = 1 - (1 - SURE) / ((len(everyone) - 1) * ROUNDS)
        self.left, self.out, bounds = list(everyone), {}, []
        cells = {(options, context): [] for options in everyone for context in range(contexts)}
        for number, size in enumerate(sizes, 1):
            for options, context, value in matches[offset:offset + size]:
                cells[options, context].append(value)
            offset += size
            squares = freedom = 0
            self.mean, part = {}, {}
            for options in everyone:
                means = []
                part[options] = 0
                for context in range(contexts):
                    values = cells[options, context]
                    means.append(sum(values) / len(values))
                    squares += sum((value - means[-1]) ** 2 for value in values)
                    freedom += len(values) - 1
                    part[options] += 1 / len(values)
                self.mean[options] = sum(means) / contexts
            self.noise = sqrt(squares / freedom)
            z = NormalDist().inv_cdf(level)
            z += (z ** 3 + z) / (4 * freedom) + (5 * z ** 5 + 16 * z ** 3 + 3 * z) / (96 * freedom ** 2)  # Student t

            def reach(a, b):
                return z * self.noise * sqrt(part[a] + part[b]) / contexts
            ranked = sorted(self.left, key=lambda options: (-self.mean[options], options))
            leader = ranked[0]
            keep = [options for options in ranked if self.mean[options] - self.mean[leader] + reach(options, leader) >= 0]
            if number == ROUNDS - 1:
                keep = keep[:LAST]
            if number < ROUNDS:
                self.out.update({options: number for options in self.left if options not in keep})
                self.left = [options for options in everyone if options in keep]
            bounds.append((self.mean, part, z * self.noise / contexts))
        self.pick = leader
        # The bound of every round holds, so the smallest one does.
        self.short = min(max([0.] + [mean[options] - mean[leader] + scale * sqrt(part[options] + part[leader])
                                     for options in everyone if options != leader]) for mean, part, scale in bounds)
        own = 1.96 * self.noise * sqrt(part[leader] + part[()]) / contexts if leader else 0.
        gain = self.mean[leader] - self.mean[()]
        self.best = {'options': list(leader), 'gain': gain, 'low': gain - own, 'high': gain + own}
        self.played = {options: sum(len(cells[options, context]) for context in range(contexts)) for options in everyone}

    def rows(self, number, size):
        return _set_ups(self.settings, self.left)

    def support(self):
        return []

    def rating(self):
        """Every tactic rated, best average first; ``option`` None is the user's own, ``out`` the round that dropped it."""
        rows = [dict(option=options[0] if options else None, average=self.mean[options], matches=self.played[options],
                     out=self.out.get(options)) for options in self.mean]
        rows.sort(key=lambda row: (row['out'] is not None, -(row['out'] or 0), -row['average']))
        return dict(rows=rows, short=self.short)
