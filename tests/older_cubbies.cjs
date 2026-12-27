'use strict';
/* The phone page with Cubbies from before BounceByte (parents/older-cubbies.js). Goes when that file goes.
 * Nothing older is imitated: fixtures/cubby-0.74.0 holds that release's own link.js and rocknix/link.py, byte
 * for byte, talking through hosting/link_relay.py itself. Every clock here runs SPEED times too fast.
 * CUBBY_LINK_LIVE=1 also runs one short exchange through both real relays, with a random room and made-up data. */
const test = require('node:test'), assert = require('node:assert/strict'), {spawn} = require('node:child_process');
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm');
const Link = require('../runtime/core/link.js'), Older = require('../parents/older-cubbies.js'), Old = require('./fixtures/cubby-0.74.0/link.js'), {bouncebyte} = require('./bouncebyte.cjs');
const ROOT = path.join(__dirname, '..'), SPEED = 20, linux = {skip: process.platform === 'win32' && 'the handheld pipe is Linux only'};
const clock = () => performance.now() * SPEED, soon = (fn, ms) => setTimeout(fn, ms / SPEED), sleep = ms => new Promise(done => setTimeout(done, ms));
const until = async (check, what, ms = 10000) => { const end = Date.now() + ms; while (!check()) { if (Date.now() > end) throw Error('Timed out: ' + what); await sleep(5); } };
function memoryStorage() { const map = new Map(); return {getItem: k => map.has(k) ? map.get(k) : null, setItem: (k, v) => { map.set(k, String(v)); }, removeItem: k => { map.delete(k); }}; }

const PYTHON = `
import http.server, importlib.util, json, sys, threading, time
from urllib.parse import parse_qs, urlsplit
root, speed, kind = sys.argv[1], float(sys.argv[2]), sys.argv[3]
def load(name, path):
    spec = importlib.util.spec_from_file_location(name, root + path); module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module); return module
if kind == 'relay':
    relay = load('link_relay', '/hosting/link_relay.py')
    rooms = relay.Rooms(lambda: time.monotonic() * speed)
    held = rooms.changed.wait
    rooms.changed.wait = lambda seconds: held(seconds / speed)
    server = relay.make_server(port=0, rooms=rooms)
else:
    pipe = load('old_link', '/tests/fixtures/cubby-0.74.0/link.py').Link(wait=lambda seconds: time.sleep(seconds / speed))
    class Handler(http.server.BaseHTTPRequestHandler):   # the three routes of 0.74.0's server.py
        protocol_version = 'HTTP/1.1'
        def log_message(self, *args): pass
        def reply(self, value, status=200):
            body = json.dumps(value).encode(); self.send_response(status); self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            query = parse_qs(urlsplit(self.path).query, keep_blank_values=True); self.reply(pipe.read(query['boot'][0], int(query['after'][0]), 1))
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
            try: self.reply(pipe.request(self.path.removeprefix('/api/link/'), body))
            except (ValueError, TypeError, KeyError): self.reply({}, 400)
            except Exception: self.reply({}, 503)
    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler); server.daemon_threads = True
server.handle_error = lambda *args: None
print(server.server_address[1], flush=True)
threading.Thread(target=server.serve_forever, daemon=True).start()
sys.stdin.read()
`;
async function python(t, kind) {
  const child = spawn(process.env.PYTHON || 'python3', ['-c', PYTHON, ROOT, String(SPEED), kind], {stdio: ['pipe', 'pipe', 'inherit']}); t.after(() => child.kill());
  return {url: 'http://127.0.0.1:' + String(await new Promise((done, fail) => { child.stdout.once('data', done); child.once('exit', () => fail(Error('No server'))); })).trim(), kill: () => child.kill()};
}
// Both relays, and every device that used them, put away at the end.
async function world(t) {
  const main = await bouncebyte(), older = await python(t, 'relay'), devices = [], beat = setInterval(() => main.heartbeat(), 400);
  t.after(async () => { clearInterval(beat); for (const each of devices) await each.stop(); await main.close(); });
  const net = {main, older, down: {main: false, older: false}, seen: {polls: 0, posts: 0},
    // The phone's own way out, so either relay can be down for it and what it asks of the older one is counted.
    async fetch(url, init = {}) {
      const old = String(url).startsWith(older.url);
      if (old) net.seen[init.method === 'POST' ? 'posts' : 'polls']++;
      if (old ? net.down.older : net.down.main) { if (net.down.status) return new Response('', {status: net.down.status}); throw Error('Down'); }
      const reply = await fetch(url, init);
      if (!old || !net.deaf || init.method === 'POST') return reply;
      return Response.json({...await reply.json(), messages: []});   // `deaf`: whatever the older Cubby says is lost
    }};
  // What a Cubby keeps through an update or a rollback, and its hub: `got` is what the hub was given, in order.
  net.kept = () => ({storage: memoryStorage(), feeds: [], name: '', version: '0.74.0', got: [], games: []});
  const DIRECT = class { constructor() { throw Error('A direct connection was never needed'); } };   // has WebRTC, as desktop and web do
  net.cubby = async (kept, age, {pipe, hub = true} = {}) => {
    const api = age === 'old' ? Old : Link, relay = age === 'old' ? older.url : main.url;
    kept.version = age === 'old' ? '0.74.0' : '0.75.0';
    const transport = pipe ? api.createHostTransport({storage: kept.storage, relay, fetch: (url, init) => fetch(pipe.url + url, init), setTimeout: soon})
      : api.createBrowserTransport({relay, RTCPeerConnection: DIRECT, setTimeout: soon, clock});
    const link = api.createLink({role: 'cubby', storage: kept.storage, transport, clock, setTimeout: soon, announceMs: 40,
      describe: () => ({name: kept.name || 'Cubby', players: [{id: 'p_lex', name: 'Lex', avatar: 'cat'}]}),
      ...(hub ? {games: () => [{id: 'good-game', companion: {url: 'https://publisher.example/phone/'}}],
        settings: () => ({feeds: {max: 16, players: {p_lex: kept.feeds}}, name: kept.name, update: {installed: kept.version, available: age === 'old' ? '0.75.0' : null}})} : {})});
    if (hub) link.settings.onMessage(async ({body}) => { kept.got.push(body); if (body.feeds) kept.feeds = body.feeds; if (body.name) kept.name = body.name.value; });
    link.channel('good-game').onMessage(({body}) => { kept.games.push(body); });
    const stop = link.stop; let gone = false; link.stop = async () => { if (!gone) { gone = true; await stop(); } };
    devices.push(link); await link.start(); return link;
  };
  net.phone = async (storage = memoryStorage(), api = Link) => {
    const transport = api === Old ? Old.createBrowserTransport({relay: older.url, RTCPeerConnection: null, setTimeout: soon})
      : Older.createTransport({storage, api: () => Link, relay: main.url, older: older.url, fetch: net.fetch, setTimeout: soon, clock, now: () => Date.now() * SPEED});
    const link = api.createLink({role: 'parent', storage, transport, clock, setTimeout: soon, announceMs: 40, describe: () => ({name: 'Phone'})});
    const phone = {link, storage, transport, states: [], cubby: (n = 0) => link.pairings()[n], async stop() { if (!phone.gone) { phone.gone = true; await link.stop(); } }};
    link.onChange(() => { const on = !!phone.cubby()?.connected; if (phone.states.at(-1) !== on) phone.states.push(on); });
    devices.push(phone); await link.start(); return phone;
  };
  net.pair = async (cubby, phone, options) => { const room = await phone.link.acceptPairing(await cubby.beginPairing(options), options); await until(() => phone.link.pairings().find(p => p.id === room)?.connected && cubby.pairings().at(-1).confirmed, 'pairing'); return room; };
  return net;
}
const feed = n => [{url: 'https://feed' + n + '.example/catalog', name: 'Feed ' + n, enabled: true}];
const change = (phone, room, n) => phone.link.settings.send({feeds: feed(n)}, {to: room});
const kind = (phone, room) => JSON.parse(phone.storage.getItem(Older.KINDS_KEY) || '{}')[room];
const numbers = kept => kept.got.filter(body => body.feeds).map(body => Number(/\d+/.exec(body.feeds[0].name)[0]));
const settled = (phone, id) => until(() => phone.cubby().settingsDone.includes(id) && !phone.link.settings.waiting(), 'change ' + id + ' dealt with');

// Everything a phone does with an older Cubby, whichever kind of host it is.
async function everything(net, host) {
  const kept = net.kept(), old = await net.cubby(kept, 'old', host), phone = await net.phone(), room = await net.pair(old, phone);
  const told = phone.cubby();
  assert.deepEqual([told.name, told.confirmed, told.reached, told.players[0].name, told.games, told.companions[0].companion.url], ['Cubby', true, false, 'Lex', ['good-game'], 'https://publisher.example/phone/']);
  assert.deepEqual(told.settings.update, {installed: '0.74.0', available: '0.75.0'}, 'so the page offers its update button');
  await until(() => old.pairings()[0].name === 'Phone' && old.pairings()[0].connected, 'the Cubby knows the phone');
  const id = change(phone, room, 1); await settled(phone, id); assert.deepEqual(phone.cubby().settings.feeds.players.p_lex, feed(1));
  phone.link.settings.send({name: {value: 'Kitchen'}}, {to: room}); await until(() => phone.cubby().ownName === 'Kitchen', 'the name');
  phone.link.settings.send({install: {id: 'trail-mix'}}, {to: room}); await settled(phone, phone.link.settings.send({update: {}}, {to: room}));
  assert.deepEqual(kept.got.map(body => Object.keys(body)[0]), ['feeds', 'name', 'install', 'update'], 'each once, in order');
  // A game and its page, both ways, and as large as it always could be.
  const page = phone.link.channel('good-game'), heard = []; page.onMessage(({body}) => heard.push(body));
  page.send({picture: 'x'.repeat(170000)}, {to: room}); page.send('small', {to: room}); await until(() => kept.games.length === 2, 'game messages');
  assert.equal(kept.games[0].picture.length, 170000); assert.equal(kept.games[1], 'small');
  old.channel('good-game').send({won: 'y'.repeat(100000)}); old.channel('good-game').send('again');
  await until(() => heard.length === 2 && !old.channel('good-game').waiting(), 'game messages back'); assert.equal(heard[0].won.length, 100000); assert.equal(heard[1], 'again');
  assert.equal(await page.key(room, 'coin'), await old.channel('good-game').key(room, 'coin'));
  await until(() => !page.waiting(), 'nothing left'); assert.equal(kind(phone, room), 'old');
  return {kept, old, phone, room};
}
test('an older desktop or web Cubby pairs, takes every kind of change and talks to a game page', async t => {
  const net = await world(t), {phone} = await everything(net); await sleep(60000 / SPEED);
  assert.deepEqual(phone.states, [false, true].slice(-phone.states.length), 'steady for a minute'); assert.equal(phone.cubby().connected, true);
  assert.ok(net.main.posts.length < 8, 'and BounceByte is left alone meanwhile: ' + net.main.posts.length);
});
test('so does an older handheld, through its own link.py, and its page may change underneath', linux, async t => {
  const net = await world(t), pipe = await python(t, 'pipe'), {kept, old, phone, room} = await everything(net, {pipe});
  await old.stop(); const game = await net.cubby(kept, 'old', {pipe, hub: false}), before = kept.got.length;
  const id = change(phone, room, 2); await until(() => !phone.link.settings.waiting(), 'stored under a game'); assert.equal(kept.got.length, before);
  await game.stop(); await net.cubby(kept, 'old', {pipe}); await settled(phone, id); assert.deepEqual(phone.states.slice(-1), [true]);
});
test('first-time setup: the phone waits for an older Cubby that is not online yet', async t => {
  const net = await world(t), kept = net.kept(), phone = await net.phone();
  const before = await net.cubby(kept, 'old'), code = await before.beginPairing({keep: true}); await before.stop();
  const room = await phone.link.acceptPairing(code, {keep: true}); await sleep(200);
  assert.deepEqual([phone.cubby().confirmed, phone.cubby().setup], [false, true]);
  await net.cubby(kept, 'old'); await until(() => phone.cubby().confirmed && phone.cubby().connected, 'online'); assert.equal(phone.cubby().id, room);
});
test('what the older phone page stored loads as it is, held changes included, for an older and for an updated Cubby', async t => {
  for (const age of ['old', 'new']) {
    const net = await world(t), kept = net.kept(), first = await net.cubby(kept, 'old'), before = await net.phone(memoryStorage(), Old), room = await net.pair(first, before);
    await until(() => before.cubby().settings, 'told'); await first.stop();
    const id = change(before, room, 1); before.link.renamePairing(room, 'Mine'); await sleep(50); await before.stop();
    const phone = await net.phone(before.storage); assert.deepEqual([phone.cubby().id, phone.cubby().name, phone.cubby().confirmed, phone.link.settings.waiting()], [room, 'Mine', true, 1]);
    await net.cubby(kept, age); await settled(phone, id); assert.deepEqual(numbers(kept), [1]); assert.equal(kind(phone, room), age);
    await phone.stop();
  }
});

test('an update with the page open: never away, changes from before and after it arrive once and in order, and the older relay is let go', async t => {
  const net = await world(t), kept = net.kept(), old = await net.cubby(kept, 'old'), phone = await net.phone(), room = await net.pair(old, phone);
  await settled(phone, change(phone, room, 1)); await old.stop();
  change(phone, room, 2); await sleep(100); change(phone, room, 3);   // the first is on the older relay, where nobody will read it
  await net.cubby(kept, 'new'); await settled(phone, change(phone, room, 4));
  assert.deepEqual(numbers(kept), [1, 2, 3, 4]); assert.deepEqual(phone.states.slice(phone.states.indexOf(true)), [true], 'no flapping');
  assert.deepEqual([kind(phone, room), phone.cubby().reached, phone.cubby().settings.update.installed], ['new', true, '0.75.0']);
  await sleep(50); const {polls, posts} = net.seen; await sleep(2 * 60000 / SPEED);
  assert.deepEqual([net.seen.polls - polls <= 1, net.seen.posts - posts], [true, 0], 'two quiet minutes ask the older relay nothing');
  assert.equal(phone.cubby().connected, true); assert.equal(phone.cubby().settings.update.installed, '0.75.0', 'nothing stale came back');
});
test('an update and a rollback with the page closed, and a rollback with it open', async t => {
  const net = await world(t), kept = net.kept(), old = await net.cubby(kept, 'old'); let phone = await net.phone(); const room = await net.pair(old, phone);
  await old.stop(); change(phone, room, 1); await sleep(50); await phone.stop();
  let cubby = await net.cubby(kept, 'new'); phone = await net.phone(phone.storage); await until(() => numbers(kept).length === 1, 'after the update'); assert.equal(kind(phone, room), 'new');
  await until(() => !phone.link.settings.waiting(), 'heard'); await phone.stop(); await cubby.stop();
  cubby = await net.cubby(kept, 'old'); phone = await net.phone(phone.storage); await settled(phone, change(phone, room, 2)); assert.equal(kind(phone, room), 'old');
  await cubby.stop(); cubby = await net.cubby(kept, 'new'); await settled(phone, change(phone, room, 3)); assert.equal(kind(phone, room), 'new');
  await cubby.stop(); phone.states.length = 0; change(phone, room, 4);
  cubby = await net.cubby(kept, 'old'); await settled(phone, change(phone, room, 5));
  assert.deepEqual(numbers(kept), [1, 2, 3, 4, 5]); assert.equal(kind(phone, room), 'old'); assert.ok(!phone.states.includes(false), 'a quick rollback is not even seen as away');
});
test('a change the older Cubby stored, whose answer was lost, is not applied again by the updated one', async t => {
  const net = await world(t), kept = net.kept(), old = await net.cubby(kept, 'old'), phone = await net.phone(), room = await net.pair(old, phone);
  await until(() => phone.cubby().settings, 'told'); net.deaf = true; change(phone, room, 1);
  await until(() => numbers(kept).length === 1, 'stored'); await sleep(100); await old.stop(); assert.equal(phone.link.settings.waiting(), 1, 'the phone still holds it');
  await net.cubby(kept, 'new'); await settled(phone, change(phone, room, 2)); assert.deepEqual(numbers(kept), [1, 2]);
});
test('with an older copy still running beside the new one, the phone stays with the new one', async t => {
  const net = await world(t), kept = net.kept(), old = await net.cubby(kept, 'old'), phone = await net.phone(), room = await net.pair(old, phone);
  await net.cubby(kept, 'new'); await until(() => kind(phone, room) === 'new', 'new'); const from = phone.states.length;
  await sleep(100000 / SPEED); assert.equal(kind(phone, room), 'new'); assert.equal(phone.states.length, from); assert.equal(phone.cubby().settings.update.installed, '0.75.0');
});

test('either relay down leaves the other kind of Cubby working', async t => {
  for (const [down, status] of [['main', 0], ['main', 503], ['older', 0]]) {
    const net = await world(t), a = net.kept(), b = net.kept(), old = await net.cubby(a, 'old'), fresh = await net.cubby(b, 'new');
    let phone = await net.phone(); const rooms = {old: await net.pair(old, phone), new: await net.pair(fresh, phone)}; await phone.stop();
    net.down[down] = true; net.down.status = status; phone = await net.phone(phone.storage);
    const [works, not, kept, lost] = down === 'main' ? ['old', 'new', a, b] : ['new', 'old', b, a];
    change(phone, rooms[works], 1); change(phone, rooms[not], 1); await until(() => numbers(kept).length === 1, works + ' with ' + down + ' down ' + status, 6000);
    assert.deepEqual(numbers(lost), []); assert.equal(phone.link.pairings().find(p => p.id === rooms[not]).connected, false);
    net.down[down] = false; await until(() => numbers(lost).length === 1, 'the other once it is back', 15000);
    await phone.stop();
  }
});
test('a new Cubby that is off is looked for on the older relay ever less often', async t => {
  const net = await world(t), kept = net.kept(), cubby = await net.cubby(kept, 'new'); let phone = await net.phone(); await net.pair(cubby, phone); await phone.stop(); await cubby.stop();
  phone = await net.phone(phone.storage); net.seen.polls = net.seen.posts = 0; await sleep(5 * 60000 / SPEED);
  assert.ok(net.seen.polls >= 3 && net.seen.polls <= 5, 'polls in five minutes: ' + net.seen.polls); assert.equal(net.seen.posts, 0);
});
test('something too large for the new line, once passed by a newer change, never follows it, even after a rollback', async t => {
  const net = await world(t), kept = net.kept(), old = await net.cubby(kept, 'old'), phone = await net.phone(), room = await net.pair(old, phone), page = phone.link.channel('good-game');
  await old.stop(); page.send({n: 1, big: 'x'.repeat(50000)}, {to: room});
  const fresh = await net.cubby(kept, 'new'); await until(() => kind(phone, room) === 'new', 'new');
  assert.throws(() => page.send({big: 'x'.repeat(50000)}, {to: room}), /Too big to send/);
  page.send({n: 2}, {to: room}); await until(() => kept.games.length === 1, 'the newer one'); await fresh.stop();
  await sleep(61000 / SPEED);   // the older relay itself keeps a post for a minute, and would hand it over
  await net.cubby(kept, 'old'); page.send({n: 3}, {to: room}); await until(() => kept.games.length === 2, 'after the rollback'); await sleep(300);
  assert.deepEqual(kept.games.map(body => body.n), [2, 3]); assert.equal(page.waiting(), 1, 'and it still counts as waiting');
});
test('thirty changes through updates, rollbacks, lost posts and phone page reloads: every one once, in order', async t => {
  const net = await world(t), kept = net.kept(); let cubby = await net.cubby(kept, 'old'), phone = await net.phone(); const room = await net.pair(cubby, phone);
  let n = 0, posts = 0; net.main.lose = () => ++posts % 4 === 0;
  for (let round = 0; round < 6; round++) {
    for (let i = 0; i < 5; i++) { change(phone, room, ++n); await sleep(i * 15); }
    if (round % 3 === 2) { await phone.stop(); phone = await net.phone(phone.storage); }
    await cubby.stop(); cubby = await net.cubby(kept, round % 2 ? 'old' : 'new'); await sleep(round * 120);
  }
  await until(() => numbers(kept).length >= n && !phone.link.settings.waiting(), 'all of them', 40000);
  assert.deepEqual(numbers(kept), Array.from({length: n}, (_, i) => i + 1));
});

test('the page itself puts this in front of link.js, and an address saved for the older relay is not taken for BounceByte', async t => {
  const html = fs.readFileSync(ROOT + '/parents/index.html', 'utf8'), at = name => html.indexOf(name + '"></script>');
  assert.ok(at('pairing.js') < at('older-cubbies.js') && at('older-cubbies.js') < at('core/link.js'));
  const storage = memoryStorage(), asked = []; storage.setItem('cubby:parent-link:relay', Older.OLDER_RELAY);
  const window = {document: {addEventListener() {}}, location: new URL('https://play.example/parents/'), localStorage: storage, crypto: globalThis.crypto, performance, CubbyLinkOptions: {role: 'parent', name: 'Phone'},
    fetch: async url => { asked.push(String(url)); throw Error('Offline'); }};
  const context = vm.createContext({window, globalThis: window, crypto: globalThis.crypto, performance, setTimeout: (fn, ms) => { const timer = setTimeout(fn, ms); timer.unref(); return timer; }, clearTimeout, setInterval, clearInterval, TextEncoder, TextDecoder, AbortController, URL, URLSearchParams, atob, btoa, Uint8Array});
  for (const file of ['parents/older-cubbies.js', 'runtime/core/link.js']) vm.runInContext('(function(){' + fs.readFileSync(ROOT + '/' + file, 'utf8') + '}).call(window)', context);
  const link = await window.CubbyLink.ready; assert.ok(link); t.after(() => link.stop());
  const room = await link.acceptPairing('a'.repeat(21) + 'A'); await until(() => asked.length >= 2, 'both asked');
  assert.ok(asked.includes('https://bouncebyte.dev/' + room)); assert.ok(asked.some(url => url.startsWith(Older.OLDER_RELAY + '/v1/rooms/' + room + '/messages?')));
});

test('live: one change to an older Cubby, then to the same one updated', {skip: process.env.CUBBY_LINK_LIVE !== '1' && 'set CUBBY_LINK_LIVE=1'}, async t => {
  const kept = {storage: memoryStorage(), got: []}, storage = memoryStorage(), devices = []; t.after(async () => { for (const each of devices) await each.stop(); });
  const cubby = async api => { const link = api.createLink({role: 'cubby', storage: kept.storage, transport: api.createBrowserTransport({relay: api.DEFAULT_RELAY, RTCPeerConnection: class {}}), describe: () => ({name: 'Test Cubby'}), settings: () => ({feeds: {}})});
    link.settings.onMessage(({body}) => { kept.got.push(body.n); }); devices.push(link); await link.start(); return link; };
  const phone = Link.createLink({role: 'parent', storage, transport: Older.createTransport({storage, api: () => Link}), describe: () => ({name: 'Test phone'})}); devices.push(phone);
  const old = await cubby(Old); await phone.start(); const room = await phone.acceptPairing(await old.beginPairing()), told = () => phone.pairings()[0], done = id => until(() => told().settingsDone.includes(id), 'done', 45000);
  await until(() => told().connected, 'paired on the older relay', 45000); assert.equal(told().reached, false); await done(phone.settings.send({n: 1}, {to: room}));
  await old.stop(); await cubby(Link); await done(phone.settings.send({n: 2}, {to: room})); assert.equal(told().reached, true); assert.deepEqual(kept.got, [1, 2]);
});
