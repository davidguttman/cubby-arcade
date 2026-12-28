// A live game has no account and never touches Cubby's parent link.
// BounceByte copies one POST to the current SSE listeners, including us.
// The digits find a lobby; they are not the encryption key or proof of identity.
import { watch } from './friend-presence.js';

const BASE = 'https://bouncebyte.dev/';
const INVITE = 600000, JOIN = 30000, BATCH = 16;
const utf8 = new TextEncoder(), text = new TextDecoder();
const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
const encode = bytes => btoa(String.fromCharCode(...new Uint8Array(bytes)));
const decode = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const curve = {name: 'ECDH', namedCurve: 'P-256'};

function digits() {
  let n;
  do n = crypto.getRandomValues(new Uint32Array(1))[0]; while (n >= 4294000000);
  return String(n % 1000000).padStart(6, '0');
}

// Fresh Web Crypto keys per invitation. Only the two public points are
// exchanged in the lobby. Separate keys for each direction also reject echoes.
async function session(game, pair, me, peer, host, code) {
  const {subtle} = crypto;
  const pub = await subtle.importKey('raw', decode(peer), curve, false, []);
  const shared = await subtle.deriveBits({name: 'ECDH', public: pub}, pair.privateKey, 256);
  const info = game + '-v1:' + (host ? me + peer : peer + me);
  const room = await channel(shared, code, info, host);
  return {...room, peer};
}

// The final 32 bytes are for remembering the friend, independent of this
// session's room and traffic keys. Presence and each rematch have distinct
// contexts. Rematches still negotiate fresh ECDH keys for actual commands.
async function channel(material, salt, context, host) {
  const {subtle} = crypto;
  const key = await subtle.importKey('raw', material, 'HKDF', false, ['deriveBits']);
  const bytes = new Uint8Array(await subtle.deriveBits(
    {name: 'HKDF', hash: 'SHA-256', salt: utf8.encode(salt), info: utf8.encode(context)}, key, 896));
  const aes = (i, usage) => subtle.importKey('raw', bytes.slice(i, i + 32), 'AES-GCM', false, [usage]);
  const outgoing = await aes(host ? 16 : 48, 'encrypt'), incoming = await aes(host ? 48 : 16, 'decrypt');
  return {
    room: BASE + hex(bytes.slice(0, 16)), secret: hex(bytes.slice(80)),
    async seal(frame) {
      const iv = crypto.getRandomValues(new Uint8Array(12));
      const data = await subtle.encrypt({name: 'AES-GCM', iv}, outgoing, utf8.encode(JSON.stringify(frame)));
      return (host ? 'h.' : 'g.') + encode(iv) + encode(data);
    },
    async open(data) {
      const iv = decode(data.slice(2, 18));
      const plain = await subtle.decrypt({name: 'AES-GCM', iv}, incoming, decode(data.slice(18)));
      return JSON.parse(text.decode(plain));
    }
  };
}

const request = {credentials: 'omit', referrerPolicy: 'no-referrer'};
function check(response) {
  if (!response.ok) throw Number(response.headers.get('Retry-After')) * 1000 || 1000;
}
async function post(url, body, signal, keepalive = false) {
  const response = await fetch(url, {...request, method: 'POST', body, signal, keepalive});
  check(response);
  await response.body?.cancel();
}

async function friendRoom(game, friend, host, context) {
  if (typeof friend !== 'string' || !/^[0-9a-f]{64}$/.test(friend)) throw Error('Invalid friend');
  return channel(utf8.encode(friend), game + '-friends-v1', context, host);
}
export function watchFriends(game, options) {
  return watch(options, {friendRoom:friendRoom.bind(null,game), read, post});
}

async function read(url, source, opened, receive) {
  const decoder = new TextDecoder(), signal = source.abort.signal;
  let partial = '';
  try {
    const response = await fetch(url, {...request, cache: 'no-store', signal});
    check(response);
    const reader = response.body.getReader();
    while (!signal.aborted) {
      const {done, value} = await reader.read();
      if (done || signal.aborted) break;
      source.last = Date.now();
      if (!source.open) { source.open = true; opened(); }
      const lines = (partial + decoder.decode(value, {stream: true})).split('\n');
      partial = lines.pop();
      if (partial.length > 32768) break;
      for (const line of lines) {
        if (signal.aborted) return;
        if (line.startsWith('data:') && line.length <= 16400) {
          try { await receive(line.slice(5).trim()); } catch { /* Ignore malformed or unauthenticated traffic. */ }
        }
      }
    }
  } finally { source.abort.abort(); }
}

export function connect(game, {code, friend, ticket, asHost, onCode, onReady, onMessage, onStatus}) {
  const direct = friend !== undefined || ticket !== undefined || asHost !== undefined;
  const host = direct ? asHost : code === undefined, queue = [];
  let privateLobby;
  let pair, me, lobby, link, stream, sending, busy, goodbye;
  let closed = false, ready = false, showing = false, status;
  let expires = Date.now() + JOIN, showAt = Infinity, reserved = 0;
  let next = 0, allowed = 0, failures = 0, heard = 0, sendAt = 0;
  let sent = 0, received = 0, serial = 0, latest = 0;

  function notify(value) {
    if (status !== value) { status = value; onStatus?.(value); }
  }
  function stop(reason) {
    if (closed) return;
    closed = true;
    clearInterval(timer);
    stream?.abort.abort();
    sending?.abort();
    if (reason) notify(reason);
    else if (ready) {
      // Best effort: a lost goodbye is an outage, not a fabricated resignation.
      const url = link.room;
      goodbye = packet(true).then(body => post(url, body, undefined, true)).catch(() => {});
    }
    queue.length = 0;
  }
  function expired() {
    if (!ready && Date.now() >= expires) stop(showing ? 'expired' : 'failed');
    return closed;
  }
  function switchRoom() {
    stream?.abort.abort();
    stream = null;
    busy = null;
    next = 0;
  }
  async function invite() {
    switchRoom();
    lobby = null;
    showAt = Infinity;
    if (host) code = digits();
    if (typeof code !== 'string' || !/^\d{6}$/.test(code)) return stop('failed');
    const digest = await crypto.subtle.digest('SHA-256', utf8.encode(game + '-v1:' + code));
    lobby = BASE + hex(new Uint8Array(digest, 0, 16));
  }
  async function handshake(line, source) {
    if (privateLobby) {
      if (!line.startsWith(host ? 'g.' : 'h.') || line.length > 512) return;
      line = await privateLobby.open(line);
      if (source !== stream || expired() || typeof line !== 'string') return;
    }
    if (line.length > 200) return;
    const [type, key, address] = line.split('.');
    if (!/^B[A-Za-z0-9+/]{86}=$/.test(key)) return; // raw, uncompressed P-256 point
    if (!direct && host && type === 'probe' && key !== me) {
      if (showing) { busy = key; next = 0; }
      else await invite();
      return;
    }
    if (!direct && host && !showing && type === 'busy' && key === me) return invite();
    if (host ? (!showing || type !== 'join') : (type !== 'accept' || address !== me)) return;
    const nextLink = await session(game, pair, me, key, host, direct ? ticket : code);
    if (source !== stream || expired()) return;
    // Reserve the seat for exactly this guest. The host keeps repeating its
    // public acceptance until the guest answers on the private channel.
    link = nextLink;
    reserved = Date.now();
    if (!host) expires = reserved + JOIN; // a late acceptance still needs a private handshake
    switchRoom();
  }

  // A packet carries the oldest unacknowledged prefix and the count received
  // from the other side. Overlap is normal after a lost ACK or SSE rollover.
  function packet(bye = false) {
    return link.seal({id: ++serial, start: sent - queue.length, ack: received, items: queue.slice(0, BATCH), bye});
  }
  async function receive(line, source) {
    if (expired()) return;
    if (!link) return handshake(line, source);
    if (!line.startsWith(host ? 'g.' : 'h.')) return;
    const f = await link.open(line);
    if (source !== stream || expired() || !Number.isSafeInteger(f.id) || f.id <= latest ||
        !Number.isSafeInteger(f.start) || f.start < 0 || f.start > received ||
        !Number.isSafeInteger(f.ack) || f.ack < sent - queue.length || f.ack > sent ||
        !Array.isArray(f.items) || f.items.length > BATCH) return;
    latest = f.id;
    heard = Date.now();
    const acked = f.ack - (sent - queue.length);
    queue.splice(0, acked);
    if (!ready || status !== 'online' || f.items.length || (acked && queue.length)) next = 0;
    notify('online');
    if (!ready && !closed) { ready = true; onReady?.(friend ?? link.secret); }
    for (let i = received - f.start; i < f.items.length && !closed; i++) {
      received++;
      onMessage?.(f.items[i]);
    }
    if (f.bye === true) stop('closed');
  }

  function backoff(error) {
    const ms = Math.min(30000, 1000 * 2 ** Math.min(failures++, 5));
    allowed = Date.now() + Math.max(ms, Number(error) || 0);
  }
  async function listen(url) {
    const source = stream = {abort: new AbortController(), last: Date.now(), open: false};
    const began = Date.now();
    let error;
    try {
      await read(url, source, () => { next = 0; }, line => receive(line, source));
    } catch (e) { error = e; }
    finally {
      if (source === stream && !closed) {
        stream = null;
        // Every SSE stream expires after five minutes, even on a good link.
        if (error || Date.now() - began < 60000) backoff(error);
      }
    }
  }
  async function publish() {
    const abort = sending = new AbortController(), source = stream;
    sendAt = Date.now();
    let url = lobby, body;
    next = sendAt + 2000;
    try {
      if (link && (ready || !host)) {
        url = link.room;
        next = sendAt + (queue.length || !ready ? 1600 : 12000);
        body = await packet();
      } else if (link) body = 'accept.' + me + '.' + link.peer;
      else if (!host) body = 'join.' + me;
      else if (busy) { body = 'busy.' + busy; busy = null; }
      else body = 'probe.' + me;
      if (privateLobby && url === lobby) body = await privateLobby.seal(body);
      if (source !== stream || expired()) return;
      await post(url, body, abort.signal);
      failures = 0;
      if (source === stream && host && !showing) showAt = Date.now() + 1200;
    } catch (error) {
      if (source === stream && !closed) { backoff(error); next = 0; }
    } finally { sending = null; }
  }
  function tick() {
    if (expired() || !lobby) return;
    const now = Date.now();
    if (ready && now - heard >= 35000) notify('offline');
    if (host && link && !ready && now - reserved >= JOIN) { link = null; switchRoom(); }
    if (stream && now - stream.last >= 35000) stream.abort.abort();
    if (sending && now - sendAt >= 10000) sending.abort();
    if (host && !showing && stream?.open && now >= showAt) {
      showing = true;
      expires = now + INVITE;
      onCode?.(code, expires);
    }
    if (closed || now < allowed || sending) return;
    // Two devices sharing a home: at most two requests per second each.
    if (!stream) { allowed = now + 550; listen(link ? link.room : lobby); }
    else if (stream.open && now >= next && (!host || !showing || link || busy)) {
      allowed = now + 550;
      publish();
    }
  }
  const timer = setInterval(tick, 100);
  (async () => {
    notify('waiting');
    pair = await crypto.subtle.generateKey(curve, false, ['deriveBits']);
    me = encode(await crypto.subtle.exportKey('raw', pair.publicKey));
    if (closed) return;
    if (!direct) return invite();
    if (code !== undefined || typeof asHost !== 'boolean' || typeof ticket !== 'string' ||
        !/^[0-9a-f]{32}$/.test(ticket)) return stop('failed');
    privateLobby = await friendRoom(game, friend, host, 'rematch:' + ticket);
    lobby = privateLobby.room;
    if (host) {
      showing = true;
      expires = Date.now() + INVITE;
    }
  })().catch(() => stop('failed'));
  return {
    send(body) {
      if (!ready || closed || queue.length >= 64) return false;
      try {
        const json = JSON.stringify(body);
        if (utf8.encode(json).length > 512) return false;
        queue.push(JSON.parse(json));
      } catch { return false; }
      sent++;
      next = 0;
      return true;
    },
    close() { stop(); return goodbye; }
  };
}
