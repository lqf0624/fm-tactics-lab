const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),read=file=>fs.readFileSync(path.join(ui,file),'utf8').replaceAll('\r\n','\n');
const part=(file,start,end)=>{const text=read(file),at=text.indexOf(start);assert.ok(at>=0,start);return text.slice(at,text.indexOf(end,at));};
const tactic=(duty,name='T')=>({tactic_name:name,phases:[[{role:'CentreBack',duty}],[]]});
const scenario=(duty,name)=>({teams:[tactic(duty,name),tactic('4194304')]});
function page(stored={},more={}){
 const store=new Map(Object.entries(stored).map(([key,value])=>[key,JSON.stringify(value)])),nodes={},calls=[];
 const c=vm.createContext({structuredClone,clone:value=>structuredClone(value),store,calls,confirm:()=>true,clearTimeout(){},toast:text=>calls.push('toast '+text),
  render(){},drawSaveMode(){},pollSave(){},initializeBoardRoster:async()=>{},save(){calls.push('save')},
  localStorage:{getItem:key=>store.get(key)??null,setItem:(key,value)=>store.set(key,value)},
  $:id=>nodes[id]??={hidden:true},
  editorRequest:async(url,data)=>{calls.push(url);const value=structuredClone(data),roles=[];
   value.teams.forEach((team,side)=>team.phases.forEach(cells=>cells.forEach(cell=>{if(cell.duty==='0'){cell.duty='2097152';roles.push(side+team.tactic_name)}})));
   return {scenario:value,...(roles.length?{duty_correction:{roles,instructions:[]}}:{})}}});
 vm.runInContext('let state=null,reference=null,saveMode="free",activeJob=null,saveLoaded=null,saveTimer,side,slot,player;'
  +part('app.js','async function api(','function save()')
  +part('save-mode.js','function referenceIsImported','function updateRunContext')
  +part('save-mode.js','function saveModeDraft','function rememberCareerContext')
  +part('save-mode.js','async function setSaveMode','function storedTacticChoice'),c);
 return {c,store,nodes,calls,run:code=>vm.runInContext(code,c)};
}
const duty=value=>value.teams[0].phases[0][0].duty;
test('stored state and reference are corrected, written back and reported once',async()=>{
 const p=page({'fm27-lab-state-v1':scenario('0'),'fm27-mode-reference-free':scenario('0')});
 assert.equal(duty(await p.run("storedScenario('fm27-lab-state-v1')")),'2097152');
 assert.equal(duty(await p.run('restoreComparisonReference()')),'2097152');
 assert.equal(duty(JSON.parse(p.store.get('fm27-lab-state-v1'))),'2097152');
 assert.equal(duty(JSON.parse(p.store.get('fm27-mode-reference-free'))),'2097152');
 assert.equal(p.nodes['#duty-notice'].hidden,false);
 assert.match(p.nodes['#duty-notice-text'].innerHTML,/ 1 个角色/); // the same slot of the same tactic
 p.nodes['#dismiss-duty-notice'].onclick();
 await p.run("storedScenario('fm27-lab-state-v1')");
 assert.equal(p.nodes['#duty-notice'].hidden,true);
});
test('start-up reads the state through the correction',()=>{
 assert.match(read('app.js'),/const saved=await storedScenario\('fm27-lab-state-v1'\);if\(saved\)state=await restoreScenario\(saved\)/);
});
test('changing mode corrects its draft and reference',async()=>{
 const p=page({'fm27-mode-draft-save':scenario('0','D'),'fm27-mode-reference-save':scenario('0','R')});
 p.run(`state=${JSON.stringify(scenario('8388608','Mine'))}`);
 await p.run("setSaveMode('save')");
 assert.equal(p.run('saveMode'),'save');
 assert.equal(p.run('state.teams[0].tactic_name+state.teams[0].phases[0][0].duty'),'D2097152');
 assert.equal(p.run('reference.teams[0].tactic_name+reference.teams[0].phases[0][0].duty'),'R2097152');
 assert.match(p.nodes['#duty-notice-text'].innerHTML,/ 2 个角色/);
 await p.run("setSaveMode('free')");
 assert.equal(p.run('state.teams[0].tactic_name+state.teams[0].phases[0][0].duty'),'Mine8388608');
});
test('a stored tactic without duty 0 is read as before',async()=>{
 const p=page({'fm27-mode-draft-save':scenario('33554432','D')});p.run(`state=${JSON.stringify(scenario('8388608'))}`);
 await p.run("setSaveMode('save')");
 assert.equal(p.run('state.teams[0].phases[0][0].duty'),'33554432');
 assert.ok(!p.calls.includes('/api/validate'));assert.notEqual(p.nodes['#duty-notice']?.hidden,false);
});
test('the team kept from the save is corrected and still recognised as imported',async()=>{
 const p=page({'fm27-career-original':tactic('0','Own'),'fm27-mode-reference-save':scenario('0','Own')});
 p.run(`state=${JSON.stringify(scenario('8388608'))};saveMode='save'`);
 p.c.result=await p.run('restoreComparisonReference()');p.run('reference=result');
 assert.equal(p.run('referenceIsImported()'),true);
 assert.equal(p.run("JSON.parse(localStorage.getItem('fm27-career-original')).phases[0][0].duty"),'2097152');
});
test('the notice in English',async()=>{
 const c=vm.createContext({window:{},navigator:{language:'en'},document:{documentElement:{nodeType:1,childNodes:[],matches:()=>false,hasAttribute:()=>false}},
  fetch:async()=>({ok:true,json:async()=>({language:'en'})}),MutationObserver:class{observe(){}disconnect(){}}});
 for(const file of ['desktop-transport.js','i18n-messages.js','i18n-en.js','i18n.js'])vm.runInContext(read(file),c);
 await c.window.FM27I18n.ready;
 const p=page();p.run("showDutyCorrection({roles:['a'],instructions:['a']})");
 const english=()=>[...p.nodes['#duty-notice-text'].innerHTML.matchAll(/<span>(.*?)<\/span>/g)].map(m=>c.window.FM27I18n.translate(m[1]));
 assert.deepEqual(english(),['Corrected the duty of 1 role saved by an older version.','1 player instruction those roles do not allow went back to the role preset.']);
 p.run("showDutyCorrection({roles:['b'],instructions:['b']})");
 assert.deepEqual(english(),['Corrected the duty of 2 roles saved by an older version.','2 player instructions those roles do not allow went back to the role preset.']);
 // Sentences the duty and history work added are translated whole.
 for(const text of ['此实验改变的角色在比赛中没有职责值，结果不适用于职责正确的同一战术。','此实验改变的角色在比赛中没有职责值，无法继续；请新建实验','半后卫：职责值未知，按应用一贯的方式测试','正在加载实验…','无法读取实验记录。x'])
  assert.doesNotMatch(c.window.FM27I18n.translate(text),/[\u3400-\u9fff]/,text);
});
