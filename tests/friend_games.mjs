import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createFriends} from '../runtime/core/friends.js';

// Current subscribers only, including the sender. Keep the real Web Crypto,
// wire protocol and timers; advance the clock without opening network sockets.
function relay(t) {
  const streams = new Set(), encoder = new TextEncoder();
  t.mock.timers.enable({apis: ['Date', 'setInterval'], now: 100000});
  t.mock.method(globalThis, 'fetch', async (url, {signal, method, body}) => {
    if (method === 'POST') {
      const event = encoder.encode('data: ' + body + '\n\n');
      for (const s of streams) if (s.url === url) s.ctrl.enqueue(event);
      return new Response(null, {status: 201});
    }
    return new Response(new ReadableStream({start(ctrl) {
      const entry = {url, ctrl};
      streams.add(entry);
      signal.addEventListener('abort', () => { streams.delete(entry); ctrl.close(); }, {once: true});
      ctrl.enqueue(encoder.encode(':ok\n\n'));
    }}));
  });
  return async (done, timeout = 12000) => {
    const end = Date.now() + timeout;
    while (!done() && Date.now() < end) {
      t.mock.timers.tick(100);
      await new Promise(resolve => setTimeout(resolve, 1));
    }
    assert.ok(done(), 'timed out waiting for the two games');
  };
}

// Each player owns one independent store; launching a game creates a fresh API.
function player() {
  let saved = '[]';
  return game => createFriends(game, {
    read: () => JSON.parse(saved), write: rows => { saved = JSON.stringify(rows); }
  });
}

function connect(t, game, options = {}) {
  const peer = {messages: []};
  const line = game.connect({...options,
    onCode(code) { peer.code = code; },
    onReady(friend) { peer.friend = friend; },
    onStatus(status) { peer.status = status; },
    onMessage(message) { peer.messages.push(message); }
  });
  t.after(() => line.close());
  return Object.assign(peer, line);
}

function watch(t, game) {
  const events = [];
  const line = game.watch({onChange: (...change) => events.push(change)});
  t.after(() => line.close());
  line.focus(game.list()[0].id);
  return {...line, events};
}

test('a six-digit invitation is valid only inside the issuing title', async t => {
  const until = relay(t), left = player(), right = player();
  const host = connect(t, left('ice'));
  await until(() => host.code);
  assert.match(host.code, /^\d{6}$/);
  const wrong = connect(t, right('snow'), {code: host.code});
  await until(() => wrong.status === 'failed', 35000);
  assert.equal(wrong.friend, undefined);
  assert.deepEqual(left('ice').list(), []);
  assert.deepEqual(right('snow').list(), []);
  const guest = connect(t, right('ice'), {code: host.code});
  await until(() => host.friend && guest.friend);
  assert.equal(host.friend.host, true);
  assert.equal(guest.friend.host, false);
});

test('pair once, change games, reverse the invitation and play without another code', async t => {
  const until = relay(t), left = player(), right = player();
  const host = connect(t, left('ice'));
  await until(() => host.code);
  const guest = connect(t, right('ice'), {code: host.code});
  await until(() => host.friend && guest.friend);
  await Promise.all([host.close(), guest.close()]);

  const a = left('snow'), b = right('snow');
  assert.deepEqual(a.list(), [host.friend]);
  assert.deepEqual(b.list(), [guest.friend]);
  assert.notEqual(host.friend.id, guest.friend.id, 'identifiers are local to each player');
  const oldTitle = watch(t, left('ice')), inviting = watch(t, b);
  const ticket = inviting.offer(guest.friend.id);
  const untilTime = Date.now() + 15000;
  await until(() => Date.now() >= untilTime, 16000);
  assert.deepEqual(oldTitle.events, [], 'no presence or invitation from a different title');
  assert.deepEqual(inviting.events, []);
  oldTitle.close();

  const joining = watch(t, a);
  await until(() => joining.events.some(e => e[2]) && inviting.events.length);
  assert.deepEqual(joining.events.at(-1), [host.friend.id, true, ticket]);
  assert.deepEqual(inviting.events.at(-1), [guest.friend.id, true, null]);
  joining.close();
  inviting.close();
  const blue = connect(t, b, {friend: guest.friend.id, ticket, asHost: true});
  const orange = connect(t, a, {friend: host.friend.id, ticket, asHost: false});
  await until(() => blue.friend && orange.friend);
  assert.equal(blue.code, undefined);
  assert.equal(orange.code, undefined);
  assert.deepEqual(blue.friend, guest.friend);
  assert.deepEqual(orange.friend, host.friend);
  assert.equal(blue.send({turn: 1}), true);
  await until(() => orange.messages.length);
  assert.equal(orange.send({turn: 2}), true);
  await until(() => blue.messages.length);
  assert.deepEqual(orange.messages, [{turn: 1}]);
  assert.deepEqual(blue.messages, [{turn: 2}]);
  await Promise.all([blue.close(), orange.close()]);

  b.forget(guest.friend.id);
  assert.deepEqual(right('ice').list(), []);
  assert.deepEqual(left('ice').list(), [host.friend]);
});
