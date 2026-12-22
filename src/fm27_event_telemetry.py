"""Normalize original accumulator records. Unknown semantics remain null."""
import bisect
import gzip
import itertools
import json
import math
import os
import struct
import tempfile
from collections import Counter, defaultdict

VERSION=1
SUPPORTED_DLLS = frozenset({
    '4781439443abfb4b8197de03f1bed5b76063c862d014cfe01c5f54d83c9875ee',
    'c986c4696bd672d0e78491d51fd5fb141268cfabc5fc13256879e54a1b2d95d4',
    '56f41570fc37ef339e31fa95646b5247c1c3d7fe2aea69f701a43d17783eb0e5',
})
TABLES=('shots','passes','turnovers','discipline','pressure_and_saves','unresolved_goals')

SHOT_FORM={0:'常规',1:'凌空',2:'头球',3:'直接任意球',4:'点球'}
ACTION={3:'传中',9:'拦截',10:'争顶',12:'传球',14:'获球',15:'丢球',18:'门将抱住',19:'门将扑出',22:'铲抢',24:'关键传球',28:'压迫行动'}
PERIODS={6,7}
SHOT_TOLERANCE=2e-5


def floats(blob,offset,count=1):
    z=struct.unpack_from('<'+'f'*count,blob,offset)
    return tuple(a if math.isfinite(a) else None for a in z)


def completed(r):
    if not r['resolved']:return None
    _,kind,subtype,_,_,depth=r['result']
    # 255 is an end leaf in the runtime ledger rather than a published action.
    if depth and kind<=29:return not(kind<21 and (0x1c4206>>kind)&1)
    return subtype==0


def on_target(r):
    if not r['resolved']:return None
    _,kind,subtype,_,_,depth=r['result']
    # The terminal pseudo-record 255/7 and root continuation 7 enter
    # the scored-on-target counter. Check all labels against each side's native total.
    return kind in (18,19,20) if depth and kind<=29 else subtype in (5,7)


def zone(x,y):
    if x is None or y is None or not(-39<=x<=39 and -57<=y<=57):return None
    band='禁区' if y>=36 and abs(x)<=20.16 else '前场' if y>=17.5 else '中场' if y>=-17.5 else '后场'
    lane='中路' if abs(x)<=9 else '肋部' if abs(x)<=20.16 else '边路'
    return band+lane


def orient(x,y,r):
    if x is None or y is None:return None,None
    sign=1 if r['positive_side']==r['side'] else -1
    return sign*x,sign*y


def basic(r,match,positions,roles):
    raw=bytes.fromhex(r['raw']); x,y=floats(raw,0,2);tx,ty=floats(raw,0x10,2)
    nx,ny=orient(x,y,r);ex,ey=orient(tx,ty,r)
    role=roles.get((r['side'],0 if r['phase']==0 else 1,r['position']))
    return dict(match_id=match,event_id=r['id'],event_sequence=r['seq'],side=r['side'],roster_index=r['index'],native_id=r['native_id'] or None,
                phase='IP' if r['phase']==0 else 'OOP',slot=positions.get(r['position']),formation_role_flags=role,tick=r['tick'],clock=r['clock'],
                minute=r['clock']//240+1 if r['clock']>=0 and r['period'] in PERIODS else None,period=r['period'],score_before=r['score'],
                x=x,y=y,forward_y=ny,goal_facing_x=nx,origin_zone=zone(nx,ny),target_x=tx,target_y=ty,target_zone=zone(ex,ey),
                goal_facing_target_x=ex,forward_target_y=ey,native_flags=r['flags'],native_kind=r['kind'],native_subtype=r['subtype'])


def choose_shots(arms,expected,where):
    """Use complete observed record accounting, never impute a missing attempt."""
    count,xg=expected
    def valid(xs):return len(xs)==count and abs(sum(r['xg'] for r in xs)-xg)<=SHOT_TOLERANCE
    clean=[r for r in arms if not r['reclassified']]
    if valid(clean):return clean
    if valid(arms):return arms
    if len(arms)<count or len(arms)>40 or math.comb(len(arms),count)>250000:
        raise ValueError(f'{where}: observed versus native count/xG ({len(arms)}, {sum(r["xg"] for r in arms)}) / {expected}')
    matches=[]
    for xs in itertools.combinations(arms,count):
        if valid(xs):
            matches.append(xs)
            if len(matches)>1:break
    if len(matches)!=1:raise ValueError(f'{where}: player shot reconciliation nonunique or impossible: {len(matches)} ({len(arms)}, {count}, {xg})')
    return list(matches[0])


def goal_links(shots,incidents,score):
    goals=sorted((r for r in incidents if r['native_type'] in (1,2,3)),key=lambda r:r['native_tick'])
    if [sum((1-g['side'] if g['native_type']==2 else g['side'])==s for g in goals) for s in (0,1)]!=score:
        raise ValueError('Goal registry disagrees with the final score')
    # On 27.2 some goals have a companion incident at the same tick. The
    # accumulator then posts the shot after the scoreboard has already changed.
    companions={(r['side'],r['roster_index'],r['native_tick'],(r.get('person') or {}).get('native_id'))
                for r in incidents if r['native_type']==47}
    running_score=[0,0]
    for r in shots:r.update(goal=False,goal_link='no_final_goal_at_same_shooter_tick',goal_registry_id=None)
    unresolved=[]
    for g in goals:
        before=running_score.copy()
        credited_side=1-g['side'] if g['native_type']==2 else g['side']
        running_score[credited_side]+=1
        if g['native_type']==2:
            unresolved.append(dict(goal_id=g['index'],reason='own_goal_without_credited_shot'));continue
        same=[r for r in shots if r['side']==g['side'] and r['roster_index']==g['roster_index']]
        exact=[r for r in same if r['tick']==g['native_tick']]
        uid=(g.get('person') or {}).get('native_id')
        delayed=not exact and uid and (g['side'],g['roster_index'],g['native_tick'],uid) in companions
        if delayed:
            # Require a unique scoring terminal within 30 seconds (four ticks/s).
            # Keep the accumulator timestamp and expose the original goal tick.
            possible=[r for r in same if r['native_id']==uid and r['terminal'][1:3]==[255,7]
                      and 0<r['tick']-g['native_tick']<=120 and r['score_before']==running_score]
            link='delayed_shot_verified_by_registry_and_score'
        else:
            possible=exact or [r for r in same if abs(r['tick']-g['native_tick'])<=20]
            link='exact_final_registry_tick' if exact else 'unique_final_registry_within_20_ticks'
        if len(possible)==1 and possible[0]['goal'] is False:
            shot=possible[0]
            shot.update(goal=True,goal_registry_id=g['index'],goal_link=link)
            if delayed:
                shot.update(goal_registry_tick=g['native_tick'],score_before=before)
            continue
        for r in possible:
            if r['goal'] is False:
                r.update(goal=None,goal_link='ambiguous_final_registry')
        unresolved.append(dict(goal_id=g['index'],reason='unmatched_or_nonunique_final_registry',side=g['side']))
    return unresolved


def possession(boundaries):
    result=[]; owner=None; restart=None; takeover=None; period=None; from_live=False
    for r in boundaries:
        if r['period'] not in PERIODS:
            continue
        if period!=r['period']:
            owner=None;restart=None;takeover=None;from_live=False;period=r['period']
        if r['deadball']:
            owner=None;restart=r['deadball'];takeover=None;from_live=False
        elif r['owner'] in (0,1) and owner!=r['owner']:
            from_live=owner in (0,1);owner=r['owner'];takeover=r['tick']
            if from_live:restart=None
        result.append(dict(tick=r['tick'],period=period,dead=r['deadball'],owner=owner,restart=restart,takeover=takeover,from_live=from_live))
    return result


def supply_type(p,shot):
    dx=p['goal_facing_x']; dy=p['forward_y']; ex=shot['goal_facing_x'];ey=shot['forward_y']
    if None not in (dx,dy,ex,ey) and abs(dx)>=11 and dy>=36 and abs(ex)<=11 and ey<=dy-2:
        return '底线回做几何'
    if p['kind_is_cross']:
        return '原生传中（高度未分）'
    if None not in (dy,ey) and ey-dy>=8:
        return '向前送球≥8米'
    return '其他已连传球'


def parse_match(events,match,positions=None):
    positions=positions or {}
    official=next(r['teams'] for r in events if r['event']=='native_match_statistics')
    score=next(r['score'] for r in events if r['event']=='natural_match_finished')
    marker=next(r for r in events if r['event']=='micro_complete')
    source=[r for r in events if r['event']=='micro_stat']; assert len(source)==marker['stat_rows']
    records={r['id']:r for r in source}
    roles={(r['side'],r['phase'],p['position']):p['role'] for r in events if r['event']=='native_phase_configuration' for p in r['players']}
    people={(r['side'],r['index']):bytes.fromhex(r['raw']) for r in events if r['event']=='micro_player_final'}
    if not people:raise ValueError(f'{match}: missing canonical player statistics')
    attempts=defaultdict(list);warnings=[]
    for r in records.values():
        if r['kind']!=21 or r['xg_data'] is None:continue
        payload=bytes.fromhex(r['xg_data']);xg=floats(payload,0x28)[0]
        if xg is None or not 0<=xg<=1:raise ValueError(f'{match}: xG field out of bounds')
        x=basic(r,match,positions,roles);raw_cat=payload[0x2c];x.update(xg=xg,shot_type=SHOT_FORM.get(raw_cat,f'原生类型{raw_cat}'),shot_type_id=raw_cat,
            creator_roster_index=payload[0x2d] if payload[0x2d]!=255 else None,
            reclassified=completed(r) is True,terminal=r['result'],target_from_accounting=on_target(r),
            goalkeeper_action={18:'抱住',19:'扑出'}.get(r['result'][1]),pressure_state=None,
            distance_m=math.hypot(x['goal_facing_x'],52.5-x['forward_y']) if x['forward_y'] is not None else None,
            goal_angle_deg=None,open_play=None)
        if x['forward_y'] is not None and x['forward_y']<52.5:
            y=52.5-x['forward_y'];left=math.atan2(-3.66-x['goal_facing_x'],y);right=math.atan2(3.66-x['goal_facing_x'],y)
            x['goal_angle_deg']=math.degrees(right-left)
        attempts[r['side'],r['index']].append(x)
    shots=[]
    for key,raw in people.items():
        shots.extend(choose_shots(attempts.pop(key,[]),(raw[0x94],floats(raw,0x1c)[0]),(match,*key)))
    if any(attempts.values()):raise ValueError(f'{match}: shooting roster source not found')
    shots.sort(key=lambda r:(r['tick'],r['event_sequence']))
    for s,row in enumerate(official):
        sub=[r for r in shots if r['side']==s]
        if len(sub)!=row['shots'] or abs(sum(r['xg'] for r in sub)-row['xg'])>SHOT_TOLERANCE:
            raise ValueError(f'{match}: team shot count/xG not reconciled: {s}, {len(sub)}, {row}')
        if sum(r['target_from_accounting'] is True for r in sub)!=row['shots_on_target']:
            warnings.append(f'side {s}: per-shot target classification unverified')
            for r in sub:r['target_from_accounting']=None
    registry=next((r for r in events if r['event']=='native_final_incident_registry' and r['valid']),None)
    if registry is None:raise ValueError(f'{match}: final incident registry unavailable')
    misses=goal_links(shots,registry['incidents'],score)
    incidents={g['index']:g for g in registry['incidents']}
    for miss in misses:
        g=incidents[miss['goal_id']]
        miss.update(match_id=match,event_id=f"unresolved-goal:{g['index']}",side=g['side'],
                    credited_side=1-g['side'] if g['native_type']==2 else g['side'],tick=g['native_tick'])
    boundaries=possession([r for r in events if r['event']=='micro_boundary']); ticks=[r['tick'] for r in boundaries]
    passes=[]; moves=[]; delayed=[]
    by_creator=defaultdict(list); cross_pairs={(r['side'],r['index'],r['tick']) for r in records.values() if r['kind']==3}
    for r in records.values():
        k=r['kind']
        if k not in ACTION:continue
        x=basic(r,match,positions,roles);x['action']=ACTION[k]
        if k in (3,12,24):
            x.update(kind_is_cross=k==3 or (r['side'],r['index'],r['tick']) in cross_pairs,completed=completed(r) if k in (3,12) else None,
                counts_as_pass=k==12 and not(r['flags']&0x20),length_m=math.hypot(x['target_x']-x['x'],x['target_y']-x['y']) if None not in (x['target_x'],x['target_y'],x['x'],x['y']) else None,
                receiver_roster_index=r['result'][4] if r['result'][1]==17 and r['result'][3]==r['side'] and r['result'][4]!=255 else None,
                receiver_slot=None,breaks_last_line=None,linked_shot_id=None)
            if x['receiver_roster_index'] is not None:
                receiver=records.get(r['result'][0]);x['receiver_slot']=positions.get(receiver['position']) if receiver else None
            passes.append(x)
            if k in (3,12) and x['completed'] is True:by_creator[r['side'],r['index']].append(x)
        elif k in (9,10,14,15,22):
            x.update(terminal=r['result'],trigger=None,following_shot_id=None,following_shot_xg=None)
            moves.append(x)
        elif k in (18,19,28):delayed.append(x)
    final_ids={q['event_id'] for q in shots}
    for r in records.values():
        if r['kind']!=21 or r['id'] in final_ids or completed(r) is not True:continue
        q=basic(r,match,positions,roles)
        q.update(action='射门外观重分类为传球',kind_is_cross=False,completed=True,counts_as_pass=True,
                 receiver_roster_index=None,receiver_slot=None,breaks_last_line=None,linked_shot_id=None)
        passes.append(q)
    pass_checks=[]
    for side in (0,1):
        selected=[row for row in passes if row['side']==side and row['counts_as_pass']]
        pass_checks.append(len(selected)==official[side]['passes'] and sum(q['completed'] is True for q in selected)==official[side]['completed_passes'])
        for q in selected:q['team_pass_accounting_verified']=pass_checks[-1]
    for shot in shots:
        i=bisect.bisect_right(ticks,shot['tick'])-1; ep=boundaries[i] if i>=0 else None
        if shot['shot_type_id'] in (3,4):shot.update(open_play=False,attack_chain=shot['shot_type'])
        elif ep and ep['period']==shot['period'] and ep['owner']==shot['side'] and not ep['dead']:
            if ep['from_live']:
                elapsed=(shot['tick']-ep['takeover'])/4
                shot.update(open_play=True,attack_chain='记账易主后≤12秒' if elapsed<=12 else '持续控球',turnover_age_s=elapsed)
            else:shot.update(attack_chain='重开球权延续',restart_code=ep['restart'])
        else:shot.update(attack_chain='球权来源未判定')
        c=shot['creator_roster_index']; pool=by_creator[shot['side'],c] if c is not None else []
        near=[r for r in pool if r['period']==shot['period'] and 0<=shot['tick']-r['tick']<=32]
        # A reconciled xG creator plus a matching native receiver is the only
        # supported source join. Same-tick duplicates prefer the cross record.
        near=[r for r in near if r['receiver_roster_index']==shot['roster_index']]
        if near:
            best=max(r['tick'] for r in near); eligible=[r for r in near if r['tick']==best]
            ids={(p['x'],p['y'],p['target_x'],p['target_y']) for p in eligible}
            if len(ids)==1:
                p=max(eligible,key=lambda a:a['kind_is_cross']);p['linked_shot_id']=shot['event_id']
                shot.update(supply=supply_type(p,shot),assist_event_id=p['event_id'],supply_zone=p['origin_zone'],creator_slot=p['slot'])
        if 'supply' not in shot:shot.update(supply=None,assist_event_id=None,supply_zone=None,creator_slot=None)
    for r in moves:
        if r['native_kind'] not in (14,15):continue
        if r['native_kind']==14:
            linked=[m for m in moves if m['native_kind'] in (9,10,22) and m['side']==r['side'] and
                abs(m['tick']-r['tick'])<=8 and (m['terminal'][0]==r['event_id'] or r['terminal'][0]==m['event_id'])]
            if len(linked)==1:r['trigger']=linked[0]['action']
        wanted=r['side'] if r['native_kind']==14 else 1-r['side']
        related=[q for q in shots if q['side']==wanted and q['period']==r['period'] and 0<=q['tick']-r['tick']<=48 and
                 q.get('attack_chain')=='记账易主后≤12秒' and abs(q['tick']-4*q['turnover_age_s']-r['tick'])<=4]
        if related:
            s=min(related,key=lambda q:q['tick']);r.update(following_shot_id=s['event_id'],following_shot_xg=s['xg'])
    discipline=[]
    for g in registry['incidents']:
        if g['native_type'] in (1,2,3):continue
        discipline.append(dict(match_id=match,event_id=f"incident:{g['index']}",side=g['side'],native_type=g['native_type'],
            tick=g['native_tick'],minute=g['nominal_minute'],added_minute=g['added_minute'],zone=None,raw=g['raw']))
    for q in events:
        if q['event']=='native_card_event':discipline.append(dict(match_id=match,event_id=f"card:{q['native_packet_kind']}:{q['tick']}:{len(discipline)}",side=(q['player'] or {}).get('side'),
            card=q['card'],tick=q['tick'],minute=q['clock']//240+1,zone=None,raw=None))
    return dict(shots=shots,passes=passes,turnovers=moves,discipline=discipline,pressure_and_saves=delayed,unresolved_goals=misses,warnings=warnings,
                pass_checks=pass_checks,
                statistics=official,score=score,observations=len(source),unique_records=len(records),accepted_shots=len(shots))


def write_match(rows, path, match_id, positions):
    """Publish a verified match's event stream as a versioned gzip JSONL file."""
    if not any(r.get('event')=='micro_schema' and r.get('version')==VERSION for r in rows):
        raise ValueError('缺少完整的逐事件采集版本回执')
    parsed=parse_match(rows,match_id,positions=positions)
    export=path.with_suffix('.events.jsonl.gz')
    summary=dict(schema=VERSION,filename=export.name,match_id=match_id,
                 counts={name:len(parsed[name]) for name in TABLES},
                 verified_pass_totals=parsed['pass_checks'],warnings=parsed['warnings'])
    with tempfile.NamedTemporaryFile(dir=path.parent,prefix=export.name,suffix='.tmp',delete=False) as temp:
        temporary=temp.name
    try:
        with gzip.open(temporary,'wt',encoding='utf8',compresslevel=3,newline='\n') as stream:
            stream.write(json.dumps(dict(type='match',**summary),ensure_ascii=False,allow_nan=False)+'\n')
            for name in TABLES:
                for row in parsed[name]:
                    stream.write(json.dumps(dict(type=name,**row),ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')
        os.replace(temporary,export)
    finally:
        if os.path.exists(temporary):os.unlink(temporary)
    return summary
