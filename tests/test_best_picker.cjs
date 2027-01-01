// Find best tactic: the places a player may move to, chosen on one pitch per phase.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const {test}=require('node:test');
const ui=path.join(__dirname,'../src/tactics_ui'),read=name=>fs.readFileSync(path.join(ui,name),'utf8');
if(!fs.existsSync(path.join(ui,'catalog.json'))){console.log('Skipped: needs the private inputs, see docs/DEVELOPMENT.md');process.exit(0);}
const catalog=JSON.parse(read('catalog.json'));
const attack=['GK','DL','DCL','DCR','DR','MCL','MCR','AML','AMC','AMR','ST'];
const defend=['GK','DL','DCL','DCR','DR','MCL','MCR','ML','AMC','MR','ST'];
function open({labChoices={},second=defend}={}){
 const sent=[],elements=new Map();
 const attributes=text=>Object.fromEntries([...text.matchAll(/([\w-]+)(?:="([^"]*)")?/g)].map(m=>[m[1],m[2]??'']));
 const element=(selector,more={})=>{
  if(!elements.has(selector))elements.set(selector,{selector,innerHTML:'',textContent:'',hidden:false,disabled:false,value:'',checked:false,options:[],selectedOptions:[],
   contains:()=>false,focus(){},
   querySelector:s=>element(s),
   querySelectorAll(){return this.buttons();},
   // Kept for one drawing, so that a handler set by the page is found again.
   buttons(){if(this.drawn!==this.innerHTML){this.drawn=this.innerHTML;this.list=[...this.innerHTML.matchAll(/<button ([^>]*)>(.*?)<\/button>/gs)].map(m=>{
    const a=attributes(m[1]);return {...a,text:m[2].replace(/<[^>]*>/g,' ').replace(/\s+/g,' ').trim(),disabled:'disabled' in a,dataset:{bestPlace:a['data-best-place'],bestPlayer:a['data-best-player']}};});}return this.list;},
   ...more});
  return elements.get(selector);
 };
 const get=name=>element(`[data-best-${name}]`);
 get('side').value='0';get('phase').value='both';get('both').checked=true;get('experimental').checked=true;element('[data-best-kind="position"]').checked=true;
 const mover=get('mover');let html='';
 Object.defineProperty(mover,'innerHTML',{get:()=>html,set(value){html=value;this.value=value.match(/value="(\d+)"/)?.[1]??'';}});
 const dialog=element('dialog',{setAttribute(){},showModal(){this.open=true;},close(){},remove(){}});
 const cells=list=>list.map(position=>({position}));
 const team={name:'A',players:attack.map((_,i)=>({name:'P'+i})),lineup:attack.map((_,i)=>i),phases:[cells(attack),cells(second)]};
 let extra;
 const context=vm.createContext({tacticalLabNames:{},tacticalReport(){},bind(){},document:{createElement:()=>dialog,body:{append(){}},activeElement:null},
  saveMode:'',saveInfo:null,saveClub:null,saveLoaded:null,side:0,state:{teams:[team,team]},clone:value=>structuredClone(value),editableTeamSides:()=>[0,1],
  labTabs:()=>'',bindLabTabs(){},focusLabTab(){},select:()=>'',esc:String,displayName:player=>player.name,catalog,
  desktopPositionNames:Object.fromEntries(catalog.positions.map(p=>[p.id,'名'+p.id])),$:()=>({value:'1'}),clearTimeout(){},setTimeout(){},
  labConditions:()=>({payload:()=>({}),problem:()=>'',redraw(){}}),
  labMemory:(key,d,prefix,options)=>{extra=options.extra;return {restore(){if(labChoices.saved)extra.load(structuredClone(labChoices.saved),false);},reset(){}};},
  api:async(url,data)=>{sent.push(data);return {id:1};},poll:async()=>{}});
 vm.runInContext('var activeJob,polledJob,selectedJob,view;'+read('best-tactic.js')+';openBestTactic();',context);
 const pitch=phase=>element(`[data-best-place-pitch="${phase}"]`),place=(phase,id)=>pitch(phase).buttons().find(b=>b['data-best-place']===id);
 const form=element('form');
 return {element,get,pitch,place,
  tick:(phase,id)=>{const b=place(phase,id);assert.equal(b.disabled,false,`${phase} ${id}`);b.onclick();},
  player:slot=>get('pitch').buttons().find(b=>b.dataset.bestPlayer===String(slot)),
  move:slot=>{mover.value=String(slot);form.oninput({target:mover});},
  phase:value=>{get('phase').value=value;form.oninput({target:get('phase')});},
  shown:phase=>!element(`[data-best-phase-places="${phase}"]`).hidden,
  copy:phase=>element(`[data-best-copy="${phase}"]`),ticks:phase=>pitch(phase).buttons().filter(b=>b['aria-pressed']==='true').map(b=>b['data-best-place']).sort(),
  current:phase=>pitch(phase).buttons().filter(b=>b['aria-current']==='true').map(b=>b['data-best-place']),
  // Submitting sends what the estimate sends.
  send:async()=>{element('[type=submit]').disabled=false;await form.onsubmit({preventDefault(){}});return JSON.parse(JSON.stringify(sent.at(-1).positions));},saved:()=>JSON.parse(JSON.stringify(extra.save()))};
}
test('each pitch shows its own phase, with the chosen player highlighted on both',()=>{
 const p=open();p.move(7);
 assert.deepEqual([p.shown(0),p.shown(1)],[true,true]);
 assert.deepEqual([p.current(0),p.current(1)],[['AML'],['ML']]);
 for(const [phase,id] of [[0,'AML'],[1,'ML']]){
  const own=p.place(phase,id);
  assert.match(own.class,/lab-current/);assert.equal(own['aria-pressed'],undefined);assert.match(own.text,/P7 当前位置$/);assert.equal(own.disabled,true);
  assert.equal(own['aria-labelledby'],`best-phase-${phase} best-place-${phase}-${id}`);
 }
 // His place in one phase is free in the other, on both pitches at once.
 p.tick(0,'ML');p.tick(1,'AML');p.tick(1,'DMC');
 assert.deepEqual([p.ticks(0),p.ticks(1)],[['ML'],['AML','DMC']]);
 assert.match(p.get('mover').innerHTML,/有球 AML \/ 无球 ML · P7 · 已选位置：有球 1，无球 2</);
 assert.match(p.get('mover').innerHTML,/>名DL · P1</);
 // Another player: the highlight moves and his own ticks are shown.
 p.move(9);assert.deepEqual([p.current(0),p.current(1),p.ticks(0),p.ticks(1)],[['AMR'],['MR'],[],[]]);
 p.move(7);assert.deepEqual([p.current(0),p.current(1),p.ticks(0),p.ticks(1)],[['AML'],['ML'],['ML'],['AML','DMC']]);
 const css=read('fold.css');assert.match(css,/\.lab-position\.lab-current:disabled\{[^}]*background:[^}]*outline:/);
});
test('places of players who may not change are blocked in their own phase only, and their ticks are not sent',async()=>{
 const p=open();p.move(7);p.tick(0,'AMR');p.tick(1,'AMR');p.tick(1,'MR');
 p.player(9).onclick();p.move(7);
 assert.equal(p.place(0,'AMR').disabled,true);assert.equal(p.place(1,'AMR').disabled,false);assert.equal(p.place(1,'MR').disabled,true);
 assert.doesNotMatch(p.place(0,'AMR').class,/lab-current/);
 assert.deepEqual(await p.send(),{0:{},1:{7:['AMR']}});
});
test('copy adds to the other phase and says what it skipped',async()=>{
 const p=open();p.move(7);for(const id of ['ML','DMC','WBL'])p.tick(0,id);p.tick(1,'AML');
 p.copy(0).onclick();
 assert.deepEqual([p.ticks(0),p.ticks(1)],[['DMC','ML','WBL'],['AML','DMC','WBL']]);
 assert.equal(p.get('copied').textContent,'已复制到无球阶段：2 个位置，跳过 1 个不可用的位置');
 p.copy(1).onclick();assert.equal(p.get('copied').textContent,'已复制到有球阶段：2 个位置，跳过 1 个不可用的位置');
 p.move(9);assert.equal(p.get('copied').textContent,'');assert.equal(p.copy(0).disabled,true);
 assert.deepEqual(await p.send(),{0:{7:['ML','DMC','WBL']},1:{7:['AML','DMC','WBL']}});
});
test('one phase shows one pitch, and ticks survive switching',async()=>{
 const p=open();p.move(7);p.tick(0,'ML');p.tick(1,'DMC');
 p.phase('1');assert.deepEqual([p.shown(0),p.shown(1),p.copy(1).hidden],[false,true,true]);assert.deepEqual([p.current(1),p.ticks(1)],[['ML'],['DMC']]);
 assert.match(p.get('mover').innerHTML,/>名ML · P7 \(1\)</);assert.doesNotMatch(p.player(7).text,/有球|无球/);
 const saved=p.saved();
 assert.deepEqual(await p.send(),{1:{7:['DMC']}});
 p.phase('both');assert.deepEqual([p.ticks(0),p.ticks(1)],[['ML'],['DMC']]);
 const again=open({labChoices:{saved}});again.move(7);assert.deepEqual([again.ticks(0),again.ticks(1)],[['ML'],['DMC']]);
});
test('the player pitch says where a player stands in the other phase',()=>{
 const p=open();assert.equal(p.player(7).text,'AML P7 无球 ML');assert.equal(p.player(1).text,'DL P1');
 assert.equal(open({second:attack}).player(7).text,'AML P7');
});
test('places in either phase are enough',()=>{
 const p=open();assert.match(p.get('estimate').textContent,/请为至少一名球员/);
 p.move(7);p.tick(1,'DMC');assert.doesNotMatch(p.get('estimate').textContent,/请为至少一名球员/);
});
