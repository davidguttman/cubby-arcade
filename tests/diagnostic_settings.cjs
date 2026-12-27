// Exercise the adult page through its only host API and both controller paths.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const settle = () => new Promise(resolve => setImmediate(resolve));
const off = {enabled: false};
const on = {enabled: true};

async function page(...replies) {
  const elements = {}, calls = [], went = [];
  let ready = 0, frame, keydown, timer, buttons, hide, visibility, link, closed = 0;
  const document = {
    getElementById: id => elements[id],
    querySelector: () => ({content: 'adult'}),
    addEventListener(name, fn) { if (name === 'keydown') keydown = fn; else if (name === 'visibilitychange') visibility = fn; }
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
    document, performance: {now: () => 12345}, location: {replace(path) { went.push(path); }},
    window: {
      CubbyUIReady() { ready++; }, fetch() {},
      addEventListener(event, handler) { if (event === 'pagehide') hide = handler; },
      openDiagnosticLink(options) {
        link = options;
        options.display('ready', 'apple river moon', 12345 + 300000);
        return () => { closed++; };
      }
    },
    navigator: {getGamepads() { if (buttons instanceof Error) throw buttons; return [{connected: true, buttons}]; }},
    requestAnimationFrame(fn) { frame = fn; },
    setInterval(fn) { timer = fn; return 1; }, clearInterval() { timer = null; },
    async fetch(path, options) {
      calls.push([path, options.method, options.headers['X-Cubby-Session'], JSON.parse(options.body)]);
      const data = await replies.shift();
      if (data instanceof Error) throw data;
      return {ok: true, json: async () => data};
    }
  });
  await settle();
  return {calls, went, ...elements, ready: () => ready, focus: () => document.activeElement,
    counting: () => !!timer,
    key(key) { keydown({key, preventDefault() {}}); },
    closed: () => closed, link: () => link, hide() { hide(); },
    hidden(a) { document.hidden = a; visibility(); },
    async pad(n) {
      buttons = n instanceof Error ? n : Array.from({length: 16}, (_, i) => ({pressed: n === i}));
      frame();
      await settle();
    }};
}

test('holding A on entry cannot opt in; only an explicit press on the toggle sends consent', async () => {
  const p = await page(off, on, off);
  await p.pad(0); await p.pad();
  assert.equal(p.ready(), 1);
  assert.deepEqual(p.went, []);
  assert.deepEqual(p.calls, [['/api/diagnostics', 'POST', 'adult', {action: 'status'}]]);
  assert.equal(p.focus(), p.back);
  assert.equal(p.counting(), false);
  assert.match(p.status.textContent, /off/i);
  await p.pad(13); await p.pad(); await p.pad(0);
  await p.pad(Error('input')); await p.pad(0); await p.pad();
  assert.equal(p.calls.length, 2);
  assert.deepEqual(p.calls[1][3], {action: 'enable'});
  assert.equal(p.code.textContent, 'apple river moon');
  assert.match(p.instruction.textContent, /three words privately/i);
  assert.equal(p.counting(), true);
  assert.match(p.status.textContent, /one-time/i);
  assert.equal(p.expiry.textContent, 'Expires in 5:00 or when you leave');
  p.key('ArrowDown');
  assert.equal(p.focus(), p.action);
  await p.pad(0);
  assert.deepEqual(p.calls.at(-1)[3], {action: 'disable'});
  assert.equal(p.code.textContent, '');
  assert.equal(p.counting(), false);
  await p.pad(1);
  assert.deepEqual(p.went, ['/#options']);
});

test('back or pagehide wins over a late status or enable result', async () => {
  let late;
  const p = await page(off, new Promise(resolve => { late = resolve; }));
  p.action.click(); p.action.click();
  p.key('Escape');
  late(on);
  await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status', 'enable']);
  assert.equal(p.code.textContent, '');
  assert.equal(p.link(), undefined);
  const q = await page(on);
  q.hide();
  assert.equal(q.closed(), 1);
  assert.equal(q.counting(), false);
  assert.equal(q.code.textContent, '');
});

test('hide closes the session, return reads consent again, and only a request reads the snapshot', async () => {
  const p = await page(on, on, {events:[]});
  p.hidden(true);
  assert.equal(p.closed(), 1);
  assert.equal(p.code.textContent, '');
  p.hidden(false);
  await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status','status']);
  assert.deepEqual(await p.link().snapshot(), {events:[]});
  assert.equal(p.calls.at(-1)[3].action, 'snapshot');
  p.link().display('sent');
  assert.match(p.status.textContent, /received/i);
  assert.equal(p.instruction.textContent, '');
  assert.equal(p.counting(), false);
  assert.equal(p.code.textContent, '');
  p.key('Escape');
  assert.equal(p.closed(), 2);
});

test('on status or consent failure, retry only reads the state and never displays raw errors', async () => {
  const p = await page(Error('private'), off, Error('private'), on);
  assert.equal(p.ready(), 0);
  assert.doesNotMatch(p.status.textContent, /private|off/i);
  p.action.click(); await settle();
  assert.equal(p.ready(), 1);
  p.action.click(); await settle();
  assert.doesNotMatch(p.status.textContent, /private|off/i);
  p.action.click(); await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status', 'status', 'enable', 'status']);
  assert.match(p.status.textContent, /one-time/i);
  p.key('Escape');
  assert.deepEqual(p.went, ['/#options']);
});

test('expiry clears the words and explains how to get another code', async () => {
  const p = await page(on);
  p.link().display('expired');
  assert.equal(p.code.textContent, '');
  assert.equal(p.expiry.textContent, '');
  assert.equal(p.counting(), false);
  assert.match(p.instruction.textContent, /reopen diagnostics/i);
});

test('failure to share keeps the off switch accessible', async () => {
  const p = await page(on, off);
  p.link().display('failed');
  assert.match(p.status.textContent, /could not/i);
  assert.equal(p.code.textContent, '');
  assert.match(p.action.textContent, /turn off/i);
  p.action.click(); await settle();
  assert.deepEqual(p.calls.at(-1)[3], {action: 'disable'});
  assert.equal(p.counting(), false);
  assert.equal(p.closed(), 1);
});

test('failed card erase warns about reboot and retries disabling, not enabling', async () => {
  const p = await page(on, {enabled:false, clearFailed:true}, off);
  p.action.click(); await settle();
  assert.match(p.status.textContent, /reboot/);
  assert.equal(p.code.textContent, '');
  p.action.click(); await settle();
  assert.deepEqual(p.calls.map(c => c[3].action), ['status', 'disable', 'disable']);
});
