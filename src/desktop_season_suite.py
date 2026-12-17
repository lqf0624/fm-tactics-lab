"""Five-league discipline rules, dual-tactic conditional switching, and continuous UI season runner.

100% generic across any club, league, or player (zero hardcoded squads or players).
"""
from __future__ import annotations

from collections import Counter, defaultdict
import copy
from datetime import date, timedelta
import json
from pathlib import Path
import secrets
import threading
import time

import fm27_schedule_recovery as recovery
import fm27_schedule_roster as roster

# Official five-league yellow-card accumulation rules:
# Each entry is [threshold_yellows, last_round_cutoff, ban_matches].
# Mapped by FM competition database_id (from desktop_league_testing.TOP_FIVE) and legacy keys.
LEAGUE_DISCIPLINE_RULES: dict[str, dict] = {
    'premier_league': {
        'id': 'premier_league',
        'label': '英超规则（5黄≤19轮停1 / 10黄≤32轮停2 / 15黄停3；直红停3）',
        'database_id': 11,
        'thresholds': [[5, 19, 1], [10, 32, 2], [15, 38, 3]],
        'straight_red_games': 3,
    },
    'la_liga': {
        'id': 'la_liga',
        'label': '西甲规则（每累计5黄停1场；直红停1场）',
        'database_id': 67,
        'thresholds': [[n, 38, 1] for n in range(5, 45, 5)],
        'straight_red_games': 1,
    },
    'serie_a': {
        'id': 'serie_a',
        'label': '意甲规则（5/10/15/19/23/26...黄逐级停1场；直红停1场）',
        'database_id': 32,
        'thresholds': [[5, 38, 1], [10, 38, 1], [15, 38, 1], [19, 38, 1], [23, 38, 1], [26, 38, 1], [29, 38, 1], [31, 38, 1]],
        'straight_red_games': 1,
    },
    'bundesliga': {
        'id': 'bundesliga',
        'label': '德甲规则（每累计5黄停1场；直红停2场）',
        'database_id': 22,
        'thresholds': [[n, 34, 1] for n in range(5, 40, 5)],
        'straight_red_games': 2,
    },
    'ligue_1': {
        'id': 'ligue_1',
        'label': '法甲规则（每累计5黄停1场；直红停2场）',
        'database_id': 16,
        'thresholds': [[n, 34, 1] for n in range(5, 40, 5)],
        'straight_red_games': 2,
    },
    'custom': {
        'id': 'custom',
        'label': '自定义黄红牌停赛规则',
        'database_id': None,
        'thresholds': [[5, 38, 1], [10, 38, 1], [15, 38, 1]],
        'straight_red_games': 1,
    },
}

DATABASE_ID_TO_RULE = {v['database_id']: k for k, v in LEAGUE_DISCIPLINE_RULES.items() if v['database_id'] is not None}


def resolve_discipline_rule(rule_id: str | None, custom_every_n: int | None = None, custom_red: int | None = None, league_db_id: int | None = None) -> dict:
    """Resolve league discipline rule preset or user-defined custom rule."""
    if rule_id == 'auto' or not rule_id:
        rule_id = DATABASE_ID_TO_RULE.get(league_db_id, 'serie_a')
    if rule_id == 'custom':
        step = max(2, min(15, int(custom_every_n or 5)))
        red = max(1, min(6, int(custom_red or 1)))
        return {
            'id': 'custom',
            'label': f'自定义（每{step}黄停1场；直红停{red}场）',
            'thresholds': [[n, 50, 1] for n in range(step, 60, step)],
            'straight_red_games': red,
        }
    base = copy.deepcopy(LEAGUE_DISCIPLINE_RULES.get(rule_id) or LEAGUE_DISCIPLINE_RULES['serie_a'])
    if custom_red is not None:
        base['straight_red_games'] = max(1, min(6, int(custom_red)))
    return base


def accumulate_yellow_ban(old_tally: int, new_yellows: int, round_number: int, thresholds: list[list[int]]) -> tuple[int, int]:
    """Return (updated_yellow_tally, additional_ban_matches_triggered)."""
    updated = old_tally + new_yellows
    ban = sum(length for threshold, cutoff, length in thresholds if old_tally < threshold <= updated and round_number <= cutoff)
    return updated, ban


def team_strength(team: dict) -> float:
    players = team.get('players', [])
    lineup = team.get('lineup') or list(range(min(11, len(players))))
    vals = []
    for idx in lineup[:11]:
        if 0 <= idx < len(players):
            attrs = players[idx].get('attributes', [])
            core = attrs[15:] if len(attrs) > 20 else attrs
            if core:
                vals.append(sum(core) / len(core))
    return sum(vals) / len(vals) if vals else 0.0


def select_tactic_for_match(
    switch_rule: dict | None,
    *,
    is_home: bool,
    opponent_rank: int,
    opponent_strength: float,
    own_strength: float,
) -> str:
    """Decide whether to use primary tactic ('A') or secondary tactic ('B') for a fixture.

    Supported modes:
    - 'off': always 'A'
    - 'away_only': 'B' for away matches, 'A' for home
    - 'top_n': 'B' whenever opponent_rank <= top_n (1-indexed by squad strength)
    - 'away_top_n': 'B' only for away matches against top_n opponents
    - 'strength_delta': 'B' whenever (opponent_strength - own_strength) >= strength_delta
    """
    if not switch_rule or switch_rule.get('mode') in (None, 'off', ''):
        return 'A'
    mode = switch_rule['mode']
    top_n = max(1, int(switch_rule.get('top_n', 6)))
    delta = float(switch_rule.get('strength_delta', 0.0))
    if mode == 'away_only':
        return 'B' if not is_home else 'A'
    if mode == 'top_n':
        return 'B' if opponent_rank <= top_n else 'A'
    if mode == 'away_top_n':
        return 'B' if (not is_home and opponent_rank <= top_n) else 'A'
    if mode == 'strength_delta':
        return 'B' if (opponent_strength - own_strength) >= delta else 'A'
    return 'A'


def apply_tactic_to_team(target_team: dict, source_team: dict) -> None:
    """Copy tactical setup (mentality, TIs, IP/OOP roles & PIs) without altering roster/identity."""
    target_team['tactic_name'] = source_team.get('tactic_name', target_team.get('tactic_name'))
    target_team['mentality'] = source_team['mentality']
    target_team['instructions'] = copy.deepcopy(source_team['instructions'])
    target_team['native_extra_team_bits'] = source_team.get('native_extra_team_bits', '0')
    target_team['phases'] = copy.deepcopy(source_team['phases'])
    target_team.pop('native_source_plan', None)


def _match_minutes_from_events(players_list: list[dict], lineup: list[int], total_minutes: int = 90) -> dict[int, int]:
    """Default starter minutes when detailed substitution timestamps are unavailable."""
    result = {}
    for idx in lineup[:11]:
        if 0 <= idx < len(players_list):
            uid = players_list[idx].get('source_uid', players_list[idx].get('native_id'))
            result[uid] = total_minutes
    return result


class ContinuousSeasonManager:
    """Background continuous season simulator driven directly from the Web/Desktop UI."""

    def __init__(self):
        self._lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self._active_id: str | None = None
        self._cancel_events: dict[str, threading.Event] = {}
        self._runners: dict[str, object] = {}

    def catalog_rules(self) -> list[dict]:
        return [
            {'id': 'auto', 'label': '自动匹配当前联赛规则'},
            *[{'id': k, 'label': v['label'], 'straight_red_games': v['straight_red_games']} for k, v in LEAGUE_DISCIPLINE_RULES.items()],
        ]

    def status(self, job_id: str) -> dict:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise KeyError('找不到该连续赛季任务')
            return copy.deepcopy(job)

    def latest(self) -> dict | None:
        with self._lock:
            if self._active_id and self._active_id in self.jobs:
                return copy.deepcopy(self.jobs[self._active_id])
            return None

    def cancel(self, job_id: str | None = None) -> dict:
        with self._lock:
            target_id = job_id or self._active_id
            job = self.jobs.get(target_id) if target_id else None
            if not job:
                return {'accepted': False}
            ev = self._cancel_events.get(target_id)
            if ev:
                ev.set()
            runner = self._runners.get(target_id)
            if job['status'] in ('queued', 'running'):
                job['stage'] = '正在取消连续赛季推演...'
        if runner and hasattr(runner, 'cancel'):
            runner.cancel()
        return {'accepted': True, 'id': target_id}

    def is_busy(self) -> bool:
        with self._lock:
            return any(j.get('status') in ('queued', 'running') for j in self.jobs.values())

    def start(self, app, data: dict) -> dict:
        with self._lock:
            if self._active_id and self.jobs[self._active_id]['status'] in ('queued', 'running'):
                raise ValueError('已有连续赛季模拟正在运行，请等待完成')

        save_id = data.get('save_id')
        club_uid = int(data['club_uid'])
        scenario_a = app.validate_scenario(data['scenario'])
        scenario_b = app.validate_scenario(data['secondary_scenario']) if data.get('secondary_scenario') else None
        switch_rule = data.get('switch_rule') or {'mode': 'off'}
        if switch_rule.get('mode') not in ('off', None, '') and scenario_b is None:
            raise ValueError('启用双战术条件切换时，请先加载或指定第二战术 B')

        enable_suspensions = bool(data.get('enable_suspensions', True))
        enable_fatigue = bool(data.get('enable_fatigue', True))
        enable_rotation = bool(data.get('enable_rotation', True))
        morale_mode = data.get('morale_mode', 'result_delta')
        if morale_mode not in ('result_delta', 'fixed'):
            morale_mode = 'result_delta'
        seed = int(data.get('seed', 271201))
        rest_days = max(3, min(14, int(data.get('match_interval_days', 5))))
        rotation_min_cond = max(60, min(95, int(data.get('rotation_min_condition', 82))))
        max_rounds = data.get('max_rounds')
        max_rounds = max(1, min(100, int(max_rounds))) if max_rounds is not None else None

        # Resolve league & unique opponents from save library
        opp_report = app.SAVE_LIBRARY.inspect_opponents(save_id, club_uid)
        raw_avail = [r for r in opp_report['opponents'] if r.get('available') and r.get('same_league')]
        if not raw_avail:
            raw_avail = [r for r in opp_report['opponents'] if r.get('available')]
        # Deduplicate by club_uid (one opponent entry per unique club)
        seen_clubs: set[int] = set()
        avail = []
        for row in raw_avail:
            cid = row.get('club_uid')
            if cid is not None and cid in seen_clubs:
                continue
            if cid is not None:
                seen_clubs.add(cid)
            avail.append(row)
        if not avail:
            raise ValueError('当前存档没有可用的同联赛对手')

        # Detect league database_id if available
        league_db_id = None
        save_data = app.SAVE_LIBRARY.index_data(app.SAVE_LIBRARY.folder(save_id))
        for lg in save_data.get('leagues', []):
            clubs_in_lg = lg.get('club_uids') or lg.get('clubs') or []
            if club_uid in clubs_in_lg:
                comp_id = lg.get('competition_id')
                league_db_id = lg.get('database_id') or save_data.get('competitions', {}).get(str(comp_id))
                break
        rule = resolve_discipline_rule(
            data.get('discipline_rule', 'auto'),
            data.get('custom_yellow_threshold'),
            data.get('custom_straight_red'),
            league_db_id,
        )

        job_id = 'season_' + secrets.token_hex(5)
        total_rounds = min(len(avail) * 2, max_rounds) if max_rounds else len(avail) * 2
        job = {
            'id': job_id,
            'status': 'queued',
            'completed': 0,
            'total': total_rounds,
            'stage': '正在准备赛程与对手名单...',
            'rule': rule,
            'switch_rule': switch_rule,
            'options': {
                'enable_suspensions': enable_suspensions,
                'enable_fatigue': enable_fatigue,
                'enable_rotation': enable_rotation,
                'morale_mode': morale_mode,
                'match_interval_days': rest_days,
                'rotation_min_condition': rotation_min_cond,
                'seed': seed,
            },
            'rounds': [],
            'summary': None,
            'error': None,
            'created': time.time(),
        }
        cancel_ev = threading.Event()
        with self._lock:
            self.jobs[job_id] = job
            self._active_id = job_id
            self._cancel_events[job_id] = cancel_ev

        worker = threading.Thread(
            target=self._run_season,
            args=(app, job_id, save_id, club_uid, scenario_a, scenario_b, avail, rule, switch_rule,
                  enable_suspensions, enable_fatigue, enable_rotation, morale_mode, seed, rest_days, rotation_min_cond, max_rounds),
            daemon=True,
        )
        worker.start()
        return copy.deepcopy(job)

    def _run_season(
        self, app, job_id, save_id, club_uid, scenario_a, scenario_b, opponents, rule, switch_rule,
        enable_suspensions, enable_fatigue, enable_rotation, morale_mode, seed, rest_days, rotation_min_cond, max_rounds=None,
    ):
        from desktop_warm_batch import DesktopWarmRunner
        import desktop_enhanced_analytics as analytics
        import desktop_generation_catalog

        run_dir = app.RUNS / f'season_{job_id}'
        run_dir.mkdir(parents=True, exist_ok=True)
        try:
            app.desktop_engine.require_available(app.ENGINE_COMPATIBILITY)
            with self._lock:
                self.jobs[job_id]['status'] = 'running'
                self.jobs[job_id]['stage'] = '正在批量读取对手球员属性与实力评级...'

            # Ensure all opponent rosters are cached before loading opponent teams
            opp_club_uids = [r['club_uid'] for r in opponents if r.get('club_uid') is not None]
            if opp_club_uids:
                app.SAVE_LIBRARY.ensure_rosters(app.SAVE_LIBRARY.folder(save_id), opp_club_uids)

            # Load opponent teams & compute strength ranking
            opp_teams = []
            for row in opponents:
                t_opp = app.SAVE_LIBRARY.opponent_team(save_id, row.get('fixture_key', row['key']), row['side'], scenario_a['teams'][0])
                opp_teams.append((row, t_opp, team_strength(t_opp)))
            opp_teams.sort(key=lambda x: -x[2])
            rank_by_key = {row['key']: idx + 1 for idx, (row, _, _) in enumerate(opp_teams)}
            own_str = team_strength(scenario_a['teams'][0])

            # Build balanced double round-robin schedule (first half + reversed second half)
            first_half = [(row, t_opp, str_val, (i % 2 == 0)) for i, (row, t_opp, str_val) in enumerate(opp_teams)]
            second_half = [(row, t_opp, str_val, not is_home) for row, t_opp, str_val, is_home in first_half]
            fixtures = first_half + second_half
            if max_rounds is not None:
                fixtures = fixtures[:max_rounds]

            # Track player condition (0..10000), fatigue (0..1000), morale (1..20), yellow tally, ban matches left
            own_base = copy.deepcopy(scenario_a['teams'][0])
            squad_players = own_base['players']
            base_lineup = list(own_base.get('lineup') or range(min(11, len(squad_players))))
            p_cond = {p.get('source_uid', p['native_id']): 10000 for p in squad_players}
            p_morale = {p.get('source_uid', p['native_id']): 16 for p in squad_players}
            p_yellows: Counter = Counter()
            p_bans: Counter = Counter()
            total_bans_served = 0
            total_rotations = 0
            tactic_split = {'A': {'n': 0, 'w': 0, 'd': 0, 'l': 0, 'gf': 0, 'ga': 0},
                            'B': {'n': 0, 'w': 0, 'd': 0, 'l': 0, 'gf': 0, 'ga': 0}}
            pos_names = {p['mask']: p['id'] for p in app.POSITIONS.values()}
            runner = DesktopWarmRunner(app.ROOT, 1, retries=0, host=app.native_host())
            with self._lock:
                self._runners[job_id] = runner
                cancel_ev = self._cancel_events.get(job_id)

            all_runs_for_analytics = []
            kickoff_cond_by_group: dict[str, list[float]] = defaultdict(list)

            for r_idx, (row, t_opp, opp_str, is_home) in enumerate(fixtures, start=1):
                if cancel_ev and cancel_ev.is_set():
                    with self._lock:
                        self.jobs[job_id]['status'] = 'cancelled'
                        self.jobs[job_id]['stage'] = f'已取消（已完成 {r_idx - 1}/{len(fixtures)} 轮）'
                    return
                opp_rank = rank_by_key[row['key']]
                chosen_slot = select_tactic_for_match(
                    switch_rule, is_home=is_home, opponent_rank=opp_rank,
                    opponent_strength=opp_str, own_strength=own_str,
                )
                active_src = scenario_b['teams'][0] if (chosen_slot == 'B' and scenario_b is not None) else scenario_a['teams'][0]

                with self._lock:
                    self.jobs[job_id]['stage'] = f'第 {r_idx}/{len(fixtures)} 轮：{"主" if is_home else "客"}场 vs {row["name"]}（战术 {chosen_slot}）'

                # Build matchday team applying suspensions & optional fatigue rotation
                my_team = copy.deepcopy(own_base)
                apply_tactic_to_team(my_team, active_src)

                available_indices = []
                suspended_names = []
                for idx_p, p in enumerate(my_team['players']):
                    uid = p.get('source_uid', p['native_id'])
                    if enable_suspensions and p_bans[uid] > 0:
                        suspended_names.append(p['name'])
                    else:
                        available_indices.append(idx_p)

                # Two-pass starter selection:
                # Pass 1: lock in all eligible & rested preferred starters first so replacing one player never steals another starter's slot
                POS_ATTR_IDX = {
                    'GK': 0, 'DL': 2, 'DCL': 3, 'DC': 3, 'DCR': 3, 'DR': 4,
                    'DML': 5, 'DMC': 5, 'DMR': 5, 'ML': 6, 'MCL': 7, 'MC': 7, 'MCR': 7, 'MR': 8,
                    'AML': 9, 'AMCL': 10, 'AMC': 10, 'AMCR': 10, 'AMR': 11,
                    'STL': 12, 'ST': 12, 'STR': 12, 'WBL': 13, 'WBR': 14,
                }
                chosen: list[int | None] = [None] * 11
                used_set: set[int] = set()
                rotated_this_match = 0
                for s_slot in range(11):
                    orig_idx = base_lineup[s_slot]
                    orig_uid = my_team['players'][orig_idx].get('source_uid', my_team['players'][orig_idx]['native_id'])
                    orig_ok = (orig_idx in available_indices) and (orig_idx not in used_set)
                    needs_rest = enable_fatigue and enable_rotation and (p_cond[orig_uid] / 100.0 < rotation_min_cond)
                    if orig_ok and not needs_rest:
                        chosen[s_slot] = orig_idx
                        used_set.add(orig_idx)
                # Pass 2: fill suspended or fatigued slots with best available bench/unused player matching position + freshness
                for s_slot in range(11):
                    if chosen[s_slot] is not None:
                        continue
                    orig_idx = base_lineup[s_slot]
                    slot_pos = my_team['phases'][0][s_slot]['position']
                    pos_attr = POS_ATTR_IDX.get(slot_pos, 7)
                    best_cand = None
                    best_score = -1e9
                    for cand_idx in available_indices:
                        if cand_idx in used_set:
                            continue
                        p_obj = my_team['players'][cand_idx]
                        if s_slot == 0 and p_obj['attributes'][0] < 10:
                            continue
                        if s_slot > 0 and p_obj['attributes'][0] >= 15:
                            continue
                        c_uid = p_obj.get('source_uid', p_obj['native_id'])
                        pos_fam = p_obj['attributes'][pos_attr] if pos_attr < len(p_obj['attributes']) else 10
                        freshness = p_cond.get(c_uid, 10000) / 100.0
                        # Balance position familiarity (0..20) and freshness (55..100)
                        cand_score = pos_fam * 3.0 + freshness
                        if cand_score > best_score:
                            best_score = cand_score
                            best_cand = cand_idx
                    if best_cand is not None:
                        chosen[s_slot] = best_cand
                        used_set.add(best_cand)
                        if best_cand != orig_idx:
                            rotated_this_match += 1
                    else:
                        # Last-resort fallback if bench is exhausted
                        fallback = next((i for i in range(len(my_team['players'])) if i not in used_set), orig_idx)
                        chosen[s_slot] = fallback
                        used_set.add(fallback)
                starters = [i for i in chosen if i is not None]
                total_rotations += rotated_this_match
                bench = [i for i in available_indices if i not in used_set][:12]
                # Reorder players list cleanly while remapping captains & setpiece takers
                orig_native_ids = [p['native_id'] for p in my_team['players']]
                new_order = starters + bench + [idx_p for idx_p in range(len(my_team['players'])) if idx_p not in set(starters + bench)]
                old_to_new = {old_i: new_i for new_i, old_i in enumerate(new_order)}
                reordered = [copy.deepcopy(my_team['players'][i]) for i in new_order]
                for i_p, p in enumerate(reordered):
                    p['native_id'] = orig_native_ids[i_p]
                my_team['players'] = reordered
                my_team['lineup'] = list(range(11))
                my_team['roster_size'] = min(len(my_team['players']), 11 + len(bench))
                if 'captains' in my_team:
                    my_team['captains'] = [old_to_new[i] for i in my_team['captains'] if i in old_to_new]
                if 'takers' in my_team:
                    my_team['takers'] = {k: [old_to_new[i] for i in v if i in old_to_new] for k, v in my_team['takers'].items()}

                # Record kickoff condition by position group
                for slot_i in range(11):
                    p = my_team['players'][slot_i]
                    uid = p.get('source_uid', p['native_id'])
                    pos = my_team['phases'][0][slot_i]['position']
                    grp = analytics.POSITION_GROUPS.get(pos, 'OTHER')
                    kickoff_cond_by_group[grp].append(p_cond[uid] / 100.0)

                # Build scenario (Home vs Away orientation)
                scen = copy.deepcopy(scenario_a)
                scen.pop('match_importance', None)
                scen.pop('native_generation', None)
                scen.pop('save_player_state', None)
                scen.pop('save_morale_fallback', None)
                if is_home:
                    scen['teams'] = [my_team, copy.deepcopy(t_opp)]
                    my_side = 0
                else:
                    scen['teams'] = [app.transplant_team(copy.deepcopy(t_opp), 0), app.transplant_team(my_team, 1)]
                    my_side = 1
                if row.get('source_kind') == 'original_ai_generation':
                    scen['native_generation'] = desktop_generation_catalog.scenario_profile(
                        app.SAVE_LIBRARY, save_id, club_uid, row['club_uid'], my_side, scen['teams']
                    )

                # Apply fatigue/morale state via official UID-keyed save_player_state schema
                if enable_fatigue or morale_mode == 'result_delta':
                    uid_states = {}
                    uids_valid = True
                    for s_i, team_obj in enumerate(scen['teams']):
                        r_cnt = team_obj.get('roster_size', len(team_obj['players']))
                        for idx_p in range(r_cnt):
                            p = team_obj['players'][idx_p]
                            suid = p.get('source_uid')
                            if type(suid) is not int or suid <= 0 or str(suid) in uid_states:
                                uids_valid = False
                                break
                            if s_i == my_side:
                                uid_states[str(suid)] = {
                                    'condition': int(max(5500, min(10000, p_cond.get(suid, 10000)))) if enable_fatigue else 10000,
                                    'sharpness': 10000,
                                    'sharpness_secondary': 10000,
                                    'fatigue_raw': 0,
                                    'team_cohesion': 80,
                                    'club_cohesion': 100,
                                    'morale': int(max(1, min(20, p_morale.get(suid, 16)))) if morale_mode == 'result_delta' else 18,
                                }
                            else:
                                uid_states[str(suid)] = {
                                    'condition': 10000,
                                    'sharpness': 10000,
                                    'sharpness_secondary': 10000,
                                    'fatigue_raw': 0,
                                    'team_cohesion': 80,
                                    'club_cohesion': 100,
                                    'morale': 18,
                                }
                        if not uids_valid:
                            break
                    if uids_valid and uid_states:
                        scen['save_player_state'] = uid_states

                validated = app.validate_scenario(scen)
                variant_label = f'{chosen_slot}_{r_idx}_{"H" if is_home else "A"}'
                (run_dir / f'{variant_label}.json').write_text(json.dumps(validated, ensure_ascii=False), encoding='utf8')
                cfg_path = run_dir / f'{variant_label}.bin'
                cfg_path.write_bytes(app.encode_scenario(validated, absolute=True))

                round_res = []
                task = {
                    'key': f'{variant_label}:{seed + r_idx}',
                    'variant': variant_label,
                    'seed': seed + r_idx,
                    'config': cfg_path,
                    'scenario': validated,
                    'position_names': pos_names,
                    'episode': None,
                    'event_details': True,
                    'event_telemetry': False,
                    'path': run_dir / f'{r_idx:03d}_{variant_label}.jsonl',
                }
                runner.run([task], lambda res: round_res.append(res))
                if cancel_ev and cancel_ev.is_set():
                    with self._lock:
                        self.jobs[job_id]['status'] = 'cancelled'
                        self.jobs[job_id]['stage'] = f'已取消（已完成 {r_idx - 1}/{len(fixtures)} 轮）'
                    return
                if not round_res or round_res[0].get('failed'):
                    raise RuntimeError(round_res[0].get('error', '比赛执行失败') if round_res else '未返回结果')
                res = round_res[0]
                all_runs_for_analytics.append(res)

                # Serve existing bans for this round
                if enable_suspensions:
                    for uid in list(p_bans.keys()):
                        if p_bans[uid] > 0:
                            p_bans[uid] -= 1
                            total_bans_served += 1

                # Process match outcome, cards -> new bans, fatigue drain & recovery, morale delta
                score = res['result']['score']
                gf, ga = score[my_side], score[1 - my_side]
                ts = tactic_split[chosen_slot]
                ts['n'] += 1
                ts['gf'] += gf
                ts['ga'] += ga
                if gf > ga:
                    ts['w'] += 1
                    m_delta = 1
                elif gf == ga:
                    ts['d'] += 1
                    m_delta = 0
                else:
                    ts['l'] += 1
                    m_delta = -2

                # Cards & suspensions
                match_yc = 0
                match_rc = 0
                new_bans_notes = []
                if res.get('events', {}).get('collected'):
                    by_player_cards = defaultdict(lambda: [0, 0, 0])  # [yellow, second_yellow, straight_red]
                    for c in res['events'].get('cards', []):
                        pl = c.get('player') or {}
                        if pl.get('side') != my_side:
                            continue
                        nid = pl.get('native_id')
                        matched_p = next((p for p in validated['teams'][my_side]['players'] if p['native_id'] == nid or p.get('source_uid') == nid), None)
                        uid = matched_p.get('source_uid', nid) if matched_p else nid
                        kind = c.get('card')
                        if kind == 'yellow':
                            by_player_cards[uid][0] += 1
                            match_yc += 1
                        elif kind == 'second_yellow':
                            by_player_cards[uid][1] += 1
                            match_yc += 1
                            match_rc += 1
                        elif kind == 'red':
                            by_player_cards[uid][2] += 1
                            match_rc += 1
                    if enable_suspensions:
                        for uid, (y_cnt, sy_cnt, sr_cnt) in by_player_cards.items():
                            ban_add = 0
                            if y_cnt:
                                p_yellows[uid], y_ban = accumulate_yellow_ban(p_yellows[uid], y_cnt, r_idx, rule['thresholds'])
                                ban_add += y_ban
                            if sy_cnt:
                                ban_add += 1
                            if sr_cnt:
                                ban_add += rule['straight_red_games'] * sr_cnt
                            if ban_add > 0:
                                p_bans[uid] += ban_add
                                pname = next((p['name'] for p in squad_players if p.get('source_uid', p['native_id']) == uid), str(uid))
                                new_bans_notes.append(f'{pname}(停{ban_add}场)')

                # Update condition using native live_condition end-of-match readback (real FM27 stamina drain) + rest-day recovery
                if enable_fatigue:
                    finished_cond = {}
                    # Prefer native live_condition (real end-of-match percent 0..100 -> scaled 0..10000)
                    lc_players = (res.get('events') or {}).get('live_condition', {}).get('players') or []
                    nid_to_uid = {
                        p['native_id']: p.get('source_uid', p['native_id'])
                        for p in validated['teams'][my_side]['players']
                    }
                    for lp in lc_players:
                        if lp.get('side') != my_side:
                            continue
                        pcts = [v for v in (lp.get('percent') or []) if isinstance(v, (int, float))]
                        if pcts:
                            uid_key = nid_to_uid.get(lp.get('native_id'), lp.get('native_id'))
                            finished_cond[uid_key] = int(round(pcts[-1] * 100))
                    starter_uids = {validated['teams'][my_side]['players'][i].get('source_uid', validated['teams'][my_side]['players'][i]['native_id']) for i in range(11)}
                    drain_base = 2100 + max(0, (int(active_src['mentality']) - 4) * 180)
                    # Realistic ~3.8% daily recovery: 3-day turnaround leaves tired wingers/forwards around ~87-90%, 7-day rest restores ~100%
                    recover_per_day = 380
                    for uid in p_cond:
                        if uid in finished_cond:
                            p_cond[uid] = max(5500, min(10000, finished_cond[uid]))
                        elif uid in starter_uids:
                            p_cond[uid] = max(6200, p_cond[uid] - drain_base)
                        p_cond[uid] = min(10000, p_cond[uid] + recover_per_day * rest_days)

                if morale_mode == 'result_delta':
                    for uid in p_morale:
                        p_morale[uid] = max(4, min(20, p_morale[uid] + m_delta))

                round_rec = {
                    'round': r_idx,
                    'opponent': row['name'],
                    'opponent_rank': opp_rank,
                    'venue': '主' if is_home else '客',
                    'tactic_used': chosen_slot,
                    'score': f'{gf}-{ga}',
                    'gf': gf, 'ga': ga,
                    'xg': round(res['statistics']['teams'][my_side]['xg'], 2),
                    'xga': round(res['statistics']['teams'][1 - my_side]['xg'], 2),
                    'yellow': match_yc,
                    'red': match_rc,
                    'suspended_out': suspended_names,
                    'new_bans': new_bans_notes,
                    'rotated_count': rotated_this_match,
                }
                with self._lock:
                    self.jobs[job_id]['rounds'].append(round_rec)
                    self.jobs[job_id]['completed'] = r_idx

            # Compute complete season analytics via desktop_enhanced_analytics
            merged_job = {'id': job_id, 'runs': all_runs_for_analytics}
            full_analytics = analytics.analyze_job(merged_job, run_dir)
            tot_w = sum(1 for r in self.jobs[job_id]['rounds'] if r['gf'] > r['ga'])
            tot_d = sum(1 for r in self.jobs[job_id]['rounds'] if r['gf'] == r['ga'])
            tot_l = sum(1 for r in self.jobs[job_id]['rounds'] if r['gf'] < r['ga'])
            tot_gf = sum(r['gf'] for r in self.jobs[job_id]['rounds'])
            tot_ga = sum(r['ga'] for r in self.jobs[job_id]['rounds'])
            tot_yc = sum(r['yellow'] for r in self.jobs[job_id]['rounds'])
            tot_rc = sum(r['red'] for r in self.jobs[job_id]['rounds'])
            summary = {
                'matches': len(fixtures),
                'points': tot_w * 3 + tot_d,
                'wins': tot_w, 'draws': tot_d, 'losses': tot_l,
                'win_rate': round(tot_w / max(1, len(fixtures)), 4),
                'gf': tot_gf, 'ga': tot_ga, 'gd': tot_gf - tot_ga,
                'yellow_total': tot_yc, 'red_total': tot_rc,
                'bans_served': total_bans_served,
                'rotations_total': total_rotations,
                'tactic_split': tactic_split,
                'avg_kickoff_condition_by_group': {
                    k: round(sum(v) / len(v), 1) for k, v in kickoff_cond_by_group.items() if v
                },
                'analytics': full_analytics,
            }
            with self._lock:
                self.jobs[job_id]['summary'] = summary
                self.jobs[job_id]['status'] = 'complete'
                self.jobs[job_id]['stage'] = '连续赛季推演完成'
        except Exception as err:
            with self._lock:
                if self._cancel_events.get(job_id) and self._cancel_events[job_id].is_set():
                    self.jobs[job_id]['status'] = 'cancelled'
                    self.jobs[job_id]['stage'] = '已取消连续赛季推演'
                else:
                    self.jobs[job_id]['status'] = 'error'
                    self.jobs[job_id]['error'] = str(err)
                    self.jobs[job_id]['stage'] = '连续赛季推演失败'
        finally:
            with self._lock:
                self._runners.pop(job_id, None)
