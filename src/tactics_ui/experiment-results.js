'use strict';

const historyBaselines=new Map();

function completedMatchResult(job){
 return job?.status==='complete'&&Number.isFinite(job.metrics?.B?.win_rate)&&job.metrics.B.n>0;
}

function winRateComment(job){
 if(!completedMatchResult(job))return '';
 const rate=job.metrics.B.win_rate;
 if(rate<0||rate>1)return '';
 if(rate<.3)return '你就是胡雪飞再世吧';
 if(rate<.4)return '董事会决定再给你三场';
 if(rate<.5)return '球迷群里还在为你吵架';
 if(rate<.6)return '这套战术值得另存一份';
 if(rate<.7)return '董事会连夜上调了你的解约金';
 if(rate<.8)return '全论坛都在等你发战术包';
 if(rate<.9)return '对手开始研究怎么逼平你了';
 if(rate<1)return '瓜迪奥拉发来了好友申请';
 return '全胜！球场门口准备立雕像了';
}

function historyBaseline(job, jobs, choice){
 if(!completedMatchResult(job)||choice===false)return null;
 const candidates=jobs.filter(other=>other.id!==job.id&&completedMatchResult(other)
  &&(other.experiment_type||'match')===(job.experiment_type||'match'));
 if(choice)return candidates.find(other=>other.id===choice)||null;
 if(!job.comparison_context)return null;
 return candidates.filter(other=>other.created<job.created
  &&other.comparison_context?.settings===job.comparison_context.settings)
  .sort((a,b)=>b.created-a.created)[0]||null;
}

function resultDelta(value, base, digits, suffix='', lowerIsBetter=false, comparable=true){
 if(!Number.isFinite(value)||!Number.isFinite(base))return '';
 const delta=Number((value-base).toFixed(digits));
 const tone=!comparable||!delta?'neutral':(delta>0)!==lowerIsBetter?'up':'down';
 return `<small class="metric-delta ${tone}">${delta>0?'+':''}${delta.toFixed(digits)}${suffix}</small>`;
}

function tacticSnapshotLabel(job, group){
 const snapshot=job.tactic_snapshots?.[group];
 const legacy=job.experiment_type==='save_opponents'?null:job.variant_names?.[group];
 const name=snapshot?.name||legacy;
 const label=group==='A'?'对照 A':'本次 B';
 const title=name?`<strong translate="no">${esc(name)}</strong>`:
  `<strong>${snapshot?'手动战术':'旧记录无战术名称'}</strong>`;
 return `<div class="tactic-snapshot"><small>${label}</small>${title}${
  snapshot?.team?`<span translate="no">${esc(snapshot.team)}</span>`:''
 }${snapshot?.opponent?`<span>对手 <span translate="no">${esc(snapshot.opponent.name||snapshot.opponent.team||'')}</span></span>`:''}</div>`;
}

// A/B comparison: one summary, then one row per opponent tactic.
const abT95=[12.706,4.303,3.182,2.776,2.571,2.447,2.365,2.306,2.262,2.228];
function abCritical(freedom){
 const n=Math.floor(freedom),z=1.959964;
 if(n<=10)return abT95[n-1];
 return z+(z**3+z)/(4*n)+(5*z**5+16*z**3+3*z)/(96*n**2)+(3*z**7+19*z**5+17*z**3-15*z)/(384*n**3);
}
const abMean=values=>values.length?values.reduce((sum,value)=>sum+value,0)/values.length:null;
function abRange(delta,error,freedom){
 const width=error?abCritical(freedom)*error:0;
 return [delta-width,delta+width];
}
// Matches from the tested team's side. With two rounds, only the latest one.
function abMatches(job){
 const rounds=job.test_rounds||[],runs=job.runs||[];
 const stage=[...rounds].reverse().find(round=>runs.some(run=>round.seeds.includes(run.seed)));
 const seeds=stage&&new Set(stage.seeds);
 const matches=[],qualities=job.run_conditions?.matchups?.length||1;
 for(const run of runs){
  if(seeds&&!seeds.has(run.seed))continue;
  const game=job.schedule?.[run.variant],group=game?.group??run.variant;
  if(group!=='A'&&group!=='B')continue;
  const side=game?.tested_side??0,entry=run.tactic_pool_entry,stats=run.statistics?.teams;
  matches.push({group,seed:run.seed,venue:game?.venue??'H',quality:game?.matchup,qualities,
   key:String(entry?.index??game?.opponent_key??'current'),
   opponent:entry?.name??game?.opponent??job.tactic_snapshots?.[group]?.opponent?.name??'',share:entry?.probability,
   gf:run.result.score[side],ga:run.result.score[1-side],xg:stats?.[side]?.xg,xga:stats?.[1-side]?.xg,own:stats?.[side],other:stats?.[1-side]});
 }
 return {matches,stage};
}
// Team qualities count equally, however many matches of each are finished. With one quality every weight is 1.
function abQualities(matches){
 const parts=new Map();
 for(const match of matches){
  if(!parts.has(match.quality))parts.set(match.quality,[]);
  parts.get(match.quality).push(match);
 }
 return parts;
}
function abTotal(matches,read){
 const parts=abQualities(matches);
 return matches.reduce((sum,match)=>sum+matches.length/(parts.size*parts.get(match.quality).length)*read(match),0);
}
const abLevel=(matches,read)=>matches.length?abTotal(matches,read)/matches.length:null;
// The error of abLevel. Qualities are fixed, so only the spread within each one counts. They share
// their seeds, so matches with the same seed, opponent and venue are one block: its deviations are
// added up before squaring. With one quality this is the ordinary error of a mean.
function abError(matches,read){
 const parts=abQualities(matches),blocks=new Map();
 if(parts.size<(matches[0]?.qualities??1)||[...parts.values()].some(part=>part.length<2))return null;
 for(const part of parts.values()){
  const mean=abMean(part.map(read));
  for(const match of part){
   const key=JSON.stringify([match.key,match.venue,match.seed]);
   blocks.set(key,(blocks.get(key)??0)+(read(match)-mean)/(parts.size*part.length));
  }
 }
 // The quality with the fewest matches decides how well its spread, and so the whole error, is known.
 const n=Math.min(...[...parts.values()].map(part=>part.length));
 return {variance:n/(n-1)*[...blocks.values()].reduce((sum,value)=>sum+value**2,0),freedom:n-1};
}
const abNet=match=>match.xg-match.xga,abMeasured=match=>Number.isFinite(match.xg)&&Number.isFinite(match.xga);
const abPoints=match=>match.gf>match.ga?3:match.gf===match.ga?1:0;
function abTactic(matches){
 const measured=matches.filter(abMeasured),count=test=>matches.filter(test).length;
 const xgd=abLevel(measured,abNet),error=abError(measured,abNet);
 return {n:matches.length,xg:abLevel(measured,m=>m.xg),xga:abLevel(measured,m=>m.xga),xgd,
  range:error?abRange(xgd,Math.sqrt(error.variance),error.freedom):null,
  gf:abLevel(matches,m=>m.gf),ga:abLevel(matches,m=>m.ga),gd:abLevel(matches,m=>m.gf-m.ga),points:abLevel(matches,abPoints),
  wins:count(m=>m.gf>m.ga),draws:count(m=>m.gf===m.ga),losses:count(m=>m.gf<m.ga)};
}
// B minus A: per pair when both played the same quality, opponent, venue and seed, otherwise between the two averages.
function abDifference(matches){
 const pairs=new Map();
 for(const match of matches){
  const key=JSON.stringify([match.quality,match.key,match.venue,match.seed]);
  if(!pairs.has(key))pairs.set(key,{});
  pairs.get(key)[match.group]=match;
 }
 const complete=[...pairs.values()].filter(pair=>pair.A&&pair.B),paired=complete.length>0;
 const side=group=>paired?complete.map(pair=>pair[group]):matches.filter(match=>match.group===group);
 const a=abTactic(side('A')),b=abTactic(side('B')),result={paired,n:paired?complete.length:null,range:null,xgd:null};
 for(const key of ['gd','points','wins','draws','losses'])result[key]=a.n&&b.n?b[key]-a[key]:null;
 if(paired){
  const deltas=complete.filter(pair=>abMeasured(pair.A)&&abMeasured(pair.B)).map(pair=>({...pair.B,delta:abNet(pair.B)-abNet(pair.A)}));
  const error=abError(deltas,pair=>pair.delta);
  result.xgd=abLevel(deltas,pair=>pair.delta);
  if(error)result.range=abRange(result.xgd,Math.sqrt(error.variance),error.freedom);
  return result;
 }
 if(a.xgd!=null&&b.xgd!=null)result.xgd=b.xgd-a.xgd;
 const [x,y]=['A','B'].map(group=>abError(side(group).filter(abMeasured),abNet));
 if(x&&y){
  const p=x.variance,q=y.variance;
  result.range=abRange(result.xgd,Math.sqrt(p+q),p+q?(p+q)**2/(p*p/x.freedom+q*q/y.freedom):1);
 }
 return result;
}
function abRow(matches){
 return {a:abTactic(matches.filter(m=>m.group==='A')),b:abTactic(matches.filter(m=>m.group==='B')),d:abDifference(matches)};
}
function abOpponents(matches){
 const groups=new Map();
 for(const match of matches){
  if(!groups.has(match.key))groups.set(match.key,[]);
  groups.get(match.key).push(match);
 }
 return [...groups].map(([key,part])=>({key,name:part[0].opponent,share:part[0].share,part,...abRow(part)}));
}
// One row per team quality, when more than one was played.
function abQualityRows(job,matches){
 return (job.run_conditions?.matchups||[]).map(quality=>{
  const part=matches.filter(match=>match.quality===quality.id).map(match=>({...match,qualities:1}));
  return {key:'quality-'+quality.id,quality,part,...abRow(part)};
 });
}
const abQualityName=({quality})=>`${labMatchupNames[quality.id]} <small>CA ${quality.tested_ca} 对 ${quality.opponent_ca}</small>`;
// Kept outside the page so they survive refreshes during a run.
let abSort=null;
const abOpen=new Set();
const abNumber=value=>value==null?'—':fmt(Math.abs(value)<.005?0:value);
const abSigned=value=>value==null?'—':(value>=.005?'+':'')+abNumber(value);
const abWhole=value=>value==null?'—':(value>0?'+':'')+value;
const abBounds=range=>range?`${abSigned(range[0])} ～ ${abSigned(range[1])}`:'—';
const abTone=range=>!range?'':range[0]>0?'up':range[1]<0?'down':'';
function abVerdict({range}){
 if(!range)return '比赛太少，还不能给出 95% 区间';
 if(range[0]>0)return 'B 更好：95% 区间全部高于 0';
 if(range[1]<0)return 'B 更差：95% 区间全部低于 0';
 return '没有明确差别：95% 区间包含 0';
}
function abSorted(rows){
 if(!abSort)return rows;
 const [part,field]=abSort.key.split('.'),value=row=>field?row[part][field]:row.name;
 return [...rows].sort((x,y)=>{
  const a=value(x),b=value(y);
  if(a==null||b==null)return (a==null)-(b==null);
  return abSort.direction*(field?a-b:a.localeCompare(b,FM27I18n.language));
 });
}
const abColumns=[['n','场数'],['xg','xG'],['xga','对手 xG'],['xgd','净 xG'],['gf','进球'],['ga','失球'],['points','积分']];
function abBreakdown(matches,rows,title,name,sortable){
 const help='每场 B 减 A。';
 const venues=new Set(matches.map(match=>match.venue)).size>1;
 const header=(key,label,first='')=>sortable?sortHeader(key,label,first,abSort,'ab-sort'):`<th ${first}>${label}</th>`;
 const cells=row=>`<td class="ab-first ab-delta ${abTone(row.d.range)}">${abSigned(row.d.xgd)}</td><td>${abBounds(row.d.range)}</td>`
  +['a','b'].map(group=>abColumns.map(([key],index)=>`<td${index?'':' class="ab-first"'}>${key==='n'?row[group].n:key==='xgd'?abSigned(row[group][key]):abNumber(row[group][key])}</td>`).join('')).join('');
 const line=(row,label)=>{
  const open=abOpen.has(row.key);
  return `<tr><th scope="row">${venues?`<button type="button" class="ab-toggle" data-ab-open="${esc(row.key)}" aria-expanded="${open}"><i aria-hidden="true">${open?'▾':'▸'}</i>${label}</button>`:label}</th>${cells(row)}</tr>`
   +(venues&&open?[['H','主'],['A','客']].map(([venue,name])=>`<tr class="ab-venue"><th scope="row">${name}</th>${cells(abRow(row.part.filter(match=>match.venue===venue)))}</tr>`).join(''):'');
 };
 const total={key:sortable?'total':'quality-total',part:matches,...abRow(matches)};
 return `<div class="table-scroll"><table class="ab-table"><thead><tr><th rowspan="2" ${sortable&&abSort?.key==='name'?`aria-sort="${abSort.direction>0?'ascending':'descending'}"`:''}>${header('name',title).replace(/^<th[^>]*>|<\/th>$/g,'')}</th><th colspan="2" class="ab-first" title="${help}">B − A</th><th colspan="7" class="ab-first">对照 A</th><th colspan="7" class="ab-first">本次 B</th></tr>
  <tr>${header('d.xgd','净 xG',`class="ab-first" title="${help}"`)}<th title="${help}">95% 区间</th>${['a','b'].map(group=>abColumns.map(([key,label],index)=>header(`${group}.${key}`,label,index?'':'class="ab-first"')).join('')).join('')}</tr></thead>
  <tbody>${(sortable?abSorted(rows):rows).map(row=>line(row,name(row))).join('')}</tbody>${rows.length>1||venues?`<tfoot>${line(total,'合计')}</tfoot>`:''}</table></div>`;
}
function abOpponentTable(matches){
 const name=row=>`<span translate="no">${esc(row.name||FM27I18n.translate('当前对手'))}</span>${row.share==null?'':` <small>${pct(row.share)}</small>`}`;
 return abBreakdown(matches,abOpponents(matches),'对手战术',name,true);
}
// The same for a run of one tactic: its result against each quality.
function qualityReport(job){
 const {matches}=abMatches(job),rows=abQualityRows(job,matches);
 if(!rows.length||!matches.length)return '';
 const line=(t,label)=>`<tr><th scope="row">${label}</th><td>${t.n}</td><td>${abSigned(t.xgd)}</td><td>${abBounds(t.range)}</td><td>${abSigned(t.gd)}</td><td>${abNumber(t.points)}</td><td>${t.wins} / ${t.draws} / ${t.losses}</td></tr>`;
 return `<section class="card ab-report"><div class="card-head"><h3>各球队实力的结果</h3></div><div class="table-scroll"><table class="ab-table"><thead><tr><th>球队实力</th><th>场数</th><th>场均净 xG</th><th>95% 区间</th><th>场均净胜球</th><th>场均积分</th><th>胜 / 平 / 负</th></tr></thead>
  <tbody>${rows.map(row=>line(row.b,abQualityName(row))).join('')}</tbody><tfoot>${line(abTactic(matches),'合计')}</tfoot></table></div></section>`;
}
function abReport(job){
 const {matches,stage}=abMatches(job);
 if(!matches.length)return '';
 const total=abRow(matches),d=total.d,qualities=abQualityRows(job,matches);
 const tables=qualities.length?abBreakdown(matches,qualities,'球队实力',abQualityName,false):'';
 const name=group=>job.tactic_snapshots?.[group]?.name;
 const row=(group,label)=>{const t=total[group];return `<tr><th scope="row">${label}${name(group.toUpperCase())?` <span translate="no">${esc(name(group.toUpperCase()))}</span>`:''}</th><td>${t.n}</td><td>${abSigned(t.xgd)}</td><td>${abBounds(t.range)}</td><td>${abSigned(t.gd)}</td><td>${abNumber(t.points)}</td><td>${t.wins} / ${t.draws} / ${t.losses}</td></tr>`;};
 return `<section class="card ab-report"><div class="card-head"><h3>A/B 对比</h3>${stage?`<span class="tag">${esc(stage.name)}</span>`:''}<strong class="ab-verdict ${abTone(d.range)}" role="status">${abVerdict(d)}</strong></div>
  <div class="table-scroll"><table class="ab-table ab-summary"><thead><tr><th>战术</th><th>场数</th><th>场均净 xG</th><th>95% 区间</th><th>场均净胜球</th><th>场均积分</th><th>胜 / 平 / 负</th></tr></thead><tbody>
  ${row('a','对照 A')}${row('b','本次 B')}<tr class="ab-difference"><th scope="row">B − A</th><td>${d.n==null?'—':`${d.n} 对`}</td><td class="ab-delta ${abTone(d.range)}">${abSigned(d.xgd)}</td><td>${abBounds(d.range)}</td><td>${abSigned(d.gd)}</td><td>${abSigned(d.points)}</td><td>${abWhole(d.wins)} / ${abWhole(d.draws)} / ${abWhole(d.losses)}</td></tr></tbody></table></div>
  ${tables}${tables&&!job.tactic_pool?.enabled?'':abOpponentTable(matches)}</section>`;
}
// Every row comes from what the engine reports for a team in every mode: score, xG, shots,
// shots on target, passes, completed passes and possession. Ratios are ratios of totals.
const statMean=read=>matches=>{const total=abTotal(matches,read);return Number.isFinite(total)?total/matches.length:null;};
const statRatio=(read,base)=>matches=>{const total=abTotal(matches,base);return total?abTotal(matches,read)/total:null;};
const statRows=[
 ['进攻数据'],
 ['进球',statMean(m=>m.gf)],
 ['xG',statMean(m=>m.own.xg)],
 ['射门次数',statMean(m=>m.own.shots)],
 ['射正',statMean(m=>m.own.shots_on_target)],
 ['射正率',statRatio(m=>m.own.shots_on_target,m=>m.own.shots),'percent'],
 ['每次射门 xG',statRatio(m=>m.own.xg,m=>m.own.shots),'small'],
 ['防守数据'],
 ['失球',statMean(m=>m.ga)],
 ['对手 xG',statMean(m=>m.other.xg)],
 ['被射门次数',statMean(m=>m.other.shots)],
 ['被射正次数',statMean(m=>m.other.shots_on_target)],
 ['被射正率',statRatio(m=>m.other.shots_on_target,m=>m.other.shots),'percent'],
 ['每次被射门 xG',statRatio(m=>m.other.xg,m=>m.other.shots),'small'],
 ['零封率',statMean(m=>+(m.ga===0)),'percent'],
 ['对手传球次数',statMean(m=>m.other.passes)],
 ['对手传球成功率',statRatio(m=>m.other.completed_passes,m=>m.other.passes),'percent'],
 ['控球与传球'],
 ['控球率',statMean(m=>m.own.possession),'percent'],
 ['传球次数',statMean(m=>m.own.passes)],
 ['成功传球',statMean(m=>m.own.completed_passes)],
 ['传球成功率',statRatio(m=>m.own.completed_passes,m=>m.own.passes),'percent'],
];
function statText(value,kind,signed=false){
 if(value==null)return '—';
 const text=kind==='percent'?pct(value):kind==='small'?value.toFixed(3):fmt(value);
 if(!signed)return text;
 // A difference between two percentages is in percentage points.
 const change=text.replace('%',' pp');
 return Number.parseFloat(text)===0?change.replace('-',''):(value>0?'+':'')+change;
}
function matchStatistics(job){
 const matches=abMatches(job).matches.filter(match=>match.own&&match.other),compare=isComparison(job);
 if(!matches.length)return '<p class="tiny muted ab-note">没有球队统计</p>';
 // A comparison shows no opponent columns: the defence rows already hold their figures.
 const sections=[['合计',matches],...(job.run_conditions?.matchups||[]).map(({id})=>[labMatchupNames[id],matches.filter(match=>match.quality===id)])];
 const columns=sections.map(([,part])=>(compare?[['A',0,'对照 A'],['B',0,'本次 B']]:[['B',0,'己方'],['B',1,'对手']])
  .map(([group,opponent,label])=>({label,matches:part.filter(match=>match.group===group)
   .map(match=>opponent?{...match,gf:match.ga,ga:match.gf,own:match.other,other:match.own}:match)})));
 const split=sections.length>1,width=2+compare,first=index=>split&&!index?' class="ab-first"':'';
 const value=(column,read)=>column.matches.length?read(column.matches):null;
 const row=([label,read,kind])=>{
  if(!read)return `<tr class="stat-group"><th scope="rowgroup" colspan="${sections.length*width+1}">${label}</th></tr>`;
  return `<tr><th scope="row">${label}</th>${columns.map(pair=>{
   const values=pair.map(column=>value(column,read)),delta=compare&&values[0]!=null&&values[1]!=null?values[1]-values[0]:null;
   return `${values.map((item,index)=>`<td${first(index)}>${statText(item,kind)}</td>`).join('')}${compare?`<td class="ab-first">${statText(delta,kind,true)}</td>`:''}`;
  }).join('')}</tr>`;
 };
 const labels=columns.map(pair=>pair.map((column,index)=>`<th${first(index)}>${column.label}</th>`).join('')+(compare?'<th class="ab-first">B − A</th>':'')).join('');
 const head=split?`<th rowspan="2">场均</th>${sections.map(([label])=>`<th colspan="${width}" class="ab-first">${label}</th>`).join('')}</tr><tr>${labels}`:`<th>场均</th>${labels}`;
 return `<div class="table-scroll"><table class="ab-table"><thead><tr>${head}</tr></thead><tbody>${statRows.map(row).join('')}</tbody></table></div>`;
}
const detailsShown=new Map();
function abDetails(key,label,body,open=false){
 return `<details class="card ab-more" data-ab-details="${key}" ${detailsShown.get(key)??open?'open':''}><summary>${label}</summary>${body}</details>`;
}

function experimentOverview(job){
 if(job.attribute_screen||job.tactical_screen)return '';
 const compare=isComparison(job),a=job.tactic_snapshots?.A,b=job.tactic_snapshots?.B;
 const sameName=compare&&a?.strategy&&b?.strategy&&a.name===b.name;
 const snapshotNote=sameName?`<p class="tiny muted tactic-snapshot-note">${a.strategy===b.strategy?
  'A、B 的战术设置相同':'A、B 同名，战术设置有改动'}</p>`:'';
 const snapshots=`<div class="tactic-snapshots">${compare?tacticSnapshotLabel(job,'A'):''}
  ${tacticSnapshotLabel(job,'B')}</div>${snapshotNote}`;
 if(job.experiment_type==='setpiece_episode'||!job.metrics?.B)return snapshots;
 const choice=historyBaselines.get(job.id);
 const baseline=historyBaseline(job,history,choice);
 const current=job.metrics.B, previous=baseline?.metrics.B;
 const settings=job.comparison_context?.settings;
 const comparable=!!settings&&baseline?.comparison_context?.settings===settings;
 const sameSample=comparable&&baseline.comparison_context.sample===job.comparison_context.sample;
 const difference=(value,base,digits,suffix='',lowerIsBetter=false)=>previous?
  resultDelta(value,base,digits,suffix,lowerIsBetter,comparable):'';
 const side=job.schedule?'己方胜率':'主队胜率';
 const comment=winRateComment(job);
 const scope=careerResultScope(job);
 const mode=baseline?(sameSample?'相同种子及对手安排':comparable?'不同种子或对手安排':
  '比赛设置不同或旧记录缺少校验信息'):'';
 const details=baseline?`<span>历史对照 <b translate="no">${esc(FM27I18n.label(baseline.name)||baseline.id)}</b>
  · 本次 ${current.n} 场／历史 ${previous.n} 场 · ${mode}</span>`:'';
 const controls=completedMatchResult(job)?`<div class="history-compare">${details}
  <button type="button" class="button small" id="choose-history-baseline">选择历史对照</button></div>`:'';
 const overview=`${scope?`<h3 class="result-round-scope">主统计 · ${scope}</h3>`:''}
  <div class="metric-grid">
   <div class="card metric"><small>${side}</small><strong>${pct(current.win_rate)}${difference(current.win_rate*100,previous?.win_rate*100,1,' 个百分点')}</strong>
    <div class="sub">95% 区间 ${pct(current.win_interval[0])} — ${pct(current.win_interval[1])}</div>
    ${comment?`<div class="win-rate-comment">${comment}</div>`:''}</div>
   <div class="card metric"><small>胜 / 平 / 负</small><strong>${current.wins} <span class="muted">/ ${current.draws} / ${current.losses}</span></strong>
    <div class="sub">${current.n} 场有效完整比赛</div></div>
   <div class="card metric"><small>场均进球 / 失球</small><strong>${fmt(current.goals_for)}${difference(current.goals_for,previous?.goals_for,2)}
    <span class="muted">/ ${fmt(current.goals_against)}</span>${difference(current.goals_against,previous?.goals_against,2,'',true)}</strong></div>
   <div class="card metric"><small>场均积分</small><strong>${fmt(current.points)}${difference(current.points,previous?.points,2)}</strong>
    <div class="sub">胜 3 分 · 平 1 分</div></div>
  </div>${snapshots}${controls}`;
 if(!compare)return overview+qualityReport(job)+(job.runs?.length?abDetails('statistics','更多统计',matchStatistics(job),true):'');
 const more=job.runs?.length?abDetails('more','更多统计',matchStatistics(job)+(job.tactic_pool?.enabled?poolCard(job.tactic_pool):'')
  +(job.experiment_type==='save_opponents'?careerVenueSummary(job)+careerOpponentTable(job):'')):'';
 return abReport(job)+more+abDetails('history','B 的胜率与历史对照',overview);
}

function openExperimentPicker(baseline){
 const id=selectedJob.id;
 const jobs=baseline?history.filter(job=>historyBaseline(selectedJob,[job],job.id)):history;
 const choice=historyBaselines.get(id);
 const dialog=document.createElement('dialog');
 dialog.className='experiment-picker';
 dialog.innerHTML=`<h2>${baseline?'选择历史对照':'历史实验'}</h2>
  <input type="search" aria-label="查找实验" placeholder="按名称搜索" data-filter>
  ${baseline?`<div class="experiment-picker-options">
   <button type="button" class="button small ${choice===undefined?'active':''}" data-baseline="auto">自动选最近的同设置实验</button>
   <button type="button" class="button small ${choice===false?'active':''}" data-baseline="off">关闭历史对照</button></div>`:''}
  <div class="experiment-picker-list">${jobs.map(job=>`<button type="button" class="button ${job.id===(baseline?choice:id)?'active':''}" data-experiment="${esc(job.id)}">
   <span translate="no">${esc(FM27I18n.label(job.name)||job.id)}</span><small>${job.completed} / ${job.total} · ${[new Date(job.created*1000).toLocaleString(window.FM27I18n.language),...runConditionsText(job).map(part=>esc(FM27I18n.translate(part)))].join(' · ')}</small></button>`).join('')||'<p>没有可选择的实验</p>'}</div>
  <div class="dialog-actions"><button type="button" class="button" data-close>关闭</button></div>`;
 const entries=[...dialog.querySelectorAll('[data-experiment]')];
 dialog.querySelector('[data-filter]').oninput=event=>{
  const text=event.target.value.trim().toLocaleLowerCase();
  entries.forEach(button=>button.hidden=!button.textContent.toLocaleLowerCase().includes(text));
 };
 const applyChoice=value=>{
  if(value===undefined)historyBaselines.delete(id);else historyBaselines.set(id,value);
  dialog.close();
  render();
 };
 for(const button of dialog.querySelectorAll('[data-baseline]')){
  button.onclick=()=>applyChoice(button.dataset.baseline==='auto'?undefined:false);
 }
 for(const button of entries)button.onclick=async()=>{
  if(baseline)return applyChoice(button.dataset.experiment);
  dialog.close();
  window.scrollTo(0,0);
  await openJob(button.dataset.experiment);
 };
 dialog.querySelector('[data-close]').onclick=()=>dialog.close();
 dialog.onclose=()=>dialog.remove();
 document.body.append(dialog);
 dialog.showModal();
}

const historyPickerBind=bind;
bind=function(){
 historyPickerBind();
 const button=$('#open-experiment-history');
 if(button)button.onclick=()=>openExperimentPicker(false);
 const baseline=$('#choose-history-baseline');
 if(baseline)baseline.onclick=()=>openExperimentPicker(true);
};

document.addEventListener('click',event=>{
 const sort=event.target.closest?.('[data-ab-sort]'),toggle=event.target.closest?.('[data-ab-open]');
 if(!sort&&!toggle)return;
 const section=event.target.closest('.ab-report'),scroll=()=>$$('.ab-report .table-scroll'),left=scroll().map(box=>box.scrollLeft);
 let focus;
 if(sort){
  const key=sort.dataset.abSort,first=key==='name'?1:-1;
  abSort=abSort?.key!==key?{key,direction:first}:abSort.direction===first?{key,direction:-first}:null;
  focus=`[data-ab-sort="${key}"]`;
 }else{
  const key=toggle.dataset.abOpen;
  abOpen.has(key)?abOpen.delete(key):abOpen.add(key);
  focus=`[data-ab-open="${key}"]`;
 }
 section.outerHTML=abReport(selectedJob);
 scroll().forEach((box,index)=>box.scrollLeft=left[index]);
 $(focus).focus({preventScroll:true});
});
document.addEventListener('toggle',event=>{
 const key=event.target.dataset?.abDetails;
 if(key)detailsShown.set(key,event.target.open);
},true);

// Bottom bar. Its last row is the run itself: state, Pause, Cancel, Run. The settings above are
// grouped by what they decide. Seeds and workers apply to every kind of run and stay in view.
// The rest is read only by runs started from this bar (some also by set-piece
// tests or attribute research) and can be folded away. Runs last, after every
// script has added its controls.
{
 const inputs=$('.run-inputs'),toggle=document.createElement('button');
 const label=id=>$('#'+id).closest('label'),make=(tag,name)=>{const element=document.createElement(tag);element.className=name;return element;};
 const shared=['seed-mode','seed','worker-mode','workers','worker-budget'].map(label);
 const closing=[$('#pause'),$('#cancel'),$('#run-match-count'),$('#run')];
 const groups=[
  ['实验',[label('experiment-name'),label('count'),label('seed-mode'),label('seed'),label('compare')]],
  ['比赛条件',[label('random-mode'),$('#random-manage'),conditionInputs,runSettings]],
  ['速度与记录',[label('worker-mode'),label('workers'),label('worker-budget'),label('quick-score-mode'),label('event-telemetry')]],
 ];
 const rows=make('div','run-groups'),actions=make('div','run-actions');
 groups.forEach(([name,controls],index)=>{
  const row=make('div','run-group'),title=make('span','run-group-name'),body=make('div','run-group-body');
  title.id='run-group-'+index;title.textContent=name;row.setAttribute('role','group');row.setAttribute('aria-labelledby',title.id);
  controls.filter(control=>!shared.includes(control)).forEach(control=>control.classList.add('run-option'));
  body.append(...controls);row.append(title,body);rows.append(row);
 });
 toggle.type='button';toggle.id='run-options-toggle';toggle.className='button';
 toggle.innerHTML='<span>比赛运行选项</span><i aria-hidden="true"></i>';
 actions.append(toggle,...closing);inputs.append(rows,actions);
 const show=open=>{
  inputs.classList.toggle('run-options-folded',!open);
  toggle.setAttribute('aria-expanded',String(open));
 };
 toggle.onclick=()=>{
  const open=toggle.getAttribute('aria-expanded')!=='true';
  localStorage.setItem('fm27-run-options',open?'open':'folded');
  show(open);
 };
 show(localStorage.getItem('fm27-run-options')!=='folded');
}
