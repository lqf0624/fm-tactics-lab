"""Read observed career data. Match inputs are inspected before native preparation."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from collections import defaultdict
from datetime import date

from desktop_save_players import selected_players
from desktop_save_worker import plain


def league_bookings(save, people):
    from fmsave.readers.season_stats import (GOALKEEPER_POSITION, SeasonPlayer, build_season_stats,
                                             find_season_stats_layout, read_season_stats_section)
    context = save._context
    layout = find_season_stats_layout(save.info.build)
    body, walk = read_season_stats_section(save._container_index, layout)
    db = context.player_records()
    index = context.club_index()
    players = {db.pindexes[db.position_by_uid[p.uid]]: SeasonPlayer(
        uid=p.uid, name=p.name, team_id=p.team_id, goalkeeper=GOALKEEPER_POSITION in p.natural_positions)
        for p in people}
    rows, _ = build_season_stats(walk, body, players, index.team_to_club, index.club_by_uid, layout)
    identities = {p.uid:p for p in people}
    return {str(identities[r.player_uid].unique_id): [r.yellow_cards, r.minutes, r.red_cards]
            for r in rows if r.kind == 'league' and r.team_slot == 0
            and r.club_uid == identities[r.player_uid].club_uid}


def sanctions(save, people):
    from fmsave import _checks
    from fmsave._layouts import SuspensionLayout, find_layout
    from fmsave.readers.suspensions import locate_suspensions, suspension_stats
    info,ctx=save.info,save._context
    layout=find_layout(SuspensionLayout,'game_db',info.section_schemas['game_db'],info.build).layout
    with ctx.section('game_db') as raw:
        db=ctx.player_records()
        entries=locate_suspensions(raw,db,layout)
        check=_checks.check_suspensions(suspension_stats(entries,len(db.record_offsets),info.game_date),
                                        save._gate_bounds(),len(raw))
        _checks.enforce_checks((check,),strict=True)
        return [{'uid':str(p.unique_id),'date':e.issued.isoformat(),'competition':e.scope_id}
                for p in people for e in entries.get(db.position_by_uid[p.uid],()) if e.scope_code==1]


def medical(save, people, club):
    from fmsave._errors import UnsupportedGameError
    from fmsave.readers.injuries import build_injury_records, find_injury_manager_layout, walk_injury_manager
    from fmsave.table import Table
    info, ctx = save.info, save._context
    if 'injury_manager' not in info.section_schemas:
        raise UnsupportedGameError('存档缺少伤病记录段')
    layout = find_injury_manager_layout(info.section_schemas['injury_manager'], info.build)
    identities = {p.uid:str(p.unique_id) for p in people}
    with ctx.section('injury_manager') as data:
        walk = walk_injury_manager(data, layout, info.file_name)
        rows, _ = build_injury_records(data, walk, ctx.player_records(), Table(tuple(people), type(people[0])),
                                       ctx.club_index(), save.injury_types(), info.game_date, layout)
        return [dict(uid=identities[r.player_uid], day=r.date.isoformat(), kind=str(r.kind),
                     type_id=r.type_id, match=bool(r.cause and r.cause.raw == 1))
                for r in rows if r.player_uid in identities and r.date and
                ((r.kind == 'history' and r.club_uid == club and r.team_slot == 0) or
                 (r.kind == 'typed' and r.date >= info.game_date))]


def minutes(save, people, games, club):
    from fmsave.readers.matches import find_match_record_layout, locate_match_records
    info, ctx = save.info, save._context
    layout = find_match_record_layout(info.section_schemas['game_db'], info.build)
    identities = {p.uid:str(p.unique_id) for p in people}
    by_match = defaultdict(list)
    for game in games:
        other = 'away' if game['home_club_uid'] == club else 'home'
        by_match[game['date'], game['competition_id'], game[other+'_team_id']].append(game)
    other_games = defaultdict(list)
    with ctx.section('game_db') as raw:
        db = ctx.player_records()
        for position, records in locate_match_records(raw, db, layout, info.game_date).items():
            uid = identities.get(db.uids[position])
            if uid is None:
                continue
            for row in records:
                day = row.date.isoformat()
                found = by_match.get((day, row.competition_id, row.opponent_team_id), [])
                if len(found) != 1:
                    other_games[uid].append(day)
                elif row.minutes is not None and 0 <= row.minutes <= layout.maximum_minutes:
                    table = found[0]['minutes']
                    if uid in table and table[uid] != row.minutes:
                        raise ValueError('同一球员的出场时间记录冲突')
                    table[uid] = row.minutes
    return other_games


def inspect(payload, game, club, native_clubs, app, tmp):
    path, log = tmp/'input.pkm', tmp/'inspection.jsonl'
    path.write_bytes(payload)
    log.unlink(missing_ok=True)
    env = {k:v for k,v in os.environ.items() if not k.startswith(('FM27_EPISODE_', 'FM27_IMPORT_', 'FM27_EXPORT_'))}
    env['FM27_READ_CAREER_KICKOFF'] = '1'
    proc = subprocess.run([str(app.native_host()), '--fixture', str(path), '--output', str(log), '--inspect-fixture'],
                          cwd=app.ROOT, env=env, capture_output=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        raise ValueError(f'录像读取退出码 {proc.returncode}')
    rows = [json.loads(s) for s in log.read_bytes().splitlines()]
    if not any(r.get('event') == 'native_fixture_inspected' and r.get('simulation_ticks_executed') == 0
               and r.get('preparation_executed') is False for r in rows):
        raise ValueError('缺少赛前只读凭据')
    snapshot, = [r for r in rows if r.get('event') == 'native_recorded_fixture_state' and r.get('stage') == 'recorded']
    teams = snapshot['teams']
    if [t['club_uid'] for t in teams] != [native_clubs[game[s+'_club_uid']] for s in ('home','away')]:
        raise ValueError('录像球队与赛程不同')
    team = teams[int(game['away_club_uid'] == club)]
    count = team['registered_count']
    squad = team['players'][:count]
    if not 11 <= count <= len(team['players']) <= 26 or [p['slot'] for p in squad] != list(range(count)):
        raise ValueError('录像名单不完整')
    result = {str(p['uid']):dict(condition=p['condition'] if 0 <= p['condition'] <= 10000 else None,
                                 fatigue_raw=p['fatigue_raw'], morale=p['morale'] if 1 <= p['morale'] <= 20 else None)
              for p in squad if 0 < p['uid'] < 0xffffffff}
    if len(result) != count:
        raise ValueError('录像球员 UID 不唯一')
    return result


def kickoffs(save, games, club, app, recordings, tmp, warnings):
    from fmsave._container import match_file_entries, read_directory_entry
    # Stable save-local home team plus packed date, followed by a native two-team check.
    markers = defaultdict(list)
    for game in games:
        day = date.fromisoformat(game['date'])
        marker = (day.year*512 + day.timetuple().tm_yday).to_bytes(3,'little') + game['home_team_id'].to_bytes(4,'little')
        markers[marker].append(game)
    if not markers:
        return
    pattern = re.compile(b'|'.join(re.escape(x) for x in markers))
    clubs = {c.uid:c.unique_id for c in save.clubs()}
    # A career carried over to a new patch can contain recordings from several builds.
    prefixes = tuple(bytes.fromhex(version + '4c000002')
                     for version in ('1b000000', '1b000100', '1b010000', '1b010001', '1b020000', '1b020001'))
    recording_header = re.compile(b'|'.join(re.escape(prefix) for prefix in prefixes))
    header = bytes.fromhex('03016d6b702e0000')
    seen = set()
    def admit(payload, external):
        if not payload.startswith(header) or not payload.startswith(prefixes, len(header)):
            return
        matches = list(pattern.finditer(payload))
        if len(matches) != 1 or len(markers[matches[0][0]]) != 1:
            return
        game, = markers[matches[0][0]]
        digest = hashlib.sha256(payload).hexdigest()
        if digest in seen:
            return
        seen.add(digest)
        try:
            observed = inspect(payload, game, club, clubs, app, tmp)
        except (ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            warnings.append(f"{game['date']} 录像跳过：{exc}")
            return
        if 'kickoff' in game and game['kickoff'] != observed:
            raise ValueError(f"{game['date']} 有互相冲突的开球观测，请检查生涯分支")
        game.update(kickoff=observed, recording=digest, recording_source='selected_pkm' if external else 'save')
    for entry in match_file_entries(save._container_index):
        raw = read_directory_entry(save._container_index, entry)
        if entry.extension == '.apm' and raw.startswith(prefixes,9):
            admit(header + raw[9:], False)
        elif entry.extension == '.scm':
            start = recording_header.search(raw)
            if start and not recording_header.search(raw, start.end()):
                admit(header + raw[start.start():], False)
    if recordings:
        if not recordings.is_dir():
            raise ValueError('录像目录不存在')
        for path in sorted(recordings.glob('*.pkm')):
            if path.stat().st_size <= 64*1024*1024:
                admit(path.read_bytes(), True)


def collect(source, dataset, club, app, recordings, work):
    import desktop_save_compat
    desktop_save_compat.install()
    import fmsave
    from fmsave._errors import ReaderCheckError, UnsupportedGameError
    if app.desktop_engine.sha(source) != dataset['source_sha256']:
        raise ValueError('原始存档已更新，请重新导入')
    warnings = []
    with fmsave.open(source) as save:
        people, *_ = selected_players(save, {club}, roster_only=True)
        people = [p for p in people if p.unique_id]
        if not people:
            raise ValueError('球队没有可绑定 UID 的球员')
        games = [dict(f, minutes={}) for f in dataset['fixtures'] if f['played'] and f['date'] and f['kick_off_time']
                 and f['home_team_slot'] == f['away_team_slot'] == 0 and club in (f['home_club_uid'], f['away_club_uid'])
                 and f['date'] <= dataset['date']]
        games.sort(key=lambda g:(g['date'],g['kick_off_time']))
        snapshot = dict(as_of=dataset['date'], build=str(save.info.build), club=club, source=dataset['source_sha256'],
                        identity=next(c.unique_id for c in save.clubs() if c.uid == club),
                        games=games, warnings=warnings,
                        condition={str(p.unique_id):p.raw_condition for p in people if 0 <= p.raw_condition <= 10000})
        snapshot['managers'] = sorted(str(m.get('manager_staff_uid') or m.get('manager_name') or '')
                                      for m in dataset.get('managed', []) if m['club_uid']==club)
        leagues = [l for l in dataset.get('leagues',[]) if club in l['club_uids'] and l.get('complete')]
        snapshot['league'] = leagues[0]['competition_id'] if len(leagues)==1 else None
        snapshot['league_season'] = leagues[0]['season'] if len(leagues)==1 else None
        schedule=sorted((g for g in dataset['fixtures'] if g['competition_id']==snapshot['league']
                         and g['season_start_year']==snapshot['league_season'] and g['home_team_slot']==g['away_team_slot']==0
                         and club in (g['home_club_uid'],g['away_club_uid']) and g['date']),
                        key=lambda g:(g['date'],g['kick_off_time'] or ''))
        if len(schedule)==38 and len({(g['home_club_uid'],g['away_club_uid']) for g in schedule})==38:
            snapshot['league_rounds']={g['date']:i for i,g in enumerate(schedule,1)}
        for key, reader in [('bookings',lambda:league_bookings(save,people)), ('sanctions',lambda:sanctions(save,people)),
                            ('medical',lambda:medical(save,people,club)),
                            ('other_games',lambda:minutes(save,people,games,club))]:
            try:
                snapshot[key] = reader()
            except (UnsupportedGameError, ReaderCheckError) as exc:
                warnings.append(f'{key} 未知：{exc}')
                snapshot[key] = None
                if key=='other_games':
                    for game in games:
                        game['minutes'].clear()
        with tempfile.TemporaryDirectory(dir=work) as tmp:
            kickoffs(save, games, club, app, recordings, Path(tmp), warnings)
    if app.desktop_engine.sha(source) != snapshot['source']:
        raise ValueError('校准期间存档发生变化')
    return snapshot
