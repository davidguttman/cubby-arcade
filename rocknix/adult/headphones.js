(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name="cubby-session"]').content;
  const progress = {
    scan: 'Scanning for headphones…', pair: 'Pairing headphones…', connect: 'Connecting…',
    forget: 'Forgetting headphones…', speaker: 'Switching to the speaker…'
  };
  const errors = {
    unavailable: 'Bluetooth is unavailable. Try again in a moment.',
    busy: 'Cubby is busy. Try again in a moment.',
    scan_failed: 'Couldn’t scan. Try again closer to your headphones.',
    pair_failed: 'Couldn’t pair. Put the headphones in pairing mode and scan again.',
    connect_failed: 'Couldn’t connect. Check the headphones are on and nearby.',
    forget_failed: 'Couldn’t forget these headphones. Try again.',
    audio_failed: 'Couldn’t switch sound output. Try connecting again.'
  };
  let busy = null, scanned = false, ready = false, timer;
  let loading = false, queued, lastStatus;
  let rows = [], listKey, selected;
  const dialog = $('confirm');
  function ask(device) {
    if (busy) return;
    selected = device.address;
    $('name').textContent = device.name;
    dialog.showModal();
    $('cancel').focus();
  }
  $('cancel').onclick = () => dialog.close();
  $('forget').onclick = () => { dialog.close(); request('forget', selected); };
  $('back').onclick = () => dialog.open ? dialog.close() : location.replace('/#options');
  $('speaker').onclick = () => request('speaker');
  $('scan').onclick = () => request('scan');

  function deviceRow(device, active) {
    const {address, name, paired} = device;
    const row = document.createElement('div');
    row.className = 'device';
    const choose = document.createElement('button');
    const label = document.createElement('bdi');
    label.textContent = name;
    const action = document.createElement('strong');
    action.textContent = active ? 'Connected' : paired ? 'Connect' : 'Pair';
    if (active) choose.className = 'connected';
    choose.append(label, action);
    choose.onclick = () => { if (!active) request(paired ? 'connect' : 'pair', address); };
    row.append(choose);
    if (paired) {
      const forget = document.createElement('button');
      forget.textContent = 'Forget';
      forget.setAttribute('aria-label', 'Forget ' + name);
      forget.onclick = () => ask(device);
      row.append(forget);
    }
    return row;
  }
  function renderList(devices, active) {
    const key = JSON.stringify([devices, active]);
    if (key === listKey) return;
    listKey = key;
    // Polling must never move a selection to a different pair, even if the host reorders the list.
    const focus = document.activeElement;
    const before = rows.find(row => row.buttons.includes(focus));
    const nodes = devices.map(d => deviceRow(d, d.address === active));
    rows = nodes.map((node, i) => ({address: devices[i].address, buttons: [...node.children]}));
    $('devices').replaceChildren(...nodes);
    $('discovery').classList.toggle('empty', !rows.length);
    if (before) {
      const after = rows.find(row => row.address === before.address);
      (after?.buttons[before.buttons.indexOf(focus)] || $('scan')).focus();
    }
  }
  function message(text, tone = '') {
    if ($('status').textContent !== text) $('status').textContent = text;
    $('status').dataset.tone = tone;
  }
  function working(operation) {
    busy = operation;
    document.body.classList.toggle('busy', !!busy);
    for (const button of [$('scan'), $('speaker'), ...rows.flatMap(row => row.buttons)]) {
      button.setAttribute('aria-disabled', String(!!busy || button.className === 'connected'));
    }
    if (busy) message(progress[busy]);
  }
  function render(state) {
    const {active, preferred, error} = state;
    // Include a short address only where two sets share a name, including in the confirmation.
    const devices = state.devices.map(d => state.devices.some(other =>
      other.address !== d.address && other.name === d.name)
      ? {...d, name: d.name + ' · ' + d.address.slice(-5)} : d);
    const name = address => devices.find(d => d.address === address)?.name || address;
    const scanDone = busy === 'scan' && !state.busy && !error;
    if (scanDone) scanned = true;
    $('output').textContent = error === 'audio_failed' ? 'Output unavailable' : active ? name(active) : 'Cubby speaker';
    $('detail').textContent = active ? 'Reconnects automatically when turned on.' :
      preferred ? 'Trying to reconnect to ' + name(preferred) + '…' : 'Headphones and speaker remember separate volumes.';
    if (!active && !preferred && document.activeElement === $('speaker')) $('scan').focus();
    $('speaker').hidden = !active && !preferred;
    $('speaker').textContent = active ? 'Use speaker' : 'Stay on speaker';
    renderList(devices, active);
    working(state.busy);
    if (busy) return;
    const first = devices.findIndex(d => !d.paired);
    if (error) message(errors[error] || errors.unavailable, 'bad');
    else if (first >= 0) {
      message('Choose headphones to pair.');
      if (scanDone && document.activeElement === $('scan')) rows[first].buttons[0].focus();
    } else if (scanned) message('No new headphones found. Try pairing mode and scan again.', 'warn');
    else message('Put headphones in pairing mode, then scan.');
  }
  function request(action, address) {
    if (busy) return;
    clearTimeout(timer);
    scanned = false;
    working(action);
    // The host accepts one request at a time. Don't lose a button press during a status read.
    if (loading) queued = {action, address};
    else send({action, address});
  }
  async function send(body = {action: 'status'}) {
    loading = true;
    let state;
    try {
      const response = await fetch('/api/headphones', {
        method: 'POST', cache: 'no-store', body: JSON.stringify(body),
        headers: {'Content-Type': 'application/json', 'X-Cubby-Session': token}
      });
      state = await response.json();
      if (!response.ok) throw Error(state.error);
    } catch (error) {
      state = null;
      lastStatus = null;
      if (!queued) {
        working(null);
        message(errors[error.message] || errors.unavailable, 'bad');
      }
    }
    loading = false;
    if (queued) {
      const next = queued;
      queued = null;
      return send(next);
    }
    if (state && !dialog.open) {
      const key = JSON.stringify(state);
      if (body.action !== 'status' || key !== lastStatus) render(state);
      lastStatus = key;
      if (!ready) { ready = true; window.CubbyUIReady?.(); }
    }
    timer = setTimeout(send, busy ? 600 : 2000);
  }

  function move(dx, dy) {
    const groups = dialog.open ? [[$('cancel'), $('forget')]] :
      [[$('back')], [$('speaker')], [$('scan')], ...rows.map(r => r.buttons)].filter(group => !group[0].hidden);
    const active = document.activeElement;
    const row = Math.max(0, groups.findIndex(group => group.includes(active)));
    const next = groups[row + (dialog.open ? 0 : dy)];
    if (!next) return;
    const col = groups[row].indexOf(active) + dx + (dialog.open ? dy : 0);
    next[Math.max(0, Math.min(col, next.length - 1))].focus();
  }
  const moves = {ArrowUp:[0,-1], ArrowDown:[0,1], ArrowLeft:[-1,0], ArrowRight:[1,0]};
  document.addEventListener('keydown', event => {
    if (moves[event.key]) { event.preventDefault(); move(...moves[event.key]); }
    if (event.key === 'Escape') { event.preventDefault(); $('back').click(); }
  });
  let last;
  function poll() {
    const pad = [...(navigator.getGamepads?.() || [])].find(p => p?.connected);
    const down = pad?.buttons.map(b => b.pressed);
    if (down && pad.axes) {
      down[12] ||= pad.axes[1] < -.6;
      down[13] ||= pad.axes[1] > .6;
      down[14] ||= pad.axes[0] < -.6;
      down[15] ||= pad.axes[0] > .6;
    }
    // Ignore the held A that opened this page.
    if (last && down) {
      const edge = n => down[n] && !last[n];
      if (edge(1)) $('back').click();
      else if (edge(0)) document.activeElement?.click();
      else if (edge(12)) move(0, -1);
      else if (edge(13)) move(0, 1);
      else if (edge(14)) move(-1, 0);
      else if (edge(15)) move(1, 0);
    }
    last = down;
    requestAnimationFrame(poll);
  }
  $('scan').focus();
  requestAnimationFrame(poll);
  send();
})();
