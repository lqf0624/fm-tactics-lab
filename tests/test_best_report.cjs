// Find best tactic: every state of its results, in complete English with the fixed meanings.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const ui = path.join(__dirname, '../src/tactics_ui');
const read = name => fs.readFileSync(path.join(ui, name), 'utf8');
(async()=>{
 const context={window:{},navigator:{language:'en'},document:{addEventListener(){},documentElement:{nodeType:1,childNodes:[],matches:()=>false,hasAttribute:()=>false}},
  state:{teams:[]},fetch:async()=>({ok:true,json:async()=>({language:'en'})}),MutationObserver:class{observe(){}disconnect(){}},
  esc:s=>String(s),desktopPositionNames:{AMC:'前腰',MC:'中场'},labMatchupNames:{},labConditionsSummary:()=>'',selectedJob:null};
 vm.createContext(context);
 for(const file of ['desktop-transport.js','i18n-messages.js','i18n-en.js','i18n.js'])vm.runInContext(read(file),context);
 await context.window.FM27I18n.ready;
 vm.runInContext('var FM27I18n=window.FM27I18n,resultsView=()=>"",bind=()=>{},api=async()=>({}),$=()=>null,$$=()=>[],isComparison=()=>false;',context);
 vm.runInContext(read('tactical-analysis.js'),context);
 // The other labs' reports, before the new mode is loaded, to compare below.
 const other={id:'o',status:'running',completed:10,total:900,projected:500,tactical_screen:{kind:'team',automatic:2,target:.3,confidence:.9,direction:'improve',
  plan:{mode:'direct',typical:900,maximum:6000},options:[{phase:0,slot:null,group:'Tempo',option:'Higher',baseline_option:'Standard',adjustments:[],factor:0}]},
  tactical_report:{stage:'retest',look:0,options:[{}],pairs:[],needs:[]}};
 const manual={id:'m',status:'complete',tactical_screen:{kind:'role',exploration_count:8,validation_count:32},tactical_report:[]};
 const before=[context.tacticalReport(other),context.tacticalReport(manual),context.jobProgress(other),vm.runInContext('Object.keys(tacticalLabNames)',context).join()];
 vm.runInContext(read('best-tactic.js'),context);
 assert.deepEqual([context.tacticalReport(other),context.tacticalReport(manual),context.jobProgress(other),vm.runInContext('Object.keys(tacticalLabNames)',context).slice(0,4).join()],before);
 assert.equal(vm.runInContext('Object.keys(tacticalLabNames)',context).join(),'role,team,player,position,best');
 const english=html=>{
  const text=html.replace(/<[^>]*>/g,'\n').split('\n').map(piece=>piece.trim()).filter(Boolean).map(piece=>context.window.FM27I18n.translate(piece));
  for(const piece of text)assert.doesNotMatch(piece,/[\u3400-\u9fff]/,piece);
  return text.join('\n');
 };
 const settings={kind:'best',best:1,side:0,plan:{search:4040,proof:960,total:5000,rounds:[2000,400,400,400,400,440],looks:[240,480,720,960]},
  contexts:[{opponent:'Rovers',reverse:0,side:0},{opponent:'Rovers',reverse:1,side:1}],
  options:[{kind:'cell',phase:0,slot:8,player:'Ann',position:'AMC',role:3,group:'位置与角色',option:'Standard',baseline_option:'Standard',baseline_position:'MC',adjustments:['Tempo'],factor:0},
   {kind:'team',phase:1,slot:null,player:null,position:null,group:'Width',option:'Wider',baseline_option:'Standard',adjustments:[],factor:1}]};
 const best={options:[0,1],gain:.41,low:.1,high:.72};
 const proof=(look,verdict,gain,low,high)=>({look,looks:4,matches:{own:120*look,new:120*look},gain,low,high,own:.2,new:.2+(gain??0),verdict,
  blocks:[{context:0,own:.1,new:.5,gain:.4,matches:120},{context:1,own:.3,new:.6,gain:.3,matches:120}]});
 const show=(status,table)=>{
  const html=context.tacticalReport({id:'j1',status,tactical_screen:settings,tactical_report:table});
  return {html,text:english(html)};
 };
 // A mentality change belongs to neither phase.
 {
  const row=vm.runInContext('bestChange',context)({kind:'team',phase:null,slot:null,player:null,position:null,group:'Mentality',option:'Attacking',baseline_option:'Positive',adjustments:[],factor:2});
  assert.match(row,/^<tr><td><small><\/small><\/td>/);assert.match(english(row),/Team\nMentality · Attacking\nPositive/);
 }
 // Before the first round there is nothing to show but the plan.
 let view=show('running',null);
 assert.match(view.text,/Step 1 of 2 · Search · Round 1 of 6/);
 assert.match(view.text,/2 changes to search · 5,000 matches in all: 4,040 to search, 960 to prove/);
 assert.doesNotMatch(view.html,/data-best-save|data-best-stop/);
 // Search: a prediction, never a result.
 view=show('running',{stage:'search',round:3,rounds:6,best,history:[{round:1,matches:2000,gain:.3,low:-.04,high:.6,options:[0]}],proof:null});
 // The search's figure is rough and is never called a 95% range.
 assert.match(view.text,/Best tactic so far\. Search's estimate: \+0\.41 \(rough range \+0\.1 to \+0\.7\)/);
 assert.match(view.html,/<p class="tiny muted best-search-estimate">/);
 assert.doesNotMatch(view.text,/95%|Predicted/);
 assert.match(view.text,/Search's estimate\nRough range\n[^]*\+0\.30\n0\.0 to \+0\.6\n/);
 assert.match(view.text,/\nExport this tactic\n/);assert.doesNotMatch(view.text,/Save the new tactic/);
 assert.match(view.text,/Tested together, not one by one\./);
 assert.match(view.html,/data-best-save="j1"/);
 assert.doesNotMatch(view.html,/data-best-stop|best-verdict/);
 assert.doesNotMatch(view.text,/support|chance/i);
 // Stopped during the search: prediction only.
 view=show('cancelled',{stage:'search',round:3,rounds:6,best,history:[],proof:null});
 assert.match(view.text,/Stopped before a result\./);assert.match(view.text,/Search's estimate: /);
 // Proof before its first check: playing, nothing measured.
 view=show('running',{stage:'proof',round:6,rounds:6,best,history:[],proof:proof(0,'unclear',null,null,null)});
 assert.match(view.text,/Step 2 of 2 · Proof · Check 1 of 4/);
 assert.match(view.text,/Now playing fresh matches: new tactic against yours\./);
 assert.doesNotMatch(view.html,/data-best-stop|best-verdict/);
 // After a check the range is shown and the run may be stopped with it.
 view=show('running',{stage:'proof',round:6,rounds:6,best,history:[],proof:proof(2,'better',.35,.05,.65)});
 assert.match(view.text,/The new tactic beats yours by \+0\.35 xG difference per match \(95% range \+0\.05 to \+0\.65\), over 480 fresh matches\./);
 // The measured gain replaces the prediction.
 assert.doesNotMatch(view.text,/Search's estimate/);
 assert.match(view.html,/data-best-stop="j1"/);
 assert.match(view.text,/Stop and keep this result/);
 assert.match(view.text,/By opponent and venue\n/);
 // While the proof runs, the measured difference is progress, not advice.
 view=show('running',{stage:'proof',round:6,rounds:6,best,history:[],proof:proof(2,'unclear',.1,-.2,.4)});
 assert.match(view.text,/Proof in progress\. Measured difference so far \+0\.10 \(95% range -0\.20 to \+0\.40\)\./);
 assert.match(view.text,/Changes in the new tactic \(2\)/);assert.doesNotMatch(view.text,/keep your tactic|tried/);
 view=show('cancelled',{stage:'proof',round:6,rounds:6,best,history:[],proof:proof(2,'unclear',.1,-.2,.4)});
 assert.match(view.text,/No proven improvement: keep your tactic\. Measured difference \+0\.10 \(95% range -0\.20 to \+0\.40\)\./);
 assert.match(view.text,/Stopped early\.\n/);
 assert.doesNotMatch(view.html,/data-best-stop/);
 view=show('error',{stage:'proof',round:6,rounds:6,best,history:[],proof:proof(2,'better',.35,.05,.65)});
 assert.match(view.text,/Some matches failed, so the proof stopped early\. Continue the experiment to retry them\./);
 // Done.
 view=show('complete',{stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,'worse',-.3,-.6,-.05),result:{verdict:'worse'}});
 assert.match(view.text,/Analysis complete/);
 // The verdict comes before what was searched.
 assert.ok(view.text.indexOf('No proven improvement')<view.text.indexOf('changes to search'));
 // Only "better" is a recommendation. Unclear and worse read the same, and the tactic that was tried is folded away, still exportable.
 for(const [verdict,gain,low,high,figures] of [['worse',-.3,-.6,-.05,'-0\\.30 \\(95% range -0\\.60 to -0\\.05\\)'],['unclear',.1,-.2,.4,'\\+0\\.10 \\(95% range -0\\.20 to \\+0\\.40\\)']]){
  view=show('complete',{stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,verdict,gain,low,high),result:{verdict}});
  assert.match(view.text,new RegExp('No proven improvement: keep your tactic\\. Measured difference '+figures+'\\.'));
  assert.doesNotMatch(view.html,/button primary/);assert.doesNotMatch(view.text,/beats yours|Save the new tactic|Changes in the new tactic|Search's estimate/);
  assert.match(view.html,/<details data-fold-key="best-tried"><summary>[^<]*<\/summary><div class="best-actions"><button type="button" class="button" data-best-save="j1">/);
  assert.match(view.text,/The tactic that was tried\nExport the tactic that was tried\nChanges that were tried \(2\)/);
 }
 view=show('complete',{stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,'better',.35,.05,.65),result:{verdict:'better'}});
 assert.match(view.text,/The new tactic beats yours by \+0\.35 xG difference per match \(95% range \+0\.05 to \+0\.65\), over 960 fresh matches\./);
 assert.match(view.html,/class="button primary" data-best-save="j1">/);assert.match(view.text,/Save the new tactic\nChanges in the new tactic \(2\)/);
 assert.doesNotMatch(view.html,/best-tried/);
 // Nothing found: the result as the planner gives it, with every figure empty and only the search matches played.
 view=show('complete',{stage:'done',round:6,rounds:6,matches:4040,total:4040,best:{options:[],gain:0,low:0,high:0},history:[],proof:null,
  result:{verdict:'none',options:[],gain:null,low:null,high:null,own:null,new:null,matches:null,look:0,looks:4,predicted:{gain:0,low:0,high:0}}});
 assert.match(view.text,/Nothing found in this search\. This does not show your tactic is already the best\.\n4,040 matches played; 960 of the 5,000 planned were not used\./);
 assert.doesNotMatch(view.html,/data-best-more/);
 assert.doesNotMatch(view.html,/data-best-save/);assert.doesNotMatch(view.text,/Predicted|[+-]0\.\d\d|NaN|null|undefined|to prove/);
 assert.match(view.text,/\n2 changes to search$/);
 // The planner may offer a further search; the button names both the search and the proof a found tactic needs.
 view=show('complete',{stage:'done',round:6,rounds:6,matches:4040,total:4040,best:{options:[],gain:0,low:0,high:0},history:[],proof:null,
  result:{verdict:'none',offer:{kind:'search',search:960,proof:960,matches:1920,smallest:.2}}});
 assert.match(view.html,/data-best-more="search" data-best-job="j1" data-best-search="960" data-best-proof="960"/);
 assert.match(view.text,/Search further: 960 more matches, then 960 to prove what it finds/);
 // Proven, but the range begins low: the range leads and the measured figure follows.
 view=show('complete',{stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,'better',.35,.05,.65),result:{verdict:'better',small:true}});
 assert.match(view.text,/The new tactic beats yours, but the gain may be small: \+0\.05 to \+0\.65 xG difference per match \(measured \+0\.35\)\./);
 assert.match(view.html,/class="button primary" data-best-save="j1">/);
 // Unclear and in favour: a second proof is offered, never started by itself.
 view=show('complete',{stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,'unclear',.1,-.2,.4),result:{verdict:'unclear',offer:{kind:'proof',search:0,proof:2400,matches:2400,smallest:.12}}});
 assert.match(view.text,/No proven improvement: keep your tactic[^]*Prove further: 2,400 more matches/);
 assert.match(view.html,/data-best-more="proof"/);
 assert.match(view.text,/Each proof has its own 95% range\. With two proofs, a tactic that is no better is called better about 3\.2% of the time\./);
 assert.match(view.text,/Starting new experiments with the same tactic adds new chances of a false "better" each time\./);
 // Only a complete experiment offers it: not one cancelled while its finished matches are checked again.
 assert.doesNotMatch(show('cancelled',{stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,'unclear',.1,-.2,.4),result:{verdict:'unclear',offer:{kind:'proof',search:0,proof:2400,matches:2400,smallest:.12}}}).html,/data-best-more/);
 // The second proof before its first check: no figure of its own, the first proof named as unclear.
 const firstProof=proof(4,'unclear',.1,-.2,.4);
 view=show('running',{stage:'again',round:6,rounds:6,best,history:[],proof:firstProof,again:proof(0,null,null,null,null)});
 assert.match(view.text,/Second proof · Check 1 of 4\nThe second proof is running and has no result yet\.\nThe first proof was unclear: measured difference \+0\.10 \(95% range -0\.20 to \+0\.40\), 480 matches each\. Only the second proof decides; the two are not combined\./);
 assert.doesNotMatch(view.html,/data-best-more/);
 // Until the second proof has decided, the tactic is one that was tried: no "new tactic", and nothing to stop and keep yet.
 assert.match(view.text,/Export the tactic that was tried\nChanges that were tried \(2\)/);
 assert.doesNotMatch(view.text,/Export this tactic|Changes in the new tactic|Stop and keep this result/);
 view=show('running',{stage:'again',round:6,rounds:6,best,history:[],proof:firstProof,again:proof(1,'unclear',.06,-.5,.6)});
 assert.match(view.text,/Second proof · Check 2 of 4\nProof in progress\. Measured difference so far \+0\.06[^]*Export the tactic that was tried\nStop and keep this result\nChanges that were tried \(2\)/);
 // Matches were just added: the old result stays, but the page does not call the analysis complete while it goes on.
 view=show('queued',{stage:'done',round:6,rounds:6,best,history:[],proof:firstProof,result:{verdict:'unclear',offer:{kind:'proof',search:0,proof:2400,matches:2400,smallest:.12}}});
 assert.match(view.text,/Find best tactic\nChecking the finished matches, then continuing\n/);assert.doesNotMatch(view.text,/Analysis complete/);assert.doesNotMatch(view.html,/data-best-more/);
 // The second proof decides, with the first shown below it; nothing is offered again.
 view=show('complete',{stage:'done',round:6,rounds:6,best,history:[],proof:firstProof,again:proof(4,'better',.3,.12,.48),result:{verdict:'better',small:false,offer:null,first:{}}});
 assert.match(view.text,/The new tactic beats yours by \+0\.30 xG difference per match \(95% range \+0\.12 to \+0\.48\), over 960 fresh matches\.[^]*The first proof was unclear: measured difference \+0\.10/);
 assert.doesNotMatch(view.html,/data-best-more/);assert.match(view.html,/class="button primary" data-best-save="j1">/);
 // The totals line counts added matches once there are any.
 {
  const added={...settings,more:['proof']},html=context.tacticalReport({id:'j1',status:'complete',completed:7400,total:7400,tactical_screen:added,
   tactical_report:{stage:'done',round:6,rounds:6,total:7400,best,history:[],proof:firstProof,again:proof(4,'better',.3,.12,.48),result:{verdict:'better'}}});
  assert.match(english(html),/2 changes to search · 7,400 matches in all, including those added/);assert.doesNotMatch(english(html),/5,000 matches in all/);
 }
 assert.match(fs.readFileSync(path.join(ui,'batch.js'),'utf8'),/workerEndpoints=new Set\(\[[^\]]*'\/api\/jobs\/best-more'/);
 // An experiment from another version of the plan.
 view=show('complete',null);
 assert.match(english(context.tacticalReport({id:'j',status:'complete',earlier_version:true,tactical_screen:settings})),/earlier version/);
 // A result saved by an earlier version opens as saved, with its own depth and verdict, and offers nothing to continue.
 {
  const deep={...settings,plan:{...settings.plan,search:16160,proof:3840,total:20000}},old={id:'j',earlier_version:true,tactical_screen:deep};
  const table={stage:'done',round:6,rounds:6,best,history:[],proof:proof(4,'unclear',.1,-.2,.4),result:{verdict:'unclear',offer:{kind:'proof',search:0,proof:3840,matches:3840,smallest:.12}}};
  const html=context.tacticalReport({...old,status:'complete',tactical_report:table}),text=english(html);
  assert.match(text,/Made with an earlier version; it can't be continued in this one\./);assert.match(text,/20,000 matches in all: 16,160 to search, 3,840 to prove/);
  assert.match(text,/No proven improvement/);assert.match(text,/Changes that were tried \(2\)/);assert.doesNotMatch(html,/data-best-more/);
  assert.match(english(context.tacticalReport({...old,status:'complete',tactical_report:{...table,again:proof(4,'better',.3,.01,.6),result:{verdict:'better'}}})),/The new tactic beats yours by \+0\.30/);
  assert.doesNotMatch(english(context.tacticalReport({...old,status:'error',tactical_report:{...table,stage:'proof',proof:proof(2,'unclear',.1,-.2,.4),result:undefined}})),/Continue the experiment/);
 }
 // Two players who swap places are one row; other changes are a row each, and the counts follow.
 {
  const cell=(slot,player,from,to)=>({kind:'cell',phase:0,slot,player,position:to,role:3,group:'位置与角色',option:'Standard',baseline_option:'Standard',baseline_position:from,adjustments:[],factor:slot});
  const swapped={...settings,options:[cell(5,'Ann','MC','AMC'),cell(8,'Bea','AMC','MC'),settings.options[1]]},found={...best,options:[0,1,2],changes:[[0,1],[2]]};
  const html=context.tacticalReport({id:'j1',status:'complete',tactical_screen:swapped,tactical_report:{stage:'done',round:6,rounds:6,best:found,history:[{round:1,matches:2000,gain:.3,low:0,high:.6,options:[0,1,2],changes:[[0,1],[2]]}],proof:proof(4,'better',.35,.05,.65),result:{verdict:'better'}}});
  assert.match(english(html),/Changes in the new tactic \(2\)/);
  const rows=html.match(/<table class="best-changes">[^]*?<tbody>([^]*?)<\/tbody>/)[1].match(/<tr>[^]*?<\/tr>/g);
  assert.equal(rows.length,2);
  for(const text of ['Ann','Bea','Attacking Midfielder','Central Midfielder','互换位置'])assert.ok(rows[0].includes(text),text);
  assert.match(html,/<td>2<\/td><\/tr><\/tbody><\/table><\/div><\/details>/);
 }
 // The other labs keep their own report.
 assert.equal(context.jobProgress({completed:1200,total:5000,projected:5000,status:'running',tactical_screen:settings}),'1,200 / 5,000');
 console.log('Find best tactic report states and English text verified');
})().catch(error=>{console.error(error);process.exit(1);});
// Every lab dialog has the same six tabs, with the open one marked for sight and for assistive tools.
{
 const read=name=>fs.readFileSync(path.join(ui,name),'utf8'),source=read('tactical-analysis.js');
 const context=vm.createContext({tacticalLabNames:{role:'r',team:'t',player:'p',position:'o',best:'b'}});
 vm.runInContext(source.slice(source.indexOf('function labTabs'),source.indexOf('// change(kind)')),context);
 const tabs=context.labTabs('attribute');
 assert.deepEqual([...tabs.matchAll(/data-lab-kind="(\w+)"/g)].map(match=>match[1]),['attribute','role','team','player','position','best']);
 assert.equal((tabs.match(/aria-pressed="true"/g)||[]).length,1);
 for(const [file,call] of [['attribute-analysis.js',"labTabs('attribute')"],['best-tactic.js',"labTabs('best')"],['tactical-analysis.js','labTabs(initial)']]){
  assert.ok(read(file).includes(call),file);assert.ok(/bindLabTabs\(dialog/.test(read(file)),file);
 }
}
