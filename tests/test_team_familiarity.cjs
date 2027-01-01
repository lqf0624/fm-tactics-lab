// Whole-team familiarity, the goalkeeper check before a run, and the lab's texts.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui');
const read=file=>fs.readFileSync(path.join(ui,file),'utf8');
const KEEPER=[20,...Array(14).fill(1)],OUTFIELD=[1,1,...Array(13).fill(20)];
const player=(id,familiarity)=>({native_id:id,name:'P'+id,attributes:[...familiarity,...Array(54).fill(60)],native_profile:{}});
function setup(){
 // Thirteen players: a goalkeeper, ten outfield starters, a substitute goalkeeper, a forward.
 const team=base=>({lineup:[...Array(11).keys()],players:[player(base,[18,...Array(14).fill(1)]),
  ...Array.from({length:10},(_,i)=>player(base+1+i,[1,...Array(14).fill(9)])),
  player(base+11,[17,...Array(14).fill(2)]),player(base+12,[1,...Array(14).fill(5)])]});
 const defaults={teams:[team(100),team(200)]};
 const c=vm.createContext({state:structuredClone(defaults),defaults,side:0,reference:null,saveMode:'free',
  clone:structuredClone,save(){},render(){},toast(text){c.message=text;},storeComparisonReference(){},
  sideName:s=>s?'客队':'主队',syncMatchFromSquad(){},document:{},
  catalog:{attributes:[],positions:[]},$:()=>({checked:false}),playersView(){},bind(){},team:()=>c.state.teams[c.side]});
 vm.runInContext(read('team-bulk.js'),c);
 c.familiarity=s=>c.state.teams[s].players.map(p=>p.attributes.slice(0,15));
 return c;
}
const expected=Array.from({length:13},(_,i)=>i===0||i===11?KEEPER:OUTFIELD);
test('one click sets every familiarity and undo restores it',()=>{
 const c=setup(),before=structuredClone(c.state);
 c.setTeamFamiliarity([0]);
 assert.deepEqual(c.familiarity(0),expected);
 assert.deepEqual(structuredClone(c.state.teams[1]),before.teams[1]);
 c.undoTeamBulk();
 assert.deepEqual(structuredClone(c.state),before);
 c.setTeamFamiliarity([0,1]);
 assert.deepEqual(c.familiarity(0),expected);assert.deepEqual(c.familiarity(1),expected);
});
test('substitute goalkeepers are recognised after everyone was given goalkeeper 20',()=>{
 const c=setup();c.state.teams[0].players.forEach(p=>{p.attributes[0]=20;});
 c.setTeamFamiliarity([0]);
 assert.deepEqual(c.familiarity(0),expected);
});
test('only outfield starters with goalkeeper familiarity are reported and fixed',()=>{
 const c=setup();
 assert.equal(c.keeperFamiliarityStarters([c.state]).length,0);
 for(const s of [0,1])c.state.teams[s].players.forEach(p=>{p.attributes[0]=20;});
 assert.equal(c.keeperFamiliarityStarters([c.state]).length,20);
 c.state.away_tactic_pool={enabled:true,entries:[]};
 assert.equal(c.keeperFamiliarityStarters([c.state]).length,10);
 delete c.state.away_tactic_pool;c.fixKeeperFamiliarity();
 assert.equal(c.keeperFamiliarityStarters([c.state]).length,0);
 assert.equal(c.state.teams[0].players[0].attributes[0],20);
});
