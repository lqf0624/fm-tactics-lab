"""Local, versioned career measurements and chronological validation."""
import copy
from collections import defaultdict
from datetime import date, datetime
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import sqlite3
from statistics import mean, median

from fm27_schedule_recovery import models, predict, signed


def packed(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def default():
    return dict(model=dict(models()[-1], offset={}), shifts=dict(W=0,D=0,L=0), morale_enabled=False,
                injury_days=14, competitions={},bands={})


def key(g):
    return (g['date'], g['competition_id'], g['home_club_uid'], g['away_club_uid'])


def merged(history):
    games, other, injuries, confirmed, rules = {}, defaultdict(set), {}, {}, {}
    for snap in history:
        for uid, dates in (snap['other_games'] or {}).items():
            other[uid].update(dates)
        for g in snap['games']:
            k = key(g)
            if k not in games:
                games[k] = dict(g, minutes={}, kickoff={})
            target = games[k]
            if any(target[field] != g[field] for field in ('home_goals','away_goals','kick_off_time')):
                raise ValueError('已踢赛程存在不同赛果或时间，请为读档重踢建立新的生涯分支')
            for field in ('minutes','kickoff'):
                for uid, value in g.get(field, {}).items():
                    if field=='kickoff' and uid in target[field]:
                        prior=target[field][uid]
                        if any(v is not None and prior.get(k) not in (None,v) for k,v in value.items()):
                            raise ValueError('同场球员状态与已有观测冲突')
                        target[field][uid]={**prior,**{k:v for k,v in value.items() if v is not None}}
                        continue
                    if uid in target[field] and target[field][uid] != value:
                        raise ValueError('已有比赛的 UID 观测发生冲突，请使用独立生涯分支')
                    target[field][uid] = value
        for row in snap['medical'] or []:
            if row['kind'] == 'history' and row['match']:
                injuries[row['day'],row['uid']] = row
        for row in snap.get('clearances', []):
            case = (row['onset'],str(row['uid']))
            if case not in injuries:
                raise ValueError('恢复日期无法关联存档中的该球员比赛伤病')
            if case in confirmed and confirmed[case] != row['cleared']:
                raise ValueError('同一伤病有冲突的恢复日期')
            confirmed[case] = row['cleared']
        rules.update(snap.get('competition_rules', {}))
    ordered = sorted(games.values(), key=lambda g:(g['date'],g['kick_off_time']))
    if len({g['date'] for g in ordered}) != len(ordered):
        raise ValueError('同日出现不同一线队赛程，请核对生涯分支')
    return ordered, other, injuries, confirmed, rules


def supplement(snap, notes):
    if notes.get('source_sha256') != snap['source'] or notes.get('club') != snap['club']:
        raise ValueError('手工核对表必须绑定本次存档 SHA256 和球队 UID')
    for row in notes.get('kickoffs',[]):
        matches=[g for g in snap['games'] if g['date']==row['date'] and g['competition_id']==row['competition']]
        uid=str(row['uid'])
        if len(matches)!=1 or uid not in matches[0]['minutes'] or not str(row.get('source','')).strip():
            raise ValueError('手工开球状态须绑定有出场记录的球员、比赛和观测来源')
        limits={'condition':(0,10000),'fatigue_signed':(-32768,32767),'morale':(1,20)}
        values=matches[0].setdefault('kickoff',{}).setdefault(uid,dict(condition=None,fatigue_raw=None,morale=None))
        measured=row['values']
        if not measured or set(measured)-limits.keys():
            raise ValueError('开球核对值仅接受体能、带符号疲劳和士气')
        for field,value in measured.items():
            low,high=limits[field]
            if type(value)!=int or not low<=value<=high:
                raise ValueError('手工开球状态值或单位有误')
            target='fatigue_raw' if field=='fatigue_signed' else field
            observed=value%65536 if target=='fatigue_raw' else value
            if values[target] not in (None,observed):
                raise ValueError('手工观测与已有回读冲突')
            values[target]=observed
    snap['manual_kickoffs']=notes.get('kickoffs',[])
    for row in notes.get('clearances', []):
        onset, cleared, as_of = (date.fromisoformat(x) for x in (row['onset'],row['cleared'],snap['as_of']))
        if not onset < cleared <= as_of or not str(row.get('source','')).strip():
            raise ValueError('须填写游戏医疗界面确认的恢复日期和来源')
    snap['clearances'] = notes.get('clearances', [])
    for entry, rule in notes.get('competition_rules', {}).items():
        year, comp = map(int, entry.split('/'))
        if year <= 0 or comp <= 0 or not rule.get('source') or not isinstance(rule.get('thresholds'),list):
            raise ValueError('赛事规则需要赛季、赛事、阈值和游戏界面来源')
        thresholds = rule['thresholds']
        if any(not isinstance(t,list) or len(t)!=3 or any(type(n)!=int or n<1 for n in t) for t in thresholds):
            raise ValueError('黄牌规则每项应为累计张数、截止轮次和停赛场数')
        if [t[0] for t in thresholds] != sorted({t[0] for t in thresholds}):
            raise ValueError('黄牌阈值须严格递增')
    snap['competition_rules'] = notes.get('competition_rules', {})


def transitions(games, other, club):
    rows = []
    for a,b in zip(games,games[1:]):
        start, end = (datetime.fromisoformat(g['date']+'T'+g['kick_off_time']) for g in (a,b))
        hours = (end-start).total_seconds()/3600
        if hours <= 0 or a['season_start_year'] != b['season_start_year']:
            continue
        diff = a['home_goals'] - a['away_goals']
        if a['away_club_uid'] == club:
            diff = -diff
        for uid in sorted(a['kickoff'].keys() & b['kickoff'].keys() & a['minutes'].keys()):
            if any(a['date'] <= d <= b['date'] for d in other[uid]):
                continue
            rows.append(dict(day=b['date'], previous=a['date'], uid=uid, hours=hours, minutes=a['minutes'][uid],
                             result='W' if diff>0 else 'L' if diff<0 else 'D',
                             before=a['kickoff'][uid], after=b['kickoff'][uid]))
    return rows


def for_gap(profile, hours):
    return profile['bands'].get(band(hours)) or default()


def estimate(profile, row, field, candidate=False):
    if not candidate:
        profile=for_gap(profile,row['hours'])
    if field == 'morale':
        return max(1,min(20,row['before'][field] + profile['shifts'][row['result']]))
    value = predict(profile['model'],row['uid'],row['before'],row['minutes'],row['hours'])[field]
    return signed(value) if field == 'fatigue_raw' else value


def errors(profile, rows, field, candidate=False):
    by_day = defaultdict(list)
    for row in rows:
        actual = row['after'][field]
        if field == 'fatigue_raw':
            actual = signed(actual)
        by_day[row['day']].append(abs(estimate(profile,row,field,candidate)-actual))
    return mean(map(mean,by_day.values())) if by_day else None


def band(hours):
    return '极端密集' if hours < 72 else '密集' if hours < 96 else '正常'


def candidates(profile, field, training):
    if field == 'morale':
        groups = defaultdict(list)
        for r in training:
            groups[r['result']].append(r['after'][field]-r['before'][field])
        shifts = {k:round(median(groups[k])) if groups[k] else v for k,v in profile['shifts'].items()}
        yield dict(profile, shifts=shifts, morale_enabled=True)
    elif field == 'condition':
        for half in (40,60,80,100,120):
            for cost in (750,1000,1250,1500):
                curve=dict(half_life=half,cost_per_90=[cost])
                yield dict(profile,model=dict(profile['model'],condition=curve))
    else:
        coefficients = models()[-1]['fatigue']
        for load in (.7,1,1.3):
            for recovery in (.7,1,1.3):
                yield dict(profile, model=dict(profile['model'],fatigue=[
                    *coefficients[:2],coefficients[2]*load,coefficients[3]*recovery]))


def validate_field(profile, rows, field, evaluated_through=None):
    rows = [r for r in rows if r['before'].get(field) is not None and r['after'].get(field) is not None]
    days = sorted({r['day'] for r in rows})
    stats = dict(intervals=len(days),players=len(rows),adopted=False)
    # Split whole fixtures, never put players from one fixture on both sides.
    if len(days) < 5:
        return profile, stats
    split = days[max(3, len(days)*2//3)]
    train = [r for r in rows if r['day'] < split]
    test = [r for r in rows if r['day'] >= split and (not evaluated_through or r['day']>evaluated_through)]
    if len({r['day'] for r in test}) < 2:
        return profile, stats
    stats['evaluated_through'] = max(r['day'] for r in test)
    candidate = min(candidates(profile,field,train),key=lambda p:errors(p,train,field,True))
    baseline, proposed = errors(profile,test,field), errors(candidate,test,field,True)
    stats.update(holdout_from=split, baseline_mae=baseline, candidate_mae=proposed, bands={})
    for label in ('正常','密集','极端密集'):
        group = [r for r in test if band(r['hours']) == label]
        stats['bands'][label] = dict(intervals=len({r['day'] for r in group}),players=len(group),
                                     baseline_mae=errors(profile,group,field),candidate_mae=errors(candidate,group,field,True))
    output=copy.deepcopy(profile)
    for label,detail in stats['bands'].items():
        detail['adopted']=detail['intervals']>=2 and detail['candidate_mae']<detail['baseline_mae']
        if not detail['adopted']:
            continue
        settings=output['bands'].setdefault(label,dict(model=copy.deepcopy(default()['model']),
                                                       shifts=dict(W=0,D=0,L=0),morale_enabled=False))
        if field=='morale':
            settings['shifts']=candidate['shifts']
            settings['morale_enabled']=output['morale_enabled']=True
        else:
            name='fatigue' if field=='fatigue_raw' else field
            settings['model'][name]=candidate['model'][name]
        stats['adopted']=True
    return output, stats


def audit_bookings(history, games, rules):
    from simulate_season import LEAGUE_THRESHOLDS, book
    checked = []
    for a,b in zip(history,history[1:]):
        comp,year=b.get('league'),b.get('league_season')
        if (a.get('league'),a.get('league_season'))!=(comp,year) or a['as_of']==b['as_of']:
            continue
        thresholds=rules.get(f'{year}/{comp}',{}).get('thresholds',LEAGUE_THRESHOLDS.get(str(comp)))
        if thresholds is None:
            continue
        fixtures=[g for g in games if (g['competition_id'],g['season_start_year'])==(comp,year)]
        # Results retained in the earlier save distinguish pre/post match saves on match day.
        earlier={key(g) for g in a['games']}
        new=[g for g in fixtures if a['as_of']<=g['date']<=b['as_of'] and key(g) not in earlier]
        if len(new)!=1 or not a['bookings'] or not b['bookings']:
            continue
        g=new[0]
        round_number=b.get('league_rounds',{}).get(g['date'])
        if round_number is None:
            continue
        for uid in a['bookings'].keys() & b['bookings'].keys():
            before,old_minutes,old_red=a['bookings'][uid]
            after,played,red=b['bookings'][uid]
            if after<=before or old_red!=red or not 0<played-old_minutes<=130:
                continue
            if g['minutes'].get(uid)!=played-old_minutes:
                continue
            _,ban=book(before,after-before,round_number,thresholds)
            # The save does not identify the reason or remaining length of an issued ban.
            same_day=None if b.get('sanctions') is None else any(
                x['uid']==uid and x['date']==g['date'] and x['competition']==comp for x in b['sanctions'])
            checked.append(dict(uid=uid,date=g['date'],competition=comp,round=round_number,
                                before=before,after=after,rule_ban=ban,same_day_competition_ban=same_day))
    return checked


def fit(history, previous, new_rows):
    snap = history[-1]
    games, other, injuries, cleared, rules = merged(history)
    rows = transitions(games,other,snap['club'])
    prior = previous or default()
    profile = copy.deepcopy(prior)
    scores = []
    for row in rows:
        for field in ('condition','fatigue_raw','morale'):
            if (row['day'],row['uid'],field) not in new_rows:
                continue
            actual = row['after'].get(field)
            if actual is None or row['before'].get(field) is None:
                continue
            if field == 'fatigue_raw':
                actual = signed(actual)
            scores.append(dict(day=row['day'],uid=row['uid'],field=field,actual=actual,
                               predicted=estimate(prior,row,field),hours=row['hours']))
    stats = {}
    tested = dict(profile.get('evaluated_through',{}))
    for field in ('condition','fatigue_raw','morale'):
        profile,stats[field] = validate_field(profile,rows,field,tested.get(field))
        if 'evaluated_through' in stats[field]:
            tested[field]=stats[field]['evaluated_through']
    durations = sorted((onset, (date.fromisoformat(end)-date.fromisoformat(onset)).days)
                       for (onset,_),end in cleared.items())
    dates = sorted({d for d,n in durations})
    health = dict(cases=len(injuries), confirmed=len(durations), adopted=False)
    if len(dates)>=5:
        cutoff=dates[max(3,len(dates)*2//3)]
        # A case still unresolved at the cutoff cannot train the candidate.
        train=[n for (onset,uid),end in cleared.items() if end<cutoff
               for n in [(date.fromisoformat(end)-date.fromisoformat(onset)).days]]
        test=[n for d,n in durations if d>=cutoff and d>tested.get('injury','')]
        test_dates=[d for d,n in durations if d>=cutoff and d>tested.get('injury','')]
        if train and len(set(test_dates))>=2:
            tested['injury']=max(test_dates)
            candidate=round(median(train))
            old=mean(abs(n-profile['injury_days']) for n in test)
            new=mean(abs(n-candidate) for n in test)
            health.update(baseline_mae=old,candidate_mae=new,holdout_from=cutoff,adopted=new<old)
            if new<old:
                profile['injury_days']=candidate
    exposure=sum(m for g in games for m in g['minutes'].values() if m>0)
    observed={(g['date'],uid) for g in games for uid,m in g['minutes'].items() if m>0}
    linked=len(injuries.keys() & observed)
    health.update(known_player_minutes=exposure,linked_cases=linked,
                  per_1000_player_hours=linked*60000/exposure if exposure and snap['medical'] is not None else None)
    cards=snap['bookings']
    total=sum(x[0] for x in cards.values()) if cards is not None else None
    minutes=sum(x[1] for x in cards.values()) if cards is not None else None
    health['by_kickoff_gap'] = {}
    for previous_game, game in zip(games,games[1:]):
        if game['season_start_year'] != previous_game['season_start_year']:
            continue
        start,end = [datetime.fromisoformat(g['date']+'T'+g['kick_off_time']) for g in (previous_game,game)]
        group=health['by_kickoff_gap'].setdefault(band((end-start).total_seconds()/3600),
                                                 dict(fixtures=0,player_minutes=0,cases=0))
        known=[uid for uid,m in game['minutes'].items() if m>0]
        if known:
            group['fixtures']+=1
            group['player_minutes']+=sum(game['minutes'][u] for u in known)
            group['cases']+=sum((game['date'],u) in injuries for u in known)
    if not any(h['medical'] is not None for h in history):
        health['cases']=health['linked_cases']=None
        for group in health['by_kickoff_gap'].values():
            group['cases']=None
    profile['evaluated_through']=tested
    profile['competitions']=rules
    stats.update(injury=health,yellow=dict(league_bookings=total,league_player_minutes=minutes,
                 per_90=90*total/minutes if minutes else None,competition=snap.get('league'),verified_rules=rules,
                 crossings=audit_bookings(history,games,rules)))
    return profile,dict(as_of=snap['as_of'],games=len(games),kickoffs=sum(bool(g['kickoff']) for g in games),
                        warnings=snap['warnings'],metrics=stats,comparisons=scores,
                        estimated_returns=[r for r in (snap['medical'] or []) if r['kind']=='typed'])


def measured_keys(games, other, club):
    return {(r['day'],r['uid'],field) for r in transitions(games,other,club)
            for field in ('condition','fatigue_raw','morale')
            if r['before'].get(field) is not None and r['after'].get(field) is not None}


def database(project):
    root = Path(project)/'career_calibration'
    root.mkdir(parents=True,exist_ok=True)
    con = sqlite3.connect(root/'careers.sqlite3',timeout=60)
    con.execute('CREATE TABLE IF NOT EXISTS revisions (career TEXT, seq INTEGER, day TEXT, source TEXT, '
                'digest TEXT, snapshot TEXT, profile TEXT, report TEXT, PRIMARY KEY(career,seq), UNIQUE(career,digest))')
    return con


def update(project, career, snap):
    digest = sha256(packed(snap).encode()).hexdigest()
    con = database(project)
    try:
        with con:
            con.execute('BEGIN IMMEDIATE')
            existing=con.execute('SELECT report FROM revisions WHERE career=? AND digest=?',(career,digest)).fetchone()
            if existing:
                latest=con.execute('SELECT report FROM revisions WHERE career=? AND source=? ORDER BY seq DESC LIMIT 1',
                                   (career,snap['source'])).fetchone()
                return json.loads(latest[0])
            records=con.execute('SELECT snapshot,profile FROM revisions WHERE career=? ORDER BY seq',(career,)).fetchall()
            history=[json.loads(r[0]) for r in records]
            prior=json.loads(records[-1][1]) if records else None
            if history:
                last=history[-1]
                if any(last[k]!=snap[k] for k in ('identity','club','managers')) or snap['as_of']<last['as_of'] or (
                        snap['as_of']==last['as_of'] and snap['source']!=last['source']):
                    raise ValueError('球队、经理或存档时间线冲突，请使用独立生涯分支')
                # A game update can occur during one career. Keep the historical versions
                # selectable by date but begin a new pool at each version change.
                boundary=next((i+1 for i in range(len(history)-1,-1,-1)
                               if (history[i]['build'],history[i]['engine'])!=(snap['build'],snap['engine'])),0)
                history=history[boundary:]
                if not history:
                    prior=None
                old_games,other,*_=merged(history)
                old_keys=measured_keys(old_games,other,snap['club'])
            else:
                old_keys=set()
            history.append(snap)
            games,other,*_=merged(history)
            keys=measured_keys(games,other,snap['club'])
            profile,report=fit(history,prior,keys-old_keys)
            revision=len(records)+1
            report.update(career=career,version=revision,compared_against=revision-1 if prior else 0,profile=profile,
                          source_sha256=snap['source'],club=snap['club'])
            con.execute('INSERT INTO revisions VALUES(?,?,?,?,?,?,?,?)',
                        (career,revision,snap['as_of'],snap['source'],digest,packed(snap),packed(profile),packed(report)))
            return report
    finally:
        con.close()


def load(project, career, dataset, club, engine):
    con=database(project)
    try:
        row=con.execute('SELECT seq,snapshot,profile,report FROM revisions WHERE career=? AND '
                        '(day<? OR (day=? AND source=?)) ORDER BY seq DESC LIMIT 1',
                        (career,dataset['date'],dataset['date'],dataset['source_sha256'])).fetchone()
        if not row:
            raise ValueError('该生涯截至模拟日期没有校准记录；请先校准或留空使用随包参数')
        snap=json.loads(row[1])
        managers=sorted(str(m.get('manager_staff_uid') or m.get('manager_name') or '')
                        for m in dataset['managed'] if m['club_uid']==club)
        identity=next((c['unique_id'] for c in dataset['clubs'] if c['uid']==club),None)
        if (snap['club']!=club or snap['engine']!=engine or snap['build']!=str(dataset['build'])
                or snap['managers']!=managers or snap['identity']!=identity):
            raise ValueError('生涯参数的球队或版本与模拟存档不同')
        known={key(g):(g['home_goals'],g['away_goals']) for g in snap['games']}
        if any(key(g) in known and known[key(g)]!=(g['home_goals'],g['away_goals'])
               for g in dataset['fixtures'] if g.get('played') and g['home_team_slot']==g['away_team_slot']==0):
            raise ValueError('存档历史赛果与所选生涯不同')
        return dict(career=career,version=row[0],as_of=snap['as_of'],profile=json.loads(row[2]),
                    metrics=json.loads(row[3])['metrics'],
                    starting_condition=snap['condition'] if snap['source']==dataset['source_sha256'] else {})
    finally:
        con.close()


def write_report(out, report):
    out.mkdir(parents=True,exist_ok=True)
    (out/'calibration.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    metrics=report['metrics']
    labels={'condition':'体能','fatigue_raw':'疲劳','morale':'士气','injury':'伤病','yellow':'黄牌'}
    def number(value):
        return '未知' if value is None else f'{value:.2f}'
    summary=[]
    for field in ('condition','fatigue_raw','morale'):
        m=metrics[field]
        bands='；'.join(f"{name} {b['intervals']} 场，{number(b['candidate_mae'])}" for name,b in m.get('bands',{}).items())
        summary.append(f"<tr><td>{labels[field]}</td><td>{m['intervals']} 个间隔 / {m['players']} 人次</td>"
                       f"<td>{number(m.get('baseline_mae'))}</td><td>{number(m.get('candidate_mae'))}</td>"
                       f"<td>{'采用新参数' if m['adopted'] else '沿用'}。{bands}</td></tr>")
    h,c=metrics['injury'],metrics['yellow']
    cards=''.join(f"<tr><td>{r['date']}</td><td>{r['uid']}</td><td>{r['before']} → {r['after']}</td>"
                  f"<td>{r['rule_ban']}</td><td>{ {True:'有记录',False:'未见记录',None:'未知'}[r['same_day_competition_ban']] }</td></tr>"
                  for r in c['crossings'])
    details=''.join(f"<tr><td>{r['day']}</td><td>{r['uid']}</td><td>{labels[r['field']]}</td>"
                    f"<td>{r['predicted']}</td><td>{r['actual']}</td><td>{r['predicted']-r['actual']:+d}</td></tr>"
                    for r in report['comparisons'])
    coverage_note = ''
    if report['games'] and not report['kickoffs']:
        coverage_note = ('<p>未匹配到这支球队的开球状态，体能、疲劳和士气参数保持不变。'
                         '如果保存了同一生涯分支的原始 PKM 录像，可以选择录像目录再次校准。</p>')
    html=f"""<!doctype html><meta charset="utf-8"><title>生涯校准</title><h1>{escape(report['career'])} · 校准 v{report['version']}</h1>
<p>存档日期 {report['as_of']}，已踢 {report['games']} 场，其中 {report['kickoffs']} 场有开球回读。
逐人回测使用实际出场分钟和更新前的 v{report['compared_against']}，v0 为随包基线。未覆盖的分钟和状态保留未知。</p>
{coverage_note}
<table><tr><th>字段</th><th>覆盖</th><th>原参数留出平均绝对误差</th><th>候选误差</th><th>决定及分档误差</th></tr>{''.join(summary)}</table>
<p>赛程档位按开球间隔划分，极端密集 &lt;72 小时，密集 72 至不足 96 小时，正常 ≥96 小时。真实终场至开球的休息时数未知。</p>
<h2>伤病</h2><p>生涯中能与出场分钟对齐的比赛伤病 {number(h['linked_cases'])} 次，覆盖 {h['known_player_minutes']} 球员分钟。
每千球员小时 {number(h['per_1000_player_hours'])} 次。确认恢复日期 {h['confirmed']} 例，本版使用 {report['profile']['injury_days']} 天。
存档中的预计复出另列在 JSON。未确认恢复的病例不用于拟合时长。</p>
<h2>黄牌</h2><p>本档一线队联赛读到 {number(c['league_bookings'])} 张，{number(c['league_player_minutes'])} 球员分钟，
每 90 球员分钟 {number(c['per_90'])} 张。可核对的累计变动 {len(c['crossings'])} 条。停赛记录只核对签发日和赛事范围。</p>
<table><tr><th>日期</th><th>UID</th><th>累计</th><th>按规则停赛场数</th><th>同日赛事停赛</th></tr>{cards}</table>
<p>{escape('；'.join(report['warnings']))}</p><h2>新增球员对照</h2>
<table><tr><th>日期</th><th>球员 UID</th><th>字段</th><th>原预测</th><th>实测</th><th>误差</th></tr>{details}</table>"""
    (out/'calibration.html').write_text(html,encoding='utf8')
