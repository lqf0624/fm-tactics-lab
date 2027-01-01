// A/B summary numbers and 95% ranges on a fixed made-up result set.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),read=name=>fs.readFileSync(path.join(ui,name),'utf8');
const source=read('experiment-results.js'),labs=read('tactical-analysis.js');
const c=vm.createContext({isComparison:job=>job.mode==='comparison',esc:String,fmt:x=>Number(x).toFixed(2),pct:x=>(x*100).toFixed(1)+'%',FM27I18n:{language:'en',translate:x=>x}});
vm.runInContext(labs.slice(labs.indexOf('function sortHeader'),labs.indexOf('function jobProgress'))
 +source.slice(source.indexOf('const abT95'),source.indexOf('function experimentOverview'))
 +';globalThis.setSort=value=>abSort=value;globalThis.open=abOpen',c);
const near=(got,want)=>{assert.equal(got.length,want.length);got.forEach((value,index)=>assert.ok(Math.abs(value-want[index])<.0006,`${got} v ${want}`));};
// Opponent 0: B minus A in net xG is .2 .4 .6 .0; opponent 1: -.5 -.5 -.3 -.3.
const deltas=[[.2,.4,.6,0],[-.5,-.5,-.3,-.3]],runs=[];
const run=(variant,seed,entry,score,xg,xga)=>({variant,seed,tactic_pool_entry:{index:entry,name:['Press','Block'][entry],probability:.5},
 result:{score},statistics:{teams:variant.endsWith('_A')?[{xg:xga},{xg}]:[{xg},{xg:xga}]}});
deltas.forEach((values,entry)=>values.forEach((delta,index)=>{
 const seed=10*entry+(index>>1),venue=index%2?'A':'H',turn=score=>venue==='A'?[...score].reverse():score;
 runs.push(run('A_0_'+venue,seed,entry,turn([1,1]),1+index/10,1),run('B_0_'+venue,seed,entry,turn([2,1]),1+index/10+delta,1));
}));
const schedule=Object.fromEntries(['A_0_H','A_0_A','B_0_H','B_0_A'].map(label=>[label,{group:label[0],venue:label.at(-1),tested_side:+(label.at(-1)==='A'),opponent:null,opponent_key:'opponent'}]));
const job={mode:'comparison',runs,schedule,tactic_snapshots:{A:{name:'Old'},B:{name:'New'}}};
const {matches}=c.abMatches(job),total=c.abRow(matches),rows=c.abOpponents(matches);
assert.deepEqual([total.a.n,total.b.n,total.d.n,total.d.paired],[8,8,8,true]);
assert.deepEqual([total.a.wins,total.a.draws,total.b.wins,total.b.points,total.d.points,total.d.gd,total.d.wins],[0,8,8,3,2,1,8]);
near([total.a.xg,total.a.xga,total.a.xgd,total.b.xgd],[1.15,1,.15,.1]);
near(total.a.range,[.15-2.365*.119523/Math.sqrt(8),.15+2.365*.119523/Math.sqrt(8)]);
near([rows[0].d.xgd,...rows[0].d.range],[.3,-.1108,.7108]);
near([rows[1].d.xgd,...rows[1].d.range],[-.4,-.5837,-.2163]);
near([total.d.xgd],[-.05]);
assert.deepEqual([...rows.map(row=>row.name)],['Press','Block']);
near([c.abRow(rows[0].part.filter(m=>m.venue==='A')).d.xgd],[.2]);
// Different seeds: unpaired, Welch.
const apart=c.abDifference(matches.filter(m=>m.key==='0').map(m=>({...m,seed:m.seed+(m.group==='B'?100:0)})));
assert.equal(apart.paired,false);near([apart.xgd],[.3]);assert.ok(apart.range[0]<0&&apart.range[1]>.6);
// Critical values against published t tables.
near([1,10,11,20,30,100,1000].map(c.abCritical),[12.706,2.228,2.201,2.086,2.042,1.984,1.962]);
assert.match(c.abVerdict({range:[.1,.3]}),/B 更好/);assert.match(c.abVerdict({range:[-.3,-.1]}),/B 更差/);
assert.match(c.abVerdict({range:[-.1,.3]}),/没有明确差别/);assert.match(c.abVerdict({range:null}),/太少/);
const order=()=>{const html=c.abReport(job);return html.indexOf('>Press<')<html.indexOf('>Block<');};
c.setSort({key:'d.xgd',direction:1});assert.equal(order(),false);
c.setSort({key:'d.xgd',direction:-1});assert.equal(order(),true);
c.setSort({key:'name',direction:1});assert.equal(order(),false);c.setSort(null);assert.equal(order(),true);
assert.doesNotMatch(c.abReport(job),/ab-venue/);
c.open.add('0');assert.equal(c.abReport(job).match(/ab-venue/g).length,2);
assert.doesNotMatch(c.abReport(job),/NaN|undefined|null/);
// Quick runs without statistics, one venue, one opponent.
const plain={mode:'comparison',runs:['A','B'].map(variant=>({variant,seed:1,result:{score:[1,0]}}))};
assert.doesNotMatch(c.abReport(plain),/NaN|undefined|ab-toggle|tfoot/);
assert.equal(c.abReport({mode:'comparison',runs:[]}),'');
// More statistics: totals and ratios, from each side's point of view.
const team=(xg,shots,target,passes,completed,possession)=>({xg,shots,shots_on_target:target,passes,completed_passes:completed,possession});
const statistics=(mode,rows)=>{
 const html=c.matchStatistics({mode,runs:rows.map(([variant,score,...teams],seed)=>({variant,seed,result:{score},statistics:{teams}}))});
 return Object.fromEntries([...html.matchAll(/<tr><th scope="row">(.*?)<\/th>(.*?)<\/tr>/g)].map(([,label,cells])=>[label,[...cells.matchAll(/<td[^>]*>(.*?)<\/td>/g)].map(cell=>cell[1])]));
};
const made=[['A',[1,0],team(1,10,4,400,300,.5),team(.5,5,1,400,320,.5)],['A',[0,2],team(2,20,5,600,500,.6),team(1.5,15,5,400,280,.4)],
 ['B',[1,0],team(1.2,8,4,500,450,.55),team(.4,8,2,300,180,.45)],['B',[2,0],team(1.6,12,6,500,400,.65),team(.6,12,3,300,240,.35)]];
const both=statistics('comparison',made);
assert.deepEqual(both['失球'],['1.00','0.00','-1.00']);
assert.deepEqual(both['对手 xG'],['1.00','0.50','-0.50']);
assert.deepEqual(both['被射正次数'],['3.00','2.50','-0.50']);
assert.deepEqual(both['每次被射门 xG'],['0.100','0.050','-0.050']);
assert.deepEqual(both['零封率'],['50.0%','100.0%','+50.0 pp']);
assert.deepEqual(both['对手传球成功率'],['75.0%','70.0%','-5.0 pp']);
assert.deepEqual(both['传球成功率'],['80.0%','85.0%','+5.0 pp']);
assert.deepEqual(both['控球率'],['55.0%','60.0%','+5.0 pp']);
assert.doesNotMatch(c.matchStatistics({mode:'comparison',runs:made.map(([variant,score,...teams],seed)=>({variant,seed,result:{score},statistics:{teams}}))}),/的对手/);
const single=statistics('single',made.slice(2));
assert.deepEqual(single['零封率'],['100.0%','0.0%']);assert.deepEqual(single['xG'],['1.40','0.50']);
assert.equal(Object.keys(single).length,19);
assert.match(c.matchStatistics(plain),/没有球队统计/);
assert.doesNotMatch(c.matchStatistics(job),/NaN|undefined/);

// Several team qualities: fixed strata of equal weight, blocks of the same seed.
vm.runInContext("labMatchupNames={underdog:'劣势',even:'势均力敌',favourite:'优势'}",c);
const strata={underdog:[.2,.6,.1,.5],even:[1.2,1.5,1.0,1.1],favourite:[-.4,.3,0,-.1]},ids=Object.keys(strata);
const many=(changes,mode='comparison',venues=['H'])=>({mode,run_conditions:{matchups:ids.map(id=>({id,tested_ca:138,opponent_ca:119}))},
 schedule:Object.fromEntries(['A','B'].flatMap(group=>ids.flatMap((id,q)=>venues.map(venue=>[`${group}_${q}_${venue}`,{group,venue,tested_side:+(venue==='A'),opponent:null,opponent_key:'opponent',matchup:id}])))),
 runs:ids.flatMap((id,q)=>(changes[id]||[]).flatMap((delta,seed)=>['A','B'].map(group=>{const own=team(1+q+(group==='B'?delta:0),10,5,500,400,.5);
  return {variant:`${group}_${q}_H`,seed,result:{score:[group==='B'?1:0,0]},statistics:{teams:[own,team(1,10,5,500,400,.5)]}};})))});
const three=many(strata),all=c.abMatches(three).matches,d=c.abDifference(all);
// By hand: seed means of the three changes are 1/3, .8, 1.1/3, .5; n=4, 3 degrees of freedom.
const blocks=[1/3,.8,1.1/3,.5],mean=blocks.reduce((x,y)=>x+y)/4,error=Math.sqrt(blocks.reduce((s,x)=>s+(x-mean)**2,0)/3/4);
assert.deepEqual([d.paired,d.n],[true,12]);near([d.xgd,...d.range],[.5,.5-3.182*error,.5+3.182*error]);
// The gap between qualities is not noise: shifting one of them moves the centre, not the width.
const shifted=c.abDifference(c.abMatches(many({...strata,even:strata.even.map(x=>x+30)})).matches);
near([shifted.xgd,shifted.range[1]-shifted.range[0]],[10.5,d.range[1]-d.range[0]]);
// The same change in every quality on a seed is one observation, not three.
const copied=c.abDifference(c.abMatches(many({underdog:strata.underdog,even:strata.underdog,favourite:strata.underdog})).matches);
const alone=c.abDifference(c.abMatches(many(strata)).matches.filter(m=>m.quality==='underdog').map(m=>({...m,qualities:1})));
near([copied.xgd,...copied.range],[alone.xgd,...alone.range]);
// Unfinished: equal weights still, and no combined range before every quality has two pairs.
const part=c.abDifference(c.abMatches(many({...strata,even:[1.2,1.5]})).matches);
near([part.xgd],[(.35+1.35-.05)/3]);assert.ok(part.range);
assert.equal(c.abDifference(c.abMatches(many({...strata,even:[1.2]})).matches).range,null);
assert.equal(c.abDifference(c.abMatches(many({...strata,even:[]})).matches).range,null);
// Pairs never cross qualities.
const crossed=all.filter(m=>m.group==='A'?m.quality==='even':m.quality==='favourite');
assert.equal(c.abDifference(crossed).paired,false);
// Report: a row per quality and the combined row; the opponent table only with a mix.
const report=c.abReport(three);
for(const text of ['劣势','势均力敌','优势','合计','+0.35','+1.20','-0.05','+0.50'])assert.ok(report.includes(text),text);
assert.equal(report.match(/<table/g).length,2);assert.equal(c.abReport({...three,tactic_pool:{enabled:true}}).match(/<table/g).length,3);
assert.doesNotMatch(report,/NaN|undefined|null/);
const table=c.matchStatistics(three);
assert.equal(table.match(/colspan="3"/g).length,4);assert.match(table,/colspan="13"/);
const xg=[.../<th scope="row">xG<\/th>(.*?)<\/tr>/.exec(table)[1].matchAll(/<td[^>]*>(.*?)<\/td>/g)].map(x=>x[1]);
assert.deepEqual(xg,['2.00','2.50','+0.50','1.00','1.35','+0.35','2.00','3.20','+1.20','3.00','2.95','-0.05']);
const one=many(strata,'single');one.runs=one.runs.filter(r=>r.variant[0]==='B');
assert.match(c.matchStatistics(one),/colspan="9"/);assert.doesNotMatch(c.matchStatistics(one),/NaN|undefined/);
assert.equal(c.qualityReport(one).match(/<tr>/g).length,5);assert.doesNotMatch(c.qualityReport(one),/NaN|undefined|null/);
assert.equal(c.qualityReport(plain),'');assert.doesNotMatch(c.abReport(plain),/labMatchup|劣势/);
console.log('A/B summary, opponent table and ranges verified');
// The combined range when some qualities have few finished matches. The old size is the number of seeds.
{
 const old=vm.createContext({isComparison:()=>true,esc:String,fmt:String,pct:String,FM27I18n:{language:'en',translate:x=>x}});
 const part=source.slice(source.indexOf('const abT95'),source.indexOf('function experimentOverview'));
 const changed=part.replace('const n=Math.min(...[...parts.values()].map(part=>part.length));','const n=blocks.size;');
 assert.notEqual(changed,part);vm.runInContext(changed,old);
 const figures=(context,counts)=>{
  const matches=counts.flatMap((count,quality)=>Array.from({length:count},(_,seed)=>['A','B'].map(group=>({group,seed,venue:'H',key:'0',
   quality:'q'+quality,qualities:counts.length,gf:1,ga:1,xga:1,xg:1+(group==='B')*Math.sin(3*seed+7*quality)}))).flat());
  const {a,b,d}=context.abRow(matches),width=range=>range&&range[1]-range[0];
  const apart=context.abDifference(matches.map(m=>({...m,seed:m.seed+(m.group==='B'?1000:0)})));
  return {all:JSON.stringify([a,b,d,apart]),d:width(d.range),b:width(b.range),apart:width(apart.range)};
 };
 for(const counts of [[20,20,20],[5,5],[2,2,2],[20],[3]])assert.equal(figures(c,counts).all,figures(old,counts).all);
 for(const counts of [[20,20,3],[8,7,5],[5,4,2]]){
  const now=figures(c,counts),before=figures(old,counts);
  for(const key of ['d','b','apart'])assert.ok(now[key]>before[key],`${counts} ${key}`);
 }
}
