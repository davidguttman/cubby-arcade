/* Adult-only page. Password lives only in the input/request, never storage/logs. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name="cubby-session"]').content;
  // `settings` means the adult came from the hub; otherwise this is required first-run setup.
  let selected = null, pending = false, knownComplete = false, settings = false, focusList = false, board = null;
  // Phone setup: the Cubby hosts its own network and this screen shows the code that joins a phone to it.
  let joining = false;   // the phone has sent a password and the Cubby is trying it
  let phone = false, watching = null, online = false;
  // After a phone gets the Cubby online, the same screen pairs that phone with Cubby's app.
  let ready = false, armed = 0;
  // First-time setup opens on the phone: a code for Cubby's own page, which pairs that phone and walks the
  // adult through the rest. The Wi-Fi code is a separate screen, reached with Next.
  let starting = false, pairing = false, stopPairing = null, pairKnown = null;
  const SETUP_KEY = 'cubby:setup-code:v1';
  const ICONS = {
    bars: '<svg class="bars" viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="16" width="4" height="5" rx="1"/><rect x="8.5" y="12" width="4" height="9" rx="1"/><rect x="14" y="8" width="4" height="13" rx="1"/><rect x="19.5" y="4" width="3" height="17" rx="1"/></svg>',
    tick: '<svg class="tick" viewBox="0 0 24 24" aria-hidden="true"><path d="m4 12 5 5L21 5"/></svg>'
  };
  function message(text, tone) {
    $('status').textContent = text;
    if (tone) $('status').dataset.tone = tone; else delete $('status').dataset.tone;
  }
  // A wait the adult can see. Some take minutes, so the screen says what is happening, how far along it is, and
  // counts: a new Cubby that only sat there would look frozen. It stays up until the operation ends, or, when
  // this page is on its way out (`leaving`), until the next one is drawn.
  let working = null, leaving = false;
  const STEPS = ['Find your Wi-Fi', 'Connect', 'Check the internet'];
  function work(text, step) {
    message(text);
    if (!working) { working = {since: Date.now()}; clock(); }
    document.body.classList.toggle('working', true);
    $('working-title').textContent = text;
    $('working-steps').hidden = step === undefined;
    if (step === undefined || working.step === step) { working.step = step; return; }
    working.step = step;
    $('working-steps').replaceChildren(...(settings ? STEPS : [...STEPS, 'Link your phone']).map((words, index) => {
      const row = document.createElement('li'); row.textContent = words; row.className = index < step ? 'done' : index === step ? 'now' : ''; return row;
    }));
  }
  function clock() {
    const seconds = working ? Math.floor((Date.now() - working.since) / 1000) : 0;
    $('working-time').textContent = seconds < 5 ? '' : 'Still working · ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0') + (seconds >= 20 ? ' · This can take a couple of minutes' : '');
  }
  setInterval(() => { if (working) clock(); }, 1000);
  function rest() { if (leaving) return; working = null; document.body.classList.toggle('working', false); }
  function go(to) { leaving = true; work(to === '/' ? 'Starting Cubby…' : 'Going back…'); location.replace(to); }
  function simulation(value) { $('simulation').hidden = !value; }
  // The password field is for attached keyboards; the controller drives the on-screen keys.
  function visibleButtons() { return [...document.querySelectorAll('button')].filter(b => !b.disabled && b.getClientRects().length); }
  function focusDefault() {
    (starting ? null : pairing ? $('pair-skip') : phone ? $('phone-stop') : selected ? $('keyboard').querySelector('button')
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
      leaving = false;
      message(texts[error.message] || 'Connection check failed. Please retry.', 'bad');
    }
    finally {
      setBusy(false);
      if (!joining) rest();   // before focus goes back: a hidden button cannot take it
      // Disabling controls drops focus; a controller needs it back to keep working.
      if (!focusList && before?.matches?.('button') && before.getClientRects().length) before.focus();
      else focusDefault();
      focusList = false;
    }
  }
  function chrome() {
    // Each first-time screen says what it is for: the phone first, Wi-Fi second.
    const remote = starting || pairing;
    $('title').textContent = selected ? selected.ssid : settings ? 'Wi-Fi' : starting ? 'Set up your Cubby' : pairing ? 'Link your phone' : 'Connect to Wi-Fi';
    $('intro').textContent = remote ? 'Your phone is the grown-up’s remote for this Cubby: its games, players and settings.' : 'Cubby needs internet to finish setup and get games and updates.';
    $('intro').hidden = settings || !!selected;
    $('back').hidden = !selected && !settings;
    $('continue').hidden = settings || !knownComplete || pairing;
    // First-time setup only: leave it for later, or turn the Cubby off, without the hardware button.
    $('later').hidden = $('power').hidden = settings || knownComplete || !!selected || !ready;
    $('start').hidden = !starting; $('phone').hidden = !phone; $('pair').hidden = !pairing; $('phone-start').hidden = starting || phone || pairing || !!selected || (online && !settings);   // from the gear tab, any time: typing on a phone beats the controller
    $('phone-back').hidden = settings;
    document.body.classList.toggle('phoning', starting || phone || pairing);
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
    const tried = joining; joining = false; if (!pending) rest();
    phone = true; leavePassword(); drawCode($('phone-code'), state.code); $('phone-name').textContent = state.ssid || 'Cubby-Setup';
    message(state.retry ? 'That password didn’t work. Join ' + (state.ssid || 'Cubby-Setup') + ' on your phone and try again.' : 'Waiting for your phone…', state.retry ? 'bad' : undefined);
    if (tried && !pending) focusDefault();   // the wait hid the button that had it
    watch();
  }
  function hidePhone() { phone = joining = false; clearTimeout(watching); watching = null; chrome(); }
  // Returns whether this screen now shows the code. A Cubby that cannot host says no, and the controller list is used.
  async function startPhone() {
    if (!window.CubbyQR) return false;
    work('Getting the Wi-Fi code ready…');
    let state; try { state = await request('phone-start'); } catch (_) { return false; }
    if (state.phone !== 'hosting' || !state.code) return false;
    showPhone(state); return true;
  }
  // One code for the whole of setup, kept across a restart: the phone that scanned it is waiting on it,
  // and the Cubby has not been online to hear so. Returns {link, code}, or null on a Cubby with no link.
  async function setupCode() {
    let link = null; try { link = await window.CubbyLink?.ready; } catch (_) {}
    if (!link) return null;
    if (!pairKnown) pairKnown = new Set(link.pairings().filter(each => each.confirmed).map(each => each.id));
    let kept = null; try { kept = JSON.parse(localStorage.getItem(SETUP_KEY)); } catch (_) {}
    if (kept && typeof kept.code === 'string' && Date.now() - kept.made < 23 * 60 * 60 * 1000 && link.pairings().some(each => !each.confirmed)) return {link, code: kept.code};
    try {
      const code = await link.beginPairing({keep: true});
      try { localStorage.setItem(SETUP_KEY, JSON.stringify({code, made: Date.now()})); } catch (_) {}
      return {link, code};
    } catch (_) { return null; }
  }
  const paired = link => link.pairings().some(each => each.confirmed && !(pairKnown || new Set()).has(each.id));
  // Returns whether this screen now shows the first code.
  async function showStart() {
    if (!window.CubbyQR) return false;
    const made = await setupCode(); if (!made) return false;
    drawCode($('start-code'), made.link.pairingAddress(made.code) + '&setup=1');
    starting = true; chrome(); message('Waiting for your phone…'); document.activeElement?.blur?.();
    return true;
  }
  function leave() { pairing = false; stopPairing?.(); stopPairing = null; try { localStorage.removeItem(SETUP_KEY); } catch (_) {} go('/'); }
  // After Wi-Fi. A phone that scanned the first code pairs by itself now that the Cubby is online: wait a
  // little for it. One that never did is shown the code again. Returns whether this screen is still in use.
  async function finishWithPhone() {
    // The sticker may have already linked a phone as Wi-Fi came up.
    const current = await window.CubbyLink?.ready?.catch(() => null);
    if (current && current.pairings().some(each => each.confirmed)) return false;
    const made = await setupCode(); if (!made) return false;
    const link = made.link;
    for (let attempt = 0; attempt < 8; attempt++) {
      try { await link.refresh?.(); } catch (_) {}
      if (paired(link)) { work('Phone linked. Starting Cubby…', 4); return false; }
      work('Connected. Looking for your phone…', 3);
      await new Promise(resolve => setTimeout(resolve, 2000));
    }
    drawCode($('pair-code'), link.pairingAddress(made.code) + '&setup=1');
    rest(); pairing = true; chrome(); message('Wi-Fi is connected.', 'ok');
    const done = () => { if (pairing && paired(link)) leave(); };
    const stop = link.onChange(done);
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
    if (state.phone === 'joining') { joining = true; $('phone-code').replaceChildren(); const step = {finding: 0, connecting: 1, checking: 2}[state.step]; work(['Finding your Wi-Fi…', 'Connecting to your Wi-Fi…', 'Checking the internet…'][step] || 'Joining your Wi-Fi…', step); return watch(); }
    if (state.phone === 'hosting' && state.code) { showPhone(state); return; }
    // Joined, or the Cubby stopped hosting: the ordinary screen says where things stand.
    hidePhone();
    // A phone that got this Cubby online has finished setup: go straight to Cubby, with no button to press.
    const joined = state.phone === 'joined';
    operation(async () => {
      work('Checking the internet…', joined ? 2 : undefined);
      const result = await request('finish'); showResult(result); focusList = true;
      if (joined && result.complete && result.internet) {
        // From the gear tab too, unless a phone is already paired with this Cubby.
        let already = false;
        if (settings) try { already = (await window.CubbyLink?.ready)?.pairings().some(each => each.confirmed) ?? true; } catch (_) { already = true; }
        if (!already && await finishWithPhone()) return;
        if (!settings) { leave(); return; }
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
    leavePassword(); work('Finding Wi-Fi networks…');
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
  $('phone-back').onclick = () => operation(async () => { hidePhone(); focusList = true; await request('phone-stop').catch(() => {}); if (!await showStart()) await scanNetworks(); });
  $('start-next').onclick = () => operation(async () => { starting = false; focusList = true; if (await startPhone()) chrome(); else { chrome(); await scanNetworks(); } });
  // First-time setup that has just got online moves on by itself, whichever way the Wi-Fi was entered:
  // to the phone step if no phone is linked yet, then to Cubby. Nobody is left looking for a button.
  async function advance(result) {
    if (settings || !result.complete || !result.internet) return false;
    work('Connected. Starting Cubby…', 3);
    if (!await finishWithPhone()) leave();
    return true;
  }
  $('verify').onclick = () => operation(async () => { work('Checking the internet…'); const result = await request('finish'); showResult(result); await advance(result); });
  $('connect').onclick = () => operation(async () => {
    if (!selected) return;
    work('Connecting to ' + selected.ssid + '…', 1);
    const password = $('password').value; $('password').value = '';
    await request('connect', {bssid: selected.bssid, password});
    work('Connected. Checking the internet…', 2);
    leavePassword(); const result = await request('finish'); showResult(result);
    if (await advance(result)) return;
    await listNetworks().catch(() => {});
  });
  $('back').onclick = back;
  $('later').onclick = () => operation(async () => { work('Starting Cubby…'); starting = false; hidePhone(); await request('skip'); go('/'); });
  // Two presses, so a stray one never turns it off.
  $('power').onclick = () => {
    if (Date.now() - armed > 4000) { armed = Date.now(); $('power').textContent = 'Press again to power off'; setTimeout(() => { $('power').textContent = 'Power off'; }, 4000); return; }
    operation(async () => { work('Powering off…'); hidePhone(); await request('phone-stop').catch(() => {}); await request('power', {mode: 'poweroff'}); leaving = true; });
  };
  $('pair-skip').onclick = leave;
  $('continue').onclick = () => { $('password').value = ''; go('/'); };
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
    if (working) return;   // nothing to go back from until the wait is over
    if (pairing || starting) return;   // only the buttons move on, never a stray B
    if (phone) $('phone-stop').click();
    else if (selected) { leavePassword(); focusDefault(); }
    else if (settings) go('/#options');
    else if (knownComplete) go('/');
  }
  document.addEventListener('keydown', event => {
    const moves={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
    if (moves[event.key] && document.activeElement !== $('password')) { event.preventDefault(); move(...moves[event.key]); }
    if (event.key === 'Escape') { event.preventDefault(); back(); }
    if (event.key === 'Enter' && starting && !document.activeElement?.matches?.('button')) { event.preventDefault(); $('start-next').onclick(); }
  });
  let lastAction=0, lastButtons=[];
  function poll(now) {
    const pad = [...(navigator.getGamepads?.() || [])].find(p => p?.connected);
    if (pad && !pending) {
      const down=pad.buttons.map(b=>b.pressed);
      const edge = n => down[n] && !lastButtons[n];
      if (edge(9) && starting) $('start-next').onclick();   // START: the phone's guide says so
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
    work('Checking the connection…');
    let result = await request('status');
    settings = !!result.complete;
    // A saved connection can already be online at first boot. Persist the
    // verified onboarding result before offering a route to the launcher.
    if (result.internet && !result.complete) result = await request('finish');
    ready = true; showResult(result);
    window.CubbyUIReady?.();
    // First-time setup starts on the phone; Wi-Fi is the next screen, and the controller is one button from there.
    if (!result.internet && !result.complete && (await showStart() || await startPhone())) { chrome(); focusList = true; return; }
    if (!result.internet) await scanNetworks();
    else await listNetworks().catch(() => {});
  });
})();
