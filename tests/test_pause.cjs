// The bottom bar and the results page of an experiment that can be paused and resumed.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),read=file=>fs.readFileSync(path.join(ui,file),'utf8'),app=read('app.js');
const part=(text,start,end)=>text.slice(text.indexOf(start),text.indexOf(end,text.indexOf(start)));
const messages=vm.createContext({window:{}});for(const file of ['i18n-messages.js','i18n-en.js'])vm.runInContext(read(file),messages);
function page(jobs=[]){
 const elements={},calls=[],toasts=[],replies={};
 const $=id=>elements[id]??={hidden:false,disabled:false,textContent:'',style:{},dataset:{},value:'6'};
 const c=vm.createContext({$,calls,toasts,replies,setTimeout:()=>1,clearTimeout(){},toast:text=>toasts.push(text),render(){},showActionError(){},
  FM27I18n:{label:name=>name},variantLabel:v=>v,jobProgress:j=>`${j.completed} / ${j.total}`,
  api:async(url,data)=>{calls.push([url,data&&{...data}]);const reply=replies[url.split('?')[0]];if(reply instanceof Error)throw reply;return structuredClone(reply)}});
 vm.runInContext(`let view='tactics',activeJob=null,selectedJob={id:'other'},history=${JSON.stringify(jobs)},pollTimer,polledJob,loadingJob=null,loadingDuring=null;`
  +part(app,'// The bottom bar shows','async function boot')+part(app,"$('#compare').onchange","$('#export').onclick"),Object.assign(c,{run(){}}));
 const bar=()=>({state:$('.runbar').dataset.state,label:$('#run-label').textContent,pause:!$('#pause').hidden&&$('#pause').style.visibility!=='hidden'?$('#pause').textContent:null,
  ready:!$('#pause').disabled,cancel:!$('#cancel').hidden,run:!$('#run').disabled});
 return {$,calls,toasts,replies,bar,run:code=>vm.runInContext(code,c)};
}
const job=(id,status,more={})=>({id,name:'Name '+id,status,completed:60,total:400,finished:1,runs:[],...more});

test('pause is offered while matches are played, and the same button resumes',async()=>{
 const p=page();p.run("activeJob='a'");
 p.replies['/api/jobs/a']=job('a','queued');await p.run('poll()');
 assert.deepEqual(p.bar(),{state:'queued',label:'正在模拟 60 / 400',pause:null,ready:true,cancel:true,run:false});
 assert.equal(p.$('#pause').hidden,false); // its place is kept
 p.replies['/api/jobs/a']=job('a','running',{pausable:true});await p.run('poll()');
 assert.equal(p.bar().pause,'暂停');
 p.replies['/api/pause']={accepted:true};await p.$('#pause').onclick();
 assert.equal(p.bar().ready,false);
 await p.run('poll()');assert.deepEqual([p.bar().ready,p.bar().cancel],[false,true]); // still stopping; cancel stays possible
 p.replies['/api/jobs/a']=job('a','paused',{pausable:true});await p.run('poll()');
 assert.deepEqual(p.bar(),{state:'paused',label:'已暂停 60 / 400',pause:'继续',ready:true,cancel:true,run:true});
 assert.equal(p.run('activeJob'),null);assert.equal(p.run('selectedJob.id'),'other');
 p.replies['/api/resume']={id:'a'};p.replies['/api/jobs/a']=job('a','running',{pausable:true});await p.$('#pause').onclick();
 assert.equal(JSON.stringify(p.calls.find(call=>call[0]==='/api/resume')[1]),'{"id":"a","workers":6}');
 assert.deepEqual([p.bar().state,p.bar().pause,p.bar().ready],['running','暂停',true]);
});
test('a kind that cannot be resumed offers no pause',async()=>{
 const p=page();p.run("activeJob='a'");p.replies['/api/jobs/a']=job('a','running',{pausable:false});await p.run('poll()');
 assert.deepEqual([p.$('#pause').hidden,p.bar().cancel],[true,true]);
});
test('after a restart the experiment paused last is offered, and another run does not lose it',async()=>{
 const p=page([job('new','complete',{finished:9}),job('b','paused',{finished:5}),job('a','paused',{finished:7})]);
 p.run('showRunbar()');
 assert.deepEqual([p.bar().label,p.bar().pause,p.$('#run-detail').textContent],['已暂停 60 / 400','继续','Name a']);
 p.replies['/api/resume']=Error('已有比赛运行中');await p.$('#pause').onclick();
 assert.deepEqual([p.toasts.at(-1),p.bar().ready],['已有比赛运行中',true]);
 p.run("activeJob='c'");p.replies['/api/jobs/c']=job('c','running',{pausable:true,completed:3});await p.run('poll()');
 assert.deepEqual([p.bar().label,p.bar().pause],['正在模拟 3 / 400','暂停']);
 p.replies['/api/jobs/c']=job('c','complete',{completed:400});await p.run('poll()');
 assert.deepEqual([p.bar().label,p.bar().pause],['已暂停 60 / 400','继续']);
 // Cancelled for good, the one paused before it is offered.
 p.replies['/api/cancel']={accepted:true};p.replies['/api/jobs/a']=job('a','cancelled');await p.$('#cancel').onclick();
 assert.deepEqual([p.$('#run-detail').textContent,p.toasts.at(-1)],['Name b','实验已取消']);
 p.replies['/api/jobs/b']=job('b','cancelled');await p.$('#cancel').onclick();
 assert.deepEqual(p.bar(),{state:'cancelled',label:'实验已取消',pause:null,ready:true,cancel:false,run:true});
});
test('nothing paused leaves the bar ready',()=>{
 const p=page([job('a','complete')]);p.run('showRunbar()');
 assert.deepEqual(p.bar(),{state:'',label:'就绪',pause:null,ready:true,cancel:false,run:true});
});
test('the results page says paused and offers to resume, also when only the check is left',()=>{
 const c=vm.createContext({resultsView:()=>'',bind(){},isComparison:()=>false,jobProgress:()=>'',unknownDuty:()=>'',scenarioLabel:String,matchTactics:()=>[],esc:String});
 vm.runInContext('let selectedJob;'+part(read('batch.js'),'const formatDuration','bind=function'),c);
 const view=j=>vm.runInContext(`selectedJob=${JSON.stringify({batch_schema:1,elapsed_seconds:5,...j})};resultsView()`,c);
 for(const completed of [60,400])assert.match(view(job('a','paused',{completed})),/id="batch-resume".*已暂停/s);
 assert.doesNotMatch(view(job('a','cancelled',{completed:400})),/batch-resume/);
 assert.match(app,/j\.status==='paused'\?'实验已暂停'/);
});
test('the English texts',()=>{
 const {FM27EnglishMessages:whole,FM27English:words}=messages.window;
 const text=key=>whole[key]??Object.values(messages.window).find(table=>table?.[key])?.[key];
 assert.deepEqual(['暂停','继续','已暂停','实验已暂停','正在暂停…','已暂停 {} / 约 {}'].map(text),['Pause','Resume','Paused','Experiment paused','Pausing…','Paused {} of about {}']);
});
