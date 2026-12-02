// Real host normalization, calibration and shared input drive the real adult page.
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const host=require('../runtime/core/host-osd.js'),adapter=require('../rocknix/gamepad.js'),{createInput}=require('../runtime/core/input.js');
const settle=()=>new Promise(r=>setImmediate(r));
function page({phase='idle',held=[],mapping='standard',id='Fixture pad',saved=[1,0,3,2]}={}){
 let frame,time=0,interval,replyPhase=phase,fail=null,defer=null,statusPause=null,accepted=false;const calls=[],elements={},events={};
 const pad={id,index:0,mapping,connected:true,timestamp:0,buttons:Array.from({length:17},(_,i)=>({pressed:held.includes(i),value:held.includes(i)?1:0})),axes:[0,0,0,0]};
 const document={readyState:'complete',hidden:false,hasFocus:()=>true,activeElement:null,
  addEventListener(){},removeEventListener(){},documentElement:{setAttribute(){},removeAttribute(){}},body:{classList:{toggle(){}}},
  querySelector:()=>({content:'token'}),querySelectorAll:()=>Object.values(elements),getElementById:i=>elements[i]};
 for(const i of ['status','action','back','version'])elements[i]={id:i,hidden:false,dataset:{},textContent:'',setAttribute(){},focus(){document.activeElement=this;},click(){return this.onclick?.();}};
 const preferences={get:()=>({keyboard:{}}),subscribe:()=>()=>{},showTouchControls:()=>false};
 const win={document,navigator:{getGamepads:()=>[null,pad]},location:{pathname:'/adult/updates',replace:p=>calls.push(p)},
 addEventListener(n,f){events[n]=f;},removeEventListener(){},localStorage:{getItem:k=>k==='cubby:controller-labels:v1'?JSON.stringify({[host.controllerKey(pad)]:saved}):null},HandheldPreferences:{preferences}};
 adapter.install(win);const osd=host.install(win);assert.equal(osd.root,undefined,'adult flow never mounts a deck');
 win.HandheldInput={createInput:options=>{assert.equal(options.keyboard,false);return createInput({...options,target:win,document,navigator:win.navigator,preferences,requestFrame:f=>(frame=f,1),cancelFrame(){}});}};
 vm.runInNewContext(fs.readFileSync('rocknix/adult/updates.js','utf8'),{window:win,document,location:win.location,navigator:win.navigator,HandheldInput:win.HandheldInput,
 setInterval:f=>interval=f,requestAnimationFrame:f=>(frame=f,1),fetch:async(_,o)=>{
 const a=JSON.parse(o.body).action;calls.push(a);
 if(a==='status'&&statusPause){const pause=statusPause;statusPause=null;const snapshot=replyPhase;await pause;return {ok:true,json:async()=>({phase:snapshot})};}if(a!=='status'&&defer)await defer;
 if(a===fail)return {ok:false,json:async()=>({error:'offline fixture'})};
 if(a==='check')replyPhase='available';if(a==='download')replyPhase='staged';
 return {ok:true,json:async()=>a!=='status'&&accepted?{accepted:true}:{phase:replyPhase}};}});
 return {calls,elements,win,accepted:()=>accepted=true,pauseStatus(){let resolve;statusPause=new Promise(r=>resolve=r);return resolve;},setPhase:p=>replyPhase=p,fail:(action='check')=>fail=action,tick:()=>interval(),hold:indices=>pad.buttons.forEach((b,i)=>{b.pressed=indices.includes(i);b.value=b.pressed?1:0;}),run(){frame(time+=20);},delay(){let resolve;defer=new Promise(r=>resolve=r);return resolve;}};
}
for(const physical of [0,1])test('held mapped '+physical+' drains on entry, saved mapping drives Updates',async()=>{
 const p=page({held:[physical]});await settle();p.run();p.run();assert.deepEqual(p.calls,['status']);
 p.hold([]);p.run();p.hold([1]);p.run();await settle();assert.equal(p.calls.filter(x=>x==='check').length,1);
 p.run();assert.equal(p.calls.filter(x=>x==='download').length,0);
 p.hold([]);p.run();p.hold([1]);p.run();await settle();assert.equal(p.calls.filter(x=>x==='download').length,1);
});
test('unconfigured stays focused on a visible non-acting action, not Back',async()=>{
 const p=page({phase:'unconfigured'});await settle();p.run();p.hold([1]);p.run();await settle();
 assert.equal(p.elements.action.hidden,false);assert.equal(p.win.document.activeElement.id,'action');assert.deepEqual(p.calls,['status']);
});
test('failed check stays an error through idle polling and retry remains possible',async()=>{
 const p=page();await settle();p.run();p.fail();p.hold([1]);p.run();await settle();await p.tick();
 assert.equal(p.elements.status.textContent,'offline fixture');assert.doesNotMatch(p.elements.status.textContent,/up to date/);
 assert.match(p.elements.action.textContent,/Try again/);
});
test('buttons held while busy cannot trigger the next operation after completion',async()=>{
 const p=page();await settle();p.run();const finish=p.delay();p.hold([1]);p.run();await settle();
 p.hold([]);p.run();p.hold([1]);p.run();await p.tick();finish();await settle();p.run();
 assert.equal(p.calls.filter(x=>x==='check').length,1);assert.equal(p.calls.filter(x=>x==='download').length,0);
});
test('DualSense adapter precedes saved calibration without a double swap',async()=>{
 const p=page({id:'Sony Interactive Entertainment DualSense Wireless Controller',saved:[0,1,2,3]});await settle();p.run();p.hold([1]);p.run();await settle();assert.ok(p.calls.includes('check'));
});
test('unmapped controller is standardized through the shared host provider',async()=>{
 const p=page({mapping:''});await settle();p.run();p.hold([1]);p.run();await settle();assert.ok(p.calls.includes('check'));
});

test('an older in-flight status cannot overwrite a successful action',async()=>{
 const p=page();await settle();p.run();const release=p.pauseStatus();const stale=p.tick();await settle();
 p.hold([1]);p.run();await settle();assert.equal(p.elements.status.textContent,'An update is available.');
 release();await stale;assert.equal(p.elements.status.textContent,'An update is available.');
});
test('accepted-only coordinator responses still resolve through status',async()=>{
 const p=page();await settle();p.run();p.accepted();p.hold([1]);p.run();await settle();
 assert.equal(p.elements.status.textContent,'An update is available.');
});

test('failed download stays visible through available polling and retries download, not check',async()=>{
 const p=page({phase:'available'});await settle();p.run();p.fail('download');p.hold([1]);p.run();await settle();await p.tick();
 assert.equal(p.elements.status.textContent,'offline fixture');
 p.hold([]);p.run();p.hold([1]);p.run();await settle();
 assert.equal(p.calls.filter(x=>x==='download').length,2);assert.equal(p.calls.filter(x=>x==='check').length,0);
});
