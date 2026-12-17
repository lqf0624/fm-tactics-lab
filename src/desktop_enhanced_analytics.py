"""Generic, user-customizable analytics for completed or running match batches.

Provides:
- Comprehensive team metrics with multi-season/seed standard deviation (±SD) and significance notes
- Automatic Home vs Away & Opponent-Strength-Tier stratification (zero hardcoded clubs)
- 15-minute goal/conceding time-band breakdown (0-15 through 75-90+)
- Full generic player stats table across all appearances (zero hardcoded players)
"""
from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path

TIME_BANDS = (
    ('0-15', 0, 15),
    ('15-30', 15, 30),
    ('30-45+', 30, 45),
    ('45-60', 45, 60),
    ('60-75', 60, 75),
    ('75-90+', 75, 130),
)

POSITION_GROUPS = {
    'GK': 'GK',
    'DL': 'DEF', 'DR': 'DEF', 'DC': 'DEF', 'DCL': 'DEF', 'DCR': 'DEF', 'WBL': 'DEF', 'WBR': 'DEF',
    'DM': 'DM', 'DMC': 'DM', 'DML': 'DM', 'DMR': 'DM',
    'MC': 'MID', 'MCL': 'MID', 'MCR': 'MID', 'ML': 'MID', 'MR': 'MID',
    'AMC': 'AM', 'AMCL': 'AM', 'AMCR': 'AM',
    'AML': 'WING', 'AMR': 'WING',
    'ST': 'FWD', 'STC': 'FWD', 'STL': 'FWD', 'STR': 'FWD',
}


def _clock_to_minute(clock, tick=None, nominal_minute=None) -> int:
    """Convert FM27 native match nominal_minute/clock/tick to match minute (0..120)."""
    if isinstance(nominal_minute, (int, float)) and nominal_minute >= 0:
        return min(120, int(nominal_minute))
    if isinstance(clock, (int, float)) and clock >= 0:
        # FM27 native clock runs 240 units per match minute (4 units/sec, cf. match-events.js)
        return min(120, int(clock // 240))
    if isinstance(tick, (int, float)) and tick >= 0:
        return min(120, int(tick // 240))
    return 45


def _band_for_minute(minute: int) -> str:
    for label, lo, hi in TIME_BANDS:
        if lo <= minute < hi:
            return label
    return '75-90+'


def _team_strength_score(team: dict) -> float:
    """Estimate a team's generic squad strength from its starting 11 outfield attributes."""
    players = team.get('players', [])
    lineup = team.get('lineup') or list(range(min(11, len(players))))
    totals = []
    for idx in lineup[:11]:
        if 0 <= idx < len(players):
            attrs = players[idx].get('attributes', [])
            # Non-position attributes start after the 15 position ratings
            core = attrs[15:] if len(attrs) > 20 else attrs
            if core:
                totals.append(sum(core) / len(core))
    return sum(totals) / len(totals) if totals else 0.0


def _empty_bucket():
    return {
        'n': 0, 'wins': 0, 'draws': 0, 'losses': 0,
        'gf': 0, 'ga': 0, 'clean_sheets': 0,
        'xg': 0.0, 'xga': 0.0,
        'shots': 0, 'sot': 0, 'op_shots': 0, 'op_sot': 0,
        'passes': 0, 'completed_passes': 0, 'possession': 0.0,
        'yellow': 0, 'red': 0, 'op_yellow': 0, 'op_red': 0,
        'events_matches': 0,
        'by_seed': defaultdict(lambda: [0, 0]),  # [points, matches]
        'time_bands': {label: {'gf': 0, 'ga': 0} for label, _, _ in TIME_BANDS},
    }


def _finalize_bucket(b: dict) -> dict:
    n = b['n']
    if n == 0:
        return {'n': 0}
    pts = b['wins'] * 3 + b['draws']
    pts_per_match = pts / n
    pts_38 = pts_per_match * 38.0
    seed_pts = [v[0] * (38.0 / v[1]) for v in b['by_seed'].values() if v[1] > 0]
    seed_avg_matches = round(sum(v[1] for v in b['by_seed'].values() if v[1] > 0) / len(seed_pts), 1) if seed_pts else None
    if len(seed_pts) >= 2:
        mean_s = sum(seed_pts) / len(seed_pts)
        sd_38 = math.sqrt(sum((x - mean_s) ** 2 for x in seed_pts) / len(seed_pts))
        se_38 = sd_38 / math.sqrt(len(seed_pts))
    else:
        sd_38 = None
        se_38 = None
    ev_n = b['events_matches'] or 0
    return {
        'n': n,
        'wins': b['wins'],
        'draws': b['draws'],
        'losses': b['losses'],
        'win_rate': round(b['wins'] / n, 4),
        'draw_rate': round(b['draws'] / n, 4),
        'loss_rate': round(b['losses'] / n, 4),
        'points_per_match': round(pts_per_match, 3),
        'points_per_38': round(pts_38, 1),
        'points_38_sd': round(sd_38, 1) if sd_38 is not None else None,
        'points_38_se': round(se_38, 1) if se_38 is not None else None,
        'seed_count': len(seed_pts),
        'seed_avg_matches': seed_avg_matches,
        'gf': round(b['gf'] / n, 2),
        'ga': round(b['ga'] / n, 2),
        'gd': round((b['gf'] - b['ga']) / n, 2),
        'xg': round(b['xg'] / n, 2),
        'xga': round(b['xga'] / n, 2),
        'net_xg': round((b['xg'] - b['xga']) / n, 2),
        'g_minus_xg': round((b['gf'] - b['xg']) / n, 2),
        'shots': round(b['shots'] / n, 1),
        'sot': round(b['sot'] / n, 1),
        'shot_acc': round(b['sot'] / b['shots'], 4) if b['shots'] else 0.0,
        'conversion_rate': round(b['gf'] / b['shots'], 4) if b['shots'] else 0.0,
        'op_shots': round(b['op_shots'] / n, 1),
        'op_sot': round(b['op_sot'] / n, 1),
        'clean_sheet_rate': round(b['clean_sheets'] / n, 4),
        'possession': round(b['possession'] / n, 4),
        'pass_acc': round(b['completed_passes'] / b['passes'], 4) if b['passes'] else 0.0,
        'yellow_per_match': round(b['yellow'] / ev_n, 2) if ev_n else None,
        'red_per_38': round(b['red'] / ev_n * 38.0, 2) if ev_n else None,
        'op_yellow_per_match': round(b['op_yellow'] / ev_n, 2) if ev_n else None,
        'events_matches': ev_n,
        'time_bands': [
            {
                'band': label,
                'gf': b['time_bands'][label]['gf'],
                'ga': b['time_bands'][label]['ga'],
                'gf_per_38': round(b['time_bands'][label]['gf'] / n * 38.0, 1),
                'ga_per_38': round(b['time_bands'][label]['ga'] / n * 38.0, 1),
                'net_per_38': round((b['time_bands'][label]['gf'] - b['time_bands'][label]['ga']) / n * 38.0, 1),
            }
            for label, _, _ in TIME_BANDS
        ],
    }


def _parse_variant_meta(variant: str, job_dir: Path | None, scen_cache: dict) -> tuple[str, str | None, int, str | None, float | None]:
    """Return (group_key, home_away_tag, tested_side, opponent_name, opponent_strength)."""
    # Patterns: 'A', 'B', 'A_0_H', 'B_12_A', 'B_pool0', etc.
    parts = variant.split('_')
    group = parts[0] if parts else variant
    ha = None
    tested_side = 0
    if len(parts) >= 3 and parts[-1] in ('H', 'A'):
        ha = parts[-1]
        tested_side = 0 if ha == 'H' else 1
    opp_name = None
    opp_strength = None
    if job_dir is not None:
        if variant not in scen_cache:
            fp = job_dir / f'{variant}.json'
            scen_cache[variant] = json.loads(fp.read_text(encoding='utf8')) if fp.is_file() else None
        scen = scen_cache[variant]
        if scen and len(scen.get('teams', [])) == 2:
            opp = scen['teams'][1 - tested_side]
            opp_name = opp.get('name') or f'Opponent_{variant}'
            opp_strength = _team_strength_score(opp)
    return group, ha, tested_side, opp_name, opp_strength


def analyze_job(job: dict, job_dir: Path | None = None) -> dict:
    """Compute full generic analytics for any match or save-league job."""
    runs = [r for r in job.get('runs', []) if r.get('result') and r.get('statistics')]
    scen_cache: dict = {}

    # Pass 1: discover opponent strengths for automatic dynamic tiering (zero hardcoded clubs!)
    opp_strengths: dict[str, list[float]] = defaultdict(list)
    meta_per_run = []
    for r in runs:
        meta = _parse_variant_meta(r['variant'], job_dir, scen_cache)
        meta_per_run.append(meta)
        _, _, _, opp_name, opp_str = meta
        if opp_name and opp_str is not None:
            opp_strengths[opp_name].append(opp_str)

    ranked_opps = sorted(
        [(nm, sum(vals) / len(vals)) for nm, vals in opp_strengths.items()],
        key=lambda x: -x[1],
    )
    opp_tier: dict[str, str] = {}
    if len(ranked_opps) >= 6:
        top_cut = max(1, round(len(ranked_opps) * 0.33))
        mid_cut = max(top_cut + 1, round(len(ranked_opps) * 0.67))
        for idx, (nm, _) in enumerate(ranked_opps):
            opp_tier[nm] = 'top' if idx < top_cut else ('mid' if idx < mid_cut else 'low')
    elif len(ranked_opps) >= 2:
        half = len(ranked_opps) // 2
        for idx, (nm, _) in enumerate(ranked_opps):
            opp_tier[nm] = 'top' if idx < half else 'low'

    # Pass 2: accumulate overall, home/away, opponent tier, league, and generic player stats per variant group
    schedule = job.get('schedule') or {}
    groups_overall: dict[str, dict] = defaultdict(_empty_bucket)
    groups_ha: dict[str, dict[str, dict]] = defaultdict(lambda: {'H': _empty_bucket(), 'A': _empty_bucket()})
    groups_tier: dict[str, dict[str, dict]] = defaultdict(lambda: {'top': _empty_bucket(), 'mid': _empty_bucket(), 'low': _empty_bucket()})
    groups_league: dict[str, dict[str, dict]] = defaultdict(lambda: defaultdict(_empty_bucket))
    players_by_group: dict[str, dict[str, dict]] = defaultdict(dict)

    for r, (group, ha, side, opp_name, _) in zip(runs, meta_per_run):
        score = r['result']['score']
        gf, ga = score[side], score[1 - side]
        pts = 3 if gf > ga else (1 if gf == ga else 0)
        teams_st = r['statistics']['teams']
        my_st, op_st = teams_st[side], teams_st[1 - side]
        ev = r.get('events') or {}
        ev_collected = bool(ev.get('collected'))
        seed = r.get('seed')

        targets = [groups_overall[group]]
        if ha in ('H', 'A'):
            targets.append(groups_ha[group][ha])
        if opp_name in opp_tier:
            targets.append(groups_tier[group][opp_tier[opp_name]])
        league_name = (schedule.get(r['variant']) or {}).get('league_name')
        if league_name:
            targets.append(groups_league[group][league_name])

        # Extract goal minutes from events.goals or score_changes
        goal_events_list = []
        if ev_collected and ev.get('goals'):
            for g in ev['goals']:
                if g.get('cancelled'):
                    continue
                minute = _clock_to_minute(g.get('clock'), g.get('tick'), g.get('nominal_minute'))
                goal_events_list.append((g['side'] == side, _band_for_minute(minute)))
        elif r.get('score_changes'):
            prev = [0, 0]
            for sc in r['score_changes']:
                cur = sc.get('score', prev)
                minute = _clock_to_minute(sc.get('clock'), sc.get('tick'), sc.get('nominal_minute'))
                band = _band_for_minute(minute)
                for s_idx in (0, 1):
                    diff = cur[s_idx] - prev[s_idx]
                    for _ in range(max(0, diff)):
                        goal_events_list.append((s_idx == side, band))
                prev = cur[:]

        # Cards count
        yc = rc = op_yc = op_rc = 0
        if ev_collected:
            for c in ev.get('cards', []):
                p = c.get('player') or {}
                kind = c.get('card')
                if p.get('side') == side:
                    if kind in ('yellow', 'second_yellow'):
                        yc += 1
                    if kind in ('red', 'second_yellow'):
                        rc += 1
                else:
                    if kind in ('yellow', 'second_yellow'):
                        op_yc += 1
                    if kind in ('red', 'second_yellow'):
                        op_rc += 1

        for b in targets:
            b['n'] += 1
            if gf > ga:
                b['wins'] += 1
            elif gf == ga:
                b['draws'] += 1
            else:
                b['losses'] += 1
            b['gf'] += gf
            b['ga'] += ga
            if ga == 0:
                b['clean_sheets'] += 1
            b['xg'] += my_st.get('xg', 0.0)
            b['xga'] += op_st.get('xg', 0.0)
            b['shots'] += my_st.get('shots', 0)
            b['sot'] += my_st.get('shots_on_target', 0)
            b['op_shots'] += op_st.get('shots', 0)
            b['op_sot'] += op_st.get('shots_on_target', 0)
            b['passes'] += my_st.get('passes', 0)
            b['completed_passes'] += my_st.get('completed_passes', 0)
            b['possession'] += my_st.get('possession', 0.0)
            if seed is not None:
                b['by_seed'][seed][0] += pts
                b['by_seed'][seed][1] += 1
            for is_for, band in goal_events_list:
                b['time_bands'][band]['gf' if is_for else 'ga'] += 1
            if ev_collected:
                b['events_matches'] += 1
                b['yellow'] += yc
                b['red'] += rc
                b['op_yellow'] += op_yc
                b['op_red'] += op_rc

        # Generic player stats (every starter & anyone with events, zero hardcoded names!)
        p_map = players_by_group[group]
        scen = scen_cache.get(r['variant'])
        if scen and len(scen.get('teams', [])) == 2:
            team_obj = scen['teams'][side]
            ip_phases = team_obj.get('phases', [[]])[0]
            lineup = team_obj.get('lineup') or list(range(min(11, len(team_obj.get('players', [])))))
            for slot_i, p_idx in enumerate(lineup[:11]):
                if 0 <= p_idx < len(team_obj['players']):
                    pname = team_obj['players'][p_idx].get('name', f'Player #{p_idx}')
                    pos = ip_phases[slot_i]['position'] if slot_i < len(ip_phases) else ''
                    rec = p_map.setdefault(pname, {
                        'name': pname, 'position': pos, 'position_group': POSITION_GROUPS.get(pos, 'OTHER'),
                        'appearances': 0, 'goals': 0, 'assists': 0, 'yellow': 0, 'red': 0, 'own_goals': 0,
                        'end_cond_sum': 0.0, 'end_cond_n': 0,
                    })
                    rec['appearances'] += 1
                    if pos and not rec['position']:
                        rec['position'] = pos
                        rec['position_group'] = POSITION_GROUPS.get(pos, 'OTHER')

        if ev_collected:
            for sub in ev.get('substitutions', []):
                if sub.get('side') != side:
                    continue
                p_on = sub.get('player_on') or {}
                nm = p_on.get('name') or sub.get('on_name')
                if nm:
                    pos = p_on.get('ip_position') or ''
                    rec = p_map.setdefault(nm, {
                        'name': nm, 'position': pos, 'position_group': POSITION_GROUPS.get(pos, 'OTHER'),
                        'appearances': 0, 'goals': 0, 'assists': 0, 'yellow': 0, 'red': 0, 'own_goals': 0,
                        'end_cond_sum': 0.0, 'end_cond_n': 0,
                    })
                    rec['appearances'] += 1
            for g in ev.get('goals', []):
                if g.get('cancelled'):
                    continue
                sc = g.get('scorer')
                ast = g.get('assist')
                if sc and sc.get('side') == side:
                    nm = sc.get('name') or 'Unknown'
                    pos = sc.get('ip_position') or ''
                    rec = p_map.setdefault(nm, {
                        'name': nm, 'position': pos, 'position_group': POSITION_GROUPS.get(pos, 'OTHER'),
                        'appearances': 0, 'goals': 0, 'assists': 0, 'yellow': 0, 'red': 0, 'own_goals': 0,
                        'end_cond_sum': 0.0, 'end_cond_n': 0,
                    })
                    if g.get('own_goal'):
                        rec['own_goals'] += 1
                    else:
                        rec['goals'] += 1
                if ast and ast.get('side') == side and not g.get('own_goal'):
                    nm = ast.get('name') or 'Unknown'
                    pos = ast.get('ip_position') or ''
                    rec = p_map.setdefault(nm, {
                        'name': nm, 'position': pos, 'position_group': POSITION_GROUPS.get(pos, 'OTHER'),
                        'appearances': 0, 'goals': 0, 'assists': 0, 'yellow': 0, 'red': 0, 'own_goals': 0,
                        'end_cond_sum': 0.0, 'end_cond_n': 0,
                    })
                    rec['assists'] += 1
            for c in ev.get('cards', []):
                p = c.get('player') or {}
                if p.get('side') == side:
                    nm = p.get('name') or 'Unknown'
                    pos = p.get('ip_position') or ''
                    rec = p_map.setdefault(nm, {
                        'name': nm, 'position': pos, 'position_group': POSITION_GROUPS.get(pos, 'OTHER'),
                        'appearances': 0, 'goals': 0, 'assists': 0, 'yellow': 0, 'red': 0, 'own_goals': 0,
                        'end_cond_sum': 0.0, 'end_cond_n': 0,
                    })
                    if c.get('card') in ('yellow', 'second_yellow'):
                        rec['yellow'] += 1
                    if c.get('card') in ('red', 'second_yellow'):
                        rec['red'] += 1

        # Optional player end-of-match condition from native live_condition or player_states
        cond_recorded: set[str] = set()
        live_cond = ev.get('live_condition') if isinstance(ev, dict) else None
        if isinstance(live_cond, dict) and isinstance(live_cond.get('players'), list):
            for lp in live_cond['players']:
                if lp.get('side') != side:
                    continue
                nm = lp.get('name')
                pcts = [v for v in (lp.get('percent') or []) if isinstance(v, (int, float))]
                if nm in p_map and pcts:
                    p_map[nm]['end_cond_sum'] += float(pcts[-1])
                    p_map[nm]['end_cond_n'] += 1
                    cond_recorded.add(nm)
        pstates = r.get('player_states') or {}
        if isinstance(pstates, dict):
            if isinstance(pstates.get('players'), dict):
                for ps in pstates['players'].values():
                    if ps.get('side') != side:
                        continue
                    nm = ps.get('name')
                    fin = ps.get('finished') or {}
                    cond = fin.get('condition')
                    if nm in p_map and nm not in cond_recorded and isinstance(cond, (int, float)):
                        pct_val = cond / 100.0 if cond > 100 else float(cond)
                        p_map[nm]['end_cond_sum'] += pct_val
                        p_map[nm]['end_cond_n'] += 1
                        cond_recorded.add(nm)
            elif isinstance(pstates.get('teams'), list) and len(pstates.get('teams')) == 2:
                side_states = pstates['teams'][side]
                if isinstance(side_states, list):
                    for ps in side_states:
                        nm = ps.get('name')
                        cond = ps.get('condition')
                        if nm in p_map and nm not in cond_recorded and isinstance(cond, (int, float)):
                            pct_val = cond / 100.0 if cond > 100 else float(cond)
                            p_map[nm]['end_cond_sum'] += pct_val
                            p_map[nm]['end_cond_n'] += 1

    # Build response payload
    variants_out = {}
    for g in sorted(groups_overall.keys()):
        ov = _finalize_bucket(groups_overall[g])
        total_matches = max(1, ov.get('n', 0))
        scale38 = 38.0 / total_matches
        players_list = []
        for rec in players_by_group[g].values():
            apps = rec['appearances'] if rec['appearances'] > 0 else 1
            p_scale = 38.0 / apps
            ga_total = rec['goals'] + rec['assists']
            players_list.append({
                'name': rec['name'],
                'position': rec['position'],
                'position_group': rec['position_group'],
                'appearances': rec['appearances'],
                'goals': rec['goals'],
                'assists': rec['assists'],
                'ga': ga_total,
                'goals_per_38': round(rec['goals'] * p_scale, 1),
                'assists_per_38': round(rec['assists'] * p_scale, 1),
                'ga_per_38': round(ga_total * p_scale, 1),
                'yellow': rec['yellow'],
                'yellow_per_38': round(rec['yellow'] * p_scale, 1),
                'red': rec['red'],
                'red_per_38': round(rec['red'] * p_scale, 2),
                'own_goals': rec['own_goals'],
                'avg_end_condition': round(rec['end_cond_sum'] / rec['end_cond_n'], 1) if rec['end_cond_n'] else None,
            })
        players_list.sort(key=lambda x: (-x['ga'], -x['appearances'], x['name']))

        by_league_out = {
            lg: _finalize_bucket(bkt)
            for lg, bkt in sorted(groups_league[g].items(), key=lambda x: (-x[1]['n'], x[0]))
            if bkt['n'] > 0
        }
        variants_out[g] = {
            'overall': ov,
            'home_away': {
                'home': _finalize_bucket(groups_ha[g]['H']),
                'away': _finalize_bucket(groups_ha[g]['A']),
            },
            'opponent_tiers': {
                'top': _finalize_bucket(groups_tier[g]['top']),
                'mid': _finalize_bucket(groups_tier[g]['mid']),
                'low': _finalize_bucket(groups_tier[g]['low']),
            },
            'by_league': by_league_out,
            'players': players_list,
        }

    # Significance check between A and B when both exist
    significance = None
    if 'A' in variants_out and 'B' in variants_out:
        oa, ob = variants_out['A']['overall'], variants_out['B']['overall']
        if oa.get('n', 0) > 0 and ob.get('n', 0) > 0:
            diff_38 = round(ob['points_per_38'] - oa['points_per_38'], 1)
            se_a = oa.get('points_38_se') or 0.0
            se_b = ob.get('points_38_se') or 0.0
            comb_se = math.sqrt(se_a ** 2 + se_b ** 2) if (se_a or se_b) else None
            z = abs(diff_38) / comb_se if comb_se and comb_se > 0 else None
            if oa.get('seed_count', 0) < 3:
                verdict = '样本种子数偏少（建议 ≥ 5 个完整赛季以降低随机波动）'
                level = 'low_sample'
            elif z is not None and z >= 1.96:
                verdict = f'统计显著差异（B 相对 A {diff_38:+.1f} 分/38轮，z={z:.2f}）'
                level = 'significant'
            elif z is not None and z >= 1.28:
                verdict = f'有一定趋势但未达 95% 显著（{diff_38:+.1f} 分/38轮，建议追加种子）'
                level = 'marginal'
            else:
                verdict = f'差距仍在随机波动范围内（{diff_38:+.1f} 分/38轮，建议继续增加场次）'
                level = 'noise'
            significance = {'diff_points_38': diff_38, 'combined_se': round(comb_se, 2) if comb_se else None, 'z_score': round(z, 2) if z else None, 'level': level, 'message': verdict}

    return {
        'job_id': job.get('id'),
        'total_verified_runs': len(runs),
        'opponent_tiers_meta': {
            'top': [nm for nm, t in opp_tier.items() if t == 'top'],
            'mid': [nm for nm, t in opp_tier.items() if t == 'mid'],
            'low': [nm for nm, t in opp_tier.items() if t == 'low'],
        },
        'variants': variants_out,
        'significance': significance,
    }
