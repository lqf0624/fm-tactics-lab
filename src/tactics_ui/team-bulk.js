'use strict';
const teamBulkValues = [15, 15], teamBulkUndo = [null, null];
const teamBulkPositions = [7, 7], teamBulkPositionValues = [15, 15];
const teamBulkPersonality = ['professionalism','loyalty','sportsmanship','temperament','pressure','ambition','adaptability'];
const teamBulkPositionOptions = () => catalog.attributes.filter(a=>a.position&&a.name!=='UnusedSweeper');

const teamBulkPlayersPrevious = playersView;
playersView = function(){
 if(teamBulkUndo[side] && teamBulkUndo[side].owner!==team())teamBulkUndo[side]=null;
 const controls = `<section class="team-bulk-controls" aria-label="本队全员批量编辑"><div><h3>${esc(team().name)} · 全员批量编辑</h3><p class="tiny muted">应用于全队，包括替补。</p></div><div class="team-bulk-actions"><label class="field"><span>全属性显示值（1–20）</span><input id="team-all-attributes-value" type="number" min="1" max="20" step="0.2" value="${teamBulkValues[side]}" aria-label="本队全属性目标值"></label><button id="team-all-attributes" class="button">全员全属性设为指定值</button></div><div class="team-bulk-actions"><button id="team-familiarity" class="button">设好本队全部位置熟练度</button>${editableTeamSides().length>1?`<button id="team-familiarity-both" class="button">设好两队全部位置熟练度</button>`:''}<span class="tiny muted">外场球员：所有外场位置 20，门将 1。门将：门将 20，其他位置 1。</span></div><div class="team-bulk-actions"><label class="field"><span>要修改熟练度的位置</span>${select(teamBulkPositionOptions().map(a=>({id:a.id,label:a.label+' · '+a.name})),teamBulkPositions[side],'id="team-position" aria-label="熟练度目标位置"')}</label><label class="field"><span>位置熟练度（0–20 整数）</span><input id="team-position-value" type="number" min="0" max="20" step="1" value="${teamBulkPositionValues[side]}" aria-label="位置熟练度目标值"></label><button id="team-position-apply" class="button">设置该位置熟练度</button><button id="team-bulk-undo" class="button ghost" ${teamBulkUndo[side]?'':'disabled'}>撤销本队上次批量修改</button></div><p class="tiny muted">CA 不会改变。</p></section>`;
 return teamBulkPlayersPrevious().replace('<div class="player-summary">', controls+'<div class="player-summary">');
};

function teamBulkRoster(t){if(t.squad&&typeof syncSquadFromMatch==='function')syncSquadFromMatch(t);return t.squad||t.players;}
const teamPlayerKey=p=>p.source_uid??p.native_id;
// Substitutes are judged on their unedited familiarity where it is known: a bulk
// edit can have given everyone the same goalkeeper value.
function teamGoalkeepers(t,roster){
 const starters=t.lineup.map(i=>teamPlayerKey(t.players[i])),keepers=new Set([starters[0]]),spare=[];
 for(const p of roster){
  if(starters.includes(teamPlayerKey(p)))continue;
  const native=p.source_uid==null&&defaults.teams.flatMap(d=>d.players).find(d=>d.native_id===p.native_id);
  const original=p.initial_attributes||native?.attributes,source=original||p.attributes,lead=source[0]-Math.max(...source.slice(1,15));
  if(lead>0)keepers.add(teamPlayerKey(p));
  else if(!original&&source[0]>=10)spare.push([lead,teamPlayerKey(p)]);
 }
 if(keepers.size===1&&spare.length)keepers.add(spare.sort((a,b)=>b[0]-a[0])[0][1]);
 return keepers;
}
function rememberTeamBulk(s,t,roster,kind,ids){
 teamBulkUndo[s]={owner:t,kind,ids,players:roster.map(p=>({native_id:teamPlayerKey(p),attributes:ids.map(id=>p.attributes[id]),personality:kind==='attributes'?Object.fromEntries(teamBulkPersonality.map(k=>[k,{present:Object.hasOwn(p.native_profile||{},k),value:p.native_profile?.[k]}])):null}))};
}
// The game does not use the sweeper position; real players have 1 there.
const fullFamiliarity=(id,keeper)=>id!==1&&(id===0)===keeper?20:1;
function setTeamFamiliarity(sides){
 const ids=Array.from({length:15},(_,id)=>id);
 for(const s of sides){
  const t=state.teams[s],roster=teamBulkRoster(t),keepers=teamGoalkeepers(t,roster);
  rememberTeamBulk(s,t,roster,'position',ids);
  for(const p of roster){const keeper=keepers.has(teamPlayerKey(p));for(const id of ids)p.attributes[id]=fullFamiliarity(id,keeper);}
  if(t.squad)syncMatchFromSquad(t);
 }
 save();render();toast(sides.length>1?'已设好两队全部位置熟练度':'已设好本队全部位置熟练度');
}

// Goalkeeper familiarity makes an outfield player far worse.
function keeperFamiliarityStarters(scenarios){
 const found=new Set();
 // Opponents of a mix get automatic players when the run starts.
 const mixed=scenarios[0].away_tactic_pool?.enabled;
 for(const scenario of scenarios)scenario.teams.slice(0,mixed?1:2).forEach(t=>{
  t.lineup.slice(1).forEach(i=>{if(t.players[i].attributes[0]>=10)found.add(t.players[i]);});
 });
 return [...found];
}
function fixKeeperFamiliarity(){
 for(const p of keeperFamiliarityStarters([state,...(reference?[reference]:[])]))p.attributes[0]=1;
 save();if(reference)storeComparisonReference();
}
function confirmKeeperFamiliarity(){
 const count=keeperFamiliarityStarters([state,...($('#compare').checked&&reference?[reference]:[])]).length;
 if(saveMode==='save'||!count)return Promise.resolve(true);
 return new Promise(resolve=>{
  const dialog=document.createElement('dialog');dialog.className='save-dialog keeper-familiarity-dialog';
  dialog.setAttribute('aria-labelledby','keeper-familiarity-title');
  dialog.innerHTML=`<h2 id="keeper-familiarity-title">外场球员的门将熟练度过高</h2><p>${count} 名外场首发的门将熟练度不低于 10，表现会明显变差。</p>
  <div class="dialog-actions"><button type="button" class="button" value="cancel">取消</button><button type="button" class="button" value="keep">不修正，直接运行</button><button type="button" class="button primary" value="fix">修正并运行</button></div>`;
  const finish=choice=>{dialog.close();dialog.remove();if(choice==='fix'){fixKeeperFamiliarity();render();}resolve(choice!=='cancel');};
  dialog.querySelectorAll('button').forEach(button=>button.onclick=()=>finish(button.value));
  dialog.oncancel=event=>{event.preventDefault();finish('cancel');};
  document.body.append(dialog);dialog.showModal();dialog.querySelector('[value=fix]').focus();
 });
}

function applyTeamBulk(kind, value, position){
 if(kind!=='attributes' && kind!=='position')throw Error('未知批量编辑操作');
 if(kind==='attributes' && (!Number.isFinite(value)||value<1||value>20)){
  toast('全属性显示值必须在 1–20 之间');return false;
 }
 const selected=teamBulkPositionOptions().find(a=>a.id===position);
 if(kind==='position'&&(!selected||!Number.isInteger(value)||value<0||value>20)){
  toast('请选择有效位置，并输入 0–20 之间的整数熟练度');return false;
 }
 const ids=kind==='position'?[selected.id]:catalog.attributes.filter(a=>!a.position).map(a=>a.id);
 const t=team(),everyone=teamBulkRoster(t),keepers=kind==='position'?teamGoalkeepers(t,everyone):null;
 const roster=keepers?everyone.filter(p=>keepers.has(teamPlayerKey(p))===(position===0)):everyone;
 rememberTeamBulk(side,t,everyone,kind,ids);
 for(const p of roster){
  for(const id of ids)p.attributes[id]=kind==='position'?value:Math.round(value*5);
  if(kind==='attributes'){
   p.native_profile??={};
   for(const key of teamBulkPersonality)p.native_profile[key]=Math.round(value);
  }
 }
 if(kind==='attributes')teamBulkValues[side]=value;
 else{teamBulkPositions[side]=position;teamBulkPositionValues[side]=value;}
 if(t.squad)syncMatchFromSquad(t);
 save();render();toast(`${t.name}：已将 ${roster.length} ${kind!=='position'?`名球员全属性设为`:`${position===0?'名门将':'名外场球员'}的${selected.label}熟练度设为`} ${value}`);
 return true;
}

function undoTeamBulk(){
 const before=teamBulkUndo[side],t=team();if(!before)return;const roster=teamBulkRoster(t);
 if(before.owner!==t||roster.length!==before.players.length||roster.some((p,i)=>(p.source_uid??p.native_id)!==before.players[i].native_id)){
  teamBulkUndo[side]=null;render();toast('名单已变化，无法应用上次批量修改的撤销记录');return;
 }
 roster.forEach((p,i)=>{
  const old=before.players[i];before.ids.forEach((id,j)=>p.attributes[id]=old.attributes[j]);
  if(old.personality)for(const [key,entry]of Object.entries(old.personality)){
   if(entry.present)p.native_profile[key]=entry.value;else delete p.native_profile[key];
  }
 });
 teamBulkUndo[side]=null;if(t.squad)syncMatchFromSquad(t);save();render();toast('已撤销本队上次批量修改');
}

const teamBulkBindPrevious=bind;
bind=function(){
 teamBulkBindPrevious();if(view!=='players')return;
 $('#team-all-attributes').onclick=()=>applyTeamBulk('attributes',Number($('#team-all-attributes-value').value));
 $('#team-position').onchange=e=>teamBulkPositions[side]=Number(e.target.value);
 $('#team-position-apply').onclick=()=>applyTeamBulk('position',$('#team-position-value').value.trim()===''?NaN:Number($('#team-position-value').value),Number($('#team-position').value));
 $('#team-familiarity').onclick=()=>setTeamFamiliarity([side]);
 if($('#team-familiarity-both'))$('#team-familiarity-both').onclick=()=>setTeamFamiliarity(editableTeamSides());
 $('#team-bulk-undo').onclick=undoTeamBulk;
};
