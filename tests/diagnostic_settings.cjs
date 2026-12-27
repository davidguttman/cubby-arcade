// Exercise the adult page through its only host API and both controller paths.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const settle = () => new Promise(resolve => setImmediate(resolve));
const off = {enabled: false};
const on = {enabled: true, code: 'ABCD2345EFGH67IJKLMN', delivery: 'pending'};

async function page(...replies) {
  const elements = {}, calls = [], went = [];
  let ready = 0, frame, keydown, timer, buttons;
  const document = {
    getElementById: id => elements[id],
    querySelector: () => ({content: 'adult'}),
    addEventListener(name, fn) { if (name === 'keydown') keydown = fn; }
  };
  const html = fs.readFileSync('rocknix/adult/diagnostics.html', 'utf8');
  assert.match(html, /name="cubby-session" content="__ADULT_SESSION__"/);
  for (const [, id] of html.matchAll(/id="([^"]+)"/g)) {
    elements[id] = {
      focus() { document.activeElement = this; },
      click() { this.onclick(); },
      setAttribute(name, value) { this[name] = String(value); },
      set innerHTML(_) { assert.fail('No HTML interpolation'); }
    };
  }
  vm.runInNewContext(fs.readFileSync('rocknix/adult/diagnostics.js', 'utf8'), {
    document, location: {replace(path) { went.push(path); }},
    window: {CubbyUIReady() { ready++; }},
    navigator: {getGamepads() { if (buttons instanceof Error) throw buttons; return [{connected: true, buttons}]; }},
    requestAnimationFrame(fn) { frame = fn; },
    setTimeout(fn) { timer = fn; }, clearTimeout() { timer = null; },
    async fetch(path, options) {
      calls.push([path, options.method, options.headers['X-Cubby-Session'], JSON.parse(options.body)]);
      const data = await replies.shift();
      if (data instanceof Error) throw data;
      return {ok: true, json: async () => data};
    }
  });
  await settle();
  return {calls, went, ...elements, ready: () => ready, focus: () => document.activeElement,
    polling: () => !!timer,
    key(key) { keydown({key, preventDefault() {}}); },
    async poll() { const fire = timer; timer = null; fire(); await settle(); },
    async pad(n) {
      buttons = n instanceof Error ? n : Array.from({length: 16}, (_, i) => ({pressed: n === i}));
      frame();
      await settle();
    }};
}

test('holding A on entry cannot opt in; only an explicit press on the toggle sends consent', async () => {
  const p = await page(off, on, {...on, delivery: 'sent'}, off);
  await p.pad(0); await p.pad();
  assert.equal(p.ready(), 1);
  assert.deepEqual(p.went, []);
  assert.deepEqual(p.calls, [['/api/diagnostics', 'POST', 'adult', {action: 'status'}]]);
  assert.equal(p.focus(), p.back);
  assert.equal(p.polling(), false);
  assert.match(p.status.textContent, /off/i);
  await p.pad(13); await p.pad(); await p.pad(0);
  await p.pad(Error('input')); await p.pad(0); await p.pad();
  assert.equal(p.calls.length, 2);
  assert.deepEqual(p.calls[1][3], {action: 'enable'});
  assert.equal(p.code.textContent, 'ABCD 2345 EFGH 67IJ KLMN');
  assert.equal(p.polling(), true);
  await p.poll();
  assert.match(p.status.textContent, /sent/i);
  p.key('ArrowDown');
  assert.equal(p.focus(), p.action);
  await p.pad(0);
  assert.deepEqual(p.calls.at(-1)[3], {action: 'disable'});
  assert.equal(p.code.textContent, '');
  assert.equal(p.polling(), false);
  await p.pad(1);
  assert.deepEqual(p.went, ['/#options']);
});

test('a stale poll cannot restore a cleared code or restart polling after opt-out', async () => {
  let late;
  const p = await page(on, new Promise(resolve => { late = resolve; }), off);
  await p.poll();
  p.action.click(); p.action.click();
  await settle();
  late({...on, delivery: 'sent'});
  await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status', 'status', 'disable']);
  assert.match(p.status.textContent, /off/i);
  assert.equal(p.code.textContent, '');
  assert.equal(p.polling(), false);
});

test('on status or consent failure, retry only reads the state and never displays raw errors', async () => {
  const p = await page(Error('private'), off, Error('private'), {...on, delivery: 'retry'});
  assert.equal(p.ready(), 0);
  assert.doesNotMatch(p.status.textContent, /private|off/i);
  p.action.click(); await settle();
  assert.equal(p.ready(), 1);
  p.action.click(); await settle();
  assert.doesNotMatch(p.status.textContent, /private|off/i);
  p.action.click(); await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status', 'status', 'enable', 'status']);
  assert.match(p.status.textContent, /retry/i);
  p.key('Escape');
  assert.deepEqual(p.went, ['/#options']);
});

test('delivery poll failure keeps the off switch accessible', async () => {
  const p = await page(on, Error('private'), off);
  await p.poll();
  assert.match(p.status.textContent, /retry/i);
  assert.doesNotMatch(p.status.textContent, /private/);
  assert.match(p.action.textContent, /turn off/i);
  p.action.click(); await settle();
  assert.deepEqual(p.calls.at(-1)[3], {action: 'disable'});
  assert.equal(p.polling(), false);
});

test('failed card erase warns about reboot and retries disabling, not enabling', async () => {
  const p = await page(on, {enabled:false, clearFailed:true}, off);
  p.action.click(); await settle();
  assert.match(p.status.textContent, /reboot/);
  assert.equal(p.code.textContent, '');
  p.action.click(); await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status', 'disable', 'disable']);
});
