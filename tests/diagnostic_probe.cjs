const test = require('node:test'), assert = require('node:assert/strict');
const vm = require('node:vm'), fs = require('node:fs');
const source = fs.readFileSync('rocknix/adult/diagnostic-probe.js', 'utf8');
const flush = () => new Promise(resolve => setImmediate(resolve));

function fixture({token = 'session', reply = () => Promise.resolve({ok: true}), weak = true} = {}) {
  let time = 0, next;
  const win = new EventTarget(), requests = [], timers = [];
  class Native extends EventTarget {
    constructor(options) {
      super();
      if (options?.bad) throw new TypeError('bad audio options');
      this.options = options;
      this.currentTime = 0;
      this.state = 'running';
    }
    change(state) { this.state = state; this.dispatchEvent(new Event('statechange')); }
    resume() { assert.fail('probe must not resume audio'); }
    suspend() { assert.fail('probe must not suspend audio'); }
  }
  Object.assign(win, {
    window: win, document: Object.assign(new EventTarget(), {hidden: false}),
    AudioContext: Native, webkitAudioContext: Native, WeakRef: weak ? WeakRef : undefined,
    performance: {now: () => time},
    setInterval(fn, ms) { timers.push({fn, ms, at: time + ms}); return timers.length; },
    fetch(url, options) { requests.push({url, options}); return reply(); },
    AbortSignal, AbortController, setTimeout, clearTimeout
  });
  function inject() { win.CubbyDiagnosticSession = token; vm.runInNewContext(source, win); }
  inject();
  async function tick(ms, blocked = false) {
    const end = time + ms;
    while ((next = timers.find(timer => timer.at <= end))) {
      time = blocked ? end : next.at;
      next.at = time + next.ms;
      next.fn();
      await flush();
    }
    time = end;
    await flush();
  }
  return {win, Native, inject, timers, requests, tick, events: () => requests.map(r => JSON.parse(r.options.body).event)};
}

test('no session means no hooks, clock checks or traffic; repeated inclusion only installs once', async () => {
  const off = fixture({token: null});
  assert.equal(off.win.AudioContext, off.Native);
  assert.equal(off.win.CubbyDiagnostic, undefined);
  assert.deepEqual(off.timers, []);
  assert.deepEqual(off.requests, []);
  const f = fixture();
  const wrapped = f.win.AudioContext;
  f.inject();
  assert.equal(f.win.AudioContext, wrapped);
  assert.equal('CubbyDiagnosticSession' in f.win, false);
  await f.tick(10000);
  assert.deepEqual(f.events(), ['pulse', 'pulse', 'pulse']);
});

test('send only known event names, never exception, rejection, URL, input or stack data', async () => {
  const {win, events, requests} = fixture();
  await flush();
  for (let i = 0; i < 30; ++i) {
    win.dispatchEvent(Object.assign(new Event('error'), {message: 'private', filename: 'private'}));
    win.dispatchEvent(Object.assign(new Event('unhandledrejection'), {reason: Error('private')}));
    win.CubbyDiagnostic('pad-read-error');
  }
  win.CubbyDiagnostic('private');
  win.CubbyDiagnostic({event: 'trash-open', secret: 'private'});
  win.CubbyDiagnostic('trash-open', 'private');
  win.CubbyDiagnostic('trash-shown');
  await flush();
  assert.deepEqual(events(), ['pulse', 'js-error', 'js-rejection', 'pad-read-error', 'trash-open', 'trash-shown']);
  for (const {url, options} of requests) {
    assert.equal(url, '/api/diagnostic-event');
    assert.equal(options.method, 'POST');
    assert.equal(options.redirect, 'error');
    assert.equal(options.headers['X-Cubby-Session'], 'session');
    assert.equal(options.headers['Content-Type'], 'application/json');
    assert.deepEqual(Object.keys(JSON.parse(options.body)), ['event']);
    assert.doesNotMatch(JSON.stringify(options), /private/);
  }
});

test('running-but-stuck audio is reported once, then recovers on actual clock progress', async () => {
  const {win, Native, tick, events} = fixture();
  assert.equal(win.AudioContext, win.webkitAudioContext);
  assert.throws(() => new win.AudioContext({bad: true}), /bad audio options/);
  class Custom extends win.webkitAudioContext {}
  const context = new Custom({sampleRate: 48000});
  assert.ok(context instanceof Custom && context instanceof Native && context instanceof win.AudioContext);
  assert.equal(context.options.sampleRate, 48000);
  assert.equal(context.resume, Native.prototype.resume);
  for (let i = 0; i < 4; ++i) { context.currentTime += 0.5; await tick(500); }
  assert.deepEqual(events(), ['pulse', 'audio-running']);
  await tick(3800);
  context.currentTime += 0.1;
  await tick(500);
  assert.deepEqual(events().filter(e => e !== 'pulse'), ['audio-running', 'audio-stall', 'audio-recovered']);
  context.change('interrupted');
  await tick(3000);
  context.change('suspended');
  await tick(3000);
  context.change('running');
  await tick(500);
  context.change('closed');
  await tick(3000);
  assert.deepEqual(events().filter(e => e !== 'pulse').slice(3),
    ['audio-interrupted', 'audio-suspended', 'audio-running', 'audio-closed']);
});

test('without WeakRef state changes are observed without polling or holding the context', async () => {
  const {win, tick, events} = fixture({weak: false});
  const context = new win.AudioContext();
  await tick(2500);
  context.change('suspended');
  await flush();
  assert.deepEqual(events(), ['pulse', 'audio-running', 'audio-suspended']);
});

test('time away is not a freeze, but a delayed visible timer is', async () => {
  const {win, tick, events} = fixture();
  new win.AudioContext();
  await flush();
  const before = events();
  win.document.hidden = true;
  win.document.dispatchEvent(new Event('visibilitychange'));
  win.dispatchEvent(new Event('error'));
  await tick(12000, true);
  win.dispatchEvent(new Event('pagehide'));
  win.document.hidden = false;
  win.document.dispatchEvent(new Event('visibilitychange'));
  await tick(12000);
  assert.deepEqual(events(), before);
  win.dispatchEvent(new Event('pageshow'));
  await tick(500);
  assert.ok(!events().includes('ui-delay') && !events().includes('audio-stall'));
  await tick(3200, true);
  assert.equal(events().filter(e => e === 'ui-delay').length, 1);
});

test('no backlog of pulses or diagnostics when the host stalls; failed requests never escape', async () => {
  let complete;
  const blocked = new Promise(resolve => { complete = resolve; });
  const f = fixture({reply: () => blocked});
  for (let i = 0; i < 100; ++i) {
    f.win.CubbyDiagnostic('trash-confirm');
    await f.tick(1000);
  }
  assert.deepEqual(f.events(), ['pulse']);
  complete({ok: true});
  await flush();
  assert.ok(f.requests.length <= 9);
  assert.equal(f.events().filter(e => e === 'pulse').length, 1);
  for (const reply of [() => { throw Error('failed'); }, () => Promise.reject(Error('offline'))]) {
    const f = fixture({reply});
    await f.tick(5000);
    assert.deepEqual(f.events(), ['pulse', 'pulse']);
  }
});
