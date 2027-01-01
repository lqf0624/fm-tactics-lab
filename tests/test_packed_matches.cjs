const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),zlib=require('node:zlib');
const ui=path.join(__dirname,'../src/tactics_ui');
const pack=(runs,finish_order)=>({data:zlib.deflateSync(JSON.stringify(runs),{level:1}).toString('base64'),finish_order});
function page(reply){
 const asked=[],c=vm.createContext({atob,Blob,Response,DecompressionStream,Uint8Array,
  window:{__TAURI__:{core:{invoke:async(_,{target})=>{asked.push(target);return {status:200,data:structuredClone(reply)};}}}}});
 vm.runInContext(fs.readFileSync(path.join(ui,'desktop-transport.js'),'utf8'),c);
 return {asked,request:(...values)=>c.editorRequest(...values)};
}
const runs=[{variant:'B',seed:2,x:'é中'},{variant:'B',seed:1},{variant:'A_10',seed:2},{variant:'A_2',seed:2}];
const plain=value=>JSON.parse(JSON.stringify(value));
test('packed matches are unpacked in order of seed and variant',async()=>{
 const p=page({id:'x',runs_packed:pack(runs,true)}),job=await p.request('/api/jobs/x');
 assert.deepEqual(p.asked,['/api/jobs/x?packed=1']);
 assert.deepEqual(plain(job),{id:'x',runs:[runs[1],runs[2],runs[3],runs[0]]});
 assert.deepEqual(plain((await page({runs_packed:pack(runs,false)}).request('/api/jobs/x')).runs),runs);
});
test('other replies and requests are unchanged',async()=>{
 const p=page({id:'x',runs}),same=async(...values)=>assert.deepEqual(plain(await p.request(...values)),{id:'x',runs});
 await same('/api/jobs/x');await same('/api/jobs/x?progress=3');await same('/api/jobs/x/export');await same('/api/jobs?brief=1');await same('/api/jobs/rename',{id:'x'});
 assert.deepEqual(p.asked,['/api/jobs/x?packed=1','/api/jobs/x?progress=3','/api/jobs/x/export','/api/jobs?brief=1','/api/jobs/rename']);
});
test('damaged matches are an error',async()=>{
 const packed=pack(runs,true),bytes=Buffer.from(packed.data,'base64');bytes[bytes.length-1]^=1;
 await assert.rejects(page({runs_packed:{...packed,data:bytes.toString('base64')}}).request('/api/jobs/x'));
 await assert.rejects(page({runs_packed:{...packed,data:bytes.subarray(0,-6).toString('base64')}}).request('/api/jobs/x'));
});
test('the first screen does not wait for the saved squads',async()=>{
 const app=fs.readFileSync(path.join(ui,'app.js'),'utf8'),steps=[];let arrived;
 const c=vm.createContext({steps,showRunbar(){},window:{FM27I18n:{ready:Promise.resolve(),catalogue:x=>x}},location:{hash:''},localStorage:{getItem:()=>null},clone:structuredClone,
  api:async target=>target.startsWith('/api/jobs')?[]:{},restoreComparisonReference:async()=>null,render:()=>steps.push('render'),
  initializeBoardRoster:()=>{steps.push('squads');return new Promise(done=>arrived=done);},$:()=>({}),esc:String,view:'tactics',catalog:null,defaults:null,state:null,reference:null,history:null,activeJob:null});
 vm.runInContext(app.slice(app.indexOf('async function boot()'),app.indexOf("$$('[data-view]')",app.indexOf('async function boot()'))),c);
 const done=c.boot();while(!arrived)await new Promise(setImmediate);
 assert.deepEqual(steps,['render','squads']);arrived();await done;assert.deepEqual(steps,['render','squads','render']);
});
