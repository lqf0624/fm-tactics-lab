'use strict';
// Translate presentation nodes only. Native IDs, control values, JSON, paths,
// imported names, saved scenarios and logs retain their original bytes.
window.FM27I18n = (() => {
 const messages = window.FM27EnglishMessages || {};
 // Complete Chinese labels also serve as fragments inside composed text.
 const dictionary = {...Object.fromEntries(Object.entries(messages).filter(([key])=>/^[\u3400-\u9fff]{3,}$/.test(key))),...window.FM27English};
 const phrases = new RegExp(Object.keys(dictionary).sort((a,b)=>b.length-a.length).join('|'), 'g');
 const escaped = text => text.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 const known = value => Object.hasOwn(messages,value) ? messages[value] : Object.hasOwn(dictionary,value) ? dictionary[value] : undefined;
 // Longest literal text first, so the most specific message wins.
 const patterns = Object.keys(messages).filter(key=>key.includes('{}'))
  .map(key=>({parts:key.split('{}'),text:messages[key],size:key.replaceAll('{}','').length}))
  .sort((a,b)=>b.size-a.size)
  .map(row=>({...row,hint:row.parts.reduce((a,b)=>a.length>=b.length?a:b),regex:RegExp('^'+row.parts.map(escaped).join('([^]*?)')+'$')}));
 const cjk = /[\u3400-\u9fff]/;
 const joins = {'；':'; ','：':': ','。':'. '};
 const separators = ['\n','；',' · ','：','。'];
 // Match whole backend messages before falling back to word fragments, which
 // keep Chinese word order. Returns undefined if no complete message matches.
 function message(source, protectedNames) {
  const text=source.trim();
  if(protectedNames.has(text)) return undefined;
  if(Object.hasOwn(messages,text)) return messages[text];
  if((text.match(/[\u3400-\u9fff]+/g)||[]).every(word=>dictionary[word]!==undefined)){
   // Known words alone say nothing about the phrase: "11 分" can be minutes.
   if(Object.hasOwn(dictionary,text)) return undefined;
   for(const row of patterns){
    if(!text.includes(row.hint)) continue;
    const values=row.regex.exec(text)?.slice(1);
    if(values&&!values.some(value=>cjk.test(value))) return row.text.split('{}').reduce((out,part,index)=>out+values[index-1]+part);
   }
   for(const separator of ['；',' · ','。']){
    const pieces=text.split(separator);
    if(pieces.length>1&&pieces.some(piece=>piece&&message(piece,protectedNames)!==undefined))return pieces.map(piece=>translate(piece,protectedNames).trim()).join(joins[separator]??separator).trim();
   }
   return undefined;
  }
  // A file or team name can precede a message, so try each tail as well and
  // keep the reading that matches the most literal text.
  let best;
  const consider=(index,prefix)=>{
   const tail=text.slice(index);
   if(prefix!==undefined&&Object.hasOwn(messages,tail)&&(!best||tail.length>best.size)) best={size:tail.length,prefix,text:messages[tail],values:[]};
   for(const row of patterns){
    if(best&&row.size<=best.size) break;
    if(!tail.includes(row.hint)) continue;
    const match=row.regex.exec(tail);
    if(match){best={size:row.size,prefix,text:row.text,values:match.slice(1)};break;}
   }
  };
  consider(0);
  for(let index=1;index<text.length;index++){
   const separator=separators.find(item=>text.startsWith(item,index));
   if(separator&&separator!=='。') consider(index+separator.length,[text.slice(0,index),separator]);
  }
  if(best){
   const inner=value=>protectedNames.has(value)?value:translate(value,protectedNames);
   const body=best.text.split('{}').reduce((out,part,index)=>out+inner(best.values[index-1]??'')+part);
   return best.prefix?inner(best.prefix[0]).trim()+(joins[best.prefix[1]]??best.prefix[1])+body:body;
  }
  for(const separator of separators){
   if(!text.includes(separator)) continue;
   const pieces=text.split(separator);
   if(!pieces.some(piece=>message(piece,protectedNames)!==undefined)) continue;
   const join=joins[separator]??separator;
   return pieces.map(piece=>translate(piece,protectedNames).trim()).join(join).trim();
  }
  return undefined;
 }
 // Names the app generated itself, such as "角色实验室 #01" or "主队球员 01",
 // are not user text, so they are translated even in name-only elements.
 function label(value) {
  if(language!=='en'||typeof value!=='string'||!cjk.test(value)) return value;
  const [,base,number]=/^(.*?)((?: #| )\d+)?$/s.exec(value.trim());
  if(!number&&base!=='主队'&&base!=='客队') return value;
  const text=known(base);
  return text===undefined?value:text.trim()+(number||'');
 }
 function labels(root) {
  if(root.nodeType===3){const text=label(root.data);if(text!==root.data)root.data=text;}
  else if(root.nodeType===1&&!root.matches('script,style,textarea'))for(const child of root.childNodes)labels(child);
 }
 const normalize = language => /^zh(?:[-_]|$)/i.test(language || '') ? 'zh-CN' : 'en';
 let language = normalize(navigator.language), observer;
 const ignored = 'script,style,pre,code,textarea,[contenteditable],[translate="no"],[data-i18n-skip]';
 const names = new Set();
 let seen = new WeakSet();
 function remember(value) {
  if (!value || typeof value !== 'object' || seen.has(value)) return;
  seen.add(value);
  if (Array.isArray(value)) { for (const row of value) remember(row); return; }
  for (const [key, item] of Object.entries(value)) {
   if (['name','tactic_name','club_name','coach_name','nation','filename','source','path','directory'].includes(key) && typeof item === 'string' && /[\u3400-\u9fff]/.test(item) && !/^(主队|客队)(球员 \d+)?$/.test(item) && label(item)===item) names.add(item);
   else if (item && typeof item === 'object' && !['attributes','phases','instructions','native_source_plan','role_eligibility_context','pi_policies'].includes(key)) remember(item);
  }
 }
 function refreshNames() {
  names.clear();seen=new WeakSet();
  // Each optional page is loaded after this module, so guard lexical bindings.
  for (const read of [()=>state,()=>reference,()=>saveInfo,()=>saveRoster,()=>saveOpponents,()=>saveLoaded,()=>librarySave,()=>libraryLeagues,()=>libraryReport,()=>selectedJob?.runs?.[selectedJob?.detailIndex || 0]]) {
   try { remember(read()); } catch (_) { /* Page is not initialized yet. */ }
  }
 }
 function translate(source, protectedNames = names) {
  if (language !== 'en' || !/[\u3400-\u9fff]/.test(source)) return source;
  const whole = source.trim();
  // Phrases mixing Chinese with Latin text, such as xG, are only found whole.
  const complete = message(source, protectedNames) ?? (protectedNames.has(whole) || !Object.hasOwn(dictionary, whole) ? undefined : dictionary[whole]);
  if (complete !== undefined) return (source.match(/^\s*/)[0])+complete+(source.match(/\s*$/)[0]);
  const held = [];
  let text = source;
  for (const name of [...protectedNames].sort((a,b)=>b.length-a.length)) {
   if (text.includes(name)) {
    const token = `\uE000${held.length}\uE001`;
    text = text.split(name).join(token); held.push(name);
   }
  }
  text = text.replace(/[\u3400-\u9fff]+/g, word => dictionary[word] === undefined ? word.replace(phrases, phrase=>` ${dictionary[phrase]} `) : ` ${dictionary[word]} `)
   .replace(/（/g,' (' ).replace(/）/g,')').replace(/：/g,': ').replace(/；/g,'; ').replace(/。/g,'. ').replace(/、/g,', ').replace(/，/g,', ')
   .replace(/\s+([,;:.!?])/g,'$1')
   .replace(/ {2,}/g,' ').trim()
   .replace(/\uE000(\d+)\uE001/g, (_, index) => held[Number(index)]);
  text=text.replace(/^([a-z])/,(letter)=>letter.toUpperCase());
  return (source.match(/^\s*/)[0])+text+(source.match(/\s*$/)[0]);
 }
 function project(root) {
  if (language !== 'en') return;
  if (root.nodeType === 3) {
   if (root.parentElement?.closest('[translate="no"]')) labels(root);
   else if (!root.parentElement?.closest(ignored)) { const text=translate(root.data); if(text!==root.data)root.data=text; }
   return;
  }
  if (root.nodeType !== 1) return;
  if (root.matches('[translate="no"]')) return labels(root);
  if (root.matches(ignored)) return;
  for (const attr of ['title','placeholder','aria-label']) {
   if(root.hasAttribute(attr)){const original=root.getAttribute(attr),translated=translate(original);if(original!==translated)root.setAttribute(attr,translated);}
  }
  for (const child of root.childNodes) project(child);
 }
 function flush(records) {
  refreshNames();
  observer.disconnect();
  for(const record of records){
   if(record.type==='childList') for(const node of record.addedNodes)project(node);
   else project(record.target);
  }
  observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['title','placeholder','aria-label']});
 }
 // Browser dialogs are outside the document, so the observer never sees them.
 for (const kind of ['alert','confirm','prompt']) {
  const native = window[kind]?.bind(window);
  if (native) window[kind] = (text,...rest) => { refreshNames(); return native(translate(String(text??'')),...rest); };
 }
 const ready = editorRequest('/api/locale')
  .then(result=>{language=normalize(result.language);}).catch(()=>{})
  // The name tables are defined by scripts after this one: wait for them, however fast the answer came.
  .then(()=>new Promise(resolve=>document.readyState==='loading'?document.addEventListener('DOMContentLoaded',resolve,{once:true}):resolve()))
  .then(()=>{
   document.documentElement.lang=language;
   if(language==='en'){
    // Slots take their English names by id: a phrase cannot tell a slot from a role of the same name.
    if(typeof desktopPositionNames!=='undefined')Object.assign(desktopPositionNames,window.FM27EnglishPositions);
    if(typeof desktopBoardNames!=='undefined')Object.assign(desktopBoardNames,window.FM27EnglishBoardPositions);
    refreshNames();project(document.documentElement);
    observer=new MutationObserver(flush);
    observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['title','placeholder','aria-label']});
   }
  });
 // The catalogue's mentalities and instructions take their English names by id. Text that arrives
 // without ids (a lab option's group and option) is looked up by its source phrases, kept here.
 const instructions={team:{},player:{}};
 function catalogue(catalog){
  const english=window.FM27EnglishCatalog;
  if(language!=='en'||!english)return catalog;
  // The mentality reaches the labs as a team setting, named like an instruction.
  instructions.team['比赛心态']={label:english.mentalities.label,options:Object.fromEntries(catalog.mentalities.map(item=>[item.label,english.mentalities[item.id]??item.label]))};
  for(const item of catalog.mentalities)item.label=english.mentalities[item.id]??item.label;
  for(const [kind,groups] of [['team',catalog.team_instructions],['player',catalog.player_instructions]])for(const group of groups){
   const names=english[kind][group.id];
   if(!names)continue;
   const known=instructions[kind][group.label]={label:names.label,options:{}};
   for(const option of group.options){
    const name=names.options[option.id]??option.label;
    known.options[option.label]=name;option.label=name;
   }
   group.label=names.label;
  }
  return catalog;
 }
 // English for a lab row's group (no option given) or one of its options; the text itself when unknown.
 const instruction=(kind,group,option)=>{const known=instructions[kind]?.[group];return option===undefined?known?.label??group:known?.options[option]??option;};
 return {ready,normalize,translate,label,catalogue,instruction,get language(){return language;}};
})();
