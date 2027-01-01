'use strict';
// Results page: every section can be folded to its heading. One control for all
// result types, added after each render, so the page's own code stays unaware of it
// and a folded section is still rendered with current values.
// The choice is kept per kind of section in localStorage under fm27-fold.
const FM27Fold=(()=>{
 const STORE='fm27-fold';
 // Blocks that are not sections: the page heading, one-line messages and empty states.
 const PLAIN=['result-head','experiment-heading','notice','results-error','empty','fold-bar','small-note'];
 // Blocks that only lay out the sections inside them.
 const LAYOUT=['result-layout','result-columns','dual-boards'];
 // Headings a section may already have, in order of preference.
 const HEADS=['card-head','board-title','section-label','group-heading'];
 const HEAD_TAGS=['SUMMARY','H2','H3','H4'];
 // Classes that say nothing about what a section is.
 const GENERIC=['card','grid','tiny','muted','table-scroll','fold','fold-closed','metric','wide','active'];
 // Headings for sections that come without one, by class; the last entry serves the rest.
 const NAMES=[['experiment-conditions','实验条件'],['save-mode-panel','战术执行与球队状态'],['metric-grid','关键指标'],['tactic-snapshots','战术'],['history-compare','历史对照'],['table-scroll','数据表'],['','详情']];
 let state={};
 try{state=JSON.parse(localStorage.getItem(STORE))||{};}catch{state={};}
 const save=()=>{try{localStorage.setItem(STORE,JSON.stringify(state));}catch{}};
 const has=(element,names)=>names.some(name=>element.classList.contains(name));
 const kids=element=>[...element.children];
 const head=element=>kids(element).find(child=>has(child,['fold-head']))
  ||kids(element).find(child=>HEAD_TAGS.includes(child.tagName)||has(child,HEADS));
 // A block with no heading of its own whose children are all cards or sections is layout.
 const layout=element=>has(element,LAYOUT)||(!head(element)&&element.tagName!=='TABLE'&&!has(element,['card','table-scroll'])
  &&kids(element).length>1&&kids(element).every(child=>has(child,['card'])&&!has(child,['metric'])||['SECTION','DETAILS'].includes(child.tagName)));
 function sections(root,found=[]){
  for(const element of kids(root)){
   if(['SCRIPT','STYLE','DIALOG','BR','HR'].includes(element.tagName)||element.hidden||has(element,PLAIN))continue;
   if(layout(element))sections(element,found);else found.push(element);
  }
  return found;
 }
 // What kind of section this is: its own classes and the Chinese words of its heading,
 // so names, counts and the display language do not change the key.
 function key(element,title){
  if(element.dataset.foldKey)return element.dataset.foldKey;
  if(element.dataset.abDetails)return 'ab '+element.dataset.abDetails;
  const classes=[...element.classList].filter(name=>!GENERIC.includes(name)).join(' ');
  if(classes)return classes;
  const text=heading(title).textContent;
  return (text.match(/[\u3400-\u9fff]+/g)||[]).join(' ').slice(0,40)||element.tagName.toLowerCase();
 }
 const open=(element,name)=>name in state?state[name]:element.tagName!=='DETAILS'||element.open;
 function show(element,isOpen){
  if(element.tagName==='DETAILS'){element.open=isOpen;return;}
  element.classList.toggle('fold-closed',!isOpen);
  element.querySelector('.fold-toggle').setAttribute('aria-expanded',String(isOpen));
 }
 const heading=title=>HEAD_TAGS.includes(title.tagName)?title:title.querySelector('h2,h3,h4')||title;
 // Returns the section: the block itself, or a new block around one that had no heading.
 function prepare(element){
  if(element.classList.contains('fold'))return element;
  let title=head(element),section=element;
  if(!title){
   // The block keeps its own layout; the heading sits above it.
   section=document.createElement('div');
   title=document.createElement('div');title.className='fold-head';
   title.textContent=NAMES.find(([name])=>!name||element.classList.contains(name))[1];
   element.replaceWith(section);section.append(title,element);
  }
  section.dataset.foldKey=key(element,title);
  section.classList.add('fold');
  if(section.tagName==='DETAILS')return section;
  title.classList.add('fold-title');
  const toggle=document.createElement('button');
  toggle.type='button';toggle.className='fold-toggle';
  toggle.setAttribute('aria-label','展开或折叠');
  toggle.innerHTML='<i aria-hidden="true"></i>';
  heading(title).prepend(toggle);
  return section;
 }
 function apply(root){
  const found=sections(root).map(prepare);
  found.forEach(element=>show(element,open(element,element.dataset.foldKey)));
  // Smaller folds inside a section keep their state the same way.
  for(const inner of root.querySelectorAll('details[data-fold-key]:not(.fold)')){
   inner.classList.add('fold');inner.open=open(inner,inner.dataset.foldKey);
  }
  let bar=kids(root).find(child=>has(child,['fold-bar']));
  if(found.length&&!bar){
   bar=document.createElement('div');bar.className='fold-bar';
   bar.innerHTML='<button type="button" class="button small" data-fold-all="closed">全部折叠</button><button type="button" class="button small" data-fold-all="open">全部展开</button>';
   root.prepend(bar);
  }
  if(bar&&!found.length)bar.remove();
  return found;
 }
 function set(element,isOpen){state[element.dataset.foldKey]=isOpen;show(element,isOpen);}
 // The experiment's name comes first and the Batch simulation panel straight after it,
 // whatever each result type has put above them.
 function block(html,open){
  const start=html.indexOf(open);
  if(start<0)return ['',html];
  let depth=0,end=-1;
  for(const tag of html.slice(start).matchAll(/<(\/?)div\b/g)){
   depth+=tag[1]?-1:1;
   if(!depth){end=start+tag.index+6;break;}
  }
  return end<0?['',html]:[html.slice(start,end),html.slice(0,start)+html.slice(end)];
 }
 function batchFirst(html){
  const [name,rest]=block(html,'<div class="card experiment-heading">'),[panel,body]=block(rest,'<div class="card batch-status">');
  // A lab's page reads verdict first, then what it was measured under, as the A/B page does.
  const conditions=body.match(/<p class="experiment-conditions[\s\S]*?<\/p>/)?.[0],report=body.indexOf('tactical-lab-results'),end=body.indexOf('<div class="result-head">');
  if(conditions&&report>body.indexOf(conditions)&&end>report)return name+panel+body.slice(0,end).replace(conditions,'')+conditions+body.slice(end);
  return name+panel+body;
 }
 return {apply,sections,set,save,key,batchFirst,state:()=>state};
})();
{
 const foldResults=resultsView;
 resultsView=function(){return FM27Fold.batchFirst(foldResults());};
}

{
 const root=()=>view==='results'?$('#workspace'):null;
 const foldBind=bind;
 let focused=null;
 bind=function(){
  foldBind();
  if(!root())return;
  FM27Fold.apply(root());
  // A live update redraws the page; keep the keyboard on the control it was on.
  if(focused&&document.activeElement===document.body)
   $$('.fold-toggle').find(toggle=>toggle.closest('.fold').dataset.foldKey===focused)?.focus({preventScroll:true});
 };
 document.addEventListener('click',event=>{
  if(!root())return;
  const all=event.target.closest?.('[data-fold-all]');
  if(all){
   FM27Fold.sections(root()).forEach(element=>FM27Fold.set(element,all.dataset.foldAll==='open'));
   FM27Fold.save();return;
  }
  // Part of a section redrawn in place (sorting, opening a row) loses its control.
  if(event.target.closest?.('[data-ab-sort],[data-ab-open]')){FM27Fold.apply(root());return;}
  const title=event.target.closest?.('.fold-title');
  if(!title||event.target.closest('a,input,select,textarea,label,button:not(.fold-toggle)'))return;
  const section=title.parentElement;
  FM27Fold.set(section,section.classList.contains('fold-closed'));
  FM27Fold.save();
 });
 document.addEventListener('toggle',event=>{
  const section=event.target;
  if(!root()||!section.dataset?.foldKey||section.tagName!=='DETAILS')return;
  FM27Fold.state()[section.dataset.foldKey]=section.open;FM27Fold.save();
 },true);
 document.addEventListener('focusin',event=>{
  const toggle=event.target.closest?.('.fold-toggle');
  focused=toggle?toggle.closest('.fold').dataset.foldKey:null;
 });
}
