/* Adult-only page. Password lives only in the input/request, never storage/logs. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name="cubby-session"]').content;
  // `settings` means the adult came from the hub; otherwise this is required first-run setup.
  let selected = null, pending = false, knownComplete = false, settings = false, focusList = false, board = null;
  // Phone setup: the Cubby hosts its own network and this screen shows the code that joins a phone to it.
  let phone = false, watching = null, online = false;
  // After a phone gets the Cubby online, the same screen pairs that phone with Cubby's app.
  let ready = false, armed = 0;
  let pairing = false, stopPairing = null, pairCode = null, pairMade = 0, pairKnown = null;
  const ICONS = {
    bars: '<svg class="bars" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="16" width="4" height="5" rx="1"/><rect x="8.5" y="12" width="4" height="9" rx="1"/><rect x="14" y="8" width="4" height="13" rx="1"/><rect x="19.5" y="4" width="3" height="17" rx="1"/></svg>',
    tick: '<svg class="tick" viewBox="0 0 24 24" aria-hidden="true"><path d="m4 12 5 5L21 5"/></svg>'
  };
  function message(text, tone) {
    $('status').textContent = text;
    if (tone) $('status').dataset.tone = tone; else delete $('status').dataset.tone;
  }
  function simulation(value) { $('simulation').hidden = !value; }
  // The password field is for attached keyboards; the controller drives the on-screen keys.
  function visibleButtons() { return [...document.querySelectorAll('button')].filter(b => !b.disabled && b.getClientRects().length); }
  function focusDefault() {
    (pairing ? $('pair-skip') : phone ? $('phone-stop') : selected ? $('keyboard').querySelector('button')
      : !$('continue').hidden ? $('continue')
      : $('networks').querySelector('button') || visibleButtons()[0])?.focus();
  }
  function setBusy(value) {
    pending = value;
    document.body.classList.toggle('busy', value);
    document.querySelectorAll('button,input').forEach(b => { b.disabled = value; });
  }
  async function request(action, fields = {}) {
    const response = await fetch('/api/network', {method: 'POST', cache: 'no-store',
      headers: {'Content-Type': 'application/json', 'X-Cubby-Session': token},
      body: JSON.stringify({action, ...fields})});
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'unavailable');
    simulation(result.simulation);
    return result;
  }
  async function operation(fn) {
    if (pending) return;
    const before = document.activeElement;
    setBusy(true);
    try { await fn(); }
    catch (error) {
      const texts = {connection_failed: 'Could not connect. Check the password and try again.',
        invalid_request: 'Check the Wi-Fi password (8–63 characters for a secured network).',
        unsupported_network: 'This network needs unsupported enterprise or WEP setup. Try a home Wi-Fi network.',
        busy: 'Cubby is busy. Return to the hub and try again.',
        unavailable: 'Wi-Fi is not available yet. Wait a moment, then retry.'};
      message(texts[error.message] || 'Connection check failed. Please retry.', 'bad');
    }
    finally {
      setBusy(false);
      // Disabling controls drops focus; a controller needs it back to keep working.
      if (!focusList && before?.matches?.('button') && before.getClientRects().length) before.focus();
      else focusDefault();
      focusList = false;
    }
  }
  function chrome() {
    $('title').textContent = selected ? selected.ssid : settings ? 'Wi-Fi' : 'Connect Cubby';
    $('intro').hidden = settings || !!selected;
    $('back').hidden = !selected && !settings;
    $('continue').hidden = settings || !knownComplete || pairing;
    // First-time setup only: leave it for later, or turn the Cubby off, without the hardware button.
    $('later').hidden = $('power').hidden = settings || knownComplete || !!selected || !ready;
    $('phone').hidden = !phone; $('pair').hidden = !pairing; $('phone-start').hidden = phone || pairing || !!selected || online;
    document.body.classList.toggle('phoning', phone || pairing);
    document.body.classList.toggle('can-leave', !!selected || knownComplete);
    document.body.classList.toggle('entering', !!selected);
  }
  function showResult(result) {
    knownComplete = result.complete || knownComplete; online = !!result.internet;
    chrome();
    if (result.internet) message('Internet is working. Cubby can get games and updates.', 'ok');
    else if (knownComplete) message('You are offline. Installed games still work; downloads wait for internet.', 'warn');
    else message('Internet is not available. Connect Wi-Fi, then check again.', 'warn');
  }
  function drawCode(target, text) {
    const squares = window.CubbyQR.matrix(text), size = squares.length + 8; let path = '';
    squares.forEach((row, y) => row.forEach((dark, x) => { if (dark) path += 'M' + (x + 4) + ' ' + (y + 4) + 'h1v1h-1z'; }));
    target.innerHTML = '<svg viewBox="0 0 ' + size + ' ' + size + '" shape-rendering="crispEdges"><rect width="' + size + '" height="' + size + '" fill="#fff" stroke="none"/><path d="' + path + '" fill="#000" stroke="none"/></svg>';
  }
  function showPhone(state) {
    phone = true; leavePassword(); drawCode($('phone-code'), state.code); $('phone-name').textContent = state.ssid || 'Cubby-Setup';
    message(state.retry ? 'That password didn’t work. Join ' + (state.ssid || 'Cubby-Setup') + ' on your phone and try again.' : state.held ? 'Got your Wi-Fi. Press Continue on your phone.' : 'Waiting for your phone…', state.retry ? 'bad' : state.held ? 'ok' : undefined);
    watch();
  }
  function hidePhone() { phone = false; clearTimeout(watching); watching = null; chrome(); }
  // Returns whether this screen now shows the code. A Cubby that cannot host says no, and the controller list is used.
  async function startPhone() {
    if (!window.CubbyQR) return false;
    message('Getting ready for your phone…');
    let state; try { state = await request('phone-start'); } catch (_) { return false; }
    if (state.phone !== 'hosting' || !state.code) return false;
    showPhone(state); await offerApp(); return true;
  }
  // The phone's own page gets the app's link, so one scan does Wi-Fi and pairing. An unused code
  // stops working after ten minutes, so a screen left waiting makes a new one.
  async function offerApp() {
    if (pairCode && Date.now() - pairMade < 5 * 60 * 1000) return;
    try {
      const link = await window.CubbyLink?.ready; if (!link) return;
      // Who was paired before any code was shown: a phone can finish pairing before this screen gets to its last step.
      if (!pairKnown) pairKnown = new Set(link.pairings().filter(each => each.confirmed).map(each => each.id));
      const code = await link.beginPairing();
      await request('phone-link', {link: link.pairingAddress(code)});
      pairCode = code; pairMade = Date.now();
    } catch (_) { /* The Cubby's screen still offers the code after it is online. */ }
  }
  function leave() { pairing = false; stopPairing?.(); stopPairing = null; location.replace('/'); }
  // Returns whether this screen now shows the app's code. Without a link, or a way to reach it, setup just ends.
  async function startPairing(finishing) {
    let link = null; try { link = await window.CubbyLink?.ready; } catch (_) {}
    if (!link) return false;
    let code = pairCode && Date.now() - pairMade < 9 * 60 * 1000 ? pairCode : null;
    for (let attempt = 0; attempt < 3 && !code; attempt++) {
      try { code = await link.beginPairing(); } catch (_) { await new Promise(resolve => setTimeout(resolve, 3000)); }
    }
    if (!code) return false;
    const known = pairKnown || new Set(link.pairings().filter(each => each.confirmed).map(each => each.id));
    const paired = () => link.pairings().some(each => each.confirmed && !known.has(each.id));
    if (paired()) return false;   // already done on the phone: nothing left to show, go to Cubby
    drawCode($('pair-code'), link.pairingAddress(code));
    // A phone that reached its own browser is finishing by itself: the code is only there in case it does not.
    if (finishing) { $('pair-title').textContent = 'Finishing on your phone'; $('pair-text').textContent = 'Your phone is opening the Cubby app. This screen moves on when it has.'; $('pair-note').textContent = 'Nothing happening? Point your phone’s camera at this code.'; }
    pairing = true; chrome(); message('Wi-Fi is connected.', 'ok');
    const done = () => { if (pairing && paired()) { message('Phone paired. Starting Cubby…', 'ok'); leave(); } };
    const stop = link.onChange(done);
    // Also look for itself: a change heard while this page was busy must not be missed.
    const looking = setInterval(async () => { try { await link.refresh?.(); } catch (_) {} done(); }, 2000);
    stopPairing = () => { stop(); clearInterval(looking); };
    return true;
  }
  function watch() { clearTimeout(watching); watching = setTimeout(check, 2000); }
  async function check() {
    watching = null;
    if (!phone) return;
    if (pending) return watch();
    let state; try { state = await request('phone-status'); } catch (_) { return watch(); }
    if (!phone) return;
    if (state.phone === 'joining') { $('phone-code').replaceChildren(); message('Joining your Wi-Fi… This can take a couple of minutes.'); return watch(); }
    if (state.phone === 'hosting' && state.code) { showPhone(state); await offerApp(); return; }
    // Joined, or the Cubby stopped hosting: the ordinary screen says where things stand.
    hidePhone();
    // A phone that got this Cubby online has finished setup: go straight to Cubby, with no button to press.
    const joined = state.phone === 'joined';
    operation(async () => {
      const result = await request('finish'); showResult(result); focusList = true;
      if (joined && result.complete && result.internet) {
        // From the gear tab too, unless a phone is already paired with this Cubby.
        let paired = false;
        if (settings) try { paired = (await window.CubbyLink?.ready)?.pairings().some(each => each.confirmed) ?? true; } catch (_) { paired = true; }
        if (!paired) { message('Connected. Getting the next step ready…', 'ok'); if (await startPairing(!!state.browser)) return; }
        if (!settings) { message('Connected. Starting Cubby…', 'ok'); location.replace('/'); return; }
      }
      if (!result.internet) await scanNetworks();
    });
  }
  function choose(entry) {
    if (!entry.supported) { message('Enterprise and WEP networks are not supported. Choose a home Wi-Fi network.', 'bad'); return; }
    selected = entry;
    $('password').value = '';
    $('password-panel').hidden = false;
    chrome();
    // Cubby's shared on-screen keyboard (runtime/core/keyboard.js) types the password.
    board = window.HandheldKeyboard.create({container: $('keyboard'), field: $('password'), layout: 'password'});
    if (!entry.security || entry.security === '--') message('This is an open network. Press Connect; no password is needed.');
    else message('Enter the Wi-Fi password with the controller.');
    focusDefault();
  }
  function leavePassword() {
    selected = null; $('password').value = ''; $('password-panel').hidden = true;
    chrome();
  }
  function networkRow(entry) {
    const button = document.createElement('button');
    button.className = 'network' + (entry.connected ? ' connected' : '');
    button.innerHTML = ICONS.bars;
    button.firstChild.dataset.level = Math.max(1, Math.ceil(entry.signal / 25));
    const name = document.createElement('span'); name.className = 'name'; name.textContent = entry.ssid;
    const detail = document.createElement('small'); detail.textContent = entry.connected ? 'Connected' : entry.security && entry.security !== '--' ? entry.security : 'Open';
    button.append(name, detail);
    if (entry.connected) button.insertAdjacentHTML('beforeend', ICONS.tick);
    button.onclick = () => choose(entry);
    return button;
  }
  async function listNetworks() {
    const {networks} = await request('scan');
    $('networks').replaceChildren(...networks.map(networkRow));
    return networks;
  }
  async function scanNetworks() {
    leavePassword(); message('Finding Wi-Fi networks…');
    let networks = await listNetworks();
    // An early successful scan can still be empty. Give discovery two more
    // chances before asking the adult to retry; keep this one operation busy.
    for (const delay of [1000, 2000]) {
      if (networks.length) break;
      await new Promise(resolve => setTimeout(resolve, delay));
      networks = await listNetworks();
    }
    focusList = true;
    const result = await request('status');
    showResult(result);
    if (!networks.length) message('No networks found. Move closer to the router and retry.', 'warn');
    else if (!result.internet && !knownComplete) message('Choose your Wi-Fi network.');
  }
  $('rescan').onclick = () => operation(scanNetworks);
  $('phone-start').onclick = () => operation(async () => { if (await startPhone()) { chrome(); focusList = true; } else message('Phone setup isn’t available right now. Use the controller.', 'warn'); });
  $('phone-stop').onclick = () => operation(async () => { hidePhone(); focusList = true; await request('phone-stop').catch(() => {}); await scanNetworks(); });
  $('verify').onclick = () => operation(async () => { message('Checking internet access…'); showResult(await request('finish')); });
  $('connect').onclick = () => operation(async () => {
    if (!selected) return;
    message('Connecting… This can take a couple of minutes.');
    const password = $('password').value; $('password').value = '';
    await request('connect', {bssid: selected.bssid, password});
    leavePassword(); showResult(await request('finish'));
    await listNetworks().catch(() => {});
  });
  $('back').onclick = back;
  $('later').onclick = () => operation(async () => { hidePhone(); await request('skip'); location.replace('/'); });
  // Two presses, so a stray one never turns it off.
  $('power').onclick = () => {
    if (Date.now() - armed > 4000) { armed = Date.now(); $('power').textContent = 'Press again to power off'; setTimeout(() => { $('power').textContent = 'Power off'; }, 4000); return; }
    operation(async () => { hidePhone(); await request('phone-stop').catch(() => {}); message('Powering off…'); await request('power', {mode: 'poweroff'}); });
  };
  $('pair-skip').onclick = leave;
  $('continue').onclick = () => { $('password').value = ''; location.replace('/'); };
  function move(dx, dy) {
    const buttons = visibleButtons(), active = document.activeElement;
    if (!buttons.length) return;
    if (!buttons.includes(active)) { buttons[0].focus(); return; }
    const a = active.getBoundingClientRect(), ax = a.x+a.width/2, ay=a.y+a.height/2;
    const candidates = buttons.filter(b => b !== active).map(button => {
      const r=button.getBoundingClientRect(), x=r.x+r.width/2-ax, y=r.y+r.height/2-ay;
      return {button, x,y, score: Math.hypot(x,y) + Math.abs(dx ? y : x)*3};
    }).filter(c => dx ? c.x*dx>2 : c.y*dy>2).sort((a,b)=>a.score-b.score);
    candidates[0]?.button.focus(); document.activeElement?.scrollIntoView({block:'nearest'});
  }
  function back() {
    if (pairing) return;   // only the button skips, never a stray B
    if (phone) $('phone-stop').click();
    else if (selected) { leavePassword(); focusDefault(); }
    else if (settings) location.replace('/#options');
    else if (knownComplete) location.replace('/');
  }
  document.addEventListener('keydown', event => {
    const moves={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
    if (moves[event.key] && document.activeElement !== $('password')) { event.preventDefault(); move(...moves[event.key]); }
    if (event.key === 'Escape') { event.preventDefault(); back(); }
  });
  let lastAction=0, lastButtons=[];
  function poll(now) {
    const pad = [...(navigator.getGamepads?.() || [])].find(p => p?.connected);
    if (pad && !pending) {
      const down=pad.buttons.map(b=>b.pressed);
      const edge = n => down[n] && !lastButtons[n];
      if (edge(0)) document.activeElement?.click();
      if (edge(1)) back();
      if ((edge(4) || edge(5)) && selected) board?.toggleCase();
      if (edge(9) && selected) $('connect').click();
      if (now-lastAction > 170) {
        if (down[12] || pad.axes[1] < -.6) { move(0,-1); lastAction=now; }
        else if (down[13] || pad.axes[1] > .6) { move(0,1); lastAction=now; }
        else if (down[14] || pad.axes[0] < -.6) { move(-1,0); lastAction=now; }
        else if (down[15] || pad.axes[0] > .6) { move(1,0); lastAction=now; }
      }
      lastButtons=down;
    }
    requestAnimationFrame(poll);
  }
  requestAnimationFrame(poll);
  operation(async () => {
    let result = await request('status');
    settings = !!result.complete;
    // A saved connection can already be online at first boot. Persist the
    // verified onboarding result before offering a route to the launcher.
    if (result.internet && !result.complete) result = await request('finish');
    ready = true; showResult(result);
    window.CubbyUIReady?.();
    // First-time setup starts with the phone; the controller is one button away.
    if (!result.internet && !result.complete && await startPhone()) { chrome(); focusList = true; return; }
    if (!result.internet) await scanNetworks();
    else await listNetworks().catch(() => {});
  });
})();
