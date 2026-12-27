'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {createInput} = require('../runtime/core/input.js');
const {install} = require('../runtime/core/game-shell.js');

function harness(report) {
  let frame = null, time = 0, pads = [];
  const actions = [];
  const preferences = {get: () => ({keyboard: {}}), subscribe: () => () => {}};
  const target = {CubbyDiagnostic:report, addEventListener() {}, removeEventListener() {}};
  createInput({target, document: null, preferences, navigator: {getGamepads: () => pads},
    requestFrame: fn => { frame = fn; return 1; }, cancelFrame() {},
    onAction: event => actions.push(event.button)});
  return {
    actions,
    pad(pressed = []) { const buttons = Array.from({length: 16}, (_, i) => ({pressed: pressed.includes(i)})); pads = [{index: 0, id: 'pad', buttons, axes: [0, 0]}]; },
    hide() { pads = []; },
    virtual(pressed = []) { pads = [{index: 0, id: 'Cubby virtual controller', buttons: Array.from({length: 16}, (_, i) => ({pressed: pressed.includes(i)})), axes: [0, 0]}]; },
    run(ms) { time += ms; frame(time); },
  };
}

test('the press that reveals a hidden pad is delivered', () => {
  const h = harness();
  h.hide(); h.run(16); h.run(1000);
  h.pad([0]); h.run(16);
  assert.deepEqual(h.actions, ['a']);
  h.run(16);
  assert.deepEqual(h.actions, ['a'], 'one press, no repeat');
  h.pad(); h.run(16); h.pad([0]); h.run(16);
  assert.deepEqual(h.actions, ['a', 'a'], 'later presses still work');
});

test('a button held through navigation does not fire on a pad visible from the start', () => {
  const h = harness();
  h.pad([0]); h.run(16); h.run(1000);
  assert.deepEqual(h.actions, []);
  h.pad(); h.run(16); h.pad([0]); h.run(16);
  assert.deepEqual(h.actions, ['a'], 'accepted after release');
});

test('a button held through navigation does not fire when the pad appears right after load', () => {
  const h = harness();
  h.hide(); h.run(16); h.run(100);
  h.pad([0]); h.run(16); h.run(1000);
  assert.deepEqual(h.actions, []);
});

test('a pad revealed neutral accepts the next press', () => {
  const h = harness();
  h.hide(); h.run(16); h.run(1000);
  h.pad(); h.run(16); h.pad([1]); h.run(16);
  assert.deepEqual(h.actions, ['b']);
});

test('an unused trigger held across a brief reconnect cannot lock out the Store controls', () => {
  const h = harness();
  h.pad(); h.run(16);
  h.hide(); h.run(50);
  h.pad([6]); h.run(16);
  for (const button of [0, 1, 14, 15, 12, 13]) {
    h.pad([6, button]); h.run(16);
    h.pad([6]); h.run(16);
  }
  assert.deepEqual(h.actions, ['a', 'b', 'left', 'right', 'up', 'down']);
});

test('ignoring an unused trigger still requires a held confirm to be released', () => {
  const h = harness();
  h.pad(); h.run(16);
  h.hide(); h.run(50);
  h.pad([6, 0]); h.run(16); h.run(1000);
  assert.deepEqual(h.actions, [], 'no accidental confirmation');
  h.pad([6]); h.run(16);
  h.pad([6, 0]); h.run(16);
  assert.deepEqual(h.actions, ['a']);
});

test('a failed pad read skips that frame without losing held buttons or stopping input', () => {
  const actions = [], reports = [], pad = {index: 0, id: 'pad', buttons: [{pressed: false}, {pressed: false}]};
  let frame, failed = false;
  const target = {addEventListener() {}, removeEventListener() {}};
  const input = createInput({target, navigator: {getGamepads() {
    if (failed) throw Error('pad unavailable');
    return [pad];
  }}, requestFrame(fn) { frame = fn; return 1; }, cancelFrame() { frame = null; },
  onAction: e => actions.push(e.action), onRelease: e => actions.push('release:' + e.action)});
  function tick() { const run = frame; frame = null; run(16); }
  tick();
  failed = true; tick(); // No diagnostics hook.
  failed = false; pad.buttons[0].pressed = true; tick();
  target.CubbyDiagnostic = event => { reports.push(event); throw Error('diagnostics unavailable'); };
  failed = true; tick(); tick();
  failed = false; tick();
  assert.deepEqual(actions, ['confirm']);
  pad.buttons[0].pressed = false; tick();
  pad.buttons[1].pressed = true; tick();
  assert.deepEqual(actions, ['confirm', 'release:confirm', 'back']);
  assert.deepEqual(reports, ['pad-read-error']);
  failed = true; tick(); input.dispose();
  assert.deepEqual(reports, ['pad-read-error', 'pad-read-error']);
  assert.equal(frame, null);
});

// Game pages read pads through the shell, and either poll can run first in a frame.
// revealMs Infinity behaves like the frozen input.js that published games carry.
for (const heldFromLastPage of [false, true]) for (const virtual of [true, false]) for (const frozen of [true, false]) for (const shellFirst of [true, false]) test(`a ${frozen ? 'frozen' : 'current'} input.js ${heldFromLastPage ? 'ignores a held button' : 'hears the revealing press'} through the shell (${virtual ? 'on-screen pad' : 'no pad'} before it, shell polls ${shellFirst ? 'first' : 'second'})`, () => {
  let pads = [];
  const frames = {};
  const env = {document: {readyState: 'complete', hidden: false, hasFocus: () => true,
      createElement: () => ({style: {}, setAttribute() {}, appendChild() {}, addEventListener() {}, focus() {}, remove() {}}), body: {appendChild() {}}},
    navigator: {getGamepads: () => pads}, location: {pathname: '/games/demo/main.html', href: ''},
    addEventListener() {}, removeEventListener() {}, requestAnimationFrame: fn => { frames.shell = fn; return 1; }, cancelAnimationFrame() {},
    dispatchEvent() {}, CustomEvent: class {}, setTimeout: fn => fn()};
  install(env);
  const actions = [];
  createInput({target: {addEventListener() {}, removeEventListener() {}}, document: null,
    preferences: {get: () => ({keyboard: {}}), subscribe: () => () => {}}, navigator: env.navigator,
    requestFrame: fn => { frames.input = fn; return 1; }, cancelFrame() {}, revealMs: frozen ? Infinity : undefined, onAction: event => actions.push(event.button)});
  let time = 0;
  const run = ms => { time += ms; const order = shellFirst ? ['shell', 'input'] : ['input', 'shell']; order.forEach(name => frames[name](time)); };
  // Before any input, game pages read the on-screen pad rather than none.
  if (virtual) pads = [{index: 0, id: 'Cubby virtual controller', buttons: Array.from({length: 16}, () => ({pressed: false})), axes: [0, 0]}];
  const real = pressed => [{index: 0, id: 'pad', buttons: Array.from({length: 16}, (_, i) => ({pressed: pressed && i === 0})), axes: [0, 0]}];
  run(16); run(heldFromLastPage ? 100 : 1000);
  pads = real(true);
  run(16); run(16); run(16);
  assert.deepEqual(actions, heldFromLastPage ? [] : ['a']);
  pads = real(false); run(16); run(16);
  pads = real(true); run(16); run(16); run(16);
  assert.deepEqual(actions, heldFromLastPage ? ['a'] : ['a', 'a'], 'the next press after release always counts');
});

// The hub has no game shell: before the first press it reads host-osd's on-screen
// pad, so the real pad appears under a new id with its revealing button down.
for (const heldFromLastPage of [false, true]) test(`the hub ${heldFromLastPage ? 'ignores a button held from the last page' : 'hears the press that replaces the on-screen pad'}`, () => {
  const h = harness();
  h.virtual();
  h.run(16); h.run(heldFromLastPage ? 100 : 1000);
  h.pad([0]); h.run(16); h.run(16);
  assert.deepEqual(h.actions, heldFromLastPage ? [] : ['a']);
  h.pad(); h.run(16); h.pad([0]); h.run(16);
  assert.deepEqual(h.actions, heldFromLastPage ? ['a'] : ['a', 'a'], 'the next press after release always counts');
});

test('a touch on the on-screen pad still counts, and a later reveal is heard', () => {
  const h = harness();
  h.virtual(); h.run(16); h.run(1000);
  h.virtual([12]); h.run(16); h.virtual(); h.run(16);
  assert.deepEqual(h.actions, ['up']);
  h.run(1000); h.pad([0]); h.run(16);
  assert.deepEqual(h.actions, ['up', 'a']);
});

test('controller diagnostics report transitions, never buttons or identity', () => {
  const events = [], h=harness(event=>events.push(event));
  h.pad(); h.run(16); h.hide(); h.run(16); h.run(16); h.pad([0]); h.run(16); h.run(2500); h.run(2500);
  assert.deepEqual(events, ['pad-lost','pad-returned','pad-wait']);
  assert.deepEqual(h.actions, []);
});
