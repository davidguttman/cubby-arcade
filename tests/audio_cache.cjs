const test = require('node:test'), assert = require('node:assert/strict');
const { createAudioCache } = require('../runtime/core/audio-cache.js');
const MB = 1024 * 1024;
// a stand-in sound card: the "file" is a number of seconds; decoding makes a buffer that size at 48 kHz stereo
function harness(budgetBytes) {
  const fetched = [], decoded = [];
  const context = { decodeAudioData(bytes) { const s = new Uint8Array(bytes)[0]; decoded.push(s); return Promise.resolve({ length: s * 48000, numberOfChannels: 2, duration: s }); } };
  const cache = createAudioCache(context, { budgetBytes, fetch: url => { fetched.push(url); return Promise.resolve(new Uint8Array([+url.split('-')[1]]).buffer); } });
  return { cache, fetched, decoded };
}
test('decodes once and keeps the compressed bytes after letting the samples go', async () => {
  const h = harness();
  const a = await h.cache.get('tune-30'), b = await h.cache.get('tune-30');
  assert.equal(a, b); assert.deepEqual(h.decoded, [30]);
  h.cache.keep([]); assert.equal(h.cache.has('tune-30'), false);
  await h.cache.get('tune-30'); assert.deepEqual(h.fetched, ['tune-30']); assert.deepEqual(h.decoded, [30, 30]);
});
test('keep lets everything else go at once, pins stay', async () => {
  const h = harness();
  await h.cache.get('map-60'); await h.cache.get('rival-60'); await h.cache.get('splat-1'); h.cache.pin('splat-1');
  h.cache.keep(['map-60']);
  assert.equal(h.cache.has('map-60'), true); assert.equal(h.cache.has('rival-60'), false); assert.equal(h.cache.has('splat-1'), true);
  assert.equal(h.cache.stats().decodedSeconds, 61);
});
test('over budget, the oldest unkept sound goes first; kept ones never', async () => {
  const h = harness(30 * MB); // ~81 s of stereo
  await h.cache.get('a-40'); await h.cache.get('b-40'); h.cache.keep(['a-40', 'b-40']); await h.cache.get('c-40');
  // a and b are kept; c is the only one that may go, and over budget it does
  assert.equal(h.cache.has('a-40'), true); assert.equal(h.cache.has('b-40'), true); assert.equal(h.cache.has('c-40'), false);
  h.cache.keep([]); await h.cache.get('a-40'); await h.cache.get('b-40'); await h.cache.get('c-40');
  assert.equal(h.cache.has('a-40'), false); assert.ok(h.cache.stats().decodedBytes <= 30 * MB);
});
test('a sound let go while decoding is handed over but not kept', async () => {
  const h = harness();
  const p = h.cache.get('t-20'); h.cache.keep([]);
  assert.equal((await p).duration, 20); assert.equal(h.cache.has('t-20'), false);
});
test('a missing file is null, and clear empties everything', async () => {
  const context = { decodeAudioData: () => Promise.reject(Error('bad')) };
  const cache = createAudioCache(context, { fetch: () => Promise.resolve(null) });
  assert.equal(await cache.get('x'), null); cache.clear(); assert.equal(cache.stats().entries, 0);
});
