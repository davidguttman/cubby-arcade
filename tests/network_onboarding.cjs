// Run the real adult page script with a scripted host and clock: no host Wi-Fi.
const test = require('node:test'), assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const settle = () => new Promise(resolve => setImmediate(resolve));
const nearby = {ssid: 'Fixture Wi-Fi', bssid: '02:00:00:00:00:01', signal: 90,
  security: 'WPA2', supported: true, connected: false};

function page(scans, phone, link, seed, first) {
  const showing = new Set(), ticks = [], time = {now: 1e9};
  const elements = new Map(), calls = [], timers = [], went = [], kept = {...seed};
  let inFlight = 0, maxInFlight = 0;
  class Element {
    constructor(tag = 'div') {
      this.tagName = tag; this.children = []; this.dataset = {}; this.hidden = false;
      this.disabled = false; this.classList = {toggle(name, on) { if (on) showing.add(name); else showing.delete(name); }};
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
    'rescan', 'verify', 'continue', 'connect', 'back', 'phone', 'phone-code', 'phone-name', 'phone-start', 'phone-stop', 'pair', 'pair-code', 'pair-skip', 'later', 'power', 'start', 'start-code', 'start-next', 'phone-back', 'working', 'working-title', 'working-steps', 'working-time']) {
    elements.set(id, new Element(['rescan', 'verify', 'continue', 'connect', 'back', 'phone-start', 'phone-stop', 'pair-skip', 'later', 'power', 'start-next', 'phone-back'].includes(id) ? 'button' : 'div'));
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
    const reply = action === 'scan' ? scans.shift() : first && action === 'status' ? first : phone && (action.startsWith('phone-') || phone(action)?.finish) ? (phone(action).finish || phone(action)) : {internet: false, complete: false};
    inFlight--;
    if (reply instanceof Error) throw reply;
    if (action === 'scan') assert.notEqual(reply, undefined, 'unexpected extra scan');
    return {ok: !reply?.error, json: async () => action === 'scan' && Array.isArray(reply) ? {networks: reply} : reply};
  };
  vm.runInNewContext(fs.readFileSync('rocknix/adult/network.js', 'utf8'), {
    document, fetch, localStorage: {getItem: key => kept[key] ?? null, setItem(key, value) { kept[key] = value; }, removeItem(key) { delete kept[key]; }}, Date: class extends Date { static now() { return time.now; } }, location: {replace(to) { went.push(to); }}, window: phone ? {CubbyQR: {matrix: () => [[true]]}, CubbyLink: link && {ready: Promise.resolve(link)}, HandheldKeyboard: {create: () => ({toggleCase() {}})}} : {}, navigator: {}, requestAnimationFrame() {}, clearTimeout() {}, setInterval(fn) { ticks.push(fn); return 1; }, clearInterval() {},
    setTimeout(callback, delay) { timers.push({callback, delay}); }
  });
  return {
    showing, time, tick() { ticks.forEach(fn => fn()); }, steps: () => elements.get('working-steps').children.map(row => row.className),
    elements, calls, timers, went, kept, maxInFlight: () => maxInFlight,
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

const hosting = {phone: 'hosting', retry: false, complete: false, ssid: 'Cubby-5658', code: 'WIFI:T:WPA;S:Cubby-5658;P:x;;'};
function fakeLink(state = {paired: [], begun: [], heard: null}) {
  return Object.assign(state, {beginPairing: async options => { state.begun.push(options); state.paired = state.paired.filter(each => each.confirmed).concat({id: 'new', confirmed: false}); return 'code' + state.begun.length; },
    pairingAddress: code => 'https://play.cubbyarcade.com/parents/#pair=' + code, pairings: () => state.paired,
    onChange(fn) { state.heard = fn; return () => { state.heard = null; }; }, refresh: async () => {}});
}
// Run every waiting timer until none is left or the page has gone somewhere.
async function run(p, limit = 40) { for (let i = 0; i < limit && p.timers.length && !p.went.length; i++) { p.timers.shift().callback(); await settle(); await settle(); } }

test('first-time setup opens on the phone page code, which waits a day and is not Wi-Fi', async () => {
  const link = fakeLink(), p = page([[nearby]], () => hosting, link); await settle(); await settle();
  assert.deepEqual(p.calls, ['status'], 'nothing hosts yet: the first screen is only the phone page');
  assert.equal(p.elements.get('start').hidden, false);
  assert.equal(p.elements.get('phone').hidden, true);
  assert.equal(JSON.stringify(link.begun), '[{"keep":true}]');
  assert.match(p.kept['cubby:setup-code:v1'], /"code":"code1"/);
  assert.equal(p.elements.get('later').hidden, false);
});

test('a restart in the middle of setup shows the same code, because a phone may be waiting on it', async () => {
  const link = fakeLink();
  const first = page([[nearby]], () => hosting, link); await settle(); await settle();
  const second = page([[nearby]], () => hosting, link, first.kept); await settle(); await settle();
  assert.equal(second.elements.get('start').hidden, false);
  assert.equal(link.begun.length, 1, 'no second code: the first would stop working');
});

test('Next goes to a separate Wi-Fi screen, Back returns, and the controller is one press away', async () => {
  const link = fakeLink(), p = page([[nearby]], action => action === 'phone-stop' ? {phone: 'off', retry: false, complete: false} : hosting, link); await settle(); await settle();
  p.elements.get('start-next').onclick(); await settle(); await settle();
  assert.deepEqual(p.calls, ['status', 'phone-start']);
  assert.equal(p.elements.get('start').hidden, true);
  assert.equal(p.elements.get('phone').hidden, false);
  assert.equal(p.elements.get('phone-name').textContent, 'Cubby-5658');
  assert.equal(p.scanCount(), 0, 'the radio is hosting: nothing may ask it to look');
  p.elements.get('phone-back').onclick(); await settle(); await settle();
  assert.equal(p.elements.get('start').hidden, false);
  assert.equal(link.begun.length, 1, 'the same code is shown again');
  p.elements.get('start-next').onclick(); await settle(); await settle();
  p.elements.get('phone-stop').onclick(); await settle(); await settle();
  assert.equal(p.elements.get('phone').hidden, true);
  assert.equal(p.status(), 'Choose your Wi-Fi network.');
});

test('a phone that scanned the first code is linked once the Cubby is online, and the screen goes to Cubby', async () => {
  let state = hosting;
  const link = fakeLink(), p = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state, link); await settle(); await settle();
  p.elements.get('start-next').onclick(); await settle(); await settle();
  state = {phone: 'joined', retry: false, complete: true};
  link.paired = [{id: 'phone', confirmed: true}];   // the relay had the phone's hello waiting
  await run(p);
  assert.deepEqual(p.went, ['/']);
  assert.equal(p.elements.get('pair').hidden, true);
  assert.equal(p.kept['cubby:setup-code:v1'], undefined);
  assert.equal(link.begun.length, 1, 'a phone linked during Wi-Fi needs no new invitation');
});

test('someone who pressed Next without scanning is shown the page code again after Wi-Fi, and can skip it', async () => {
  let state = hosting;
  const link = fakeLink(), p = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state, link); await settle(); await settle();
  p.elements.get('start-next').onclick(); await settle(); await settle();
  state = {phone: 'joined', retry: false, complete: true};
  await run(p);
  assert.deepEqual(p.went, [], 'still waiting for a phone');
  assert.equal(p.elements.get('pair').hidden, false);
  assert.equal(link.begun.length, 1, 'the same code as the first screen');
  link.paired = [{id: 'phone', confirmed: true}]; link.heard(); await settle();
  assert.deepEqual(p.went, ['/']);
  const q = page([[nearby]], action => action === 'finish' ? {finish: {internet: true, complete: true}} : state, fakeLink()); await settle(); await settle();
  q.elements.get('pair-skip').onclick();
  assert.deepEqual(q.went, ['/']);
});

test('set up later leaves first-time setup for Cubby, and power off takes two presses', async () => {
  const p = page([[nearby]], () => hosting, fakeLink()); await settle(); await settle();
  p.elements.get('power').onclick(); await settle();
  assert.ok(!p.calls.includes('power'), 'one press only arms it');
  assert.equal(p.elements.get('power').textContent, 'Press again to power off');
  p.elements.get('power').onclick(); await settle();
  assert.ok(p.calls.includes('power'));
  p.elements.get('later').onclick(); await settle();
  assert.ok(p.calls.includes('skip'));
  assert.deepEqual(p.went, ['/']);
});

test('a Cubby with no phone link goes straight to the Wi-Fi code', async () => {
  const p = page([[nearby]], () => hosting); await settle(); await settle();
  assert.deepEqual(p.calls, ['status', 'phone-start']);
  assert.equal(p.elements.get('phone').hidden, false);
});

test('from the gear tab the phone can set up Wi-Fi again, even while the Cubby is online', async () => {
  const p = page([[nearby], [nearby]], () => hosting, fakeLink(), undefined, {internet: true, complete: true}); await settle(); await settle();
  assert.equal(p.elements.get('start').hidden, true, 'not first-time setup');
  assert.equal(p.elements.get('phone-start').hidden, false, 'offered although online');
  p.elements.get('phone-start').onclick(); await settle(); await settle();
  assert.ok(p.calls.includes('phone-start'));
  assert.equal(p.elements.get('phone').hidden, false);
  assert.equal(p.elements.get('phone-back').hidden, true, 'no first screen to go back to');
});

test('typing the Wi-Fi with the controller moves on by itself once the Cubby is online', async () => {
  let finished = false;
  const link = fakeLink(); link.paired = [{id: 'phone', confirmed: false}];
  const p = page([[nearby], [nearby]], action => action === 'finish' ? {finish: finished ? {internet: true, complete: true} : {internet: false, complete: false}} : action === 'phone-stop' ? {phone: 'off', retry: false, complete: false} : hosting, link); await settle(); await settle();
  p.elements.get('start-next').onclick(); await settle(); await settle();
  p.elements.get('phone-stop').onclick(); await settle(); await settle();
  p.elements.get('networks').children[0].onclick();
  finished = true; link.paired = [{id: 'phone', confirmed: true}];
  p.elements.get('connect').onclick(); await settle(); await settle(); await run(p);
  assert.ok(p.calls.includes('connect'));
  assert.deepEqual(p.went, ['/'], 'no Continue button to find');
});

test('every wait takes over the screen and counts, and leaves with the wait', async () => {
  const link = fakeLink(), p = page([[nearby]], () => hosting, link); await settle(); await settle();
  assert.ok(!p.showing.has('working'), 'a code to scan is not a wait');
  p.elements.get('start-next').onclick();
  assert.ok(p.showing.has('working'), 'at once, not when the host has answered');
  assert.equal(p.elements.get('working-title').textContent, 'Getting the Wi-Fi code ready…');
  p.tick(); assert.equal(p.elements.get('working-time').textContent, '');
  p.time.now += 65000; p.tick();
  assert.equal(p.elements.get('working-time').textContent, 'Still working · 1:05 · This can take a couple of minutes');
  await settle(); await settle();
  assert.ok(!p.showing.has('working')); assert.equal(p.elements.get('phone').hidden, false);
});

test('joining from the phone shows each step the host reports; a wrong password gives the code and the focus back', async () => {
  let state = hosting;
  const p = page([[nearby]], () => state, fakeLink()); await settle(); await settle();
  p.elements.get('start-next').onclick(); await settle(); await settle();
  const next = async () => { p.timers.shift().callback(); await settle(); await settle(); };
  state = {phone: 'joining', step: 'finding'}; await next();
  assert.ok(p.showing.has('working')); assert.deepEqual(p.steps(), ['now', '', '', '']);
  state = {phone: 'joining', step: 'connecting'}; await next(); assert.deepEqual(p.steps(), ['done', 'now', '', '']);
  state = {phone: 'joining', step: 'checking'}; await next(); assert.deepEqual(p.steps(), ['done', 'done', 'now', '']);
  state = {...hosting, retry: true}; await next();
  assert.ok(!p.showing.has('working')); assert.match(p.status(), /password didn’t work/);
});

test('the wait stays up while Cubby itself is opening', async () => {
  const p = page([[nearby]], () => hosting, fakeLink()); await settle(); await settle();
  p.elements.get('later').onclick(); await settle(); await settle();
  assert.deepEqual(p.went, ['/']); assert.ok(p.showing.has('working'));
  assert.equal(p.elements.get('working-title').textContent, 'Starting Cubby…');
});
