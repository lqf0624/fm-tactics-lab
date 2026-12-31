// Lab dialogs keep their choices for the session: saved as the dialog closes, put back when it opens, cleared by Reset.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),read=name=>fs.readFileSync(path.join(ui,name),'utf8');
const source=read('tactical-analysis.js');
const field=(name,value,more={})=>({tagName:'INPUT',type:'number',value,attributes:[{name:'class'},{name:'data-lab-'+name}],getAttribute:()=>'',...more});
const menu=(name,value,values)=>field(name,value,{tagName:'SELECT',type:'select-one',options:values.map(value=>({value,disabled:false}))});
const tick=(name,checked,key='')=>field(name,'on',{type:'checkbox',checked,getAttribute:()=>key});
function dialog(){
 const all=[menu('side','0',['0','1']),tick('both',true),menu('phase','0',['0','1','both']),field('discovery','8'),tick('kind',true,'role'),tick('kind',false,'team'),
  menu('slot','all',['all']),field('file','x',{type:'file'}),field('seed','7')];
 const d={all,closed:0,listeners:{},querySelectorAll:()=>all,querySelector:selector=>all.find(element=>selector==='[data-lab-'+element.attributes[1].name.slice(9)+']'),
  close(){this.closed++},addEventListener(name,run){this.listeners[name]=run}};
 d.get=(name,key)=>all.find(element=>element.attributes[1].name==='data-lab-'+name&&(key===undefined||element.getAttribute()===key));
 return d;
}
const c=vm.createContext({state:{teams:[{name:'A',lineup:[0,1],phases:[[{position:'GK'},{position:'ST'}]]}]}});
vm.runInContext(source.slice(source.indexOf('const labChoices'),source.indexOf('function openTacticalLab'))+';globalThis.labChoices=labChoices',c);
function open(career){
 const d=dialog(),seen={conditions:null,extra:null,stale:null,rows:['own']};
 const memory=c.labMemory('lab',d,'lab',{career,skip:['seed'],
  conditions:{choices:()=>({matchups:['even','favourite']}),restore:saved=>seen.conditions=saved},
  opponents:{get:()=>seen.rows,set:rows=>seen.rows=rows},
  extra:{save:()=>({positions:['DL']}),load:(saved,stale)=>{seen.extra=saved;seen.stale=stale}}});
 return {d,seen,memory};
}
// Nothing saved: opening changes nothing.
let first=open();first.memory.restore();
assert.equal(first.d.get('phase').value,'0');assert.equal(first.seen.conditions,null);
// Choices are saved when the page closes the dialog, and when Esc does (the cancel event), once.
first.d.get('side').value='1';first.d.get('both').checked=false;first.d.get('phase').value='both';first.d.get('discovery').value='20';first.d.get('kind','team').checked=true;first.d.get('seed').value='99';
first.d.listeners.cancel();
first.d.get('discovery').value='21';first.d.close();
assert.equal(first.d.closed,1);
assert.equal(c.labChoices.lab.fields['discovery='],'20');
assert.deepEqual(Object.keys(c.labChoices.lab.fields).sort(),['discovery=','kind=role','kind=team','phase=','slot=']);
assert.deepEqual(JSON.parse(JSON.stringify(c.labChoices.shared)),{side:'1',both:false,conditions:{matchups:['even','favourite']}});
// Opened again: fields, the shared team and venues, the conditions and the dialog's own extras return.
let second=open();second.memory.restore();
assert.deepEqual([second.d.get('side').value,second.d.get('both').checked,second.d.get('phase').value,second.d.get('discovery').value,second.d.get('kind','team').checked,second.d.get('seed').value],['1',false,'both','20',true,'7']);
assert.deepEqual({...second.seen.conditions},{matchups:['even','favourite']});
assert.deepEqual([...second.seen.extra.positions],['DL']);assert.equal(second.seen.stale,false);
// A menu keeps its own value when the saved one is no longer offered.
c.labChoices.lab.fields['slot=']='9';second=open();second.memory.restore();assert.equal(second.d.get('slot').value,'all');
// Another shape, or another tested team: places on the pitch are dropped.
c.state.teams[0].phases[0][1].position='AMC';second=open();second.memory.restore();assert.equal(second.seen.stale,true);
c.state.teams[0].phases[0][1].position='ST';c.labChoices.shared.side='0';second=open();second.memory.restore();assert.equal(second.seen.stale,true);
// Another lab finds the shared choices but none of its own.
const other=dialog();let loaded=false;
c.labMemory('best',other,'lab',{conditions:{choices:()=>({}),restore(){}},extra:{save:()=>({}),load(){loaded=true}}}).restore();
assert.equal(other.get('both').checked,false);assert.equal(other.get('discovery').value,'8');assert.equal(loaded,false);
// Save opponents are kept for the same save and club only.
let career=open('save/1');career.seen.rows=['x','y'];career.d.close();
career=open('save/1');career.memory.restore();assert.deepEqual([...career.seen.rows],['x','y']);
career=open('save/2');career.memory.restore();assert.deepEqual(career.seen.rows,['own']);
// Reset forgets this dialog and the shared choices, closes without saving and opens again.
let opened=0;second=open();second.d.get('discovery').value='50';second.memory.reset(()=>opened++);
assert.deepEqual([opened,second.d.closed,'lab' in c.labChoices,'shared' in c.labChoices],[1,1,false,false]);
// All three dialogs use it, each with a Reset button; the shared block can give and take its choices.
for(const [file,key,prefix] of [['tactical-analysis.js','lab','lab'],['best-tactic.js','best','best'],['attribute-analysis.js','attribute','screen']]){
 const text=read(file);
 assert.ok(text.includes(`labMemory('${key}',dialog,'${prefix}'`),file);assert.ok(text.includes(`data-${prefix}-reset>重置</button>`),file);assert.ok(text.includes('memory.restore()'),file);
}
assert.match(read('tactic-pool.js'),/choices:\(\)=>/);assert.match(read('tactic-pool.js'),/restore\(saved\)\{/);
console.log('Lab choices kept, shared, dropped when stale and reset verified');
