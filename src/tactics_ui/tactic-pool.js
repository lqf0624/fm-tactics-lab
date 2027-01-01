'use strict';
const poolDefaults=()=>({profile:'away-tactic-pool-v1',enabled:false,entries:[]});
function poolData(){
 const pool=state.away_tactic_pool??=poolDefaults();
 pool.entries??=[];delete pool.uniform;
 return pool;
}
const poolTotal=pool=>pool.entries.reduce((n,e)=>n+(e.weight||1),0);
// Same rule as allocate() on the server: largest remainder, ties to the earlier tactic.
function poolAllocate(weights,total){
 const whole=weights.reduce((sum,weight)=>sum+weight,0);
 const counts=weights.map(weight=>Math.floor(weight*total/whole));
 const order=weights.map((_,index)=>index).sort((a,b)=>weights[b]*total%whole-weights[a]*total%whole||a-b);
 order.slice(0,total-counts.reduce((sum,count)=>sum+count,0)).forEach(index=>counts[index]++);
 return counts;
}
// Matches each tactic gets in the next run; every quality, both venues and both A/B tactics face the same one.
function poolCounts(){
 const input=$('#count'),entries=poolData().entries;
 if(!entries.length||input.value===''||!input.checkValidity())return null;
 const each=($('#run-venues').value?2:1)*($('#compare').checked?2:1)*(runQualities().length||1);
 return poolAllocate(entries.map(entry=>entry.weight||1),Number(input.value)).map(count=>count*each);
}
function showPoolCounts(){
 if(!state)return;
 const counts=poolCounts(),entries=poolData().entries;
 randomManage.textContent=`对手战术（${entries.length}）`+(counts&&counts.length<=6?`：${counts.join(' · ')} 场`:'');
 $$('[data-pool-count]').forEach(cell=>cell.textContent=counts?counts[+cell.dataset.poolCount]:'—');
 const note=$('[data-pool-left-out]');
 if(!note)return;
 const left=counts?counts.filter(count=>!count).length:0;
 note.hidden=!left;
 note.textContent=left?`${left} 套战术的场数取整后为 0，本次不会上场。`:'';
}
async function poolSave(){
 try{state=(await api('/api/validate',clone(state))).scenario;save()}
 catch(e){toast('对手战术组合保存失败：'+e.message)}
 render();
}
function poolEmpty(){
 return `<div class="empty"><div class="symbol">⇄</div><h2>对手战术组合中还没有战术</h2><p>导入本机 FMF，或在存档战术页加入联赛战术。</p></div>`;
}
function poolTable(pool,total){
 const rows=pool.entries.map((entry,index)=>{
  const weight=entry.weight||1;
  return `<tr><td><span title="${esc(entry.tactic?.tactic_name||entry.name)}">${esc(entry.name)}</span></td><td><input type="number" min="1" max="1000" step="1" value="${weight}" data-pool-weight="${index}" aria-label="比例"></td><td class="count">${total?pct(weight/total):'0%'}</td><td class="count" data-pool-count="${index}"></td><td><button type="button" class="button small ghost" data-pool-remove="${index}">删除</button></td></tr>`;
 }).join('');
 return `<div class="table-scroll"><table class="pool-table"><thead><tr><th>战术</th><th>比例</th><th>实际占比</th><th>场数</th><th>删除</th></tr></thead><tbody>${rows}</tbody></table></div><p class="tiny muted">对手球员完全相同，CA ${catalog.lab_matchups[0].tested_ca}，或按球队实力设定。</p><p class="notice" data-pool-left-out role="status" hidden></p>`;
}
function randomOptionsView(){
 const pool=poolData(),total=poolTotal(pool);
 return `<div class="card"><div class="card-head pool-head"><div class="save-team-controls"><h2>对手战术组合</h2><span class="tag">${pool.entries.length} 套</span><button id="random-options-close" class="button small ghost" type="button">收起设置</button></div><div class="save-team-controls"><button type="button" id="pool-import-fmf" class="button small primary">导入 FMF</button><button type="button" id="pool-import-save" class="button small">前往存档战术页面</button><input id="pool-import-file" type="file" accept=".fmf" multiple hidden></div></div><div class="card-body">${pool.entries.length?poolTable(pool,total):poolEmpty()}</div></div>`;
}
// Adds FMF files to the pool on the board; shared by the opponent mix menu and the lab.
async function importPoolFiles(files){
 const failures=[];let imported=0;
 for(const file of files){
  if(!/\.fmf$/i.test(file.name)){failures.push(file.name+'：请选择战术 FMF 文件');continue}
  if(file.size>4*1024*1024){failures.push(file.name+'：文件超过 4 MB');continue}
  try{
   const bytes=new Uint8Array(await file.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
   const result=await api('/api/pool/import-fmf',{scenario:clone(state),file_base64:btoa(binary),name:file.name.replace(/\.fmf$/i,'').trim().slice(0,80)});
   state=result.scenario;save();imported++;
  }catch(e){failures.push(file.name+'：'+e.message)}
 }
 return {imported,failures};
}
async function poolImportFiles(event){
 const files=[...event.target.files];if(!files.length)return;
 const button=$('#pool-import-fmf');if(button){button.disabled=true;button.textContent='正在导入…'}
 const {imported,failures}=await importPoolFiles(files);
 if(imported&&randomSelectionPending){poolData().enabled=true;randomSelectionPending=false;save()}
 event.target.value='';
 render();
 toast(imported?`已导入 ${imported} 套战术`+(failures.length?`，${failures.length} 个失败`:''):'没有导入成功');
 if(failures.length)setTimeout(()=>toast(failures[0]),1200);
}
function bindPool(){
 if(randomOptions.hidden)return;
 if($('#random-options-close'))$('#random-options-close').onclick=()=>{randomOptionsOpen=false;syncRandomMode()};
 if($('#pool-import-save'))$('#pool-import-save').onclick=()=>{randomOptionsOpen=false;view='library';render()};
 if($('#pool-import-fmf'))$('#pool-import-fmf').onclick=()=>$('#pool-import-file').click();
 if($('#pool-import-file'))$('#pool-import-file').onchange=poolImportFiles;
 $$('[data-pool-weight]').forEach(input=>input.onchange=()=>{
  const weight=Number(input.value),entry=poolData().entries[+input.dataset.poolWeight];
  if(!Number.isInteger(weight)||weight<1||weight>1000){toast('比例须为 1–1000 的整数');render();return}
  entry.weight=weight;poolSave();
 });
 $$('[data-pool-remove]').forEach(button=>button.onclick=()=>{
  const pool=poolData();pool.entries.splice(+button.dataset.poolRemove,1);
  if(!pool.entries.length)pool.enabled=false;
  poolSave();
 });
}
let randomOptionsOpen=false,randomSelectionPending=false;
const randomOptions=document.createElement('section');
randomOptions.id='random-options';randomOptions.className='random-options';randomOptions.hidden=true;
randomOptions.setAttribute('aria-label','对手战术组合设置');
$('.runbar').before(randomOptions);
const randomModeLabel=document.createElement('label');randomModeLabel.className='compare-toggle';
randomModeLabel.title='把比赛场数分给多套对手战术。';
randomModeLabel.innerHTML='<input id="random-mode" type="checkbox" aria-controls="random-options">对手战术组合';
$('#quick-score-mode').closest('label').after(randomModeLabel);
const randomManage=document.createElement('button');randomManage.id='random-manage';randomManage.type='button';randomManage.className='button small';randomManage.hidden=true;
randomManage.setAttribute('aria-controls','random-options');
randomModeLabel.after(randomManage);
randomManage.onclick=()=>{randomOptionsOpen=!randomOptionsOpen;syncRandomMode()};
function syncRandomMode(){
 const input=$('#random-mode');if(!input)return;
 const locked=saveMode==='save',pool=state?poolData():poolDefaults();
 if(locked)randomSelectionPending=false;
 const enabled=!locked&&(pool.enabled||randomSelectionPending);
 randomModeLabel.hidden=locked;input.disabled=locked;input.checked=enabled;
 randomManage.hidden=!enabled;
 randomOptions.hidden=!enabled||!randomOptionsOpen;
 randomManage.setAttribute('aria-expanded',String(!randomOptions.hidden));
 input.setAttribute('aria-expanded',String(!randomOptions.hidden));
 if(!randomOptions.hidden){randomOptions.innerHTML=randomOptionsView();bindPool()}
 showPoolCounts();
}
$('#random-mode').onchange=()=>{
 const input=$('#random-mode');
 if(saveMode==='save'){input.checked=false;return}
 const pool=poolData();
 randomSelectionPending=input.checked&&!pool.entries.length;
 pool.enabled=input.checked&&pool.entries.length>0;
 randomOptionsOpen=input.checked;
 poolSave();
};
$('#count').addEventListener('input',showPoolCounts);
['#compare','#run-venues','#run-matchup-list'].forEach(id=>$(id).addEventListener('change',showPoolCounts));
const poolBindPrevious=bind;
let poolView=null;
bind=function(){
 // The panel floats over the page: arriving at the results closes it, so it never covers them unasked.
 if(view!==poolView){if(view==='results')randomOptionsOpen=false;poolView=view;}
 poolBindPrevious();syncRandomMode();
};
const runBeforePool=$('#run').onclick;
$('#run').onclick=async function(event){
  if(saveMode!=='save'&&randomSelectionPending){
   randomOptionsOpen=true;syncRandomMode();toast('请先添加对手战术');return;
  }
  return runBeforePool.call(this,event);
};

// Opponents and team quality, shared by the lab dialogs.
const labMatchupNames={underdog:'劣势',even:'势均力敌',favourite:'优势'};
const labMatchupLabel=row=>`${labMatchupNames[row.id]}：CA ${row.tested_ca} 对 ${row.opponent_ca}`;
function labConditions(root,{career,side:testedSide,onChange,onEdit=()=>{}}){
 const chosen=new Set(['current']);
 root.innerHTML=`${career?'':`<fieldset class="attribute-slot-picker lab-opponents"><legend>对手战术</legend>
 <div class="save-team-controls"><span class="tag" data-cond-count role="status"></span><button type="button" class="button small" data-cond-all>全选</button><button type="button" class="button small" data-cond-none>全不选</button><button type="button" class="button small primary" data-cond-import>导入 FMF</button><input type="file" accept=".fmf" multiple hidden data-cond-file></div>
 <div class="lab-opponent-list" data-cond-list></div><p class="tiny muted" data-cond-status role="status"></p></fieldset>`}
 <fieldset class="attribute-slot-picker lab-teams"><legend>球队实力</legend>
 <label class="attribute-slot-all"><input type="checkbox" data-cond-teams ${career?'':'checked'}>自动设置双方球队</label>
 <p class="tiny muted">双方按所选对阵使用标准球员。您的球队不会改变。</p>
 <div class="lab-matchups" role="group" aria-label="实力对阵（被测球队在前）">${catalog.lab_matchups.map(row=>`<label class="attribute-slot-option"><input type="checkbox" data-cond-matchup="${row.id}" ${row.id==='even'?'checked':''}><span>${labMatchupLabel(row)}</span></label>`).join('')}</div>
 <p class="tiny muted" data-cond-note></p></fieldset>`;
 const get=name=>root.querySelector(`[data-cond-${name}]`),matchups=()=>[...root.querySelectorAll('[data-cond-matchup]:checked')].map(input=>input.dataset.condMatchup);
 const entries=()=>state.away_tactic_pool?.entries||[];
 function showCount(){get('count').textContent=`已选 ${chosen.size} / ${entries().length+1} 套`;}
 function drawOpponents(){
  if(career)return;
  const opponent=state.teams[1-testedSide()];
  const row=(key,name,note='')=>`<label class="attribute-slot-option"><input type="checkbox" data-cond-opponent="${key}" ${chosen.has(key)?'checked':''}><span><span translate="no">${esc(name)}</span>${note?`<small>${note}</small>`:''}</span></label>`;
  get('list').innerHTML=row('current',opponent.tactic_name||FM27I18n.translate('未命名战术'),'当前对手')+entries().map((entry,index)=>row(index,entry.name)).join('');
  root.querySelectorAll('[data-cond-opponent]').forEach(input=>input.onchange=()=>{
   const key=input.dataset.condOpponent==='current'?'current':Number(input.dataset.condOpponent);
   input.checked?chosen.add(key):chosen.delete(key);showCount();onChange();
  });
  showCount();
 }
 function drawTeams(){
  const automatic=get('teams').checked;
  root.querySelectorAll('[data-cond-matchup]').forEach(input=>input.disabled=!automatic);
  get('note').textContent=automatic?'被测球队在前。':'使用编辑后的球队，并修正位置熟练度。';
 }
 get('teams').onchange=()=>{drawTeams();onChange();};
 root.querySelectorAll('[data-cond-matchup]').forEach(input=>input.onchange=()=>onChange());
 if(!career){
  const selectAll=on=>{chosen.clear();if(on)['current',...entries().keys()].forEach(key=>chosen.add(key));drawOpponents();onChange();};
  get('all').onclick=()=>selectAll(true);get('none').onclick=()=>selectAll(false);
  get('import').onclick=()=>get('file').click();
  get('file').onchange=async event=>{
   const files=[...event.target.files];if(!files.length)return;
   const before=entries().length,button=get('import');
   button.disabled=true;get('status').textContent='正在导入…';
   const {imported,failures}=await importPoolFiles(files);
   event.target.value='';
   for(let index=before;index<entries().length;index++)chosen.add(index);
   syncRandomMode();
   if(!root.isConnected)return;
   button.disabled=false;
   get('status').textContent=[`已导入 ${imported} 套战术`,...failures].join('；');
   onEdit();drawOpponents();onChange();
  };
 }
 drawOpponents();drawTeams();
 return {redraw:drawOpponents,
  // What was chosen here, to put back when a lab dialog opens again. Team quality is not carried between career and free play.
  choices:()=>({career,automatic:get('teams').checked,matchups:matchups(),opponents:[...chosen]}),
  restore(saved){
   if(saved.career===career){
    get('teams').checked=saved.automatic;
    root.querySelectorAll('[data-cond-matchup]').forEach(input=>input.checked=saved.matchups.includes(input.dataset.condMatchup));
   }
   if(!career&&!saved.career){chosen.clear();saved.opponents.filter(key=>key==='current'||key<entries().length).forEach(key=>chosen.add(key));}
   drawOpponents();drawTeams();
  },
  payload:()=>({players:get('teams').checked?'automatic':'edited',matchups:matchups(),...(career?{}:{opponents:[...chosen].sort((a,b)=>(a==='current'?-1:a)-(b==='current'?-1:b))})}),
  // Players each team keeps in the experiment, starters always among them.
  squadSize:(teams,s,both)=>{
   const sizes=teams.map(t=>t.roster_size||t.players.length);
   return get('teams').checked?Math.min(...sizes):both?Math.min(sizes[s],catalog.lab_venue_squad):sizes[s];
  },
  squadNote:(teams,both)=>!get('teams').checked&&both&&teams.some(t=>(t.roster_size||t.players.length)>catalog.lab_venue_squad)?`主客场各测：每队 ${catalog.lab_venue_squad} 人`:'',
  matchupCount:()=>get('teams').checked?matchups().length:1,opponentCount:()=>chosen.size,
  problem:()=>!career&&!chosen.size?'请选择至少一套对手战术':get('teams').checked&&!matchups().length?'请至少选择一种实力对阵':''};
}
const labOpponentName=name=>name==='当前对手'?name:`<span translate="no">${esc(name)}</span>`;
function labConditionsSummary(settings){
 const separator=window.FM27I18n.language==='en'?', ':'、';
 const names=settings.opponent_names||[...new Set((settings.contexts||settings.cases.flatMap(row=>row.entries||[])).map(row=>row.opponent))];
 const lines=[`<b>对手（${names.length}）：</b> ${names.map(labOpponentName).join(separator)}`];
 if(settings.matchups?.length)lines.push(`<b>对阵：</b> ${settings.matchups.map(row=>`<span>${labMatchupLabel(row)}</span>`).join(separator)}`);
 if(settings.players)lines.push(settings.players==='automatic'?'自动设置双方球队':'使用编辑后的球队');
 if(settings.home_away!=null)lines.push(settings.home_away?'主客场各测':'只测一个场地');
 return `<ul class="lab-conditions-summary">${lines.map(line=>`<li>${line}</li>`).join('')}</ul>`;
}
const updateRandomPosition=()=>document.documentElement.style.setProperty('--runbar-height',$('.runbar').getBoundingClientRect().height+'px');
new ResizeObserver(updateRandomPosition).observe($('.runbar'));
updateRandomPosition();
