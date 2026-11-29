const test=require('node:test'),assert=require('node:assert/strict');
const osd=require('../runtime/core/host-osd.js'),{createFaceTracker,createCalibration,faceLayout,controllerKey}=osd;
const buddy={a:'right',b:'bottom',x:'top',y:'left'},xbox={a:'bottom',b:'right',x:'left',y:'top'};
const calibrationKey='cubby:controller-labels:v1',faceKey='cubby:face-layout:v1';
function makePad(id='Xbox 360 Controller (STANDARD GAMEPAD Vendor: 045e Product: 028e)',index=0,mapping='standard',length=17){return {id,index,mapping,connected:true,buttons:Array.from({length},()=>({pressed:false,value:0})),axes:[0,0,0,0]};}
const hold=(pad,...indices)=>pad.buttons.forEach((b,i)=>{b.pressed=indices.includes(i);b.value=b.pressed?1:0;});
function memory(){const values=new Map();return {values,getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v)};}
function tracker(storage=memory()){let time=1000;const changes=[];const faces=createFaceTracker(storage,l=>changes.push(l),()=>time);return {faces,changes,storage,advance:ms=>{time+=ms;}};}

test('a standard pad with no setup: A bottom, B right, X left, Y top',()=>{
 assert.deepEqual(faceLayout(makePad()),xbox);
});
test('a calibration profile puts each letter where its pressed button sits',()=>{
 // Pressing the right button for A, bottom for B, top for X, left for Y: a Nintendo-labelled pad.
 assert.deepEqual(faceLayout(makePad(),[1,0,3,2]),buddy);
 assert.deepEqual(faceLayout(makePad(),[3,2,1,0]),{a:'top',b:'left',x:'right',y:'bottom'});
});
test('a nonstandard pad cannot say where its buttons are: the Cubby Buddy layout',()=>{
 assert.deepEqual(faceLayout(makePad('USB Gamepad','0','',11)),buddy);
 assert.deepEqual(faceLayout(makePad('USB Gamepad','0','',11),[2,1,0,3]),buddy);
});
test('the Cubby Buddy adapter says where its swapped buttons sit: A right, B bottom',()=>{
 const raw=makePad('Sony Interactive Entertainment DualSense Wireless Controller'),win={navigator:{getGamepads:()=>[raw]}};
 require('../rocknix/gamepad.js').install(win);
 assert.deepEqual(faceLayout(win.navigator.getGamepads()[0]),buddy);
 // A real DualSense on a computer (no adapter) is a standard pad: Cross, its A, is the bottom button.
 assert.deepEqual(faceLayout(raw),xbox);
});
test('before any controller is seen: the Cubby Buddy layout, and a remembered one wins',()=>{
 assert.deepEqual(tracker().faces.get(),buddy);
 const storage=memory();storage.setItem(faceKey,JSON.stringify(xbox));assert.deepEqual(tracker(storage).faces.get(),xbox);
 const bad=memory();bad.setItem(faceKey,JSON.stringify({a:'bottom',b:'bottom',x:'left',y:'top'}));assert.deepEqual(tracker(bad).faces.get(),buddy);
});
test('the pad that presses decides; its reveal press counts; the layout is remembered and announced once',()=>{
 const t=tracker(),pad=makePad();
 t.faces.observe([]);assert.deepEqual(t.faces.get(),buddy);
 hold(pad,0);t.faces.observe([pad]);assert.deepEqual(t.faces.get(),xbox,'first seen with A down');
 t.faces.observe([pad]);hold(pad);t.faces.observe([pad]);
 assert.equal(t.changes.length,1);assert.deepEqual(t.changes[0],xbox);
 assert.deepEqual(JSON.parse(t.storage.getItem(faceKey)),xbox);
 assert.deepEqual(tracker(t.storage).faces.get(),xbox,'a new page starts where the last one left off');
});
test('switching pads follows the one that last pressed a new button',()=>{
 const t=tracker(),xpad=makePad(),other=makePad('USB Gamepad',1,'',11);
 t.faces.observe([xpad,other]);hold(xpad,12);t.faces.observe([xpad,other]);assert.deepEqual(t.faces.get(),xbox);
 hold(other,3);t.faces.observe([xpad,other]);assert.deepEqual(t.faces.get(),buddy);
 hold(xpad,12,0);t.faces.observe([xpad,other]);assert.deepEqual(t.faces.get(),xbox,'a held button is not a new press; A is');
 t.faces.observe([null,other]);assert.deepEqual(t.faces.get(),xbox,'a pad that leaves keeps its layout');
});
test('saving setup moves the prompts on the next read, and resetting it moves them back',()=>{
 const t=tracker(),pad=makePad();let profile=null;
 hold(pad,0);t.faces.observe([pad],()=>profile);hold(pad);assert.deepEqual(t.faces.get(),xbox);
 profile=[1,0,3,2];t.faces.observe([pad],()=>profile);assert.deepEqual(t.faces.get(),xbox,'only a save or a press reads it again');
 t.faces.refresh();t.faces.observe([pad],()=>profile);assert.deepEqual(t.faces.get(),buddy);
 profile=null;t.faces.refresh();t.faces.observe([pad],()=>profile);assert.deepEqual(t.faces.get(),xbox);
 t.faces.refresh();t.faces.observe([],()=>profile);assert.deepEqual(t.faces.get(),xbox,'nothing to read: unchanged');
});
test('calibration exposes only a valid saved profile',()=>{
 const storage=memory(),pad=makePad();storage.setItem(calibrationKey,JSON.stringify({[controllerKey(pad)]:[1,0,3,2],[controllerKey(makePad('x'))]:[0,0,1,2]}));
 const cal=createCalibration(()=>[pad],storage);
 assert.deepEqual(cal.profile(pad),[1,0,3,2]);assert.equal(cal.profile(makePad('x')),null);assert.equal(cal.profile(makePad('y')),null);
});
test('Cubby\'s own buttons: the touch deck draws A bottom, the Cubby Buddy photo A right; a real pad\'s own press wins',()=>{
 const t=tracker(),pad=makePad();
 t.faces.virtual(['bottom','right','left','top']);assert.deepEqual(t.faces.get(),xbox);
 t.faces.virtual(['right','bottom','top','left']);assert.deepEqual(t.faces.get(),buddy);
 hold(pad,0);t.faces.observe([pad]);assert.deepEqual(t.faces.get(),xbox);
 t.advance(100);t.faces.virtual(['right','bottom','top','left']);assert.deepEqual(t.faces.get(),xbox,'/play forwards the same press as a photo press');
 t.advance(1000);t.faces.virtual(['right','bottom','top','left']);assert.deepEqual(t.faces.get(),buddy);
 hold(pad);t.faces.observe([pad]);assert.deepEqual(t.faces.get(),buddy,'the pad, idle, does not take it back');
});
function host({pathname='/games/demo/index.html',pads=[],embed=null,storage=memory()}={}){
 const attrs={},events=[];
 class CustomEvent{constructor(type,init){this.type=type;this.detail=init?.detail;}}
 const doc={readyState:'loading',addEventListener(){},removeEventListener(){},documentElement:{setAttribute:(k,v)=>attrs[k]=v,removeAttribute:k=>delete attrs[k]}};
 const win={location:{pathname},document:doc,navigator:{getGamepads:()=>pads},localStorage:storage,CustomEvent,addEventListener(){},removeEventListener(){},dispatchEvent:e=>events.push(e),CubbyHandheldEmbed:embed,HandheldPreferences:{preferences:{showTouchControls:()=>false,subscribe:()=>()=>{}}}};
 const api=osd.install(win);return {win,api,attrs,events,storage};
}
test('installed: game pages read it, see it on <html>, and hear handheld:face-layout when it changes',()=>{
 const pad=makePad(),h=host({pads:[pad]});
 assert.deepEqual(h.api.faceLayout(),buddy);assert.equal(h.attrs['data-cubby-face-a'],'right');
 hold(pad,1);h.win.navigator.getGamepads();
 assert.deepEqual(h.api.faceLayout(),xbox);assert.equal(h.attrs['data-cubby-face-a'],'bottom');assert.equal(h.attrs['data-cubby-face-b'],'right');
 assert.equal(h.events.length,1);assert.equal(h.events[0].type,'handheld:face-layout');assert.deepEqual(h.events[0].detail,xbox);
 h.api.dispose();assert.equal(h.attrs['data-cubby-face-a'],undefined);
});
test('installed: a profile saved by setup moves A to the right on the same page',()=>{
 const pad=makePad(),storage=memory(),h=host({pads:[pad],storage});
 hold(pad,0);h.win.navigator.getGamepads();hold(pad);h.win.navigator.getGamepads();assert.equal(h.api.faceLayout().a,'bottom');
 h.api.calibration.begin(()=>{});for(const i of [1,0,3,2]){hold(pad);h.win.navigator.getGamepads();hold(pad,i);h.win.navigator.getGamepads();}
 h.api.calibration.cancel();hold(pad);h.win.navigator.getGamepads();
 assert.deepEqual(h.api.faceLayout(),buddy);assert.equal(h.attrs['data-cubby-face-a'],'right');
});
test('installed in the /play frame: the Cubby Buddy photo\'s buttons mean A right',()=>{
 const embed={buttons:[]},h=host({embed,storage:(()=>{const s=memory();s.setItem(faceKey,JSON.stringify(xbox));return s;})()});
 assert.equal(h.api.faceLayout().a,'bottom');
 embed.buttons=['a'];h.win.navigator.getGamepads();assert.deepEqual(h.api.faceLayout(),buddy);
});
