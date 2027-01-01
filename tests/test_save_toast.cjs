// Exports: "Saved to <path>" when the launcher returns a path, nothing on cancel or from an older launcher.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),app=fs.readFileSync(path.join(ui,'app.js'),'utf8');
const messages=fs.readFileSync(path.join(ui,'i18n-messages.js'),'utf8');
assert.ok(messages.includes('"已保存到": "Saved to"'));
async function save(answer){
 const toasts=[],box={textContent:'',children:[],append(node){this.children.push(node)}};
 const c=vm.createContext({$:()=>box,toast:text=>{toasts.push(text);box.textContent=text;box.children=[]},
  document:{createElement:()=>({attributes:{},setAttribute(k,v){this.attributes[k]=v}})},
  Blob:class{constructor(parts){this.parts=parts}},
  FileReader:class{readAsDataURL(){this.result='data:x;base64,QUJD';this.onload()}},
  desktopInvoke:async(command,args)=>{assert.equal(command,'editor_save_file');assert.deepEqual({...args},{name:'a.fmf',contents:'QUJD'});
   if(answer instanceof Error)throw answer;return answer}});
 vm.runInContext(app.slice(app.indexOf('// The launcher returns the saved path'),app.indexOf('function downloadBinary')),c);
 c.downloadFile('a.fmf','ABC','application/octet-stream');
 await new Promise(resolve=>setTimeout(resolve,5));
 return {toasts,box};
}
(async()=>{
 const saved=await save('D:\\导出\\a.fmf');
 assert.deepEqual(saved.toasts,['已保存到 ']);
 assert.equal(saved.box.children.length,1);
 // The path is shown as written, never translated.
 assert.equal(saved.box.children[0].textContent,'D:\\导出\\a.fmf');
 assert.equal(saved.box.children[0].attributes.translate,'no');
 for(const nothing of [null,undefined,'',true,{}]){const r=await save(nothing);assert.deepEqual(r.toasts,[]);assert.equal(r.box.children.length,0);}
 assert.deepEqual((await save(new Error('disk full'))).toasts,['disk full']);
 console.log('ok');
})();
