const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui');
const read=file=>fs.readFileSync(path.join(ui,file),'utf8');
function fragment(file,start,end){const text=read(file);return text.slice(text.indexOf(start),text.indexOf(end,text.indexOf(start)));}
if(!fs.existsSync(path.join(ui,'catalog.json'))){console.log('Skipped: needs the private inputs, see docs/DEVELOPMENT.md');process.exit(0);}
const catalog=JSON.parse(read('catalog.json'));
catalog.role_duties=Object.fromEntries(Object.entries(JSON.parse(read('role_duties.json'))).map(([role,row])=>[role,row.duty]));
catalog.pi_policy_version='1b000000';
function page(){
 const cell={position:'DMC',role:'DefensiveMidfielder',duty:'2097152',instructions:Object.fromEntries(catalog.player_instructions.map(g=>[g.id,0]))};
 const c=vm.createContext({catalog,esc:String,phase:0,slot:5,side:0,view:'tactics',saves:0,render(){},save(){},bind(){},
  state:{rules:'game',teams:[{phases:[[cell],[]]}]},positions:()=>Object.fromEntries(catalog.positions.map(p=>[p.id,p])),
  current:()=>cell,defaults:{},$$:()=>[],controls:{},document:{createElement:()=>({})}});
 c.$=id=>c.controls[id];
 vm.runInContext(fragment('app.js','function giveRole','const POS_ATTR'),c);
 vm.runInContext(fragment('advanced.js','const PI_GROUPS','function harmonizeAll'),c);
 vm.runInContext(fragment('advanced.js','function policyControls','const lineup=').replace(/\n[^\n]*$/,'')+'\n}',c);
 return {c,cell};
}
test('choosing a role sets its own duty before its instructions are checked',()=>{
 const {c,cell}=page(),label={html:'',insertAdjacentHTML(_,html){this.html+=html}};
 const selector=c.controls['#slot-role']={closest:()=>label};
 const wrong=catalog.pi_policies['0:DMC:DeepLyingPlaymaker:0']['1b000000'],right=catalog.pi_policies['0:DMC:DeepLyingPlaymaker:4194304']['1b000000'];
 const value=[...right].findIndex((x,i)=>x==='3'&&wrong[i]==='0');
 assert.equal(catalog.player_instructions.find(g=>g.options.some(o=>o.id===value)).id,8);
 cell.instructions[8]=value;
 c.policyControls();
 selector.onchange({target:{value:'DeepLyingPlaymaker'}});
 assert.equal(cell.role,'DeepLyingPlaymaker');assert.equal(cell.duty,'4194304');
 assert.equal(cell.instructions[8],0);
 assert.equal(label.html,'');
});
test('a role the new place does not offer is replaced together with its duty',()=>{
 const {c,cell}=page();cell.position='AMC';
 c.harmonizeCell(cell,0,5,0);
 assert.equal(cell.role,'AttackingMidfielder');assert.equal(cell.duty,'8388608');
});
test('a role that stays keeps its stored duty',()=>{
 const {c,cell}=page();cell.duty='33554432';
 c.giveRole(cell,'DefensiveMidfielder');assert.equal(cell.duty,'33554432');
});
test('a role with no known duty keeps 0 and is named on the page',t=>{
 const own=catalog.role_duties.HalfBack;assert.equal(own,'2097152');delete catalog.role_duties.HalfBack;t.after(()=>{catalog.role_duties.HalfBack=own});
 const {c,cell}=page(),label={html:'',insertAdjacentHTML(_,html){this.html+=html}};
 c.controls['#slot-role']={closest:()=>label};
 c.giveRole(cell,'HalfBack');assert.equal(cell.duty,'0');
 c.policyControls();
 assert.match(label.html,/职责值未知，按应用一贯的方式测试/);
});
test('no page code writes a role without its duty',()=>{
 for(const file of fs.readdirSync(ui).filter(name=>name.endsWith('.js')))
  assert.doesNotMatch(read(file).replace(/function giveRole.*/,''),/\.duty='0'|\.role=(?!=)/,file);
});
