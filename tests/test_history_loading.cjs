const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),app=fs.readFileSync(path.join(ui,'app.js'),'utf8');
const part=(start,end)=>app.slice(app.indexOf(start),app.indexOf(end,app.indexOf(start)));
function page(){
 const waiting={},shown=[],toasts=[];
 const c=vm.createContext({shown,toasts,view:'results',api:url=>new Promise((resolve,reject)=>waiting[url]={resolve,reject}),
  toast:text=>toasts.push(text),render:()=>shown.push(vm.runInContext('selectedJob?selectedJob.id:resultsView()',c))});
 vm.runInContext('let selectedJob=null,activeJob=null,loadingJob=null,loadingDuring=null;'+part('function resultsView()','function eventsView')+part('async function openJob','async function poll'),c);
 return {waiting,shown,toasts,run:code=>vm.runInContext(code,c)};
}
test('an experiment shows that it is loading until it arrives',async()=>{
 const p=page(),done=p.run("openJob('x')");
 assert.match(p.shown[0],/role="status">正在加载实验…</);
 p.waiting['/api/jobs/x'].resolve({id:'x'});await done;
 assert.equal(p.shown.at(-1),'x');assert.equal(p.run('loadingJob'),null);
 const s=vm.createContext({window:{}});vm.runInContext(fs.readFileSync(path.join(ui,'i18n-messages.js'),'utf8'),s);
 assert.equal(s.window.FM27EnglishMessages['正在加载实验…'],'Loading experiment…');
});
test('the experiment chosen last is shown and a failure returns to the one before',async()=>{
 const p=page(),first=p.run("openJob('x')"),second=p.run("openJob('y')");
 p.waiting['/api/jobs/y'].resolve({id:'y'});await second;
 p.waiting['/api/jobs/x'].resolve({id:'x'});await first;
 assert.equal(p.run('selectedJob.id'),'y');
 const failed=p.run("openJob('z')");p.waiting['/api/jobs/z'].reject(Error('gone'));await failed;
 assert.equal(p.run('selectedJob.id'),'y');assert.deepEqual(p.toasts,['gone']);
});
