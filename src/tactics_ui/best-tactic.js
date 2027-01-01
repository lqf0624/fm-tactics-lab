'use strict';
// Find best tactic: its own tab in the lab dialog, and its results.
tacticalLabNames.best='寻找最佳战术';
const bestKinds=[['role','角色'],['position','位置'],['player','个人指令'],['team','球队指令与心态']];
// Changes other than roles are offered only under the Experimental tick.
const bestWide=bestKinds.slice(1);
const bestPhases=['有球','无球'];
const bestDepths=[2500,5000,10000];
const bestCount=value=>Number(value).toLocaleString('en-US');
const bestSigned=value=>(value>0?'+':'')+value.toFixed(2);

function openBestTactic(){
 const dialog=document.createElement('dialog');
 dialog.className='save-dialog tactical-lab-dialog best-tactic-dialog';
 dialog.setAttribute('aria-labelledby','best-tactic-title');
 const career=saveMode==='save',saveId=saveInfo?.id,clubId=saveClub;
 if(career&&(!saveLoaded||saveLoaded.save_id!==saveId||saveLoaded.club_uid!==clubId)){
  toast('请先将所选球队载入战术板');return;
 }
 let snapshot=clone(state);const sides=editableTeamSides();
 let selected=career?saveOpponents.filter(row=>saveChosen.has(row.key)&&row.available):[];
 dialog.innerHTML=`<h2 id="best-tactic-title">实验室</h2>${labTabs('best')}
 <p class="tiny muted">搜索所选改动的各种组合，再用新的比赛验证其中最好的战术是否胜过原战术。</p>
 <form><div class="attribute-options">
 <label>分析球队 ${select(sides.map(id=>({id,label:snapshot.teams[id].name})),sides.includes(side)?side:sides[0],'data-best-side')}</label>
 <label>阶段 ${select([{id:'both',label:'有球与无球'},{id:'0',label:'有球阶段'},{id:'1',label:'无球阶段'}],'both','data-best-phase')}</label>
 </div>
 <fieldset class="attribute-slot-picker"><legend>可以改动的内容</legend><div class="tactical-lab-toggles">
 <label><input type="checkbox" data-best-kind="role" checked>角色</label><label><input type="checkbox" data-best-experimental>实验性</label></div>
 <div class="tactical-lab-toggles" data-best-wide hidden>${bestWide.map(([kind,label])=>`<label><input type="checkbox" data-best-kind="${kind}">${label}</label>`).join('')}</div></fieldset>
 <fieldset class="attribute-slot-picker" data-best-players><legend>可以改动的球员</legend>
 <div class="tactical-lab-toggles"><button type="button" class="button small" data-best-all>全选</button><button type="button" class="button small" data-best-none>全不选</button><span data-best-player-count></span></div>
 <div class="pitch lab-pitch" data-best-pitch></div></fieldset>
 <fieldset class="attribute-slot-picker" data-best-places hidden><legend>可以改踢的位置</legend>
 <label>球员 <select data-best-mover></select></label>
 <p class="tiny muted" data-best-copied role="status"></p>
 <div class="best-phases">${bestPhases.map((label,phase)=>`<section data-best-phase-places="${phase}"><div class="best-phase-head"><h4 id="best-phase-${phase}">${label}</h4>
 <button type="button" class="button small" id="best-copy-${phase}" data-best-copy="${phase}" aria-labelledby="best-phase-${phase} best-copy-${phase}">复制到另一阶段</button></div>
 <div class="pitch lab-pitch" data-best-place-pitch="${phase}"></div></section>`).join('')}</div></fieldset>
 ${career?`<button type="button" class="button" data-best-pick>选择存档对手</button> <span data-best-opponent-count></span><p class="tiny muted" data-best-opponent-names translate="no"></p>`:''}
 <div data-best-conditions></div>
 <div class="attribute-options"><label>搜索深度 <select data-best-budget></select></label></div>
 <div class="tactical-lab-toggles"><label><input type="checkbox" data-best-both checked>主客场各测</label></div>
 <p data-best-estimate role="status"></p>
 <div class="dialog-actions"><button type="button" class="button" data-best-reset>重置</button><button type="button" class="button" data-best-close>取消</button>
 <button type="submit" class="button primary" disabled>开始寻找</button></div></form>`;
 const get=name=>dialog.querySelector('[data-best-'+name+']'),form=dialog.querySelector('form');
 const submit=form.querySelector('[type=submit]');
 const players=new Set(Array.from({length:11},(_,i)=>i)),places=[new Map(),new Map()]; // per phase: slot -> ticked places
 let estimateTimer,requestNumber=0,starting=false;
 const phases=()=>get('phase').value==='both'?[0,1]:[Number(get('phase').value)];
 const experimental=()=>get('experimental').checked;
 const kinds=()=>bestKinds.map(([kind])=>kind).filter(kind=>(kind==='role'||experimental())&&dialog.querySelector(`[data-best-kind="${kind}"]`).checked);
 const perPlayer=()=>kinds().some(kind=>kind!=='team');
 const team=()=>snapshot.teams[Number(get('side').value)];
 const movers=()=>[...players].filter(Boolean).sort((a,b)=>a-b);
 const cellsOf=phase=>team().phases[phase];
 // Free, or held by a teammate who may move away.
 const allowed=(phase,slot,id)=>{const held=cellsOf(phase).findIndex(cell=>cell.position===id);return id!=='GK'&&held!==slot&&(held<0||players.has(held));};
 // Only ticks that are still possible count; the others stay remembered but are neither shown nor sent.
 const ticked=(phase,slot)=>[...places[phase].get(slot)||[]].filter(id=>allowed(phase,slot,id));
 const anyTicked=()=>phases().some(phase=>movers().some(slot=>ticked(phase,slot).length));
 function payload(){
  const chosen=kinds(),budget=Number(get('budget').value);
  return {scenario:snapshot,plan:'best',side:Number(get('side').value),phases:phases(),kinds:chosen,experimental:experimental(),
   slots:perPlayer()?[...players].sort((a,b)=>a-b):[],
   positions:chosen.includes('position')?Object.fromEntries(phases().map(phase=>[phase,Object.fromEntries(movers().map(slot=>[slot,ticked(phase,slot)]).filter(([,ids])=>ids.length))])):{},
   ...(budget?{budget}:{}),
   ...(career?{save_id:saveId,club_uid:clubId,opponents:selected.map(row=>row.key)}:{}),...conditions.payload(),
   seed_mode:$('#seed-mode').value,first_seed:Number($('#seed').value),workers:Number($('#workers').value),home_away:get('both').checked};
 }
 function estimate(){
  clearTimeout(estimateTimer);
  const current=++requestNumber;
  submit.disabled=true;
  if(!dialog.open||starting)return;
  const chosen=kinds();
  const problem=career&&!selected.length?'请选择存档对手':conditions.problem()||(!chosen.length?'请选择可以改动的内容':
   perPlayer()&&!players.size?'请至少选择一名球员':chosen.includes('position')&&!anyTicked()?'请为至少一名球员选择可以改踢的位置':'');
  if(problem){get('estimate').textContent=problem;return;}
  get('estimate').textContent='正在计算场次数';
  estimateTimer=setTimeout(async()=>{
   try{
    const result=await api('/api/tactical-screen/estimate',payload());
    if(current!==requestNumber||!dialog.open)return;
    const line=(text,name='')=>`<span class="lab-estimate-line${name}">${text}</span>`;
    // What each depth costs for this selection; one too small for it cannot be chosen.
    get('budget').innerHTML=(result.depths||result.budgets.map(budget=>({budget}))).map(row=>`<option value="${row.budget}"${row.available===false?' disabled':''}>${
     row.available?`${bestCount(row.budget)} 场：搜索 ${bestCount(row.search)} 场，验证 ${bestCount(row.proof)} 场`:row.available===false?`${bestCount(row.budget)} 场：对此选择过少`:`${bestCount(row.budget)} 场`}</option>`).join('');
    get('budget').value=String(result.budget);
    // The lines below describe the depth the menu shows; if that is not the one just sized, size again.
    const shown=get('budget').selectedOptions[0];
    if(!shown||shown.disabled||Number(shown.value)!==result.budget){
     const usable=[...get('budget').options].filter(option=>!option.disabled);
     if(usable.length&&result.depths){get('budget').value=(usable.find(option=>Number(option.value)===result.default)||usable[0]).value;estimate();return;}
    }
    // Named as the tick boxes name them: roles alone are not "position and role".
    const parts=[['cell',chosen.includes('position')?'位置与角色':'角色'],['player','个人指令'],['team','球队指令与心态']].filter(([key])=>result.counts[key]).map(([key,label])=>`<span>${label} ${bestCount(result.counts[key])}</span>`).join(' · ');
    get('estimate').innerHTML=line(`<span>可搜索的改动 ${bestCount(result.candidates)} / ${bestCount(result.limit)} 项</span> · ${parts}`,result.candidates>result.limit?' over':'')
     +(result.problem?line(esc(result.problem),' over'):line(`约 ${bestCount(result.total)} 场：搜索 ${bestCount(result.search)} 场，验证 ${bestCount(result.proof)} 场`)+line(`最终 95% 区间：约 ±${result.smallest.toFixed(2)} 净 xG`))
     +line(`${career?selected.length:conditions.opponentCount()} 个对手 × ${conditions.matchupCount()} 种对阵 × ${get('both').checked?2:1} 个场地 = ${result.contexts} 组条件`)
     +(squadNote=>squadNote?line(squadNote):'')(conditions.squadNote(career?[snapshot.teams[0]]:snapshot.teams,get('both').checked));
    submit.disabled=Boolean(result.problem);
   }catch(error){
    if(current===requestNumber&&dialog.open)get('estimate').textContent=error.message;
   }
  },200);
 }
 const lines='<div class="pitch-lines"><div class="halfway"></div><div class="centre-circle"></div><div class="box top"></div><div class="box bottom"></div><div class="six-yard top"></div><div class="six-yard bottom"></div></div>';
 function redraw(){
  const current=team(),shown=phases(),cells=cellsOf(shown[0]),chosen=kinds();
  const focused=dialog.contains(document.activeElement)?document.activeElement.id:'';
  get('copied').textContent='';
  const name=slot=>displayName(current.players[current.lineup[slot]]);
  get('players').hidden=!perPlayer();get('wide').hidden=!experimental();
  get('player-count').textContent=`已选 ${players.size} 人`;
  const holder=new Map(cells.map((cell,i)=>[cell.position,i]));
  get('pitch').innerHTML=lines+catalog.positions.filter(p=>holder.has(p.id)).map(p=>{
   const slot=holder.get(p.id);
   // The pitch shows the first phase; a player who stands elsewhere in the other one says where.
   const other=shown.length>1?cellsOf(shown[1])[slot].position:p.id,also=other===p.id?'':`${bestPhases[shown[1]]} `;
   return `<button type="button" class="lab-position" id="best-player-${slot}" data-best-player="${slot}" style="left:${p.x}%;top:${p.y}%" aria-pressed="${players.has(slot)}" title="${esc(desktopPositionNames[p.id]+(also&&` · ${also}${desktopPositionNames[other]}`))}"><b>${p.id}</b><small><span translate="no">${esc(name(slot))}</span></small>${also?`<small>${also}${other}</small>`:''}</button>`;
  }).join('');
  get('pitch').querySelectorAll('[data-best-player]').forEach(button=>button.onclick=()=>{
   const slot=Number(button.dataset.bestPlayer);
   if(!players.delete(slot))players.add(slot);
   redraw();
  });
  const moving=chosen.includes('position');
  get('places').hidden=!moving;
  if(moving){
   const list=movers(),previous=get('mover').value;
   get('mover').innerHTML=list.map(slot=>{
    const own=shown.map(phase=>cellsOf(phase)[slot].position),counts=shown.map(phase=>ticked(phase,slot).length);
    return `<option value="${slot}">${esc(new Set(own).size>1?own.map((id,i)=>`${bestPhases[shown[i]]} ${id}`).join(' / '):desktopPositionNames[own[0]])} · ${esc(name(slot))}${counts.some(Boolean)?shown.length>1?` · 已选位置：有球 ${counts[0]}，无球 ${counts[1]}`:` (${counts[0]})`:''}</option>`;
   }).join('');
   if(list.includes(Number(previous)))get('mover').value=previous;
   const mover=list.length?Number(get('mover').value):null;
   for(const phase of [0,1]){
    dialog.querySelector(`[data-best-phase-places="${phase}"]`).hidden=!shown.includes(phase);
    if(!shown.includes(phase))continue;
    const own=mover===null?[]:ticked(phase,mover),held=new Map(cellsOf(phase).map((cell,i)=>[cell.position,i]));
    const copy=dialog.querySelector(`[data-best-copy="${phase}"]`),pitch=dialog.querySelector(`[data-best-place-pitch="${phase}"]`);
    copy.hidden=shown.length<2;copy.disabled=!own.length;
    pitch.innerHTML=lines+catalog.positions.map(p=>{
     const slot=held.get(p.id),here=mover!==null&&slot===mover,id=`best-place-${phase}-${p.id}`;
     const note=(slot===undefined?'':`<small><span translate="no">${esc(name(slot))}</span></small>`)+(here?'<small>当前位置</small>':'');
     return `<button type="button" class="lab-position${here?' lab-current':''}" id="${id}" aria-labelledby="best-phase-${phase} ${id}" data-best-place="${p.id}" style="left:${p.x}%;top:${p.y}%" ${here?'aria-current="true"':`aria-pressed="${own.includes(p.id)}"`} ${mover===null||!allowed(phase,mover,p.id)?'disabled':''} title="${esc(desktopPositionNames[p.id])}"><b>${p.id}</b>${note}</button>`;
    }).join('');
    pitch.querySelectorAll('[data-best-place]').forEach(button=>button.onclick=()=>{
     const id=button.dataset.bestPlace,set=places[phase].get(mover)||places[phase].set(mover,new Set()).get(mover);
     if(!set.delete(id))set.add(id);
     redraw();
    });
    // Adds to what is ticked in the other phase.
    copy.onclick=()=>{
     const to=1-phase,fit=own.filter(id=>allowed(to,mover,id));
     places[to].set(mover,new Set([...places[to].get(mover)||[],...fit]));
     redraw();
     get('copied').textContent=to?`已复制到无球阶段：${fit.length} 个位置，跳过 ${own.length-fit.length} 个不可用的位置`:`已复制到有球阶段：${fit.length} 个位置，跳过 ${own.length-fit.length} 个不可用的位置`;
    };
   }
  }
  // The buttons were drawn anew: keep the keyboard where it was.
  if(focused)dialog.querySelector('#'+focused)?.focus({preventScroll:true});
  estimate();
 }
 const conditions=labConditions(get('conditions'),{career,side:()=>Number(get('side').value),onChange:()=>redraw(),onEdit:()=>{snapshot=clone(state);}});
 form.oninput=event=>{
  if(get('conditions').contains(event.target))return;
  if(event.target===get('side')){conditions.redraw();places.forEach(ticks=>ticks.clear());}
  if(event.target===get('budget')||event.target===get('both'))estimate();else redraw();
 };
 get('all').onclick=()=>{for(let slot=0;slot<11;slot++)players.add(slot);redraw();};
 get('none').onclick=()=>{players.clear();redraw();};
 bindLabTabs(dialog);
 const showCount=()=>{get('opponent-count').textContent=`已选 ${selected.length} 队`;get('opponent-names').textContent=selected.map(row=>row.name).join('、');};
 if(career){
  showCount();
  get('pick').onclick=async()=>{
   try{
    get('pick').disabled=true;
    let report;
    do{
     report=await api('/api/save/opponents',{id:saveId,club_uid:clubId});
     if(!dialog.open||saveInfo?.id!==saveId||saveClub!==clubId)return;
     if(report.status==='error')throw Error(report.stage);
     if(report.status==='reading'){
      get('estimate').textContent=report.stage||'正在读取存档对手';
      await new Promise(resolve=>setTimeout(resolve,1200));
     }
    }while(report.status==='reading');
    showSaveOpponents(report,{initial:new Set(selected.map(row=>row.key)),scope:'all',onAccept:keys=>{
     selected=report.opponents.filter(row=>row.available&&keys.has(row.key));showCount();estimate();
    }});
   }catch(error){get('estimate').textContent=error.message;}
   finally{get('pick').disabled=false;}
  };
 }
 form.onsubmit=async event=>{
  event.preventDefault();
  if(submit.disabled||career&&(saveInfo?.id!==saveId||saveClub!==clubId))return;
  starting=true;submit.disabled=true;
  try{
   const response=await api('/api/run-tactical-screen',payload());
   dialog.close();activeJob=response.id;polledJob=selectedJob=null;view='results';await poll();
  }catch(error){get('estimate').textContent=error.message;submit.disabled=false;starting=false;}
 };
 get('close').onclick=()=>dialog.close();
 const memory=labMemory('best',dialog,'best',{conditions,career:career&&saveId+'/'+clubId,opponents:{get:()=>selected,set:rows=>{selected=rows;showCount();}},skip:['budget'],
  extra:{save:()=>({players:[...players],places:places.map(ticks=>[...ticks].map(([slot,ids])=>[slot,[...ids]])),budget:Number(get('budget').value)}),
   load:(saved,stale)=>{
    if(!stale){players.clear();saved.players.forEach(slot=>players.add(slot));saved.places.forEach((ticks,phase)=>{places[phase].clear();ticks.forEach(([slot,ids])=>places[phase].set(slot,new Set(ids)));});}
    // The depth menu is filled by the first estimate; until then it holds the saved depth so that this one is sized.
    if(bestDepths.includes(saved.budget)&&!get('budget').options.length)get('budget').innerHTML=`<option value="${saved.budget}"></option>`;
   }}});
 get('reset').onclick=()=>memory.reset(openBestTactic);
 dialog.onclose=()=>{clearTimeout(estimateTimer);dialog.remove();};
 document.body.append(dialog);dialog.showModal();
 for(let pass=0;pass<2;pass++){memory.restore();redraw();}
 focusLabTab(dialog);
}

// One change is one row; two players who swap places are one change of two options.
function bestChange(...options){
 const swap=options.length>1,phase=options[0].phase,name=option=>`<span translate="no">${esc(option.player)}</span>`;
 const each=cell=>options.map(option=>swap?`<div>${cell(option)}</div>`:cell(option)).join('');
 return `<tr><td><small>${phase==null?'':phase?'无球':'有球'}</small></td>
 <td>${each(option=>option.player?`${name(option)}<small>${esc(desktopPositionNames[option.baseline_position||option.position])}</small>`:'球队')}</td>
 <td>${swap?'<small>互换位置</small>':''}${each(option=>`${swap?name(option):option.kind==='cell'?`<small>${esc(option.group)}</small>`:''}<b>${esc(optionTitle(option,{cell:'position',player:'player',team:'team'}[option.kind]))}</b>${option.adjustments.length?`<small>恢复角色预设 · ${option.adjustments.map(esc).join('、')}</small>`:''}`)}</td>
 <td>${each(option=>(swap?name(option)+' ':'')+`<span>${esc(baselineTitle(option))}</span>`)}</td></tr>`;
}
// The changes of a tactic as the user reads them; reports saved before there were swaps list options only.
const bestChanges=found=>found.changes??found.options.map(option=>[option]);
function bestReport(job){
 const head=text=>`<section class="card match-statistics tactical-lab-results best-tactic-results"><div class="card-head"><div><h3>${tacticalLabNames.best}</h3>${text?`<div class="subtitle">${text}</div>`:''}</div></div><div class="card-body">`;
 const earlier=job.earlier_version,shown=job.tactical_report?.best&&job.tactical_screen?.plan?.rounds&&job.tactical_screen.options;
 // A result saved by an earlier version is shown as it was saved; it cannot be continued.
 if(earlier&&!shown)return head('')+'<p class="notice">由早期版本生成，此版本无法显示。</p></div></section>';
 const settings=job.tactical_screen,table=job.tactical_report&&!Array.isArray(job.tactical_report)?job.tactical_report:{stage:'search',round:1,rounds:settings.plan.rounds.length};
 const running=['queued','running'].includes(job.status),best=table.best;
 // A second proof is judged alone: once it has a figure it decides, and the first is shown below it. The two are never combined.
 const first=table.proof,again=table.again,second=again?.gain!=null,proof=second?again:first,measured=proof?.gain!=null;
 const done=table.stage==='done',none=done&&table.result?.verdict==='none',offer=!earlier&&job.status==='complete'&&done?table.result?.offer:null;
 const more=offer?`<button type="button" class="button" data-best-more="${offer.kind}" data-best-job="${job.id}" data-best-search="${offer.search}" data-best-proof="${offer.proof}" data-best-smallest="${offer.smallest}">${offer.kind==='proof'?`进一步验证：再赛 ${bestCount(offer.matches)} 场`:`继续搜索：再赛 ${bestCount(offer.search)} 场，找到战术后再用 ${bestCount(offer.proof)} 场验证`}</button><p class="tiny muted">每次验证各有自己的 95% 区间。做两次验证时，没有提升的战术约有 3.2% 的机会被判为更好。用同一战术重新开始实验，每次都会增加误判为更好的机会。</p>`:'';
 const checking=table.stage==='again'?again:proof;
 // A finished table on a run that is queued or running: matches were added and the finished ones are being checked again.
 const progress=done&&running?'正在核对已完成的比赛，然后继续':done?'分析完成':table.stage==='search'?`第 1 步，共 2 步 · 搜索 · 第 ${table.round}/${table.rounds} 轮`:table.stage==='again'?`追加验证 · 第 ${Math.min(checking.look+1,checking.looks)}/${checking.looks} 次检查`:`第 2 步，共 2 步 · 验证 · 第 ${Math.min(proof.look+1,proof.looks)}/${proof.looks} 次检查`;
 const firstLine=again?`<p class="tiny muted">第一次验证没有得出结论：测得差异 ${bestSigned(first.gain)}（95% 区间 ${bestSigned(first.low)} ～ ${bestSigned(first.high)}），各 ${bestCount(first.matches.own)} 场。只有追加的验证决定结果，两次验证不合并。</p>`:'';
 let verdict='';
 // Nothing found: no figures, only the offer to search further.
 if(none)verdict=`<p class="best-verdict unclear">这次搜索没有找到更好的战术。这并不说明原战术已经最好。</p>
 <p>已进行 ${bestCount(table.matches)} 场比赛；有 ${bestCount(Math.max(0,settings.plan.total-table.matches))} 场没有使用（计划 ${bestCount(settings.plan.total)} 场）。</p>${more?`<div class="best-actions">${more}</div>`:''}`;
 else if(again&&!second)verdict=`<p class="best-verdict unclear">${running?'追加的验证正在进行，还没有结果。':job.status==='paused'?'追加的验证已暂停，还没有结果。':'追加的验证在得出结果前停止。'}</p>${firstLine}`;
 else if(measured){
  const matches=bestCount(proof.matches.own+proof.matches.new);
  // Only a proven gain is a recommendation. Until the proof ends, the measured difference is a progress figure.
  verdict=(proof.verdict==='better'&&(table.result||table.stopped)?.small?`<p class="best-verdict better">新战术胜过原战术，但提升可能很小：每场净 xG 差异 ${bestSigned(proof.low)} 至 ${bestSigned(proof.high)}（测得 ${bestSigned(proof.gain)}）。</p>`
   :proof.verdict==='better'?`<p class="best-verdict better">新战术每场净 xG 比原战术高 ${bestSigned(proof.gain)}（95% 区间 ${bestSigned(proof.low)} ～ ${bestSigned(proof.high)}），共 ${matches} 场新比赛。</p>`:running&&!done?`<p class="best-verdict unclear">验证进行中。目前测得差异 ${bestSigned(proof.gain)}（95% 区间 ${bestSigned(proof.low)} ～ ${bestSigned(proof.high)}）。</p>`
   :`<p class="best-verdict ${proof.verdict}">没有得到证实的提升：请保留原战术。测得差异 ${bestSigned(proof.gain)}（95% 区间 ${bestSigned(proof.low)} ～ ${bestSigned(proof.high)}）。</p>`)
   +`<p class="tiny muted">原战术净 xG ${bestSigned(proof.own)} · 新战术净 xG ${bestSigned(proof.new)} · 各 ${bestCount(proof.matches.own)} 场</p>`
   +(second?firstLine:'')+(more?`<div class="best-actions">${more}</div>`:'')
   +(done?'':running?'':job.status==='error'&&!earlier?'<p class="notice">有比赛失败，验证提前停止。继续实验可重试这些比赛。</p>':`<p class="tiny muted">${job.status==='paused'?'已暂停。':'已提前停止。'}</p>`);
 }else if(!running&&!done)verdict=`<p class="notice">${job.status==='paused'?'已暂停，还没有结果。':'已在得出结果前停止。'}</p>`;
 const playing=running&&['proof','again'].includes(table.stage)?'<p>正在进行新的比赛：新战术对原战术。</p>':'';
 // The search's own figure is rough: shown smaller than the proof's line, and never as a 95% range.
 const rough=value=>{const text=Math.abs(value).toFixed(1);return (text==='0.0'?'':value>0?'+':'-')+text;};
 const predicted=!none&&!measured&&best?`<p class="tiny muted best-search-estimate">${table.stage==='search'?'目前最佳战术。':''}搜索的估计：${bestSigned(best.gain)}（粗略范围 ${rough(best.low)} ～ ${rough(best.high)}）</p>`:'';
 // A tactic that was not proven better can still be exported, but is not put forward.
 const tried=measured&&proof.verdict!=='better'&&!running;
 // While a second proof runs, the tactic is still one that was tried, not a proven one.
 const unproven=tried||!!again&&!(done&&second&&proof.verdict==='better');
 const changes=best?.options.length?`<h4>${table.stage==='search'?'目前最佳战术的改动':unproven?'试过的改动':'新战术的改动'}（${bestChanges(best).length}）</h4>
 <p class="tiny muted">一起测试，没有逐项测试。</p>
 <div class="table-scroll"><table class="best-changes"><thead><tr><th>阶段</th><th>球员</th><th>改为</th><th>原方案</th></tr></thead>
 <tbody>${bestChanges(best).map(change=>bestChange(...change.map(index=>settings.options[index]))).join('')}</tbody></table></div>`:'';
 const buttons=[best?.options.length?`<button type="button" class="button${proof?.verdict==='better'?' primary':''}" data-best-save="${job.id}">${proof?.verdict==='better'?'保存新战术':unproven?'导出试过的战术':'导出此战术'}</button>`:'',
  running&&measured&&(!again||second)?`<button type="button" class="button" data-best-stop="${job.id}">停止并保留此结果</button>`:''].join('');
 const blocks=measured&&proof.blocks.length>1?`<details data-fold-key="best-blocks"><summary>各对手与场地</summary><div class="table-scroll"><table><thead><tr><th>对手</th><th>场地</th><th>原战术净 xG</th><th>新战术净 xG</th><th>差异</th><th>场数</th></tr></thead>
 <tbody>${proof.blocks.map(row=>{const context=settings.contexts[row.context];return `<tr><td>${context.opponent==='当前对手'?context.opponent:`<span translate="no">${esc(context.opponent??'')}</span>`}</td><td>${context.reverse?'客场':'主场'}</td><td>${bestSigned(row.own)}</td><td>${bestSigned(row.new)}</td><td>${bestSigned(row.gain)}</td><td>${bestCount(row.matches)}</td></tr>`;}).join('')}</tbody></table></div></details>`:'';
 const history=table.history?.length?`<details data-fold-key="best-history"><summary>搜索过程</summary><div class="table-scroll"><table><thead><tr><th>轮次</th><th>搜索场数</th><th>搜索的估计</th><th>粗略范围</th><th>改动数</th></tr></thead>
 <tbody>${table.history.map(row=>`<tr><td>${row.round}</td><td>${bestCount(row.matches)}</td><td>${bestSigned(row.gain)}</td><td>${rough(row.low)} 至 ${rough(row.high)}</td><td>${bestChanges(row).length}</td></tr>`).join('')}</tbody></table></div></details>`:'';
 // The verdict leads; what was searched and under which conditions follows the changes.
 const found=`${buttons?`<div class="best-actions">${buttons}</div>`:''}${changes}`;
 return head(progress)+`${earlier?'<p class="notice">由早期版本生成，此版本无法继续。</p>':''}${verdict}${playing}${predicted}${tried&&found?`<details data-fold-key="best-tried"><summary>试过的战术</summary>${found}</details>`:found}
 <p>${settings.more?.length?`${bestCount(settings.options.length)} 项可搜索的改动 · 含追加的比赛共 ${bestCount(Math.max(table.total??0,job.completed??0))} 场`:none?`${bestCount(settings.options.length)} 项可搜索的改动`:`${bestCount(settings.options.length)} 项可搜索的改动 · 共 ${bestCount(settings.plan.total)} 场：搜索 ${bestCount(settings.plan.search)} 场，验证 ${bestCount(settings.plan.proof)} 场`}</p>
 ${labConditionsSummary(settings)}${blocks}${history}</div></section>`;
}

const bestReportPrevious=tacticalReport;
tacticalReport=function(job){return job.tactical_screen.best!=null?bestReport(job):bestReportPrevious(job);};
const bestBindPrevious=bind;
bind=function(){
 bestBindPrevious();
 $$('[data-best-save]').forEach(button=>button.onclick=async()=>{
  const label=button.textContent;
  try{button.disabled=true;button.textContent='写入并核验…';downloadBinary(await api('/api/jobs/best-tactic',{id:button.dataset.bestSave}));}
  catch(error){toast(error.message);}
  finally{button.disabled=false;button.textContent=label;}
 });
 // Never automatic: the user is told what the added matches can and cannot show, and agrees first.
 $$('[data-best-more]').forEach(button=>button.onclick=async()=>{
  const data=button.dataset,count=value=>bestCount(Number(value));
  const question=data.bestMore==='proof'?`进一步验证会再进行 ${count(data.bestProof)} 场新比赛，并单独判断：只有这次验证决定结果。测得提升低于 ${Number(data.bestSmallest).toFixed(2)} 时仍然没有结论。现在开始吗？`
   :`继续搜索会再进行 ${count(data.bestSearch)} 场比赛。找到的战术还需要 ${count(data.bestProof)} 场自己的验证，才能说明它更好。现在开始吗？`;
  if(!confirm(question))return;
  try{button.disabled=true;const response=await api('/api/jobs/best-more',{id:data.bestJob,kind:data.bestMore,workers:Number($('#workers').value)});activeJob=response.id;await poll();}
  catch(error){toast(error.message);button.disabled=false;}
 });
 $$('[data-best-stop]').forEach(button=>button.onclick=async()=>{
  try{button.disabled=true;await api('/api/cancel',{id:button.dataset.bestStop});toast('已请求停止当前任务');}
  catch(error){toast(error.message);button.disabled=false;}
 });
};
