const test=require('node:test'),assert=require('node:assert/strict');
const {startWifi}=require('../runtime/core/hub.js');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function fixture(profile='rg353v'){
 const tasks=new Map();let sequence=0;
 const f={calls:[],draws:0,value:{available:true,connected:true},fail:false,tasks};
 let html='';
 f.node={hidden:false,dataset:{},attributes:{},setAttribute(k,v){this.attributes[k]=v;},get innerHTML(){return html;},set innerHTML(v){html=v;f.draws++;}};
 f.win={CubbyDeviceProfile:profile,AbortController,setTimeout(fn){tasks.set(++sequence,fn);return sequence;},clearTimeout(id){tasks.delete(id);},
  fetch:async url=>{f.calls.push(url);if(f.fail)throw Error('offline');return {ok:true,json:async()=>f.value};}};
 f.tick=async()=>{const [id,fn]=[...tasks].at(-1);tasks.delete(id);await fn();};
 return f;
}
test('Wi-Fi stays hidden and asks nothing outside the device host',async()=>{
 const f=fixture(null),stop=startWifi(f.node,f.win);await settle();
 assert.equal(f.node.hidden,true);assert.deepEqual(f.calls,[]);assert.equal(f.tasks.size,0);stop();
});
test('Wi-Fi follows a drop and a return, with a slash as well as color',async()=>{
 for(const profile of ['rg353v','rg34xxsp']){
  const f=fixture(profile),stop=startWifi(f.node,f.win);await settle();
  assert.deepEqual(f.calls,['/api/wifi']);assert.equal(f.node.hidden,false);assert.equal(f.node.dataset.connected,'true');assert.doesNotMatch(f.node.innerHTML,/wifi-slash|<button|tabindex/);
  await f.tick();assert.equal(f.draws,1,'an unchanged reading repaints nothing');
  f.value={available:true,connected:false};await f.tick();assert.equal(f.node.dataset.connected,'false');assert.match(f.node.innerHTML,/wifi-slash/);assert.equal(f.node.attributes['aria-label'],'Wi-Fi not connected');
  f.value={available:true,connected:true};await f.tick();assert.doesNotMatch(f.node.innerHTML,/wifi-slash/);
  stop();assert.equal(f.tasks.size,0);
 }
});
test('an unknown state is hidden, never shown as connected or not',async()=>{
 const f=fixture(),stop=startWifi(f.node,f.win);await settle();
 for(const value of [{available:false},{available:true},{available:true,connected:'yes'},null]){f.value=value;await f.tick();assert.equal(f.node.hidden,true);}
 f.value={available:true,connected:false};await f.tick();assert.equal(f.node.hidden,false);
 f.fail=true;await f.tick();assert.equal(f.node.hidden,true);stop();
});
