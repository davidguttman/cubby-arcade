/* Injected before hub/game scripts only on a handheld with diagnostics enabled.
 * The device clock keeps watching for missing pulses if this page stops running. */
(function (win) {
  'use strict';
  const token = win.CubbyDiagnosticSession;
  delete win.CubbyDiagnosticSession;
  if (!token || win.CubbyDiagnostic) return;

  const doc = win.document, now = () => win.performance.now();
  const post = win.fetch.bind(win), pending = [], recent = new Map();
  let sending = false, away = false, asleep = false;
  const visible = () => !away && !asleep && !doc.hidden;

  // One local request at a time, in order. Never send a stale heartbeat,
  // retry a failed request or let a failing page flood the host.
  async function send(event) {
    sending = true;
    while (event && visible()) {
      try {
        await post('/api/diagnostic-event', {
          method: 'POST', redirect: 'error', credentials: 'omit',
          headers: {'Content-Type': 'application/json', 'X-Cubby-Session': token},
          body: JSON.stringify({event}), signal: win.AbortSignal?.timeout?.(3000)
        });
      } catch { /* Diagnostics must not interrupt play. */ }
      event = pending.shift();
    }
    sending = false;
  }
  function report(event, cooldown = 250) {
    if (!visible()) return;
    const time = now();
    if (time - recent.get(event) < cooldown) return;
    recent.set(event, time);
    if (!sending) send(event);
    else if (event !== 'pulse' && pending.length < 8) pending.push(event);
  }
  const hubEvents = new Set(['pad-read-error', 'pad-lost', 'pad-returned', 'pad-wait', 'trash-open', 'trash-shown', 'trash-confirm',
    'trash-cancel', 'trash-wait', 'trash-request', 'trash-done', 'trash-failed']);
  win.CubbyDiagnostic = event => {
    if (hubEvents.has(event)) report(event, event.startsWith('pad-') ? 5000 : 250);
  };
  win.addEventListener('error', () => report('js-error', 5000));
  win.addEventListener('unhandledrejection', () => report('js-rejection', 5000));

  // WebKit can report 'running' with currentTime frozen. Observe the real
  // context, never touching its state, audio graph or playback methods.
  const clocks = new Set();
  function sample(context, clock, time) {
    const state = context.state;
    if (state !== clock.state) {
      clock.state = state;
      clock.value = undefined;
      clock.stalled = false;
      if (['running', 'suspended', 'interrupted', 'closed'].includes(state)) report('audio-' + state);
      if (state === 'closed') clocks.delete(clock);
    }
    if (state !== 'running') return;
    const value = context.currentTime;
    if (value !== clock.value) {
      if (clock.stalled) report('audio-recovered');
      clock.value = value;
      clock.since = time;
      clock.stalled = false;
    } else if (!clock.stalled && time - clock.since >= 1000) {
      clock.stalled = true;
      report('audio-stall');
    }
  }
  function watch(context) {
    // Older engines without WeakRef get state changes only. The interval
    // must never keep a game's context (or decoded buffers) alive.
    const clock = {};
    if (win.WeakRef) {
      clock.ref = new win.WeakRef(context);
      clocks.add(clock);
    }
    const changed = () => { if (visible()) sample(context, clock, now()); };
    context.addEventListener('statechange', changed);
    changed();
  }
  const wrapped = new Map();
  for (const name of ['AudioContext', 'webkitAudioContext']) {
    const Native = win[name];
    if (!Native) continue;
    if (!wrapped.has(Native)) wrapped.set(Native, new Proxy(Native, {
      construct(target, args, newTarget) {
        const context = Reflect.construct(target, args, newTarget);
        try { watch(context); } catch { /* Unsupported observer. */ }
        return context;
      }
    }));
    try { win[name] = wrapped.get(Native); } catch { /* Read-only constructor. */ }
  }

  let tick, pulse;
  function restart() {
    pending.length = 0;
    for (const clock of clocks) { clock.value = undefined; clock.stalled = false; }
    tick = pulse = now();
    report('pulse');
  }
  doc.addEventListener('visibilitychange', restart);
  win.addEventListener('pagehide', () => { away = true; restart(); });
  win.addEventListener('pageshow', () => { if (away) { away = false; restart(); } });
  win.addEventListener('handheld:sleep', () => { asleep = true; restart(); });
  win.addEventListener('handheld:wake', () => { asleep = false; restart(); });
  restart();
  win.setInterval(() => {
    if (!visible()) return;
    const time = now();
    if (time - tick >= 2000) report('ui-delay', 5000);
    tick = time;
    if (time - pulse >= 5000) { pulse = time; report('pulse'); }
    for (const clock of clocks) {
      const context = clock.ref.deref();
      if (context) sample(context, clock, time);
      else clocks.delete(clock);
    }
  }, 500);
})(window);
