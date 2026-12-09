const test = require('node:test'), assert = require('node:assert/strict');
const {install} = require('../rocknix/gamepad.js');
const builtin = 'Sony Interactive Entertainment DualSense Wireless Controller';
const builtins = [builtin,'H700 Gamepad'];
function pad(id=builtin) {
 return {id,index:0,mapping:'standard',connected:true,timestamp:12,
  buttons:Array.from({length:17},(_,i)=>({pressed:i===0||i===2,touched:i===0,value:i/20})),
  axes:[.25,-.5],vibrationActuator:{pulse(){}}};
}
for(const id of builtins)test(`${id}: face labels swap once without losing native button or pad metadata`,()=>{
 const raw=pad(id),read=()=>[raw],win={navigator:{getGamepads:read}};
 install(win);const normalized=win.navigator.getGamepads()[0];
 for(const [a,b] of [[0,1],[1,0],[2,3],[3,2]])assert.equal(normalized.buttons[a],raw.buttons[b]);
 assert.equal(normalized.buttons[9],raw.buttons[9]);assert.equal(normalized.axes,raw.axes);
 assert.equal(normalized.vibrationActuator,raw.vibrationActuator);assert.equal(normalized.timestamp,12);
 assert.equal(raw.buttons[0].pressed,true);install(win);
 assert.equal(win.navigator.getGamepads()[0].buttons[1],raw.buttons[0]);
});
test('external controllers and sparse slots remain unchanged',()=>{
 const other=pad('Xbox Controller'),native=pad();
 const win={navigator:{getGamepads:()=>[null,other,native]}};install(win);
 const pads=win.navigator.getGamepads();assert.equal(pads[0],null);assert.equal(pads[1],other);
 assert.equal(pads[2].buttons[1],native.buttons[0]);
});
test('unknown names, nonstandard mappings and short pads are never corrected',()=>{
 const pads=[pad('Xbox Controller'),pad('H700 Gamepad USB'),pad('h700 gamepad'),
  ...builtins.flatMap(id=>[{...pad(id),mapping:''},{...pad(id),buttons:pad(id).buttons.slice(0,3)}])];
 const win={navigator:{getGamepads:()=>pads}};install(win);
 win.navigator.getGamepads().forEach((mapped,i)=>assert.equal(mapped,pads[i]));
});
for(const id of builtins)test(`${id}: normalization precedes game OSD so virtual buttons are not swapped`,()=>{
 const {createDevice}=require('../runtime/core/host-osd.js'),raw=pad(id);
 const win={navigator:{getGamepads:()=>[raw]}};install(win);
 const device=createDevice(()=>win.navigator.getGamepads());device.press(1,'a');
 const buttons=device.getGamepads()[0].buttons;
 assert.equal(buttons[0].pressed,true);assert.equal(buttons[1].pressed,true);
 assert.equal(buttons[3].pressed,true);assert.equal(buttons[2].pressed,false);
});
for(const id of builtins)test(`${id}: native prototype attributes survive and repeated script evaluation does not swap twice`,()=>{
 const vm=require('node:vm'),fs=require('node:fs'),raw=pad(id);
 const prototype={};
 for(const [key,value] of Object.entries(raw))Object.defineProperty(prototype,key,{get(){return value;}});
 const native=Object.create(prototype);
 const context={navigator:{getGamepads:()=>[native]}};vm.createContext(context);
 const source=fs.readFileSync(require.resolve('../rocknix/gamepad.js'),'utf8');
 vm.runInContext(source,context);vm.runInContext(source,context);
 const mapped=context.navigator.getGamepads()[0];
 assert.equal(mapped.buttons[1],raw.buttons[0]);assert.equal(mapped.id,raw.id);
 assert.equal(mapped.index,0);assert.equal(mapped.axes,raw.axes);
});
for(const profileTiming of ['before','after','absent'])test(`H700 correction works with device profile ${profileTiming} adapter loading`,()=>{
 const vm=require('node:vm'),fs=require('node:fs'),raw=pad('H700 Gamepad');
 const context={navigator:{getGamepads:()=>[raw]}};vm.createContext(context);
 if(profileTiming==='before')context.CubbyDeviceProfile={id:'rg34xxsp'};
 vm.runInContext(fs.readFileSync(require.resolve('../rocknix/gamepad.js'),'utf8'),context);
 if(profileTiming==='after')context.CubbyDeviceProfile={id:'rg34xxsp'};
 assert.equal(context.navigator.getGamepads()[0].buttons[0],raw.buttons[1]);
});
for(const id of builtins)test(`${id}: prompts and calibration consume corrected faces without double swapping`,()=>{
 const {createCalibration,faceLayout}=require('../runtime/core/host-osd.js'),raw=pad(id);
 raw.axes=[0,0];
 const hold=index=>raw.buttons.forEach((b,i)=>{b.pressed=i===index;b.value=b.pressed?1:0;});
 hold();const win={navigator:{getGamepads:()=>[raw]}};install(win);
 const values=new Map(),storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)};
 const cal=createCalibration(()=>win.navigator.getGamepads(),storage);
 const corrected=()=>win.navigator.getGamepads()[0];
 const buddy={a:'right',b:'bottom',x:'top',y:'left'};
 assert.deepEqual(faceLayout(corrected()),buddy);
 cal.begin(()=>{});
 // Printed A, B, X, Y arrive at native standard indices 1, 0, 3, 2.
 for(const index of [1,0,3,2]){hold();cal.getGamepads();hold(index);cal.getGamepads();}
 assert.equal(cal.state().phase,'saved');
 assert.deepEqual(JSON.parse(values.get('cubby:controller-labels:v1')),{},'corrected faces need no calibration profile');
 cal.cancel();hold();cal.getGamepads();hold(1);
 const mapped=cal.getGamepads()[0];
 assert.equal(mapped.buttons[0],raw.buttons[1]);assert.equal(mapped.buttons[1].pressed,false);
 assert.deepEqual(faceLayout(corrected(),cal.profile(corrected())),buddy);
 // A deliberately different user calibration still applies after the host default.
 cal.begin(()=>{});
 for(const index of [0,1,2,3]){hold();cal.getGamepads();hold(index);cal.getGamepads();}
 assert.equal(cal.state().phase,'saved');
 assert.deepEqual(cal.profile(corrected()),[1,0,3,2]);
 cal.cancel();hold();cal.getGamepads();hold(0);
 assert.equal(cal.getGamepads()[0].buttons[0],raw.buttons[0]);
 assert.deepEqual(faceLayout(corrected(),cal.profile(corrected())),{a:'bottom',b:'right',x:'left',y:'top'});
});
