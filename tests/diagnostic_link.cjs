// Real crypto; no network or sleeps. The transport never has a phone pairing or storage.
const test = require('node:test'), assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const Link = require('../runtime/core/link.js');
const open = require('../rocknix/adult/diagnostic-link.js');
const box = Link.createCrypto(webcrypto);
const get = {type:'get', id:'0123456789abcdef'};
const sample = {model:'rg353v', version:'0.77.0', events:[[100,'audio-stall','game',95]]};

async function session(t, snapshot = async () => sample) {
  let notify, key, start, room, now = 1, reads = 0, disposed = false, visible = true;
  const ready = new Promise(resolve => { start = resolve; }), posts = [], states = [];
  const transport = {
    on(fn) { notify = fn; },
    setRooms(me, [name]) { room = name; notify({type:'open'}); start(); },
    send(name, data) { assert.equal(name, room); posts.push(data); },
    dispose() { disposed = true; }
  };
  const close = open({
    api:{...Link, createBrowserTransport: ({relay}) => { assert.equal(relay, 'https://bouncebyte.dev'); return transport; }},
    crypto:webcrypto, clock:() => now, visible:() => visible,
    snapshot:() => { reads++; return snapshot(); },
    display(state, code) { states.push(state); if (code) key = btoa('cubby-diagnostics-v1:' + code); }
  });
  t.after(close);
  await ready;
  assert.equal(room, await box.room(key));
  return {posts, states, close, key, disposed:() => disposed, reads:() => reads,
    advance(ms) { now += ms; }, hide() { visible = false; },
    async send(obj, k = key) {
      await notify({type:'message', data:typeof obj === 'string' ? obj : await box.seal(k, obj)});
    }};
}

test('only one authenticated reader, one snapshot, no automatic post or unconfirmed success', async t => {
  const s = await session(t);
  assert.deepEqual(s.states, ['connecting', 'ready']);
  await s.send('bad'); await s.send(get, box.newCode()); await s.send({...get, id:42});
  await s.send({type:'ack', id:get.id});
  assert.equal(s.reads(), 0);
  assert.deepEqual(s.posts, []);
  await s.send(get);
  const report = await box.open(s.key, s.posts[0]);
  assert.deepEqual(report.snapshot, sample);
  assert.equal(report.type, 'report');
  assert.equal(report.id, get.id);
  assert.equal(s.states.at(-1), 'waiting');
  const ack = {type:'ack', id:get.id, receipt:report.receipt};
  await s.send({...ack, receipt:'wrong'});
  await s.send({...ack, id:box.newId()});
  await s.send(get); // too soon
  s.advance(3000);
  await s.send({...get, id:box.newId()});
  assert.equal(s.posts.length, 1);
  assert.equal(s.disposed(), false);
  await s.send(get);
  assert.equal(s.reads(), 1);
  assert.equal(s.posts.length, 2);
  assert.equal(s.posts[0], s.posts[1]);
  await s.send(ack);
  assert.equal(s.disposed(), true);
  assert.equal(s.states.at(-1), 'sent');
  assert.deepEqual(await box.open(s.key, s.posts[2]), {type:'done', id:get.id});
  s.advance(3000); await s.send(get);
  assert.equal(s.posts.length, 3);
});

test('leaving, expiry and a hidden screen stop even a snapshot in flight', async t => {
  for (const action of [s => s.close(), s => s.hide(), s => s.advance(300000)]) {
    let finish, started;
    const inFlight = new Promise(resolve => { started = resolve; });
    const s = await session(t, () => new Promise(resolve => { finish = resolve; started(); }));
    const pending = s.send(get);
    await inFlight;
    assert.equal(s.reads(), 1);
    action(s);
    finish(sample);
    await pending;
    await s.send(get);
    assert.deepEqual(s.posts, []);
    assert.equal(s.disposed(), true);
  }
});

test('new session rejects prior code and revocation cannot turn into an upload', async t => {
  const old = await session(t); old.close();
  const s = await session(t, async () => { throw Error('disabled'); });
  assert.notEqual(s.key, old.key);
  await s.send(get, old.key);
  assert.equal(s.reads(), 0);
  await s.send(get);
  assert.deepEqual(s.posts, []);
  assert.equal(s.disposed(), true);
  assert.equal(s.states.at(-1), 'failed');
});
