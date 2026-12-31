'use strict';
// The link's rules, run through the shared code over an in-memory relay.
const test = require('node:test'), assert = require('node:assert/strict');
const Link = require('../runtime/core/link.js');

function memoryStorage() { const map = new Map(); return {getItem: k => map.has(k) ? map.get(k) : null, setItem: (k, v) => { map.set(k, String(v)); }, removeItem: k => { map.delete(k); }, map}; }
// A relay as unhelpful as the real one: it copies a post to whoever is listening, the sender too, and keeps nothing.
// `net.lose(post)` drops one, `net.refuse(post)` answers with an error, `net.pass(ms)` moves every device's waiting clock.
function world() {
  const ends = new Set(), net = {time: 1000, posts: [], lose: () => false, refuse: () => null, clock: () => net.time, pass(ms) { net.time += ms; }};
  net.transport = () => {
    const end = {id: '', rooms: [], online: true, listener: () => {}, emit(event) { return Promise.resolve().then(() => end.listener(event)); }};
    ends.add(end);
    const api = {
      end,
      on(fn) { end.listener = fn; },
      async setRooms(id, list) { end.id = id; const fresh = list.filter(room => !end.rooms.includes(room)); end.rooms = list; if (end.online) for (const room of fresh) end.emit({type: 'open', room}); },
      async send(room, data) {
        if (!end.online) throw Error('Offline');
        const post = {room, from: end.id, end, data, size: end.id.length + 1 + data.length}; net.posts.push(post);
        assert.ok(post.size <= 16384, 'the relay takes 16 KiB');
        const no = net.refuse(post); if (no) throw Object.assign(Error('Refused'), no);
        if (net.lose(post)) return;
        for (const other of ends) if (other.online && other.rooms.includes(room)) other.emit({type: 'message', room, data});   // the echo reaches the core here on purpose
      },
      async dispose() { api.offline(); },
      offline() { end.online = false; for (const room of end.rooms) end.listener({type: 'close', room}); },
      online() { end.online = true; for (const room of end.rooms) end.emit({type: 'open', room}); }
    };
    return api;
  };
  return net;
}
// Key derivation runs off-thread, so give real time, not just turns of the loop.
const settle = async () => { for (let i = 0; i < 6; i++) await new Promise(done => setTimeout(done, 20)); };
function device(net, role, extra = {}) {
  const storage = extra.storage || memoryStorage(), transport = net.transport();
  const link = Link.createLink({role, storage, transport, describe: () => role === 'cubby' ? {name: 'Cubby', players: [{id: 'p_first', name: 'Lex', avatar: 'cat'}]} : {name: 'Phone'}, player: extra.player, clock: net.clock, setInterval: () => null, ...extra.link});   // tests announce by hand
  return {link, storage, transport};
}
async function pair(net, cubbyExtra, parentExtra) {
  const cubby = device(net, 'cubby', cubbyExtra), parent = device(net, 'parent', parentExtra);
  await cubby.link.start(); await parent.link.start();
  const code = await cubby.link.beginPairing();
  const room = await parent.link.acceptPairing(code);
  await settle();
  return {cubby, parent, code, room};
}

test('a scanned code pairs the two and each learns who the other is', async () => {
  const {cubby, parent, room} = await pair(world());
  assert.deepEqual(cubby.link.pairings().map(p => [p.id, p.role, p.name, p.confirmed, p.connected]), [[room, 'parent', 'Phone', true, true]]);
  const seen = parent.link.pairings()[0];
  assert.deepEqual([seen.role, seen.name, seen.confirmed, seen.connected], ['cubby', 'Cubby', true, true]);
  assert.deepEqual(seen.players, [{id: 'p_first', name: 'Lex', avatar: 'cat'}]);
});

test('a message waits for its game to open, arrives once, and then stops being held', async () => {
  const {cubby, parent, room} = await pair(world());
  const phone = parent.link.channel('good-bribes-only');
  phone.send({wheel: 7}, {to: room}); await settle();
  assert.equal(phone.waiting(), 0, 'stored on the Cubby, so the phone lets go of it');
  const got = [];
  cubby.link.channel('good-bribes-only').onMessage(message => got.push(message)); await settle();
  assert.deepEqual(got.map(m => [m.body, m.from.name, m.from.role]), [[{wheel: 7}, 'Phone', 'parent']]);
  const again = []; cubby.link.channel('good-bribes-only').onMessage(message => again.push(message)); await settle();
  assert.deepEqual(again, [], 'delivered once');
  const other = []; cubby.link.channel('another-game').onMessage(message => other.push(message)); await settle();
  assert.deepEqual(other, [], 'another game never sees it');
});

test('a message for one player waits for that player', async () => {
  let playing = 'p_first';
  const {cubby, parent, room} = await pair(world(), {player: () => playing});
  const got = []; cubby.link.channel('good-bribes-only').onMessage(message => got.push([message.player, message.body]));
  const phone = parent.link.channel('good-bribes-only');
  phone.send('for sam', {to: room, player: 'p_sam'}); phone.send('for everyone', {to: room}); await settle();
  assert.deepEqual(got, [[null, 'for everyone']]);
  playing = 'p_sam'; cubby.link.channel('good-bribes-only').onMessage(message => got.push([message.player, message.body])); await settle();
  assert.deepEqual(got.slice(1).every(entry => entry[0] === 'p_sam' && entry[1] === 'for sam') && got.length > 1, true);
  cubby.link.channel('good-bribes-only').send('hi');
  assert.equal(JSON.parse(cubby.storage.getItem('cubby:link:outbox:v1')).at(-1).player, 'p_sam', 'a game speaks as the player playing it');
});

test('both sides work out the same game secret with no connection, different per label and game', async () => {
  const {cubby, parent, room} = await pair(world());
  parent.transport.offline(); await settle();
  const a = await cubby.link.channel('good-bribes-only').key(room, 'coin:p_first'), b = await parent.link.channel('good-bribes-only').key(room, 'coin:p_first');
  assert.equal(a, b); assert.equal(Buffer.from(a, 'base64url').length, 32);
  assert.notEqual(a, await cubby.link.channel('good-bribes-only').key(room, 'coin:p_sam'));
  assert.notEqual(a, await cubby.link.channel('another-game').key(room, 'coin:p_first'));
});

test('pairing survives a new page, an unscanned code expires, and removing a phone forgets it', async () => {
  const net = world(), {cubby, parent, room} = await pair(net);
  const next = device(net, 'cubby', {storage: cubby.storage}); cubby.transport.offline();
  await next.link.start(); await settle();
  assert.deepEqual(next.link.pairings().map(p => [p.id, p.name, p.confirmed]), [[room, 'Phone', true]]);
  const first = await next.link.beginPairing(); await next.link.beginPairing();
  assert.equal(next.link.pairings().length, 2, 'only one unscanned code at a time');
  const late = device(net, 'parent'); await late.link.start(); await late.link.acceptPairing(first); await settle();
  assert.equal(late.link.pairings()[0].confirmed, false);
  assert.equal(late.link.pairings()[0].connected, false, 'the replaced code no longer works');
  next.link.channel('good-bribes-only').send('held');
  await next.link.removePairing(room);
  assert.deepEqual(next.link.pairings().filter(p => p.confirmed), []);
  assert.equal(JSON.parse(next.storage.getItem('cubby:link:outbox:v1')).length, 0);
  await settle();   // the phone hears what was already in flight first
  net.pass(60000); await parent.link.announce();
  assert.equal(parent.link.pairings()[0].connected, false);
});

test('a paired device can be renamed on this side only, and keeps the name when it says hello again', async () => {
  const net = world(), {cubby, parent, room} = await pair(net);
  await parent.link.renamePairing(room, '  Living room Cubby  ');
  assert.deepEqual([parent.link.pairings()[0].name, parent.link.pairings()[0].ownName], ['Living room Cubby', 'Cubby']);
  assert.equal(cubby.link.pairings()[0].name, 'Phone', 'the other side is untouched');
  parent.transport.offline(); parent.transport.online(); await settle();
  const next = device(net, 'parent', {storage: parent.storage}); await next.link.start(); await settle();
  assert.equal(next.link.pairings()[0].name, 'Living room Cubby', 'kept across pages and after a fresh hello');
  await next.link.renamePairing(room, ''); assert.equal(next.link.pairings()[0].name, 'Cubby');
  await assert.rejects(next.link.renamePairing('nope', 'x'), /Unknown/);
});

test('two pages on one phone never write back each other\'s stale copy', async () => {
  const net = world(), {parent, room} = await pair(net);
  const other = device(net, 'parent', {storage: parent.storage}); await other.link.start(); await settle();
  await other.link.renamePairing(room, 'Car Cubby');
  // The first page then saves something of its own (a hello arriving, say).
  parent.transport.offline(); parent.transport.online(); await settle();
  await parent.link.channel('good-bribes-only').key(room, 'x');
  assert.equal(parent.link.pairings()[0].name, 'Car Cubby');
  assert.equal(JSON.parse(parent.storage.getItem('cubby:parent-link:v1')).pairings[0].label, 'Car Cubby');
  const seen = []; parent.link.onChange(() => seen.push(1)); await other.link.renamePairing(room, 'Kitchen'); await parent.link.refresh();
  assert.ok(seen.length > 0, 'a page hears about a change made by another'); assert.equal(parent.link.pairings()[0].name, 'Kitchen');
});

test('a game asks its channel who is playing', async () => {
  let who = 'p_dad';
  const net = world(), cubby = device(net, 'cubby', {player: () => who});
  await cubby.link.start();
  assert.equal(cubby.link.channel('good-bribes-only').player(), 'p_dad');
  who = 'p_lex'; assert.equal(cubby.link.channel('good-bribes-only').player(), 'p_lex');
});

test('a phone must say which Cubby, and oversize or bad input is refused', async () => {
  const {cubby, parent} = await pair(world());
  assert.throws(() => parent.link.channel('good-bribes-only').send('x'), /which Cubby/);
  assert.throws(() => cubby.link.channel('good-bribes-only').send('x'.repeat(Link.MAX_MESSAGE)), /Too big/);
  assert.throws(() => cubby.link.channel('Bad Id'), /Invalid game id/);
  await assert.rejects(parent.link.acceptPairing('nope'), /Invalid pairing code/);
});

test('each Cubby announces its installed games, updates them and keeps last inventory offline', async () => {
  const net = world(), parent = device(net, 'parent');
  let games = [{id:'good-bribes-only', companion:{url:'https://publisher.example/phone/',title:'Phone controls'}}, {id:'spell-castle'}];
  const cubby = Link.createLink({role:'cubby', storage:memoryStorage(), transport:net.transport(), games:() => games, clock:net.clock, setInterval:() => null});
  await cubby.start(); await parent.link.start();
  await parent.link.acceptPairing(await cubby.beginPairing()); await settle();
  assert.deepEqual(parent.link.pairings()[0].games, ['good-bribes-only','spell-castle']);
  assert.deepEqual(parent.link.pairings()[0].companions,[{id:'good-bribes-only',companion:{url:'https://publisher.example/phone/',title:'Phone controls'}}]);
  games[0].companion={url:'https://publisher.example/updated/'}; await cubby.announce(); await settle();
  assert.equal(parent.link.pairings()[0].companions[0].companion.url,'https://publisher.example/updated/');
  await cubby.setGamesProvider(() => { throw Error('inventory unavailable'); }); await settle();
  assert.deepEqual(parent.link.pairings()[0].games, ['good-bribes-only','spell-castle'], 'failed inventory never becomes an empty library');
  await cubby.setGamesProvider(() => games);
  games[0].companion={url:'javascript:alert(1)'}; await cubby.announce(); await settle();
  assert.deepEqual(parent.link.pairings()[0].companions, [], 'unsafe game metadata never becomes a phone link');
  games = []; await cubby.announce(); await settle();
  assert.deepEqual(parent.link.pairings()[0].games, []);
  assert.deepEqual(parent.link.pairings()[0].companions, []);
  await cubby.stop(); await settle();
  assert.deepEqual(parent.link.pairings()[0].games, []);
});

test('a scoped parent page sees and sends to only its selected Cubby, never falls back', async () => {
  const net = world(), {cubby,parent,room} = await pair(net);
  const second = device(net,'cubby'); await second.link.start();
  const otherRoom = await parent.link.acceptPairing(await second.link.beginPairing()); await settle();
  const scoped = Link.createLink({role:'parent',storage:parent.storage,transport:net.transport(),peer:room,clock:net.clock,setInterval:() => null});
  await scoped.start();
  assert.deepEqual(scoped.pairings().map(p=>p.id),[room]);
  const channel=scoped.channel('good-bribes-only');
  assert.throws(()=>channel.send('wrong',{to:otherRoom}),/selected Cubby/);
  await assert.rejects(channel.key(otherRoom,'coin:p_first'),/selected Cubby/);
  channel.send('right');
  const held=JSON.parse(parent.storage.getItem('cubby:parent-link:outbox:v1'));
  assert.equal(held.at(-1).to,room);
  cubby.link.channel('good-bribes-only').send('from selected');
  second.link.channel('good-bribes-only').send('from other');
  await settle();
  const seen=[]; channel.onMessage(message=>seen.push(message.body)); await settle();
  assert.deepEqual(seen,['from selected']);
  assert.ok(JSON.parse(parent.storage.getItem('cubby:parent-link:inbox:v1:good-bribes-only')).some(message=>message.body==='from other'), 'another Cubby’s updates stay available for its own page');
  await scoped.removePairing(room);
  assert.deepEqual(scoped.pairings(),[]);
  assert.throws(()=>channel.send('stale'),/Unknown paired device/);
});


test('game-page install scopes the ready link as used by existing external companions', async () => {
  const net=world(), {parent,room}=await pair(net);
  const second=device(net,'cubby');await second.link.start();
  await parent.link.acceptPairing(await second.link.beginPairing());await settle();
  const page = search => ({document:{},location:{pathname:'/parents/good-bribes-only/',search,protocol:'https:'},localStorage:parent.storage,crypto:globalThis.crypto,CubbyLinkOptions:{role:'parent',transport:{on() {},async setRooms() {},async dispose() {}}},navigator:{userAgent:'Phone'}});
  const scoped=await Link.install(page('?cubby='+room)).ready;
  assert.deepEqual(scoped.pairings().map(p=>p.id),[room]);
  assert.deepEqual(scoped.channel('good-bribes-only').peers().map(p=>p.id),[room]);
  const invalid=await Link.install(page('?cubby=')).ready;
  assert.deepEqual(invalid.pairings(),[]);
  assert.throws(()=>invalid.channel('good-bribes-only').send('wrong'),/Unknown paired device/);
  await scoped.stop();await invalid.stop();
});

test('queued-message counts may be scoped to one Cubby without revealing another Cubby queue', async () => {
  const net=world(), first=await pair(net), second=device(net,'cubby');await second.link.start();
  const code=await second.link.beginPairing(), room=await first.parent.link.acceptPairing(code);await settle();
  first.cubby.transport.offline();second.transport.offline();await settle();
  const line=first.parent.link.channel('queue-scope');line.send({t:'one'},{to:first.room});line.send({t:'two'},{to:room});
  assert.equal(line.waiting(),2);assert.equal(line.waiting(first.room),1);assert.equal(line.waiting(room),1);assert.equal(line.waiting('other-room'),0);
});

test('a Cubby tells a phone its settings, takes a change when its hub is up, and says when it is done', async () => {
  const net = world(), parent = device(net, 'parent');
  let feeds = ['https://one.test/catalog'];
  const cubbyOptions = () => ({role:'cubby', storage:cubbyStorage, transport:net.transport(), settings:() => ({feeds}), clock:net.clock, setInterval:() => null});
  const cubbyStorage = memoryStorage(); let cubby = Link.createLink(cubbyOptions());
  await cubby.start(); await parent.link.start();
  const room = await parent.link.acceptPairing(await cubby.beginPairing()); await settle();
  assert.deepEqual(parent.link.pairings()[0].settings, {feeds:['https://one.test/catalog']});
  assert.deepEqual(parent.link.pairings()[0].settingsDone, []);
  // No hub yet (a game is the page showing): the change is stored and waits, not done.
  const id = parent.link.settings.send({feeds:['https://two.test/catalog']}, {to: room}); await settle();
  assert.equal(parent.link.settings.waiting(room), 0, 'the Cubby holds it now');
  assert.deepEqual(parent.link.pairings()[0].settingsDone, []);
  // The hub opens on a new page and applies it; only when that finishes does the phone hear.
  await cubby.stop(); cubby = Link.createLink(cubbyOptions()); await cubby.start(); await settle();
  let finish; const seen = [];
  cubby.settings.onMessage(message => { seen.push(message.body); return new Promise(done => { finish = done; }); }); await settle();
  assert.deepEqual(seen, [{feeds:['https://two.test/catalog']}]);
  assert.deepEqual(parent.link.pairings()[0].settingsDone, []);
  feeds = ['https://two.test/catalog']; finish(); await settle();
  assert.deepEqual(parent.link.pairings()[0].settings, {feeds:['https://two.test/catalog']});
  assert.deepEqual(parent.link.pairings()[0].settingsDone, [id]);
  // A provider that fails says nothing; the phone keeps what it last heard.
  await cubby.setSettingsProvider(() => { throw Error('unavailable'); }); await settle();
  assert.deepEqual(parent.link.pairings()[0].settings, {feeds:['https://two.test/catalog']});
});

test('no game channel reaches Cubby settings, and a phone never takes settings changes', async () => {
  const {cubby, parent, room} = await pair(world());
  assert.throws(() => cubby.link.channel('~cubby'), /Invalid game id/);
  assert.throws(() => parent.link.channel('~cubby'), /Invalid game id/);
  assert.equal(parent.link.pairings()[0].settings, null, 'a Cubby with no settings to tell');
  let heard = 0; parent.link.settings.onMessage(() => { heard++; });
  cubby.link.settings.send({feeds:[]}, {to: room}); await settle();
  assert.equal(heard, 0);
  assert.equal(cubby.link.settings.waiting(room), 1, 'unacknowledged, never stored on the phone');
});

test('a game page knows its own plain id, also when it is a second feed\'s copy served under its key', () => {
  const page = pathname => Link.install({document:{},location:{pathname,search:'',protocol:'https:'},localStorage:memoryStorage(),crypto:globalThis.crypto,CubbyLinkOptions:{transport:{on() {},async setRooms() {},async dispose() {}}}});
  assert.equal(page('/games/good-bribes-only/index.html').game, 'good-bribes-only');
  assert.equal(page('/games/good-bribes-only~0123456789ab/index.html').game, 'good-bribes-only');
  assert.equal(page('/__cubby_games__/good-bribes-only~0123456789ab/' + 'a'.repeat(32) + '/index.html').game, 'good-bribes-only');
  assert.equal(page('/games/good-bribes-only~nothex/index.html').game, null);
  assert.equal(page('/index.html').game, null);
});

test("a Cubby's own name, set from a paired phone, is the name it tells every phone", async () => {
  const {createPlatform} = require('../runtime/core/platform.js');
  const net = world(), storage = memoryStorage(), mirrored = [];
  const platform = createPlatform({storage, document: {}, bridge: {setDeviceName: async name => { mirrored.push(name); }}});
  // The Cubby's page as a host loads it: no name of its own yet, so it is "Cubby".
  const cubby = await Link.install({document: {}, location: {pathname: '/native/index.html', search: '', protocol: 'https:'}, localStorage: storage, crypto: globalThis.crypto,
    CubbyLinkOptions: {transport: net.transport(), clock: net.clock, setInterval: () => null}}).ready;
  // As the hub wires it: what a phone may see, and what it may change.
  await cubby.setSettingsProvider(async () => ({name: platform.deviceName()}));
  cubby.settings.onMessage(message => platform.setDeviceName(message.body.name.value));
  const parent = device(net, 'parent'); await parent.link.start();
  const room = await parent.link.acceptPairing(await cubby.beginPairing()); await settle();
  assert.deepEqual([parent.link.pairings()[0].name, parent.link.pairings()[0].settings], ['Cubby', {name: ''}]);
  // The phone app's rename: tell the Cubby, and show the new name here at once.
  parent.link.settings.send({name: {value: "  Fox's   Buddy "}}, {to: room}); await parent.link.renamePairing(room, "Fox's Buddy"); await settle(); await settle();
  assert.equal(platform.deviceName(), "Fox's Buddy");
  assert.deepEqual(mirrored, ["Fox's Buddy"], 'the host keeps its own copy');
  const told = parent.link.pairings()[0];
  assert.deepEqual([told.name, told.ownName, told.label, told.settings], ["Fox's Buddy", "Fox's Buddy", "Fox's Buddy", {name: "Fox's Buddy"}]);
  // The Cubby said the name back, so the phone lets go of its own copy: the next rename from any phone shows here.
  await parent.link.renamePairing(room, ''); assert.deepEqual([parent.link.pairings()[0].name, parent.link.pairings()[0].label], ["Fox's Buddy", null]);
  const second = device(net, 'parent'); await second.link.start();
  await second.link.acceptPairing(await cubby.beginPairing()); await settle();
  assert.equal(second.link.pairings()[0].name, "Fox's Buddy", 'a phone paired later hears it too');
  // No name is "Cubby" again; a name that is not one short line is refused and changes nothing.
  await platform.setDeviceName(''); assert.equal(platform.deviceName(), ''); assert.equal(storage.getItem('cubby:name:v1'), null);
  await platform.setDeviceName('Car'); await assert.rejects(platform.setDeviceName('x'.repeat(41)), /Invalid name/); await assert.rejects(platform.setDeviceName(7), /Invalid name/);
  assert.equal(platform.deviceName(), 'Car');
  await cubby.dispose?.();
});

// --- what makes an unreliable relay reliable ---
const FEED = body => ({feeds: {player: 'p_first', config: {schema: 1, feeds: [{url: body, name: 'Feed', enabled: true}]}}});
// A Cubby with the hub showing: it applies a feed change and tells what it has.
function hub(net, storage = memoryStorage()) {
  const have = {feeds: [], applied: []}, transport = net.transport();
  const link = Link.createLink({role: 'cubby', storage, transport, describe: () => ({name: 'Cubby', players: [{id: 'p_first', name: 'Lex', avatar: 'cat'}]}),
    settings: () => ({feeds: {max: 16, players: {p_first: have.feeds}}}), clock: net.clock, setInterval: () => null});
  link.settings.onMessage(async message => { have.applied.push(message.id); have.feeds = message.body.feeds.config.feeds; });
  return {link, transport, storage, have};
}
async function withHub(net = world()) {
  const cubby = hub(net), parent = device(net, 'parent'); await cubby.link.start(); await parent.link.start();
  const room = await parent.link.acceptPairing(await cubby.link.beginPairing()); await settle();
  return {net, cubby, parent, room, told: () => parent.link.pairings()[0]};
}
// Time going by with both pages open, a couple of seconds at a time.
async function live(net, links, seconds) { for (let t = 0; t < seconds; t += 2) { net.pass(2000); for (const each of links) await each.announce(); await new Promise(done => setTimeout(done, 5)); } await settle(); }

test('a feed change arrives, is acknowledged, and its result shows on the phone', async () => {
  const {cubby, parent, room, told} = await withHub();
  const id = parent.link.settings.send(FEED('https://one.test/catalog'), {to: room}); await settle();
  assert.equal(parent.link.settings.waiting(room), 0);
  assert.deepEqual(cubby.have.applied, [id]);
  assert.deepEqual(told().settingsDone, [id]);
  assert.equal(told().settings.feeds.players.p_first[0].url, 'https://one.test/catalog');
});

test('with more than half of all posts lost, every feed change still lands once, in order, and the phone ends up right', async () => {
  const {net, cubby, parent, room, told} = await withHub(); let n = 0;
  net.lose = () => ++n % 5 < 3;
  const ids = ['one', 'two', 'three'].map(name => parent.link.settings.send(FEED('https://' + name + '.test/catalog'), {to: room}));
  await live(net, [cubby.link, parent.link], 400);
  assert.deepEqual(cubby.have.applied, ids);
  assert.deepEqual(told().settingsDone, ids);
  assert.equal(told().settings.feeds.players.p_first[0].url, 'https://three.test/catalog');
  assert.equal(parent.link.settings.waiting(room), 0);
});

test('a lost acknowledgement is sent for again without applying the change twice', async () => {
  const {net, cubby, parent, room} = await withHub();
  net.lose = post => post.end === cubby.transport.end;
  parent.link.settings.send(FEED('https://one.test/catalog'), {to: room}); await settle();
  assert.equal(cubby.have.applied.length, 1); assert.equal(parent.link.settings.waiting(room), 1);
  net.lose = () => false; await live(net, [parent.link], 6);
  assert.equal(cubby.have.applied.length, 1); assert.equal(parent.link.settings.waiting(room), 0);
});

test('an unanswered message is sent again ever less often, not on every look', async () => {
  const {net, cubby, parent, room} = await withHub();
  net.lose = post => post.end === cubby.transport.end; net.posts.length = 0;
  parent.link.settings.send(FEED('https://one.test/catalog'), {to: room}); await live(net, [parent.link], 40);
  assert.ok(net.posts.filter(post => post.end === parent.transport.end).length <= 8, 'three or four sends and two or three asks');
});

test('a change made while the Cubby is away waits, and is delivered as soon as it returns', async () => {
  const {net, cubby, parent, room, told} = await withHub();
  cubby.transport.offline(); await live(net, [parent.link], 60);
  assert.equal(told().connected, false);
  parent.link.settings.send(FEED('https://one.test/catalog'), {to: room});
  net.posts.length = 0; await live(net, [parent.link], 60);
  assert.ok(net.posts.length <= 4, 'it only asks whether the Cubby is there');
  cubby.transport.online(); await settle();
  assert.equal(cubby.have.applied.length, 1); assert.equal(told().connected, true); assert.equal(told().settingsDone.length, 1);
});

test('a change the hub had not finished with when a game opened is done by the next hub, and one that never finishes is given up', async () => {
  const net = world(), storage = memoryStorage(), parent = device(net, 'parent'); await parent.link.start();
  const page = handler => { const link = Link.createLink({role: 'cubby', storage, transport: net.transport(), settings: () => ({}), clock: net.clock, setInterval: () => null}); if (handler) link.settings.onMessage(handler); return link; };
  let runs = 0; const stuck = () => { runs++; return new Promise(() => {}); };
  let cubby = page(stuck); await cubby.start();
  const room = await parent.link.acceptPairing(await cubby.beginPairing()); await settle();
  const id = parent.link.settings.send({anything: 1}, {to: room}); await settle();
  assert.equal(runs, 1); assert.deepEqual(parent.link.pairings()[0].settingsDone, []);
  for (let i = 0; i < 4; i++) { await cubby.stop(); cubby = page(stuck); await cubby.start(); await settle(); }
  assert.equal(runs, 3); assert.deepEqual(parent.link.pairings()[0].settingsDone, [id], 'the phone is not left waiting for ever');
});

test('presence: quiet is away, the five-minute hang-up is not, and a Cubby with no phone about says nothing', async () => {
  const {net, cubby, parent, told} = await withHub(); let flickers = 0;
  parent.link.onChange(() => { if (!told().connected) flickers++; });
  await live(net, [cubby.link, parent.link], 120); assert.equal(told().connected, true);
  parent.transport.offline(); await settle(); assert.equal(told().connected, true); parent.transport.online(); await settle();
  cubby.transport.offline(); cubby.transport.online(); await live(net, [cubby.link, parent.link], 20);
  assert.equal(flickers, 0);
  parent.transport.offline(); await live(net, [cubby.link], 60);
  assert.equal(cubby.link.pairings()[0].connected, false);
  net.posts.length = 0; await live(net, [cubby.link], 600); assert.equal(net.posts.length, 0);
});

test('a phone back from a pocket finds out at once, without first showing the Cubby as away', async () => {
  const {net, cubby, parent, told} = await withHub(); let away = 0;
  parent.link.onChange(() => { if (!told().connected) away++; });
  net.pass(30000); net.posts.length = 0; await parent.link.wake(); await settle();
  assert.equal(told().connected, true); assert.ok(net.posts.length >= 2); assert.equal(away, 0);
  cubby.transport.offline(); await parent.link.wake(); await settle(); assert.equal(told().connected, true);
  await live(net, [parent.link], 12); assert.equal(told().connected, false, 'and says so soon when it is not');
});

test('a device ignores its own words coming back, whoever sends them', async () => {
  const {net, cubby, parent, room} = await withHub(), kept = [];
  net.lose = post => { kept.push(post); return false; };
  parent.link.channel('some-game').send({n: 1}, {to: room}); await settle();
  for (const post of kept) if (post.end === parent.transport.end) await parent.transport.end.listener({type: 'message', room, data: post.data});
  assert.equal(parent.storage.getItem('cubby:parent-link:inbox:v1:some-game'), null);
  assert.equal(JSON.parse(cubby.storage.getItem('cubby:link:inbox:v1:some-game')).length, 1);
});

test('nothing readable crosses the relay, and what was not sealed with the pairing secret is ignored', async () => {
  const net = world(), cubby = device(net, 'cubby'), parent = device(net, 'parent'); await cubby.link.start(); await parent.link.start();
  const code = await cubby.link.beginPairing(), room = await parent.link.acceptPairing(code); await settle();
  parent.link.channel('some-game').send({word: 'tiger'}, {to: room}); await settle();
  assert.ok(!room.includes(code) && /^[0-9a-f]{32}$/.test(room));
  assert.ok(net.posts.length > 3 && net.posts.every(post => /^[A-Za-z0-9_-]+$/.test(post.data) && !post.data.includes(code)));
  const got = []; cubby.link.channel('some-game').onMessage(message => got.push(message.body)); await settle();
  await cubby.transport.end.listener({type: 'message', room, data: JSON.stringify({t: 'msg', by: 'parent', id: 'forged', game: 'some-game', body: 'forged'})});
  await cubby.transport.end.listener({type: 'message', room, data: net.posts[0].data.slice(0, -4) + 'AAAA'}); await settle();
  assert.deepEqual(got, [{word: 'tiger'}]);
});

test('told to slow down, a device rests for at least that long and then carries on', async () => {
  const {net, cubby, parent, room} = await withHub(); let refusals = 0;
  net.refuse = post => post.end === parent.transport.end ? (refusals++, {status: 429, retry: 30}) : null;
  parent.link.settings.send(FEED('https://one.test/catalog'), {to: room}); await settle(); assert.equal(refusals, 1);
  await live(net, [parent.link], 28); assert.equal(refusals, 1, 'nothing at all is sent meanwhile');
  net.refuse = () => null; await live(net, [cubby.link, parent.link], 40);
  assert.equal(cubby.have.applied.length, 1);
  // The relay says "1 second" even when it is full until tomorrow, and a browser cannot read even that.
  net.refuse = () => { refusals++; return {status: 429, retry: 1}; }; refusals = 0;
  await live(net, [parent.link], 300); assert.ok(refusals <= 9, refusals + ' tries in five minutes');
});

test('a message that cannot fit is refused in bytes, not characters, and one already waiting holds nothing up', async () => {
  const {net, cubby, parent, room} = await withHub(), line = parent.link.channel('some-game');
  assert.throws(() => line.send({photo: 'x'.repeat(12000)}, {to: room}), /Too big/);
  assert.throws(() => line.send('🦊'.repeat(3000), {to: room}), /Too big/);
  assert.equal(line.waiting(room), 0);
  line.send('x'.repeat(Link.MAX_MESSAGE - 2), {to: room}); await settle(); assert.equal(line.waiting(room), 0, 'the largest allowed does go');
  // As an earlier version left it: a photo queued ahead of everything else.
  const key = 'cubby:parent-link:outbox:v1', old = {id: 'photo', to: room, game: 'some-game', player: null, body: {photo: 'x'.repeat(150000)}, at: 0};
  parent.storage.setItem(key, JSON.stringify([old]));
  line.send({after: 1}, {to: room}); parent.link.settings.send(FEED('https://one.test/catalog'), {to: room}); await settle();
  assert.equal(cubby.have.applied.length, 1);
  assert.deepEqual(JSON.parse(parent.storage.getItem(key)).map(item => item.id), ['photo'], 'it stays, and is counted as unsent');
});

function shelf(count) {
  const id = i => 'some-quite-long-game-name-' + i;
  return {t: 'hello', id: 'a'.repeat(16), name: 'Cubby', players: [{id: 'p_first', name: 'Lex', avatar: 'cat'}],
    games: Array.from({length: count}, (_, i) => id(i)),
    companions: Array.from({length: count}, (_, i) => ({id: id(i), companion: {url: 'https://publisher.example/games/' + id(i) + '/phone/', title: 'Controls for game ' + i, artwork: 'https://publisher.example/games/' + id(i) + '/releases/1.0.0/artwork.webp'}})),
    settings: {feeds: {max: 16, players: {p_first: [{url: 'https://play.cubbyarcade.com/catalog', name: 'Cubby', enabled: true, state: 'loaded', count}]}}, name: '',
      store: {player: 'p_first', games: Array.from({length: Math.min(40, count)}, (_, i) => ({id: id(i), title: 'Some Quite Long Game Name ' + i, state: i % 2 ? 'store' : 'installed', artwork: 'https://play.cubbyarcade.com/games/' + id(i) + '/releases/1.0.0/artwork.webp'}))}},
    done: ['d'.repeat(32)]};
}
test('what a Cubby says about itself always fits, and giving things up never looks like games taken away', () => {
  const size = value => Buffer.byteLength(JSON.stringify(value));
  const seven = shelf(7); assert.equal(Link.fitHello(seven), seven, 'an ordinary shelf goes whole');
  const some = Link.fitHello(shelf(24)), full = shelf(24);
  assert.ok(size(full) > Link.MAX_HELLO && size(some) <= Link.MAX_HELLO);
  assert.deepEqual(some.games, full.games); assert.deepEqual(some.companions.map(item => item.companion.url), full.companions.map(item => item.companion.url));
  assert.equal(some.settings.store.games.length, 24); assert.ok(some.settings.store.games.some(game => !game.artwork), 'only pictures went');
  const forty = Link.fitHello(shelf(40));
  assert.ok(size(forty) <= Link.MAX_HELLO); assert.equal(forty.games.length, 40); assert.equal(forty.companions.length, 40);
  assert.ok(forty.settings.store.games.length < 40 ? forty.settings.store.more : !forty.settings.store.more, 'a short Store says there is more');
  for (const count of [80, 300, 1000]) {
    const many = Link.fitHello(shelf(count)); assert.ok(size(many) <= Link.MAX_HELLO);
    assert.ok(many.games ? many.games.length === count && many.companions.length === count : !('companions' in many), 'the whole list or none');
    assert.ok(many.settings.feeds, 'feeds are kept to the last');
  }
  const crowded = shelf(7); crowded.settings.feeds.players.p_first = Array.from({length: 200}, () => ({url: 'https://x.test/' + 'y'.repeat(100), name: 'x', enabled: true}));
  const last = Link.fitHello(crowded); assert.ok(size(last) <= Link.MAX_HELLO); assert.equal(last.settings, undefined); assert.deepEqual(last.done, crowded.done);
});

test('a phone keeps the games it knew when a Cubby has too many to say', async () => {
  const net = world(), parent = device(net, 'parent'), all = shelf(300); let games = all.games.slice(0, 3);
  const cubby = Link.createLink({role: 'cubby', storage: memoryStorage(), transport: net.transport(), games: () => games.map(id => all.companions.find(item => item.id === id)), clock: net.clock, setInterval: () => null});
  await cubby.start(); await parent.link.start(); await parent.link.acceptPairing(await cubby.beginPairing()); await settle();
  assert.equal(parent.link.pairings()[0].companions.length, 3);
  games = all.games; await cubby.announce(); await settle();
  assert.equal(parent.link.pairings()[0].games.length, 3); assert.equal(parent.link.pairings()[0].companions.length, 3);
});

test('a change to players or name reaches the phone at once, or soon after if it was lost, and is not repeated', async () => {
  const net = world(), players = [{id: 'p_first', name: 'Lex', avatar: 'cat'}], transport = net.transport(), parent = device(net, 'parent');
  const cubby = Link.createLink({role: 'cubby', storage: memoryStorage(), transport, describe: () => ({name: 'Cubby', players}), clock: net.clock, setInterval: () => null});
  await cubby.start(); await parent.link.start(); await parent.link.acceptPairing(await cubby.beginPairing()); await settle();
  const names = () => parent.link.pairings()[0].players.map(player => player.name);
  players.push({id: 'p_dad', name: 'Dad', avatar: 'bear'}); await cubby.announce(); await settle(); assert.deepEqual(names(), ['Lex', 'Dad']);
  net.posts.length = 0; await cubby.announce(); await settle(); assert.equal(net.posts.length, 0, 'nothing is sent when nothing changed');
  net.lose = () => true; players.pop(); await cubby.announce(); await settle(); assert.deepEqual(names(), ['Lex', 'Dad']);
  net.lose = () => false; await live(net, [cubby], 6); assert.deepEqual(names(), ['Lex']);
});

test('two pages of one Cubby that describe it differently do not argue', async () => {
  const net = world(), storage = memoryStorage(), parent = device(net, 'parent'); await parent.link.start();
  const page = name => Link.createLink({role: 'cubby', storage, transport: net.transport(), describe: () => ({name}), clock: net.clock, setInterval: () => null});
  const one = page('One'), two = page('Two'); await one.start(); const code = await one.beginPairing(); await two.start(); await parent.link.acceptPairing(code); await settle();
  net.posts.length = 0; await live(net, [one, two, parent.link], 120); assert.ok(net.posts.length < 80, net.posts.length + ' posts in two minutes');
});

test('the handheld transport says where things stand, passes on a refusal, and never waits on its caller', async () => {
  const room = 'a'.repeat(32), storage = memoryStorage(), sent = [];
  const fetch = async (url, init) => {
    if (url === '/api/link/rooms') return {ok: true, json: async () => ({rooms: {[room]: {open: true, heard: 1200}}})};
    if (url.startsWith('/api/link/events')) return new Promise(() => {});
    sent.push(JSON.parse(init.body)); return {ok: false, json: async () => ({error: 'unavailable', status: 429, retry: 7})};
  };
  const make = () => Link.createHostTransport({fetch, storage, relay: 'https://relay.test', setTimeout: () => {}}), transport = make(), seen = [];
  transport.on(event => { seen.push(event); return new Promise(() => {}); });   // a listener that is still busy
  await transport.setRooms('c'.repeat(16), [room]); assert.deepEqual(seen, [{type: 'open', room, heard: 1200}]);
  await assert.rejects(transport.send(room, 'sealed'), error => error.status === 429 && error.retry === 7); assert.deepEqual(sent, [{room, data: 'sealed'}]);
  const link = Link.createLink({role: 'cubby', storage: memoryStorage(), transport: make(), setInterval: () => null}); await link.start();
  assert.match(await Promise.race([link.beginPairing(), new Promise(done => setTimeout(() => done('stalled'), 500))]), /^[A-Za-z0-9_-]{22}$/);
});

test('game versions are given up before any game in the Store is', () => {
  const {fitHello} = require('../runtime/core/link.js');
  const value = {games: ['a'], settings: {store: {games: [{id: 'a', title: 'A', state: 'store'}]}, versions: {games: {a: {installed: '1'.repeat(400)}}}}};
  const fitted = fitHello(value, 300);
  assert.equal(fitted.settings.versions, undefined); assert.equal(fitted.settings.store.games.length, 1); assert.ok(value.settings.versions);
});

const SERIAL = 'CB-012345ABCDEF';
async function buddyFamily(net = world()) {
  const buddy = device(net, 'cubby', {link: {serial: SERIAL}}), first = device(net, 'parent'), second = device(net, 'parent');
  for (const d of [buddy, first, second]) await d.link.start();
  return {net, buddy, first, second};
}

test('sticker: only the first confirmed phone wins, another needs the owner, and no key is printed or broadcast', async () => {
  const {net, buddy, first, second} = await buddyFamily();
  const setup = await buddy.link.beginPairing({keep:true});
  await first.link.requestBuddy(SERIAL); await settle();
  const mine = first.link.buddyRequest();
  assert.equal(mine.status, 'paired');
  const owner = () => first.link.pairings()[0];
  assert.equal(owner().owner, true); assert.equal(owner().serial, SERIAL); assert.equal(owner().connected, true);
  assert.equal(buddy.link.pairings().length, 1, 'unclaimed setup code retired');
  assert.equal(buddy.link.pairings()[0].owner, true);
  await second.link.requestBuddy(SERIAL); await settle();
  assert.equal(second.link.buddyRequest().status, 'waiting');
  assert.equal(second.link.pairings().length, 0);
  assert.equal(buddy.link.pairings().length, 1);
  const [request] = buddy.link.requests();
  assert.match(request.number, /^\d{4}$/);
  assert.equal(second.link.buddyRequest().number, request.number);
  assert.deepEqual(owner().requests, [request]);
  await first.link.decideRequest(request.id, true, mine.room); await settle();
  assert.equal(second.link.buddyRequest().status, 'paired');
  assert.equal(second.link.pairings()[0].owner, false);
  assert.equal(second.link.pairings()[0].phones?.length || 0, 0);
  assert.equal(owner().phones.length, 2);
  const codes = JSON.parse(buddy.storage.getItem('cubby:link:v1')).pairings.map(item => item.code);
  assert.notEqual(codes[0], codes[1]);
  for (const secret of [SERIAL, setup, ...codes, 'Phone', 'Lex']) assert.ok(!net.posts.some(p => p.data.includes(secret)));
  await first.link.requestBuddy(SERIAL); await settle();
  assert.equal(first.link.buddyRequest().room, mine.room);
  assert.equal(buddy.link.requests().length, 0);
  await first.link.revokePhone(owner().phones.find(x => !x.owner).id, mine.room); await settle();
  assert.equal(buddy.link.pairings().length, 1);
  assert.equal(owner().phones.length, 1);
  const stale = device(net,'parent'); await stale.link.start(); await stale.link.acceptPairing(setup); await settle();
  assert.equal(stale.link.pairings()[0].confirmed, false);
});

test('sticker: migrate old pairings once, ignore pending, keep legacy QR, enforce decisions on Buddy and allow local approval', async () => {
  const net = world(), {cubby: old, parent: first, room} = await pair(net);
  const second = device(net, 'parent'); await second.link.start(); const room2 = await second.link.acceptPairing(await old.link.beginPairing()); await settle();
  await old.link.beginPairing(); await old.link.stop();
  const before = JSON.parse(old.storage.getItem('cubby:link:v1'));
  delete before.owner;
  old.storage.setItem('cubby:link:v1', JSON.stringify(before));
  const {link} = device(net, 'cubby', {storage: old.storage, link:{serial:SERIAL}});
  await link.start(); await settle();
  assert.deepEqual(link.pairings().filter(p => p.owner).map(p => p.id), [room]);
  assert.equal(link.pairings().filter(p => p.confirmed).length, 2);
  const third = device(net, 'parent'); await third.link.start(); await third.link.requestBuddy(SERIAL); await settle();
  const [req] = link.requests();
  await assert.rejects(second.link.decideRequest(req.id, true, room2));
  await assert.rejects(second.link.revokePhone(room, room2));
  assert.equal(second.link.pairings()[0].requests?.length || 0, 0);
  await link.decideRequest(req.id, false); await settle();
  assert.equal(third.link.buddyRequest().status, 'denied'); assert.equal(third.link.pairings().length, 0);
  await third.link.requestBuddy(SERIAL); await settle(); await link.decideRequest(link.requests()[0].id, true); await settle();
  assert.equal(third.link.buddyRequest().status, 'paired');
  await link.removePairing(room); await settle();
  assert.equal(link.pairings().find(p => p.id === room2).owner, true);
  assert.equal(second.link.pairings()[0].owner, true);
  const fourth = device(net, 'parent'); await fourth.link.start();
  await fourth.link.acceptPairing(await link.beginPairing()); await settle();
  assert.equal(fourth.link.pairings()[0].confirmed, true); assert.equal(fourth.link.pairings()[0].owner, false);
});

test('sticker: simultaneous scans, cancellation, expiry, lost offers and a handoff with the same sticker', async () => {
  const {net,buddy,first,second} = await buddyFamily();
  await assert.rejects(first.link.requestBuddy('CB-XYZ'));
  net.lose = () => true; await first.link.requestBuddy(SERIAL); await settle();
  assert.equal(first.link.buddyRequest().status, 'searching');
  net.lose = () => false; net.pass(15000);
  await Promise.all([first.link.announce(), second.link.requestBuddy(SERIAL)]); await settle();
  const waiting = [first, second].find(d => d.link.buddyRequest()?.status === 'waiting');
  assert.ok(waiting); assert.equal(buddy.link.pairings().length,1);
  await waiting.link.cancelBuddy(); await settle(); assert.equal(waiting.link.buddyRequest(), null); assert.equal(buddy.link.requests().length,0);
  await waiting.link.requestBuddy(SERIAL); await settle(); const id = buddy.link.requests()[0].id;
  net.pass(11 * 60000); await buddy.link.announce(); await waiting.link.announce(); await settle();
  assert.equal(waiting.link.buddyRequest().status,'expired'); assert.equal(buddy.link.requests().length,0);
  await assert.rejects(buddy.link.decideRequest(id,true));
  await buddy.link.stop();
  const fresh = device(net, 'cubby', {link:{serial:SERIAL}}); await fresh.link.start();
  await waiting.link.requestBuddy(SERIAL); await settle();
  assert.equal(fresh.link.pairings()[0].owner,true);
});


test('sticker: losing a grant during Wi-Fi never creates an owner; the same request recovers on the next page', async () => {
  const {net,buddy,first} = await buddyFamily();
  let count = 0;
  net.lose = post => post.data.startsWith('R.') && ++count >= 2;
  await first.link.requestBuddy(SERIAL); await settle();
  assert.equal(buddy.link.pairings().some(p => p.owner || p.confirmed), false);
  assert.equal(first.link.pairings().length, 0);
  await buddy.link.stop();
  net.lose = () => false;
  const next = device(net,'cubby',{storage:buddy.storage,link:{serial:SERIAL}});
  await next.link.start(); net.pass(10000); await first.link.announce(); await settle();
  assert.equal(first.link.buddyRequest().status, 'paired');
  assert.equal(next.link.pairings().length, 1);
  assert.equal(next.link.pairings()[0].owner,true);
});

test('sticker: changing Buddy pages refreshes the comparison and invalidates old approvals', async () => {
  const {net,buddy,first,second} = await buddyFamily();
  await first.link.requestBuddy(SERIAL); await settle();
  await second.link.requestBuddy(SERIAL); await settle();
  const [old] = buddy.link.requests();
  await buddy.link.stop();
  const next = device(net,'cubby',{storage:buddy.storage,link:{serial:SERIAL}});
  let redraw = null; second.link.onChange(() => { redraw = second.link.buddyRequest()?.number; });
  await next.link.start(); net.pass(10000); await second.link.announce(); await settle();
  const [fresh] = next.link.requests();
  assert.notEqual(fresh.id,old.id);
  assert.equal(fresh.number,redraw);
  await assert.rejects(next.link.decideRequest(old.id,true));
  await next.link.decideRequest(fresh.id,true); await settle();
  assert.equal(second.link.buddyRequest().status,'paired');
});

test('sticker: no permanent entry on either end if the private connection never opens', async () => {
  const net = world();
  const buddy = device(net,'cubby',{link:{serial:SERIAL, now:net.clock}});
  const phone = device(net,'parent',{link:{now:net.clock}});
  await buddy.link.start(); await phone.link.start();
  net.lose = post => !/^[QR]\./.test(post.data);
  await phone.link.requestBuddy(SERIAL); await settle();
  assert.notEqual(phone.link.buddyRequest().status, 'paired');
  assert.equal(buddy.link.pairings().some(p => p.confirmed),false);
  net.pass(90000); await buddy.link.announce(); await phone.link.announce(); await settle();
  assert.equal(phone.link.buddyRequest().status,'expired');
  assert.equal(phone.link.pairings().length, 0); assert.equal(buddy.link.pairings().length, 0);
  net.lose = () => false;
  await phone.link.requestBuddy(SERIAL); await settle();
  assert.equal(phone.link.buddyRequest().status, 'paired'); assert.equal(phone.link.pairings()[0].owner,true);
});

test('sticker: scanning a second, legacy Add a phone code does not delete an existing owner line', async () => {
  const {buddy,first} = await buddyFamily();
  await first.link.requestBuddy(SERIAL); await settle();
  const room = first.link.buddyRequest().room; await first.link.cancelBuddy();
  await first.link.acceptPairing(await buddy.link.beginPairing()); await settle();
  assert.ok(first.link.pairings().some(p => p.id === room && p.owner));
  assert.equal(first.link.pairings().length,2);
});

test('sticker: if the last acknowledgement is lost, the owner retains its private key for recovery', async () => {
  const net = world();
  const buddy = device(net,'cubby',{link:{serial:SERIAL, now:net.clock}});
  const phone = device(net,'parent',{link:{now:net.clock}});
  await buddy.link.start(); await phone.link.start();
  net.lose = p => p.end === buddy.transport.end && !/^[QR]\./.test(p.data) && buddy.link.pairings().some(x => x.confirmed);
  await phone.link.requestBuddy(SERIAL); await settle();
  assert.equal(buddy.link.pairings()[0].owner,true);
  net.pass(70000); await buddy.link.announce(); await phone.link.announce(); await settle();
  assert.equal(phone.link.pairings().length,1);
  net.lose = () => false; net.pass(30000); await phone.link.wake(); await settle();
  assert.equal(phone.link.pairings()[0].owner,true);
  await phone.link.requestBuddy(SERIAL); await settle();
  assert.equal(phone.link.buddyRequest().status,'paired');
  assert.equal(buddy.link.pairings().length,1);
});

test('sticker: first Wi-Fi correcting the calendar does not age an in-flight grant', async () => {
  const net = world(); let date = 1234;
  const buddy = device(net,'cubby',{link:{serial:SERIAL, now:() => date}});
  const phone = device(net,'parent',{link:{now:net.clock}});
  await buddy.link.start(); await phone.link.start();
  net.lose = post => !/^[QR]\./.test(post.data);
  await phone.link.requestBuddy(SERIAL); await settle();
  date += 86400000; net.pass(2500); await buddy.link.announce();
  assert.equal(buddy.link.pairings().length,1);
  net.lose = () => false;
  net.pass(10000); await phone.link.wake(); await settle();
  assert.equal(buddy.link.pairings()[0].owner,true);
});

test('sticker: game pages and game channel peers do not receive approval controls or owner metadata', async () => {
  const {net, buddy, first} = await buddyFamily();
  await first.link.requestBuddy(SERIAL); await settle();
  const peer = first.link.channel('puzzle').peers()[0];
  for (const name of ['serial','owner','phones','requests']) assert.equal(name in peer,false);
  const game = await Link.install({document:{},location:{pathname:'/games/puzzle/index.html', search:'',protocol:'https:'},
    localStorage:buddy.storage,crypto:globalThis.crypto,CubbyLinkOptions:{serial:SERIAL,transport:net.transport()}}).ready;
  for (const name of ['requests','requestBuddy','decideRequest','revokePhone']) assert.equal(typeof game[name],'undefined');
  assert.equal(game.channel('puzzle').peers().length,1);
  await game.stop();
});
