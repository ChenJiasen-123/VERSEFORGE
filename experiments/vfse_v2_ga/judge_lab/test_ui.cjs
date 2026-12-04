/* Offline DOM contract test. No browser dependency and no network. */
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const path=require('path'),dir=__dirname,html=fs.readFileSync(path.join(dir,'poetry_blind_test.html'),'utf8');
const script=html.match(/<script>([\s\S]*?)<\/script>/)[1];
class Element {
 constructor(){this.children=[];this.style={};this.dataset={};this.attrs={};this.value='';this.hidden=false;this.disabled=false;this.textContent='';this.listeners={};}
 append(...x){this.children.push(...x);}replaceChildren(...x){this.children=x;}setAttribute(k,v){this.attrs[k]=String(v);}addEventListener(k,fn){this.listeners[k]=fn;}focus(){}select(){}scrollIntoView(){}click(){this.onclick?.();}
}
const elements={},choices=['left','right','both_good','both_weak'].map(c=>{const e=new Element;e.dataset.choice=c;return e;});
const doc={getElementById:id=>elements[id]||(elements[id]=new Element),querySelectorAll:()=>choices,createElement:()=>new Element,listeners:{},addEventListener(k,fn){this.listeners[k]=fn;}};
doc.getElementById('pairsData').textContent=html.match(/<script id="pairsData" type="application\/json">([\s\S]*?)<\/script>/)[1];
const saved=new Map;let decodes=0,downloads=0;
const context=vm.createContext({document:doc,localStorage:{getItem:k=>saved.get(k)||null,setItem:(k,v)=>saved.set(k,v)},navigator:{clipboard:{writeText:async()=>{throw Error('denied');}}},TextDecoder,Uint8Array,atob:s=>{decodes++;return atob(s);},Blob,URL:{createObjectURL:()=>{downloads++;return 'blob:local';},revokeObjectURL(){}},setTimeout,clearTimeout,confirm:()=>true,console});
vm.runInContext(script,context);
const run=code=>vm.runInContext(code,context);
async function main(){
 assert.equal(decodes,0);assert.equal(elements.unlock.disabled,true);
 run("$('unlock').onclick()");assert.equal(decodes,0);
 run("choose('left')");assert.equal(run('count()'),1);assert.equal(decodes,0);
 run("$('leftTags').children[0].onclick(); $('comment').listeners.input({target:{value:'读后短评'}})");
 assert.equal(run('current().comment'),'读后短评');assert.equal(run('current().left_tags.length'),1);
 run('go(1)');run('go(0)');assert.equal(elements.comment.value,'读后短评');
 run("document.listeners.keydown({key:'2',target:{closest:()=>true}})");assert.equal(run('current().choice'),'left');
 run("document.listeners.keydown({key:'2',target:{closest:()=>false},preventDefault(){}})");assert.equal(run('current().choice'),'right');
 // Re-execution simulates refresh with the persisted storage payload.
 assert.equal(JSON.parse([...saved.values()][0]).answers.Q01.comment,'读后短评');
 for(let i=0;i<12;i++)run(`go(${i});choose('left')`);
 assert.equal(elements.unlock.disabled,false);assert.equal(decodes,0);
 run("$('unlock').onclick()");assert.equal(decodes,1);assert.equal(elements.reveal.hidden,false);assert.equal(elements.sources.children.length,12);
 assert(elements.agreement.textContent.includes('/12'));assert(elements.agreement.textContent.includes('/8'));
 assert.equal(run("agreement('v7')"),'66.7%（8/12）'); // independent tally of seeded key: 8 left, 3 right, 1 tie
 run("choose('right')");assert.equal(run('current().edited_after_reveal'),true);
 await run("$('copy').onclick()");assert.equal(elements.fallback.hidden,false);assert(JSON.parse(elements.exportText.value).annotations.length===12);
 run("$('download').onclick()");assert.equal(downloads,1);
 run("$('reset').onclick()");assert.equal(run('count()'),0);assert.equal(elements.reveal.hidden,true);
 fs.writeFileSync(path.join(dir,'ui_test_result.json'),JSON.stringify({passed:true,tests:['initial lock and zero decode','keyboard and input isolation','tags and comment persistence','complete gate','reveal exact denominators 12 vs 8','post-reveal audit marker','clipboard fallback','download','reset'],note:'DOM mock contract test; not a real browser render'},null,2));
 console.log('PASS offline UI contracts');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
