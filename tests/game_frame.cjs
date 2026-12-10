// The game frame decision in runtime/core/game-shell.js, injected by every host.
// Panels are passed in; no handheld or browser is needed. tests/browser_game_frame.py
// checks the same decisions laid out in a real browser.
const test=require('node:test'),assert=require('node:assert/strict');
const {frame,installFrame}=require('../runtime/core/game-shell.js');
const decide=(panel,canvas)=>frame({panelWidth:panel[0],panelHeight:panel[1],canvasWidth:canvas[0],canvasHeight:canvas[1]});
const NEW=[720,480],OLD=[640,480];

test('new Buddy shows a 3:2 game whole at every preset',()=>{
 for(const canvas of [[180,120],[270,180],[360,240],[720,480]])
  assert.deepEqual(decide(NEW,canvas),{mode:'fit',width:720,height:480,offset:0},canvas.join('x'));
});

test('old Buddy fills the height with a 3:2 game and crops equal sides to its 4:3 middle',()=>{
 for(const canvas of [[180,120],[270,180],[360,240],[720,480]])
  assert.deepEqual(decide(OLD,canvas),{mode:'crop',width:720,height:480,offset:-40},canvas.join('x'));
});

test('a 4:3 game not yet moved: full on the old Buddy, full-height pillarbox on the new',()=>{
 for(const canvas of [[160,120],[240,180],[320,240],[640,480]]){
  assert.deepEqual(decide(OLD,canvas),{mode:'fit',width:640,height:480,offset:0});
  assert.deepEqual(decide(NEW,canvas),{mode:'fit',width:640,height:480,offset:40});
 }
});

test('never crops past the 4:3 safe middle or a canvas wider than 3:2',()=>{
 // A portrait phone or a box narrower than 4:3: the whole canvas, letterboxed.
 assert.equal(decide([390,520],[180,120]).mode,'fit');
 assert.equal(decide([630,480],[180,120]).mode,'fit');
 // Wider than 3:2 has no promised safe middle.
 assert.equal(decide(OLD,[200,100]).mode,'fit');
 // Wide boxes pillarbox; nothing is cropped.
 assert.deepEqual(decide([1920,1080],[180,120]),{mode:'fit',width:1620,height:1080,offset:150});
 // A 4:3 desktop window crops like the old Buddy.
 assert.deepEqual(decide([1024,768],[180,120]),{mode:'crop',width:1152,height:768,offset:-64});
});

test('never stretches: every decision keeps the canvas shape',()=>{
 for(const panel of [NEW,OLD,[390,844],[1280,800],[800,600],[1000,700]])
  for(const canvas of [[180,120],[160,120],[270,180],[240,160],[640,480],[100,300]]){
   const d=decide(panel,canvas);
   assert.ok(Math.abs(d.width/d.height-canvas[0]/canvas[1])<1e-9,panel+' '+canvas);
   if(d.mode==='crop')assert.ok(d.height===panel[1]&&d.width>panel[0]&&panel[0]>=d.height*4/3-1e-6);
   else assert.ok(d.width<=panel[0]+1e-9&&d.height<=panel[1]+1e-9);
  }
});

test('a missing size or unfinished page leaves the game alone',()=>{
 assert.deepEqual(decide([0,0],[180,120]),{mode:'fit'});
 assert.deepEqual(decide(OLD,[0,0]),{mode:'fit'});
 const frameApi=installFrame({document:{}});
 assert.equal(typeof frameApi.update,'function');frameApi.dispose();
});
