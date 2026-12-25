// Run the real adult page with a scripted host, gamepad and polling clock.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const settle = () => new Promise(resolve => setImmediate(resolve));
const address = '02:00:00:00:00:01';
const nearby = {address, name: '<test & buds>', paired: false};
const paired = {...nearby, paired: true};
const playing = {devices: [paired], preferred: address, active: address};

async function page(...replies) {
  const calls = [], went = [], elements = {};
  let keydown, frame, tick, ready = 0, pressed = -1;
  class Element {
    constructor() { this.children = []; this.dataset = {}; this.classList = {toggle() {}}; }
    set innerHTML(_) { throw Error('Do not parse Bluetooth names as HTML'); }
    setAttribute(key, value) { this[key] = String(value); }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    click() { this.onclick(); }
    focus() { document.activeElement = this; }
    showModal() { this.open = true; this.from = document.activeElement; }
    close() { this.open = false; this.from.focus(); }
  }
  const html = fs.readFileSync('rocknix/adult/headphones.html', 'utf8');
  for (const [, id] of html.matchAll(/id="([^"]+)"/g)) elements[id] = new Element();
  const document = {
    body: new Element(), getElementById: id => elements[id], createElement: () => new Element(),
    querySelector: () => ({content: 'adult'}), addEventListener(key, callback) { if (key === 'keydown') keydown = callback; }
  };
  vm.runInNewContext(fs.readFileSync('rocknix/adult/headphones.js', 'utf8'), {
    document, location: {replace(to) { went.push(to); }}, window: {CubbyUIReady() { ready++; }},
    navigator: {getGamepads: () => [{connected: true, buttons: Array.from({length: 16}, (_, i) => ({pressed: i === pressed}))}]},
    requestAnimationFrame(cb) { frame = cb; }, setTimeout(cb) { tick = cb; }, clearTimeout() {},
    async fetch(path, options) {
      calls.push({path, token: options.headers['X-Cubby-Session'], method: options.method, body: JSON.parse(options.body)});
      const reply = await replies.shift();
      if (reply instanceof Error) throw reply;
      return {ok: true, json: async () => ({devices: [], active: null, preferred: null, busy: null, error: null, ...reply})};
    }
  });
  frame(); await settle();
  return {calls, went, ready, ...elements, focus: () => document.activeElement,
    key(key) { keydown({key, preventDefault() {}}); },
    async poll() { tick(); await settle(); },
    async pad(n) { pressed = n; frame(); pressed = -1; frame(); await settle(); }};
}

test('scan is explicit, never overlaps, and preserves the selected headphones across polls', async () => {
  const found = {devices: [nearby]};
  const p = await page({}, {busy: 'scan'}, found, found, {...found, busy: 'pair'}, playing, {devices: [paired]});
  assert.deepEqual(p.calls, [{path: '/api/headphones', token: 'adult', method: 'POST', body: {action: 'status'}}]);
  assert.equal(p.ready, 1);
  assert.equal(p.focus(), p.scan);
  await p.pad(0); await p.pad(0);
  assert.equal(p.calls.length, 2);
  assert.equal(p.calls[1].body.action, 'scan');
  assert.match(p.status.textContent, /scanning/i);
  await p.poll();
  const selection = p.focus();
  assert.equal(selection.children[0].textContent, nearby.name);
  await p.poll();
  assert.equal(p.focus(), selection);
  await p.pad(0);
  assert.deepEqual(p.calls.at(-1).body, {action: 'pair', address});
  await p.poll();
  assert.equal(p.output.textContent, paired.name);
  assert.equal(p.focus()['aria-disabled'], 'true');
  assert.equal(p.speaker.hidden, false);
  p.speaker.click(); await settle();
  assert.deepEqual(p.calls.at(-1).body, {action: 'speaker'});
  assert.equal(p.speaker.hidden, true);
  assert.match(p.output.textContent, /speaker/i);
});

test('reconnect and forget require a saved device; B cancels before it returns to settings', async () => {
  const saved = {devices: [paired]};
  const p = await page(saved, {...saved, preferred: address}, {});
  await p.pad(13); await p.pad(0);
  assert.deepEqual(p.calls.at(-1).body, {action: 'connect', address});
  assert.match(p.detail.textContent, /reconnect/i);
  assert.equal(p.speaker.hidden, false);
  await p.pad(15); await p.pad(0);
  assert.equal(p.focus(), p.cancel);
  await p.pad(1);
  assert.equal(p.calls.length, 2);
  assert.deepEqual(p.went, []);
  await p.pad(0);
  p.key('ArrowRight');
  await p.pad(0);
  assert.deepEqual(p.calls.at(-1).body, {action: 'forget', address});
  assert.equal(p.focus(), p.scan);
  await p.pad(1);
  assert.deepEqual(p.went, ['/#options']);
});

test('unavailable and failed pairing show actionable errors, not a successful empty scan', async () => {
  const p = await page(Error('transport'), {error: 'pair_failed'}, {busy: 'scan'}, {});
  assert.equal(p.ready, 0);
  assert.equal(p.status.dataset.tone, 'bad');
  await p.poll();
  assert.match(p.status.textContent, /pair/i);
  assert.equal(p.status.dataset.tone, 'bad');
  p.scan.click(); await settle(); await p.poll();
  assert.match(p.status.textContent, /no .*found/i);
  p.key('Escape');
  assert.deepEqual(p.went, ['/#options']);
});

test('a scan pressed during polling waits for the single host socket, then starts exactly once', async () => {
  let release;
  const p = await page({}, new Promise(resolve => { release = resolve; }), {busy: 'scan'});
  await p.poll();
  p.scan.click(); p.scan.click();
  assert.equal(p.calls.length, 2);
  release({});
  await settle();
  assert.equal(p.calls.length, 3);
  assert.equal(p.calls.at(-1).body.action, 'scan');
  assert.match(p.status.textContent, /scanning/i);
});
