'use strict';
// Cubby Link over a real connection: the browser transport's own manners, then the phone's code and the
// handheld's server and page code together. CUBBY_LINK_LIVE=1 runs the last one through bouncebyte.dev.
const test = require('node:test'), assert = require('node:assert/strict'), {spawn} = require('node:child_process'), path = require('node:path');
const Link = require('../runtime/core/link.js'), {bouncebyte} = require('./bouncebyte.cjs');
const ROOT = path.join(__dirname, '..'), ROOM = 'a'.repeat(32), ME = '1'.repeat(16), PEER = '2'.repeat(16);
function memoryStorage() { const map = new Map(); return {getItem: k => map.has(k) ? map.get(k) : null, setItem: (k, v) => { map.set(k, String(v)); }, removeItem: k => { map.delete(k); }}; }
const until = async (check, what, ms = 8000) => { const end = Date.now() + ms; while (!check()) { if (Date.now() > end) throw Error('Timed out: ' + what); await new Promise(done => setTimeout(done, 10)); } };
const post = (relay, body) => fetch(relay.url + '/' + ROOM, {method: 'POST', body});
// Long waits are recorded and cut short; `late` stands for time having passed.
function listener(relay, extra = {}) {
  const waits = [], events = [];
  const transport = Link.createBrowserTransport({relay: relay.url, random: () => 0, setTimeout: (fn, ms) => { if (ms !== 35000 && ms !== 10000) waits.push(ms); return setTimeout(fn, ms === 35000 || ms === 10000 ? ms : Math.min(ms, 5)); }, ...extra});
  transport.on(event => { events.push(event); });
  return {transport, waits, events, of: type => events.filter(event => event.type === type)};
}

test('the browser transport hears others and not itself, and stops when told', async t => {
  const relay = await bouncebyte(); t.after(() => relay.close());
  const end = listener(relay); await end.transport.setRooms(ME, [ROOM]); await until(() => end.of('open').length, 'open');
  await end.transport.send(ROOM, 'mine'); await post(relay, PEER + '.theirs'); await post(relay, 'nonsense'); relay.heartbeat();
  await until(() => end.of('message').length, 'message');
  assert.deepEqual(end.of('message'), [{type: 'message', room: ROOM, data: 'theirs'}]);
  assert.equal(relay.posts[0].body, ME + '.mine');
  await end.transport.setRooms(ME, []); await until(() => !relay.listeners(ROOM), 'leaving'); assert.equal(end.of('close').length, 0);
  await end.transport.dispose();
});

test('it returns at once from the five-minute hang-up, and slower each time when connections do not last', async t => {
  const relay = await bouncebyte(); t.after(() => relay.close()); let time = 0;
  const end = listener(relay, {clock: () => time}); await end.transport.setRooms(ME, [ROOM]); await until(() => end.of('open').length === 1, 'open');
  time += 300000; relay.hangUp(); await until(() => end.of('open').length === 2, 'reopen');
  assert.deepEqual(end.waits, [200]);
  relay.hangUp(); await until(() => end.of('open').length === 3, 'reopen'); relay.hangUp(); await until(() => end.of('open').length === 4, 'reopen');
  assert.deepEqual(end.waits, [200, 2000, 4000]);
  await end.transport.dispose();
});

test('it waits out a 429 on listening, even if the page wakes, and reports one on sending', async t => {
  const relay = await bouncebyte(); t.after(() => relay.close());
  relay.refuse = () => ({status: 429, retry: 20});
  const end = listener(relay, {setTimeout: (fn, ms) => { if (ms === 20000) { held.push(fn); return null; } return setTimeout(fn, ms); }, clearTimeout: timer => clearTimeout(timer)}), held = [];
  await end.transport.setRooms(ME, [ROOM]); await until(() => held.length, 'the wait');
  end.transport.wake(); await new Promise(done => setTimeout(done, 50)); assert.equal(relay.gets, 1);
  await assert.rejects(end.transport.send(ROOM, 'x'), error => error.status === 429 && error.retry === 20);
  relay.refuse = null; held[0](); await until(() => end.of('open').length, 'open after the wait'); assert.equal(relay.gets, 2);
  await end.transport.dispose();
});

test('a line with no heartbeat is dropped and opened again; waking does it sooner', async t => {
  const relay = await bouncebyte(); t.after(() => relay.close()); let time = 0, stall = null;
  const end = listener(relay, {clock: () => time, setTimeout: (fn, ms) => { if (ms === 35000) { stall = fn; return null; } return setTimeout(fn, 1); }});
  await end.transport.setRooms(ME, [ROOM]); await until(() => end.of('open').length === 1, 'open');
  time += 100000; stall(); await until(() => end.of('open').length === 2, 'reopened');
  end.transport.wake(); await new Promise(done => setTimeout(done, 30)); assert.equal(relay.gets, 2, 'a live line is left alone');
  time += 100000; end.transport.wake(); await until(() => end.of('open').length === 3, 'reopened on waking');
  await end.transport.dispose();
});

const SERVER = `
import sys, tempfile, threading
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from rocknix.server import Handler, State, make_server
Handler.log_message = lambda *args: None
with tempfile.TemporaryDirectory() as data:
    httpd = make_server(State(Path(sys.argv[1]), Path(data)), port=0)
    httpd.handle_error = lambda *args: None   # a page leaving mid-poll is ordinary
    print(httpd.server_address[1], flush=True)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    sys.stdin.read()
`;
test('a phone changes game feeds on a handheld, across pages, hang-ups and its own echoes', {skip: process.platform === 'win32' && 'the handheld server is Linux only'}, async t => {
  const real = process.env.CUBBY_LINK_LIVE === '1', relay = real ? {url: 'https://bouncebyte.dev'} : await bouncebyte(); if (!real) t.after(() => relay.close());
  const python = spawn(process.env.PYTHON || 'python3', ['-c', SERVER, ROOT], {stdio: ['pipe', 'pipe', 'inherit']}); t.after(() => python.kill());
  const origin = 'http://127.0.0.1:' + String(await new Promise((done, fail) => { python.stdout.once('data', done); python.once('exit', () => fail(Error('No server'))); })).trim();
  const local = (url, init = {}) => fetch(origin + url, {...init, headers: {...init.headers, Origin: origin}});
  assert.deepEqual(await (await local('/api/link')).json(), {available: true});
  const storage = memoryStorage(), have = {feeds: [], ids: []}; let polls = [];
  const page = async asHub => {
    const link = Link.createLink({role: 'cubby', storage, describe: () => ({name: 'Test Cubby', players: [{id: 'p_test', name: 'Test', avatar: 'fox'}]}), announceMs: 200,
      transport: Link.createHostTransport({storage, relay: relay.url, fetch: local}), ...(asHub ? {settings: () => ({feeds: {max: 16, players: {p_test: have.feeds}}})} : {})});
    if (asHub) link.settings.onMessage(async message => { have.ids.push(message.id); have.feeds = message.body.feeds.config.feeds; });
    await link.start(); polls.push(link); return link;
  };
  const phone = Link.createLink({role: 'parent', storage: memoryStorage(), describe: () => ({name: 'Test phone'}), announceMs: 200, transport: Link.createBrowserTransport({relay: relay.url})});
  t.after(async () => { await phone.stop(); for (const each of polls) await each.stop(); });
  let cubby = await page(true); await phone.start();
  const room = await phone.acceptPairing(await cubby.beginPairing()), told = () => phone.pairings()[0];
  const change = async name => { const id = phone.settings.send({feeds: {player: 'p_test', config: {schema: 1, feeds: [{url: 'https://' + name + '.example/catalog', name, enabled: true}]}}}, {to: room}); return id; };
  const shown = (id, name) => until(() => told().settingsDone.includes(id) && told().settings.feeds.players.p_test[0].name === name && !phone.settings.waiting(room), name + ' shown', 15000);
  await until(() => told().confirmed && told().connected && cubby.pairings()[0].connected, 'pairing', 15000);
  await shown(await change('first'), 'first');
  // A game is the page showing: the change is taken in, and done when the hub is back.
  await cubby.stop(); cubby = await page(false); const second = await change('second');
  await until(() => !phone.settings.waiting(room), 'stored under a game', 15000); assert.equal(have.ids.length, 1); assert.ok(!told().settingsDone.includes(second));
  await cubby.stop(); cubby = await page(true); await shown(second, 'second');
  if (!real) {
    // The relay hangs up on both; a change made in the gap still lands. And it loses some.
    relay.hangUp(); await shown(await change('third'), 'third');
    let n = 0; relay.lose = () => ++n % 3 === 0; await shown(await change('fourth'), 'fourth'); relay.lose = () => false;
  }
  assert.equal(new Set(have.ids).size, have.ids.length, 'each applied once');
  assert.equal(told().connected, true);
});
