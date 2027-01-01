// The warning beside the worker count depends on the logical processors alone, not on free memory.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const read=file=>fs.readFileSync(path.join(__dirname,'../src/tactics_ui',file),'utf8'),batch=read('batch.js');
const start=batch.indexOf("api('/api/status')"),code=batch.slice(start,batch.indexOf('const workerMode',start));
test('the worker warning appears only above the logical processors',async()=>{
 const element={checkValidity:()=>true},toasts=[];
 await vm.runInNewContext(code,{$:()=>element,localStorage:{getItem:()=>null,setItem(){}},toast:text=>toasts.push(text),
  api:async()=>({batch:{maximum:256,logical_processors:32,recommended:6}})});
 for(const value of [6,7,32]){element.value=String(value);element.onchange();}
 assert.deepEqual(toasts,[]);
 element.value='33';element.onchange();
 assert.deepEqual(toasts,['并行数超过本机的 32 个逻辑处理器，请留意内存和处理器占用']);
 const messages=vm.createContext({window:{}});vm.runInContext(read('i18n-messages.js'),messages);
 assert.match(messages.window.FM27EnglishMessages['并行数超过本机的 {} 个逻辑处理器，请留意内存和处理器占用'],/^More workers than this computer's \{\} logical processors/);
});
