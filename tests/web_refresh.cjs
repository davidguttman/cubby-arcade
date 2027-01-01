'use strict';
// rocknix/bridge.js asks for a fresh web process only from a plain, quiet library shelf.
const assert=require('node:assert'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../rocknix/bridge.js'),'utf8');
function page(boot){
  const on={},asked=[],kept={};let tick=null;
  const t={view:'library',over:false,pad:false,answer:true,asked,kept,card:'trail-mix'};
  const win={CubbyBootstrap:boot,CubbyDeviceToken:'t',setTimeout(){},setInterval(fn){tick=fn;return 1;},clearInterval(){tick=null;},
    addEventListener:(name,fn)=>{on[name]=fn;},sessionStorage:{setItem:(k,v)=>{kept[k]=v;}},
    navigator:{getGamepads:()=>[null,{connected:true,axes:[0,0],buttons:[{pressed:t.pad}]}]},
    fetch:async p=>{asked.push(p);return {ok:t.answer,json:async()=>({accepted:true})};},
    document:{querySelector:q=>q.startsWith('dialog')?(t.over?{}:null):q.startsWith('.view-nav')?{getAttribute:()=>t.view}:{dataset:{gameId:t.card}}}};
  vm.runInNewContext(source,{window:win,setTimeout,setInterval,clearInterval,JSON,Object,Promise,Error,Set,Number,Math,Infinity});
  t.watching=()=>!!tick;t.focus=()=>on.focusin();
  t.run=async ms=>{for(let n=0;n<ms/50&&tick;n++){await tick();}};
  return t;
}
(async()=>{
  let t=page({});assert(!t.watching(),'nothing is due, nothing watches');
  t=page({webRefresh:2000});await t.run(1900);assert.equal(t.asked.length,0);
  t.focus();await t.run(1900);assert.equal(t.asked.length,0,'a tap between two looks still counts');
  t.pad=true;await t.run(3000);t.pad=false;await t.run(1900);assert.equal(t.asked.length,0,'nor while a button is held');
  await t.run(200);assert.deepEqual(t.asked,['/api/web-refresh']);assert(!t.watching(),'asked once');
  assert.equal(t.kept['cubby:game-return'],'trail-mix','the fresh page opens on the same game');
  for(const change of [{view:'store'},{view:'options'},{over:true}]){t=page({webRefresh:2000});Object.assign(t,change);await t.run(9000);assert.equal(t.asked.length,0,JSON.stringify(change));}
  t=page({webRefresh:2000});t.answer=false;await t.run(2000);assert.equal(t.asked.length,1);t.answer=true;await t.run(1900);assert.equal(t.asked.length,1);await t.run(200);assert.equal(t.asked.length,2,'busy: asks again after another quiet moment');
  t=page({webRefresh:0});await t.run(600);assert.equal(t.asked.length,1,'urgent: almost at once');
  console.log('web refresh ok');
})().catch(error=>{console.error(error);process.exit(1);});
