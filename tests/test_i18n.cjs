const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const ui = path.join(__dirname, '../src/tactics_ui');
function text(data, ignored=false){return {nodeType:3,data,parentElement:{closest:()=>ignored}};}
async function environment(system,browser){
 const title=text('战术板'), status=text('已选 19 队'), log=text('保持队形',true);
 const name=text('张 三（保持队形）');
 const control={nodeType:1,childNodes:[],value:'保持队形',attrs:{placeholder:'选择存档'},
  matches:()=>false,hasAttribute(k){return k in this.attrs;},getAttribute(k){return this.attrs[k];},setAttribute(k,v){this.attrs[k]=v;}};
 const root={nodeType:1,childNodes:[title,status,log,name,control],matches:()=>false,hasAttribute:()=>false};
 const original={teams:[{name:'张 三（保持队形）',instructions:{1:123},players:[{name:'张 三（保持队形）',attributes:[15,18]}]}]};
 const state=structuredClone(original);
 let callback;
 const context={window:{},navigator:{language:browser},document:{documentElement:root},state,
  fetch:async()=>({ok:true,json:async()=>({language:system})}),
  MutationObserver:class{constructor(fn){callback=fn;}observe(){}disconnect(){}}};
 vm.createContext(context);
 for(const file of ['desktop-transport.js','i18n-messages.js','i18n-en.js','i18n.js'])vm.runInContext(fs.readFileSync(path.join(ui,file),'utf8'),context);
 // Browser globals expose window properties as identifiers.
 await context.window.FM27I18n.ready;
 return {context,title,status,log,name,control,original,state,mutate:node=>callback([{type:'characterData',target:node}])};
}
(async()=>{
 // The OS setting overrides a browser with the opposite language.
 const en=await environment('en','zh-CN');
 // Populate the isolated window object as the browser would before re-evaluation.
 // Catalogue is referenced on window, so no global alias is needed.
 assert.equal(en.title.data,'Tactics board');
 assert.match(en.status.data,/Selected 19 teams/);
 assert.equal(en.name.data,'张 三（保持队形）');
 assert.equal(en.log.data,'保持队形');
 assert.equal(en.control.value,'保持队形');
 assert.equal(en.control.attrs.placeholder,'Choose save');
 assert.deepEqual(en.state,en.original);
 const translate=en.context.window.FM27I18n.translate;
 assert.equal(translate('普通联赛 / 洲际联赛阶段（13）'),'League / continental league phase (13)');
 assert.equal(translate('快速模式：本场未采集射手、助攻及红黄牌明细，比分与球队统计已核对。'),'Fast mode: scorers, assists and cards were not recorded for this match. The score and team statistics were checked.');
 assert.equal(translate('自定义'),'Custom');
 assert.equal(translate('保持队形'),'Hold Shape');
 assert.equal(translate('有球阶段配置'),'In-possession phase Configuration');
 assert.equal(translate('导入客队战术池'),'Import into away tactic pool');
 assert.equal(translate('主队球员 01'),'Home Player 01');
 assert.equal(translate('立刻反击'),'Counter-Attack');
 assert.equal(translate('重新组织防守'),'Regroup');
 assert.equal(translate('立即反抢'),'Counter-Press');
 assert.equal(translate('为每个对手生成主场和客场两套战术。首次运行较慢。'),
  'Creates a home and an away tactic for each opponent. The first run is slower.');
 assert.equal(translate('比赛样本缺少球员资料'),"The match sample is missing the player's data");
 // A saved experiment's failure text reads the same as a new one's.
 for(const end of ['','，未自动重跑整场比赛'])assert.equal(translate('3项原生比赛或数据校验失败；现场与原种子保留'+end),'3 matches failed simulation or data checks. Their files and seeds were kept');
 en.status.data='正在模拟 2 / 6';en.mutate(en.status);
 assert.equal(en.status.data,'Simulating 2 / 6');
 en.mutate(en.status);assert.equal(en.status.data,'Simulating 2 / 6');
 en.state.teams[0].players[0].name='保持队形（测试）';
 en.name.data='保持队形（测试）';en.mutate(en.name);
 assert.equal(en.name.data,'保持队形（测试）');
 const zh=await environment('zh-CN','en-US');
 assert.equal(zh.title.data,'战术板');assert.equal(zh.control.attrs.placeholder,'选择存档');
 const dictionary=en.context.window.FM27English;
 // English role names follow the game: unique within a phase and the words of the role's id.
 // The catalogue is one of the private inputs (docs/DEVELOPMENT.md); without it these checks are left out.
 if(fs.existsSync(path.join(ui,'catalog.json'))){
 const catalog=JSON.parse(fs.readFileSync(path.join(ui,'catalog.json'),'utf8'));
 const plain=text=>text.toLowerCase().replace(/[^a-z]/g,'');
 const exceptions={OPLineKeeper:'Line-Holding Keeper',OPWideCoverCentralMidfielder:'Wide Covering Central Midfielder',OPWideCoverDefensiveMidfielder:'Wide Covering Defensive Midfielder'};
 for(const phase of [0,1]){
  const seen=new Map();
  for(const role of catalog.roles.filter(role=>role.phase===phase)){
   const name=dictionary[role.label];
   assert.ok(name,`No English name for ${role.id}`);
   assert.ok(!seen.has(name),`${role.id} and ${seen.get(name)} are both "${name}"`);
   seen.set(name,role.id);
   if(exceptions[role.id])assert.equal(name,exceptions[role.id]);
   else assert.equal(plain(name),plain(role.id.replace(/^OP/,'')),`${role.id} is "${name}"`);
  }
 }
 // Mentalities and instructions are named by id, as the game names them: unique within a group,
 // a team group by the words of its id, every option by a name.
 const named=en.context.window.FM27EnglishCatalog,unique=names=>assert.equal(new Set(names).size,names.length,names.join(', '));
 assert.deepEqual(catalog.mentalities.map(item=>named.mentalities[item.id]),['Very Defensive','Defensive','Cautious','Balanced','Positive','Attacking','Very Attacking']);
 for(const kind of ['team','player'])for(const group of catalog[kind+'_instructions']){
  const names=named[kind][group.id];
  assert.ok(names.label);
  unique(group.options.map(option=>names.options[option.id]));
  for(const option of group.options)assert.ok(names.options[option.id]);
 }
 unique(catalog.team_instructions.map(group=>named.team[group.id].label));
 // In English the catalogue carries these names, and a lab row's phrases resolve through them.
 const i18n=en.context.window.FM27I18n,copy=i18n.catalogue(JSON.parse(JSON.stringify(catalog)));
 assert.equal(copy.mentalities[1].label,'Defensive');
 assert.equal(translate('防守'),'Defending');
 assert.equal(i18n.instruction('team','球门球','短传'),'Short');
 assert.equal(i18n.instruction('team','传球方式','短传'),'Shorter');
 assert.equal(i18n.instruction('team','球门球'),'Goal Kicks');
 assert.equal(i18n.instruction('player','角色','中锋'),'中锋');
 // The mentality is offered to the labs as a team setting and takes the game's seven names.
 assert.equal(i18n.instruction('team','比赛心态'),'Mentality');
 assert.deepEqual(catalog.mentalities.map(item=>i18n.instruction('team','比赛心态',item.label)),['Very Defensive','Defensive','Cautious','Balanced','Positive','Attacking','Very Attacking']);
 assert.equal(zh.context.window.FM27I18n.catalogue(JSON.parse(JSON.stringify(catalog))).mentalities[1].label,'防守');
 // Slot names are unique, cover every slot and never read as a role name, the goalkeeper apart.
 const slots=en.context.window.FM27EnglishPositions,roleNames=new Set(catalog.roles.map(role=>dictionary[role.label]));
 assert.deepEqual(Object.keys(slots).sort(),catalog.positions.map(position=>position.id).sort());
 assert.equal(new Set(Object.values(slots)).size,catalog.positions.length);
 assert.deepEqual(Object.values(slots).filter(name=>roleNames.has(name)).sort(),['Attacking Midfielder','Central Midfielder','Centre-Back','Defensive Midfielder','Goalkeeper']);
 // The board's short names cover every slot and stay short.
 const board=en.context.window.FM27EnglishBoardPositions;
 assert.deepEqual(Object.keys(board).sort(),catalog.positions.map(position=>position.id).sort());
 for(const name of Object.values(board))assert.ok(name.length<=18&&!/[\u3400-\u9fff]/.test(name),name);
 }
 const messages=en.context.window.FM27EnglishMessages;
 // i18n.js reuses whole Chinese messages of three characters or more as words.
 const words=word=>dictionary[word]||word.length>2&&messages[word];
 // Any other run must stand inside a complete message, not only share its words.
 const inMessage=(text,at,word)=>Object.keys(messages).some(key=>{
  for(let i=key.indexOf(word);i>=0;i=key.indexOf(word,i+1))if(text.startsWith(key,at-i))return true;
  return false;
 });
 for(const filename of fs.readdirSync(ui).filter(f=>/\.(js|html)$/.test(f)&&!f.startsWith('i18n'))){
  let text=fs.readFileSync(path.join(ui,filename),'utf8');
  const missing=body=>[...body.matchAll(/[\u3400-\u9fff]+/g)].filter(m=>!words(m[0])&&!inMessage(body,m.index,m[0])).map(m=>m[0]);
  // Innermost values become {}, as in the message keys, so nested templates are read as well.
  let left=missing(text);
  for(let next;left.length&&(next=text.replace(/\$\{[^{}]*(?:\{\}[^{}]*)*\}/g,'{}'))!==text;text=next){
   const still=new Set(missing(next));left=left.filter(word=>still.has(word));
  }
  assert.deepEqual(left,[],`Missing translation in ${filename}`);
 }
 // Text built from values is only visible once rendered, so render a lab report.
 const report=en.context;
 Object.assign(report,{FM27I18n:report.window.FM27I18n,catalog:{attributes:[{label:'Passing'}],lab_matchups:[]},roles:()=>({Forward:{label:'Forward'}}),
  resultsView:()=>'',tacticsView:()=>'',bind:()=>{},poll:async()=>{},esc:String,$:()=>null});
 const pool=fs.readFileSync(path.join(ui,'tactic-pool.js'),'utf8');
 vm.runInContext(pool.slice(pool.indexOf('const labMatchupNames'),pool.indexOf('function labConditions(')),report);
 vm.runInContext(pool.slice(pool.indexOf('const labOpponentName'),pool.indexOf('const updateRandomPosition')),report);
 const results=fs.readFileSync(path.join(ui,'experiment-results.js'),'utf8');
 vm.runInContext(results.slice(results.indexOf('const abT95'),results.indexOf('// Matches from the tested team')),report);
 vm.runInContext(fs.readFileSync(path.join(ui,'attribute-analysis.js'),'utf8'),report);
 const metric={delta:.1,standard_error:.01};
 const row={slot:0,attribute:0,player:'Player',before:60,after:75,phases:[{position:'ST',role:'Forward'},{position:'ST',role:'Forward'}],
  n:4,selected:true,recommended:false,lower:.1,upper:.2,xg_difference_per_three:.1,xg_difference_per_point:.03,standard_error:.01,
  exploration:{n:4,metrics:{xg_difference:metric}},
  metrics:Object.fromEntries(['goals_for','goals_against','xg','xga','xg_difference'].map(k=>[k,metric])),
  opponents:['underdog','even','favourite'].map((matchup,i)=>({name:'Opponent',delta:.12,n:4,matchup,reverse:i%2}))};
 const html=report.attributeScreenReport({id:'x',name:'Test',status:'complete',completed:8,total:8,attribute_report:[row],
  attribute_screen:{schema:2,side:0,home_away:true,players:'automatic',matchups:[],tested_slots:[0],cases:[row],opponent_names:['Opponent'],seed_count:4,
   exploration_seeds:[1,2,3,4],validation_seeds:[5,6,7,8],candidate_threshold:.02,strong_threshold:.05,candidate_limit:5,recommendation_limit:3}});
 const shown=html.split(/<[^>]*>/).filter(piece=>/[\u3400-\u9fff]/.test(piece)).map(piece=>translate(piece));
 assert.ok(shown.length>10);
 assert.deepEqual(shown.filter(piece=>/[\u3400-\u9fff]/.test(piece)),[]);
 console.log('OS language, dynamic rendering, native values, names and transition labels verified');
})().catch(error=>{console.error(error);process.exitCode=1;});
