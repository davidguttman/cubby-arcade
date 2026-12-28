const test=require('node:test');
const assert=require('node:assert/strict');
const {attachWorker}=require('../runtime/core/browser-store.js');
const origin='https://cubby.test';
// The root worker the play site installs: its shell must start offline and on a weak signal.
function worker(network){
 const stores=new Map(),listeners={},requests=[];
 const caches={async open(name){if(!stores.has(name))stores.set(name,new Map());const c=stores.get(name);return {
   async put(k,v){c.set(String(k),v.clone());},async match(k){return c.get(String(k))?.clone();},
   async addAll(paths){for(const p of paths){const req=typeof p==='string'?new Request(origin+p):p;const r=await scope.fetch(req);c.set(req.url,r);}}};},
  async keys(){return [...stores.keys()];},async delete(name){return stores.delete(name);}};
 const scope={location:{origin},caches,indexedDB:{},crypto:globalThis.crypto,clients:{claim:async()=>{}},skipWaiting:async()=>{},
  addEventListener(type,fn){listeners[type]=fn;},fetch:async request=>{requests.push(new URL(request.url).pathname);return network(new URL(request.url).pathname,request);}};
 const lifecycle=async type=>{let done;listeners[type]({waitUntil(p){done=p;}});await done;};
 const fetch=async path=>{let answer;listeners.fetch({request:new Request(origin+path),respondWith(p){answer=p;},waitUntil(){}});return answer&&(await answer).text();};
 return {scope,stores,requests,lifecycle,fetch};
}
test('a new shell must not import the prior HTTP-cached profile bridge into its offline cache',async()=>{
 const w=worker(async (_,request)=>new Response(request.cache==='reload'?'current':'stale'));
 attachWorker(w.scope,{shellVersion:'new',shellPaths:['/runtime/core/profiles.js']});
 await w.lifecycle('install');await w.lifecycle('activate');
 assert.equal(await w.fetch('/runtime/core/profiles.js'),'current');
});
test('the shell answers from this build\'s saved copy, the catalogs from the network first, and old builds\' shells go',async()=>{
 let online=true,build='one';
 const w=worker(async path=>{if(!online)throw TypeError('offline');return new Response(build+':'+path);});
 attachWorker(w.scope,{shellVersion:'b',shellPaths:['/','/runtime/core/hub.js','/catalog']});
 (await w.scope.caches.open('cubby-shell-a'));(await w.scope.caches.open('cubby-game-x'));
 await w.lifecycle('install');await w.lifecycle('activate');
 assert.deepEqual((await w.scope.caches.keys()).sort(),['cubby-game-x','cubby-shell-b']);
 build='two';w.requests.length=0;
 // A newer server does not leak into this build's shell; the catalog is fetched fresh.
 assert.equal(await w.fetch('/runtime/core/hub.js'),'one:/runtime/core/hub.js');
 assert.equal(await w.fetch('/'),'one:/');
 assert.deepEqual(w.requests,[]);
 assert.equal(await w.fetch('/catalog'),'two:/catalog');
 // Offline: everything still answers, the catalog from its last copy.
 online=false;
 assert.equal(await w.fetch('/'),'one:/');
 assert.equal(await w.fetch('/catalog'),'two:/catalog');
 // Not part of the shell: the worker stays out of it.
 assert.equal(await w.fetch('/docs/x.html'),undefined);
});

// The worker exactly as the play site ships it: only the scripts web.py tells it to
// import, in a scope with no page modules. It must serve installed files by itself,
// for a plain install and for a second feed's copy of the same game.
test('the shipped worker serves installed files with only its own imports, for a plain install and a copy',async()=>{
 const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),root=path.join(__dirname,'..');
 const imports=/importScripts\(([^)]*)\)/.exec(fs.readFileSync(path.join(root,'web.py'),'utf8'))[1].match(/'[^']+'/g).map(name=>name.slice(1,-1));
 assert.deepEqual(imports,['/runtime/core/link.js','/runtime/core/browser-store.js'],'if the worker imports more, this test must load it too');
 const copy='demo~0123456789ab',token='a'.repeat(32),records=new Map(),stores=new Map(),listeners={};
 for(const key of ['demo',copy]){
  records.set(key,{id:key,generation:1,active:{token,manifest:{id:'demo',version:'1'}},releases:[token]});
  stores.set(origin+'/__cubby_games__/'+key+'/'+token+'/play.html',()=>new Response('<!doctype html><p>'+key+'</p>',{headers:{'Content-Type':'text/html; charset=utf-8'}}));
 }
 // The little of IndexedDB the worker reads.
 const indexedDB={open(){const request={};queueMicrotask(()=>{request.result={transaction(){const tx={objectStore:()=>({get(key){const r={};queueMicrotask(()=>{r.result=records.get(key);r.onsuccess?.();queueMicrotask(()=>tx.oncomplete?.());});return r;}})};return tx;}};request.onsuccess?.();});return request;}};
 const caches={async open(){return {async match(key){return stores.get(String(key))?.();}};},async keys(){return [];},async delete(){return true;}};
 const self={location:{origin},caches,indexedDB,crypto:globalThis.crypto,clients:{claim:async()=>{}},skipWaiting:async()=>{},addEventListener(type,fn){listeners[type]=fn;},fetch:async()=>{throw Error('offline');}};
 const scope=vm.createContext({self,caches,indexedDB,Response,Request,Headers,URL,URLSearchParams,TextEncoder,TextDecoder,AbortSignal,AbortController,btoa,atob,queueMicrotask,setTimeout,clearTimeout,console});
 scope.importScripts=(...names)=>{for(const name of names)vm.runInContext(fs.readFileSync(path.join(root,name),'utf8'),scope);};
 vm.runInContext("importScripts("+imports.map(name=>JSON.stringify(name)).join(',')+");HandheldBrowserStore.attachWorker(self,{shellVersion:'t',shellPaths:[]});",scope);
 assert.equal(vm.runInContext('typeof HandheldGameFeeds',scope),'undefined','the worker has no feeds module');
 const ask=async where=>{let answer;listeners.fetch({request:new Request(origin+where),respondWith(p){answer=p;}});return answer;};
 for(const key of ['demo',copy]){
  const response=await ask('/__cubby_games__/'+key+'/'+token+'/play.html');
  assert.equal(response.status,200,key);const html=await response.text();
  assert.match(html,new RegExp('<p>'+key+'</p>'));assert.match(html,/data-cubby-profile/,'host scripts are injected on delivery');
 }
 // Nothing is served for a name that is no key, or under a release the install does not hold.
 for(const where of ['/__cubby_games__/demo~bad/'+token+'/play.html','/__cubby_games__/'+copy+'/'+'b'.repeat(32)+'/play.html','/__cubby_games__/other~0123456789ab/'+token+'/play.html'])assert.equal((await ask(where)).status,404,where);
});
