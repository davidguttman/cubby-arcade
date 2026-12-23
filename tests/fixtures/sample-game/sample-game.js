/* The smallest thing Cubby can run: a dot the D-pad moves and A recolors. A test fixture, not a game. */
(function(root){'use strict';
root.SampleGame={create({canvas,onFrame}){
 const x=canvas.getContext('2d'),held=new Set(),colors=['#ffc94d','#5fd6a4','#ff8f7f'];
 let px=120,py=80,color=0,frame=0;
 const game={width:240,height:160,state:'title',wake(){cancelAnimationFrame(frame);frame=requestAnimationFrame(draw);},release:key=>held.delete(key),
  press(key){held.add(key);if(key==='a'){game.state='play';color=(color+1)%colors.length;}},
  stop(){cancelAnimationFrame(frame);}};
 function draw(){
  px=Math.max(12,Math.min(228,px+(held.has('right')-held.has('left'))*2));py=Math.max(12,Math.min(148,py+(held.has('down')-held.has('up'))*2));
  x.fillStyle='#3b2d57';x.fillRect(0,0,240,160);x.fillStyle=colors[color];x.beginPath();x.arc(px,py,12,0,Math.PI*2);x.fill();
  onFrame?.();frame=requestAnimationFrame(draw);
 }
 return game;
}};
})(window);
