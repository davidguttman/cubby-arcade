/* RG353V's InputPlumber presents its Nintendo-labelled buttons as a DualSense;
 * RG34XXSP's built-in H700 Gamepad has the same standard face-order mismatch.
 * This host-only adapter runs before menu input and the game's virtual OSD.
 * Do not load it on other hosts or swap immutable game-package controls. */
(function(root,factory){
 const api=factory();
 if(typeof module==='object'&&module.exports)module.exports=api;
 else api.install(root);
})(globalThis,function(){
 'use strict';
 const builtins=new Set(['Sony Interactive Entertainment DualSense Wireless Controller','H700 Gamepad']);
 const installed=Symbol.for('cubby.rg353v.face-mapping');
 function install(win){
  const nav=win.navigator;
  if(!nav?.getGamepads||nav[installed])return;
  const read=nav.getGamepads.bind(nav);
  Object.defineProperty(nav,'getGamepads',{configurable:true,value(){
   return Array.from(read()||[],pad=>{
    if(!pad||!builtins.has(pad.id)||pad.mapping!=='standard'||pad.buttons.length<4)return pad;
    const buttons=Array.from(pad.buttons);
    [buttons[0],buttons[1]]=[buttons[1],buttons[0]];
    [buttons[2],buttons[3]]=[buttons[3],buttons[2]];
    // Native Gamepad attributes are prototype getters, not enumerable fields.
    // cubbyFaces: where buttons 0-3 now sit, so prompts can show A on the right (host-osd.js).
    return {...pad,id:pad.id,index:pad.index,mapping:pad.mapping,connected:pad.connected,
     timestamp:pad.timestamp,buttons,axes:pad.axes,vibrationActuator:pad.vibrationActuator,
     hapticActuators:pad.hapticActuators,pose:pad.pose,cubbyFaces:['right','bottom','top','left']};
   });
  }});
  Object.defineProperty(nav,installed,{value:true});
 }
 return {install};
});
