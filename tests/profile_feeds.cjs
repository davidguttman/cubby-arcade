const test=require('node:test'),assert=require('node:assert/strict');
const {createPlatform}=require('../runtime/core/platform.js'),Profiles=require('../runtime/core/profiles.js'),Feeds=require('../runtime/core/game-feeds.js');
const A=Feeds.DEFAULT_URL,B='https://play.cubbyarcade.com/beta/catalog';
// What this Cubby calls the Beta feed's game: that feed's own copy, never a plain name.
const E=Feeds.keyFor(null,B,'early');
const config=(beta=false)=>({schema:1,feeds:[{url:A,name:'Cubby',enabled:true},{url:B,name:'Beta',enabled:beta}]});
const game=id=>({id,title:id,manifest_url:`https://games.test/${id}/manifest.json`,artwork:`https://games.test/${id}/cover.png`});
function fixture(saved=null){let disk=saved,games=[];const writes=[],installs=[];const values=new Map([[Profiles.REGISTRY_KEY,JSON.stringify({profiles:[{id:'p_first',avatar:'fox'},{id:'p_kid',avatar:'frog'}],active:'p_first'})]]);const storage={getItem:k=>values.get(k)??null,setItem:(k,v)=>values.set(k,v)};const bridge={readFeedState:async()=>structuredClone(disk),writeFeedState:async v=>{disk=structuredClone(v);writes.push(v);},fetchCatalog:async url=>[game(url===A?'stable':'early')],library:async()=>structuredClone(games),install:async(id)=>{installs.push(id);games.push(game(id));}};return {storage,bridge,writes,installs,disk:()=>disk,games};}
test('profile feed selection hides installed beta games without deleting them or leaking offers after switches/restart',async()=>{const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();await p.install(E);assert.deepEqual((await p.library()).map(g=>g.id),[E]);await p.useProfile('p_kid');assert.deepEqual((await p.catalog()).map(g=>g.id),['stable']);assert.deepEqual(await p.library(),[]);await assert.rejects(p.install(E),/offered/);assert.equal(f.games.length,1);await p.useProfile('p_first');assert.deepEqual((await p.library()).map(g=>g.id),[E]);await p.setFeedConfig(config(false));assert.deepEqual(await p.library(),[]);await p.setFeedConfig(config(true));assert.equal((await p.library()).length,1);const q=createPlatform(f);await q.useProfile('p_kid');assert.deepEqual(await q.library(),[]);await q.useProfile('p_first');assert.equal((await q.library()).length,1);});
test('migration snapshots legacy feed choices for existing profiles, not profiles created later',async()=>{const f=fixture({schema:1,config:{schema:1,feeds:[{url:A,name:'Stable',enabled:true},{url:'https://custom.test/catalog',name:'Custom',enabled:true}]},cache:{},sources:{}}),p=createPlatform(f);assert.equal((await p.feedConfig()).feeds.find(f=>f.name==='Custom').enabled,true);await p.useProfile('p_kid');assert.equal((await p.feedConfig()).feeds.find(f=>f.name==='Custom').enabled,true);await p.useProfile('p_new');assert.equal((await p.feedConfig()).feeds.some(f=>f.name==='Custom'),false);assert.equal((await p.feedConfig()).feeds.find(f=>f.url===B).enabled,false);const q=createPlatform(f);await q.useProfile('p_kid');assert.equal((await q.feedConfig()).feeds.find(f=>f.name==='Custom').enabled,true);});
test('an empty legacy profile map preserves feed identities, installed visibility and install authority across reloads',async()=>{
 const old='https://cubby.david.app/catalog',beta='https://cubby.david.app/beta/catalog',entry=game('small-change');
 const settings={schema:1,feeds:[{url:old,name:'Cubby Arcade',enabled:true},{url:beta,name:'Cubby Beta',enabled:false}]};
 const pin={feed_url:old,manifest_url:entry.manifest_url};
 const f=fixture({schema:1,config:settings,profiles:{},cache:{[old]:[entry],[A]:[entry]},sources:{'small-change':pin}});
 f.games.push(entry);f.bridge.fetchCatalog=async()=>[entry];
 let installedOffer;f.bridge.install=async(_id,{offer})=>{installedOffer=offer;};
 const p=createPlatform(f);
 assert.deepEqual(await p.feedConfig(),settings);
 assert.deepEqual(f.disk().profiles,{p_first:settings,p_kid:settings});
 assert.deepEqual((await p.library()).map(g=>g.id),['small-change']);
 assert.equal((await p.catalog())[0]._source.feed_url,old);
 await p.install('small-change');assert.deepEqual(installedOffer._source,pin);
 assert.deepEqual(f.disk().sources,{'small-change':pin},'Migration never rewrites installed source pins');
 f.storage.setItem(Profiles.REGISTRY_KEY,JSON.stringify({profiles:[{id:'p_first',avatar:'fox'},{id:'p_kid',avatar:'frog'},{id:'p_new',avatar:'bear'}],active:'p_new'}));
 const q=createPlatform(f);assert.deepEqual(await q.feedConfig(),Feeds.defaultConfig());
 await q.useProfile('p_kid');assert.deepEqual(await q.feedConfig(),settings);
});
test('empty legacy profile maps preserve custom feeds and explicit opt-outs, while scoped settings remain authoritative',async()=>{
 for(const settings of [{schema:1,feeds:[]},{schema:1,feeds:[{url:'https://custom.test/catalog',name:'Custom',enabled:false},{url:B,name:'Beta',enabled:true}]}]){
  const f=fixture({schema:1,config:settings,profiles:{},cache:{},sources:{}}),p=createPlatform(f);
  assert.deepEqual(await p.feedConfig(),settings);
  await p.useProfile('p_kid');assert.deepEqual(await p.feedConfig(),settings);
 }
 const legacy={schema:1,feeds:[{url:'https://custom.test/catalog',name:'Custom',enabled:true}]};
 const kid={schema:1,feeds:[]},f=fixture({schema:1,config:legacy,profiles:{p_kid:kid},cache:{},sources:{}}),p=createPlatform(f);
 assert.deepEqual(await p.feedConfig(),Feeds.defaultConfig(),'A missing scoped player never inherits device-wide choices');
 await p.useProfile('p_kid');assert.deepEqual(await p.feedConfig(),kid);
});
test('profile changes reject stale catalog and library completions',async()=>{const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));let finish,started;const ready=new Promise(r=>started=r);const gate=new Promise(r=>finish=r);f.bridge.fetchCatalog=async()=>{started();await gate;return [game('early')];};const pending=p.catalog();await ready;await p.useProfile('p_kid');finish();await assert.rejects(pending,/profile/i);});

const legacy='https://cubby.david.app/catalog';
for(const [from,to] of [[legacy,A],[A,legacy]])test(`a plain game from ${from} is visible through the other stable address during install and after an offline restart`,async()=>{
 const only=url=>({schema:1,feeds:[{url,name:'Cubby',enabled:true}]});
 const f=fixture(),p=createPlatform(f),install=f.bridge.install;
 await p.useProfile('p_kid');await p.setFeedConfig(only(to));
 await p.useProfile('p_first');await p.setFeedConfig(only(from));
 f.bridge.fetchCatalog=async()=>[game('stable')];
 f.bridge.install=async id=>{
  await install(id);await p.useProfile('p_kid');
  assert.deepEqual(await p.library(),f.games,'visible as soon as native activation exposes the game');
 };
 await p.install('stable');
 assert.deepEqual(await p.library(),f.games);
 f.bridge.fetchCatalog=async()=>{throw Error('offline');};
 const q=createPlatform(f);await q.useProfile('p_kid');
 assert.deepEqual(await q.library(),f.games,'no catalog from the other address needed');
 assert.deepEqual(await q.catalog(),[],'the pinned catalog is not a substitute for browsing');
 assert.deepEqual(await q.library(),f.games);
 assert.deepEqual(await q.feedConfig(),only(to));
 const pin={feed_url:from,manifest_url:game('stable').manifest_url};
 assert.deepEqual(f.disk().sources.stable,pin);
 assert.deepEqual((await q.updateOffer('stable'))._source,pin);
 assert.deepEqual(f.installs,['stable']);
});
test('beta bytes exposed during an in-flight install stay hidden after switching to a child',async()=>{
 const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();let finish,started;const ready=new Promise(r=>started=r),gate=new Promise(r=>finish=r);
 f.bridge.install=async id=>{f.games.push(game(id));started();await gate;};const installing=p.install(E);await ready;await p.useProfile('p_kid');assert.deepEqual(await p.library(),[]);finish();await installing;assert.deepEqual(await p.library(),[]);await p.useProfile('p_first');assert.equal((await p.library()).length,1);
});
test('a stale raw library response is rejected and removed profile feed choices reset',async()=>{
 const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();await p.install(E);let finish,started;const ready=new Promise(r=>started=r),gate=new Promise(r=>finish=r);f.bridge.library=async()=>{started();await gate;return f.games;};const pending=p.library();await ready;await p.useProfile('p_kid');finish();await assert.rejects(pending,/profile/i);await p.removeProfile('p_first');await p.useProfile('p_first');assert.equal((await p.feedConfig()).feeds.find(f=>f.url===B).enabled,false);
});
test('source persistence failure cannot expose beta bytes to a child, including after restart',async()=>{
 const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();
 const write=f.bridge.writeFeedState;f.bridge.writeFeedState=async()=>{throw Error('write failed');};
 await assert.rejects(p.install(E),/write failed/);assert.equal(f.installs.length,0);
 f.bridge.writeFeedState=write;await p.useProfile('p_kid');assert.deepEqual(await p.library(),[]);
 const q=createPlatform(f);await q.useProfile('p_kid');assert.deepEqual(await q.library(),[]);
});
test('partial native install failure retains durable beta provenance across restart',async()=>{
 const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();
 f.bridge.install=async id=>{f.games.push(game(id));throw Error('activation failed');};
 await assert.rejects(p.install(E),/activation failed/);assert.equal(f.disk().copies[E].feed_url,B);
 await p.useProfile('p_kid');assert.deepEqual(await p.library(),[]);
 const q=createPlatform(f);await q.useProfile('p_kid');assert.deepEqual(await q.library(),[]);
});
test('failed native install without bytes does not reserve an unused source',async()=>{
 const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();
 f.bridge.install=async()=>{throw Error('download failed');};
 await assert.rejects(p.install(E),/download failed/);assert.equal(f.disk().copies[E],undefined);
});
test('duplicate installs share native work and source cleanup on failure',async()=>{
 const f=fixture(),p=createPlatform(f);await p.setFeedConfig(config(true));await p.catalog();
 let release,started;const ready=new Promise(r=>started=r),gate=new Promise(r=>release=r);let calls=0;
 f.bridge.install=async()=>{calls++;started();await gate;throw Error('download failed');};
 const first=p.install(E);await ready;const duplicate=p.install(E);
 const settled=Promise.allSettled([first,duplicate]);await new Promise(r=>setImmediate(r));release();
 for(const result of await settled){assert.equal(result.status,'rejected');assert.match(result.reason.message,/download failed/);}
 assert.equal(calls,1);assert.equal(f.disk().copies[E],undefined);
});
test('a paired phone sees every player\'s feeds and changes one player\'s without touching another',async()=>{
 const f=fixture(),p=createPlatform(f),custom='https://custom.test/catalog';
 await p.catalog();
 let told=await p.feedSettings();
 assert.equal(told.max,Feeds.MAX_FEEDS);assert.deepEqual(Object.keys(told.players),['p_first','p_kid']);
 assert.deepEqual(told.players.p_first[0],{url:A,name:'Cubby Arcade',enabled:true,state:'loaded',count:1});
 // Another player's feeds: saved, fetched so the phone hears whether they load, and this player's Store untouched.
 const kid={schema:1,feeds:[...Feeds.defaultConfig().feeds,{url:custom,name:'Custom',enabled:true}]};
 const other=await p.setPlayerFeeds('p_kid',kid);assert.equal(other.current,false);await other.checked;
 told=await p.feedSettings();
 assert.deepEqual(told.players.p_kid[2],{url:custom,name:'Custom',enabled:true,state:'loaded',count:1});
 assert.deepEqual(await p.feedConfig(),Feeds.defaultConfig());
 // The player at the Cubby: the next catalog is theirs with the new feed.
 const mine=await p.setPlayerFeeds('p_first',kid);assert.equal(mine.current,true);
 assert.equal((await p.catalog()).some(offer=>offer._source.feed_url===custom),true);
 // The feeds page's own rules, and only players this Cubby has.
 await assert.rejects(p.setPlayerFeeds('p_first',{schema:1,feeds:[{url:'http://plain.test/',name:'Plain',enabled:true}]}),/HTTPS/);
 await assert.rejects(p.setPlayerFeeds('p_gone',kid),/Invalid player/);
 assert.deepEqual(f.disk().profiles.p_kid,kid);
});
