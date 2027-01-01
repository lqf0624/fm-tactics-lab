// The team quality checklist of the run bar: choices, request, summary, total and its English.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),read=name=>fs.readFileSync(path.join(ui,name),'utf8').replaceAll('\r\n','\n');
const source=read('save-mode.js'),pool=read('tactic-pool.js');
const cut=(text,from,to)=>{const a=text.indexOf(from),b=text.indexOf(to,a);assert.ok(a>=0&&b>a,from);return text.slice(a,b);};
const inputs=['','underdog','even','favourite'].map(value=>({value,checked:!value}));
const nodes={'#run-matchup-list':{querySelectorAll:q=>inputs.filter(input=>!q.includes(':checked')||input.checked),addEventListener(){},matches:()=>false},
 '#run-matchup-text':{},'#run-venues':{value:''},'#compare':{checked:false},'#count':{value:'100',checkValidity:()=>true}};
const c=vm.createContext({$:id=>nodes[id],window:{addEventListener(){}},saveMode:'free',saveChosen:new Set([1,2]),careerTwoRounds:false,runMatchCount:{},
 catalog:{lab_matchups:[['underdog',169],['even',138],['favourite',119]].map(([id,opponent_ca])=>({id,tested_ca:138,opponent_ca}))}});
vm.runInContext(cut(pool,'const labMatchupNames','function labConditions')+cut(source,'const qualityList','const familiarityInputs')+cut(source,'function updateSaveTotal',"$('#count').addEventListener")
 +cut(source,'function runConditionsText','function historicalConditions'),c);
const plain=value=>JSON.parse(JSON.stringify(value)),text=()=>nodes['#run-matchup-text'].textContent;
const tick=(value,checked=true)=>{const target=inputs.find(input=>input.value===value);target.checked=checked;nodes['#run-matchup-list'].onchange({target});};
c.updateSaveTotal();assert.equal(c.runMatchCount.textContent,'预计 100 场');assert.deepEqual(plain(c.runConditions()),{});
tick('favourite');assert.equal(text(),'优势：CA 138 对 119');assert.equal(inputs[0].checked,false);assert.equal(c.runMatchCount.textContent,'预计 100 场');
tick('underdog');assert.equal(text(),'劣势 + 优势');assert.deepEqual(plain(c.runConditions()),{matchups:['underdog','favourite']});
tick('even');assert.equal(text(),'三种全选');assert.equal(c.runMatchCount.textContent,'100 × 3 种实力 = 300 场');
nodes['#compare'].checked=true;c.updateSaveTotal();assert.equal(c.runMatchCount.textContent,'100 × 2 套战术 × 3 种实力 = 600 场');
nodes['#run-venues'].value='both';c.updateSaveTotal();const longest=c.runMatchCount.textContent;assert.equal(longest,'100 × 2 套战术 × 2 个场地 × 3 种实力 = 1200 场');
assert.deepEqual(plain(c.runConditions()),{matchups:['underdog','even','favourite'],home_away:true});
c.saveMode='save';c.updateSaveTotal();assert.equal(c.runMatchCount.textContent,'预计 400 场');c.saveMode='free';
tick('');assert.equal(text(),'不变');assert.deepEqual(inputs.map(input=>input.checked),[true,false,false,false]);
tick('',false);assert.equal(inputs[0].checked,true);
const rows=c.catalog.lab_matchups;
assert.deepEqual(plain(c.runConditionsText({run_conditions:{matchup:null,matchups:rows.slice(0,2),home_away:false}})),['球队实力 劣势 + 势均力敌']);
assert.deepEqual(plain(c.runConditionsText({run_conditions:{matchup:rows[0],home_away:true}})),['球队实力 劣势：CA 138 对 169','主客场各测']);
(async()=>{
 const doc={readyState:'complete',documentElement:{},addEventListener(){}};
 const w={},e=vm.createContext({window:w,document:doc,navigator:{language:'en'},Node:{},MutationObserver:class{observe(){}disconnect(){}},editorRequest:async()=>({language:'en'}),NodeFilter:{}});
 doc.documentElement={nodeType:1,matches:()=>true};
 for(const name of ['i18n-messages.js','i18n-en.js','i18n.js'])vm.runInContext(read(name),e);
 await w.FM27I18n.ready;
 const t=x=>w.FM27I18n.translate(x);
 for(const [zh,en] of [['三种全选','All three'],['劣势 + 势均力敌','Underdog + Even'],['劣势 + 优势','Underdog + Favourite'],['势均力敌 + 优势','Even + Favourite'],
  ['球队实力 三种全选','Team quality: All three'],['球队实力 劣势 + 势均力敌','Team quality: Underdog + Even'],['球队实力 势均力敌 + 优势','Team quality: Even + Favourite'],
  ['100 × 3 种实力 = 300 场','100 × 3 qualities = 300 matches'],['100 × 2 套战术 × 3 种实力 = 600 场','100 × 2 tactics × 3 qualities = 600 matches'],
  ['100 × 2 个场地 × 3 种实力 = 600 场','100 × 2 venues × 3 qualities = 600 matches'],[longest,'100 × 2 tactics × 2 venues × 3 qualities = 1200 matches'],['各球队实力的结果','Results by team quality']])assert.equal(t(zh),en);
 console.log('Team quality checklist verified');
})().catch(error=>{console.error(error);process.exit(1);});
