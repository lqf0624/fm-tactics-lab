'use strict';
const formatDuration=s=>s==null?'估算中':s<60?`${Math.round(s)} 秒`:`${Math.floor(s/60)} 分 ${Math.round(s%60)} 秒`;
const batchResultsView=resultsView,batchBind=bind;
resultsView=function(){
 const html=batchResultsView(),j=selectedJob;if(!j?.batch_schema)return html;
 const resumable=['cancelled','error','interrupted'].includes(j.status)&&j.completed<j.total&&!j.earlier_version;
 const busy=['queued','running'].includes(j.status),active=[...(j.active||[])].sort((a,b)=>a.seed-b.seed||a.variant.localeCompare(b.variant));
 // One row per match in play, in a box whose height depends only on the worker count, so the page does not move as matches change.
 const rows=active.map((a,index)=>`<tr><td>${index+1}</td><td>${a.seed} · ${esc(scenarioLabel(a.variant,j))}${a.attempt>1?' · 重试':''}</td>${matchTactics(j,a.variant,a.tactic_pool_entry).map(cell=>`<td>${cell}</td>`).join('')}</tr>`).join('');
 const playing=busy?`<details class="batch-active" data-fold-key="batch-active"><summary>进行中的比赛（${active.length}）</summary><div class="batch-active-rows" style="height:${27*(Math.min(Math.max(j.workers||1,active.length),8)+1)}px"><table><thead><tr><th class="batch-row">#</th><th>种子 / 方案</th><th>主队战术</th><th>客队战术</th></tr></thead><tbody>${rows}</tbody></table></div></details>`:'';
 const about=`${isComparison(j)?'同种子分别运行对照战术与本次战术':'单战术模拟，仅运行本次战术'}${['reused_native_worker','reused_execution_worker','reused_pool_execution_worker'].includes(j.runtime_mode)?'':j.experiment_type==='setpiece_episode'?'；定位球片段使用独立宿主':'；该记录使用逐场宿主'}。`;
 const duties=unknownDuty(j.duty_unknown||[])+(j.duty_missing?'<p class="notice">此实验改变的角色在比赛中没有职责值，结果不适用于职责正确的同一战术。</p>':'');
 return duties+`<div class="card batch-status"><div class="card-head"><div><h3>批量推演 · ${j.workers} 路并行 · ${j.event_details===false?'快速模式':'完整模式'}</h3><div class="subtitle">已完成 ${jobProgress(j)} 场 · 失败 ${j.failures?.length||0} 场${j.start_retries?` · 重试启动 ${j.start_retries} 次`:''}${j.resume_check&&j.resume_check.done<j.resume_check.total&&['queued','running'].includes(j.status)?` · 正在核对已完成比赛：${Number(j.resume_check.done).toLocaleString('en-US')} / ${Number(j.resume_check.total).toLocaleString('en-US')}`:''} · ${j.matches_per_minute||0} 场/分钟</div></div><div>${resumable?'<button id="batch-resume" class="button primary">继续未完成场次</button>':''} <button id="batch-csv" class="button">导出逐场 CSV</button></div></div><div class="card-body tiny">累计用时 ${formatDuration(j.elapsed_seconds)} · ${j.status==='complete'?'全部完成':['queued','running'].includes(j.status)?`预计剩余 ${formatDuration(j.eta_seconds)}`:'已停止'}${playing}<details class="batch-about" data-fold-key="batch-about"><summary>关于本次运行</summary>${about}</details></div></div><!--after-batch-status-->${html}`;
};
bind=function(){
 batchBind();
 if($('#batch-resume'))$('#batch-resume').onclick=async event=>{const button=event.currentTarget;button.disabled=true;toast('正在准备继续实验');try{const response=await api('/api/resume',{id:selectedJob.id,workers:Number($('#workers').value)});activeJob=response.id;await poll()}catch(e){button.disabled=false;toast(e.message)}};
 $$('[data-retest]').forEach(button=>{
  button.disabled=!!activeJob;
  button.onclick=async()=>{
   const job=selectedJob,run=job.runs[Number(button.dataset.retest)],fixture=job.schedule[run.variant];
   const input=prompt(fixture.opponent+' · '+(fixture.venue==='H'?'主场':'客场')+' · 复测场数（1–100）','10');
   if(input===null)return;
   const count=Number(input);
   if(!Number.isInteger(count)||count<1||count>100)return toast('请输入有效的复测场数');
   button.disabled=true;
   try{
    const result=await api('/api/jobs/retest',{id:job.id,variant:run.variant,count,workers:Number($('#workers').value)});
    activeJob=result.id;polledJob=null;selectedJob=null;await poll();
   }catch(e){button.disabled=false;showActionError('复测失败',e.message);}
  };
 });
 if($('#batch-csv'))$('#batch-csv').onclick=()=>{
  const header=['模式','方案','种子','主队进球','客队进球','耗时秒','尝试次数','日志'],rows=selectedJob.runs.map(r=>[selectedJob.event_details===false?'快速（仅比分/统计）':'完整',variantLabel(r.variant),r.seed,...r.result.score,r.elapsed_seconds??'',r.attempts??1,r.log]);
  const csv='\ufeff'+[header,...rows].map(row=>row.map(v=>'"'+FM27I18n.translate(String(v)).replaceAll('"','""')+'"').join(',')).join('\r\n');
  const url=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'})),a=document.createElement('a');a.href=url;a.download=`FM27-${selectedJob.id}.csv`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
 };
};
api('/api/status').then(status=>{
 const limits=status.batch,element=$('#workers'),saved=Number(localStorage.getItem('fm27-workers'));
 element.max=limits.maximum;element.value=Number.isInteger(saved)&&saved>=1&&saved<=limits.maximum?saved:limits.recommended;
 element.title=`建议 ${limits.recommended} 路；可自行设置 1–${limits.maximum} 路，高并行会增加内存和处理器占用`;
 element.onchange=()=>{
  if(!element.checkValidity()){element.reportValidity();return}
  const value=Number(element.value);localStorage.setItem('fm27-workers',String(value));
  if(value>limits.recommended)toast('并行数高于推荐值，请留意内存和处理器占用');
 };
}).catch(e=>toast(e.message));

const workerMode=$('#worker-mode'),workerBudget=$('#worker-budget');
workerMode.value=localStorage.getItem('fm27-worker-mode')==='auto'?'auto':'manual';
workerBudget.value=localStorage.getItem('fm27-worker-budget')||'';
function showWorkerMode(){
 const auto=workerMode.value==='auto';
 $('#worker-count-label').hidden=auto;
 $('#workers').disabled=auto;
 $('#worker-budget-label').hidden=!auto;
 workerBudget.disabled=!auto;
}
workerMode.onchange=()=>{
 localStorage.setItem('fm27-worker-mode',workerMode.value);
 showWorkerMode();
};
workerBudget.onchange=()=>{
 if(workerBudget.checkValidity())localStorage.setItem('fm27-worker-budget',workerBudget.value);
};
showWorkerMode();

function workerOptions(){
 if(workerMode.value!=='auto')return {worker_mode:'manual'};
 if(!workerBudget.checkValidity())throw Error('并行内存预算须为 1–1024 GiB 的整数');
 return {worker_mode:'auto',worker_memory_limit_gib:workerBudget.value?Number(workerBudget.value):null};
}
const apiBeforeWorkers=api;
const workerEndpoints=new Set(['/api/run','/api/save/run','/api/run-episodes',
 '/api/run-attribute-screen','/api/run-tactical-screen','/api/resume','/api/jobs/retest','/api/jobs/best-more']);
api=async function(url,data){
 if(data&&workerEndpoints.has(url))data={...data,...workerOptions()};
 return apiBeforeWorkers(url,data);
};

const quickModeLabel=document.createElement('label');quickModeLabel.className='compare-toggle';
quickModeLabel.title='整场比赛仅采集比分和球队统计；不采集或校验射手、助攻、红黄牌明细。定位球片段仍使用完整模式。仅影响新任务。';
quickModeLabel.innerHTML='<input id="quick-score-mode" type="checkbox">快速模式（仅比分/统计）';
$('#run').before(quickModeLabel);
const telemetryLabel=document.createElement('label');
telemetryLabel.className='compare-toggle';
telemetryLabel.hidden=true;
telemetryLabel.innerHTML='<input id="event-telemetry" type="checkbox">导出逐事件日志';
$('#run').before(telemetryLabel);
const telemetryToggle=$('#event-telemetry');
function updateTelemetryAvailability(available){
 telemetryLabel.hidden=!available;
 telemetryToggle.disabled=!available||$('#quick-score-mode').checked;
}
$('#quick-score-mode').addEventListener('change',()=>updateTelemetryAvailability(!telemetryLabel.hidden));
const apiBeforeQuickMode=api;
api=async function(url,data){
 if((url==='/api/run'||url==='/api/save/run')&&data){
  const complete=!$('#quick-score-mode').checked;
  data={...data,event_details:complete,event_telemetry:complete&&!telemetryToggle.disabled&&telemetryToggle.checked};
 }
 return apiBeforeQuickMode(url,data);
};
window.addEventListener('DOMContentLoaded',()=>{
 const detailedEventsView=eventsView;
 eventsView=function(run){return run?.events?.disabled?'<p class="tiny muted">快速模式：本场未采集射手、助攻及红黄牌明细，比分与球队统计已核对。</p>':detailedEventsView(run);};
});
