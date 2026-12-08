"""Write a local, standalone report for a completed single-club season."""
from html import escape
from pathlib import Path


def write_report(root, season):
    games = season["fixtures"]
    names = {str(uid): escape(name) for uid, name in season["players"].items()}

    def players(uids):
        return "、".join(names[str(uid)] for uid in uids) or "—"

    table = []
    for game in games:
        changes = game["changes"]
        gf, ga = game["score_for_against"]
        new_cases = [f"{names[str(x['uid'])]}（预计 {x['projected_return']}）" for x in game["injuries"]]
        new_bans = [f"{names[str(x['uid'])]}（{x['new_ban']} 场）" for x in game["cards"] if x["new_ban"]]
        opp = escape(str(game.get("opponent_name",game["opponent"])))
        details = (f"<b>首发</b> {players(game['starters'])}<br><b>替补</b> {players(game['bench'])}"
                   f"<br><b>停赛</b> {players(game['suspended'])}<br><b>伤缺</b> {players(game['injured'])}"
                   f"<br><b>本场新增停赛</b> {'、'.join(new_bans) or '—'}<br><b>本场新伤</b> {'、'.join(new_cases) or '—'}")
        if "opening_morale" in game:
            start = {str(u):v for u,v in game["opening_morale"].items()}
            after = {str(u):v for u,v in game["morale_after_result"].items()}
            if "before_interval_morale" in game:
                prior={str(u):v for u,v in game["before_interval_morale"].items()}
                details += "<br><b>士气（上次记录 → 本场开球 → 原生终场）</b> " + "、".join(
                    f"{names[u]} {prior[u]} → {v} → {after[u]}" for u,v in start.items())
            else:
                details += "<br><b>士气（开球 → 赛后）</b> " + "、".join(
                    f"{names[u]} {value} → {after[u]}" for u,value in start.items())
        if "opponent_coach" in game:
            coach=game["opponent_coach"]
            details += "<br><b>对手战术来源</b> " + escape(coach["source"])
            if "starting_names" in coach:
                line=[f"{escape(pos)} {escape(n)}" for pos,n in zip(coach["positions"],coach["starting_names"])]
            else:
                line=[escape(pos) for pos in coach["positions"]]
            details += "<br><b>对手首发布阵</b> " + " · ".join(line)
        if game.get("event_telemetry"):
            filename=escape(Path(game["event_telemetry"]["filename"]).name,quote=True)
            details += f'<br><a href="{filename}" download>导出本场逐事件日志（JSONL.GZ）</a>'
        table.append(f"<tr><td>{game['date']}</td><td>{'客' if game['away'] else '主'} · {opp}</td>"
                     f"<td>{gf}–{ga}</td><td>{len(changes)}</td><td><details><summary>名单与事件</summary>{details}</details></td></tr>")
    league = season["league"]
    cfg = season["policy"]
    unavailable_count=sum(len(g["suspended"]) for g in games)
    injury_count=sum(len(g["injuries"]) for g in games)
    rotations=sum(change["reason"]=="rotation" for g in games for change in g["changes"])
    league_games=[g for g in games if g["competition"]==cfg["league"]]
    xg=""
    if all("xg_for_against" in g for g in league_games):
        expected=[sum(g["xg_for_against"][j] for g in league_games) for j in (0,1)]
        xg=f" · xG {expected[0]:.1f}–{expected[1]:.1f}"
    morale_note = ""
    if "morale_change" in cfg:
        shifts=cfg["morale_change"]
        morale_note=(f"<p>上轮赛果影响本队当场名单球员的下次出场士气（1–20）。"
                     f"胜 {shifts['W']:+d}，平 {shifts['D']:+d}，负 {shifts['L']:+d}。"
                     "缺失初值取 16。修正值取自本次生效的参数。</p>")
    if cfg.get("morale_mode")=="native_finish":
        morale_note="<p>本队逐人沿用原版引擎的终场士气，并在下次参赛时回读核对。缺失开季士气取 16/20。未入名单球员沿用上次记录。</p>"
    elif cfg.get("morale_mode")=="career_result":
        morale_note="<p>连续入选的球员在已验证的赛程档位按上次开球士气和胜平负估计本场士气，其余沿用原生终场值。开季士气未知时取 16/20。</p>"
    elif cfg.get("morale_mode")=="interval_estimate":
        morale_note="<p>赛后逐人读取原生终场士气。连续两场入选名单时，按开球间隔估计赛间变化：每 7 天向 18/20 靠近一半。适用范围 63–337 小时，其余沿用。参数取自科伦纳，训练与谈话的单独影响未知。</p>"
    elif cfg.get("morale_mode")=="fixed" or cfg.get("morale_change")=={"W":0,"D":0,"L":0}:
        morale_note="<p>固定士气对照：本队逐人沿用开季值。</p>"
    save_note=(f"<p>存档日期 {escape(season['save_date'])} · 存档编号 {escape(season['save_id'])}</p>"
               if "save_date" in season and "save_id" in season else "")
    calibration_note = ""
    calibration = season.get("calibration")
    if calibration:
        metrics = calibration["metrics"]
        cards = metrics["yellow"]
        health = metrics["injury"]
        live = season["discipline_observed"]
        note = [f"生涯 {escape(calibration['career'])} · 参数 v{calibration['version']}（截至 {calibration['as_of']}）"]
        if cards["per_90"] is not None and cards["competition"]==cfg["league"] and live["minutes"]:
            note.append(f"每 90 球员分钟黄牌：生涯 {cards['per_90']:.3f}，本次模拟 {90*live['yellow']/live['minutes']:.3f}")
        per_1000 = health["per_1000_player_hours"]
        exposure = sum(sum(g["minutes"].values()) for g in games)
        if per_1000 is not None and exposure:
            note.append(f"每千球员小时伤病：生涯可对齐样本 {per_1000:.2f}，本次模拟 {60000*injury_count/exposure:.2f}")
        calibration_note = "<p>"+"。".join(note)+"。</p>"
    content = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>FM27 赛季分析</title>
<style>body{{max-width:1050px;margin:40px auto;padding:0 20px;font:16px/1.65 system-ui;color:#18362f}}
table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:8px;border-bottom:1px solid #cddbd5}}
summary{{cursor:pointer}}p{{max-width:82ch}}</style>
<h1>{season['season']}–{season['season']+1} 赛季分析</h1>
{save_note}<p>联赛 {league['played']} 场 · {league['points']} 分 · 进 {league['gf']} 球 · 失 {league['ga']} 球{xg}</p>
<p>赛程中出现 {injury_count} 次本队新伤、{unavailable_count} 人次停赛和 {rotations} 次负荷轮换。开季医疗资料覆盖：{'已读存档' if season.get('opening_medical_coverage')=='save' else '未知，按初始配置推演'}。</p>
<p>战术槽 {season['tactic']}，种子 {season['seed']}。赛程内赛事 ID 为 {', '.join(cfg['competitions'])}。
本队按球员分钟和开球间隔推算体能、疲劳。缺少实际终场时间时，轮换估算从开球间隔扣除 {cfg['rest_proxy_hours']} 小时。
新伤统一预计 {cfg['injury_days']} 天，直接红牌假设停 {cfg['straight_red_games']} 场。对手使用各场赛前预设。</p>
{morale_note}{calibration_note}<table><thead><tr><th>日期</th><th>对手</th><th>本队比分</th><th>相对预设首发调整</th><th>明细</th></tr></thead>
<tbody>{''.join(table)}</tbody></table></html>"""
    (Path(root)/"season.html").write_text(content, encoding="utf8")
