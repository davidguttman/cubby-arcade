/* Decoded-sound memory for games: a game's sounds through one cache that keeps only what it is using. */
// Why: a decoded sound is raw samples, about 0.38 MB a second at 48 kHz stereo, some twenty times its MP3. The RG34XXSP
// has 1 GB and no swap. Games that decoded every tune once and kept it ran it out of memory, and the whole device froze
// for seconds (Owl, Trail Mix and Fox Barrister: 6 to 82 s). This cache keeps a file's compressed bytes (small) and its
// decoded samples only while they are wanted:
//   get(url)        the decoded sound, as a promise (null if it cannot be had); decoded once while it stays cached
//   keep(urls)      everything not named here (and not pinned) is let go at once: say what this moment can play
//   pin(url)        always kept (short effects); unpin(url) undoes it
//   prefetch(url)   fetch the compressed bytes now so a later get only decodes
//   clear()         let every decoded sound go (leaving the page, a long pause)
//   stats()         { decodedBytes, decodedSeconds, entries, budgetBytes }
// Anything not kept or pinned is also let go, oldest use first, once decoded sound passes budgetBytes (default 48 MB, about
// two minutes of stereo music). A sound playing holds its own buffer, so letting it go here never cuts it off. Hold no
// AudioBuffer anywhere else for longer than a play: ask get() each time, or the memory can never come back.
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.HandheldAudioCache = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';
  const MB = 1024 * 1024;
  function createAudioCache(context, options = {}) {
    if (!context || typeof context.decodeAudioData !== 'function') throw Error('createAudioCache needs an AudioContext');
    const budget = options.budgetBytes ?? 48 * MB;
    const load = options.fetch || (url => globalThis.fetch(url).then(r => (r.ok ? r.arrayBuffer() : null)));
    const entries = new Map(); // url -> { bytes, bytesP, decoded, decodedP, size, seconds, used }
    const pinned = new Set(); let kept = new Set(); let clock = 0;
    const entry = url => { let e = entries.get(url); if (!e) { e = { bytes: null, bytesP: null, decoded: null, decodedP: null, size: 0, seconds: 0, used: 0 }; entries.set(url, e); } return e; };
    const sizeOf = b => b.length * b.numberOfChannels * 4;
    function fetchBytes(url) {
      const e = entry(url);
      if (e.bytes) return Promise.resolve(e.bytes);
      return (e.bytesP ??= Promise.resolve().then(() => load(url)).then(b => { e.bytesP = null; if (b) e.bytes = b; return b; }, () => { e.bytesP = null; return null; }));
    }
    function drop(url, e) { e.decoded = null; e.decodedP = null; e.size = 0; e.seconds = 0; if (!e.bytes && !e.bytesP) entries.delete(url); }
    const held = url => pinned.has(url) || kept.has(url);
    function trim() {
      let total = 0; for (const e of entries.values()) total += e.size;
      if (total <= budget) return;
      const loose = [...entries].filter(([url, e]) => e.decoded && !held(url)).sort((a, b) => a[1].used - b[1].used);
      for (const [url, e] of loose) { if (total <= budget) break; total -= e.size; drop(url, e); }
    }
    function get(url) {
      const e = entry(url); e.used = ++clock;
      if (e.decoded) return Promise.resolve(e.decoded);
      if (e.decodedP) return e.decodedP;
      const p = e.decodedP = fetchBytes(url).then(bytes => {
        if (!bytes) return null;
        // decodeAudioData takes the bytes away (detaches them): decode a copy and keep the small compressed original.
        return Promise.resolve(context.decodeAudioData(bytes.slice(0))).catch(() => null);
      }).then(buffer => {
        if (e.decodedP !== p) return buffer; // let go (keep/clear) while it was decoding: hand it over, keep nothing
        e.decodedP = null; if (!buffer) return null;
        e.decoded = buffer; e.size = sizeOf(buffer); e.seconds = buffer.duration || 0; trim(); return buffer;
      });
      return p;
    }
    function keep(urls) {
      kept = new Set((urls || []).filter(Boolean));
      for (const [url, e] of [...entries]) if ((e.decoded || e.decodedP) && !held(url)) drop(url, e);
    }
    return {
      get, keep,
      pin(url) { pinned.add(url); },
      unpin(url) { pinned.delete(url); trim(); },
      prefetch(url) { return fetchBytes(url).then(b => !!b); },
      has(url) { return !!entries.get(url)?.decoded; },
      clear() { kept = new Set(); for (const [url, e] of [...entries]) drop(url, e); },
      stats() { let decodedBytes = 0, decodedSeconds = 0, n = 0; for (const e of entries.values()) if (e.decoded) { decodedBytes += e.size; decodedSeconds += e.seconds; n++; } return { decodedBytes, decodedSeconds, entries: n, budgetBytes: budget }; }
    };
  }
  return { createAudioCache };
});
