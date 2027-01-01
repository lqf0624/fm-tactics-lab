// The bar's match counts follow the server's rule, and no text calls the opponent mix random.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const ui=path.join(__dirname,'../src/tactics_ui'),read=name=>fs.readFileSync(path.join(ui,name),'utf8');
const source=read('tactic-pool.js'),start=source.indexOf('function poolAllocate');
const allocate=vm.runInNewContext('('+source.slice(start,source.indexOf('\n}',start)+2)+')');
for(const [weights,total,want] of [[[1,1,1],100,[34,33,33]],[[333,333,333],100,[34,33,33]],[[34,33,33],1,[1,0,0]],[[1,1,1,1],2,[1,1,0,0]],
 [[50,0,50],5,[3,0,2]],[[1,999],10,[0,10]],[[10,60,30],7,[1,4,2]],[[7],9,[9]]])assert.deepEqual([...allocate(weights,total)],want);
const window={};vm.runInNewContext(read('i18n-en.js')+read('i18n-messages.js'),{window});
for(const [key,text] of [...Object.entries(window.FM27English),...Object.entries(window.FM27EnglishMessages)])
 if(!/随机种子/.test(key))assert.doesNotMatch(key+text,/random|随机|抽签|抽中/i);
for(const name of fs.readdirSync(ui).filter(name=>/\.(js|html)$/.test(name)&&!name.startsWith('i18n')))
 assert.doesNotMatch(read(name).replaceAll('随机种子',''),/随机|抽签|抽中/,name);
console.log('Opponent mix counts and wording verified');
