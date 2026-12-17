'use strict';
/* Continuous Season Simulation + Five-League Discipline Rules + Dual-Tactic Conditional Switching UI */
(function(){
 let seasonRulesCache=null;
 let activeSeasonJob=null;

 async function loadRules(){
  if(seasonRulesCache)return seasonRulesCache;
  try{const r=await api('/api/season/rules');seasonRulesCache=r.rules||[];return seasonRulesCache;}
  catch{return [{id:'auto',label:'自动匹配当前联赛规则'},{id:'serie_a',label:'意甲规则'},{id:'premier_league',label:'英超规则'},{id:'la_liga',label:'西甲规则'},{id:'bundesliga',label:'德甲规则'},{id:'ligue_1',label:'法甲规则'},{id:'custom',label:'自定义规则'}];}
 }

 async function openSeasonDialog(){
  const career=typeof saveMode!=='undefined'&&saveMode==='save';
  const saveId=typeof saveInfo!=='undefined'?saveInfo?.id:null;
  const clubId=typeof saveClub!=='undefined'?saveClub:null;
  if(!career||!saveId||!clubId||!saveLoaded||saveLoaded.save_id!==saveId||saveLoaded.club_uid!==clubId){
   toast('请先在“存档模式”中读取存档并将目标球队载入战术板，再启动连续赛季推演');
   return;
  }
  const rules=await loadRules();
  let secondaryScenario=null;
  let secondaryName='未选择';

  const dialog=document.createElement('dialog');
  dialog.className='save-dialog season-dialog';
  dialog.innerHTML=`<h2>连续赛季 & 双战术条件切换推演</h2>
   <p class="tiny muted">按真实赛程逐轮推进完整双循环赛季：可选启用五大联赛黄红牌累计停赛、体能消耗与自动轮换、士气延续，以及遇强队/客场自动切换第二战术 B。</p>
   <form id="season-form">
    <div class="season-grid">
     <label>黄红牌停赛规则
      <select name="discipline_rule">${rules.map(r=>`<option value="${esc(r.id)}">${esc(r.label)}</option>`).join('')}</select>
     </label>
     <label data-custom-y hidden>自定义每 N 黄停 1 场 <input type="number" name="custom_yellow_threshold" min="2" max="15" value="5"></label>
     <label>直红停赛场数（留空用联赛默认）<input type="number" name="custom_straight_red" min="1" max="6" placeholder="默认"></label>
     <label>赛程间隔天数 <input type="number" name="match_interval_days" min="3" max="14" value="5"></label>
     <label>自动轮换体能阈值（%）<input type="number" name="rotation_min_condition" min="60" max="95" value="82"></label>
     <label>士气延续模式
      <select name="morale_mode"><option value="result_delta">按胜平负动态延续</option><option value="fixed">固定开赛士气</option></select>
     </label>
     <label>随机种子 <input type="number" name="seed" min="0" max="4294967295" value="271201"></label>
    </div>
    <div class="tactical-lab-toggles" style="margin:8px 0">
     <label><input type="checkbox" name="enable_suspensions" checked>启用每轮累计黄牌与红牌停赛</label>
     <label><input type="checkbox" name="enable_fatigue" checked>启用逐轮体能衰减与恢复</label>
     <label><input type="checkbox" name="enable_rotation" checked>体能低于阈值时自动轮换替补</label>
    </div>
    <details class="lab-constraints-box" open><summary>双战术条件切换规则（可选：常规用主战术 A，特定对手/客场自动切战术 B）</summary>
     <div class="season-grid">
      <label>切换条件
       <select name="switch_mode">
        <option value="off">关闭（全程单战术 A）</option>
        <option value="away_only">所有客场切战术 B</option>
        <option value="top_n">对阵实力前 N 强队切战术 B</option>
        <option value="away_top_n">仅客场对阵实力前 N 强队切战术 B</option>
        <option value="strength_delta">对手平均属性高于本队 +X 时切战术 B</option>
       </select>
      </label>
      <label data-sw-topn hidden>强队数量 N（如前 6）<input type="number" name="switch_top_n" min="1" max="19" value="6"></label>
      <label data-sw-delta hidden>实力差阈值 +X <input type="number" name="switch_delta" step="0.5" value="1.5"></label>
      <label>第二战术 B（.fmf 文件）
       <div style="display:flex;gap:6px;align-items:center">
        <button type="button" class="button small" id="season-load-b">导入战术 B (.fmf)</button>
        <span id="season-b-name" class="tiny muted">未选择</span>
       </div>
       <input type="file" id="season-b-file" accept=".fmf" hidden>
      </label>
     </div>
    </details>
    <div id="season-status-box" style="margin:10px 0"></div>
    <div id="season-report-box"></div>
    <div class="dialog-actions">
     <button type="button" class="button" id="season-close">关闭</button>
     <button type="button" class="button" id="season-cancel" hidden>取消推演</button>
     <button type="submit" class="button primary" id="season-start">开始连续赛季推演</button>
    </div>
   </form>`;

  const form=dialog.querySelector('#season-form');
  const statusBox=dialog.querySelector('#season-status-box');
  const reportBox=dialog.querySelector('#season-report-box');
  const startBtn=dialog.querySelector('#season-start');
  const cancelBtn=dialog.querySelector('#season-cancel');

  const syncVisibility=()=>{
   dialog.querySelector('[data-custom-y]').hidden=form.discipline_rule.value!=='custom';
   const m=form.switch_mode.value;
   dialog.querySelector('[data-sw-topn]').hidden=!(m==='top_n'||m==='away_top_n');
   dialog.querySelector('[data-sw-delta]').hidden=m!=='strength_delta';
  };
  form.discipline_rule.onchange=syncVisibility;
  form.switch_mode.onchange=syncVisibility;
  syncVisibility();

  const bFile=dialog.querySelector('#season-b-file');
  dialog.querySelector('#season-load-b').onclick=()=>bFile.click();
  bFile.onchange=async()=>{
   const f=bFile.files[0];if(!f)return;
   try{
    const buf=await f.arrayBuffer();
    let bin='';const bytes=new Uint8Array(buf);
    for(let i=0;i<bytes.length;i++)bin+=String.fromCharCode(bytes[i]);
    const imp=await api('/api/import-fmf',{side:0,scenario:clone(state),file_base64:btoa(bin)});
    secondaryScenario=imp.scenario;
    secondaryName=imp.report?.tactic_name||f.name;
    dialog.querySelector('#season-b-name').textContent='已加载：'+secondaryName;
   }catch(err){toast('导入战术 B 失败：'+err.message);}
  };

  function renderSeasonSummary(job){
   if(!job.summary)return '';
   const s=job.summary;
   const condHtml=Object.entries(s.avg_kickoff_condition_by_group||{}).map(([g,v])=>`${g}: ${v}%`).join(' · ');
   const spA=s.tactic_split?.A||{},spB=s.tactic_split?.B||{};
   return `<div class="season-kpi-row">
    <div class="season-kpi"><small>赛季总积分</small><strong>${s.points}</strong></div>
    <div class="season-kpi"><small>胜 / 平 / 负</small><strong>${s.wins}/${s.draws}/${s.losses}</strong></div>
    <div class="season-kpi"><small>进 / 失（净）</small><strong>${s.gf}/${s.ga} (${s.gd>0?'+':''}${s.gd})</strong></div>
    <div class="season-kpi"><small>赛季黄 / 红牌</small><strong>${s.yellow_total} / ${s.red_total}</strong></div>
    <div class="season-kpi"><small>停赛缺阵人次</small><strong>${s.bans_served}</strong></div>
    <div class="season-kpi"><small>体能轮换人次</small><strong>${s.rotations_total}</strong></div>
   </div>
   <p class="tiny muted">停赛规则：${esc(job.rule?.label||'')} · 各位置平均开赛体能：${esc(condHtml||'—')}</p>
   ${spB.n>0?`<p class="tiny"><b>双战术分段战绩：</b>战术 A（${spA.n} 场：${spA.w}胜${spA.d}平${spA.l}负，进${spA.gf}失${spA.ga}） · 战术 B（${spB.n} 场：${spB.w}胜${spB.d}平${spB.l}负，进${spB.gf}失${spB.ga}）</p>`:''}
   <details style="margin-top:8px"><summary>展开全部 ${job.rounds.length} 轮赛程明细（比分 / xG / 牌数 / 停赛与轮换）</summary>
    <div class="table-scroll" style="max-height:260px;overflow:auto"><table>
     <thead><tr><th>轮</th><th>对手(实力排)</th><th>主客</th><th>战术</th><th>比分</th><th>xG/xGA</th><th>黄/红</th><th>轮换</th><th>停赛缺阵 / 新增停赛</th></tr></thead>
     <tbody>${job.rounds.map(r=>`<tr><td>${r.round}</td><td translate="no">${esc(r.opponent)} (#${r.opponent_rank})</td><td>${r.venue}</td><td>${r.tactic_used}</td><td><b>${r.score}</b></td><td>${r.xg}/${r.xga}</td><td>${r.yellow}/${r.red}</td><td>${r.rotated_count}</td><td>${esc([...(r.suspended_out||[]).map(x=>'缺:'+x),...(r.new_bans||[]).map(x=>'新:'+x)].join('；')||'—')}</td></tr>`).join('')}</tbody>
    </table></div>
   </details>`;
  }

  let pollTimer=null;
  async function pollSeason(id){
   try{
    const job=await api('/api/season/status/'+encodeURIComponent(id));
    activeSeasonJob=job;
    const running=job.status==='queued'||job.status==='running';
    startBtn.disabled=running;
    cancelBtn.hidden=!running;
    statusBox.innerHTML=`<p><b>${esc(job.stage)}</b>（${job.completed} / ${job.total} 轮）${job.error?`<span style="color:#e74c3c"> · ${esc(job.error)}</span>`:''}</p>`;
    if(job.status==='complete'){
     reportBox.innerHTML=renderSeasonSummary(job);
     return;
    }
    if(job.status==='error'||job.status==='cancelled'){return;}
    if(dialog.open)pollTimer=setTimeout(()=>pollSeason(id),1200);
   }catch(err){statusBox.textContent=err.message;startBtn.disabled=false;cancelBtn.hidden=true;}
  }

  cancelBtn.onclick=async()=>{
   if(!activeSeasonJob?.id)return;
   cancelBtn.disabled=true;
   try{await api('/api/season/cancel',{id:activeSeasonJob.id});}
   catch(err){toast(err.message);}
   finally{cancelBtn.disabled=false;}
  };

  form.onsubmit=async ev=>{
   ev.preventDefault();
   if(form.switch_mode.value!=='off'&&!secondaryScenario){
    statusBox.innerHTML='<p style="color:#e74c3c">请先导入第二战术 B (.fmf)，或将切换条件改为关闭</p>';
    return;
   }
   startBtn.disabled=true;
   reportBox.innerHTML='';
   try{
    const req={
     save_id:saveId,
     club_uid:clubId,
     scenario:clone(state),
     secondary_scenario:form.switch_mode.value!=='off'?secondaryScenario:null,
     switch_rule:{
      mode:form.switch_mode.value,
      top_n:Number(form.switch_top_n.value||6),
      strength_delta:Number(form.switch_delta.value||1.5),
     },
     discipline_rule:form.discipline_rule.value,
     custom_yellow_threshold:form.discipline_rule.value==='custom'?Number(form.custom_yellow_threshold.value||5):null,
     custom_straight_red:form.custom_straight_red.value?Number(form.custom_straight_red.value):null,
     enable_suspensions:form.enable_suspensions.checked,
     enable_fatigue:form.enable_fatigue.checked,
     enable_rotation:form.enable_rotation.checked,
     morale_mode:form.morale_mode.value,
     match_interval_days:Number(form.match_interval_days.value||5),
     rotation_min_condition:Number(form.rotation_min_condition.value||82),
     seed:Number(form.seed.value||271201),
    };
    const started=await api('/api/season/run',req);
    pollSeason(started.id);
   }catch(err){statusBox.textContent='启动失败：'+err.message;startBtn.disabled=false;}
  };

  dialog.querySelector('#season-close').onclick=()=>{clearTimeout(pollTimer);dialog.close();};
  dialog.onclose=()=>{clearTimeout(pollTimer);dialog.remove();};
  document.body.append(dialog);
  dialog.showModal();
  // Auto-restore ongoing or latest completed season job when reopening the dialog
  try{
   const latestRes=await api('/api/season/latest');
   const latest=latestRes?.job||activeSeasonJob;
   if(latest&&latest.id){
    activeSeasonJob=latest;
    if(latest.status==='queued'||latest.status==='running'){
     pollSeason(latest.id);
    }else if(latest.status==='complete'){
     statusBox.innerHTML=`<p><b>${esc(latest.stage)}</b>（${latest.completed} / ${latest.total} 轮）</p>`;
     reportBox.innerHTML=renderSeasonSummary(latest);
    }
   }
  }catch{}
 }

 // Inject header button once DOM is ready
 function ensureSeasonButton(){
  const bar=document.querySelector('.header-actions');
  if(!bar||document.getElementById('open-season-suite'))return;
  const btn=document.createElement('button');
  btn.id='open-season-suite';
  btn.type='button';
  btn.className='button';
  btn.textContent='连续赛季 / 双战术';
  btn.title='按真实赛程模拟整季：含五大联赛黄红牌停赛、体能轮换与强弱队双战术自动切换';
  btn.onclick=openSeasonDialog;
  bar.insertBefore(btn,bar.firstChild);
 }

 const prevBindSeason=bind;
 bind=function(){
  prevBindSeason();
  ensureSeasonButton();
 };
 window.addEventListener('DOMContentLoaded',ensureSeasonButton);
})();
