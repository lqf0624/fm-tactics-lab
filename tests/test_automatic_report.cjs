// Automatic lab report: screening rounds, verdicts, totals, earlier versions and English text.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const ui = path.join(__dirname, '../src/tactics_ui');
const read = name => fs.readFileSync(path.join(ui, name), 'utf8');
(async()=>{
 const context={window:{},navigator:{language:'en'},document:{addEventListener(){},documentElement:{nodeType:1,childNodes:[],matches:()=>false,hasAttribute:()=>false}},
  state:{teams:[]},fetch:async()=>({ok:true,json:async()=>({language:'en'})}),MutationObserver:class{observe(){}disconnect(){}},
  esc:s=>String(s),desktopPositionNames:{AMC:'前腰'},labMatchupNames:{},labConditionsSummary:()=>'',selectedJob:null};
 vm.createContext(context);
 for(const file of ['desktop-transport.js','i18n-messages.js','i18n-en.js','i18n.js'])vm.runInContext(read(file),context);
 await context.window.FM27I18n.ready;
 vm.runInContext('var FM27I18n=window.FM27I18n,resultsView=()=>"",bind=()=>{},api=async()=>({}),$=()=>null,$$=()=>[],isComparison=()=>false;',context);
 vm.runInContext(read('tactical-analysis.js'),context);
 const results=read('experiment-results.js');
 vm.runInContext(results.slice(results.indexOf('const abT95'),results.indexOf('// Matches from the tested team')),context);
 const batch=read('batch.js');
 const app=read('app.js');vm.runInContext(app.slice(app.indexOf('const unknownDuty='),app.indexOf('function fallbackRole(')),context);
 vm.runInContext(batch.slice(0,batch.indexOf('bind=function(){')),context);
 const call=(code,values)=>{Object.assign(context,values);return vm.runInContext(code,context);};
 // Every piece of visible text and every tooltip must translate completely.
 const english=html=>{
  const pieces=[...html.replace(/<[^>]*>/g,'\n').split('\n'),...[...html.matchAll(/title="([^"]*)"/g)].map(match=>match[1])];
  const text=pieces.map(piece=>piece.trim()).filter(Boolean).map(piece=>context.window.FM27I18n.translate(piece));
  for(const piece of text)assert.doesNotMatch(piece,/[\u3400-\u9fff]/,piece);
  return text.join('\n');
 };
 const option=(group,name)=>({phase:0,slot:null,group,option:name,baseline_option:'Standard',adjustments:[],factor:0});
 const settings={kind:'team',automatic:2,target:.3,confidence:.9,direction:'improve',
  plan:{mode:'pooled',first:440,screen:1560,typical:900,maximum:6000},
  options:[option('Tempo','Higher'),option('Tempo','Lower'),option('Width','Wider'),option('Width','Narrower')]};
 const screen={delta:.2,error:.1,matches:120,p:.02};
 const job=report=>({id:'x',status:'running',batch_schema:1,workers:4,completed:500,total:900,tactical_screen:settings,tactical_report:report});

 // First round: nothing has been judged yet.
 let text=english(call('automaticReport(job)',{job:job({stage:'screen',round:1,rounds_limit:3,look:0,pairs:[],
  screen_rounds:[{matches:440,options:4}],options:[{},{},{},{}]})}));
 assert.match(text,/Step 1 of 2 · Pooled screening · Round 1 of up to 3 · 440 matches on 4 options this round/);
 assert.equal(text.split('\nScreening').length-1,4);

 // Second round: dropped options are already screened out, the others are still screening.
 const second=job({stage:'screen',round:2,rounds_limit:3,look:0,pairs:[],screen_rounds:[{matches:440,options:4},{matches:120,options:2}],
  options:[{screen},{screen,out:true},{screen},{screen,out:true}]});
 text=english(call('automaticReport(job)',{job:second}));
 assert.match(text,/Round 2 of up to 3 · 120 matches on 2 options this round/);
 assert.equal(text.split('Screened out').length-1,2);
 assert.equal(text.split('\nScreening').length-1,2);
 assert.doesNotMatch(text,/Adjusted for/);
 // The total during screening is typical, not a limit.
 second.projected=1234;second.total=6000;
 assert.equal(call('jobProgress(job)',{job:{...second,completed:3164,projected:9537,total:38364}}),'3,164 / 约 9,500');
 assert.equal(call('jobProgress(job)',{job:{...second,completed:500,projected:504,total:503}}),'500 / 约 500');
 assert.equal(call('jobProgress(job)',{job:{...second,completed:1260,projected:1240,total:1300}}),'1,260 / 约 1,260');
 assert.equal(call('jobProgress(job)',{job:{...second,status:'complete',total:500}}),'500 / 500');
 assert.equal(call('jobProgress(job)',{job:{completed:2,total:6}}),'2 / 6');
 text=english(call('resultsView()',{selectedJob:second}));
 assert.match(text,/500 of about 1,200 matches complete/);
 assert.equal(context.window.FM27I18n.translate('正在模拟 500 / 约 1,200'),'Simulating 500 of about 1,200');
 assert.equal(context.window.FM27I18n.translate('组合初筛 · 第 2 轮'),'Pooled screening · Round 2');

 // Retest: verdicts come from the table, not from a cutoff in the plan.
 const retest={state:'running',look:0,p:1,adjusted:1,matches:12};
 const third=job({stage:'retest',round:2,rounds_limit:3,look:1,pairs:[],pairs_tested:4,not_retested:1,baseline_matches:40,retest_sizes:{looks:3},
  screen_rounds:[{matches:440,options:4},{matches:120,options:2}],
  options:[{screen,retest},{screen:{...screen,skipped:'weak'},out:true},{screen:{...screen,skipped:'limit'},spare:true},{screen,out:true}]});
 text=english(call('automaticReport(job)',{job:third}));
 assert.match(text,/Step 2 of 2 · Retest · Check 2 of 3/);
 assert.equal(text.split('Promising, not retested').length-1,1);
 assert.match(text,/Promising, not retested\nOver the retest limit/);
 assert.equal(text.split('Too weak in the screen for an effect of the target size').length-1,1);
 assert.equal(text.split('Screened out').length-1,2);
 assert.equal(text.split('Retesting').length-1,1);

 // A direct plan has no screen.
 const direct=job({stage:'retest',look:0,pairs:[],options:[{retest},{retest},{retest},{retest}]});
 direct.tactical_screen={...settings,plan:{mode:'direct',first:0,screen:0,typical:300,maximum:600}};
 const live={...retest,state:'running',delta:null,live:{delta:.1,error:.2,p:.3}};
 direct.tactical_report.options[1]={retest:live};
 let html=call('automaticReport(job)',{job:direct});text=english(html);
 assert.match(text,/\nRetest · Check 1 of 5\n/);
 assert.doesNotMatch(text,/screen|Step/i);
 assert.doesNotMatch(html,/rowspan|colspan/);
 assert.equal(html.match(/<tr>.*?<\/tr>/gs)[1].split('<td').length-1,4);
 // The share is the last check's, so it is a dash before the first and the running chance is not shown.
 assert.match(text,/\+0\.10\nRunning estimate, not a verdict\n12 matches\n—\n/);
 // Between checks the cell is greyed, so it cannot be taken for a result.
 assert.equal(html.split('class="lab-figures lab-running"').length-1,1);
 assert.doesNotMatch(text,/30\.0%/);
 direct.tactical_report.options[1].retest={...live,delta:.2,adjusted:.12};
 text=english(call('automaticReport(job)',{job:direct}));
 assert.match(text,/\+0\.10\nRunning estimate, not a verdict\n12 matches\n12\.0%\nChance from luck \(at checks\) 100\.0%/);
 // One plain label for each of the three chances, and no statistical jargon.
 assert.match(text,/Share of false signals allowed for/);assert.doesNotMatch(text,/p-value|False-signal share|read high/i);
 assert.match(english(call('automaticReport(job)',{job:third})),/Pooled screening[^]*Chance from luck \(before correction\)/);
 // The most the run can come to always names its condition.
 // Until a check has measured the spread, the condition is the assumed one.
 assert.match(english(call('automaticReport(job)',{job:{...direct,tactical_screen:{...direct.tactical_screen,sd:1.3}}})),/\nAt most 900 matches if the spread is 1\.3\n/);
 direct.tactical_report.options[1].retest.spread=1.2;
 assert.match(english(call('automaticReport(job)',{job:direct})),/\nAt most 900 matches if the spread stays within 25% of the current one\n/);
 // Before its first check an option shows what it is waiting for, not a bare dash.
 {
  const waiting=JSON.parse(JSON.stringify(direct));
  waiting.tactical_report.options[0].retest={state:'running',look:null,p:1,adjusted:1,side:1,matches:1250,live:null,check_at:2700};
  const shown=english(call('automaticReport(job)',{job:waiting}));
  assert.match(shown,/Retesting\nWaiting for the first check \(1,250 of 2,700 matches\)\n—\n/);
  assert.doesNotMatch(shown,/\n1,250 matches\n/);
 }
 assert.match(english(call('automaticReport(job)',{job:{...direct,completed:0,tactical_screen:{...direct.tactical_screen,sd:1.3}}})),/\nAt most 900 matches if the spread is 1\.3\n/);
 assert.doesNotMatch(english(call('automaticReport(job)',{job:{...direct,status:'complete'}})),/At most/);
 direct.tactical_report.options[1].retest=live;
 // Every retested change shows a 95% range: the running one between checks, the plan's after a check.
 direct.tactical_report.options[1].retest.live.range=[-.29,.49];
 direct.tactical_report.options[2]={retest:{...retest,state:'real',delta:.41,low:.1,high:.7,adjusted:.02,range:[.05,.75]}};
 text=english(call('automaticReport(job)',{job:direct}));
 assert.match(text,/\+0\.10\nRunning estimate, not a verdict\n95% range -0\.29 to \+0\.49\n/);
 assert.match(text,/\+0\.41\n95% range \+0\.05 to \+0\.75\n/);
 assert.doesNotMatch(text,/0\.70/);
 // A spread far beyond anything real is pointed out on its row.
 assert.doesNotMatch(text,/Spread looks wrong/);
 direct.tactical_report.options[2].retest.spread_problem=true;
 assert.match(english(call('automaticReport(job)',{job:direct})),/\+0\.41\n95% range \+0\.05 to \+0\.75\n12 matches\nSpread looks wrong: check these matches\n/);
 direct.tactical_report.options[2].retest.spread_problem=false;
 direct.tactical_screen.matchups=[{id:'even',tested_ca:130,opponent_ca:130},{id:'weaker',tested_ca:130,opponent_ca:110}];
 html=call('automaticReport(job)',{job:direct});
 assert.equal(html.split('rowspan="2"').length-1,4);
 assert.doesNotMatch(english(html),/screen|Step/i);
 // Matchup columns: a 95% range with the small-sample factor (3 degrees of freedom: 3.182).
 direct.tactical_report.options[0].matchups={even:{stage:'retest',delta:.2,error:.1,df:3,matches:8},weaker:null};
 text=english(call('automaticReport(job)',{job:direct}));
 assert.match(text,/By matchup/);
 assert.match(text,/\+0\.20\n95% range -0\.12 to \+0\.52\nRetest\n8 matches/);
 assert.doesNotMatch(text,/±|detail/);

 // Estimate before a run.
 text=english(call('automaticEstimate(plan)',{plan:{...settings.plan,candidates:4,separate:5000,rounds:3,spread:1.3}}));
 assert.match(text,/Screens all options together, then retests the promising ones on their own/);
 assert.match(text,/4 options · usually about 900 matches\n/);
 // The maximum is given with the condition it rests on.
 assert.match(text,/\nAt most 6,000 matches if the spread is 1\.3$/);
 assert.doesNotMatch(text,/5,000|interactions/);

 // An experiment made with an earlier plan version is named, not drawn, and cannot be continued.
 const old={...job([{anything:1}]),status:'interrupted',earlier_version:true,tactical_screen:{kind:'team',automatic:1,plan:{mode:'pooled',screen:500,screen_alpha:.05}}};
 text=english(call('tacticalReport(job)',{job:old}));
 assert.match(text,/Made with an earlier version; it can't be shown in this one\./);
 const page=call('resultsView()',{selectedJob:old});
 assert.ok(!page.includes('batch-resume'));
 assert.ok(call('resultsView()',{selectedJob:{...second,status:'interrupted'}}).includes('batch-resume'));
 english(page);
 for(const message of ['由早期版本生成，此版本无法显示','由早期版本生成，此版本无法继续'])
  assert.doesNotMatch(context.window.FM27I18n.translate(message),/[\u3400-\u9fff]/);
 console.log('Automatic report rounds, verdicts, totals, earlier versions and English text verified');
})().catch(error=>{console.error(error);process.exitCode=1;});
