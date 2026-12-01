"""Eligibility and match selection for the schedule-pressure experiment."""

from dataclasses import dataclass, replace
from math import isfinite

from desktop_static_plans import POSITION_FIELDS


@dataclass(frozen=True)
class Fixture:
    key: str
    competition_id: int | None
    nation_id: int | None


@dataclass(frozen=True)
class Suspension:
    key: str
    uid: int
    scope: str
    scope_id: int | None
    matches_left: int | None
    served_in: frozenset = frozenset()

    def __post_init__(self):
        if self.matches_left is not None and (type(self.matches_left) is not int or self.matches_left < 0):
            raise ValueError("停赛剩余场数无效")

    def applies_to(self, fixture):
        context = {"competition": fixture.competition_id, "nation": fixture.nation_id}.get(self.scope)
        return None if context is None or self.scope_id is None else context == self.scope_id


def suspended_for_fixture(uid, fixture, bans, *, observed=None, coverage=False):
    """An authoritative observation is scoped to this fixture only."""
    if observed is not None:
        return observed
    unknown = not coverage
    for ban in bans:
        if ban.uid != uid or ban.matches_left == 0:
            continue
        applies = ban.applies_to(fixture)
        if applies and ban.matches_left is not None:
            return True
        if applies is not False:
            unknown = True
    return None if unknown else False


def record_service(bans, fixture, confirmed_keys, *, completed):
    """Apply officially confirmed service at most once per sanction and fixture."""
    confirmed = set(confirmed_keys)
    by_key = {ban.key: ban for ban in bans}
    if len(by_key) != len(bans) or confirmed - by_key.keys() or (confirmed and not completed):
        raise ValueError("停赛服刑记录与自然结束的赛事不匹配")
    for key in confirmed:
        ban = by_key[key]
        if fixture.key in ban.served_in:
            continue
        if ban.applies_to(fixture) is not True or ban.matches_left == 0:
            raise ValueError("服刑场次超出停赛范围或该处分已结束")
        # A known service fixture cannot establish an unknown original ban length.
        still_banned = None if ban.matches_left is None else ban.matches_left - 1
        by_key[key] = replace(ban, matches_left=still_banned, served_in=ban.served_in | {fixture.key})
    return tuple(by_key.values())


def confirm_clearance(bans, confirmed_keys):
    """Close identified sanctions when the game reports they have expired."""
    confirmed = set(confirmed_keys)
    if confirmed - {ban.key for ban in bans}:
        raise ValueError("解禁记录缺少对应的停赛处分")
    return tuple(replace(ban, matches_left=0) if ban.key in confirmed else ban for ban in bans)


@dataclass(frozen=True)
class RotationPolicy:
    minutes_threshold: int
    rest_hours_threshold: float
    position_threshold: int = 15

    def __post_init__(self):
        if (self.minutes_threshold < 0 or not isfinite(self.rest_hours_threshold) or
                self.rest_hours_threshold < 0 or not 1 <= self.position_threshold <= 20):
            raise ValueError("轮换阈值无效")

    def needs_rest(self, workload):
        if workload is None:
            return False
        minutes, rest_hours = workload
        if minutes is None or rest_hours is None:
            return False
        if minutes < 0 or not isfinite(rest_hours) or rest_hours < 0:
            raise ValueError("出场分钟或休息间隔无效")
        return minutes >= self.minutes_threshold and rest_hours < self.rest_hours_threshold


def select(people, positions, availability, *, saved_starters=(), saved_bench=(),
           bench_limit=12, workload=None, rotation=None, allow_unknown=False, readiness=None,
           returning=()):
    """Select a position-aware XI and a bench with goalkeeper and outfield cover."""
    if len(positions) != 11 or not 0 <= bench_limit <= 12:
        raise ValueError("比赛名单需要 11 个首发位置和 0–12 个替补名额")
    fields = [POSITION_FIELDS[position] for position in positions]
    workload = workload or {}
    readiness = readiness or {}
    unknown, unavailable, eligible = set(), set(), set()
    for uid in people:
        suspended, injured = availability.get(uid, (None, None))
        if suspended is True or injured is True:
            unavailable.add(uid)
        elif suspended is False and injured is False:
            eligible.add(uid)
        else:
            unknown.add(uid)
    pool = eligible | unknown if allow_unknown else eligible
    if len(pool) < 11:
        raise ValueError("符合本场资格规则的球员不足 11 人")
    rest = {uid for uid in pool if rotation and rotation.needs_rest(workload.get(uid))}
    minimum = rotation.position_threshold if rotation else 15

    def skill(uid, field):
        return people[uid]["positions"].get(field, 0)

    def ability(uid):
        return people[uid].get("ability", {}).get("current") or 0

    preferred = list(saved_starters)[:11]
    preferred.extend([None] * (11 - len(preferred)))
    starters = []
    changes = []
    for slot, field in enumerate(fields):
        original = preferred[slot]
        remaining = pool.difference(starters)
        alternatives = remaining.difference(preferred[slot + 1:])
        fit = {uid for uid in alternatives - rest - {original} if skill(uid, field) >= minimum}
        recovering = set()
        if original in returning and original in readiness:
            condition,freshness=readiness[original]
            recovering={u for u in fit if u in readiness and readiness[u][0]>condition and readiness[u][1]>=freshness}
        if original in remaining and (original not in rest or not fit) and not recovering:
            chosen = original
        else:
            chosen = max(recovering or fit or alternatives or remaining,
                         key=lambda uid: (skill(uid, field), uid not in rest, readiness.get(uid,(0,0)), ability(uid), -uid))
            suspended, injured = availability.get(original, (None, None))
            reason = "suspension" if suspended is True else "injury" if injured is True else (
                "return_from_injury" if recovering else "rotation" if original in rest else "selection")
            changes.append({"slot": slot, "position": positions[slot], "previous_uid": original,
                            "uid": chosen, "reason": reason})
        starters.append(chosen)

    reserves = pool.difference(starters)
    bench = []
    keeper = max(reserves, key=lambda uid: (skill(uid, "gk"), ability(uid), -uid), default=None)
    if bench_limit and keeper is not None and skill(keeper, "gk") >= minimum:
        bench.append(keeper)
        reserves.remove(keeper)
    uncovered = set(fields) - {"gk"}
    preferred_rank = {uid: -i for i, uid in enumerate(saved_bench)}
    while reserves and len(bench) < bench_limit:
        cover = lambda uid: {field for field in uncovered if skill(uid, field) >= minimum}
        chosen = max(reserves, key=lambda uid: (len(cover(uid)), uid not in rest,
                                                  preferred_rank.get(uid, -len(saved_bench)), ability(uid), -uid))
        uncovered.difference_update(cover(chosen))
        bench.append(chosen)
        reserves.remove(chosen)
    return {"starters": starters, "bench": bench, "changes": changes,
            "unavailable_uids": sorted(unavailable), "unknown_uids": sorted(unknown),
            "selected_with_unknown_eligibility": sorted(unknown.intersection(starters + bench)),
            "rotation_candidates": sorted(rest)}


def select_for_fixture(people, positions, fixture, bans, observations, *, coverage=False, **selection):
    availability = {}
    for uid in people:
        observed, injured = observations.get(uid, (None, None))
        suspended = suspended_for_fixture(uid, fixture, bans, observed=observed, coverage=coverage)
        availability[uid] = suspended, injured
    return select(people, positions, availability, **selection)
