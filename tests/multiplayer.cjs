const {test} = require('node:test');
const assert = require('node:assert/strict');
const {createGameHost} = require('../runtime/core/sdk.js');

const friend = {id:'local', slot:3, host:false};
function fixture(t, {bridge = true, rows = [friend], open} = {}) {
  const watchers = [], calls = [], events = {}, actions = [];
  const directory = {
    limit:16, list:() => rows.slice(),
    watch(handlers) {
      const watch = {...handlers, closed:0,
        focus:id => actions.push(['focus',id]),
        offer:id => { actions.push(['offer',id]); return 'out'; },
        cancel:(id,ticket) => actions.push(['cancel',id,ticket]),
        decline:(id,ticket) => { actions.push(['decline',id,ticket]); handlers.onChange(id,true,null); return true; },
        close() { this.closed++; }
      };
      watchers.push(watch);
      return watch;
    },
    connect(options) {
      const peer = {...options, closed:0, sent:[],
        send(msg) { this.sent.push(msg); return msg !== 'full'; },
        close() { this.closed++; }
      };
      calls.push(peer);
      peer.onStatus('waiting');
      return peer;
    },
    forget(id) { rows = rows.filter(f => f.id !== id); }
  };
  const target = {
    CubbyFriends:bridge ? {open:open || (async () => directory)} : undefined,
    addEventListener:(name, handler) => events[name] = handler, removeEventListener:name => delete events[name]
  };
  const host = createGameHost({target, gameId:'test', platform:{saves:()=>({})}, inputFactory:()=>({dispose(){}})});
  t.after(() => host.dispose());
  return {host, mp:host.multiplayer, watchers, calls, directory, events, actions};
}

test('no network on launch; older hosts still run solo', async t => {
  const {mp, watchers} = fixture(t, {bridge:false});
  assert.equal(mp.available, false);
  await assert.rejects(mp.open(), /unavailable/i);
  assert.equal(watchers.length, 0);
});

test('one lobby per host, no watcher after a cancelled open or disposed game', async t => {
  let resolve;
  const {host, mp, directory, watchers} = fixture(t, {open:() => new Promise(r => resolve = r)});
  const first = mp.open();
  mp.close();
  resolve(directory);
  await assert.rejects(first, /closed/i);
  assert.equal(watchers.length, 0);
  const next = mp.open(), again = mp.open();
  resolve(directory);
  assert.equal(await next, await again);
  assert.equal(watchers.length, 1);
  host.dispose();
  assert.equal(watchers[0].closed, 1);
  await assert.rejects(mp.open(), /disposed/i);
});

test('a failed open is retryable, and closing an old handle cannot close a new lobby', async t => {
  let tries = 0;
  const {mp, directory, watchers} = fixture(t, {open:async () => {
    if (!tries++) throw Error('storage');
    return directory;
  }});
  await assert.rejects(mp.open(), /storage/);
  const old = await mp.open();
  old.close();
  const fresh = await mp.open();
  old.close();
  assert.equal(fresh.status, 'idle');
  assert.equal(watchers.length, 2);
  assert.equal(watchers[1].closed, 0);
});

test('code stays a six-digit string, expires, and can be retried without stray callbacks', async t => {
  const {mp, calls, watchers} = fixture(t);
  const lobby = await mp.open(), log = [];
  for (const event of ['code','ended','connected','message']) lobby.on(event, value => log.push([event,value]));
  for (const wrong of [undefined,123456,' 12345','12345','1234567','12345z']) assert.equal(lobby.join(wrong),false);
  assert.equal(lobby.host(),true);
  assert.equal(lobby.host(),false);
  assert.equal(lobby.send('before ready'),false);
  assert.equal(watchers[0].closed,1);
  calls[0].onCode('000123',600010);
  calls[0].onStatus('expired');
  assert.equal(lobby.status,'idle');
  assert.equal(lobby.join('000123'),true);
  assert.equal(calls[1].code,'000123');
  calls[0].onReady(friend);
  calls[0].onMessage('late');
  calls[0].onStatus('failed');
  assert.deepEqual(log,[['code',{code:'000123', expiresAt:600010}],['ended','expired']]);
  assert.equal(lobby.cancel(),true);
  assert.equal(calls[1].closed,1);
  assert.equal(lobby.status,'idle');
});

test('roster, focus, decline, cancel, unsubscribe and forgetting a contact', async t => {
  const {mp, watchers, actions, calls} = fixture(t);
  const lobby = await mp.open(), lists = [], invites = [];
  const off = lobby.on('friends', list => lists.push(list));
  lobby.on('invite', card => invites.push(card));
  assert.deepEqual(lists[0],[{id:friend.id, slot:3, online:false, invited:false}]);
  assert.ok(Object.isFrozen(lists[0][0]));
  assert.equal(lobby.invite('missing'),false);
  assert.equal(lobby.accept(friend.id),false);
  lobby.focus(friend.id);
  const w = watchers[0];
  w.onChange(friend.id,true,'first');
  assert.equal(invites.length,1);
  assert.equal(lists.at(-1)[0].invited,true);
  assert.equal(lobby.decline(friend.id),true);
  assert.equal(lobby.accept(friend.id),false);
  assert.equal(lobby.invite(friend.id),true);
  assert.equal(lobby.forget(friend.id),false);
  assert.equal(lobby.cancel(),true);
  assert.deepEqual(actions,[['focus','local'],['decline','local','first'],['offer','local'],['cancel','local','out']]);
  assert.equal(calls[0].closed,1);
  assert.equal(w.closed,0);
  off();
  assert.equal(lobby.forget(friend.id),true);
  assert.equal(w.closed,1);
  w.onChange(friend.id,true,'old');
  assert.deepEqual(lobby.friends,[]);
  assert.equal(invites.length,1);
  assert.equal(lists.at(-1).length,1);
});

test('only accepted seats can send; transport handles retries without another match start', async t => {
  const {mp, calls, watchers, events} = fixture(t);
  const lobby = await mp.open(), log = [];
  lobby.on('connected', data => log.push(data));
  lobby.on('message', data => log.push(data));
  watchers[0].onChange(friend.id,true,'in');
  assert.equal(lobby.accept(friend.id),true);
  const peer = calls[0];
  assert.equal(peer.ticket,'in');
  assert.equal(peer.asHost,false);
  peer.onStatus('online');
  assert.equal(lobby.send(1),false);
  peer.onReady(friend);
  assert.equal(log[0].asHost,false);
  assert.equal(log[0].friend.id,friend.id);
  assert.equal(lobby.cancel(),false);
  assert.equal(lobby.send('move'),true);
  assert.equal(lobby.send('full'),false);
  peer.onStatus('offline');
  assert.equal(lobby.send('move'),false);
  peer.onStatus('online');
  peer.onMessage(2);
  assert.equal(log.length,2);
  assert.equal(log[1],2);
  events['handheld:quit']();
  assert.equal(peer.closed,1);
  assert.equal(lobby.status,'closed');
  assert.equal(lobby.send('stale'),false);
  peer.onMessage('late');
  assert.equal(log.length,2);
});

test('no silent eviction at 16 and failed invites do not leave active offers', async t => {
  const {mp, directory, watchers, actions} = fixture(t, {rows:Array.from({length:16},(_,slot)=>({id:String(slot),slot,host:true}))});
  const lobby = await mp.open(), errors = [];
  lobby.on('error', e => errors.push(e));
  assert.equal(lobby.limit,16);
  assert.equal(lobby.join('001234'),false);
  assert.equal(lobby.host(),false);
  watchers[0].onChange('3',true,null);
  directory.connect = () => {throw Error('Unknown friend');};
  assert.equal(lobby.invite('3'),false);
  assert.equal(lobby.status,'idle');
  assert.deepEqual(actions.at(-1),['cancel','3','out']);
  assert.equal(errors.length,1);
  assert.equal(lobby.friends.length,16);
});

test('a crossed offer that lost the tie cannot be accepted after cancellation', async t => {
  const {mp, watchers} = fixture(t, {rows:[{...friend,host:true}]});
  const lobby = await mp.open();
  watchers[0].onChange(friend.id,true,null);
  lobby.invite(friend.id);
  watchers[0].onChange(friend.id,true,'losing');
  lobby.cancel();
  assert.equal(lobby.friends[0].invited,false);
  assert.equal(lobby.accept(friend.id),false);
  assert.equal(lobby.invite(friend.id),true);
});

test('current friend follows link health; remote close stops presence until explicitly reopened', async t => {
  const {mp, watchers, calls} = fixture(t);
  const lobby = await mp.open(), online = [], ended = [];
  lobby.on('friends', list => online.push(list[0].online));
  lobby.on('ended', reason => ended.push(reason));
  lobby.join('001234');
  calls[0].onReady(friend);
  calls[0].onStatus('offline');
  assert.equal(online.at(-1),false);
  calls[0].onStatus('online');
  assert.equal(online.at(-1),true);
  calls[0].onStatus('closed');
  assert.deepEqual(ended,['closed']);
  assert.equal(lobby.status,'closed');
  assert.equal(lobby.friends[0].online,false);
  assert.equal(watchers.length,1);
});

test('a callback that changes state cannot publish the obsolete snapshot to the next listener', async t => {
  const {mp, watchers} = fixture(t);
  const lobby = await mp.open(), statuses = [], invites = [];
  lobby.on('status', state => { if (state === 'hosting') lobby.cancel(); });
  lobby.on('status', state => statuses.push(state));
  lobby.host();
  assert.equal(statuses.at(-1), lobby.status);
  lobby.on('friends', list => { if (list[0]?.invited) lobby.accept(list[0].id); });
  lobby.on('friends', list => invites.push(list[0].invited));
  watchers.at(-1).onChange(friend.id,true,'in');
  assert.equal(invites.at(-1), lobby.friends[0].invited);
  assert.equal(lobby.status, 'accepting');
});
