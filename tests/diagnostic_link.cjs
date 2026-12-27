// Real crypto; no network or sleeps. The transport never has a phone pairing or storage.
const test = require('node:test'), assert = require('node:assert/strict');
const {webcrypto} = require('node:crypto');
const Link = require('../runtime/core/link.js');
const open = require('../rocknix/adult/diagnostic-link.js');
const box = Link.createCrypto(webcrypto);
const {subtle} = webcrypto;
const signing = {name:'ECDSA', namedCurve:'P-256'};
const exchange = {name:'ECDH', namedCurve:'P-256'};
const signer = () => subtle.generateKey(signing, true, ['sign', 'verify']);
const raw = async key => Buffer.from(await subtle.exportKey('raw', key.publicKey));

async function reader(code, authority) {
  const context = Buffer.from('cubby-diagnostics-v2:' + code);
  const keys = await subtle.generateKey(exchange, false, ['deriveBits']);
  const pub = await raw(keys);
  const signed = Buffer.concat([context, Buffer.from(':'), pub]);
  const signature = await subtle.sign({name:'ECDSA', hash:'SHA-256'}, authority.privateKey, signed);
  return {
    room:await box.room(context.toString('base64url')),
    hello:'R.' + pub.toString('base64url') + '.' + Buffer.from(signature).toString('base64url'),
    async finish(reply) {
      assert.match(reply, /^D\.[\w-]{87}$/);
      const device = Buffer.from(reply.slice(2), 'base64url');
      const peer = await subtle.importKey('raw', device, exchange, false, []);
      const bits = await subtle.deriveBits({name:'ECDH', public:peer}, keys.privateKey, 256);
      return Buffer.concat([signed, device, Buffer.from(bits)]).toString('base64url');
    }
  };
}
const get = {type:'get', id:'0123456789abcdef'};
const sample = {model:'rg353v', version:'0.77.0', events:[[100,'audio-stall','game',95]]};

async function session(t, snapshot = async () => sample) {
  const authority = await signer();
  let notify, code, start, room, now = 1, reads = 0, disposed = false, visible = true;
  const ready = new Promise(resolve => { start = resolve; }), posts = [], states = [];
  const transport = {
    on(fn) { notify = fn; },
    setRooms(me, [name]) { room = name; notify({type:'open'}); start(); },
    send(name, data) { assert.equal(name, room); posts.push(data); },
    dispose() { disposed = true; }
  };
  const close = open({
    api:{...Link, createBrowserTransport: ({relay}) => { assert.equal(relay, 'https://bouncebyte.dev'); return transport; }},
    supportKey:(await raw(authority)).toString('base64url'), crypto:webcrypto, clock:() => now, visible:() => visible,
    snapshot:() => { reads++; return snapshot(); },
    display(state, words) { states.push(state); if (words) code = words; }
  });
  t.after(close);
  await ready;
  assert.match(code, /^[a-z]{3,7} [a-z]{3,7} [a-z]{3,7}$/);
  assert.equal(new Set(code.split(' ')).size, 3);
  const peer = await reader(code, authority);
  assert.equal(room, peer.room);
  const send = data => notify({type:'message', data});
  for (const bad of [await reader(code, await signer()), await reader(code + 'x', authority)]) {
    await send(bad.hello);
  }
  await send('R.bad.key');
  await send(await box.seal(btoa('cubby-diagnostics-v2:' + code), get));
  assert.deepEqual(posts, []);
  await send(peer.hello);
  const offer = posts.shift();
  const key = await peer.finish(offer);
  assert.equal(reads, 0);
  now += 3000;
  await send((await reader(code, authority)).hello);
  assert.deepEqual(posts, []); // can't switch readers
  await send(peer.hello);
  assert.deepEqual(posts.splice(0), [offer]); // lost reply
  assert.equal(reads, 0);
  now += 3000;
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
