'use strict';
/* Generic customizable multi-dimensional analytics panel:
 * - User-selectable Team & Player columns + one-click presets (zero hardcoded clubs/players)
 * - Automatic Home/Away & Opponent-Strength-Tier stratification
 * - Multi-season ±SD & significance indicator
 * - 15-minute goal/conceding time-band distribution
 */
(function(){
 const TEAM_COLS=[
  {id:'n',label:'场次',fmt:v=>v,group:'overview'},
  {id:'points_per_38',label:'38轮折算分',fmt:(v,r)=>v==null?'—':(r.points_38_sd!=null?`${v.toFixed(1)} (±${r.points_38_sd.toFixed(1)})`:v.toFixed(1)),group:'overview'},
  {id:'win_rate',label:'胜率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'overview'},
  {id:'draw_rate',label:'平局率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'overview'},
  {id:'loss_rate',label:'负率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'overview'},
  {id:'gf',label:'场均进球',fmt:v=>v==null?'—':v.toFixed(2),group:'attack'},
  {id:'ga',label:'场均失球',fmt:v=>v==null?'—':v.toFixed(2),group:'defense'},
  {id:'gd',label:'场均净胜球',fmt:v=>v==null?'—':(v>0?'+':'')+v.toFixed(2),group:'overview'},
  {id:'xg',label:'场均 xG',fmt:v=>v==null?'—':v.toFixed(2),group:'attack'},
  {id:'xga',label:'场均 xGA',fmt:v=>v==null?'—':v.toFixed(2),group:'defense'},
  {id:'net_xg',label:'净 xG',fmt:v=>v==null?'—':(v>0?'+':'')+v.toFixed(2),group:'overview'},
  {id:'g_minus_xg',label:'终结效率(G-xG)',fmt:v=>v==null?'—':(v>0?'+':'')+v.toFixed(2),group:'attack'},
  {id:'shots',label:'场均射门',fmt:v=>v==null?'—':v.toFixed(1),group:'attack'},
  {id:'sot',label:'场均射正',fmt:v=>v==null?'—':v.toFixed(1),group:'attack'},
  {id:'shot_acc',label:'射正率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'attack'},
  {id:'conversion_rate',label:'射门转化率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'attack'},
  {id:'op_shots',label:'对手射门',fmt:v=>v==null?'—':v.toFixed(1),group:'defense'},
  {id:'op_sot',label:'对手射正',fmt:v=>v==null?'—':v.toFixed(1),group:'defense'},
  {id:'clean_sheet_rate',label:'零封率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'defense'},
  {id:'possession',label:'控球率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'attack'},
  {id:'pass_acc',label:'传球成功率',fmt:v=>v==null?'—':(v*100).toFixed(1)+'%',group:'attack'},
  {id:'yellow_per_match',label:'场均黄牌',fmt:v=>v==null?'未采集':v.toFixed(2),group:'discipline'},
  {id:'red_per_38',label:'38轮红牌',fmt:v=>v==null?'未采集':v.toFixed(2),group:'discipline'},
  {id:'op_yellow_per_match',label:'对手场均黄牌',fmt:v=>v==null?'未采集':v.toFixed(2),group:'discipline'},
 ];

 const PLAYER_COLS=[
  {id:'appearances',label:'出场',fmt:v=>v,group:'overview'},
  {id:'goals',label:'进球',fmt:v=>v,group:'attack'},
  {id:'assists',label:'助攻',fmt:v=>v,group:'attack'},
  {id:'ga',label:'进球+助攻',fmt:v=>v,group:'overview'},
  {id:'goals_per_38',label:'38轮折算进球',fmt:v=>v.toFixed(1),group:'attack'},
  {id:'assists_per_38',label:'38轮折算助攻',fmt:v=>v.toFixed(1),group:'attack'},
  {id:'ga_per_38',label:'38轮折算G+A',fmt:v=>v.toFixed(1),group:'overview'},
  {id:'yellow',label:'黄牌',fmt:v=>v,group:'discipline'},
  {id:'yellow_per_38',label:'38轮折算黄牌',fmt:v=>v.toFixed(1),group:'discipline'},
  {id:'red',label:'红牌',fmt:v=>v,group:'discipline'},
  {id:'red_per_38',label:'38轮折算红牌',fmt:v=>v.toFixed(2),group:'discipline'},
  {id:'avg_end_condition',label:'终场平均体能%',fmt:v=>v==null?'—':v.toFixed(1)+'%',group:'discipline'},
 ];

 const PRESETS={
  overview:{label:'综合总览',team:['n','points_per_38','win_rate','draw_rate','gf','ga','net_xg','yellow_per_match'],player:['appearances','goals','assists','ga_per_38','yellow_per_38']},
  attack:{label:'进攻与终结',team:['n','gf','xg','g_minus_xg','shots','sot','shot_acc','conversion_rate','possession','pass_acc'],player:['appearances','goals','assists','goals_per_38','assists_per_38','ga_per_38']},
  defense:{label:'防守与零封',team:['n','ga','xga','clean_sheet_rate','op_shots','op_sot','draw_rate','loss_rate'],player:['appearances','yellow','yellow_per_38','red_per_38','avg_end_condition']},
  discipline:{label:'纪律与体能',team:['n','points_per_38','yellow_per_match','red_per_38','op_yellow_per_match','ga','draw_rate'],player:['appearances','yellow','yellow_per_38','red','red_per_38','avg_end_condition']},
  all:{label:'全部指标',team:TEAM_COLS.map(c=>c.id),player:PLAYER_COLS.map(c=>c.id)},
 };

 const POS_GROUPS=[
  {id:'ALL',label:'全部位置'},{id:'GK',label:'门将'},{id:'DEF',label:'后卫'},
  {id:'DM',label:'后腰'},{id:'MID',label:'中场'},{id:'AM',label:'前腰'},
  {id:'WING',label:'边锋'},{id:'FWD',label:'前锋'},
 ];

 const STORE_KEY='fm27_enhanced_analytics_prefs_v1';
 let prefs=(()=>{
  try{return JSON.parse(localStorage.getItem(STORE_KEY)||'null')||null;}catch{return null;}
 })()||{preset:'overview',teamCols:PRESETS.overview.team.slice(),playerCols:PRESETS.overview.player.slice(),posGroup:'ALL',playerSort:'ga',playerAsc:false,activeVariant:null};

 function savePrefs(){try{localStorage.setItem(STORE_KEY,JSON.stringify(prefs));}catch{}}

 const cache=new Map();
 const inflight=new Set();

 async function ensureAnalytics(job){
  if(!job||!job.id||job.tactical_screen||job.attribute_screen||job.experiment_type==='setpiece_episode')return null;
  const key=`${job.id}:${job.completed||0}:${job.status}`;
  if(cache.has(key))return cache.get(key);
  if(inflight.has(key))return null;
  inflight.add(key);
  try{
   const data=await api('/api/jobs/'+encodeURIComponent(job.id)+'/analytics');
   cache.set(key,data);
   if(view==='results'&&selectedJob?.id===job.id)render();
   return data;
  }catch{return null;}
  finally{inflight.delete(key);}
 }

 function renderTimeBands(bands){
  if(!bands||!bands.length)return '';
  const maxVal=Math.max(1,...bands.map(b=>Math.max(b.gf_per_38,b.ga_per_38)));
  return `<div class="timeband-grid">${bands.map(b=>{
   const hGf=Math.round((b.gf_per_38/maxVal)*46),hGa=Math.round((b.ga_per_38/maxVal)*46);
   return `<div class="timeband-cell"><div><b>${esc(b.band)}'</b></div>
    <div class="timeband-bars"><div class="tb-bar gf" style="height:${hGf}px" title="进球/38轮: ${b.gf_per_38}"></div>
    <div class="tb-bar ga" style="height:${hGa}px" title="失球/38轮: ${b.ga_per_38}"></div></div>
    <div><span style="color:#27ae60">+${b.gf_per_38}</span> / <span style="color:#e74c3c">-${b.ga_per_38}</span></div>
    <small class="muted">净 ${b.net_per_38>0?'+':''}${b.net_per_38}</small></div>`;
  }).join('')}</div>`;
 }

 function renderStratTable(title,rowsMap,cols){
  const entries=Object.entries(rowsMap).filter(([,v])=>v&&v.n>0);
  if(!entries.length)return '';
  const activeCols=TEAM_COLS.filter(c=>cols.includes(c.id));
  return `<div class="strat-card"><h4>${esc(title)}</h4><div class="table-scroll"><table>
   <thead><tr><th>分层</th>${activeCols.map(c=>`<th>${esc(c.label)}</th>`).join('')}</tr></thead>
   <tbody>${entries.map(([lbl,m])=>`<tr><td><b>${esc(lbl)}</b></td>${activeCols.map(c=>`<td>${esc(String(c.fmt(m[c.id],m)))}</td>`).join('')}</tr>`).join('')}</tbody>
  </table></div></div>`;
 }

 function buildZhNameLookup(job){
  if(typeof window==='undefined'||window.FM27I18n?.language!=='zh-CN')return null;
  const map=new Map();
  if(typeof resultNameCache!=='undefined'&&job?.id){
   const rows=resultNameCache.get(job.id)?.rows;
   if(rows){
    for(const sides of Object.values(rows)){
     if(!sides)continue;
     for(const players of Object.values(sides)){
      if(!players)continue;
      for(const pair of Object.values(players)){
       if(Array.isArray(pair)&&pair[0]&&pair[1]&&!map.has(pair[0]))map.set(pair[0],pair[1]);
      }
     }
    }
   }
  }
  if(typeof displayCache!=='undefined'&&typeof displayKey==='function'){
   const rows=displayCache.get(displayKey())?.rows;
   if(rows){
    for(const r of Object.values(rows)){
     if(r?.raw&&r?.zh&&!map.has(r.raw))map.set(r.raw,r.zh);
    }
   }
  }
  return map;
 }

 function renderEnhancedAnalytics(job){
  if(!job||!job.id||job.tactical_screen||job.attribute_screen||job.experiment_type==='setpiece_episode'||!job.completed)return '';
  if(job.status==='running'||job.status==='queued'){
   return `<section class="card enhanced-panel"><div class="card-head"><h3>多维深度分析（自定义指标 · 强弱队分层 · 15分钟时段）</h3></div><div class="card-body"><p class="muted">等待比赛结束后自动计算多维分层与球员统计…</p></div></section>`;
  }
  if(typeof loadResultNames==='function')loadResultNames(job);
  const key=`${job.id}:${job.completed||0}:${job.status}`;
  const data=cache.get(key);
  if(!data){
   ensureAnalytics(job);
   return `<section class="card enhanced-panel"><div class="card-head"><h3>多维深度分析（自定义指标 · 强弱队分层 · 15分钟时段）</h3></div><div class="card-body"><p class="muted">正在计算多维分层与球员统计…</p></div></section>`;
  }
  const vKeys=Object.keys(data.variants||{});
  if(!vKeys.length)return '';
  const activeV=(prefs.activeVariant&&data.variants[prefs.activeVariant])?prefs.activeVariant:(data.variants.B?'B':vKeys[0]);
  const vData=data.variants[activeV];
  const activeTeamCols=TEAM_COLS.filter(c=>prefs.teamCols.includes(c.id));
  const activePlayerCols=PLAYER_COLS.filter(c=>prefs.playerCols.includes(c.id));

  const sigHtml=data.significance?`<div class="sig-banner ${esc(data.significance.level)}"><b>统计置信度提示：</b>${esc(data.significance.message)}</div>`:'';

  const variantSummaryRows=vKeys.map(k=>{
   const m=data.variants[k].overall;
   return `<tr><td><b>方案 ${esc(k)}</b></td>${activeTeamCols.map(c=>`<td>${esc(String(c.fmt(m[c.id],m)))}</td>`).join('')}</tr>`;
  }).join('');

  const tierMap={
   '强队（实力前1/3）':vData.opponent_tiers?.top,
   '中游（实力中1/3）':vData.opponent_tiers?.mid,
   '下游（实力后1/3）':vData.opponent_tiers?.low,
  };
  const haMap={'主场':vData.home_away?.home,'客场':vData.home_away?.away};

  // Player list filtered by position group & sorted by chosen column
  let plist=(vData.players||[]).slice();
  if(prefs.posGroup!=='ALL')plist=plist.filter(p=>p.position_group===prefs.posGroup);
  plist.sort((a,b)=>{
   const va=a[prefs.playerSort]??-1e9,vb=b[prefs.playerSort]??-1e9;
   return prefs.playerAsc?(va-vb):(vb-va);
  });

  const tierMeta=data.opponent_tiers_meta||{};
  const tierHint=(tierMeta.top?.length)?`<p class="tiny muted">自动实力分层（按对手首发平均属性动态排序，非硬编码）：强队 [${tierMeta.top.map(esc).join('、')}]${tierMeta.mid?.length?` · 中游 [${tierMeta.mid.map(esc).join('、')}]`:''}${tierMeta.low?.length?` · 下游 [${tierMeta.low.map(esc).join('、')}]`:''}</p>`:'';
  const zhNames=buildZhNameLookup(job);
  const showPlayerName=raw=>(zhNames&&zhNames.get(raw))||raw;
  const haTableHtml=renderStratTable(`方案 ${activeV} · 主客场分层`,haMap,prefs.teamCols);
  const tierTableHtml=renderStratTable(`方案 ${activeV} · 对手强弱分层`,tierMap,prefs.teamCols);
  const leagueEntries=Object.keys(vData.by_league||{});
  const leagueTableHtml=leagueEntries.length>=2?renderStratTable(`方案 ${activeV} · 按联赛分层`,vData.by_league,prefs.teamCols):'';
  const stratHtml=job.experiment_type==='save_opponents'
   ?`${leagueTableHtml}${tierTableHtml}${haTableHtml?`<details class="strat-collapse" style="margin-top:10px"><summary>展开主客场扩展指标分层（含黄红牌／零封／转化率）</summary>${haTableHtml}</details>`:''}`
   :`<div class="strat-grid">${haTableHtml}${tierTableHtml}</div>${leagueTableHtml}`;
  const seedAvg=vData.overall?.seed_avg_matches;
  const seedHint=(vData.overall?.seed_count>=2&&seedAvg&&Math.abs(seedAvg-38)>4)?`<p class="tiny muted">说明：当前每个随机种子包含约 ${esc(String(seedAvg))} 场比赛，±SD 为按单种子折算 38 轮后的跨种子波动。</p>`:'';

  return `<section class="card enhanced-panel" id="enhanced-analytics-root">
   <div class="card-head"><h3>多维深度分析（自定义指标 · 强弱队/主客场分层 · 15分钟时段）</h3>
    ${vKeys.length>1?`<div class="segmented">${vKeys.map(k=>`<button type="button" data-ea-variant="${esc(k)}" class="${k===activeV?'active':''}">查看方案 ${esc(k)}</button>`).join('')}</div>`:''}
   </div>
   <div class="card-body">
    ${sigHtml}
    <div class="enhanced-toolbar">
     <span class="tiny muted">预设视角：</span>
     <div class="enhanced-presets">${Object.entries(PRESETS).map(([id,p])=>`<button type="button" class="button small ${prefs.preset===id?'active':''}" data-ea-preset="${id}">${esc(p.label)}</button>`).join('')}</div>
    </div>
    <details class="col-picker"><summary>自定义显示指标列（自由勾选球队与球员关注项）</summary>
     <div><small class="muted">球队指标列：</small><div class="col-picker-grid">${TEAM_COLS.map(c=>`<label><input type="checkbox" data-ea-tcol="${c.id}" ${prefs.teamCols.includes(c.id)?'checked':''}>${esc(c.label)}</label>`).join('')}</div></div>
     <div style="margin-top:8px"><small class="muted">球员指标列：</small><div class="col-picker-grid">${PLAYER_COLS.map(c=>`<label><input type="checkbox" data-ea-pcol="${c.id}" ${prefs.playerCols.includes(c.id)?'checked':''}>${esc(c.label)}</label>`).join('')}</div></div>
    </details>
    <h4>球队总览对比（含多赛季标准差 ±SD）</h4>
    <div class="table-scroll"><table>
     <thead><tr><th>方案</th>${activeTeamCols.map(c=>`<th>${esc(c.label)}</th>`).join('')}</tr></thead>
     <tbody>${variantSummaryRows}</tbody>
    </table></div>
    ${seedHint}
    ${stratHtml}
    ${tierHint}
    <h4 style="margin-top:14px">方案 ${esc(activeV)} · 按 15 分钟时段进失球分布（折算 38 轮：绿=进球 / 红=失球）</h4>
    ${renderTimeBands(vData.overall?.time_bands)}
    <h4 style="margin-top:14px">方案 ${esc(activeV)} · 全队球员数据面板（通用排序与位置筛选）</h4>
    <div class="pos-filter">${POS_GROUPS.map(g=>`<button type="button" class="button small ${prefs.posGroup===g.id?'active':''}" data-ea-pos="${g.id}">${esc(g.label)}</button>`).join('')}</div>
    <div class="table-scroll"><table>
     <thead><tr><th>球员</th><th>位置</th>${activePlayerCols.map(c=>`<th class="sortable" data-ea-psort="${c.id}">${esc(c.label)}${prefs.playerSort===c.id?(prefs.playerAsc?' ↑':' ↓'):''}</th>`).join('')}</tr></thead>
     <tbody>${plist.length?plist.map(p=>`<tr><td translate="no"><b>${esc(showPlayerName(p.name))}</b></td><td>${esc(p.position||'—')}</td>${activePlayerCols.map(c=>`<td>${esc(String(c.fmt(p[c.id])))}</td>`).join('')}</tr>`).join(''):'<tr><td colspan="20" class="muted">当前位置筛选下暂无球员数据（提示：开启完整事件明细可统计全部进球、助攻与红黄牌）</td></tr>'}</tbody>
    </table></div>
   </div>
  </section>`;
 }

 const prevResultsView=resultsView;
 resultsView=function(){
  const base=prevResultsView();
  if(!selectedJob)return base;
  return base+renderEnhancedAnalytics(selectedJob);
 };

 const prevBind=bind;
 bind=function(){
  prevBind();
  const root=document.getElementById('enhanced-analytics-root');
  if(!root)return;
  root.querySelectorAll('[data-ea-preset]').forEach(btn=>btn.onclick=()=>{
   const id=btn.dataset.eaPreset;
   prefs.preset=id;
   prefs.teamCols=PRESETS[id].team.slice();
   prefs.playerCols=PRESETS[id].player.slice();
   savePrefs();render();
  });
  root.querySelectorAll('[data-ea-tcol]').forEach(cb=>cb.onchange=()=>{
   const id=cb.dataset.eaTcol;
   prefs.preset='custom';
   if(cb.checked){if(!prefs.teamCols.includes(id))prefs.teamCols.push(id);}
   else{prefs.teamCols=prefs.teamCols.filter(x=>x!==id);}
   savePrefs();render();
  });
  root.querySelectorAll('[data-ea-pcol]').forEach(cb=>cb.onchange=()=>{
   const id=cb.dataset.eaPcol;
   prefs.preset='custom';
   if(cb.checked){if(!prefs.playerCols.includes(id))prefs.playerCols.push(id);}
   else{prefs.playerCols=prefs.playerCols.filter(x=>x!==id);}
   savePrefs();render();
  });
  root.querySelectorAll('[data-ea-pos]').forEach(btn=>btn.onclick=()=>{
   prefs.posGroup=btn.dataset.eaPos;savePrefs();render();
  });
  root.querySelectorAll('[data-ea-variant]').forEach(btn=>btn.onclick=()=>{
   prefs.activeVariant=btn.dataset.eaVariant;savePrefs();render();
  });
  root.querySelectorAll('[data-ea-psort]').forEach(th=>th.onclick=()=>{
   const col=th.dataset.eaPsort;
   if(prefs.playerSort===col)prefs.playerAsc=!prefs.playerAsc;
   else{prefs.playerSort=col;prefs.playerAsc=false;}
   savePrefs();render();
  });
 };
})();
