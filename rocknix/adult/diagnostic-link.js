/* A single report, in memory, for one reader. No pairings, storage or outgoing queue.
 * This page owns the connection, not the handheld's always-on phone transport. */
'use strict';
(function (root, factory) {
  // Only the public verification key ships. The support signer is separate from release signing.
  const supportKey = 'BI-GU7sBHdx28xn4SXO8_1iRf38LvXsY9xWTnaK4BTQe1DhoKwMu1IbkIOEU04dUZ2coT87FkoUdHgc7XokU8xg';
  if (typeof module === 'object' && module.exports)
    module.exports = options => factory(options, require('./diagnostic-words.js'), options.supportKey || supportKey);
  else root.openDiagnosticLink = options => factory(options, root.diagnosticWords, supportKey);
})(globalThis, function openDiagnosticLink({api, crypto, fetch, snapshot, display,
                                           clock = () => performance.now(), visible = () => !document.hidden}, words, supportKey) {
  const box = api.createCrypto(crypto);
  const code = words(box.random);
  const context = 'cubby-diagnostics-v2:' + code;
  const encode = bytes => btoa(String.fromCharCode(...bytes)).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '');
  const decode = text => Uint8Array.from(atob(text.replaceAll('-', '+').replaceAll('_', '/')), c => c.charCodeAt(0));
  const deadline = clock() + 300000;
  const posts = new Set();
  let closed = false, received = false, sending = false, room, id, receipt, sealed, retryAt = 0;
  const line = api.createBrowserTransport({
    relay: api.DEFAULT_RELAY,
    async fetch(url, options) {
      if (!active()) throw Error();
      const init = {...options, credentials: 'omit', redirect: 'error', referrerPolicy: 'no-referrer'};
      if (options.method !== 'POST') {
        try {
          const response = await fetch(url, init);
          if (!response.ok) show('retry');
          return response;
        } catch (error) {
          show('retry');
          throw error;
        }
      }
      // Cancel a POST as well as the event stream on Back, opt-out or expiry.
      const abort = new AbortController(), stop = () => abort.abort();
      posts.add(abort);
      options.signal.addEventListener('abort', stop);
      try { return await fetch(url, {...init, signal: abort.signal}); }
      finally { posts.delete(abort); options.signal.removeEventListener('abort', stop); }
    }
  });

  function close(reason) {
    if (closed) return;
    closed = true;
    clearTimeout(expiry);
    for (const post of posts) post.abort();
    line.dispose();
    if (reason && !received) display(reason);
  }
  function active() {
    if (!closed && (!visible() || clock() >= deadline)) close('expired');
    return !closed;
  }
  function show(state) {
    if (active() && !received) display(state, code, deadline);
  }
  const expiry = setTimeout(() => close('expired'), 300000);

  // The words locate a session, not its encryption key. Only a signed reader
  // can start an exchange, and even a repeat of its hello must prove possession
  // of the ephemeral key with a fresh encrypted get before we read any logs.
  let hello, offer, key, negotiating = false, offerAt = 0;
  async function handshake(blob) {
    if (id || negotiating || clock() < offerAt || (hello && hello !== blob)) return;
    const parts = /^R\.([\w-]{87})\.([\w-]{86})$/.exec(blob);
    if (!parts) return;
    negotiating = true;
    try {
      if (!hello) {
        const peer = decode(parts[1]);
        const signed = new Uint8Array([...new TextEncoder().encode(context + ':'), ...peer]);
        const subtle = crypto.subtle;
        const signer = await subtle.importKey('raw', decode(supportKey), {name:'ECDSA', namedCurve:'P-256'}, false, ['verify']);
        if (!await subtle.verify({name:'ECDSA', hash:'SHA-256'}, signer, decode(parts[2]), signed)) return;
        const algorithm = {name:'ECDH', namedCurve:'P-256'};
        const reader = await subtle.importKey('raw', peer, algorithm, false, []);
        const pair = await subtle.generateKey(algorithm, false, ['deriveBits']);
        const pub = new Uint8Array(await subtle.exportKey('raw', pair.publicKey));
        const shared = new Uint8Array(await subtle.deriveBits({name:'ECDH', public:reader}, pair.privateKey, 256));
        if (!active()) return;
        key = encode([...signed, ...pub, ...shared]);
        hello = blob;
        offer = 'D.' + encode(pub);
      }
      offerAt = clock() + 1500;
      await line.send(room, offer);
    } catch (error) {
      if (!hello) throw error;
      offerAt = clock() + Math.max(2000, (error?.retry || 0) * 1000);
      show('retry');
    } finally { negotiating = false; }
  }

  async function message(blob) {
    if (!active() || received || !blob || blob.length > 512) return;
    if (blob.startsWith('R.')) return handshake(blob);
    if (!key) return;
    let request;
    try { request = await box.open(key, blob); } catch { return; }
    if (!active() || received || typeof request?.id !== 'string' || !/^[0-9a-f]{16}$/.test(request.id)) return;
    if (id && id !== request.id) return;
    if (request.type === 'ack' && sealed && request.receipt === receipt) {
      received = true;
      display('sent');
      try {
        const done = await box.seal(key, {type: 'done', id});
        if (active()) await line.send(room, done);
      } catch { /* The reader already confirmed receipt. */ }
      finally { close(); }
      return;
    }
    if (request.type !== 'get' || sending || clock() < retryAt) return;
    id = request.id;
    sending = true;
    show('sending');
    try {
      // A retry can only repeat the very same ciphertext, never fetch newer events.
      if (!sealed) {
        const report = await snapshot();
        if (!active()) return;
        receipt = box.newId();
        sealed = await box.seal(key, {type: 'report', id, receipt, snapshot: report});
      }
      if (!active()) return;
      retryAt = clock() + 1500;
      await line.send(room, sealed);
      show('waiting');
    } catch (error) {
      if (!sealed) close('failed');
      else {
        retryAt = clock() + Math.max(2000, (error?.retry || 0) * 1000);
        show('retry');
      }
    } finally { sending = false; }
  }

  line.on(event => {
    if (event.type === 'message') return message(event.data).catch(() => close('failed'));
    if (event.type === 'open') show(id ? 'waiting' : 'ready');
    if (event.type === 'close') show('retry');
  });
  show('connecting');
  box.room(btoa(context)).then(name => {
    room = name;
    if (active()) return line.setRooms(box.newId(), [room]);
  }).catch(() => close('failed'));
  return close;
});
