const test=require('node:test'),assert=require('node:assert/strict');
const {createPlatform}=require('../runtime/core/platform.js');
const Feeds=require('../runtime/core/game-feeds.js'),{DEFAULT_URL}=Feeds;
const custom='https://custom.test/catalog';
// What this Cubby calls the custom feed's copy of `demo`: never the plain name.
const K=Feeds.keyFor(null,custom,'demo');
const entry=(url,title)=>({id:'demo',title,manifest_url:url,artwork:'https://assets.test/art.png'});
test('the same game from two feeds installs side by side, each pinned to and updated from its own feed',async()=>{
 let saved=null,games=[],calls=[],offers={[DEFAULT_URL]:[entry('https://first.test/m.json','First')],[custom]:[entry('https://custom.test/m.json','Custom')]};
 const bridge={readFeedState:async()=>saved,writeFeedState:async value=>{saved=structuredClone(value);},fetchCatalog:async url=>offers[url],library:async()=>games,
 install:async(id,{offer})=>{calls.push([id,offer.id,offer.title]);if(!games.some(game=>game.id===id))games.push({id});},uninstall:async id=>{games=games.filter(game=>game.id!==id);}};
 const both=first=>({schema:1,feeds:(first===custom?[custom,DEFAULT_URL]:[DEFAULT_URL,custom]).map(url=>({url,name:url===custom?'Custom':'Cubby',enabled:true}))});
 let p=createPlatform({bridge});await p.setFeedConfig(both(custom));
 // Two cards: the hub's id is what this Cubby calls each copy, `game` the game's own id.
 assert.deepEqual((await p.catalog()).map(offer=>[offer.id,offer.game,offer.title]),[[K,'demo','Custom'],['demo','demo','First']]);
 assert.deepEqual((await p.feedStatus())[custom],{state:'loaded',count:1});
 // The host stores under the key and still checks the release against the game's own id.
 await p.install(K);assert.deepEqual(calls[0],[K,'demo','Custom']);
 await p.install('demo');assert.deepEqual(calls[1],['demo','demo','First']);
 // The saves page names a copy by its feed, as this player called it; a plain install has none.
 assert.deepEqual(await p.copyFeed(K),{url:custom,name:'Custom'});assert.equal(await p.copyFeed('demo'),null);
 assert.deepEqual((await p.library()).map(game=>game.id).sort(),[K,'demo'].sort());
 // Plain names stay where every earlier Cubby reads them; marked copies sit apart.
 assert.deepEqual(Object.keys(saved.sources),['demo']);assert.equal(saved.sources.demo.feed_url,DEFAULT_URL);
 assert.deepEqual(Object.keys(saved.copies),[K]);assert.equal(saved.copies[K].feed_url,custom);
 // Feed order decides what a player sees first, never which copy is which.
 await p.setFeedConfig(both(DEFAULT_URL));assert.deepEqual((await p.catalog()).map(offer=>offer.id),['demo',K]);
 await p.update(K);assert.deepEqual(calls[2],[K,'demo','Custom']);await p.update('demo');assert.deepEqual(calls[3],['demo','demo','First']);
 assert.equal((await p.updateOffer(K)).id,K);assert.equal((await p.updateOffer(K))._source.feed_url,custom);
 p=createPlatform({bridge});await p.catalog();await p.update(K);assert.deepEqual(calls[4],[K,'demo','Custom']);
 // Its feed switched off: that copy is hidden and stops updating; the other carries on.
 await p.setFeedConfig({schema:1,feeds:[{url:DEFAULT_URL,name:'Cubby',enabled:true}]});await p.catalog();await p.update(K);assert.equal(calls.length,5);
 assert.deepEqual((await p.library()).map(game=>game.id),['demo']);assert.equal(games.length,2);
 await assert.rejects(p.install(K),/not offered/);
 // A feed this player no longer lists is named by its address.
 assert.deepEqual(await p.copyFeed(K),{url:custom,name:'custom.test'});
 // Removing one copy leaves the other and its pin alone.
 await p.setFeedConfig(both(custom));await p.catalog();await p.uninstall(K);
 assert.deepEqual((await p.library()).map(game=>game.id),['demo']);assert.deepEqual(saved.copies,{});assert.equal(saved.sources.demo.feed_url,DEFAULT_URL);
 await p.install(K);assert.equal(saved.copies[K].feed_url,custom);
});
test('failed native install never pins; a custom feed never claims a legacy install, its copy goes beside it',async()=>{
 let saved=null,called=0,games=[{id:'demo'}];
 const p=createPlatform({bridge:{readFeedState:async()=>saved,writeFeedState:async s=>{saved=s;},fetchCatalog:async url=>[entry('https://'+(url===DEFAULT_URL?'first':'custom')+'.test/m.json','Demo')],library:async()=>games,install:async()=>{called++;throw Error('failed');}}});
 await p.setFeedConfig({schema:1,feeds:[{url:custom,name:'Custom',enabled:true}]});
 assert.deepEqual((await p.catalog()).map(offer=>offer.id),[K]);await p.update('demo');assert.equal(called,0);
 await assert.rejects(p.install('demo'),/not offered/);assert.equal(called,0);
 await assert.rejects(p.install(K),/failed/);assert.deepEqual(saved.sources,{});assert.deepEqual(saved.copies,{});
});
test('in-flight install pins the original issued offer after catalog removal, never the native clone',async()=>{
 let saved=null,games=[],finish,started;const gate=new Promise(resolve=>finish=resolve),began=new Promise(resolve=>started=resolve);
 const p=createPlatform({bridge:{readFeedState:async()=>saved,writeFeedState:async s=>{saved=structuredClone(s);},fetchCatalog:async()=>[entry('https://first.test/m.json','Demo')],library:async()=>games,
 install:async(id,{offer})=>{started();await gate;games=[{id}];return structuredClone(offer);}}});
 await p.catalog();const install=p.install('demo');await began;
 await p.setFeedConfig({schema:1,feeds:[]});await p.catalog();finish();await install;
 assert.equal(saved.sources.demo.feed_url,DEFAULT_URL);assert.equal(saved.sources.demo.manifest_url,'https://first.test/m.json');
});
test('catalog refresh cannot migrate a custom install to the default publisher',async()=>{
 let saved=null,games=[],p;
 const bridge={readFeedState:async()=>saved,writeFeedState:async s=>{saved=structuredClone(s);},library:async()=>games,
  fetchCatalog:async url=>[entry(url===DEFAULT_URL?'https://first.test/m.json':'https://custom.test/m.json','Demo')],
  install:async id=>{games=[{id}];await p.catalog();}};
 p=createPlatform({bridge});
 await p.setFeedConfig({schema:1,feeds:[{url:custom,name:'Custom',enabled:true},{url:DEFAULT_URL,name:'Cubby',enabled:true}]});
 await p.catalog();await p.install(K);
 assert.equal(saved.copies[K].feed_url,custom);
 p=createPlatform({bridge});await p.catalog();
 assert.equal((await p.updateOffer(K))._source.feed_url,custom);
 assert.equal(saved.copies[K].manifest_url,'https://custom.test/m.json');
 assert.deepEqual(saved.sources,{},'the plain name was never the custom install\'s to give away');
});
test('a removed legacy game is not brought back by installing another feed\'s copy',async()=>{
 let saved=null,games=[{id:'demo'}],p;
 const bridge={readFeedState:async()=>saved,writeFeedState:async s=>{saved=structuredClone(s);},library:async()=>games,
  fetchCatalog:async url=>[entry(url===DEFAULT_URL?'https://first.test/m.json':'https://custom.test/m.json','Demo')],
  uninstall:async()=>{games=[];},install:async id=>{games=[{id}];await p.catalog();}};
 p=createPlatform({bridge});await p.catalog();assert.equal(saved.sources.demo.feed_url,DEFAULT_URL);
 await p.uninstall('demo');
 await p.setFeedConfig({schema:1,feeds:[{url:custom,name:'Custom',enabled:true},{url:DEFAULT_URL,name:'Cubby',enabled:true}]});
 await p.catalog();assert.equal(saved.sources.demo,undefined);
 await p.install(K);assert.equal(saved.copies[K].feed_url,custom);assert.equal(saved.sources.demo,undefined);
 p=createPlatform({bridge});await p.catalog();assert.equal((await p.updateOffer(K))._source.feed_url,custom);assert.equal(saved.sources.demo,undefined);
});
