"""Run a single club through a dated season with the installed desktop native engine."""
import argparse
from collections import Counter
import copy
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import sys
import time

LEAGUE_THRESHOLDS = {
    '7': [[5, 19, 1], [10, 32, 2], [15, 38, 3]],  # Premier League
    '51': [[n, 38, 1] for n in range(5, 39, 5)],   # La Liga
    '32': [[5, 38, 1], [10, 38, 1], [15, 38, 1], [19, 38, 1], [23, 38, 1], [26, 38, 1], [29, 38, 1]],  # Serie A
    '22': [[n, 34, 1] for n in range(5, 35, 5)],   # Bundesliga
    '16': [[n, 34, 1] for n in range(5, 35, 5)],   # Ligue 1
}

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf8")
    temp.replace(path)


def book(tally, bookings, round_number, rules):
    old = tally
    tally += bookings
    ban = sum(length for threshold, cutoff, length in rules
              if old < threshold <= tally and round_number <= cutoff)
    return tally, ban


def interval_morale(finished, kickoff_gap_hours):
    """Coruna paired kickoffs. Outside observed intervals, carry the native value."""
    if kickoff_gap_hours is None or not 63 <= kickoff_gap_hours <= 337:
        return finished
    retained = 2 ** (-kickoff_gap_hours / 168)
    return round(18 + (finished - 18) * retained)


def coach_change_as_of(changes, club_uid, match_date):
    """A later appointment supersedes only this club's earlier instructions."""
    return next((c for c in reversed(changes)
                 if c["club_uid"]==club_uid and c["date"]<=match_date),{})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("runtime", "game", "project", "output"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--season", type=int, help="Season start year (auto for a unique upcoming full season)")
    parser.add_argument("--club", type=int, help="Managed club UID (auto for a single manager)")
    source=parser.add_mutually_exclusive_group()
    source.add_argument("--save-file",type=Path,help="Import an FM save into the project library")
    source.add_argument("--save-id", help="Select an imported desktop save_library dataset")
    parser.add_argument("--tactic", type=int, default=0)
    parser.add_argument("--seed", type=int, default=271201)
    parser.add_argument("--event-telemetry", action="store_true", help="Export a verified JSONL event stream for each match")
    parser.add_argument("--calendar", type=Path, help="Override fixtures with an exported fixture array")
    parser.add_argument("--morale-mode", choices=["native_finish","interval_estimate","result_delta","fixed"],help="Override the morale policy for this run")
    parser.add_argument("--policy", type=Path, help="Override competition rules and scenario assumptions")
    parser.add_argument("--initial", type=Path, help="UID-keyed state, injury_until, bans and yellows")
    parser.add_argument("--career", help="Local career and reload branch name")
    parser.add_argument("--calibrate", action="store_true", help="Update career measurements from this save")
    parser.add_argument("--recordings", type=Path, help="Optional directory of original PKMs from this career branch")
    parser.add_argument("--evidence", type=Path, help="Optional in-game clearance dates and competition rules")
    args=parser.parse_args()
    if args.calibrate and not (args.career or "").strip():
        parser.error("校准需要填写生涯分支名")
    if args.calibrate and args.event_telemetry:
        parser.error("逐事件导出需要运行整场比赛，不能与生涯校准同时开启")
    if (args.evidence or args.recordings) and not args.calibrate:
        parser.error("核对表和录像目录用于校准模式")
    project=args.project.resolve()
    out=args.output.resolve()
    cfg=dict(league=7, league_length=38, competitions={"7":LEAGUE_THRESHOLDS["7"]},
             morale_mode="native_finish", morale_change={"W":1,"D":0,"L":-3}, injury_days=14, straight_red_games=3, rest_proxy_hours=2, rotation_minutes=75, rotation_rest_hours=72)
    policy=read(args.policy) if args.policy else {}
    if policy:
        cfg.update(policy)
        if "morale_change" in policy and "morale_mode" not in policy:
            cfg["morale_mode"]="result_delta"
    if args.morale_mode is not None:
        cfg["morale_mode"]=args.morale_mode
    if cfg["injury_days"]<1 or cfg["straight_red_games"]<1 or cfg["rest_proxy_hours"]<0:
        raise ValueError("Invalid scenario policy")
    if cfg["morale_mode"] not in ("native_finish","interval_estimate","result_delta","fixed"):
        raise ValueError("Unknown morale policy")
    shifts=cfg["morale_change"]
    if not isinstance(shifts,dict) or set(shifts)!={"W","D","L"} or any(type(v)!=int or abs(v)>19 for v in shifts.values()):
        raise ValueError("morale_change requires integer W, D and L adjustments between -19 and 19")
    rt=args.runtime.resolve()
    os.environ.update(FM27_ENGINE_ROOT=str(rt/"engine"),FM27_GAME_ROOT=str(args.game.resolve()),
                      FM27_DESKTOP_DATA=str(project),FM27_SAVE_PYTHON=str(rt/"python/python.exe"))
    sys.path[:0]=[str(rt/"source"),str(rt/"source/vendor")]
    from season_report import write_report
    import fm27_tactics_server as app
    app.desktop_engine.require_available(app.ENGINE_COMPATIBILITY)
    app.event_telemetry_requested(dict(event_telemetry=args.event_telemetry), True)
    if not any(row.get("event") == "native_season_state_capability" and row.get("supported") is True
               for row in app.ENGINE_COMPATIBILITY.get("diagnostics", [])):
        parser.error("当前游戏或运行时不支持赛季状态回读。请选择支持的 Steam 27.1.1 或 27.2.0 安装和带赛季组件的运行时。")
    from fm27_schedule_roster import select, RotationPolicy
    from fm27_schedule_recovery import predict, signed, models
    lib=app.SAVE_LIBRARY
    if args.save_file:
        sid=lib.start(str(args.save_file.resolve(strict=True)))["id"]
        while lib.active:
            time.sleep(.3)
        status=lib.status(sid)
        if status.get("status")!="complete":
            raise ValueError(status.get("error") or status.get("stage") or "存档读取失败")
    elif args.save_id:
        sid=args.save_id
    elif (project/"status.json").exists():
        sid=read(project/"status.json")["id"]
    else:
        candidates=[p.parent.name for p in lib.root.glob("*/dataset.json")
                    if args.club is None or any(t["club_uid"]==args.club for t in read(p)["managed"])]
        if len(candidates)!=1:
            raise ValueError("Select an imported save using --save-id")
        sid=candidates[0]
    club=args.club
    folder=lib.folder(sid)
    dataset=read(folder/"dataset.json")
    if club is None:
        managed={t["club_uid"] for t in dataset["managed"]}
        if len(managed)!=1:raise ValueError("此档有多支执教球队，请指定球队 UID")
        club=managed.pop()
    if club not in {t["club_uid"] for t in dataset["managed"]}:
        raise ValueError("该球队不在此存档的执教名单中")
    calibration = None
    if args.career:
        import fm27_career_calibration as career
        if args.calibrate:
            from fm27_career_import import collect
            source_record = folder/"selected_source.json"
            source_file = Path(read(source_record)["path"] if source_record.is_file() else dataset["source"])
            snapshot = collect(source_file,dataset,club,app,args.recordings,project)
            snapshot["engine"] = app.ENGINE_DLL_SHA256
            if args.evidence:
                career.supplement(snapshot,read(args.evidence))
            report = career.update(project,args.career.strip(),snapshot)
            career.write_report(out,report)
            print(f"已校准 v{report['version']}，{report['games']} 场，{report['kickoffs']} 场有开球状态",flush=True)
            return
        calibration = career.load(project,args.career.strip(),dataset,club,app.ENGINE_DLL_SHA256)
        learned = calibration["profile"]
        if "injury_days" not in policy:
            cfg["injury_days"] = learned["injury_days"]
        if learned["morale_enabled"] and not args.morale_mode and not {"morale_mode","morale_change"}.intersection(policy):
            cfg["morale_mode"]="career_result"
    if args.season is None:
        upcoming=set()
        for league in dataset["leagues"]:
            if not league.get("complete") or club not in league["club_uids"]:
                continue
            fixtures=[f for f in dataset["fixtures"] if f["competition_id"]==league["competition_id"]
                      and f["season_start_year"]==league["season"] and f["home_team_slot"]==f["away_team_slot"]==0
                      and club in (f["home_club_uid"],f["away_club_uid"])]
            if fixtures and all(not f["played"] and f["date"]>=dataset["date"] for f in fixtures):
                upcoming.add(league["season"])
        if len(upcoming)!=1:raise ValueError("此档没有唯一的完整待赛赛季。整季模拟需要联赛首轮前的存档")
        args.season=upcoming.pop()
    if not any(t["club_uid"]==club for t in dataset["managed"]):
        raise ValueError("选择的存档没有执教这支球队")
    if any(f.get("played") and f.get("competition_id") in (7,51) for f in dataset["fixtures"]
           if f.get("season_start_year")==args.season and f.get("home_team_slot")==f.get("away_team_slot")==0
           and club in (f["home_club_uid"],f["away_club_uid"])) and "league" not in policy:
        raise ValueError("此档已经踢过所选赛季的联赛。请选联赛首轮前的存档")
    if not {"league","competitions"}.intersection(policy):
        leagues=[r for r in dataset["leagues"] if club in r["club_uids"] and r.get("season")==args.season and r.get("complete")]
        if len(leagues)!=1 or leagues[0]["competition_id"] not in (7,51):
            raise ValueError("此赛季没有唯一可识别的英超或西甲联赛，请选择对应存档或提供赛事规则")
        if leagues[0]["competition_id"]==51:
            cfg.update(league=51,competitions={"51":LEAGUE_THRESHOLDS["51"]})
    elif not {"league","competitions"}<=policy.keys():
        raise ValueError("自定义联赛规则需要同时指定 league 和 competitions")
    if calibration and "competitions" not in policy:
        for competition in cfg["competitions"]:
            rule = learned["competitions"].get(f"{args.season}/{competition}")
            if rule:
                cfg["competitions"][competition] = rule["thresholds"]
    src=read(args.calendar) if args.calendar else dataset["fixtures"]
    games=sorted((f for f in src if f["season_start_year"]==args.season
                  and f["home_team_slot"]==f["away_team_slot"]==0
                  and club in (f["away_club_uid"],f["home_club_uid"])
                  and str(f["competition_id"]) in cfg["competitions"]),key=lambda f:(f["date"],f["kick_off_time"]))
    if sum(f["competition_id"]==cfg["league"] for f in games)!=cfg["league_length"]:
        raise ValueError("The input calendar does not contain a full league season")
    if any(f.get("played") for f in dataset["fixtures"] if f.get("season_start_year")==args.season and
           f.get("competition_id")==cfg["league"] and f.get("home_team_slot")==f.get("away_team_slot")==0 and
           club in (f["home_club_uid"],f["away_club_uid"])):
        raise ValueError("这份存档中本队已踢过该季联赛。完整赛季模拟请选首轮前的存档")
    if args.calendar:
        def identity(f):
            return (f["home_club_uid"],f["away_club_uid"],f["date"],f["kick_off_time"])
        saved={identity(f) for f in dataset["fixtures"] if f.get("season_start_year")==args.season and
               f.get("competition_id")==cfg["league"] and f.get("home_team_slot")==f.get("away_team_slot")==0 and
               club in (f["home_club_uid"],f["away_club_uid"])}
        if saved!={identity(f) for f in games if f["competition_id"]==cfg["league"]}:
            raise ValueError("外部联赛赛历与所选存档的主客队或开球时间不同")
    if len({f["date"] for f in games})!=len(games) or games[0]["date"]<dataset["date"]:
        raise ValueError("Expected distinct fixture dates and a pre-season source roster")
    lib.check_binding(folder)
    catalog=lib.opponent_report(folder/f"opponents_{club}.json")
    if catalog is None:
        catalog=lib.inspect_opponents(sid,club)
    if catalog["binding"]["source_sha256"]!=dataset["source_sha256"]:
        raise ValueError("对手目录与所选存档不一致")
    reports=catalog["opponents"]
    opponents={}
    for candidate in reports:
        if candidate["available"]:
            opponents.setdefault(candidate["club_uid"],candidate)
    failures={r["club_uid"]:r.get("error","") for r in catalog.get("failures",[]) if "club_uid" in r}
    rivals={f["away_club_uid"] if f["home_club_uid"]==club else f["home_club_uid"] for f in games}
    lib.ensure_rosters(folder,sorted(rivals))
    changes=cfg.get("opponent_coach_changes",[])
    for change in changes:
        if date.fromisoformat(change["date"]).isoformat()!=change["date"]:
            raise ValueError("换帅日期必须使用 YYYY-MM-DD")
        if change["club_uid"] not in rivals or change["mode"] not in ("vacant","preset","snapshot"):
            raise ValueError("无效的对手换帅配置")
        if change["mode"]=="preset" and type(change.get("preset_index"))!=int:
            raise ValueError("指定新教练方案需要原版预设索引")
    if len({(c["club_uid"],c["date"]) for c in changes})!=len(changes):
        raise ValueError("同队同日换帅记录重复")
    changes=sorted(changes,key=lambda c:c["date"])
    base=lib.load_team(sid,club,args.tactic,None,0,copy.deepcopy(app.DEFAULT))["scenario"]
    home=base["teams"][0]
    roster={r["unique_id"]:r for r in read(folder/f"rosters/{club}.json") if r["team_slot"]==0 and r["unique_id"]}
    preferred=[home["players"][i]["source_uid"] for i in home["lineup"]]
    fields=[p["position"] for p in home["phases"][0]]
    selection=RotationPolicy(cfg["rotation_minutes"],cfg["rotation_rest_hours"])
    model=learned["model"] if calibration else dict(models()[-1],offset={})
    medical_path=folder/"medical"/f"{club}.json"
    source_file=Path(dataset["source"])
    if not medical_path.exists() and source_file.is_file() and app.desktop_engine.sha(source_file)==dataset["source_sha256"]:
        lib.ensure_rosters(folder,{club},medical=True)
    initial={}
    medical_coverage="unknown"
    if medical_path.exists():
        medical=read(medical_path)
        if medical["source_sha256"]!=dataset["source_sha256"] or medical["as_of"]!=dataset["date"]:
            raise ValueError("Medical cache belongs to a different save")
        if not medical.get("unknown"):
            medical_coverage="save"
            for case in medical["cases"]:
                uid=str(case["uid"])
                if int(uid) in roster and case.get("expected_return"):
                    initial.setdefault(uid,{})["injury_until"]=max(initial.get(uid,{}).get("injury_until",""),case["expected_return"])
    if calibration:
        for uid, condition in calibration.pop("starting_condition",{}).items():
            if int(uid) in roster:
                initial.setdefault(uid,{})["condition"]=condition
    if args.initial:
        for uid,override in read(args.initial).items():
            initial.setdefault(uid,{}).update(override)
    if set(map(int,initial))-roster.keys():
        raise ValueError("Unknown initial player UID")
    morale={}
    state={}; unavailable={}; bans={}; yellows={}; red=Counter()
    for u,p in roster.items():
        row=initial.get(str(u),{})
        measured=row.get("morale")
        if measured is None:
            measured=p.get("morale")
        morale[u]=16 if measured is None else measured
        if type(morale[u])!=int or not 1<=morale[u]<=20:
            raise ValueError(f"Invalid initial morale for {u}")
        fallback=p.get("raw_condition")
        state[u]=dict(condition=row.get("condition",10000 if fallback is None else fallback),
                      fatigue_raw=row.get("fatigue_raw",0))
        unavailable[u]=row.get("injury_until")
        bans[u]=Counter(row.get("bans",{}))
        yellows[u]=Counter(row.get("yellows",{}))
        red[u]=row.get("domestic_ban",0)
        if unavailable[u]:
            date.fromisoformat(unavailable[u])
        if any(type(n)!=int or n<0 for n in [red[u],*bans[u].values(),*yellows[u].values()]):
            raise ValueError(f"Invalid initial discipline for {u}")
    rounds=Counter()
    totals=Counter()
    league_yellows = league_minutes = 0
    previous=None
    previous_result=None
    previous_morale={}
    last_minutes={}
    output=[]
    out.mkdir(parents=True,exist_ok=False)
    positions={p["mask"]:p["id"] for p in app.POSITIONS.values()}
    app.own_child_processes()
    for i,f in enumerate(games):
        side=int(f["away_club_uid"]==club)
        rival=f["home_club_uid"] if side else f["away_club_uid"]
        day=f["date"]
        when=datetime.fromisoformat(day+"T"+f["kick_off_time"])
        gap=(when-previous).total_seconds()/3600 if previous else None
        workload={}
        if gap is not None:
            if calibration:
                settings=career.for_gap(learned,gap)
                model=settings["model"]
            for u in state:
                state[u]=predict(model,u,state[u],last_minutes.get(u,0),gap)
                workload[u]=(last_minutes.get(u,0),max(0,gap-cfg["rest_proxy_hours"]))
        comp=str(f["competition_id"])
        rounds[comp]+=1
        eligibility={u:(bans[u][comp]>0 or red[u]>0, bool(unavailable[u] and day<unavailable[u])) for u in roster}
        chosen=select(roster,fields,eligibility,saved_starters=preferred,bench_limit=9,rotation=selection,
                      workload=workload,readiness={u:(v["condition"],-signed(v["fatigue_raw"])) for u,v in state.items()})
        board=lib.select_squad(base,0,chosen["starters"],chosen["bench"])
        change=coach_change_as_of(changes,rival,day)
        candidate=opponents.get(rival)
        mode=change.get("mode","snapshot")
        title=f["home_club_short_name"] if side else f["away_club_short_name"]
        if mode=="snapshot" and candidate:
            opponent=lib.opponent_team(sid,candidate["key"],1,board["teams"][0])
            coach=candidate.get("coach") or {}
            basis=dict(source=candidate.get("source") or candidate["key"],assignment=coach.get("coach_assignment"),
                       name=coach.get("coach_name"),effective=change.get("date") or dataset["date"])
        else:
            import desktop_static_plans
            if mode=="preset":
                import desktop_coach_presets
                opponent=desktop_coach_presets.preset_by_index_team(lib,sid,change["preset_index"],title)
                source_label="指定换帅方案 · 原版预设 "+str(change["preset_index"])
            else:
                opponent=copy.deepcopy(app.DEFAULT["teams"][1])
                source_label=("指定主帅空缺" if mode=="vacant" else failures.get(rival) or "教练资料不可用")+" · 工具默认阵型"
            opponent["name"]=title
            desktop_static_plans.roster(lib,sid,rival,opponent)
            basis=dict(source=source_label,assignment=mode if mode!="snapshot" else "unresolved",
                       name=change.get("coach_name"),effective=change.get("date") or dataset["date"])
        basis["positions"]=[c["position"] for c in opponent["phases"][0]]
        basis["starting_uids"]=[opponent["players"][i]["source_uid"] for i in opponent["lineup"]]
        basis["starting_names"]=[opponent["players"][i]["name"] for i in opponent["lineup"]]
        if len(set(basis["starting_uids"]))!=11 or opponent["roster_source"]["club_uid"]!=rival:
            raise ValueError("对手首发或存档球队身份未通过核对")
        app.match_opposition(board["teams"][0],board["teams"][1],opponent,sid)
        board["teams"][1]=opponent
        if side:
            board["teams"]=[app.transplant_team(opponent,0),app.transplant_team(board["teams"][0],1)]
        nominated=chosen["starters"]+chosen["bench"]
        interval_start={u:morale[u] for u in nominated}
        if cfg["morale_mode"]=="career_result" and gap is not None and settings["morale_enabled"]:
            for u in nominated:
                if u in previous_morale and u in last_minutes:
                    morale[u]=max(1,min(20,previous_morale[u]+settings["shifts"][previous_result]))
        if cfg["morale_mode"]=="interval_estimate":
            for u in nominated:
                if u in last_minutes:
                    morale[u]=interval_morale(morale[u],gap)
        opening_morale={u:morale[u] for u in nominated}
        board["save_player_state"]={}
        for team_side,t in enumerate(board["teams"]):
            for player in t["players"][:t["roster_size"]]:
                uid=player["source_uid"]
                values=app.profiles.CONTROLLED_START.copy()
                if team_side==side:
                    values.update(state[uid],morale=morale[uid])
                board["save_player_state"][str(uid)]=values
        board=app.validate_scenario(board)
        team=board["teams"][side]
        uids={p["native_id"]:p["source_uid"] for p in team["players"][:team["roster_size"]]}
        assert set(uids.values())==set(nominated)
        config=out/f"{i+1:02}.bin"
        config.write_bytes(app.encode_scenario(board))
        seed=args.seed+i
        task=dict(variant="season",seed=seed,key=f"season:{seed}",scenario=board,config=config,episode=None,
                  event_details=True,event_telemetry=args.event_telemetry,position_names=positions,path=out/f"{i+1:02}.jsonl")
        runs=[]
        app.DesktopWarmRunner(app.ROOT,1,retries=0,host=app.native_host()).run([task],runs.append)
        run,=runs
        if not run.get("verified") or not run["result"]["full_match_completed"]:
            raise ValueError(f"Round {i+1} failed: {run.get('error',run.get('failed'))}")
        ev=run["events"]
        if ev["playing_time"] is None or ev["registered_match_injuries"] is None:
            raise ValueError(f"Incomplete native event receipts in round {i+1}")
        last_minutes={uids[p["native_id"]]:p["minutes"] for p in ev["playing_time"]["players"] if p["side"]==side}
        assert last_minutes.keys()==set(nominated)
        # Serve existing sanctions first. A player can be injured while serving a ban.
        for u in roster:
            if red[u]>0:red[u]-=1
            elif bans[u][comp]>0:bans[u][comp]-=1
        injuries=[]
        for event in ev["registered_match_injuries"]:
            if event["side"]==side:
                u=uids[event["native_id"]]
                unavailable[u]=(date.fromisoformat(day)+timedelta(days=cfg["injury_days"])).isoformat()
                injuries.append(dict(uid=u,minute=event["nominal_minute"],projected_return=unavailable[u]))
        cards=[]
        # Native final totals also cover bookings missing from the incident feed.
        native_rows=[json.loads(l) for l in task["path"].read_bytes().splitlines()]
        marker,=[r for r in native_rows if r["event"]=="native_player_match_totals"]
        first_live=next(r for r in native_rows if r["event"]=="native_live_condition")
        actual={uids[n]:v for s,n,v in first_live["players"] if s==side and n in uids}
        if any(actual.get(u)!=state[u]["condition"]*100 for u in nominated):
            raise ValueError(f"Opening condition readback mismatch in round {i+1}")
        for p in marker["players"]:
            if p["side"]!=side:continue
            yc,rc=p["yellow_cards"],p["red_cards"]
            if not (yc or rc):continue
            u=uids[p["native_id"]]
            double=rc and yc>=2
            count=0 if double else yc
            yellows[u][comp],extra=book(yellows[u][comp],count,rounds[comp],cfg["competitions"][comp])
            bans[u][comp]+=extra
            if rc:red[u]+=1 if double else cfg["straight_red_games"]
            cards.append(dict(uid=u,yellow=yc,red=rc,cumulative=yellows[u][comp],new_ban=extra+(1 if double else cfg["straight_red_games"] if rc else 0)))
        if int(comp)==cfg["league"]:
            league_yellows += sum(p["yellow_cards"] for p in marker["players"] if p["side"]==side)
            league_minutes += sum(last_minutes.values())
        gf,ga=[run["result"]["score"][j] for j in (side,1-side)]
        if int(comp)==cfg["league"]:
            totals.update(played=1,points=3 if gf>ga else int(gf==ga),gf=gf,ga=ga)
        result="W" if gf>ga else "L" if gf<ga else "D"
        observed=run["player_states"]["players"]
        for u in nominated:
            player=observed[str(u)]
            if player["applied"]["morale"]!=opening_morale[u] or player["prepared"]["runtime_morale"]!=opening_morale[u]:
                raise ValueError(f"Native morale readback mismatch for {u}")
            if cfg["morale_mode"] in ("native_finish","interval_estimate","career_result"):
                value=player["finished"]["morale"]
                if type(value)!=int or not 1<=value<=20:
                    raise ValueError(f"Invalid final native morale for {u}")
                morale[u]=value
            elif cfg["morale_mode"]=="result_delta":
                morale[u]=max(1,min(20,morale[u]+shifts[result]))
        stats={t["side"]:t["xg"] for t in run["statistics"]["teams"]}
        row=dict(opponent_coach=basis,opening_morale=opening_morale,morale_after_result={u:morale[u] for u in nominated},
                 result=result,xg_for_against=[stats[side],stats[1-side]],date=day,kickoff=f["kick_off_time"],competition=int(comp),round=rounds[comp],away=bool(side),
                 opponent=rival,opponent_name=f["home_club_short_name" if side else "away_club_short_name"],score_for_against=[gf,ga],gap_hours=gap,seed=seed,
                 outside_training_gap=gap is not None and not model["hours"][0]<=gap<=model["hours"][1],
                 starters=chosen["starters"],bench=chosen["bench"],changes=chosen["changes"],
                 suspended=[u for u,(ban,_) in eligibility.items() if ban],injured=[u for u,(_,inj) in eligibility.items() if inj],
                 minutes=last_minutes,opening={u:state[u] for u in nominated},cards=cards,injuries=injuries)
        if cfg["morale_mode"]=="interval_estimate":
            row["before_interval_morale"]=interval_start
        if args.event_telemetry:
            row["event_telemetry"]=run["event_telemetry"]
        output.append(row)
        write(out/"season.json",dict(complete=len(output)==len(games),planned=len(games),club=club,season=args.season,
              tactic=args.tactic,seed=args.seed,save_id=sid,save_date=dataset["date"],snapshot=dataset["source_sha256"],engine=app.ENGINE_DLL_SHA256,
              calibration=calibration,discipline_observed=dict(yellow=league_yellows,minutes=league_minutes),
              policy=cfg,initial=initial,opening_medical_coverage=medical_coverage,model_trained_through=model["through"],players={u:p["name"] for u,p in roster.items()},
              league=totals,fixtures=output))
        previous=when
        previous_result=result
        previous_morale=opening_morale
        print(f"{i+1}/{len(games)} {day} {gf}-{ga}",flush=True)


    write_report(out,read(out/"season.json"))


if __name__=="__main__":
    main()
