/* TEMPORARY: lets this phone page reach Cubbies from before BounceByte (0.41.0 to 0.74.0).
 * To remove it, follow "Removing the older line" in docs/companion-app.md. Nothing on a Cubby knows of it.
 *
 * Those Cubbies listen only on our own relay (hosting/link_relay.py, on Render) and speak an older protocol.
 * This is a transport for link.js that stands in front of the ordinary one: it listens on both relays, works
 * out per pairing which kind of Cubby answers, and translates for an older one. link.js sees one line, so
 * the pairing list, held messages, their order and their ids are the same whichever relay carries them. A
 * Cubby keeps the ids it has seen through an update or a rollback, so nothing sent on both is used twice.
 *
 * Which kind it is, is only ever decided by live proof: a word on BounceByte (which stores nothing) means
 * new, an answer to an offer just made here means older. Our relay keeps messages for a minute and says
 * someone is there for 40 seconds after they left, so nothing else heard on it counts. */
(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else { root.CubbyOlder = api; api.install(root); }   // after pairing.js, before link.js
})(typeof window === 'object' ? window : globalThis, function () {
  'use strict';
  const OLDER_RELAY = 'https://gbo-link-relay.onrender.com';
  const STATE_KEY = 'cubby:parent-link:v1', RELAY_KEY = 'cubby:parent-link:relay', KINDS_KEY = 'cubby:parent-link:kinds:v1';
  // A Cubby known to be new is looked for on the older relay only when it has been quiet on BounceByte this
  // long (it answers every 20 seconds, and shows as away after 50), then ever less often.
  const FIRST_MS = 8000, QUIET_MS = 30000, LOOK_MAX_MS = 5 * 60 * 1000;
  const ANSWER_MS = 15000, POLL_SECONDS = 25, POLL_MS = 75000, SEND_MS = 10000, STALE_MS = 30000;
  // The older relay takes 256 KiB, sealed: a message may be as large as it always could be there.
  const MAX_PACKET = 190000;

  function createTransport(options) {
    const storage = options.storage, older = String(options.older || OLDER_RELAY).replace(/\/+$/, '');
    const fetcher = options.fetch || globalThis.fetch.bind(globalThis), now = options.now || (() => Date.now());
    const wait = options.setTimeout || ((fn, ms) => setTimeout(fn, ms)), cancel = options.clearTimeout || (timer => clearTimeout(timer));
    const clock = options.clock || (() => globalThis.performance.now());
    const watched = new Map();
    let crypto = null, main = null, listener = () => {}, me = '', disposed = false, order = Promise.resolve(), restUntil = 0, rests = 0;
    const emit = event => { try { listener(event); } catch (_) {} };
    const live = entry => !disposed && watched.get(entry.room) === entry;
    const read = key => { try { return JSON.parse(storage.getItem(key)) || {}; } catch (_) { return {}; } };
    const url = entry => older + '/v1/rooms/' + entry.room + '/messages';

    function decide(entry, kind) {
      if (entry.kind === kind) return; entry.kind = kind;
      const kept = read(KINDS_KEY), kinds = {};
      for (const room of watched.keys()) if (kept[room]) kinds[room] = kept[room];
      kinds[entry.room] = kind; try { storage.setItem(KINDS_KEY, JSON.stringify(kinds)); } catch (_) {}
    }
    function nudge(entry) { entry.again = true; entry.abort?.abort(); entry.go?.(); }
    function pause(entry, ms) { return new Promise(done => { const timer = wait(done, ms); entry.go = () => { cancel(timer); done(); }; }).then(() => { entry.go = null; }); }
    // Give link.js something the older Cubby said, or that it is there, as a newer one would have put it.
    // The empty mark says it was never heard on BounceByte (`reached`), and makes a newer Cubby say hello.
    async function pass(entry, value) {
      emit({type: 'message', room: entry.room, data: await crypto.seal(entry.code, {...value, by: 'cubby', have: entry.have, ...(value.t === 'hello' ? {mark: ''} : {})})});
    }
    function shut(entry) { if (!entry.open) return; entry.open = false; if (!entry.main) emit({type: 'close', room: entry.room}); }

    // --- BounceByte, and what is heard on it ---
    function fromMain(event) {
      order = order.then(async () => {
        const entry = watched.get(event.room);
        if (entry && event.type === 'open') entry.main = true;
        else if (entry && event.type === 'close') { entry.main = false; if (entry.open) return; }
        else if (entry && event.type === 'message') {
          let value = null; try { value = await crypto.open(entry.code, event.data); } catch (_) {}
          if (value?.by === 'cubby' && live(entry)) {
            // Here now, so new now: drop the older line, with anything still on its way there.
            entry.look = clock() + QUIET_MS; entry.step = QUIET_MS;
            const leaving = entry.kind !== 'new'; decide(entry, 'new'); entry.open = false; entry.offer = 0;
            if (leaving) nudge(entry);
          }
        }
        emit(event);
      }).catch(() => {});
    }
    // Its rests are kept here, not in link.js, which would hold back the older line too.
    async function sendMain(room, data) {
      if (clock() < restUntil) throw Error('The relay asked for a rest');
      try { await main.send(room, data); rests = 0; }
      catch (error) {
        if (error.status === 429 || error.status === 503) restUntil = clock() + Math.max((error.retry || 0) * 1000, Math.min(60000, 4000 * 2 ** Math.min(rests++, 10)));
        throw Error('Relay unavailable');
      }
    }

    // --- the older relay ---
    async function post(entry, blob) {
      const abort = new AbortController(), timer = wait(() => abort.abort(), SEND_MS);
      // Sent as plain text, which the relay reads all the same and a browser need not ask about first.
      try { const reply = await fetcher(url(entry), {method: 'POST', body: JSON.stringify({from: me, blob}), signal: abort.signal}); if (!reply.ok) throw Error('Relay unavailable'); }
      finally { cancel(timer); }
    }
    /* The older introduction. This always offers to talk through the relay: every one of these Cubbies takes
     * that, also those that could open a direct connection, so none of that is needed here. */
    async function offer(entry) {
      if (!live(entry) || entry.open || entry.offer || !entry.peers?.length || clock() < entry.retry) return;
      // Not a count from one: the relay may still hold an answer to an earlier page's offer.
      const n = entry.offer = parseInt(crypto.newId().slice(0, 12), 16) + 1;
      wait(() => {
        if (entry.offer !== n) return;
        entry.offer = 0; const rest = Math.min(30000, 2000 * ++entry.tries); entry.retry = clock() + rest;
        if (entry.kind !== 'new') wait(() => { offer(entry); }, rest + 1);
      }, ANSWER_MS);
      try { await post(entry, await crypto.seal(entry.code, {t: 'offer', n, sdp: 'relay-only'})); } catch (_) {}   // the wait above tries again
    }
    async function take(entry, body) {
      entry.after = Number(body.seq) || 0; entry.peers = body.peers.map(String).sort(); entry.at = now();
      for (const message of body.messages) {
        const blob = String(message.blob || ''), data = blob.startsWith('d:');
        if (data ? !entry.open || message.from !== entry.cubby : !entry.offer) continue;
        let value = null; try { value = await crypto.open(entry.code, data ? blob.slice(2) : blob); } catch (_) {}
        if (!live(entry) || !value) continue;
        if (!data) {
          if (value.t !== 'answer' || !entry.offer || value.n !== entry.offer) continue;
          Object.assign(entry, {open: true, offer: 0, tries: 0, cubby: message.from, have: ''}); decide(entry, 'old');
          emit({type: 'open', room: entry.room}); await pass(entry, {t: 'here'});
        } else if (entry.open && (value.t === 'msg' || value.t === 'ack' || value.t === 'hello' && value.role === 'cubby')) await pass(entry, value);
      }
      // Whether it is there is the relay's word for it, and that comes with every reply.
      if (entry.open) { if (entry.peers.includes(entry.cubby)) await pass(entry, {t: 'here'}); else shut(entry); }
      await offer(entry);
    }
    async function watch(entry) {
      let fails = 0;
      while (live(entry)) {
        const looking = entry.kind === 'new' && !entry.offer;   // only a glance, to notice a rollback
        if (looking && entry.look > clock()) { await pause(entry, entry.look - clock()); continue; }
        if (looking) { entry.look = clock() + entry.step; entry.step = Math.min(LOOK_MAX_MS, entry.step * 2); }
        const abort = entry.abort = new AbortController(), timer = wait(() => abort.abort(), POLL_MS); entry.again = false;
        try {
          // Saying who was here last lets the relay wait until that changes. `app` only marks this page's requests as not an older one's.
          const reply = await fetcher(url(entry) + '?me=' + me + '&after=' + entry.after + '&wait=' + (looking ? 0 : POLL_SECONDS) + (!looking && entry.peers ? '&peers=' + entry.peers.join(',') : '') + '&app=2', {cache: 'no-store', signal: abort.signal});
          if (!reply.ok) throw Error('Relay unavailable');
          const body = await reply.json(); cancel(timer);
          if (live(entry) && !entry.again) await take(entry, body);
          fails = 0;
        } catch (_) {
          if (!live(entry)) return;
          entry.peers = null; shut(entry);
          if (!entry.again && !looking) await pause(entry, Math.min(30000, 3000 * 2 ** Math.min(fails++, 5)));
        } finally { cancel(timer); }
      }
    }

    return {
      on(fn) {
        const api = options.api(); listener = fn; crypto = api.createCrypto(options.crypto || globalThis.crypto);
        let relay = options.relay || null; try { relay = relay || storage.getItem(RELAY_KEY); } catch (_) {}
        if (!relay || relay === OLDER_RELAY) relay = api.DEFAULT_RELAY;
        main = api.createBrowserTransport({relay, fetch: fetcher, setTimeout: options.setTimeout, clearTimeout: options.clearTimeout, clock: options.clock}); main.on(fromMain);
      },
      async setRooms(id, list) {
        me = id;
        for (const [room, entry] of watched) if (!list.includes(room)) { watched.delete(room); nudge(entry); }
        const kinds = read(KINDS_KEY), codes = new Map((read(STATE_KEY).pairings || []).map(item => [item.room, item.code])), fresh = [];
        for (const room of list) if (!watched.has(room) && codes.has(room)) {
          const entry = {room, code: codes.get(room), kind: kinds[room] || null, main: false, look: clock() + FIRST_MS, step: QUIET_MS,
            open: false, offer: 0, tries: 0, retry: 0, cubby: '', have: '', after: 0, peers: null, at: now(), abort: null, go: null, again: false};
          watched.set(room, entry); fresh.push(entry);
        }
        await main.setRooms(id, list);
        for (const entry of fresh) watch(entry);
      },
      async send(room, data) {
        const entry = watched.get(room); if (!entry) return sendMain(room, data);
        const {by, mark, have, ...value} = await crypto.open(entry.code, data);
        if (entry.open) {
          if (value.t === 'here') return;   // the older relay says who is there
          await post(entry, 'd:' + await crypto.seal(entry.code, value.t === 'hello' ? {...value, role: 'parent'} : value));
          if (value.t === 'hello') entry.have = mark;
        } else if (entry.kind === 'old' && value.t !== 'here') throw Error('Not connected');
        else await sendMain(room, data);
      },
      /* How large a sealed message this Cubby takes right now, when that is more than usual. */
      max: room => watched.get(room)?.open ? MAX_PACKET : 0,
      wake() {
        main.wake?.();
        for (const entry of watched.values()) {
          if (entry.kind === 'new') { entry.look = Math.min(entry.look, clock() + FIRST_MS); entry.step = QUIET_MS; entry.go?.(); }
          // Asleep in a pocket: whatever was open is not to be believed. Introduce again.
          else if (now() - entry.at > STALE_MS) { Object.assign(entry, {offer: 0, retry: 0, peers: null, at: now()}); shut(entry); nudge(entry); }
        }
      },
      async dispose() { disposed = true; for (const entry of watched.values()) nudge(entry); watched.clear(); await main?.dispose(); }
    };
  }

  function install(win) {
    try {
      if (win.CubbyLinkOptions && !win.CubbyLinkOptions.transport && win.fetch && win.localStorage)
        win.CubbyLinkOptions.transport = createTransport({storage: win.localStorage, crypto: win.crypto, fetch: win.fetch.bind(win), api: () => win.CubbyLinkAPI});
    } catch (_) { /* no storage: link.js says this browser cannot pair */ }
  }
  return {createTransport, install, OLDER_RELAY, KINDS_KEY};
});
