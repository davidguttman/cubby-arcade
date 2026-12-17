// Run the real adult page script with a scripted host and clock: no host Wi-Fi.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const settle = () => new Promise(resolve => setImmediate(resolve));
const nearby = {ssid: 'Fixture Wi-Fi', bssid: '02:00:00:00:00:01', signal: 90,
  security: 'WPA2', supported: true, connected: false};

function page(scans, phone, link) {
  const elements = new Map(), calls = [], timers = [], went = [];
  let inFlight = 0, maxInFlight = 0;
  class Element {
    constructor(tag = 'div') {
      this.tagName = tag; this.children = []; this.dataset = {}; this.hidden = false;
      this.disabled = false; this.classList = {toggle() {}};
    }
    set innerHTML(_) { this.children = [{dataset: {}}]; }
    get firstChild() { return this.children[0]; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    insertAdjacentHTML() {}
    querySelector() { return this.children.find(child => child.tagName === 'button') || null; }
    getClientRects() { return this.hidden ? [] : [{}]; }
    focus() { document.activeElement = this; }
    matches(selector) { return selector === this.tagName; }
  }
  for (const id of ['status', 'simulation', 'title', 'intro', 'password', 'password-panel', 'keyboard', 'networks',
    'rescan', 'verify', 'continue', 'connect', 'back', 'phone', 'phone-code', 'phone-name', 'phone-start', 'phone-stop', 'pair', 'pair-code', 'pair-skip', 'pair-title', 'pair-text', 'pair-note', 'later', 'power']) {
    elements.set(id, new Element(['rescan', 'verify', 'continue', 'connect', 'back', 'phone-start', 'phone-stop', 'pair-skip', 'later', 'power'].includes(id) ? 'button' : 'div'));
  }
  elements.get('continue').hidden = true;
  elements.get('connect').hidden = true;
  const document = {
    activeElement: null, body: new Element(), addEventListener() {},
    getElementById: id => elements.get(id), createElement: tag => new Element(tag),
    querySelector: () => ({content: 'fixture-adult-token'}),
    querySelectorAll: () => [...elements.values(), ...elements.get('networks').children]
      .filter(element => element.tagName === 'button' || element.tagName === 'input')
  };
  const fetch = async (_, options) => {
    const {action} = JSON.parse(options.body);
    calls.push(action); maxInFlight = Math.max(maxInFlight, ++inFlight);
    // Keep each request in flight for a microtask so overlapping calls are visible.
    await Promise.resolve();
    const reply = action === 'scan' ? scans.shift() : phone && (action.startsWith('phone-') || phone(action)?.finish) ? (phone(action).finish || phone(action)) : {internet: false, complete: false};
    inFlight--;
    if (reply instanceof Error) throw reply;
    if (action === 'scan') assert.notEqual(reply, undefined, 'unexpected extra scan');
    return {ok: !reply?.error, json: async () => action === 'scan' && Array.isArray(reply) ? {networks: reply} : reply};
  };
  vm.runInNewContext(fs.readFileSync('rocknix/adult/network.js', 'utf8'), {
    document, fetch, location: {replace(to) { went.push(to); }}, window: phone ? {CubbyQR: {matrix: () => [[true]]}, CubbyLink: link && {ready: Promise.resolve(link)}} : {}, navigator: {}, requestAnimationFrame() {}, clearTimeout() {}, setInterval() { return 1; }, clearInterval() {},
    setTimeout(callback, delay) { timers.push({callback, delay}); }
  });
  return {
    elements, calls, timers, went, maxInFlight: () => maxInFlight,
    status: () => elements.get('status').textContent,
    scanCount: () => calls.filter(action => action === 'scan').length,
    async advance(delay) {
      assert.equal(timers[0]?.delay, delay, 'expected bounded retry delay');
      timers.shift().callback(); await settle();
    }
  };
}

test('an empty startup scan retries while busy, then shows nearby networks without another click', async () => {
  const p = page([[], [nearby]]); await settle();
  assert.equal(p.status(), 'Finding Wi-Fi networks…');
  assert.equal(p.elements.get('rescan').disabled, true);
  p.elements.get('rescan').onclick(); await settle();
  assert.equal(p.scanCount(), 1, 'a repeated action cannot overlap the pending scan');
  await p.advance(1000);
  assert.equal(p.scanCount(), 2);
  assert.equal(p.elements.get('networks').children.length, 1);
  assert.equal(p.status(), 'Choose your Wi-Fi network.');
  assert.equal(p.elements.get('rescan').disabled, false);
  assert.equal(p.maxInFlight(), 1);
  assert.equal(p.timers.length, 0);
});

test('a genuinely empty area stops after three scans and still permits a manual retry', async () => {
  const p = page([[], [], [], [nearby]]); await settle();
  await p.advance(1000);
  assert.equal(p.status(), 'Finding Wi-Fi networks…');
  await p.advance(2000);
  assert.equal(p.scanCount(), 3);
  assert.match(p.status(), /^No networks found\./);
  assert.equal(p.elements.get('rescan').disabled, false);
  assert.equal(p.timers.length, 0);
  p.elements.get('rescan').onclick(); await settle();
  assert.equal(p.scanCount(), 4);
  assert.equal(p.status(), 'Choose your Wi-Fi network.');
  assert.equal(p.maxInFlight(), 1);
});

test('a populated first scan has no retry delay', async () => {
  const p = page([[nearby]]); await settle();
  assert.equal(p.scanCount(), 1);
  assert.equal(p.timers.length, 0);
  assert.equal(p.status(), 'Choose your Wi-Fi network.');
});

for (const failure of [{error: 'unavailable'}, {error: 'connection_failed'}, Error('fetch failed')]) {
  test('scan failure is not retried: ' + (failure.error || failure.message), async () => {
    const p = page([failure]); await settle();
    assert.equal(p.scanCount(), 1);
    assert.equal(p.timers.length, 0);
    assert.equal(p.elements.get('rescan').disabled, false);
    assert.equal(p.elements.get('status').dataset.tone, 'bad');
    assert.doesNotMatch(p.status(), /No networks found/);
  });
}

test('an error during an empty-scan retry ends the operation instead of hiding it as no networks', async () => {
  const p = page([[], {error: 'unavailable'}]); await settle();
  await p.advance(1000);
  assert.equal(p.scanCount(), 2);
  assert.equal(p.timers.length, 0);
  assert.match(p.status(), /^Wi-Fi is not available yet\./);
  assert.equal(p.elements.get('rescan').disabled, false);
});

test('first-time setup starts with the phone code, and the controller is one press away', async () => {
  const hosting = {phone: 'hosting', retry: false, complete: false, code: 'WIFI:T:WPA;S:Cubby-Setup;P:x;;'};
  const p = page([[nearby]], action => action === 'phone-stop' ? {phone: 'off', retry: false, complete: false} : hosting); await settle();
  assert.deepEqual(p.calls, ['status', 'phone-start']);
  assert.equal(p.elements.get('phone').hidden, false);
  assert.equal(p.status(), 'Waiting for your phone…');
  assert.equal(p.scanCount(), 0, 'the radio is hosting: nothing may ask it to look');
  assert.equal(p.timers[0].delay, 2000);
  p.elements.get('phone-stop').onclick(); await settle();
  assert.equal(p.elements.get('phone').hidden, true);
  assert.deepEqual(p.calls.slice(2, 4), ['phone-stop', 'scan']);
  assert.equal(p.status(), 'Choose your Wi-Fi network.');
});

test('a phone that gets the Cubby online goes straight to Cubby, with no button to press', async () => {
  let state = {phone: 'hosting', retry: false, complete: false, ssid: 'Cubby-5658', code: 'WIFI:T:WPA;S:Cubby-5658;P:x;;'};
  const p = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state); await settle();
  assert.equal(p.elements.get('phone-name').textContent, 'Cubby-5658');
  state = {phone: 'joining', retry: false, complete: false};
  p.timers.shift().callback(); await settle();
  assert.match(p.status(), /^Joining your Wi-Fi/);
  state = {phone: 'joined', retry: false, complete: true};
  p.timers.shift().callback(); await settle();
  assert.equal(p.elements.get('phone').hidden, true);
  assert.ok(p.calls.includes('finish'));
  assert.deepEqual(p.went, ['/']);
  assert.equal(p.scanCount(), 0);
});

test('once a phone has the Cubby online, the screen pairs that phone, then goes to Cubby', async () => {
  let state = {phone: 'hosting', retry: false, complete: false, ssid: 'Cubby-5658', code: 'WIFI:T:WPA;S:Cubby-5658;P:x;;'};
  let paired = [], heard = null, begun = 0;
  const link = {beginPairing: async () => { begun++; return 'code'; }, pairingAddress: code => 'https://play.cubbyarcade.com/parents/#pair=' + code,
    pairings: () => paired, onChange(fn) { heard = fn; return () => { heard = null; }; }};
  const p = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state, link); await settle();
  state = {phone: 'joined', retry: false, complete: true};
  p.timers.shift().callback(); await settle(); await settle();
  assert.equal(begun, 1);
  assert.equal(p.elements.get('pair').hidden, false);
  assert.equal(p.elements.get('continue').hidden, true);
  assert.deepEqual(p.went, [], 'waits for the phone');
  paired = [{id: 'phone', confirmed: true}]; heard(); await settle();
  assert.deepEqual(p.went, ['/']);
});

test('the app step can be skipped', async () => {
  let state = {phone: 'hosting', retry: false, complete: false, code: 'WIFI:T:WPA;S:Cubby-5658;P:x;;'};
  const link = {beginPairing: async () => 'code', pairingAddress: code => code, pairings: () => [], onChange: () => () => {}};
  const p = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state, link); await settle();
  state = {phone: 'joined', retry: false, complete: true};
  p.timers.shift().callback(); await settle(); await settle();
  p.elements.get('pair-skip').onclick();
  assert.deepEqual(p.went, ['/']);
});

test('a phone that paired before the last step sends the screen straight to Cubby', async () => {
  let state = {phone: 'hosting', retry: false, complete: false, code: 'WIFI:T:WPA;S:Cubby-5658;P:x;;'};
  let paired = [{id: 'old', confirmed: true}];
  const link = {beginPairing: async () => 'code', pairingAddress: code => code, pairings: () => paired, onChange: () => () => {}};
  const p = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state, link); await settle();
  paired = [{id: 'old', confirmed: true}, {id: 'phone', confirmed: true}];   // while the Cubby was joining
  state = {phone: 'joined', retry: false, complete: true, browser: true};
  p.timers.shift().callback(); await settle(); await settle();
  assert.equal(p.elements.get('pair').hidden, true);
  assert.deepEqual(p.went, ['/']);
});

test('set up later leaves first-time setup for Cubby, and power off takes two presses', async () => {
  const hosting = {phone: 'hosting', retry: false, complete: false, code: 'WIFI:T:WPA;S:Cubby-5658;P:x;;'};
  const p = page([[nearby]], () => hosting); await settle();
  assert.equal(p.elements.get('later').hidden, false);
  p.elements.get('power').onclick(); await settle();
  assert.ok(!p.calls.includes('power'), 'one press only arms it');
  assert.equal(p.elements.get('power').textContent, 'Press again to power off');
  p.elements.get('power').onclick(); await settle();
  assert.ok(p.calls.includes('power'));
  p.elements.get('later').onclick(); await settle();
  assert.ok(p.calls.includes('skip'));
  assert.deepEqual(p.went, ['/']);
});
