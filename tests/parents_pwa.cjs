'use strict';
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const root = require('node:path').join(__dirname, '..');
const read = p => fs.readFileSync(root + '/' + p);
function worker() {
  const events = {}, stores = new Map(), fetched = [];
  const caches = {async open(name) { if (!stores.has(name)) stores.set(name, new Map()); const map = stores.get(name); return {
    async addAll(paths) { for (const path of paths) map.set(path, new Response(path)); },
    async put(path, response) { map.set(path, response); }, async match(path) { return map.get(path)?.clone(); }
  }; }, async keys() { return [...stores.keys()]; }, async delete(name) { return stores.delete(name); }};
  let offline = false;
  const self = {location: new URL('https://cubby.example/parents/worker.js'), addEventListener: (type, fn) => { events[type] = fn; },
    clients: {claim: async () => {}}, skipWaiting: async () => {}};
  vm.runInNewContext(read('parents/worker.js').toString(), {self, caches, URL, fetch: async request => { fetched.push(request); if (offline) throw Error('offline'); return new Response('fresh'); }});
  return {events, caches, stores, fetched, offline() { offline = true; }};
}
test('manifest has scoped stable launch and real correctly sized regular/maskable/Apple PNGs', () => {
  const manifest = JSON.parse(read('parents/manifest.webmanifest'));
  assert.equal(manifest.start_url, '/parents/'); assert.equal(manifest.scope, '/parents/'); assert.equal(manifest.id, '/parents/');
  assert.equal(manifest.display, 'standalone');
  for (const [file, size] of [['icons/icon-192.png',192], ['icons/icon-512.png',512], ['icons/maskable-512.png',512], ['icons/apple-touch-icon.png',180]]) {
    const png = read('parents/' + file); assert.equal(png.toString('ascii', 1, 4), 'PNG'); assert.equal(png.readUInt32BE(16), size); assert.equal(png.readUInt32BE(20), size);
  }
  assert.ok(manifest.icons.some(i => i.purpose === 'maskable'));
  const html = read('parents/index.html').toString(); assert.match(html, /rel="manifest"/); assert.match(html, /rel="apple-touch-icon"/);
});
test('worker serves normalized companion shell offline without hijacking games, catalogs, relay or play', async () => {
  const w = worker(); let pending;
  w.events.install({waitUntil: p => { pending = p; }}); await pending;
  for (const path of ['/parents/game/', '/catalog', '/beta/catalog', '/play/', '/parents/parents.js?pair=secret']) {
    let intercepted = false; w.events.fetch({request: {method:'GET',url:'https://cubby.example'+path,mode:'navigate'}, respondWith() { intercepted = true; }}); assert.equal(intercepted, false, path);
  }
  w.events.fetch({request:{method:'GET',url:'https://relay.example/parents/',mode:'navigate'},respondWith() { assert.fail('cross origin'); }});
  w.offline();
  let result; w.events.fetch({request:{method:'GET',url:'https://cubby.example/parents/?tracking=x',mode:'navigate'},respondWith(p) { result = p; }});
  assert.equal(await (await result).text(), '/parents/');
  assert.ok([...w.stores.values()].every(store => [...store.keys()].every(k => !k.includes('?') && !k.includes('#'))));
  let link; w.events.fetch({request:{method:'GET',url:'https://cubby.example/runtime/core/link.js',mode:'cors'},respondWith(p) { link = p; }});
  assert.equal(await (await link).text(), '/runtime/core/link.js');
});
test('worker uses fresh shell online and deletes only its own obsolete caches', async () => {
  const w = worker(); let pending;
  w.events.install({waitUntil: p => { pending = p; }}); await pending;
  await w.caches.open('cubby-parents-old'); await w.caches.open('cubby-browser-games');
  w.events.activate({waitUntil: p => { pending = p; }}); await pending;
  assert.equal(w.stores.has('cubby-parents-old'), false); assert.equal(w.stores.has('cubby-browser-games'), true);
  let result; w.events.fetch({request:{method:'GET',url:'https://cubby.example/parents/parents.js',mode:'cors'},respondWith(p) { result = p; }});
  assert.equal(await (await result).text(), 'fresh');
});
function installPage({ios = false, standalone = false, online = true, agent, stored = {}, link} = {}) {
  const events = {}, elements = {}, registration = [];
  for (const id of ['install-card','install-button','install-help','offline-note','install-steps','install-demo','install-details','install-dismiss','install-again']) elements[id] = {hidden: true, addEventListener(type, fn) { this[type] = fn; }};
  const display = {matches:standalone,addEventListener() {}}, navigator = {onLine:online,userAgent:agent||(ios?'iPhone':'Android'),serviceWorker:{register(...args) { registration.push(args); return Promise.resolve(); }}};
  const window = {CubbyLink:link && {ready:Promise.resolve(link)},localStorage:{getItem:k => stored[k] ?? null,setItem(k,v) { stored[k] = v; },removeItem(k) { delete stored[k]; }},document:{getElementById: id => elements[id]},navigator,isSecureContext:true,matchMedia:() => display,addEventListener(type, fn) { events[type] = fn; }};
  vm.runInNewContext(read('parents/install.js').toString(), {window});
  return {events,elements,navigator,registration};
}
test('installation defers the browser prompt to a tap and leaves manual help after decline', async () => {
  const p = installPage(); let prevented = false, prompts = 0;
  const event = {preventDefault() { prevented = true; },async prompt() { prompts++; },userChoice:Promise.resolve({outcome:'dismissed'})};
  p.events.beforeinstallprompt(event); assert.equal(prevented,true); assert.equal(prompts,0); assert.equal(p.elements['install-button'].hidden,false);
  await p.elements['install-button'].click(); assert.equal(prompts,1); assert.equal(p.elements['install-help'].hidden,false);
  p.events.load(); assert.equal(p.registration[0][0],'worker.js'); assert.equal(p.registration[0][1].scope,'/parents/');
  p.events.appinstalled(); p.events.online(); assert.equal(p.elements['install-card'].hidden,true);
});
test('standalone hides installation; iOS explains Share and offline state follows connectivity', () => {
  assert.equal(installPage({standalone:true}).elements['install-card'].hidden,true);
  const p = installPage({ios:true,online:false}); assert.match(p.elements['install-help'].textContent,/Share.*Add to Home Screen/); assert.equal(p.elements['offline-note'].hidden,false);
  p.navigator.onLine=true; p.events.online(); assert.equal(p.elements['offline-note'].hidden,true);
});
test('a phone that wrongly says it is offline shows no offline note while a Cubby is heard', async () => {
  const cubby = {connected:true}; let changed;
  const p = installPage({online:false,link:{pairings:() => [cubby],onChange(fn) { changed = fn; }}}), note = p.elements['offline-note'];
  await Promise.resolve(); assert.equal(note.hidden,true);
  p.events.offline(); assert.equal(note.hidden,true);
  cubby.connected = false; changed(); assert.equal(note.hidden,false,'the Cubby went quiet too');
  cubby.connected = true; changed(); assert.equal(note.hidden,true);
});
test('installed app can consume a pasted trusted pairing link, rejecting arbitrary sites and relay URLs', () => {
  const window = {location:{origin:'https://preview.example',pathname:'/parents/',hash:'',search:''},localStorage:{getItem() { return null; }},CubbyLinkAPI:require('../runtime/core/link.js')};
  vm.runInNewContext(read('parents/pairing.js').toString(), {window,URL,URLSearchParams,navigator:{userAgent:'iPhone'}});
  const parse = window.CubbyParsePairingLink, code = 'a'.repeat(22);
  assert.equal(parse('https://cubbyarcade.com/parents/#pair='+code).code,code);
  assert.equal(parse('https://play.cubbyarcade.com/parents/#pair='+code).code,code);
  assert.equal(parse('https://play.cubbyarcade.com/parents/#pair='+code+'&setup=1').setup,true);
  assert.equal(parse('https://preview.example/parents/#pair='+code+'&relay=https%3A%2F%2Frelay.example').relay,'https://relay.example');
  const sticker='https://play.cubbyarcade.com/parents/#buddy=CB-123456789ABC';
  assert.equal(parse(sticker).serial,'CB-123456789ABC');
  for (const bogus of [sticker+'D', sticker.toLowerCase(), sticker+'&pair='+code, sticker+'&buddy=CB-123456789ABC', sticker+'&relay=https://example.org', sticker.replace('play.cubbyarcade.com','example.org')]) assert.throws(() => parse(bogus));
  for (const link of ['https://evil.example/parents/#pair='+code,'https://cubbyarcade.com/parents/game/#pair='+code,'https://cubbyarcade.com/parents/#pair=bad','https://cubbyarcade.com/parents/#pair='+code+'&relay=javascript%3Aalert(1)']) assert.throws(() => parse(link));
});
async function companionPage(pairings = [], catalog = [], extra = {}, linkExtra = {}) {
  function node(tag) { return {tag,children:[],textContent:'',remove(){this.removed=true;},listeners:{},appendChild(child) { this.children.push(child); },replaceChildren() { this.children=[]; },setAttribute() {},addEventListener(type,fn) { this.listeners[type]=fn; }}; }
  const app=node('div'), accepted=[], answers=[], bridges=[], events={}; let changed;
  const CubbyCompanionHost={connect(win,options){bridges.push(options); return {close(){bridges.push('closed');}};}};
  const link={pairings:() => pairings,onChange(fn) {changed=fn;},async acceptPairing(code) { accepted.push(code); pairings.push({id:'second',name:'Second Cubby',confirmed:false,players:[]}); },...linkExtra};
  const window={CubbyCompanionHost,addEventListener(type,fn){events[type]=fn;},document:{getElementById:() => app,createElement:node},location:{origin:'https://preview.example',pathname:'/parents/',hash:'',search:''},localStorage:{getItem() { return null; }},CubbyLinkAPI:require('../runtime/core/link.js'),CubbyLink:{ready:Promise.resolve(link)},prompt:() => answers.shift(),confirm:() => true,...extra};
  vm.runInNewContext(read('parents/pairing.js').toString(),{window,URL,URLSearchParams,navigator:{userAgent:'iPhone'}});
  vm.runInNewContext(read('parents/parents.js').toString(),{window,setTimeout:() => 1,clearTimeout(){},fetch:async () => { throw Error('Dashboard must not fetch public catalogs'); }});
  await new Promise(resolve => setImmediate(resolve));
  const all = (parent=app) => [parent,...parent.children.flatMap(child => all(child))];
  // The app has two levels: the list of Cubbies, and one Cubby's own page.
  const visit = name => all().find(n => n.className==='cubby-row' && all(n).some(c => c.textContent===name)).listeners.click();
  const back = () => all().find(n => n.className==='page-back').listeners.click();
  const tab = name => all().find(n => /^tab( on)?$/.test(n.className || '') && all(n).some(c => c.textContent===name)).listeners.click();
  const press = words => all().find(n => n.tag==='button' && (n.textContent===words || all(n).some(c => c.textContent===words))).listeners.click();
  return {tab,press,app,all,accepted,answers,pairings,bridges,events,visit,back,link:Promise.resolve(link),change:()=>changed(),paste:() => all().find(n => n.tag==='button' && n.textContent==='Paste pairing link')};
}
test('first and additional Cubby pairing directions identify the new setting and the icon on older units', async () => {
  const first = await companionPage(), another = await companionPage([{id:'first',name:'First Cubby',confirmed:true,players:[]}]);
  another.back();
  for (const page of [first, another]) {
    const text = page.all().map(n => n.textContent).join(' ');
    assert.match(text, /gear tab.*Parent app.*Add a phone/);
    assert.match(text, /phone icon/);
  }
});
test('paste action adds a second Cubby and invalid input keeps existing pairings visible', async () => {
  const p=await companionPage([{id:'first',name:'First Cubby',confirmed:true,players:[]}]);
  assert.ok(!p.paste(),'a phone with one Cubby opens on that Cubby');
  p.back();
  assert.ok(p.paste(),'the list of Cubbies offers pairing another');
  p.answers.push('https://cubbyarcade.com/parents/#pair='+'a'.repeat(22));
  await p.paste().listeners.click();
  assert.deepEqual(p.accepted,['a'.repeat(22)]);
  assert.ok(p.all().some(n => n.textContent==='First Cubby')); assert.ok(p.all().some(n => n.textContent==='Second Cubby'));
  p.answers.push('https://evil.example/parents/#pair='+'a'.repeat(22));
  await p.paste().listeners.click();
  assert.equal(p.pairings.length,2); assert.equal(p.accepted.length,1);
  assert.ok(p.all().some(n => n.textContent==='First Cubby'),'invalid paste does not replace paired view');
  assert.ok(p.all().some(n => n.textContent.includes('couldn’t be used')));
  assert.ok(p.paste(),'invalid input can be retried');
});
test('unpaired paste control explains copying fresh camera preview before opening', async () => {
  const p=await companionPage(); assert.ok(p.paste());
  assert.ok(p.all().some(n => /camera.*before opening/i.test(n.textContent)));
  p.answers.push('https://cubbyarcade.com/parents/#pair='+'a'.repeat(22)); await p.paste().listeners.click();
  assert.deepEqual(p.accepted,['a'.repeat(22)]);
});

function stickerScan(hash = '#buddy=CB-123456789ABC') {
  const paths=[], calls=[], request={serial:hash.slice(7),number:'0834',status:'searching'};
  let pending=null;
  const extra={location:{origin:'https://play.cubbyarcade.com',pathname:'/parents/',hash,search:''}, history:{replaceState(a,b,path){paths.push(path);},pushState(){}}};
  const api={async requestBuddy(serial){calls.push(serial);pending=request;},buddyRequest:()=>pending,async cancelBuddy(){pending=null;}};
  return {extra,api,calls,paths,request};
}
test('the sticker waits across updates, shows Wi-Fi and fallback, then opens the right Cubby only once',async()=>{
  const s=stickerScan(), old={id:'first',name:'Kitchen',confirmed:true,connected:true,players:[]};
  const p=await companionPage([old],[],s.extra,s.api), words=()=>p.all().map(n=>n.textContent).join(' ');
  assert.deepEqual(s.paths,['/parents/']); assert.deepEqual(s.calls,['CB-123456789ABC']); assert.deepEqual(p.accepted,[]);
  assert.match(words(),/START.*Wi-Fi.*controller/); assert.match(words(),/Add a phone/);
  p.change(); assert.match(words(),/START/);
  s.request.status='waiting'; p.change(); assert.match(words(),/0834/); assert.match(words(),/owner/);
  p.pairings.push({id:'new-room',name:'Indigo',confirmed:true,connected:true,players:[]});
  Object.assign(s.request,{status:'paired',room:'new-room'}); p.change();
  assert.match(words(),/Indigo/); assert.doesNotMatch(words(),/Kitchen|0834/); assert.equal(s.api.buddyRequest(),null);
  p.back(); p.visit('Kitchen'); p.change(); assert.doesNotMatch(words(),/Indigo/);
});
test('a malformed sticker cannot start another pairing or change the relay',async()=>{
  const s=stickerScan('#buddy=CB-000000000000&pair='+'a'.repeat(22)+'&relay=https://example.org'), writes=[];
  const p=await companionPage([],[],{...s.extra,localStorage:{setItem:key=>writes.push(key)}},s.api);
  assert.deepEqual(s.paths,['/parents/']); assert.deepEqual(s.calls,[]); assert.deepEqual(p.accepted,[]); assert.deepEqual(writes,[]);
  assert.ok(p.all().some(n=>/sticker/i.test(n.textContent)));
});
test('a pasted sticker allows cancel, retry after expiry, refusal, and fallback to the screen code',async()=>{
  const s=stickerScan(), p=await companionPage([],[],{},s.api), words=()=>p.all().map(n=>n.textContent).join(' ');
  p.answers.push('https://play.cubbyarcade.com/parents/'+s.extra.location.hash); await p.paste().listeners.click();
  assert.deepEqual(s.calls,['CB-123456789ABC']);
  s.request.status='expired'; p.change(); assert.match(words(),/expired/i);
  s.request.status='searching'; await p.press('Try again'); assert.equal(s.calls.length,2);
  s.request.status='denied'; p.change(); assert.match(words(),/declined|denied/i);
  await p.press('Cancel'); assert.equal(s.api.buddyRequest(),null); assert.ok(p.paste());
  p.answers.push('https://play.cubbyarcade.com/parents/#pair='+'a'.repeat(22)); await p.paste().listeners.click();
  assert.deepEqual(p.accepted,['a'.repeat(22)]);
});
test('a first-boot screen link pasted over a sticker cancels the request but keeps the longer setup window',async()=>{
  const s=stickerScan(), code='a'.repeat(22), calls=[];
  const p=await companionPage([],[],s.extra,{...s.api,acceptPairing(value,options){calls.push([value,options?.keep]);}});
  p.answers.push('https://play.cubbyarcade.com/parents/#pair='+code+'&setup=1'); await p.paste().listeners.click();
  assert.equal(s.api.buddyRequest(),null); assert.deepEqual(calls,[[code,true]]);
  assert.ok(!p.all().some(n=>n.textContent==='Cancel'));
});
test('a sticker with no available discovery service offers a fallback rather than leaving an empty screen',async()=>{
  const s=stickerScan(), p=await companionPage([],[],s.extra);
  assert.ok(p.all().some(n=>/screen code instead/.test(n.textContent)));
  await p.press('Cancel'); assert.ok(p.paste());
});
test('a pairing request keeps the player faces on the owner’s Cubby row', async () => {
  const cubby = {id:'one', name:'Indigo', confirmed:true, connected:true, owner:true,
    requests:[{id:'new',number:'0912'}], players:['fox','bear','owl','frog'].map(avatar => ({avatar}))};
  const HandheldAvatars = require('../runtime/core/avatars.js');
  const p = await companionPage([cubby, {id:'two', name:'Kitchen', confirmed:true, players:[]}], [], {HandheldAvatars});
  const row = () => p.all().find(n => n.className === 'cubby-row' && p.all(n).some(c => c.textContent === 'Indigo'));
  const words = () => p.all(row()).map(n => n.textContent);
  assert.ok(words().includes('Pairing request'));
  assert.ok(words().includes('+2'));
  const faces = p.all(row()).filter(n => n.className === 'face').map(n => n.innerHTML);
  assert.deepEqual(faces, ['fox', 'bear'].map(HandheldAvatars.svg));
  cubby.owner = false; p.change();
  assert.ok(words().includes('Online'));
  assert.ok(!words().includes('Pairing request'));
});

test('only the connected owner can approve, deny or remove another phone from this Cubby',async()=>{
  const decisions=[], removed=[], cubby={id:'one',name:'Indigo',confirmed:true,connected:true,players:[],owner:true,requests:[{id:'new',number:'0912'}],phones:[{id:'owner',name:'Mine',owner:true},{id:'second',name:'Dad'}]};
  const p=await companionPage([cubby],[],{},{decideRequest(...args){decisions.push(args);},revokePhone(...args){removed.push(args);}});
  const words=()=>p.all().map(n=>n.textContent).join(' ');
  assert.match(words(),/0912/); await p.press('Approve'); await p.press('Deny');
  assert.deepEqual(decisions,[['new',true,'one'],['new',false,'one']]);
  p.tab('Settings'); assert.match(words(),/Dad/); assert.equal(p.all().filter(n=>n.textContent==='Remove').length,1);
  await p.press('Remove'); assert.deepEqual(removed,[['second','one']]);
  for (const mode of [{owner:true,connected:false},{owner:false,connected:true}]) {
    Object.assign(cubby,mode); p.change(); assert.doesNotMatch(words(),/Dad|Remove/);
    p.tab('Home'); assert.doesNotMatch(words(),/0912|Approve/); p.tab('Settings');
  }
});


test('game-owned companions come from installed manifests, without public catalogs or special routes', async () => {
  const p = await companionPage([
    {id:'lex-room',name:'Lex',confirmed:true,connected:true,players:[],games:['custom-game'],companions:[{id:'custom-game',companion:{url:'https://publisher.example/phone/?mode=adult',title:'Custom game controls',artwork:'https://publisher.example/icon.png'}}]},
    {id:'fox-room',name:'Fox',confirmed:true,connected:false,players:[],games:[],companions:[]},
    {id:'old-room',name:'Older Cubby',confirmed:true,connected:true,players:[]}
  ], [{id:'good-bribes-only',title:'Good Bribes Only',artwork:'coin.png',parents:'https://game.example/parent/'},
      {id:'uninstalled',title:'Uninstalled',artwork:'other.png',parents:'https://game.example/parent/'}]);
  const anchors = () => p.all().filter(n=>n.tag==='button' && n.className==='game');
  assert.equal(p.all().filter(n=>n.className==='cubby-row').length,3,'the top level lists every Cubby');
  assert.equal(anchors().length,0,'games live on each Cubby\'s own page');
  p.visit('Lex'); p.tab('Games');
  assert.equal(anchors().length,1);
  assert.equal(anchors()[0].href,undefined,'game controls do not navigate away from the installed app');
  p.tab('Home'); p.back(); p.visit('Fox'); p.tab('Games');
  assert.equal(anchors().length,0);
  assert.ok(p.all().some(n=>n.textContent==='No games yet.'));
  p.tab('Home'); p.back(); p.visit('Older Cubby'); p.tab('Games');
  assert.equal(anchors().length,0);
  assert.ok(p.all().some(n=>n.textContent.includes('update Cubby')));
  assert.ok(!p.all().some(n=>n.textContent==='Uninstalled'));
});


test('game controls open within the parent app using its existing link; live changes retain the frame and back restores discovery', async () => {
  const p=await companionPage([{id:'one',name:'Kitchen',confirmed:true,connected:true,players:[],games:['custom-game'],companions:[{id:'custom-game',companion:{url:'https://publisher.example/controls/',title:'Controls'}}]},
    {id:'two',name:'Bedroom',confirmed:true,connected:true,players:[],games:['custom-game'],companions:[{id:'custom-game',companion:{url:'https://other.example/controls/'}}]}]);
  p.visit('Kitchen'); p.tab('Games');
  p.all().find(n=>n.className==='game').listeners.click(); p.press('Grown-up controls');
  const frame=p.all().find(n=>n.tag==='iframe');assert.equal(frame.src,'https://publisher.example/controls/');
  assert.equal(p.bridges.length,1);assert.equal(p.bridges[0].peer,'one');assert.equal(p.bridges[0].game,'custom-game');
  p.change();assert.equal(p.all().find(n=>n.tag==='iframe'),frame,'connection announcements must not reset game edits');
  assert.equal(p.accepted.length,0,'opening controls does not accept a second pairing');
  p.all().find(n=>n.className==='companion-back').listeners.click();
  assert.ok(frame.removed);assert.equal(p.bridges[1],'closed');assert.ok(p.all().some(n=>n.textContent==='Grown-up controls'),'back on that game\'s page');
  p.all().find(n=>n.className==='game-back').listeners.click();assert.equal(p.all().filter(n=>n.className==='game').length,1);
  assert.ok(p.all().some(n=>n.textContent==='Kitchen'));
});
// The page as a phone runs it, with the hooks a resumed app fires.
async function resumablePage({shell = 'aaaaaaaaaaaaaaaa', served, cubby = {}, linkExtra = {}, prompt} = {}) {
  function node(tag) { return {tag,children:[],textContent:'',remove(){},listeners:{},dataset:{},classList:{add(){},remove(){},toggle(){}},appendChild(child) { this.children.push(child); },replaceChildren() { this.children=[]; },setAttribute() {},addEventListener(type,fn) { this.listeners[type]=fn; },focus() {}}; }
  const app=node('div'), events={}, docEvents={}, session=new Map(), page={served: served ?? shell, reloads: 0, fetched: 0, now: 1e6};
  const pairings=[{id:'first',name:'First Cubby',confirmed:true,connected:true,players:[{id:'p_first',name:'Lex',avatar:'cat'}],games:[],companions:[],settings:null,settingsDone:[],...cubby}];
  const link={settings:{send:() => 'id', waiting:() => 0},pairings:() => pairings,onChange() { return () => {}; },...linkExtra};
  const document={getElementById:() => app,createElement:node,visibilityState:'visible',addEventListener(type,fn){docEvents[type]=fn;}};
  const window={CubbyShell:shell,HandheldGameFeeds:require('../runtime/core/game-feeds.js'),document,addEventListener(type,fn){events[type]=fn;},location:{origin:'https://cubby.example',pathname:'/parents/',hash:'',search:'',reload() { page.reloads++; }},
    localStorage:{getItem() { return null; },setItem() {}},sessionStorage:{getItem:k => session.get(k) ?? null,setItem:(k,v) => session.set(k,v)},history:{pushState() {},state:null},
    CubbyLinkAPI:require('../runtime/core/link.js'),CubbyLink:{ready:Promise.resolve(link)},prompt,
    fetch:async (path, options) => { assert.equal(path,'shell.js'); assert.equal(options.cache,'no-store'); page.fetched++; if (page.offline) throw Error('offline'); return {ok:true,text:async () => "window.CubbyShell='"+page.served+"';\n"}; }};
  const RealDate=Date; class Clock extends RealDate { static now() { return page.now; } }
  vm.runInNewContext(read('parents/pairing.js').toString(),{window,URL,URLSearchParams,navigator:{userAgent:'Android'}});
  vm.runInNewContext(read('parents/parents.js').toString(),{window,Date:Clock,setTimeout:() => 1,clearTimeout(){}});
  await new Promise(resolve => setImmediate(resolve));
  const all = (parent=app) => [parent,...parent.children.flatMap(child => all(child))];
  const resume = async () => { page.now += 5*60*1000; docEvents.visibilitychange(); await new Promise(resolve => setImmediate(resolve)); };
  const tab = name => all().find(n => /^tab( on)?$/.test(n.className || '') && all(n).some(c => c.textContent===name)).listeners.click();
  return {tab,page,app,all,document,events,resume,text:() => all().map(n => n.textContent).filter(Boolean)};
}
test('an app brought back from the background reloads itself once onto a newer version, never under an open screen', async () => {
  const same = await resumablePage(); await same.resume();
  assert.equal(same.page.fetched, 1); assert.equal(same.page.reloads, 0, 'the same app stays put');
  const away = await resumablePage(); away.page.offline = true; await away.resume();
  assert.equal(away.page.reloads, 0, 'no network is not a new version');
  const feeds = {max:16,players:{p_first:[{url:'https://play.cubbyarcade.com/catalog',name:'Cubby Arcade',enabled:true,state:'loaded',count:8}]}};
  const p = await resumablePage({served:'bbbbbbbbbbbbbbbb',cubby:{settings:{feeds}}});
  // With the feeds screen open (something may be half typed) it waits for the home screen.
  p.tab('Feeds');
  await p.resume(); assert.equal(p.page.reloads, 0);
  p.events.popstate(); await new Promise(resolve => setImmediate(resolve));
  assert.equal(p.page.reloads, 1, 'back on the home screen it reloads');
  // The reload did not bring the newer app (a host serving mixed copies): it does not spin.
  await p.resume(); await p.resume(); assert.equal(p.page.reloads, 1);
  p.document.visibilityState = 'hidden';
  const hidden = await resumablePage({served:'bbbbbbbbbbbbbbbb'}); hidden.document.visibilityState = 'hidden'; hidden.events.pageshow(); await new Promise(resolve => setImmediate(resolve));
  assert.equal(hidden.page.reloads, 0, 'never behind the grown-up’s back');
});
test('a Cubby that has not told its settings says what makes them appear; one that has offers Game feeds', async () => {
  const old = await resumablePage();
  assert.ok(old.text().some(text => /Settings show here once this Cubby is on its home screen with version 0\.60 or newer/.test(text)));
  assert.ok(!old.text().includes('Add a game feed'));
  const feeds = {max:16,players:{p_first:[{url:'https://play.cubbyarcade.com/catalog',name:'Cubby Arcade',enabled:true,state:'loaded',count:8}]}};
  const current = await resumablePage({cubby:{settings:{feeds}}});
  assert.ok(current.text().includes('Add a game feed'));
  assert.ok(!current.text().some(text => /Settings show here once/.test(text)));
  const pairing = await resumablePage({cubby:{confirmed:false}});
  assert.ok(!pairing.text().some(text => /Settings show here once/.test(text)), 'not while still pairing');
});

test('naming a Cubby tells the Cubby when it can keep a name, and only this phone when it cannot', async () => {
  async function rename(cubby, answer) {
    const sent = [], renamed = [];
    const p = await resumablePage({cubby, prompt: () => answer, linkExtra: {settings: {send: (body, to) => { sent.push([body, to]); return 'id'; }, waiting: () => 0}, renamePairing: (id, label) => { renamed.push([id, label]); }}});
    const before = renamed.splice(0);
    p.tab('Settings');
    const title = p.all().find(n => n.className === 'setting name');
    title.listeners.click();
    // The page runs in its own realm: compare what it sent by value.
    return JSON.parse(JSON.stringify({sent, renamed, before}));
  }
  const feeds = {max:16,players:{p_first:[]}};
  // A Cubby that says its name can be set: it is told, and this phone shows the new name at once.
  let r = await rename({name:'Cubby',ownName:'Cubby',label:null,settings:{feeds,name:''}}, "  Fox's   Buddy ");
  assert.deepEqual(r.sent, [[{name:{value:"Fox's Buddy"}}, {to:'first'}]]);
  assert.deepEqual(r.renamed, [['first', "Fox's Buddy"]]);
  // Back to no name of its own.
  r = await rename({name:"Fox's Buddy",ownName:"Fox's Buddy",label:null,settings:{feeds,name:"Fox's Buddy"}}, '');
  assert.deepEqual(r.sent, [[{name:{value:''}}, {to:'first'}]]);
  // An older Cubby is only named on this phone, as before.
  r = await rename({name:'Cubby',ownName:'Cubby',label:null,settings:{feeds}}, 'Kitchen');
  assert.deepEqual([r.sent, r.renamed], [[], [['first', 'Kitchen']]]);
  // Cancelled: nothing happens.
  r = await rename({name:'Cubby',ownName:'Cubby',label:null,settings:{feeds,name:''}}, null);
  assert.deepEqual([r.sent, r.renamed], [[], []]);
  // The Cubby has said the name back: this phone lets go of its own copy without being asked.
  r = await rename({name:"Fox's Buddy",ownName:"Fox's Buddy",label:"Fox's Buddy",settings:{feeds,name:"Fox's Buddy"}}, null);
  assert.deepEqual(r.before, [['first', '']]);
});

test('a new Cubby\'s first code opens that Cubby\'s own setup page, also on a phone that already has others', async () => {
  const fresh = {id:'new-room',name:null,confirmed:false,setup:true,players:[]};
  const p=await companionPage([{id:'first',name:'First Cubby',confirmed:true,connected:true,players:[]}, fresh]);
  assert.equal(p.all().filter(n=>n.className==='cubby-row').length,2);
  assert.ok(p.all().some(n=>n.textContent==='Setting up'));
  p.visit('New Cubby');
  assert.ok(p.all().some(n=>/START button/.test(n.textContent)),'the guide says how to reach the Wi-Fi screen');
  assert.ok(p.all().some(n=>n.textContent==='Waiting for your Cubby to get online…'));
  Object.assign(fresh,{confirmed:true,connected:true,name:'Indigo',games:[],companions:[]}); p.change();
  assert.ok(!p.all().some(n=>/START button/.test(n.textContent)),'the page turns into the Cubby once it is online');
  assert.ok(p.all().some(n=>n.textContent==='Indigo')); assert.ok(p.all().some(n=>n.textContent==='Online'));
});

test('the list shows the newest Cubby first', async () => {
  const p=await companionPage([{id:'a',name:'Oldest',confirmed:true,players:[],since:100},{id:'b',name:'Newest',confirmed:true,players:[],since:300},{id:'c',name:'Middle',confirmed:true,players:[],since:200}]);
  const names=p.all().filter(n=>n.className==='cubby-name').map(n=>n.textContent);
  assert.deepEqual(names,['Newest','Middle','Oldest']);
});

test('an iPhone carries its Cubbies from Safari into the home-screen app once, and never to a server', () => {
  const code = 'a'.repeat(22), state = {id: 'phone1', pairings: [{room: 'r1', code, role: 'cubby', created: 5, confirmed: true, serial:'CB-0123456789AB', name: 'Indigo', games: ['x'], settings: {big: 'thing'}}]};
  function open({standalone, hash = '', stored = {}, cookie}) {
    const store = {...stored}, moved = [];
    const window = {location: {origin: 'https://play.cubbyarcade.com', pathname: '/parents/', hash, search: ''}, history: {state: null, replaceState(_, __, to) { moved.push(to); }},
      localStorage: {getItem: key => store[key] ?? null, setItem(key, value) { store[key] = value; }}, matchMedia: () => ({matches: standalone}), atob, btoa,
      document: {cookie: cookie || '', querySelector: () => ({remove() { window.manifestRemoved = true; }})}};
    vm.runInNewContext(read('parents/pairing.js').toString(), {window, URL, URLSearchParams, navigator: {userAgent: 'iPhone', standalone}, escape, unescape, encodeURIComponent, decodeURIComponent});
    return {window, store, moved};
  }
  const safari = open({standalone: false, stored: {'cubby:parent-link:v1': JSON.stringify(state)}});
  assert.equal(safari.window.manifestRemoved, true, 'so the home-screen app starts at this very address');
  safari.window.CubbyCarry();
  const address = safari.moved.at(-1); assert.match(address, /^\/parents\/#carry=[A-Za-z0-9_-]+$/, 'after #, which no server sees');
  const app = open({standalone: true, hash: address.slice('/parents/'.length)});
  const taken = JSON.parse(app.store['cubby:parent-link:v1']);
  assert.equal(taken.id, 'phone1'); assert.equal(taken.pairings[0].code, code); assert.equal(taken.pairings[0].name, 'Indigo');
  assert.equal(taken.pairings[0].serial,'CB-0123456789AB');
  assert.equal(taken.pairings[0].settings, undefined, 'only what the link needs is carried');
  assert.equal(app.moved.at(-1), '/parents/', 'and the address is cleaned');
  // Forgotten in the app, then opened again from the same icon: they stay forgotten.
  const again = open({standalone: true, hash: address.slice('/parents/'.length), stored: {...app.store, 'cubby:parent-link:v1': JSON.stringify({id: 'phone1', pairings: []})}});
  assert.equal(JSON.parse(again.store['cubby:parent-link:v1']).pairings.length, 0);
  // An app that already has its own Cubbies keeps them; nonsense is ignored.
  const own = open({standalone: true, hash: address.slice('/parents/'.length), stored: {'cubby:parent-link:v1': JSON.stringify({id: 'other', pairings: [{room: 'z', code}]})}});
  assert.equal(JSON.parse(own.store['cubby:parent-link:v1']).id, 'other');
  assert.equal(open({standalone: true, hash: '#carry=bm9wZQ'}).store['cubby:parent-link:v1'], undefined);
  assert.equal(open({standalone: false}).window.CubbyCarry && open({standalone: true}).window.CubbyCarry, undefined, 'the installed app carries nothing onward');
  // The cookie is the second way across: iOS copies cookies into a home-screen app when it is added.
  const biscuit = /cubby_carry=([A-Za-z0-9_-]+); path=\/parents\/; max-age=31536000; secure; samesite=strict/.exec(safari.window.document.cookie);
  assert.ok(biscuit, 'set in Safari, for this app only, sent only over HTTPS');
  const viaCookie = open({standalone: true, cookie: 'other=1; cubby_carry=' + biscuit[1]});
  assert.equal(JSON.parse(viaCookie.store['cubby:parent-link:v1']).pairings[0].name, 'Indigo');
  safari.store['cubby:parent-link:v1']=JSON.stringify({id:'phone1',pairings:[]});
  safari.window.location.hash=address.slice('/parents/'.length); safari.window.CubbyCarry();
  assert.equal(safari.moved.at(-1),'/parents/'); assert.match(safari.window.document.cookie,/cubby_carry=;.*max-age=0;/);
  assert.match(viaCookie.window.CubbyCarryNote, /address no, cookie yes, took cookie/);
  assert.match(open({standalone: true}).window.CubbyCarryNote, /address no, cookie no, took nothing/);
});

test('install steps match the phone: Safari 26 hides Share behind its menu button, older Safari has it on the bar', () => {
  const steps = agent => { const p = installPage({agent}); p.elements['install-steps'].dataset = {}; p.events.online(); return p.elements['install-steps'].innerHTML; };
  const now = steps('Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/26.1 Mobile/15E148 Safari/604.1');
  assert.match(now, /Tap the menu button[\s\S]*Tap Share[\s\S]*Tap View More[\s\S]*Tap Add to Home Screen[\s\S]*Tap Add</);
  const older = steps('Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1');
  assert.match(older, /Tap Share[\s\S]*Tap Add to Home Screen[\s\S]*Tap Add</); assert.doesNotMatch(older, /menu button|View More/);
  assert.match(steps('Mozilla/5.0 (Linux; Android 16) Chrome/140 Mobile Safari/537.36'), /Tap ⋮[\s\S]*Add to Home screen/);
});

test('games from the Cubby\'s Store are added from its page: the phone asks, the Cubby\'s word decides what is shown', async () => {
  const sent = [], cubby = {id:'room',name:'Indigo',confirmed:true,connected:true,players:[{id:'p1',name:'Lex',avatar:'fox'}],games:[],companions:[],settingsDone:[],
    settings:{store:{player:'p1',games:[{id:'trail-mix',title:'Trail Mix',artwork:'https://trailmix.cubbyarcade.com/discovery/cover.png',state:'store'},{id:'spell-castle',title:'Spell Castle',state:'installed'},
      {id:'waddle-wars~0123456789ab',title:'Waddle Wars',state:'installing'},{id:'Bad Id',title:'Nope',state:'store'},{id:'sneaky',title:'Sneaky',artwork:'javascript:alert(1)',state:'store'}]}}};
  const p = await companionPage([cubby]);
  const link = await p.link; link.settings = {send(body, to) { sent.push([body, to]); return 'm1'; }};
  p.change();
  const text = () => p.all().map(n => n.textContent).filter(Boolean);
  const own = () => { p.press('Installed (' + (cubby.settings.store.games.filter(g => g.state === 'installed').length) + ')'); const said = text(); p.press('Add games (' + cubby.settings.store.games.filter(g => g.state !== 'installed' && !/^(Bad Id|sneaky)$/.test(g.id)).length + ')'); return said; };
  p.tab('Games');
  assert.ok(own().includes('Spell Castle') && !own().includes('Trail Mix'), 'what it has is listed apart from what it could have');
  assert.ok(text().includes('Installing…'));
  assert.ok(!text().includes('Nope') && !text().includes('Sneaky'), 'only what a Cubby can really offer is shown');
  const add = p.all().filter(n => n.className === 'offer-add'); assert.equal(add.length, 1);
  add[0].listeners.click();
  assert.deepEqual(JSON.parse(JSON.stringify(sent)), [[{install:{id:'trail-mix'}},{to:'room'}]]);
  assert.ok(text().includes('Asking Cubby…')); assert.equal(p.all().filter(n => n.className === 'offer-add').length, 0, 'not asked twice');
  cubby.settings.store.games[0].state = 'installing'; p.change();
  assert.equal(text().filter(t => t === 'Installing…').length, 2);
  cubby.settings.store.games[0].state = 'installed'; p.change();
  assert.ok(own().includes('Trail Mix')); assert.ok(!text().includes('Trail Mix'), 'never in both lists');
  // An older Cubby tells its settings but no Store: nothing is shown, never a dead list.
  const old = await companionPage([{id:'o',name:'Old',confirmed:true,connected:true,players:[],games:[],companions:[],settings:{name:'Old'}}]);
  (await old.link).settings = {send() {}}; old.change();
  old.tab('Games'); assert.ok(!old.all().some(n => /^Add games/.test(n.textContent)));
});

test('a Cubby\'s version shows on its page and a newer one is installed from there', async () => {
  const sent = [], cubby = {id:'room',name:'Indigo',confirmed:true,connected:true,players:[],games:[],companions:[],settingsDone:[],settings:{update:{installed:'0.67.0',available:null}}};
  const p = await companionPage([cubby]); (await p.link).settings = {send(body, to) { sent.push([body, to]); return 'm'; }}; p.change();
  const text = () => p.all().map(n => n.textContent).filter(Boolean);
  p.tab('Settings'); assert.ok(text().includes('Version 0.67.0')); assert.ok(text().includes('Up to date ✓'));
  cubby.settings.update.available = '0.68.0'; p.change();
  const go = p.all().find(n => n.tag === 'button' && n.textContent === 'Update to 0.68.0'); assert.ok(go);
  go.listeners.click();
  assert.deepEqual(JSON.parse(JSON.stringify(sent)), [[{update:{}},{to:'room'}]]);
  assert.ok(text().includes('Updating…')); assert.ok(!p.all().some(n => n.textContent === 'Update to 0.68.0'), 'not asked twice');
  cubby.settings.update = {installed:'0.68.0',available:null}; p.change();
  assert.ok(text().includes('Version 0.68.0')); assert.ok(text().includes('Up to date ✓'));
  cubby.settings.update = {installed:'<b>x</b>',available:'0.69.0'}; p.change();
  assert.ok(!p.all().some(n => n.textContent === 'Software'), 'a version that is not a version is not shown');
});

test('a Cubby never heard on this line says it may need its update, offers no button that cannot reach it, and stops saying so once heard', async () => {
  const cubby = {id:'room',name:'Indigo',confirmed:true,connected:false,reached:false,players:[],games:[],companions:[],settingsDone:[],settings:{update:{installed:'0.74.0',available:'0.75.0'}}};
  const p = await companionPage([cubby]); (await p.link).settings = {send() { throw Error('nothing to send'); }}; p.change();
  const text = () => p.all().map(n => n.textContent).filter(Boolean);
  assert.ok(text().some(t => /off or out of reach.*may need its software update: on the Cubby, open the gear tab/.test(t)));
  assert.ok(!text().some(t => /^Update to/.test(t))); p.tab('Settings'); assert.ok(text().includes('Version 0.74.0')); assert.ok(!text().some(t => /^Update to/.test(t))); p.tab('Home');
  Object.assign(cubby, {reached:true}); p.change();
  assert.ok(text().some(t => /off or out of reach/.test(t)) && !text().some(t => /may need its software update/.test(t)), 'only away');
  Object.assign(cubby, {connected:true}); p.change(); assert.ok(text().includes('Update to 0.75.0'));
  const pairing = await companionPage([{id:'n',name:null,confirmed:false,reached:false,players:[]}]);
  assert.ok(pairing.all().some(n => /Still pairing\?.*software update first/.test(n.textContent)));
});

test('while the page also hears older Cubbies, one that connects gets its update button and one that is away is only away', async () => {
  const sent = [], cubby = {id:'room',name:'Indigo',confirmed:true,connected:true,reached:false,players:[],games:[],companions:[],settingsDone:[],settings:{update:{installed:'0.74.0',available:'0.75.0'}}};
  const p = await companionPage([cubby], [], {CubbyOlder:{}}); (await p.link).settings = {send(body, to) { sent.push([body, to]); return 'm'; }}; p.change();
  const text = () => p.all().map(n => n.textContent).filter(Boolean), hint = page => page.all().some(n => n.className === 'hint may-update' || /may need its software update/.test(n.textContent));
  p.all().find(n => n.tag === 'button' && n.textContent === 'Update to 0.75.0').listeners.click();
  assert.deepEqual(JSON.parse(JSON.stringify(sent)), [[{update:{}},{to:'room'}]]); assert.ok(text().includes('Updating…'));
  Object.assign(cubby, {reached:true,settings:{update:{installed:'0.75.0',available:null}}}); p.change(); p.tab('Settings'); assert.ok(text().includes('Up to date ✓'), 'back on the new version'); p.tab('Home');
  Object.assign(cubby, {reached:false,connected:false}); p.change(); assert.ok(text().some(t => /off or out of reach/.test(t))); assert.ok(!hint(p));
  for (const setup of [true, false]) assert.ok(!hint(await companionPage([{id:'n',name:null,confirmed:false,setup,reached:false,players:[]}], [], {CubbyOlder:{}})));
  const html = read('parents/index.html').toString(), shell = read('parents/worker.js').toString();
  for (const [, file] of html.matchAll(/<script src="([a-z-]+\.js)"/g)) assert.ok(shell.includes("'/parents/" + file + "'"), file + ' opens offline too');
});

test('a Store too long to tell says there is more, and a feed list too big to send says so', async () => {
  const feeds = {max:16,players:{p_first:[{url:'https://play.cubbyarcade.com/catalog',name:'Cubby Arcade',enabled:true,state:'loaded',count:8}]}};
  const p = await resumablePage({cubby:{settings:{feeds,store:{player:'p_first',games:[],more:true}}}, linkExtra:{settings:{send() { throw Error('Too big to send: a message must be JSON under 11000 bytes'); }, waiting:() => 0}}});
  p.tab('Games'); p.all().find(n => n.textContent === 'Add games').listeners.click();
  assert.ok(p.text().includes('There are more games in the Store on the Cubby itself.')); assert.ok(!p.text().some(t => /nothing to add/.test(t)));
  p.tab('Feeds');
  p.all().find(n => n.className === 'feed-switch').listeners.click();
  assert.ok(p.text().some(t => /too much to send at once/.test(t)));
});

test('Home is a summary: however many games there are it lists none, and says what is happening to them', async () => {
  const games = ['a','b','c','d','e','f'].map(id => ({id,title:'Game '+id,state:'installed'})); games[4].state = 'installing'; games[5].state = 'failed';
  const versions = {checking:false,games:{a:{installed:'1.0.0',store:'1.1.0',state:'updating'}}};
  const p = await companionPage([{id:'room',name:'Indigo',confirmed:true,connected:true,players:[],games:[],companions:[],settingsDone:[],settings:{versions,store:{games},update:{installed:'0.75.0',available:'0.76.0'}}}]);
  const at = text => p.all().findIndex(n => n.textContent === text);
  const order = ['Indigo','Online','Update to 0.76.0','4 games','1 installing · 1 updating','1 couldn’t install or update','Home','Games','Feeds','Settings'].map(at);
  assert.ok(order.every(i => i >= 0), String(order)); assert.deepEqual(order, [...order].sort((a, b) => a - b));
  for (const elsewhere of ['Game a','Game e','Version 0.75.0','Forget Indigo']) assert.ok(at(elsewhere) < 0, elsewhere);
  p.press('4 games'); assert.ok(at('Game a') > 0 && at('Game e') < 0);
  p.tab('Settings'); assert.ok(at('Version 0.75.0') > 0 && at('Forget Indigo') > 0);
});

test('the phone\'s back button leaves a game, then its tab, then the Cubby, and a reload opens where it was', async () => {
  const entries = [null]; let now = 0, page;
  const history = {get state() { return entries[now]; }, pushState(state) { entries.length = ++now; entries.push(JSON.parse(JSON.stringify(state))); }, replaceState(state) { entries[now] = JSON.parse(JSON.stringify(state)); },
    go(by) { now += by; page.events.popstate(); }, back() { this.go(-1); }};
  const settled = () => new Promise(resolve => setImmediate(resolve));
  const cubbies = ['one','two'].map(id => ({id,name:id,confirmed:true,connected:true,players:[],games:['mine'],companions:[],settingsDone:[]}));
  page = await companionPage(cubbies, [], {history});
  const has = cls => page.all().some(n => n.className === cls);
  page.visit('one'); page.tab('Settings'); page.tab('Games'); page.all().find(n => n.className === 'game').listeners.click(); assert.ok(has('game-cover'));
  const again = await companionPage(cubbies, [], {history}); assert.ok(again.all().some(n => n.className === 'game-cover'), 'reloaded in place');
  history.back(); await settled(); assert.ok(has('game-grid'));
  history.back(); await settled(); assert.ok(has('hero'), 'tabs do not pile up behind the back button');
  history.back(); await settled(); assert.ok(has('cubby-row')); assert.equal(now, 0);
  page.visit('two'); page.tab('Games'); page.all().find(n => n.className === 'game').listeners.click(); page.tab('Home'); await settled();
  assert.ok(has('hero')); assert.equal(now, 1); page.back(); await settled(); assert.ok(has('cubby-row')); assert.equal(now, 0);
});

test('the Feeds tab keeps what is being typed while the Cubby says things', async () => {
  let changed; const feeds = {max:16,players:{p_first:[]}};
  const p = await resumablePage({cubby:{settings:{feeds}}, linkExtra:{onChange(fn) { changed = fn; return () => {}; }}});
  p.tab('Feeds'); const box = p.all().find(n => n.className === 'feed-url'); box.value = 'https://half';
  feeds.players.p_first.push({url:'https://games.example/c',name:'Dad games',enabled:true,state:'loaded',count:2}); changed();
  assert.equal(p.all().find(n => n.className === 'feed-url'), box); assert.ok(p.text().includes('Dad games'), 'and the list is up to date');
});

test('a family\'s own feeds come first on the page, with how each is doing, and adding one opens ready to paste', async () => {
  const own = {url:'https://games.example/catalog.json',name:'Dad games',enabled:true,state:'loaded',count:2}, cubbys = {url:'https://play.cubbyarcade.com/catalog',name:'Cubby Arcade',enabled:true,state:'loaded',count:8};
  const players = [{id:'p_first',name:'Lex',avatar:'cat'},{id:'p_two',name:'June',avatar:'bunny'}];
  const p = await resumablePage({cubby:{players,settings:{update:{installed:'0.75.0',available:'0.76.0'},feeds:{max:16,players:{p_first:[cubbys,own],p_two:[cubbys,own,{...own,url:'https://broken.example/c',name:'Broken',state:'unavailable'}]}}}}});
  const said = p.text(), at = text => said.indexOf(text);
  assert.ok(at('Your own games') > 0 && at('Your own games') < at('Update to 0.76.0'));
  assert.equal(said.filter(t => t === 'Dad games').length, 1, 'one row, whoever has it'); assert.ok(at('2 games · Lex, June') > 0); assert.ok(at('Couldn’t load · June') > 0);
  assert.ok(at('Cubby Arcade') < 0, 'the feed every Cubby has is not theirs');
  p.all().find(n => n.textContent === 'Add a game feed').listeners.click();
  const order = p.all().map(n => n.className); assert.ok(order.indexOf('card feed-add') < order.indexOf('feed-list'), 'the form is above the list');
});

test('the home-screen notice stays dismissed on this phone, and can be brought back', () => {
  const stored = {}, shown = p => [!p.elements['install-card'].hidden, !p.elements['install-again'].hidden];
  const p = installPage({ios: true, stored}); assert.deepEqual(shown(p), [true, false]);
  p.elements['install-dismiss'].click(); assert.deepEqual(shown(p), [false, true]);
  const later = installPage({ios: true, stored}); assert.deepEqual(shown(later), [false, true], 'after a reload too');
  later.elements['install-again'].click(); assert.deepEqual(shown(later), [true, false]); assert.equal(later.elements['install-details'].open, true);
  assert.deepEqual(shown(installPage({standalone: true, stored: {'cubby:parents:install-dismissed:v1': '1'}})), [false, false], 'the installed app offers neither');
});

test('each game shows the version on the Cubby and in its Store, and a check for newer ones is asked for once', async () => {
  const sent = [], games = {same:{installed:'1.0.0',store:'1.0.0'},behind:{installed:'1.0.0',store:'1.1.0',state:'failed'},moving:{installed:'2.0.0',store:'2.1.0',state:'updating'},fresh:{installed:'3.0.0'},unread:{installed:'4.0.0',state:'failed'},bad:{installed:'<b>x</b>',store:'1.0.0'}};
  const cubby = {id:'room',name:'Indigo',confirmed:true,connected:true,players:[],games:Object.keys(games),companions:[],settingsDone:[],settings:{versions:{checking:false,games}}};
  const p = await companionPage([cubby]); (await p.link).settings = {send(body, to) { sent.push([body, to]); return 'm1'; }}; p.change();
  p.tab('Games');
  const lines = () => p.all().filter(n => /^game-version/.test(n.className || '')).map(n => n.textContent), button = () => p.all().find(n => /check-games/.test(n.className || ''));
  assert.deepEqual(lines(), ['1.0.0','Couldn’t update','Updating…','3.0.0','Couldn’t check for updates']);
  assert.equal(button().textContent, 'Check for updates'); button().listeners.click();
  assert.deepEqual(JSON.parse(JSON.stringify(sent)), [[{check:{}},{to:'room'}]]);
  assert.equal(button().textContent, 'Checking…'); assert.equal(button().disabled, true);
  cubby.connected = false; p.change(); assert.equal(button().textContent, 'Waiting for Cubby');
  cubby.connected = true; cubby.settingsDone = ['m1']; cubby.settings.versions.checking = true; p.change(); assert.equal(button().textContent, 'Checking…');
  cubby.settings.versions.checking = false; p.change(); assert.equal(button().textContent, 'Check for updates'); assert.equal(button().disabled, false);
  games.behind.state = undefined; p.change(); assert.ok(lines().includes('1.0.0 → 1.1.0'));
  p.press('Behind'); const facts = p.all().filter(n => /^d[td]$/.test(n.tag)).map(n => n.textContent); assert.deepEqual(facts, ['Installed','1.0.0','Store','1.1.0']); p.all().find(n => n.className === 'game-back').listeners.click();
  delete cubby.settings.versions; p.change(); assert.equal(button(), undefined, 'an older Cubby shows no dead button'); assert.deepEqual(lines(), []);
});
