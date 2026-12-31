/* Cubby Link: a private line between this Cubby and the devices paired with it.
 *
 * A grown-up pairs their phone once, by scanning a code from the gear tab. After
 * that a game and its page on the phone can pass small messages. Messages are held
 * on the sender until the other side has stored them, so the two never need to be
 * open at the same moment for something to arrive.
 *
 * Everything travels one way: sealed, through a public relay that copies a POST to
 * whoever is listening right then (https://bouncebyte.dev) and promises nothing. So
 * everything that makes it reliable lives here, for every host: who is there, what
 * the other side has and has not got, when to send it again, and what fits.
 *
 * A host supplies only a transport: it listens to a room and posts to it. Browsers
 * do that in the page. On the handheld its server does, so the line stays up while
 * the page changes, and this file talks to it over /api/link (see rocknix/link.py). */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else {
    root.CubbyLinkAPI = api;
    // A one-time support session must not open or modify any paired phone lines.
    if (!root.document?.currentScript?.hasAttribute?.('data-api-only')) root.CubbyLink = api.install(root);
  }
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  // A phone's pages may share an address with a web Cubby, so each role keeps its own storage.
  const prefix = role => role === 'parent' ? 'cubby:parent-link:' : 'cubby:link:';
  const CURSOR_KEY = 'cubby:link:cursor:v1';
  // Anything that speaks BounceByte's API; hosts and tests may pass their own.
  const DEFAULT_RELAY = 'https://bouncebyte.dev';
  // Where a phone lands after scanning: Cubby's grown-ups app (parents/), which loads this same file.
  // The dashboard discovers game-owned companion URLs from the paired Cubby's installed manifests.
  const DEFAULT_COMPANION = 'https://play.cubbyarcade.com/parents/';
  // The relay takes 16 KiB. A post is the sender's id, a dot and the sealed text, which is a third
  // longer than what is in it: MAX_PLAIN bytes of JSON make a post of 16,000. A message's body, and
  // what a device says about itself, leave room for what goes around them.
  const MAX_PLAIN = 11959, MAX_HELLO = 11800, MAX_MESSAGE = 11000, MAX_HELD = 200, SEEN_IDS = 300;
  const PENDING_PAIRING_MS = 10 * 60 * 1000;
  // A phone asks "are you there?" this often while its page is open; a Cubby only answers, so one with
  // no phone about says nothing. Quiet for PRESENT_MS (two missed answers) is away.
  const PING_MS = 20000, PRESENT_MS = 50000;
  const backoff = tries => Math.min(60000, 4000 * 2 ** Math.min(tries, 10));
  // First-time setup pairs a phone before the Cubby has ever been online, so that code waits a day, not ten minutes.
  const SETUP_PAIRING_MS = 24 * 60 * 60 * 1000;
  const GAME_ID = /^[a-z0-9][a-z0-9-]{0,79}$/;
  // Cubby's own settings ride the same held line as games' messages, under a name no
  // game can have: no game channel, and no game's page on the phone, can ever reach it.
  const SETTINGS = '~cubby', MAX_SETTINGS = 60000, DONE_IDS = 16, SETTING_TRIES = 3;
  const encoder = new TextEncoder(), decoder = new TextDecoder();

  function toBase64Url(bytes) { let text = ''; for (const byte of bytes) text += String.fromCharCode(byte); return btoa(text).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''); }
  function fromBase64Url(text) { const raw = atob(String(text).replace(/-/g, '+').replace(/_/g, '/')); const bytes = new Uint8Array(raw.length); for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i); return bytes; }
  const byteLength = value => encoder.encode(JSON.stringify(value)).length;
  function hex(bytes) { return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join(''); }

  // Both sides hold one 16-byte secret from pairing. The relay only ever sees a
  // hash of it (the room) and blobs sealed with a key derived from it.
  function createCrypto(webcrypto) {
    const subtle = webcrypto.subtle;
    const random = length => webcrypto.getRandomValues(new Uint8Array(length));
    async function derive(secret, label, length) {
      const base = await subtle.importKey('raw', secret, 'HKDF', false, ['deriveBits']);
      return new Uint8Array(await subtle.deriveBits({name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(0), info: encoder.encode(label)}, base, length * 8));
    }
    const sealKeys = new Map();
    async function sealKey(code) {
      if (sealKeys.size >= 64 && !sealKeys.has(code)) sealKeys.delete(sealKeys.keys().next().value);
      if (!sealKeys.has(code)) sealKeys.set(code, subtle.importKey('raw', await derive(fromBase64Url(code), 'cubby-link signal v1', 32), 'AES-GCM', false, ['encrypt', 'decrypt']));
      return sealKeys.get(code);
    }
    return {
      random,
      stickerRoom: async serial => hex(await derive(encoder.encode(serial), 'cubby-sticker room v1', 16)),
      async stickerKey() {
        const pair = await subtle.generateKey({name:'ECDH', namedCurve:'P-256'}, false, ['deriveBits']);
        return {priv: pair.privateKey, pub: toBase64Url(new Uint8Array(await subtle.exportKey('raw', pair.publicKey)))};
      },
      async agree(pair, peer, lobby, phone, buddy) {
        const bytes = fromBase64Url(peer);
        if (toBase64Url(bytes) !== peer) throw Error('Invalid public key');
        const key = await subtle.importKey('raw', bytes, {name:'ECDH', namedCurve:'P-256'}, false, []);
        const shared = await subtle.deriveBits({name:'ECDH', public:key}, pair.priv, 256);
        return toBase64Url(await derive(shared, 'cubby-sticker v1:' + lobby + ':' + phone + ':' + buddy, 16));
      },
      async number(key) {
        const digits = await derive(fromBase64Url(key), 'cubby-sticker comparison v1', 4);
        return String(new DataView(digits.buffer).getUint32(0) % 10000).padStart(4, '0');
      },
      newCode: () => toBase64Url(random(16)),
      newId: () => hex(random(8)),
      mark: async text => hex(new Uint8Array(await subtle.digest('SHA-256', encoder.encode(text)))).slice(0, 16),
      room: async code => hex(await derive(fromBase64Url(code), 'cubby-link room v1', 16)),
      appKey: async (code, label) => toBase64Url(await derive(fromBase64Url(code), 'cubby-link app v1:' + label, 32)),
      async seal(code, value) {
        const iv = random(12), sealed = new Uint8Array(await subtle.encrypt({name: 'AES-GCM', iv}, await sealKey(code), encoder.encode(JSON.stringify(value))));
        const out = new Uint8Array(12 + sealed.length); out.set(iv); out.set(sealed, 12); return toBase64Url(out);
      },
      async open(code, blob) {
        const bytes = fromBase64Url(blob);
        return JSON.parse(decoder.decode(await subtle.decrypt({name: 'AES-GCM', iv: bytes.slice(0, 12)}, await sealKey(code), bytes.slice(12))));
      }
    };
  }

  function validCode(code) { try { return typeof code === 'string' && fromBase64Url(code).length === 16; } catch (_) { return false; } }

  // The manifest owns the phone app. Hosts may resolve relative references at
  // install; announcements and the dashboard accept only public absolute URLs.
  function validateCompanion(value, resolve = value => {
    if (typeof value !== 'string' || !/^https:\/\/[^/]/i.test(value) || /[\\\x00-\x20\x7f#]/.test(value) || /%(?![0-9a-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|7f|5c)/i.test(value)) throw Error('Invalid companion URL');
    const url = new URL(value);
    if (url.protocol !== 'https:' || !url.hostname || url.username || url.password || url.hash || /^https:\/\/[^/?]*@/i.test(value)) throw Error('Invalid companion URL');
    return url.href;
  }) {
    if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).some(key => !['url', 'title', 'artwork'].includes(key))) throw Error('Invalid companion metadata');
    const result = {};
    for (const key of ['url', 'artwork']) if (key === 'url' || Object.hasOwn(value, key)) {
      if (typeof value[key] !== 'string' || value[key].length > 2048) throw Error('Invalid companion URL');
      if (/^https:\/\/[^/?]*@/i.test(value[key])) throw Error('Invalid companion URL');
      result[key] = resolve(value[key]);
    }
    if (Object.hasOwn(value, 'title')) {
      if (typeof value.title !== 'string' || !value.title.trim() || value.title.length > 120 || /[\x00-\x1f\x7f]/.test(value.title)) throw Error('Invalid companion title');
      result.title = value.title;
    }
    return result;
  }
  function companionGames(entries, installed) {
    const seen = new Set(), allowed = new Set(installed);
    return entries.slice(0, 1000).flatMap(game => {
      if (!game || !GAME_ID.test(game.id) || !allowed.has(game.id) || seen.has(game.id)) return [];
      try {
        const companion = validateCompanion(game.companion);
        seen.add(game.id);
        return [{id: game.id, companion}];
      } catch (_) { return []; }
    });
  }

  /* What a device says about itself must always fit one post. Give up what is only nice to have first:
   * store pictures, companion pictures, game versions, the tail of the Store (saying there is `more`), companion titles.
   * Past that leave a whole part out, never part of one: a phone keeps the last list it heard when it
   * hears none, but a short list would look like games taken away. */
  function fitHello(value, max = MAX_HELLO) {
    const fits = () => byteLength(value) <= max;
    if (fits()) return value;
    value = JSON.parse(JSON.stringify(value));
    const store = Array.isArray(value.settings?.store?.games) ? value.settings.store : null, companions = value.companions || [];
    const strip = (list, key) => { for (let i = list.length - 1; i >= 0 && !fits(); i--) delete list[i][key]; };
    if (store) strip(store.games, 'artwork');
    strip(companions.map(item => item.companion), 'artwork');
    if (!fits() && value.settings) delete value.settings.versions;
    // Games already on the Cubby go first: the phone's Store is for the others.
    while (store && store.games.length && !fits()) { const owned = store.games.map(game => game.state).lastIndexOf('installed'); store.games.splice(owned < 0 ? -1 : owned, 1); store.more = true; }
    strip(companions.map(item => item.companion), 'title');
    if (!fits()) { delete value.games; delete value.companions; }
    if (!fits()) delete value.settings;   // `done` stays: the phone still hears its change was dealt with
    return value;
  }

  const validSerial = serial => typeof serial === 'string' && /^CB-[0-9A-F]{12}$/.test(serial);

  // A sticker names a public meeting place, never a phone's permanent key. Only
  // ephemeral public keys and sealed envelopes cross it. The encrypted round trip
  // proves that the requesting phone is here (not a replay of an earlier visit).
  // The first live claim is deliberately open. A label is not proof of possession.
  function stickerPairing({serial, crypto, clock, post, subscribe, changed, admit, joined, existing, abandon, update}) {
    const offers = new Map();
    let scan = null, lobby = null, listening = false;
    const requests = () => [...offers.values()].filter(x => x.status === 'waiting' && x.until > clock())
      .map(({ticket, number}) => ({id: ticket, number}));
    const serialRoom = value => crypto.stickerRoom(value);
    const active = () => scan && ['searching', 'waiting'].includes(scan.status);
    const expire = () => {
      let removed = false;
      for (const [id, x] of offers) if (clock() >= x.until) { offers.delete(id); removed ||= x.status === 'waiting'; }
      if (removed) update();
    };
    function snapshot() {
      if (!scan) return null;
      const {serial, status, number, room} = scan;
      return {serial, status, number, room};
    }
    async function finish(status, room) {
      Object.assign(scan, {status, room, key: null, pair: null});
      lobby = null; listening = false;
      await subscribe(); changed();
    }
    // The phone retries; nothing is held at the relay. Send the same request again
    // after a dropped reply, a network switch during setup, or a relay reconnect.
    async function ask(cancel = false) {
      if (!active() || !listening) return;
      scan.next = clock() + (scan.status === 'waiting' ? 8000 : 4000);
      const proof = scan.key ? await crypto.seal(scan.key, {t: cancel ? 'cancel' : 'ask'}) : '';
      await post(lobby, 'Q.' + scan.pair.pub + '.' + proof);
    }
    async function answer(x) {
      const data = await crypto.seal(x.key, {t: x.status, code: x.code});
      await post(lobby, 'R.' + x.id + '.' + x.pub + '.' + data);
    }
    async function decide(id, allow) {
      const x = [...offers.values()].find(offer => offer.ticket === id);
      if (!x || x.status !== 'waiting' || clock() >= x.until) throw Error('Request expired');
      if (allow) x.code = await admit(x.id);
      x.status = x.code ? 'paired' : 'denied';
      x.until = clock() + 60000;
      update(); await answer(x);
    }
    async function receivePhone(pub, proof) {
      const id = await crypto.mark(pub);
      let x = offers.get(id);
      if (!x) {
        expire();
        if (offers.size >= 16) return;
        const pair = await crypto.stickerKey();
        const key = await crypto.agree(pair, pub, lobby, pub, pair.pub);
        x = {id, ticket:crypto.newId(), pub: pair.pub, key, number: await crypto.number(key), status: 'check', until: clock() + 30000};
        offers.set(id, x);
        return answer(x);
      }
      if (x.until <= clock()) { expire(); return; }
      if (proof) {
        let frame;
        try { frame = await crypto.open(x.key, proof); } catch { return answer(x); } // Buddy restarted
        if (frame.t === 'cancel') {
          if (x.code) await abandon(await crypto.room(x.code));
          offers.delete(id); update(); return;
        }
        if (frame.t !== 'ask') return;
        if ((x.status === 'check' || x.status === 'waiting') && !existing(id)) {
          x.status = 'waiting';
          return decide(x.ticket, true);
        }
        if (x.status === 'check') { x.status = 'waiting'; update(); }
        // A phone no longer asking disappears quickly, even if Cancel was lost.
        if (x.status === 'waiting') x.until = clock() + 45000;
      }
      await answer(x);
    }
    async function receiveBuddy(id, pub, sealed) {
      if (!active() || scan.id !== id) return;
      const key = scan.peer === pub ? scan.key : await crypto.agree(scan.pair, pub, lobby, scan.pair.pub, pub);
      const result = await crypto.open(key, sealed);
      const newOffer = scan.peer !== pub;
      Object.assign(scan, {peer: pub, key, number: newOffer ? await crypto.number(key) : scan.number});
      if (result.t === 'check') {
        if (newOffer && scan.status === 'waiting') changed();
        return ask();
      }
      if (result.t === 'denied') return finish('denied');
      if (result.t === 'paired' && validCode(result.code)) {
        // Do not report success on a grant alone: the new private room must
        // work too. Otherwise offer a retry rather than keeping a dead line.
        scan.room = await joined(result.code, scan.serial);
        scan.status = 'connecting'; scan.until = clock() + 60000;
        lobby = null; listening = false;
        await subscribe(); changed(); return;
      }
      if (result.t === 'waiting' && (newOffer || scan.status !== 'waiting')) { scan.status = 'waiting'; changed(); }
    }
    return {
      async start() { if (serial) lobby = await serialRoom(serial); },
      room: () => lobby, requests, snapshot, decide,
      async connected(item) {
        if (scan?.status === 'connecting' && scan.room === item.room) await finish('paired', item.room);
      },
      forget(code) { for (const [id, x] of offers) if (x.code === code) offers.delete(id); },
      async request(value) {
        if (!validSerial(value)) throw Error('Invalid Buddy serial');
        if (active() && scan.key) await ask(true);
        if (scan?.status === 'connecting') await abandon(scan.room);
        scan = {serial: value, status: 'searching', until: clock() + PENDING_PAIRING_MS, next: 0};
        const known = existing(value);
        if (known) return finish('paired', known.room);
        try {
          scan.pair = await crypto.stickerKey();
          scan.id = await crypto.mark(scan.pair.pub);
          const room = await serialRoom(value);
          if (room !== lobby) listening = false;
          lobby = room;
          await subscribe(); changed(); await ask();
        } catch { await finish('error'); }
      },
      async cancel() {
        if (active() && scan.key) await ask(true);
        if (scan?.status === 'connecting') await abandon(scan.room);
        scan = null; lobby = null; listening = false; await subscribe(); changed();
      },
      async tick() {
        expire();
        if (scan?.status === 'connecting' && clock() >= scan.until) {
          await abandon(scan.room); return finish('expired');
        }
        if (!active()) return;
        const known = existing(scan.serial);
        if (known) { if (scan.key) await ask(true); return finish('paired', known.room); }
        if (clock() >= scan.until) return finish('expired');
        if (clock() >= scan.next) await ask();
      },
      async event(event) {
        if (event.type === 'close') listening = false;
        if (event.type === 'open') { listening = true; return ask(); }
        if (event.type !== 'message' || typeof event.data !== 'string' || event.data.length > 512) return;
        const match = serial ? /^Q\.([\w-]{87})\.([\w-]*)$/.exec(event.data)
          : /^R\.([0-9a-f]{16})\.([\w-]{87})\.([\w-]+)$/.exec(event.data);
        if (!match) return;
        try {
          if (serial) await receivePhone(match[1], match[2]);
          else await receiveBuddy(match[1], match[2], match[3]);
        } catch { /* Invalid public point, unreadable envelope or transient disconnect. */ }
      }
    };
  }

  /* The link itself. `role` is what this device is: 'cubby' or 'parent'. */
  function createLink(options) {
    const role = options.role === 'parent' ? 'parent' : 'cubby';
    const storage = options.storage, transport = options.transport, crypto = createCrypto(options.crypto || globalThis.crypto);
    const now = options.now || (() => Date.now());
    // For waiting only. A handheld's date can jump by years when it first gets online; this cannot.
    const clock = options.clock || (() => globalThis.performance.now());
    const describe = options.describe || (() => ({})), currentPlayer = options.player || (() => null);
    let gamesProvider = options.games, settingsProvider = options.settings;
    const selectedPeer = role === 'parent' ? options.peer : null;
    const listeners = new Set(), handlers = new Map(), live = new Map();
    let state = null, raw = null, started = false, stopped = false, work = Promise.resolve();
    let restUntil = 0, rests = 0;   // the relay asked for less
    const STATE_KEY = prefix(role) + 'v1', OUTBOX_KEY = prefix(role) + 'outbox:v1', INBOX_KEY = prefix(role) + 'inbox:v1:', SEEN_KEY = prefix(role) + 'seen:v1', DONE_KEY = prefix(role) + 'settings-done:v1';

    function read(key, fallback) { try { const value = storage.getItem(key); return value === null ? fallback : JSON.parse(value); } catch (_) { return fallback; } }
    function write(key, value) { storage.setItem(key, JSON.stringify(value)); }
    // Another page on this device (the grown-ups app and a game's page, say) may have changed it since:
    // always start from what is stored, so one page never writes back another's stale copy.
    function load() {
      let now = null; try { now = storage.getItem(STATE_KEY); } catch (_) {}
      if (state && now === raw) return state;
      let saved = null; try { saved = now === null ? null : JSON.parse(now); } catch (_) {}
      state = saved && typeof saved.id === 'string' && Array.isArray(saved.pairings) ? saved : (state || {id: crypto.newId(), pairings: []});
      if (!saved) write(STATE_KEY, state);
      raw = storage.getItem(STATE_KEY);
      return state;
    }
    function save() { write(STATE_KEY, state); raw = storage.getItem(STATE_KEY); changed(); }
    function changed() { for (const fn of [...listeners]) { try { fn(); } catch (_) {} } }
    function pairing(room) { return load().pairings.find(item => item.room === room); }
    // Per room, for this page only. `open`: we are listening. `heard`: when the other side last spoke.
    // `has`: the mark of our description it last said it holds; `due` and `tries` pace telling it again.
    // `sent`: held messages tried so far.
    function status(room) { let value = live.get(room); if (!value) live.set(room, value = {open: false, heard: -Infinity, shown: false, asked: -Infinity, has: null, due: 0, tries: 0, sent: new Map()}); return value; }
    const present = line => clock() - line.heard < PRESENT_MS;
    const resting = () => clock() < restUntil;
    // `label` is what this device's owner calls the other one; `name` is what it calls itself.
    function publicPairing(item) { return {id: item.room, role: item.role, name: item.label || item.name || null, ownName: item.name || null, label: item.label || null, confirmed: !!item.confirmed, connected: !!item.confirmed && live.has(item.room) && present(live.get(item.room)),
      // Whether it has ever been heard on this line. One that has not may run software from before it.
      reached: !!item.mark, players: item.players || [], games: Array.isArray(item.games) ? [...item.games] : null, companions: Array.isArray(item.companions) ? companionGames(item.companions, item.games || []) : null,
      // A Cubby's own settings as it last told them, and which of this phone's changes it has dealt with.
      settings: item.settings || null, settingsDone: Array.isArray(item.done) ? [...item.done] : [], since: item.created, setup: !!item.keep}; }
    // One thing at a time: events from the transport and calls from the page share state.
    function queue(job) { const run = work.then(job, job); work = run.catch(() => {}); return run; }

    function expirePending(startup = false) {
      const before = state.pairings.length;
      state.pairings = state.pairings.filter(item => {
        if (item.confirmed || item.recover) return true;
        if (!item.sticker) return !startup || now() - item.created < (item.keep ? SETUP_PAIRING_MS : PENDING_PAIRING_MS);
        const line = status(item.room);
        // Only reconstruct a deadline from the calendar on a page change.
        // Time synchronization at the first Wi-Fi connection can jump years.
        if (line.until == null) {
          const age = now() - item.created;
          line.until = clock() + (age < 0 ? 0 : 60000 - age);
        }
        if (line.until > clock()) return true;
        live.delete(item.room); sticker.forget(item.code); return false;
      });
      return state.pairings.length !== before;
    }
    const serial = role === 'cubby' && validSerial(options.serial) ? options.serial : null;
    const confirmed = () => load().pairings.filter(item => item.confirmed);
    // The v1 list is append-only apart from removals. Its order survives a
    // clock change at first Wi-Fi, unlike timestamps. Never count pending QRs.
    function ownership() {
      if (!serial) return false;
      const phones = confirmed();
      let dirty = false;
      for (const p of phones) if (!p.ref) { p.ref = crypto.newId(); dirty = true; }
      if (!phones.some(p => p.ref === state.owner) && state.owner !== phones[0]?.ref) {
        state.owner = phones[0]?.ref; dirty = true;
      }
      return dirty;
    }
    const isOwner = item => !!(serial && item.confirmed && item.ref && item.ref === state.owner);
    const membership = () => ({
      requests: sticker.requests(),
      phones: confirmed().map(p => ({id:p.ref, name:p.name || 'Phone', owner:isOwner(p)}))
    });
    const approvals = new Map();
    function view(item) {
      const info = publicPairing(item);
      if (selectedPeer || options.gamePage) return info;
      if (role === 'cubby') return {...info, owner:isOwner(item)};
      return {...info, serial:item.serial, owner:!!item.access,
        phones:item.access?.phones || [], requests:item.access?.requests || []};
    }
    async function rooms() {
      const list = load().pairings.map(item => item.room);
      // Preserve all paired lines on a full handheld. The native pipe has 16 slots.
      if (sticker.room() && (!serial || list.length < 16)) list.push(sticker.room());
      return transport.setRooms(state.id, list);
    }
    async function remove(id) {
      const old = pairing(id);
      if (old) sticker.forget(old.code);
      state.pairings = state.pairings.filter(item => item.room !== id); live.delete(id); approvals.delete(id);
      write(OUTBOX_KEY, held().filter(item => item.to !== id)); ownership(); save();
      await rooms();
    }
    const sticker = stickerPairing({
      serial, crypto, clock, changed, subscribe:rooms,
      existing: value => serial ? load().pairings.find(p => p.confirmed || (p.sticker && p.sticker !== value))
        : confirmed().find(p => p.serial === value && present(status(p.room))),
      update() { changed(); announce().catch(() => {}); },
      async post(room, data) {
        if (resting()) return;
        try { await transport.send(room, data); rests = 0; }
        catch (e) { if ([429,503].includes(e.status)) restUntil = clock() + Math.max((e.retry || 0)*1000, backoff(rests++)); }
      },
      async admit(id) {
        // Reserve the first slot, but only a hello on the new private line
        // can make someone owner. A lost grant may straddle a page change.
        const reserved = load().pairings.find(p => p.sticker === id);
        if (reserved) return reserved.code;
        if (state.pairings.length >= 15) return null;
        const code = crypto.newCode(), room = await crypto.room(code);
        status(room).until = clock() + 60000;
        state.pairings.push({room, code, role:'parent', created:now(), sticker:id});
        save(); await rooms(); return code;
      },
      async abandon(room) { if (pairing(room)?.sticker) await remove(room); },
      async joined(code, serial) {
        const room = await crypto.room(code);
        if (pairing(room)) throw Error('Already paired');
        status(room).until = clock() + 60000;
        state.pairings.push({room, code, role:'cubby', created:now(), serial, sticker:true});
        save(); return room;
      }
    });
    // Management rides only the owner's existing sealed line. IDs name a
    // specific request or membership, never another phone's room or key.
    async function manage(item, action) {
      if (!isOwner(item)) return;
      if (action.revoke) {
        const target = confirmed().find(p => p.ref === action.revoke && !isOwner(p));
        if (target) await remove(target.room);
      } else if (typeof action.allow === 'boolean') {
        await sticker.decide(action.request, action.allow).catch(() => {});
      }
      announce().catch(() => {});
    }
    async function sendApproval(room, action) {
      const item = pairing(room);
      if (role !== 'parent' || selectedPeer || !item?.access || !present(status(room))) throw Error('Owner not connected');
      const current = action.revoke ? item.access.phones.some(p => p.id === action.revoke && !p.owner)
        : item.access.requests.some(x => x.id === action.request);
      if (!current) throw Error('Request expired');
      approvals.set(room, {action, until:clock()+45000, next:clock()+4000});
      await wire(room, {t:'manage', ...action}).catch(() => {});
    }

    function held() { return read(OUTBOX_KEY, []); }
    function inbox(game) { return read(INBOX_KEY + game, []); }
    // Sealed with the pairing secret, so the relay can neither read nor forge what passes. `by` is inside
    // the seal: whatever comes back to the side that said it (an echo, a second phone with the same code) is ignored.
    async function wire(room, value) {
      const item = pairing(room); if (!item) throw Error('Unknown paired device');
      if (resting()) throw Error('The relay asked for a rest');
      try { await transport.send(room, await crypto.seal(item.code, {...value, by: role})); rests = 0; }
      catch (error) {
        // Its own number is a minimum: it says one second even when it is full until tomorrow.
        if (error.status === 429 || error.status === 503) restUntil = clock() + Math.max((error.retry || 0) * 1000, backoff(rests++));
        throw error;
      }
    }
    /* Held messages for a device that is there. One at a time for each game, the next when that one is
     * stored, so two changes never land in the wrong order when the first is lost and sent again. */
    async function flush(room, line) {
      if (!line.open || !present(line)) return;
      const busy = new Set(), over = [];
      for (const item of held()) {
        if (resting()) return;
        if (item.to !== room || item.passed || busy.has(item.game)) continue;
        // From before messages had to be small. It cannot go on this line, and must not hold up the rest.
        if (byteLength(packet(item)) > most(room)) { over.push(item); continue; }
        let turn = line.sent.get(item.id);
        if (!turn) line.sent.set(item.id, turn = {tries: 0, due: 0});
        busy.add(item.game);
        if (turn.due > clock()) continue;
        // Once something newer has gone ahead of it, it must never follow.
        const passed = new Set(over.filter(each => each.game === item.game).map(each => each.id));
        if (passed.size) write(OUTBOX_KEY, held().map(each => each.to === room && passed.has(each.id) ? {...each, passed: true} : each));
        turn.due = clock() + backoff(turn.tries++);
        await wire(room, packet(item)).catch(() => {});
      }
    }
    // A transport may carry more than usual to one device (`max`); none on a Cubby does.
    const most = room => transport.max?.(room) || MAX_PLAIN;
    function packet(item) { return {t: 'msg', id: item.id, game: item.game, player: item.player, body: item.body, by: role}; }
    const applying = new Set();
    function applied(id) {
      applying.delete(id);
      write(INBOX_KEY + SETTINGS, inbox(SETTINGS).filter(item => item.id !== id));
      write(DONE_KEY, [...read(DONE_KEY, []).filter(done => done !== id), id].slice(-DONE_IDS)); announce();
    }
    function deliver(game) {
      const fns = handlers.get(game);
      if (!fns || !fns.size) return;
      const player = currentPlayer(), waiting = inbox(game), keep = [];
      for (const item of waiting) {
        if (selectedPeer && item.from !== selectedPeer) { keep.push(item); continue; }
        // A message for one player waits until that player is the one playing.
        if (item.player && player && item.player !== player) { keep.push(item); continue; }
        // A settings change stays until the hub has finished with it, applied or refused: if the child
        // opens a game halfway, the next hub does it again. One that never finishes is given up on.
        if (game === SETTINGS) {
          if (applying.has(item.id)) { keep.push(item); continue; }
          applying.add(item.id);
          const tries = (item.tries || 0) + 1; keep.push({...item, tries});
          if (tries > SETTING_TRIES) { Promise.resolve().then(() => applied(item.id)); continue; }
        }
        const from = pairing(item.from), message = {id: item.id, from: from ? publicPairing(from) : {id: item.from}, player: item.player || null, body: item.body};
        const handled = [];
        for (const fn of [...fns]) { try { handled.push(fn(message)); } catch (_) {} }
        // Saying a change is done is how the phone stops waiting and shows what the Cubby really has.
        if (game === SETTINGS) Promise.allSettled(handled).then(() => applied(item.id));
      }
      if (waiting.length) write(INBOX_KEY + game, keep);
    }

    async function onMessage(room, data) {
      const item = pairing(room); if (!item) return;
      let message; try { message = await crypto.open(item.code, data); } catch (_) { return; }
      // Sealed with the pairing secret, so only the device that scanned the code could have sent it.
      if (!message || typeof message !== 'object' || message.by !== item.role) return;
      const line = status(room), arrived = !present(line);
      line.heard = clock();
      if (arrived) { line.tries = line.due = 0; line.sent.clear(); }   // no waiting out what it missed while away
      if (typeof message.have === 'string') line.has = message.have;
      // A private reply lets this phone send its hello. The Buddy may record
      // it even if its next reply is lost: retain the line until confirmation
      // or explicit Forget, so an outage cannot lock the owner out.
      if (role === 'parent' && item.sticker && message.t === 'here') {
        delete item.sticker; item.recover = true; save();
      }
      if (message.t === 'manage') return manage(item, message);
      if (serial && item.sticker && message.t !== 'hello') {
        if (message.t === 'here' && message.ask) await here(room, line);
        return;
      }
      if (message.t === 'hello') {
        Object.assign(item, {peer: String(message.id || ''), name: String(message.name || '').slice(0, 40) || item.name, confirmed: true, mark: String(message.mark || '').slice(0, 64),
          players: Array.isArray(message.players) ? message.players.slice(0, 16).map(p => ({id: String(p.id), name: String(p.name || '').slice(0, 20), avatar: String(p.avatar || '')})) : item.players});
        if (Array.isArray(message.games)) {
          item.games = [...new Set(message.games.filter(id => typeof id === 'string' && GAME_ID.test(id)))].slice(0, 1000);
          // Older senders know only IDs. Never retain stale companion metadata
          // after a downgrade or an explicit empty/removal announcement.
          item.companions = Array.isArray(message.companions) ? companionGames(message.companions, item.games) : null;
        }
        // Only a Cubby has settings to tell. One that says nothing keeps what it last said.
        if (item.role === 'cubby' && message.settings && typeof message.settings === 'object' && !Array.isArray(message.settings) && JSON.stringify(message.settings).length <= MAX_SETTINGS) {
          item.settings = message.settings;
        }
        if (item.role === 'cubby' && Array.isArray(message.done)) {
          item.done = message.done.filter(id => typeof id === 'string' && id.length <= 64).slice(-DONE_IDS);
        }
        if (role === 'parent') {
          if (validSerial(message.serial)) item.serial = message.serial;
          else delete item.serial;
          const access = message.access;
          if (Array.isArray(access?.phones) && Array.isArray(access.requests)) item.access = access;
          else delete item.access;
          const action = approvals.get(room)?.action;
          if (action && !(action.revoke ? item.access?.phones.some(p => p.id === action.revoke)
            : item.access?.requests.some(r => r.id === action.request))) approvals.delete(room);
        }
        if (serial) {
          // Retire the automatic setup QR after the first successful link.
          // Explicit Add a phone QRs are independent adult-approved invitations.
          const before = state.pairings.length;
          const first = !state.owner;
          delete item.sticker;
          if (first) state.pairings = state.pairings.filter(p => p.confirmed || (!p.keep && !p.sticker));
          ownership();
          if (before !== state.pairings.length) await rooms();
          if (await look()) for (const target of live.values()) target.tries = target.due = 0;
        }
        // A serial identifies the label; it never authorizes deleting any
        // other pairing (including another v1 line on this same phone).
        if (role === 'parent') { delete item.sticker; delete item.recover; }
        line.shown = true; save();
        if (role === 'parent') await sticker.connected(item);
        if (serial) announce().catch(() => {});
      } else if (message.t === 'msg' && (GAME_ID.test(message.game) || role === 'cubby' && message.game === SETTINGS) && typeof message.id === 'string') {
        const seen = read(SEEN_KEY, []);
        if (!seen.includes(message.id)) {
          const waiting = inbox(message.game);
          if (waiting.length >= MAX_HELD) return;   // unacknowledged: the sender keeps it and tries again later
          // Stored before it is called seen, and seen before it is acknowledged: a full disk loses nothing.
          write(INBOX_KEY + message.game, [...waiting.filter(entry => entry.id !== message.id), {id: message.id, from: room, player: message.player || null, body: message.body, at: now()}]);
          write(SEEN_KEY, [...seen, message.id].slice(-SEEN_IDS));
        }
        await wire(room, {t: 'ack', id: message.id}).catch(() => {});
        deliver(message.game);
      } else if (message.t === 'ack') {
        const before = held(), after = before.filter(entry => !(entry.id === message.id && entry.to === room));
        line.sent.delete(message.id);
        if (after.length !== before.length) { write(OUTBOX_KEY, after); changed(); }
        await flush(room, line);
      }
      // An answer is our description when the other side lacks it, else a word that we are here.
      const told = (message.t === 'hello' || message.t === 'here') && await tell(room, line);
      if (!told && (message.t === 'hello' || message.ask)) await here(room, line);
      if (arrived) await flush(room, line);
      notice(line);
    }
    /* Two small exchanges keep both sides right however much is lost. `here` says this device is about and
     * which description of the other it holds (`have`), and with `ask` wants an answer. `hello` is the whole
     * description, under a mark of its contents. Whoever hears a `have` that is not its own current mark says
     * hello again, ever less often, until it is. Names, players, games and settings all travel this way. */
    let told = null, mine = null, watch = null, ticking = false;
    async function here(room, line, ask) {
      if (ask) line.asked = clock();
      try { await wire(room, {t: 'here', have: pairing(room)?.mark || '', ...(ask ? {ask: true} : {})}); }
      catch (_) { if (ask) line.asked = clock() - PING_MS + 5000; }
    }
    async function tell(room, line) {
      if (serial && pairing(room)?.sticker) return false; // wait for a private hello
      if (!mine) await look();
      if (line.has === mine.mark || line.due > clock() || resting()) return false;
      line.due = clock() + backoff(line.tries++);
      const access = serial && isOwner(pairing(room)) ? mine.access : null;
      const value = access ? fitHello({...mine.value, access}) : mine.value;
      try { await wire(room, {...value, mark: mine.mark, have: pairing(room)?.mark || ''}); return true; } catch (_) { return false; }
    }
    function notice(line) { const seen = present(line); if (seen !== line.shown) { line.shown = seen; changed(); } }
    // What this device would say about itself now; true when that has changed.
    async function look() {
      const value = fitHello(await description()), access = serial ? membership() : null;
      const text = JSON.stringify(value) + (access ? JSON.stringify(access) : '');
      if (text === told) return false;
      mine = {value, access, mark: await crypto.mark(text)}; told = text; return true;
    }
    async function description() {
      const value = {t: 'hello', id: state.id, ...describe()};
      if (serial) value.serial = serial;
      if (role === 'cubby' && gamesProvider) try {
        const games = await gamesProvider();
        if (Array.isArray(games)) {
          value.games = [...new Set(games.map(game => typeof game === 'string' ? game : game?.id).filter(id => typeof id === 'string' && GAME_ID.test(id)))].slice(0, 1000);
          value.companions = companionGames(games, value.games);
        }
      } catch (_) { /* Unknown is not an empty library. Keep the phone's last known inventory. */ }
      if (role === 'cubby' && settingsProvider) try {
        const settings = await settingsProvider();
        if (settings && typeof settings === 'object' && !Array.isArray(settings)) { value.settings = settings; value.done = read(DONE_KEY, []); }
      } catch (_) { /* Likewise: the phone keeps the settings it last heard. */ }
      return value;
    }
    // The one place anything is sent on time rather than in answer: runs every couple of seconds.
    function announce() {
      return queue(async () => {
        if (stopped || !started) return;
        if (load().pairings.some(item => item.sticker) && expirePending()) { save(); await rooms(); }
        await sticker.tick();
        for (const [room, pending] of approvals) {
          if (pending.until <= clock() || !pairing(room)?.access) approvals.delete(room);
          else if (pending.next <= clock() && present(status(room))) {
            pending.next = clock() + 5000;
            await wire(room, {t:'manage', ...pending.action}).catch(() => {});
          }
        }
        let fresh; try { fresh = await look(); } catch (_) { return; }
        for (const item of load().pairings) {
          const line = status(item.room);
          notice(line);
          if (fresh) line.tries = line.due = 0;
          if (!line.open || resting()) continue;
          if (role === 'parent' && clock() - line.asked >= PING_MS) await here(item.room, line, true);
          if (!present(line)) continue;
          await tell(item.room, line); await flush(item.room, line);
        }
      });
    }
    function onEvent(event) {
      return queue(async () => {
        if (stopped) return;
        if (event.room && event.room === sticker.room()) return sticker.event(event);
        if (!pairing(event.room)) return;
        const line = status(event.room);
        if (event.type === 'open') {
          // A host that kept listening while the page changed also says how long ago it heard the other
          // side: when nobody is there, a new page has nothing to say.
          const kept = event.heard !== undefined;
          if (kept && line.open) return;
          line.open = true;
          if (kept) { if (event.heard !== null) line.heard = Math.max(line.heard, clock() - event.heard); notice(line); if (!present(line) && role === 'cubby') return; }
          line.due = Math.max(line.due, clock() + backoff(0));   // it answers with what it has, and may need no more
          await here(event.room, line, true);
        } else if (event.type === 'close') line.open = false;   // the relay hangs up every few minutes; that is not "away"
        else if (event.type === 'message') await onMessage(event.room, event.data);
      });
    }

    const link = {
      role,
      start() {
        return queue(async () => {
          if (started) return; started = true; load();
          const expired = expirePending(true);
          if (ownership() || expired) write(STATE_KEY, state);
          await sticker.start();
          transport.on(onEvent);
          await rooms();
          // Names and players change in other code (the hub's player picker, the phone's name), so look.
          const every = options.setInterval || ((fn, ms) => { const timer = setInterval(fn, ms); timer.unref?.(); return timer; });
          watch = every(() => { if (ticking) return; ticking = true; announce().catch(() => {}).then(() => { ticking = false; }); }, options.announceMs || 2000);
        });
      },
      /* Tell every connected device about a change to this one now, rather than on the next look. */
      announce,
      setGamesProvider(provider) { gamesProvider = provider; return announce(); },
      /* Cubby: what a paired phone may see of this Cubby's own settings. The hub supplies it. */
      setSettingsProvider(provider) { settingsProvider = provider; return announce(); },
      stop() { stopped = true; if (watch) clearInterval(watch); return transport.dispose(); },
      pairings() { return load().pairings.filter(item => !selectedPeer || item.room === selectedPeer).map(view); },
      buddyRequest: sticker.snapshot,
      requests: sticker.requests,
      requestBuddy(value) {
        if (role !== 'parent' || selectedPeer) return Promise.reject(Error('Only in the parent app'));
        return queue(() => sticker.request(value));
      },
      cancelBuddy() { if (role === 'parent' && !selectedPeer) return queue(sticker.cancel); },
      decideRequest(id, allow, room) {
        if (typeof allow !== 'boolean') return Promise.reject(Error('Invalid decision'));
        return queue(() => role === 'cubby' ? sticker.decide(id, allow) : sendApproval(room, {request:id, allow}));
      },
      revokePhone(id, room) { return queue(() => sendApproval(room, {revoke:id})); },
      /* This page was asleep (a phone in a pocket): find out now who is still there. */
      wake() {
        transport.wake?.();
        for (const line of live.values()) if (role === 'parent') { line.asked = -Infinity; line.heard = Math.min(line.heard, clock() - PRESENT_MS + 10000); }
        return announce();
      },
      /* Another page on this device changed what is stored: pick it up and tell listeners. */
      refresh() { return queue(async () => { const before = raw; load(); if (raw !== before) { await rooms(); changed(); } }); },
      /* What the scanned code says: where to go, the code, and the relay when it is not the usual one. */
      pairingAddress(code) { return (options.companion || DEFAULT_COMPANION) + '#pair=' + code + (options.relay && options.relay !== DEFAULT_RELAY ? '&relay=' + encodeURIComponent(options.relay) : ''); },
      onChange(fn) { listeners.add(fn); return () => listeners.delete(fn); },
      /* Cubby: a fresh code for a phone to scan. Any earlier unscanned code stops working. */
      beginPairing(options) {
        return queue(async () => {
          load(); const code = crypto.newCode();
          state.pairings = state.pairings.filter(item => item.confirmed || item.sticker);
          state.pairings.push({room: await crypto.room(code), code, role: role === 'cubby' ? 'parent' : 'cubby', created: now(), ...(options?.keep ? {keep: true} : {})});
          save(); await rooms(); return code;
        });
      },
      /* The scanning side: join with the code it was shown. */
      acceptPairing(code, options) {
        return queue(async () => {
          if (!validCode(code)) throw Error('Invalid pairing code');
          load(); const room = await crypto.room(code);
          const known = pairing(room);
          if (!known) { state.pairings.push({room, code, role: role === 'parent' ? 'cubby' : 'parent', created: now(), ...(options?.keep ? {keep: true} : {})}); save(); await rooms(); }
          // The same code scanned again, this time from a new Cubby's first screen: let it wait as long.
          else if (options?.keep && !known.confirmed && !known.keep) { known.keep = true; known.created = now(); save(); }
          return room;
        });
      },
      /* Call a paired device something of your own, kept on this device only. Empty goes back to its own name. */
      renamePairing(id, label) {
        return queue(async () => {
          load(); const item = pairing(id); if (!item) throw Error('Unknown paired device');
          const clean = String(label || '').trim().slice(0, 40);
          if (clean) item.label = clean; else delete item.label;
          save();
        });
      },
      removePairing(id) { return queue(() => remove(id)).then(announce); },
      /* What a game (or its page on the phone) uses. */
      channel(game) {
        if (!GAME_ID.test(game)) throw Error('Invalid game id');
        return line(game);
      }
    };
    function line(game) {
        return {
          /* Held until each receiver has stored it. `to` is one paired device; without it, every paired grown-up. */
          send(body, target = {}) {
            const encoded = JSON.stringify(body);
            if (selectedPeer && !target.to) target = {...target, to: selectedPeer};
            if (encoded === undefined || encoder.encode(encoded).length > MAX_MESSAGE && !(target.to && most(target.to) > MAX_PLAIN)) throw Error('Too big to send: a message must be JSON under ' + MAX_MESSAGE + ' bytes');
            if (selectedPeer && target.to && target.to !== selectedPeer) throw Error('Not the selected Cubby');
            const to = target.to ? [target.to] : load().pairings.filter(item => item.confirmed && item.role === 'parent').map(item => item.room);
            if (target.to && !pairing(target.to)) throw Error('Unknown paired device');
            if (!target.to && role !== 'cubby') throw Error('Say which Cubby this is for');
            const player = target.player || (role === 'cubby' ? currentPlayer() : null) || null, id = crypto.newId() + crypto.newId();
            if (byteLength(packet({id, game, player, body})) > (target.to ? most(target.to) : MAX_PLAIN)) throw Error('Too big to send: a message must be JSON under ' + MAX_MESSAGE + ' bytes');
            const waiting = held();
            if (waiting.length + to.length > MAX_HELD) throw Error('Too many messages waiting');
            write(OUTBOX_KEY, [...waiting, ...to.map(room => ({id, to: room, game, player, body, at: now()}))]);
            for (const room of to) queue(() => flush(room, status(room)));
            changed(); return id;
          },
          onMessage(fn) {
            if (!handlers.has(game)) handlers.set(game, new Set());
            handlers.get(game).add(fn); queue(() => deliver(game));
            return () => handlers.get(game).delete(fn);
          },
          peers: () => confirmed().filter(item => !selectedPeer || item.room === selectedPeer).map(publicPairing),
          /* Who is playing, as the link tags messages. A game page's own localStorage is that
           * player's private copy, so games ask here rather than reading profiles themselves. */
          player: () => currentPlayer() || null,
          waiting: peer => held().filter(item => item.game === game && (!selectedPeer || item.to === selectedPeer) && (!peer || item.to === peer)).length,
          /* A secret both sides can work out with no connection, for this game and label. */
          key(peer, label) { if (selectedPeer && peer !== selectedPeer) return Promise.reject(Error('Not the selected Cubby')); const item = pairing(peer); if (!item) return Promise.reject(Error('Unknown paired device')); return crypto.appKey(item.code, game + ':' + String(label)); }
        };
    }
    /* Cubby's own settings: the grown-ups app sends a change, the hub applies it. A handler may
     * return a promise; the change counts as done, and the phone hears so, when it settles. */
    link.settings = line(SETTINGS);
    return link;
  }

  /* Transport for a page that can reach the relay itself: phones, desktop, the web hub.
   * Read with fetch rather than EventSource, which gives up for good on a 429 and hides
   * the heartbeats that tell a live line from a dead one. */
  const STALL_MS = 35000, SEND_MS = 10000, STEADY_MS = 60000;   // heartbeats come every 15 seconds
  function refused(reply) { const error = Error('Relay unavailable'); error.status = reply.status; error.retry = Number(reply.headers?.get?.('Retry-After')) || 0; return error; }
  function createBrowserTransport(options) {
    const relay = String(options.relay || '').replace(/\/+$/, ''), fetcher = options.fetch || globalThis.fetch.bind(globalThis);
    const wait = options.setTimeout || ((fn, ms) => setTimeout(fn, ms)), cancel = options.clearTimeout || (timer => clearTimeout(timer));
    const clock = options.clock || (() => globalThis.performance.now()), random = options.random || Math.random;
    const watched = new Map();
    let listener = () => {}, me = '', disposed = false;
    const emit = event => { try { listener(event); } catch (_) {} };
    const url = room => relay + '/' + room;
    async function read(room, entry) {
      const abort = entry.abort = new AbortController(), decoder = new TextDecoder(); let timer = null, text = '', opened = false;
      const alive = () => { entry.at = clock(); cancel(timer); timer = wait(() => abort.abort(), STALL_MS); };
      try {
        alive();
        const reply = await fetcher(url(room), {cache: 'no-store', signal: abort.signal});
        if (!reply.ok) throw refused(reply);
        const reader = reply.body.getReader();
        for (;;) {
          const {done, value} = await reader.read();
          if (done || watched.get(room) !== entry) return;
          alive();
          if (!opened) { opened = true; emit({type: 'open', room}); }
          const lines = (text + decoder.decode(value, {stream: true})).split('\n'); text = lines.pop();
          if (text.length > 65536) throw Error('Not a relay');
          for (const line of lines) if (line.startsWith('data:')) {
            const post = line.slice(5).trim(), dot = post.indexOf('.');
            if (dot > 0 && post.slice(0, dot) !== me) emit({type: 'message', room, data: post.slice(dot + 1)});
          }
        }
      } finally { cancel(timer); abort.abort(); if (opened && watched.get(room) === entry) emit({type: 'close', room}); }
    }
    async function listen(room, entry) {
      let fails = 0;
      while (!disposed && watched.get(room) === entry) {
        const began = clock(); let error = {};
        try { await read(room, entry); } catch (reason) { error = reason || {}; }
        if (disposed || watched.get(room) !== entry) return;
        // The relay ends every connection after five minutes: come straight back. Anything else, ever slower,
        // but no network at all is only this device's trouble, so notice quickly when it returns.
        fails = clock() - began > STEADY_MS ? 0 : fails + 1;
        const slow = Math.min(error.status ? 60000 : 15000, 2000 * 2 ** Math.min(fails - 1, 10));
        const pause = fails ? Math.max((error.retry || 0) * 1000, slow) * (1 + random() / 4) : 200 + random() * 800;
        await new Promise(done => { const timer = wait(done, pause); entry.refused = !!error.status; entry.go = () => { cancel(timer); done(); }; });
        entry.go = null;
      }
    }
    return {
      on(fn) { listener = fn; },
      async setRooms(id, list) {
        me = id;
        for (const [room, entry] of watched) if (!list.includes(room)) { watched.delete(room); entry.abort?.abort(); entry.go?.(); }
        for (const room of list) if (!watched.has(room)) { const entry = {abort: null, go: null, refused: false, at: clock()}; watched.set(room, entry); listen(room, entry); }
      },
      // Plain text needs no preflight, which would count against the relay's limits.
      async send(room, data) {
        const abort = new AbortController(), timer = wait(() => abort.abort(), SEND_MS);
        try { const reply = await fetcher(url(room), {method: 'POST', body: me + '.' + data, signal: abort.signal}); if (!reply.ok) throw refused(reply); }
        finally { cancel(timer); }
      },
      // Back from sleep: a line with no heartbeat lately is likely dead, and one waiting to try again need not,
      // unless the relay asked it to.
      wake() { for (const entry of watched.values()) { if (entry.go) { if (!entry.refused) entry.go(); } else if (clock() - entry.at > 20000) entry.abort?.abort(); } },
      async dispose() { disposed = true; const entries = [...watched.values()]; watched.clear(); for (const entry of entries) { entry.abort?.abort(); entry.go?.(); } }
    };
  }

  /* Transport for a host whose server holds the connection (the handheld). The
   * server keeps it across page changes; each page picks up where the last left off. */
  function createHostTransport(options) {
    const fetcher = options.fetch || globalThis.fetch.bind(globalThis), storage = options.storage, wait = options.setTimeout || ((fn, ms) => setTimeout(fn, ms));
    const relay = options.relay || '', abort = new AbortController();
    let listener = () => {}, disposed = false, running = false;
    async function post(path, body) {
      const reply = await fetcher('/api/link/' + path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
      const answer = await reply.json().catch(() => ({}));
      if (!reply.ok) throw Object.assign(Error('Link unavailable'), {status: answer.status, retry: answer.retry});
      return answer;
    }
    async function events() {
      let cursor = {boot: '', seq: 0};
      try { cursor = JSON.parse(storage.getItem(CURSOR_KEY)) || cursor; } catch (_) {}
      while (!disposed) {
        try {
          const reply = await fetcher('/api/link/events?boot=' + encodeURIComponent(cursor.boot) + '&after=' + cursor.seq, {cache: 'no-store', signal: abort.signal});
          if (!reply.ok) throw Error('Link unavailable');
          const body = await reply.json();
          for (const event of body.events) await listener(event);
          cursor = {boot: body.boot, seq: body.seq};
          try { storage.setItem(CURSOR_KEY, JSON.stringify(cursor)); } catch (_) {}
        } catch (_) { if (!disposed) await new Promise(done => wait(done, 2000)); }
      }
    }
    return {
      on(fn) { listener = fn; },
      async setRooms(id, list) {
        const reply = await post('rooms', {me: id, rooms: list, relay});
        // The server kept its connections while the page changed: tell this page where things stand.
        // Not awaited: the caller may be the very job these would queue behind.
        for (const [room, now] of Object.entries(reply.rooms || {})) if (now.open) listener({type: 'open', room, heard: now.heard ?? null});
        if (!running) { running = true; events(); }
      },
      send: (room, data) => post('send', {room, data}),
      async dispose() { disposed = true; abort.abort(); }
    };
  }

  /* In a page: find what this host can do and offer one link. Hosts set
   * window.CubbyLinkOptions = {role, relay, describe} before this script. */
  function install(win) {
    if (!win.document || !win.location) return null;
    const options = win.CubbyLinkOptions || {};
    let storage; try { storage = win.localStorage; } catch (_) { return null; }
    if (!storage || !win.crypto?.subtle) return null;
    const session = (() => { try { return win.sessionStorage; } catch (_) { return null; } })();
    // A copy from a second feed is served under its key (the id, '~', the feed's mark): the game is still its own id.
    const match = /^\/(?:games|__cubby_games__)\/([a-z0-9][a-z0-9-]{0,79})(?:~[a-f0-9]{12})?\//.exec(win.location.pathname), game = options.game || (match && match[1]) || null;
    const role = options.role === 'parent' ? 'parent' : 'cubby';
    const player = () => { try { return role === 'cubby' && win.HandheldProfiles ? win.HandheldProfiles.current({storage, session}) : null; } catch (_) { return null; } };
    const describe = options.describe || (() => {
      // A phone's own name, set in Cubby's grown-ups app, holds for every page that speaks for it.
      if (role === 'parent') {
        let own = null; try { own = storage.getItem(prefix(role) + 'name'); } catch (_) {}
        const agent = String(win.navigator?.userAgent || ''), kind = /iPhone/.test(agent) ? 'iPhone' : /iPad/.test(agent) ? 'iPad' : /Android/.test(agent) ? 'Android phone' : 'Phone';
        return {name: own || options.name || kind};
      }
      // A Cubby's own name, set by a grown-up from a paired phone (platform.setDeviceName).
      let own = ''; try { own = String(storage.getItem('cubby:name:v1') || '').replace(/\s+/g, ' ').trim().slice(0, 40); } catch (_) {}
      if (!win.HandheldProfiles) return {name: options.name || own || 'Cubby'};
      const registry = win.HandheldProfiles.readRegistry(storage);
      return {name: options.name || own || 'Cubby', players: registry.profiles.map(p => ({id: p.id, name: p.name || win.HandheldProfiles.ANIMAL_NAMES[p.avatar] || '', avatar: p.avatar}))};
    });
    let relay = options.relay || DEFAULT_RELAY; try { relay = storage.getItem(prefix(role) + 'relay') || relay; } catch (_) {}
    const ready = (async () => {
      let transport = options.transport, serial = options.serial;
      if (!transport && role === 'cubby' && /^https?:$/.test(win.location.protocol)) {
        try {
          const reply = await win.fetch('/api/link', {cache: 'no-store'}), host = reply.ok && await reply.json();
          if (host.available) { serial = host.serial; transport = createHostTransport({storage, relay, fetch: win.fetch.bind(win)}); }
        } catch (_) {}
      }
      if (!transport && win.fetch && relay) transport = createBrowserTransport({relay, fetch: win.fetch.bind(win)});
      if (!transport) return null;
      let companion = options.companion || DEFAULT_COMPANION; try { companion = storage.getItem(prefix(role) + 'companion') || companion; } catch (_) {}
      // A game page opened from a Cubby card is scoped to that exact pairing.
      // Even an invalid/stale selection stays scoped, never showing the other Cubbies.
      const parentGame = role === 'parent' && /^\/parents\/[a-z0-9-]+\//.test(win.location.pathname);
      const query = new URLSearchParams(win.location.search || '');
      const peer = parentGame && query.has('cubby') ? query.get('cubby') || 'invalid' : null;
      const gamePage = !!(game || parentGame);
      const link = createLink({role, storage, transport, crypto: win.crypto, describe, player, relay, companion, peer, serial, gamePage});
      await link.start();
      // A phone's page sleeps in a pocket and comes back with a dead connection.
      win.document.addEventListener?.('visibilitychange', () => { if (win.document.visibilityState === 'visible') link.wake(); });
      for (const back of ['pageshow', 'online']) win.addEventListener?.(back, () => link.wake());
      win.addEventListener?.('pagehide', event => { if (!event.persisted) link.stop(); });
      win.addEventListener?.('storage', event => { if (!event.key || event.key.startsWith(prefix(role))) link.refresh(); });
      // Keep owner operations in the hub and the parent dashboard. The
      // underlying transport can still answer the owner while a game is up.
      if (gamePage) return {role, channel:link.channel, pairings:link.pairings, onChange:link.onChange,
        wake:link.wake, refresh:link.refresh, announce:link.announce, stop:link.stop};
      return link;
    })().catch(() => null);
    return {
      game, role,
      /* Resolves to the link, or null on a host that cannot make one. Never show a dead control. */
      ready,
      /* A game's own channel: `const line = await CubbyLink.channel()`; null when unavailable. */
      async channel(id) { const link = await ready; return link ? link.channel(id || game) : null; }
    };
  }

  return {createLink, createBrowserTransport, createHostTransport, createCrypto, install, validCode, validateCompanion, storagePrefix: prefix, fitHello, DEFAULT_RELAY, MAX_MESSAGE, MAX_PLAIN, MAX_HELLO};
});
