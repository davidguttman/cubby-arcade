/* A single report, in memory, for one reader. No pairings, storage or outgoing queue.
 * This page owns the connection, not the handheld's always-on phone transport. */
'use strict';
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory;
  else root.openDiagnosticLink = factory;
})(globalThis, function openDiagnosticLink({api, crypto, fetch, snapshot, display,
                                           clock = Date.now, visible = () => !document.hidden}) {
  const box = api.createCrypto(crypto);
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  const code = Array.from(box.random(20), byte => alphabet[byte & 31]).join('');
  const key = btoa('cubby-diagnostics-v1:' + code);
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

  async function message(blob) {
    if (!active() || received || !blob || blob.length > 512) return;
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
  box.room(key).then(name => {
    room = name;
    if (active()) return line.setRooms(box.newId(), [room]);
  }).catch(() => close('failed'));
  return close;
});
