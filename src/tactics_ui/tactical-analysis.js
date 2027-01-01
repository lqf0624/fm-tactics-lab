'use strict';
const tacticalLabNames={role:'角色实验室',team:'球队指令实验室',player:'个人指令实验室',position:'位置与角色实验室'};

// Every lab dialog has the same tabs, so each one can be reached from any other.
function labTabs(active){
 return `<div class="segmented tactical-lab-tabs">${Object.entries({attribute:'属性实验室',...tacticalLabNames}).map(([kind,label])=>
  `<button type="button" data-lab-kind="${kind}" aria-pressed="${kind===active}"${kind===active?' class="active"':''}>${label}</button>`).join('')}</div>`;
}
// change(kind) returns true when this dialog shows that lab itself; otherwise its own dialog opens.
function bindLabTabs(dialog,change){
 dialog.querySelectorAll('[data-lab-kind]').forEach(button=>button.onclick=()=>{
  const kind=button.dataset.labKind;
  if(button.getAttribute('aria-pressed')==='true'||change?.(kind))return;
  dialog.close();
  if(kind==='attribute')openAttributeScreen();else openTacticalLab(kind);
 });
}
function markLabTab(dialog,kind){
 dialog.querySelectorAll('[data-lab-kind]').forEach(button=>{
  const on=button.dataset.labKind===kind;
  button.classList.toggle('active',on);button.setAttribute('aria-pressed',String(on));
 });
}
// The keyboard starts on the open lab's tab, not on the first one.
const focusLabTab=dialog=>dialog.querySelector('[data-lab-kind][aria-pressed="true"]').focus();

// Choices made in the lab dialogs, kept until the app is closed: each dialog's own under its name,
// and under "shared" the team, venues, opponents and team quality that every lab asks for.
const labChoices={};
const labBoard=()=>JSON.stringify(state.teams.map(team=>[team.name,team.lineup,team.phases.map(cells=>cells.map(cell=>cell.position))]));
// prefix names the dialog's fields (data-<prefix>-...). extra saves and loads what is not a field; its load gets
// stale=true when the line-up, shape or tested team is no longer the one saved, so that places on the pitch are dropped.
function labMemory(key,dialog,prefix,{conditions,career,opponents,extra={save:()=>({}),load(){}},skip=[]}){
 const marker=`data-${prefix}-`,get=name=>dialog.querySelector(`[${marker}${name}]`);
 const fields=()=>[...dialog.querySelectorAll('select,input')].map(element=>{
  const name=[...element.attributes].find(attribute=>attribute.name.startsWith(marker))?.name.slice(marker.length);
  return name&&element.type!=='file'&&!skip.includes(name)&&!['side','both'].includes(name)?[name+'='+element.getAttribute(marker+name),element]:null;
 }).filter(Boolean);
 const read=element=>element.type==='checkbox'?element.checked:element.value;
 const write=(element,value)=>{
  if(element.type==='checkbox')element.checked=value;
  else if(element.tagName!=='SELECT'||[...element.options].some(option=>option.value===value&&!option.disabled))element.value=value;
 };
 let keep=true;
 const memory={
  restore(){
   const own=labChoices[key],shared=labChoices.shared;
   if(shared){
    write(get('side'),shared.side);get('both').checked=shared.both;conditions.restore(shared.conditions);
    if(career&&shared.opponents?.id===career)opponents.set(shared.opponents.rows);
   }
   if(!own)return;
   for(const [name,element] of fields())if(Object.hasOwn(own.fields,name))write(element,own.fields[name]);
   extra.load(own.extra,own.board!==labBoard()||own.side!==get('side').value);
  },
  // Runs once, as the dialog closes.
  save(){
   if(!keep)return;
   keep=false;
   labChoices[key]={board:labBoard(),side:get('side').value,fields:Object.fromEntries(fields().map(([name,element])=>[name,read(element)])),extra:extra.save()};
   const kept=career?{id:career,rows:opponents.get()}:labChoices.shared?.opponents;
   labChoices.shared={side:get('side').value,both:get('both').checked,conditions:conditions.choices(),...(kept?{opponents:kept}:{})};
  },
  // Back to the defaults: forgets this dialog's choices and the shared ones, then opens the dialog again.
  reset(open){keep=false;delete labChoices[key];delete labChoices.shared;dialog.close();open();}
 };
 // Saved as the dialog is told to close, by Esc or by the page, so that the lab opened next already finds the choices.
 const close=dialog.close.bind(dialog);
 dialog.close=()=>{memory.save();close();};
 dialog.addEventListener('cancel',()=>memory.save());
 return memory;
}

function openTacticalLab(initial=labChoices.lab?.extra.kind||'role'){
 const dialog=document.createElement('dialog');
 dialog.className='save-dialog tactical-lab-dialog';
 dialog.setAttribute('aria-labelledby','tactical-lab-title');
 const career=saveMode==='save',saveId=saveInfo?.id,clubId=saveClub;
 if(career&&(!saveLoaded||saveLoaded.save_id!==saveId||saveLoaded.club_uid!==clubId)){
  toast('请先将所选球队载入战术板');return;
 }
 let snapshot=clone(state);const sides=editableTeamSides();
 let selected=career?saveOpponents.filter(row=>saveChosen.has(row.key)&&row.available):[];
 dialog.innerHTML=`<h2 id="tactical-lab-title">实验室</h2>${labTabs(initial)}
 <form><div class="attribute-options">
 <label>分析球队 ${select(sides.map(id=>({id,label:snapshot.teams[id].name})),sides.includes(side)?side:sides[0],'data-lab-side')}</label>
 <label>阶段 ${select([{id:'0',label:'有球阶段'},{id:'1',label:'无球阶段'},{id:'both',label:'有球与无球'}],String(phase),'data-lab-phase')}</label>
 <label data-lab-slot-wrap>首发位置 <select data-lab-slot></select></label>
 <label data-lab-group-wrap>指令范围 <select data-lab-group></select></label>
 <label data-lab-mark-wrap>指定盯防位置 ${select([{id:0,label:'无需指定'},...catalog.positions.map(p=>({id:p.mask,label:desktopPositionNames[p.id]}))],0,'data-lab-mark')}</label>
 <label data-lab-player-wrap>指定盯防球员 <select data-lab-player></select></label>
 </div>
 <fieldset class="attribute-slot-picker" data-lab-positions hidden><legend>要测试的位置</legend><div class="pitch lab-pitch" data-lab-pitch></div>
 <p class="tiny muted">每个所选位置都会测试全部角色。</p></fieldset>
 ${career?`<button type="button" class="button" data-lab-pick>选择存档对手</button> <span data-lab-opponent-count></span><p class="tiny muted" data-lab-opponent-names translate="no"></p>`:''}
 <div data-lab-conditions></div>
 <div><div class="attribute-options">
 <label>探索种子数 <input type="number" data-lab-discovery min="4" max="100" value="8" required></label>
 <label>复测种子数 <input type="number" data-lab-verification min="2" max="200" value="32" required></label>
 </div>
 <label class="tactical-lab-toggles"><input type="checkbox" data-lab-all>复测全部候选</label>
 <p class="tiny muted">默认每组最多复测两个候选。原战术和候选使用同一组对手、主客场及种子。</p></div>
 <div class="tactical-lab-toggles"><label><input type="checkbox" data-lab-both checked>主客场各测</label></div>
 <p data-lab-estimate role="status"></p>
 <div class="dialog-actions"><button type="button" class="button" data-lab-reset>重置</button><button type="button" class="button" data-lab-close>取消</button>
 <button type="submit" class="button primary" disabled>开始战术实验</button></div></form>`;
 const get=name=>dialog.querySelector('[data-lab-'+name+']'),form=dialog.querySelector('form');
 const submit=form.querySelector('[type=submit]');
 const chosenPositions=new Set();
 // A career opponent on the board is not the one being played.
 const experimentTeams=()=>career?[snapshot.teams[0]]:snapshot.teams;
 let kind=initial,estimateTimer,requestNumber=0,starting=false;
 const phases=()=>get('phase').value==='both'?[0,1]:[Number(get('phase').value)];
 function payload(){
  const selectedSlot=get('slot').value;
  return {scenario:snapshot,kind,side:Number(get('side').value),phases:phases(),
   slots:kind==='team'?[0]:selectedSlot==='all'?Array.from({length:11},(_,i)=>i):[Number(selectedSlot)],
   groups:!['team','player'].includes(kind)||get('group').value==='all'?[]:[Number(get('group').value)],
   ...(kind==='position'?{positions:[...chosenPositions]}:{}),mark_position:Number(get('mark').value),
   ...(!get('player-wrap').hidden&&get('player').value!==''?{mark_player:Number(get('player').value)}:{}),
   ...(career?{save_id:saveId,club_uid:clubId,opponents:selected.map(row=>row.key)}:{}),...conditions.payload(),
   seed_mode:$('#seed-mode').value,first_seed:Number($('#seed').value),workers:Number($('#workers').value),
   exploration_count:Number(get('discovery').value),validation_count:Number(get('verification').value),
   home_away:get('both').checked,validate_all:get('all').checked};
 }
 function estimate(){
  clearTimeout(estimateTimer);
  const current=++requestNumber;
  submit.disabled=true;
  if(!dialog.open||starting||!form.checkValidity())return;
  const problem=career&&!selected.length?'请选择存档对手':conditions.problem()||(kind==='position'&&!chosenPositions.size?'请在球场上选择至少一个位置':'');
  if(problem){get('estimate').textContent=problem;return;}
  get('estimate').textContent='正在计算场次数';
  estimateTimer=setTimeout(async()=>{
   try{
    const result=await api('/api/tactical-screen/estimate',payload());
    if(current!==requestNumber||!dialog.open)return;
    const line=text=>`<span class="lab-estimate-line">${text}</span>`;
    get('estimate').innerHTML=line(`${result.candidates} 个候选 · 探索 ${result.exploration} 场 · 复测最多 ${result.validation} 场`)
     +line(`${career?selected.length:conditions.opponentCount()} 个对手 × ${conditions.matchupCount()} 种对阵 × ${get('both').checked?2:1} 个场地 = ${result.contexts} 组条件`)
     +(squadNote=>squadNote?line(squadNote):'')(conditions.squadNote(experimentTeams(),get('both').checked))
     +result.left_out.map(row=>line(leftOutPosition(row))).join('');
    submit.disabled=false;
   }catch(error){
    if(current===requestNumber&&dialog.open)get('estimate').textContent=error.message;
   }
  },160);
 }
 function redraw(){
  const s=Number(get('side').value),team=snapshot.teams[s],p=phases()[0];
  const previous=get('slot').value||String(slot);
  const moving=kind==='position';
  get('slot').innerHTML=(moving?'':`<option value="all">全队 11 个位置</option>`)+team.phases[p].map((cell,i)=>moving&&i===0?'':
   `<option value="${i}">${esc(desktopPositionNames[cell.position])} · ${esc(displayName(team.players[team.lineup[i]]))}</option>`).join('');
  get('slot').value=moving&&['all','0'].includes(previous)?String(slot||1):previous;
  drawPitch(team.phases[p],team);
  get('slot-wrap').hidden=kind==='team';
  get('group-wrap').hidden=!['team','player'].includes(kind);
  const group=get('group').value;
  const groups=kind==='team'?catalog.team_instructions:catalog.player_instructions;
  get('group').innerHTML='<option value="all">全部指令</option>'+groups.filter(g=>phases().includes(kind==='team'?g.possession_phase:g.phase))
   .map(g=>`<option value="${g.id}">${esc(g.label)}</option>`).join('');
  if([...get('group').options].some(o=>o.value===group))get('group').value=group;
  get('mark-wrap').hidden=kind!=='player'||!phases().includes(1);
  get('player-wrap').hidden=get('mark-wrap').hidden||career||conditions.payload().opponents.join()!=='current';
  const opponent=snapshot.teams[1-s],player=get('player').value;
  // Each starter listed after the kept squad takes the place of the last kept substitute.
  const size=conditions.squadSize(snapshot.teams,1-s,get('both').checked);
  const bench=opponent.players.slice(0,size).map((_,i)=>i).filter(i=>!opponent.lineup.includes(i)).slice(0,size-opponent.lineup.length);
  const order=opponent.lineup.concat(bench);
  get('player').innerHTML='<option value="">无需指定</option>'+order.map((index,i)=>`<option value="${i}">${esc(displayName(opponent.players[index]))}</option>`).join('');
  if([...get('player').options].some(o=>o.value===player))get('player').value=player;
  markLabTab(dialog,kind);
  estimate();
 }
 function drawPitch(cells,team){
  get('positions').hidden=kind!=='position';
  if(kind!=='position')return;
  const moved=Number(get('slot').value),holder=new Map(cells.map((cell,i)=>[cell.position,i]));
  for(const id of [...chosenPositions])if(holder.has(id)&&holder.get(id)!==moved)chosenPositions.delete(id);
  get('pitch').innerHTML=`<div class="pitch-lines"><div class="halfway"></div><div class="centre-circle"></div><div class="box top"></div><div class="box bottom"></div><div class="six-yard top"></div><div class="six-yard bottom"></div></div>`+catalog.positions.map(p=>{
   const i=holder.get(p.id),taken=i!==undefined&&i!==moved,name=taken?displayName(team.players[team.lineup[i]]):'',label=desktopPositionNames[p.id];
   return `<button type="button" class="lab-position" data-lab-position="${p.id}" style="left:${p.x}%;top:${p.y}%" aria-pressed="${chosenPositions.has(p.id)}" ${taken||p.id==='GK'?'disabled':''} title="${esc(taken?`${label}：由 ${name} 占用`:label)}"><b>${p.id}</b><small>${taken?`<span translate="no">${esc(name)}</span>`:i===moved?'当前位置':''}</small></button>`;
  }).join('');
  get('pitch').querySelectorAll('[data-lab-position]').forEach(button=>button.onclick=()=>{
   const id=button.dataset.labPosition,on=!chosenPositions.delete(id);
   if(on)chosenPositions.add(id);
   button.setAttribute('aria-pressed',String(on));estimate();
  });
 }
 const conditions=labConditions(get('conditions'),{career,side:()=>Number(get('side').value),onChange:()=>redraw(),onEdit:()=>{snapshot=clone(state);}});
 // The conditions block reports its own changes.
 form.oninput=event=>{if(get('conditions').contains(event.target))return;if(event.target===get('side'))conditions.redraw();if([get('side'),get('phase'),get('slot'),get('both')].includes(event.target))redraw();else estimate();};

 function limitPhases(){
  const both=get('phase').querySelector('[value=both]');both.disabled=kind==='position';
  if(both.disabled&&get('phase').value==='both')get('phase').value='0';
 }
 bindLabTabs(dialog,next=>{
  if(next==='attribute')return false;
  kind=next;limitPhases();redraw();return true;
 });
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
 const memory=labMemory('lab',dialog,'lab',{conditions,career:career&&saveId+'/'+clubId,opponents:{get:()=>selected,set:rows=>{selected=rows;showCount();}},
  extra:{save:()=>({kind,positions:[...chosenPositions]}),load:(saved,stale)=>{chosenPositions.clear();if(!stale)saved.positions.forEach(id=>chosenPositions.add(id));}}});
 get('reset').onclick=()=>memory.reset(()=>openTacticalLab(kind));
 dialog.onclose=()=>{clearTimeout(estimateTimer);dialog.remove();};
 document.body.append(dialog);dialog.showModal();
 // Twice: the first pass sets the fields that decide what the other menus offer.
 for(let pass=0;pass<2;pass++){memory.restore();limitPhases();redraw();}
 focusLabTab(dialog);
}

const leftOutPosition=row=>`未测试 ${desktopPositionNames[row.position]}：${esc(row.player)} 的角色 ${esc(row.role)} 在新阵型中不可用`;
const labLeftOut=settings=>settings.left_out?.length?`<p class="notice">${settings.left_out.map(row=>`<span class="lab-estimate-line">${leftOutPosition(row)}</span>`).join('')}</p>`:'';
// One column per matchup, only when there is more than one to tell apart.
const splitMatchups=settings=>settings.matchups?.length>1?settings.matchups:[];
const matchupGroup=settings=>splitMatchups(settings).length?`<th colspan="${settings.matchups.length}">按对阵</th>`:'';
const matchupHeaders=settings=>splitMatchups(settings).map(row=>`<th>${labMatchupNames[row.id]}<small>CA ${row.tested_ca} 对 ${row.opponent_ca}</small></th>`).join('');
function matchupCells(row,settings){
 const number=value=>(value>0?'+':'')+value.toFixed(2);
 return splitMatchups(settings).map(({id})=>{
  const value=row.matchups?.[id];
  const [low,high]=value?abRange(value.delta,value.error,value.df):[];
  return value?`<td class="lab-matchup">${number(value.delta)}<small>95% 区间 ${number(low)} ～ ${number(high)}</small><small>${{exploration:'探索',validation:'复测'}[value.stage]}</small><small>${value.seeds+' 个种子'}</small></td>`:'<td class="lab-matchup">—</td>';
 }).join('');
}
// The position lab's options differ in both position and role.
// Instruction rows name their group and options in the source language; English goes by the catalogue's ids.
const rowText=(row,option)=>FM27I18n.instruction(row.slot===null?'team':'player',row.group,option);
const optionTitle=(row,kind)=>kind==='position'?`${desktopPositionNames[row.position]} · ${row.option}`:(row.slot===null||kind==='player'?rowText(row)+' · ':'')+rowText(row,row.option);
const baselineTitle=row=>(row.baseline_position?desktopPositionNames[row.baseline_position]+' · ':'')+rowText(row,row.baseline_option);

// Kept outside the table so the order survives refreshes during a run.
let tacticalSort=null;
const tacticalColumns=[['win_rate','胜率'],['win_delta','胜率变化'],['points','场均积分'],['xg_delta','净 xG 变化']];
function nextTacticalSort(key){
 // Numbers start with the highest value; names with A. A third click restores the default order.
 const first=key==='option'?1:-1;
 if(tacticalSort?.key!==key)return {key,direction:first};
 return tacticalSort.direction===first?{key,direction:-first}:null;
}
function sortTacticalRows(rows){
 if(!tacticalSort)return rows;
 const {key,direction}=tacticalSort,[sample,field]=key.split('.');
 const name=row=>FM27I18n.translate(row.baseline_position?desktopPositionNames[row.position]:rowText(row))+' '+FM27I18n.translate(rowText(row,row.option));
 const value=row=>key==='option'?name(row):field?row[sample]?.[field]:row[sample];
 return rows.map(row=>({row,value:value(row)})).sort((a,b)=>{
  // Options without a result stay last in both directions.
  if(a.value==null||b.value==null)return (a.value==null)-(b.value==null);
  return direction*(key==='option'?a.value.localeCompare(b.value,FM27I18n.language):a.value-b.value);
 }).map(entry=>entry.row);
}
function tacticalHeader(key,label,attributes=''){return sortHeader(key,label,attributes,tacticalSort,'tactical-sort');}
function sortHeader(key,label,attributes,sort,name){
 const direction=sort?.key===key?sort.direction:0;
 return `<th ${attributes} aria-sort="${direction?direction>0?'ascending':'descending':'none'}"><button type="button" class="sort-header" data-${name}="${key}">${label}<span aria-hidden="true">${direction?direction>0?'▲':'▼':'↕'}</span></button></th>`;
}

// Matches done against the total.
function jobProgress(job){
 const count=value=>Number(value).toLocaleString('en-US');
 return `${count(job.completed)} / ${count(job.total)}`;
}

function tacticalReport(job){
 const format=(value,decimals=2)=>value==null?'—':value.toFixed(decimals);
 const percent=value=>value==null?'—':format(value*100,1)+'%';
 const delta=(value,scale=1)=>value==null?'—':(value>0?'+':'')+format(value*scale,scale===100?1:2);
 const rows=sortTacticalRows((job.tactical_report||[]).slice().sort((a,b)=>
  a.phase-b.phase||(a.slot??-1)-(b.slot??-1)||a.group.localeCompare(b.group)||
  (b.validation.pairs>0)-(a.validation.pairs>0)||
  (b.validation.win_rate??b.exploration.win_rate??-1)-(a.validation.win_rate??a.exploration.win_rate??-1)));
 const cells=(row,sample)=>{
  const total=job.tactical_screen[sample+'_seeds'].length;
  const metric=row[sample];
  const uncertain=metric.win_error==null||Math.abs(metric.win_delta)<=metric.win_error;
  return `<td>${metric.pairs?percent(metric.win_rate):'—'}<small>${metric.pairs?metric.pairs+' 对 · '+metric.seeds+'/'+total+' 种子':''}</small></td>
  <td>${delta(metric.win_delta,100)}${metric.win_delta==null?'':' pp'}<small>${metric.pairs?'原方案 '+percent(metric.baseline_win_rate):''}</small><small>${metric.pairs&&uncertain?'差异未明':''}</small></td>
  <td>${format(metric.points)}</td><td>${delta(metric.xg_delta)}</td>`;
 };
 return `<section class="card match-statistics tactical-lab-results"><div class="card-head"><h3>${tacticalLabNames[job.tactical_screen.kind]}</h3></div>
 <div class="card-body"><p>${job.completed} / ${job.total} 场</p>${labConditionsSummary(job.tactical_screen)}${labLeftOut(job.tactical_screen)}<div class="table-scroll"><table>
 <thead><tr>${tacticalHeader('option','位置与选项','rowspan="2"')}<th colspan="4">探索</th><th colspan="4">独立复测</th>${matchupGroup(job.tactical_screen)}</tr>
 <tr>${['exploration','validation'].map(sample=>tacticalColumns.map(([field,label])=>tacticalHeader(sample+'.'+field,label)).join('')).join('')}${matchupHeaders(job.tactical_screen)}</tr></thead>
 <tbody>${rows.map(row=>`<tr><td><small>${row.phase?'无球':'有球'}${row.position&&job.tactical_screen.kind!=='position'?' · '+esc(desktopPositionNames[row.position]):''}
 ${row.player?` · <span translate="no">${esc(row.player)}</span>`:''}</small><b>${esc(optionTitle(row,job.tactical_screen.kind))}</b>
 ${row.baseline_option?`<small>原方案 · ${esc(baselineTitle(row))}</small>`:''}
 ${row.adjustments.length?`<small>恢复角色预设 · ${row.adjustments.map(esc).join('、')}</small>`:''}</td>
 ${cells(row,'exploration')}${cells(row,'validation')}${matchupCells(row,job.tactical_screen)}</tr>`).join('')}</tbody></table></div></div></section>`;
}

document.addEventListener('click',event=>{
 const button=event.target.closest?.('[data-tactical-sort]');
 if(!button||!selectedJob?.tactical_screen)return;
 const key=button.dataset.tacticalSort,section=button.closest('.tactical-lab-results'),left=section.querySelector('.table-scroll').scrollLeft;
 tacticalSort=nextTacticalSort(key);
 section.outerHTML=tacticalReport(selectedJob);
 $('.tactical-lab-results .table-scroll').scrollLeft=left;
 $(`[data-tactical-sort="${key}"]`).focus({preventScroll:true});
});

const tacticalResultsPrevious=resultsView;
resultsView=function(){
 const html=tacticalResultsPrevious();
 if(!selectedJob?.tactical_screen)return html;
 // Settings and progress come first, then the results table.
 const report=tacticalReport(selectedJob),marker='<!--after-batch-status-->';
 return html.includes(marker)?html.replace(marker,()=>report):report+html;
};
const tacticalBindPrevious=bind;
bind=function(){
 tacticalBindPrevious();
 const button=$('#run-attribute-screen');
 if(button){if(button.textContent!=='实验室')button.textContent='实验室';button.onclick=()=>openTacticalLab();}
};
