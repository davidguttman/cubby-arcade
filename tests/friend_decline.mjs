import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createFriends} from '../runtime/core/friends.js';

// Real presence streams, with an in-memory relay that can delay one message.
async function lobby(t, extraContact = false) {
  const listeners = new Set(), encoder = new TextEncoder();
  let hold, held, finalPosts = 0, failFinal = false;
  t.mock.timers.enable({apis: ['Date', 'setInterval'], now: 100000});
  t.mock.method(globalThis, 'fetch', async (url, {signal, method, body, keepalive}) => {
    if (method === 'POST') {
      if (keepalive) {
        finalPosts++;
        if (failFinal) throw Error('relay unavailable');
      }
      const event = encoder.encode('data: ' + body + '\n\n');
      const deliver = () => {
        for (const s of listeners) if (s.url === url) s.ctrl.enqueue(event);
      };
      if (hold && body.startsWith(hold)) { held = deliver; hold = null; }
      else deliver();
      return new Response(null, {status: 201});
    }
    return new Response(new ReadableStream({start(ctrl) {
      const s = {url, ctrl};
      listeners.add(s);
      signal.addEventListener('abort', () => { listeners.delete(s); ctrl.close(); }, {once: true});
      ctrl.enqueue(encoder.encode(':ok\n\n'));
    }}));
  });
  async function until(done, timeout = 12000) {
    const end = Date.now() + timeout;
    while (!done() && Date.now() < end) {
      t.mock.timers.tick(100);
      await new Promise(resolve => setTimeout(resolve, 1));
    }
    assert.ok(done(), 'timed out waiting for presence');
  }
  function player(host) {
    let rows = [];
    const game = createFriends('ice', {read: () => rows, write: val => { rows = val; }});
    const {id} = game.importPairing({host, slot: 0, secret: 'a'.repeat(64)});
    const other = host && extraContact && game.importPairing({host, slot: 1, secret: 'b'.repeat(64)});
    const changes = [], declines = [];
    const watch = game.watch({
      onChange: (...event) => changes.push(event),
      onDecline: (...event) => declines.push(event)
    });
    watch.focus(id);
    t.after(watch.close);
    return {id, other, changes, declines, ...watch};
  }
  const a = player(true), b = player(false);
  await until(() => a.changes.length && b.changes.length);
  return {a, b, until, holdReply(prefix = 'g.') { hold = prefix; }, held: () => held,
    finalPosts: () => finalPosts, active: () => listeners.size, failFinal() { failFinal = true; }};
}

test('decline clears locally and retries a lost reply without redisplaying the offer', async t => {
  const {a, b, until, holdReply, held} = await lobby(t);
  const ticket = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === ticket);
  assert.equal(b.decline(b.id, '0'.repeat(32)), false);
  holdReply();
  assert.equal(b.decline(b.id, ticket), true);
  assert.equal(b.decline(b.id, ticket), false);
  assert.deepEqual(b.changes.at(-1), [b.id, true, null]);
  await until(held);
  assert.deepEqual(a.declines, []);
  await until(() => a.declines.length);
  assert.equal(a.cancel(a.id, ticket), false);
  assert.deepEqual(b.changes.map(c => c[2]), [null, ticket, null]);
  held()();
  const next = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === next);
  assert.deepEqual(a.declines, [[a.id, ticket]]);
  assert.equal(b.decline(b.id, ticket), false);
  assert.equal(a.cancel(a.id, next), true);
});

test('cancel withdraws only the matching invitation, leaving both watchers online', async t => {
  const {a, b, until} = await lobby(t);
  const ticket = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === ticket);
  assert.equal(a.cancel(a.id, '0'.repeat(32)), false);
  assert.equal(b.cancel(b.id, ticket), false);
  assert.equal(a.cancel(a.id, ticket), true);
  assert.equal(a.cancel(a.id, ticket), false);
  await until(() => b.changes.at(-1)[2] === null, 2000);
  assert.deepEqual(b.changes.at(-1), [b.id, true, null]);
  assert.equal(b.decline(b.id, ticket), false);
  const reverse = b.offer(b.id);
  await until(() => a.changes.at(-1)[2] === reverse);
  assert.deepEqual(a.declines, []);
  assert.deepEqual(b.declines, []);
});

test('a delayed decline cannot clear a newer outgoing offer', async t => {
  const {a, b, until, holdReply, held} = await lobby(t);
  const ticket = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === ticket);
  holdReply();
  assert.equal(b.decline(b.id, ticket), true);
  await until(held);
  assert.equal(a.cancel(a.id, ticket), true);
  const next = a.offer(a.id);
  held()();
  await until(() => b.changes.at(-1)[2] === next);
  assert.deepEqual(a.declines, []);
  assert.equal(a.cancel(a.id, next), true);
  b.close();
  assert.equal(b.decline(b.id, next), false);
});

test('inviting someone else immediately does not strand the old invitation', async t => {
  const {a, b, until} = await lobby(t, true);
  const ticket = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === ticket);
  assert.equal(a.cancel(a.id, ticket), true);
  const next = a.offer(a.other.id);
  await until(() => b.changes.at(-1)[2] === null, 4000);
  assert.deepEqual(b.changes.at(-1), [b.id, true, null]);
  assert.equal(a.cancel(a.id, next), false);
  assert.equal(a.cancel(a.other.id, next), true);
});

test('decline then immediate close flushes the reply once without keeping a watcher alive', async t => {
  const {a, b, until, finalPosts, active} = await lobby(t);
  const ticket = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === ticket);
  assert.equal(b.decline(b.id, ticket), true);
  const closing = b.close();
  assert.equal(active(), 1);
  assert.equal(b.close(), closing);
  await closing;
  assert.equal(finalPosts(), 1);
  await until(() => a.declines.length && !a.changes.at(-1)[1], 1000);
  assert.deepEqual(a.declines, [[a.id, ticket]]);
  assert.deepEqual(a.changes.at(-1), [a.id, false, null]);
});

for (const cancel of [false, true]) {
  test((cancel ? 'cancel and close' : 'close with an offer') + ' outruns a delayed offer heartbeat', async t => {
    const {a, b, until, holdReply, held, finalPosts} = await lobby(t);
    const ticket = a.offer(a.id);
    await until(() => b.changes.at(-1)[2] === ticket);
    holdReply('h.');
    await until(held);
    if (cancel) assert.equal(a.cancel(a.id, ticket), true);
    await a.close();
    assert.equal(finalPosts(), 1);
    await until(() => !b.changes.at(-1)[1], 1000);
    held()();
    const end = Date.now() + 1000;
    await until(() => Date.now() >= end);
    assert.deepEqual(b.changes, [[b.id, true, null], [b.id, true, ticket], [b.id, false, null]]);
  });
}

test('idle close is silent and a final POST failure never leaks watchers or rejects close', async t => {
  const {a, b, until, finalPosts, active, failFinal} = await lobby(t);
  const ticket = a.offer(a.id);
  await until(() => b.changes.at(-1)[2] === ticket);
  await b.close(); // Accepting an offer also closes presence. Never invent a decline.
  assert.equal(finalPosts(), 0);
  failFinal();
  await a.close();
  assert.equal(finalPosts(), 1);
  assert.equal(active(), 0);
  assert.deepEqual(a.declines, []);
});
