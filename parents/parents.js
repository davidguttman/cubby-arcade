/* Generic phone dashboard. Games declare their own companion in their release
 * manifest; the paired Cubby advertises only its installed versions. No catalog,
 * game-specific route, or game-specific code belongs here. */
(function (win) {
  'use strict';
  const doc = win.document, app = doc.getElementById('app');
  let active = null, sticker = null;
/* look:icons drawn by scripts/look/build.py */
  const LINES = {
    back: 'M13 2h2v1h-2zM13 21h2v1h-2zM12 3h4v1h-4zM12 20h4v1h-4zM11 4h5v1h-5zM11 19h5v1h-5zM10 5h5v1h-5zM10 18h5v1h-5zM9 6h5v1h-5zM9 17h5v1h-5zM8 7h5v1h-5zM8 16h5v1h-5zM7 8h5v1h-5zM7 15h5v1h-5zM6 9h5v1h-5zM6 14h5v1h-5zM5 10h18v1h-18zM5 13h18v1h-18zM4 11h19v2h-19z',
    next: 'M8 3h2v1h-2zM8 20h2v1h-2zM7 4h4v1h-4zM7 19h4v1h-4zM7 5h5v1h-5zM7 18h5v1h-5zM8 6h5v1h-5zM8 17h5v1h-5zM9 7h5v1h-5zM9 16h5v1h-5zM10 8h5v1h-5zM10 15h5v1h-5zM11 9h5v1h-5zM11 14h5v1h-5zM12 10h5v1h-5zM12 13h5v1h-5zM13 11h5v2h-5z',
    raise: 'M11 7h2v1h-2zM10 8h4v1h-4zM9 9h6v1h-6zM8 10h8v1h-8zM7 11h10v1h-10zM6 12h5v1h-5zM13 12h5v1h-5zM5 13h5v1h-5zM14 13h5v1h-5zM4 14h5v1h-5zM15 14h5v1h-5zM4 15h4v1h-4zM16 15h4v1h-4zM5 16h2v1h-2zM17 16h2v1h-2z',
    lower: 'M5 7h2v1h-2zM17 7h2v1h-2zM4 8h4v1h-4zM16 8h4v1h-4zM4 9h5v1h-5zM15 9h5v1h-5zM5 10h5v1h-5zM14 10h5v1h-5zM6 11h5v1h-5zM13 11h5v1h-5zM7 12h10v1h-10zM8 13h8v1h-8zM9 14h6v1h-6zM10 15h4v1h-4zM11 16h2v1h-2z',
    pencil: 'M14 3h3v1h-3zM13 4h5v1h-5zM13 12h5v1h-5zM12 5h7v1h-7zM11 6h9v1h-9zM11 7h10v1h-10zM10 8h11v1h-11zM9 9h12v1h-12zM8 10h4v1h-4zM14 10h6v1h-6zM7 11h4v1h-4zM14 11h5v1h-5zM6 12h4v1h-4zM5 13h4v1h-4zM12 13h5v1h-5zM4 14h4v1h-4zM11 14h5v1h-5zM3 15h4v1h-4zM10 15h5v1h-5zM3 16h3v1h-3zM9 16h5v1h-5zM3 17h2v1h-2zM8 17h5v1h-5zM3 18h9v1h-9zM3 19h8v1h-8zM3 20h7v1h-7zM3 21h5v1h-5z',
    check: 'M20 3h2v1h-2zM19 4h4v1h-4zM18 5h5v1h-5zM17 6h5v1h-5zM16 7h5v1h-5zM15 8h5v1h-5zM14 9h5v1h-5zM3 10h2v1h-2zM13 10h5v1h-5zM2 11h4v1h-4zM12 11h5v1h-5zM2 12h5v1h-5zM11 12h5v1h-5zM3 13h5v1h-5zM10 13h5v1h-5zM4 14h10v1h-10zM5 15h8v1h-8zM6 16h6v1h-6zM7 17h4v1h-4zM8 18h2v1h-2z'};
  const PICTURES = {
    home: '<path fill="#261642" d="M7 0h2v1h-2zM6 1h1v1h-1zM6 11h1v4h-1zM9 1h1v1h-1zM9 11h1v4h-1zM5 2h1v1h-1zM10 2h1v1h-1zM4 3h1v1h-1zM11 3h1v1h-1zM3 4h1v1h-1zM12 4h1v1h-1zM2 5h1v1h-1zM2 8h1v7h-1zM13 5h1v1h-1zM13 8h1v7h-1zM1 6h1v1h-1zM14 6h1v1h-1zM0 7h16v1h-16zM6 10h4v1h-4zM2 15h12v1h-12z"/><path fill="#ff6ec7" d="M7 1h2v1h-2zM6 2h4v1h-4zM5 3h6v1h-6zM4 4h8v1h-8zM3 5h10v1h-10zM2 6h12v1h-12z"/><path fill="#fff" d="M3 8h10v2h-10zM3 10h3v5h-3zM10 10h3v5h-3z"/><path fill="#f9f871" d="M7 11h2v4h-2z"/>',
    games: '<path fill="#261642" d="M0 0h7v1h-7zM0 6h7v1h-7zM0 9h7v1h-7zM0 15h7v1h-7zM9 0h7v1h-7zM9 6h7v1h-7zM9 9h7v1h-7zM9 15h7v1h-7zM0 1h1v5h-1zM0 10h1v5h-1zM6 1h1v5h-1zM6 10h1v5h-1zM9 1h1v5h-1zM9 10h1v5h-1zM15 1h1v5h-1zM15 10h1v5h-1z"/><path fill="#ff6ec7" d="M1 1h5v1h-5zM1 3h5v3h-5zM1 2h1v1h-1zM3 2h3v1h-3z"/><path fill="#5ffbf1" d="M10 1h5v1h-5zM10 3h5v3h-5zM10 2h1v1h-1zM12 2h3v1h-3z"/><path fill="#fff" d="M2 2h1v1h-1zM2 11h1v1h-1zM11 2h1v1h-1zM11 11h1v1h-1z"/><path fill="#f9f871" d="M1 10h5v1h-5zM1 12h5v3h-5zM1 11h1v1h-1zM3 11h3v1h-3z"/><path fill="#8b9aff" d="M10 10h5v1h-5zM10 12h5v3h-5zM10 11h1v1h-1zM12 11h3v1h-3z"/>',
    feeds: '<path fill="#261642" d="M5 0h6v1h-6zM4 1h2v1h-2zM10 1h2v1h-2zM4 2h1v2h-1zM11 2h1v2h-1zM11 6h1v1h-1zM1 4h14v1h-14zM1 15h14v1h-14zM1 5h1v10h-1zM14 5h1v8h-1zM14 14h1v1h-1zM3 6h1v1h-1z"/><path fill="#5ffbf1" d="M2 5h10v1h-10zM13 5h1v1h-1zM2 6h1v1h-1zM4 6h7v1h-7zM12 6h2v1h-2zM12 10h2v1h-2zM2 7h12v1h-12zM2 14h12v1h-12zM2 8h4v2h-4zM2 12h4v1h-4zM10 8h4v2h-4zM10 12h4v1h-4zM2 10h2v1h-2zM2 11h3v1h-3zM11 11h3v1h-3zM2 13h5v1h-5zM9 13h6v1h-6z"/><path fill="#fff" d="M12 5h1v1h-1z"/><path fill="#ff6ec7" d="M6 8h4v2h-4zM6 12h4v1h-4zM4 10h8v1h-8zM5 11h6v1h-6zM7 13h2v1h-2z"/>',
    settings: '<path fill="#261642" d="M6 0h4v1h-4zM6 5h4v1h-4zM6 10h4v1h-4zM6 15h4v1h-4zM2 1h2v1h-2zM2 14h2v1h-2zM6 1h1v1h-1zM6 14h1v1h-1zM9 1h1v1h-1zM9 14h1v1h-1zM12 1h2v1h-2zM12 14h2v1h-2zM1 2h1v2h-1zM1 12h1v2h-1zM4 2h3v1h-3zM4 13h3v1h-3zM9 2h3v1h-3zM9 13h3v1h-3zM14 2h1v2h-1zM14 12h1v2h-1zM2 4h1v2h-1zM2 10h1v2h-1zM13 4h1v2h-1zM13 10h1v2h-1zM0 6h3v1h-3zM0 9h3v1h-3zM5 6h1v4h-1zM10 6h1v4h-1zM13 6h3v1h-3zM13 9h3v1h-3zM0 7h1v2h-1zM15 7h1v2h-1z"/><path fill="#8b9aff" d="M7 1h2v2h-2zM7 13h2v2h-2zM2 2h2v1h-2zM2 13h2v1h-2zM12 2h2v1h-2zM12 13h2v1h-2zM2 3h12v1h-12zM2 12h12v1h-12zM3 4h10v1h-10zM3 11h10v1h-10zM3 5h3v1h-3zM3 10h3v1h-3zM10 5h3v1h-3zM10 10h3v1h-3zM3 6h2v1h-2zM3 9h2v1h-2zM11 6h2v1h-2zM11 9h2v1h-2zM1 7h4v2h-4zM11 7h4v2h-4z"/><path fill="#e8e0f7" d="M6 6h4v4h-4z"/>'};
/* look:end */
  function line(name) { return '<svg class="px" viewBox="0 0 24 24" aria-hidden="true"><path d="' + LINES[name] + '"/></svg>'; }
  // Cubby himself, and a player's picture. A picture this app doesn't know is shown as Cubby.
  const CUBBY = '<img class="cubby-art" src="icons/cubby.svg" alt="" width="56" height="65">';
  function face(parent, avatar) { const known = win.HandheldAvatars?.ids.includes(avatar); add(parent, 'span', '', 'face' + (known ? '' : ' cubby')).innerHTML = known ? win.HandheldAvatars.svg(avatar) : CUBBY; }
  function add(parent, tag, text, cls) { const node = doc.createElement(tag); if (text) node.textContent = text; if (cls) node.className = cls; parent.appendChild(node); return node; }
  function head() { add(app, 'header').innerHTML = '<h1><img class="logo" src="icons/logo.png" alt="Cubby Arcade" width="177" height="65"></h1>'; }
  // A button that goes back, and the arrow on a row that opens something.
  function backTo(parent, label, cls) { const back = add(parent, 'button', '', cls); back.type = 'button'; add(back, 'span', '', 'icon').innerHTML = line('back'); add(back, 'span', label); return back; }
  function chevron(row) { add(row, 'span', '', 'chevron').innerHTML = line('next'); }
  function pen(row) { add(row, 'span', '', 'pen').innerHTML = line('pencil'); }
  const phoneStep = 'Choose Parent app (the phone icon), then Add a phone.';
  function unpaired(note) {
    app.replaceChildren(); head();
    const card = add(app, 'section', '', 'card');
    add(card, 'h2', 'Pair with a Cubby');
    add(card, 'p', note || 'This phone isn’t paired with a Cubby yet.');
    if (!note) {
      add(card, 'p', 'Scan the sticker marked CB- on the bottom, or use the screen code:', 'hint');
      const steps = add(card, 'ol'); for (const step of ['On the Cubby, open the gear tab and answer the question.', phoneStep, 'Scan the code with this phone’s camera.']) add(steps, 'li', step);
    }
    pasteInstead(card);
    // A home-screen app that opened with no Cubbies: say what it was handed, so a failed carry can be understood.
    if (win.CubbyCarryNote) add(card, 'p', 'Home-screen app. Handed over from the browser: ' + win.CubbyCarryNote + '.', 'hint carry-note');
  }
  // A row that opens in place. The page is drawn again whenever a Cubby says something, so what is open is kept here.
  const opened = new Set();
  function fold(parent, key, label, cls) {
    const box = add(parent, 'details', '', 'fold' + (cls ? ' ' + cls : '')); box.open = opened.has(key);
    add(box, 'summary', label);
    box.addEventListener('toggle', () => { if (box.open) opened.add(key); else opened.delete(key); });
    return box;
  }
  function pasteInstead(parent) { pairingAction(fold(parent, 'paste', 'Paste a link instead', 'plain')); }
  // The same action adds a first or another Cubby without hiding known devices.
  function pairingAction(parent) {
    const paste = add(parent, 'button', 'Paste pairing link', 'paste-pairing'); paste.type = 'button';
    add(parent, 'p', 'Point your camera at the sticker or screen code. Copy the link before opening it, then paste it here.', 'hint');
    const error = add(parent, 'p', '', 'hint'); error.hidden = true; error.setAttribute('role', 'status');
    paste.addEventListener('click', async () => {
      const text = win.prompt('Paste the Cubby link from your camera’s QR preview');
      if (!text) return;
      error.hidden = true;
      try {
        const parsed = win.CubbyParsePairingLink(text);
        let relay = null; try { relay = win.localStorage.getItem('cubby:parent-link:relay'); } catch (_) {}
        if (parsed.relay && parsed.relay !== relay) {
          // The transport reads its relay at startup. Restart only this app;
          // pairing.js consumes and clears the transient fragment immediately.
          win.history.replaceState(null, '', win.location.pathname + '#pair=' + parsed.code + '&relay=' + encodeURIComponent(parsed.relay) + (parsed.setup ? '&setup=1' : ''));
          win.location.reload();
          return;
        }
        const link = await win.CubbyLink.ready;
        if (!link) throw Error('Pairing unavailable');
        if (parsed.serial) return startSticker(link, parsed.serial);
        if (sticker) { await link.cancelBuddy?.(); sticker = null; }
        const room = await link.acceptPairing(parsed.code, parsed.setup ? {keep: true} : undefined);
        if (link.pairings().some(item => item.id === room)) show(link, room); else render(link);
      } catch (_) {
        error.textContent = 'That link couldn’t be used. Show a fresh Cubby code and copy its camera preview link before opening it. Your existing pairings are unchanged.';
        error.hidden = false;
      }
    });
  }

  // The sticker request is separate from existing Cubbies. A status update from
  // another Cubby must not navigate away while Wi-Fi setup or approval is pending.
  async function startSticker(link, serial) {
    const scan = sticker = {serial};
    if (serial) {
      try { await link.requestBuddy(serial); } catch (_) { scan.failed = true; }
    }
    if (sticker === scan) render(link);
  }
  function stickerPage(link) {
    const {serial, failed} = sticker, request = link.buddyRequest?.();
    const status = !serial ? 'invalid' : failed ? 'error' : request?.serial === serial ? request.status : 'searching';
    if (status === 'paired' && link.pairings().some(item => item.id === request.room)) {
      sticker = null;
      link.cancelBuddy().catch(() => {});
      return show(link, request.room);
    }
    const stamp = status + ':' + request?.number;
    if (sticker.drawn === stamp) return;
    sticker.drawn = stamp;
    app.classList?.remove('with-tabs'); app.classList?.add('inner'); app.replaceChildren(); head();
    const card = add(app, 'section', '', 'card');
    const trouble = {invalid:'Invalid sticker link', error:'Couldn’t reach this Cubby', denied:'Pairing declined', expired:'Request expired'}[status];
    const title = add(card, 'h2', trouble || (status === 'waiting' ? 'Waiting for approval' : 'Finding your Cubby…'), 'big');
    title.setAttribute('role', 'status');
    if (serial) add(card, 'p', serial, 'hint');
    if (status === 'waiting') {
      add(card, 'p', request.number, 'pair-number');
      add(card, 'p', 'Ask the owner to approve this number in the parent app, or open the gear tab on the Cubby and choose Parent app.');
    } else if (status === 'connecting') {
      add(card, 'p', 'Keep the Cubby on while this phone connects.');
    } else if (!trouble) {
      const steps = add(card, 'ol');
      add(steps, 'li', 'Turn on your Cubby.');
      add(steps, 'li', 'For first setup, press START on the Cubby. Scan the Wi-Fi code and choose your network, or use the controller.');
      add(steps, 'li', 'Come back here when the Cubby is online.');
    } else if (serial) {
      const retry = add(card, 'button', 'Try again', 'update-now');
      retry.addEventListener('click', () => startSticker(link, serial));
    }
    const fallback = fold(card, 'screen-code', 'Use a screen code instead', 'plain');
    add(fallback, 'p', 'Scan the code on the first setup screen. Already set up? Open the gear tab and answer the question. ' + phoneStep + ' Scan the code.', 'hint');
    pairingAction(fallback);
    const cancel = add(card, 'button', 'Cancel', 'quiet');
    cancel.addEventListener('click', async () => {
      sticker = null;
      try { await link.cancelBuddy?.(); } finally { render(link); }
    });
  }

  function openCompanion(link, cubby, game) {
    if (active) return;
    app.replaceChildren();
    const panel = add(app, 'section', '', 'companion-panel');
    const bar = add(panel, 'div', '', 'companion-bar');
    const back = backTo(bar, 'Back', 'companion-back');
    add(bar, 'span', game.companion.title || game.id, 'companion-title');
    const status = add(panel, 'p', 'Opening game controls…', 'hint companion-status'); status.setAttribute('role', 'status');
    const retry = add(panel, 'button', 'Try again', 'companion-retry'); retry.hidden = true;
    const frame = add(panel, 'iframe', '', 'companion-frame');
    frame.title = (game.companion.title || game.id) + ' controls for ' + (cubby.name || 'Cubby');
    frame.setAttribute('sandbox', 'allow-scripts allow-same-origin allow-forms allow-modals');
    frame.referrerPolicy = 'no-referrer';
    let bridge = null, timer = null, firstLoad = true;
    function stop() { clearTimeout(timer); bridge?.close(); bridge = null; }
    function close() {
      if (!active) return;
      active = null; stop(); frame.remove(); app.classList?.remove('with-companion'); render(link);
    }
    function failed(message) { if (!active) return; clearTimeout(timer); status.textContent = message; status.hidden = false; retry.hidden = false; }
    function connect() {
      stop();
      try {
        bridge = win.CubbyCompanionHost.connect(win, {frame, link, game: game.id, peer: cubby.id, url: game.companion.url,
          onReady() { clearTimeout(timer); status.hidden = true; retry.hidden = true; },
          onClose(reason) { if (active) failed(reason); }});
        timer = setTimeout(() => { failed('These controls couldn’t connect. Check your connection and try again.'); }, 15000);
        return true;
      } catch (_) { failed('These game controls can’t open inside Cubby. The game needs an updated companion.'); return false; }
    }
    active = {close}; app.classList?.add('with-companion');
    back.addEventListener('click', () => { if (win.history?.state?.cubbyCompanion) win.history.back(); else close(); });
    retry.addEventListener('click', () => { status.textContent = 'Opening game controls…'; retry.hidden = true; firstLoad = true; if (connect()) frame.src = game.companion.url; });
    frame.addEventListener('load', () => { if (firstLoad) { firstLoad = false; return; } connect(); });
    frame.addEventListener('error', () => failed('Couldn’t load these game controls. Check your connection and try again.'));
    if (connect()) frame.src = game.companion.url;
    win.history?.pushState({...place(), up: depth() + 1, cubbyCompanion: true}, '', win.location.pathname);
    back.focus?.();
  }
  // A Cubby's own game feeds, changed from here. The Cubby says what each player has; a
  // change is sent whole and shown at once, marked as waiting until the Cubby has dealt
  // with it. It takes changes on its home screen, so that can be a while. Then this page
  // shows what the Cubby says again, whatever became of the change.
  const WAITING_KEY = 'cubby:parents:feeds-waiting:v1', Feeds = win.HandheldGameFeeds;
  function waitingFeeds() { try { const value = JSON.parse(win.localStorage.getItem(WAITING_KEY)); return value && typeof value === 'object' && !Array.isArray(value) ? value : {}; } catch (_) { return {}; } }
  function keepWaiting(value) { try { win.localStorage.setItem(WAITING_KEY, JSON.stringify(value)); } catch (_) {} }
  const plain = feeds => feeds.map(feed => ({url: feed.url, name: feed.name, enabled: feed.enabled}));
  function toldFeeds(cubby, player) {
    const list = cubby.settings?.feeds?.players?.[player];
    if (!Feeds || !Array.isArray(list)) return null;
    try { Feeds.validateConfig({schema: 1, feeds: plain(list)}); } catch (_) { return null; }
    return list.map(feed => ({url: feed.url, name: feed.name, enabled: feed.enabled, state: String(feed.state || ''), count: Number.isSafeInteger(feed.count) ? feed.count : 0}));
  }
  function feedPlayers(cubby) { return (cubby.players || []).filter(player => toldFeeds(cubby, player.id)); }
  function shownFeeds(cubby, player) {
    const told = toldFeeds(cubby, player), all = waitingFeeds(), key = cubby.id + '/' + player, sent = all[key];
    if (sent && told && Array.isArray(sent.feeds) && !cubby.settingsDone?.includes(sent.id) && JSON.stringify(plain(told)) !== JSON.stringify(sent.feeds)) {
      const known = new Map(told.map(feed => [feed.url, feed]));
      return {waiting: true, feeds: sent.feeds.map(feed => ({...feed, state: known.get(feed.url)?.state || '', count: known.get(feed.url)?.count || 0}))};
    }
    if (sent) { delete all[key]; keepWaiting(all); }
    return {waiting: false, feeds: told || []};
  }
  function feedStatus(feed) {
    if (!feed.enabled) return ['Off', ''];
    if (feed.state === 'unavailable') return ['Couldn’t load', ' bad'];
    if (feed.state === 'loaded' || feed.state === 'cached') return [feed.count + (feed.count === 1 ? ' game' : ' games') + (feed.state === 'cached' ? ' · saved copy' : ''), ''];
    return ['', ''];
  }
  // The Feeds tab. It stays in the page while the Cubby says things, so nothing half typed is lost.
  function mountFeeds(link, cubbyId, parent, who) {
    let player = who || null, editing = false;
    const cubbyNow = () => link.pairings().find(item => item.id === cubbyId && item.confirmed);
    const panel = add(parent, 'section', '', 'feeds-panel');
    const chips = add(panel, 'div', '', 'feed-players'), note = add(panel, 'p', '', 'hint feed-note');
    note.setAttribute('role', 'status');
    const form = add(panel, 'form', '', 'card feed-add'); add(form, 'h2', 'Add a feed');
    const list = add(panel, 'div', '', 'feed-list');
    const url = add(form, 'input', '', 'feed-url'); url.type = 'url'; url.inputMode = 'url'; url.placeholder = 'https://…'; url.maxLength = 2048; url.setAttribute('aria-label', 'Feed web address');
    const name = add(form, 'input', '', 'feed-name'); name.type = 'text'; name.placeholder = 'Name (optional)'; name.maxLength = 120; name.setAttribute('aria-label', 'Feed name');
    for (const input of [url, name]) { input.autocomplete = 'off'; input.spellcheck = false; input.setAttribute('autocapitalize', 'off'); input.setAttribute('autocorrect', 'off'); }
    const row = add(form, 'div', '', 'feed-add-actions');
    if (win.navigator?.clipboard?.readText) {
      const paste = add(row, 'button', 'Paste', 'feed-paste quiet'); paste.type = 'button';
      paste.addEventListener('click', async () => { try { const text = (await win.navigator.clipboard.readText()).trim(); if (text) { url.value = text; fail(''); } } catch (_) {} url.focus(); });
    }
    const submit = add(row, 'button', 'Add feed', 'feed-submit'); submit.type = 'submit';
    const error = add(form, 'p', '', 'hint feed-error'); error.hidden = true; error.setAttribute('role', 'alert');
    function fail(message) { error.textContent = message; error.hidden = !message; }
    for (const input of [url, name]) input.addEventListener('input', () => fail(''));
    function words(reason) { const text = String(reason?.message || ''); return /already added/.test(text) ? 'This Cubby already has that feed.' : /HTTPS URL/.test(text) ? 'That needs a full https:// web address.' : /feed settings/.test(text) ? 'Give the feed a name.' : 'That couldn’t be saved. Check it and try again.'; }
    // Checked here by the Cubby's own rules, so what is sent is what it will take.
    function change(feeds) {
      const cubby = cubbyNow(); if (!cubby) return false;
      let config;
      try { if (feeds.length > (cubby.settings?.feeds?.max || Feeds.MAX_FEEDS)) throw Error('Too many'); config = Feeds.validateConfig({schema: 1, feeds: plain(feeds)}); }
      catch (reason) { fail(reason.message === 'Too many' ? 'This Cubby has all the feeds it can hold.' : words(reason)); return false; }
      let id; try { id = link.settings.send({feeds: {player, config}}, {to: cubby.id}); } catch (reason) { fail(/^Too big/.test(reason?.message) ? 'That’s too much to send at once. Shorten the addresses, or remove a feed first.' : 'That couldn’t be sent. Try again.'); return false; }
      const all = waitingFeeds(); all[cubby.id + '/' + player] = {id, feeds: config.feeds}; keepWaiting(all);
      fail(''); editing = false; draw(); return true;
    }
    function card(feeds, feed, index) {
      const item = add(list, 'section', '', 'card feed' + (feed.enabled ? '' : ' off')), top = add(item, 'div', '', 'feed-top'), text = add(top, 'div', '', 'feed-text');
      add(text, 'span', feed.name, 'feed-title'); add(text, 'span', feed.url, 'feed-address');
      const [said, cls] = feedStatus(feed); if (said) add(text, 'span', said, 'feed-state' + cls);
      const use = add(top, 'button', '', 'feed-switch'); use.type = 'button'; use.setAttribute('role', 'switch'); use.setAttribute('aria-checked', String(feed.enabled)); use.setAttribute('aria-label', 'Use ' + feed.name); add(use, 'span', '', 'feed-knob');
      use.addEventListener('click', () => change(feeds.map((each, i) => i === index ? {...each, enabled: !each.enabled} : each)));
      const tools = add(item, 'div', '', 'feed-tools');
      for (const [way, by] of [['raise', -1], ['lower', 1]]) {
        const move = add(tools, 'button', '', 'quiet feed-move'); move.type = 'button'; move.innerHTML = line(way); move.setAttribute('aria-label', (by < 0 ? 'Move up: ' : 'Move down: ') + feed.name);
        move.disabled = index + by < 0 || index + by >= feeds.length;
        move.addEventListener('click', () => { const next = feeds.slice(); [next[index], next[index + by]] = [next[index + by], next[index]]; change(next); });
      }
      const edit = add(tools, 'button', 'Edit', 'quiet feed-edit'); edit.type = 'button'; edit.setAttribute('aria-label', 'Edit ' + feed.name);
      edit.addEventListener('click', () => {
        editing = true; item.replaceChildren(); fail('');
        const newName = add(item, 'input', '', 'feed-name'), newUrl = add(item, 'input', '', 'feed-url'); newName.value = feed.name; newName.placeholder = 'Name'; newName.maxLength = 120; newName.setAttribute('aria-label', 'Feed name');
        newUrl.value = feed.url; newUrl.placeholder = 'https://…'; newUrl.type = 'url'; newUrl.inputMode = 'url'; newUrl.maxLength = 2048; newUrl.setAttribute('aria-label', 'Feed web address');
        for (const input of [newName, newUrl]) { input.autocomplete = 'off'; input.spellcheck = false; input.setAttribute('autocapitalize', 'off'); }
        const acts = add(item, 'div', '', 'feed-tools'), cancel = add(acts, 'button', 'Cancel', 'quiet'), save = add(acts, 'button', 'Save'); cancel.type = save.type = 'button';
        cancel.addEventListener('click', () => { editing = false; fail(''); draw(); });
        save.addEventListener('click', () => { change(feeds.map((each, i) => i === index ? {...each, name: newName.value.trim(), url: newUrl.value.trim()} : each)); });
        newName.focus();
      });
      const remove = add(tools, 'button', 'Remove', 'quiet feed-remove'); remove.type = 'button'; remove.setAttribute('aria-label', 'Remove ' + feed.name);
      remove.addEventListener('click', () => { const who = feedPlayers(cubbyNow() || {}).find(each => each.id === player)?.name; if (win.confirm('Remove ' + feed.name + (who ? ' from ' + who + '’s feeds' : '') + '? Games already on the Cubby stay.')) change(feeds.filter((_, i) => i !== index)); });
    }
    function draw() {
      if (editing) return;   // keep what is being typed; the list catches up on Save or Cancel
      const cubby = cubbyNow(), players = cubby ? feedPlayers(cubby) : [];
      if (!players.length) return;
      if (!players.some(each => each.id === player)) player = players[0].id;
      chips.replaceChildren(); chips.hidden = players.length < 2;
      for (const each of players) {
        const chip = add(chips, 'button', '', 'feed-player' + (each.id === player ? ' on' : '')); chip.type = 'button'; chip.setAttribute('aria-pressed', String(each.id === player));
        face(chip, each.avatar); add(chip, 'span', each.name);
        chip.addEventListener('click', () => { player = each.id; fail(''); draw(); });
      }
      const shown = shownFeeds(cubby, player);
      note.textContent = shown.waiting ? (cubby.connected ? 'Waiting for your Cubby. ' : 'Your Cubby isn’t in reach. ') + 'It takes changes when it’s on and at its home screen.' : cubby.connected ? '' : 'Your Cubby isn’t in reach. Changes you make wait here until it is.';
      note.hidden = !note.textContent;
      list.replaceChildren(); shown.feeds.forEach((feed, index) => card(shown.feeds, feed, index));
      if (!shown.feeds.length) add(list, 'p', 'No feeds. This player’s Store is empty.', 'hint');
      form.hidden = shown.feeds.length >= (cubby.settings?.feeds?.max || 16);
      form.dataset.feeds = JSON.stringify(plain(shown.feeds));
    }
    form.addEventListener('submit', event => {
      event.preventDefault();
      const address = url.value.trim(); let title = name.value.trim();
      // The address first: a missing one is never a naming problem.
      try { Feeds.feedURL(address); } catch (reason) { fail(address ? words(reason) : 'Paste or type the feed’s web address.'); url.focus(); return; }
      if (!title) try { title = new URL(address).hostname.replace(/^www\./, ''); } catch (_) {}
      const feeds = JSON.parse(form.dataset.feeds || '[]');
      if (change([...feeds, {url: address, name: title || address, enabled: true}])) { url.value = ''; name.value = ''; }
    });
    draw();
    return {id: cubbyId, draw, add() { if (!form.hidden) url.focus?.(); }};
  }
  win.addEventListener?.('popstate', () => { if (active) active.close(); else if (win.CubbyLink) win.CubbyLink.ready.then(link => { if (link) { arrive(); render(link); } }); });
  win.addEventListener?.('pagehide', () => active?.close());
  // A newer app is out when the site's stamp is no longer the one this page loaded. The
  // shell is always fetched fresh, so a reload is the whole update; it happens only on
  // a page with nothing to lose, never under open game controls or the Feeds tab. An app left
  // in the background is not reloaded by the phone, so look each time it comes back.
  let looked = 0, newer = null;
  async function freshen() {
    const mine = win.CubbyShell; if (!mine || !win.fetch) return;
    if (!newer && Date.now() - looked > 10000) {
      looked = Date.now();
      try { const reply = await win.fetch('shell.js', {cache: 'no-store'}), found = reply.ok && /CubbyShell='([0-9a-f]+)'/.exec(await reply.text()); if (found && found[1] !== mine) newer = found[1]; } catch (_) {}
    }
    if (!newer || active || feedsTab || sticker || doc.visibilityState === 'hidden') return;
    // Once per version: a host serving mixed copies must never spin the page.
    try { if (win.sessionStorage.getItem('cubby:parents:reloaded') === newer) return; win.sessionStorage.setItem('cubby:parents:reloaded', newer); } catch (_) { return; }
    win.location.reload();
  }
  doc.addEventListener?.('visibilitychange', () => { if (doc.visibilityState === 'visible') freshen(); });
  win.addEventListener?.('pageshow', freshen);
  win.setInterval?.(freshen, 15 * 60 * 1000);
  // Two levels, like any app: the list of this phone's Cubbies, and one Cubby, which has tabs along the bottom.
  // `view` is the Cubby that is open, `tab` its tab and `game` the game whose page is open in Games. A phone with
  // one Cubby opens on that Cubby until its owner goes back to the list. The phone's own back button follows the
  // same steps: each history entry holds where it is and how many steps `up` the Cubby's Home tab is.
  let view = null, listed = false, tab = 'home', game = null, shelf = 'installed', feedsTab = null;
  const TABS = [['home', 'Home'], ['games', 'Games'], ['feeds', 'Feeds'], ['settings', 'Settings']];
  function place() { return {cubby: view, tab, game}; }
  function depth() { return win.history?.state?.up || 0; }
  function arrive() {
    const at = win.history?.state; view = null; tab = 'home'; game = null;
    if (typeof at?.cubby !== 'string') return;
    view = at.cubby; if (TABS.some(([id]) => id === at.tab)) tab = at.tab; if (typeof at.game === 'string') game = at.game;
  }
  function go(link, next, open) {
    const up = depth();
    if (next === 'home') { if (up) return win.history.go(-up); tab = 'home'; game = null; }
    else if (next === tab && game && !open) { if (up > 1) return win.history.back(); game = null; }
    else {
      const deeper = tab === 'home' || !!open; if (next === tab && !open) { win.scrollTo?.(0, 0); return; }
      tab = next; game = open || null;
      if (deeper) win.history?.pushState({...place(), up: up + 1}, '', win.location.pathname);
      else win.history?.replaceState?.({...place(), up}, '', win.location.pathname);
    }
    render(link); win.scrollTo?.(0, 0);
  }
  const called = cubby => cubby.name || (cubby.setup && !cubby.confirmed ? 'New Cubby' : 'Cubby');
  function said(cubby) { return cubby.connected ? ['Online', ' on'] : cubby.confirmed ? ['Away', ''] : cubby.setup ? ['Setting up', ' new'] : ['Pairing…', ' new']; }
  function show(link, id) { view = id; listed = true; tab = 'home'; game = null; win.history?.pushState({...place(), up: 0}, '', win.location.pathname); render(link); win.scrollTo?.(0, 0); }
  function list(link) { view = null; tab = 'home'; game = null; listed = true; render(link); win.scrollTo?.(0, 0); }
  function rename(link, cubby) {
    // A name for each Cubby, so two in one house can be told apart. A Cubby that can be named keeps it,
    // so every phone and the Cubby's own screens show the same one; an older Cubby is only named on this phone.
    const next = win.prompt('Name this Cubby', cubby.name || 'Cubby'); if (next === null) return;
    const name = next.replace(/\s+/g, ' ').trim().slice(0, 40);
    if (typeof cubby.settings?.name === 'string' && link.settings) try { link.settings.send({name: {value: name}}, {to: cubby.id}); } catch (_) {}
    link.renamePairing(cubby.id, name === (cubby.ownName || '') ? '' : name);
  }
  function home(link, cubbies) {
    app.replaceChildren(); head();
    add(app, 'h2', cubbies.length === 1 ? 'Your Cubby' : 'Your Cubbies', 'section');
    // Newest first: the Cubby just added is the one its owner is looking for.
    for (const cubby of [...cubbies].sort((a, b) => (b.since || 0) - (a.since || 0))) {
      const [word, cls] = cubby.connected && cubby.owner && cubby.requests?.length ? ['Pairing request', ' new'] : said(cubby);
      const row = add(app, 'button', '', 'cubby-row'); row.type = 'button'; row.setAttribute('aria-label', called(cubby) + ', ' + word);
      const text = add(row, 'span', '', 'cubby-text'); add(text, 'span', called(cubby), 'cubby-name');
      const line = add(text, 'span', '', 'cubby-line'); add(line, 'span', word, 'state' + cls);
      // Who plays on it tells one Cubby from another. Three fit beside a name on a small phone.
      if (cubby.confirmed && cubby.players.length) {
        const faces = add(row, 'span', '', 'cubby-faces'), shown = cubby.players.length > 3 ? 2 : 3;
        for (const player of cubby.players.slice(0, shown)) face(faces, player.avatar);
        if (cubby.players.length > shown) add(faces, 'span', '+' + (cubby.players.length - shown), 'more-faces');
      }
      chevron(row);
      row.addEventListener('click', () => show(link, cubby.id));
    }
    const another = fold(app, 'another', 'Add another Cubby', 'card');
    const steps = add(another, 'ul');
    for (const step of ['Scan the sticker marked CB- on the bottom or the code on the first setup screen.', 'Already set up and no sticker? Open the gear tab and answer the question. ' + phoneStep + ' Scan the code with this phone’s camera.']) add(steps, 'li', step);
    pasteInstead(another);
    // What this phone calls itself on the Cubby; the Cubby hears it next time they connect.
    const me = add(app, 'button', '', 'quiet self'); me.type = 'button';
    add(me, 'span', 'This phone: ' + (win.CubbyLinkOptions.name || 'Phone')); pen(me);
    me.addEventListener('click', () => {
      const next = win.prompt('Name this phone', win.CubbyLinkOptions.name || 'Phone'); if (next === null || !next.trim()) return;
      try { win.localStorage.setItem('cubby:parent-link:name', next.trim().slice(0, 40)); } catch (_) {}
      win.CubbyLinkOptions.name = next.trim().slice(0, 40);
      link.announce?.(); render(link);   // the Cubby hears the new name now
    });
  }
  // The guide a new Cubby's first code opens: this phone is linked, the Cubby is not online yet.
  function guide(page, cubby) {
    const card = add(page, 'section', '', 'card guide');
    add(card, 'h2', 'This phone is linked to your new Cubby', 'big');
    const steps = add(card, 'ol', '', 'steps');
    for (const [done, title, text] of [
      [true, 'Link this phone', 'Done.'],
      [false, 'Put your Cubby on Wi-Fi', 'Press the START button on the Cubby. It shows a new code on the right. Point this phone’s camera at it, pick your Wi-Fi and type the password.'],
      [false, 'Come back here', 'This page changes by itself when your Cubby is online.']]) {
      const li = add(steps, 'li', '', done ? 'done' : ''); add(li, 'span', done ? '✓' : '', 'step-mark');
      const words = add(li, 'span', '', 'step-text'); add(words, 'strong', title); add(words, 'span', text);
    }
    add(card, 'p', 'Waiting for your Cubby to get online…', 'waiting');
    if (unheard(cubby)) add(card, 'p', mayNeedUpdate, 'hint may-update');
    makeGame(page);
  }
  // Games from the Cubby's own Store, put on the Cubby from here. The Cubby says what its Store offers
  // whoever is playing and where each game stands; this phone only asks, on the settings line no game
  // can reach, and the Cubby installs exactly as if download had been pressed on it.
  const asked = new Map();   // cubby/game -> when this phone asked, until the Cubby says it has started
  function picture(row, artwork) { if (artwork) { const img = add(row, 'img'); img.src = artwork; img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer'; } else add(row, 'span', '', 'offer-blank').innerHTML = CUBBY; }
  function offered(cubby) {
    const store = cubby.settings?.store; if (!store || !Array.isArray(store.games)) return null;   // a Cubby from before this says no Store
    return store.games.filter(game => game && typeof game.id === 'string' && /^[a-z0-9][a-z0-9-]{0,79}(~[a-f0-9]{12})?$/.test(game.id) && typeof game.title === 'string' && game.title && game.title.length <= 120
      && (game.artwork === undefined || (typeof game.artwork === 'string' && /^https:\/\/[^\s"'<>]{1,2040}$/.test(game.artwork))));
  }
  // Which version of each game is on the Cubby and which its feed has, and a check for newer ones
  // asked for from here. The Cubby says both; an older Cubby says neither and shows nothing.
  const checks = new Map();   // cubby -> the check this phone asked for, until the Cubby has taken it
  const isVersion = value => typeof value === 'string' && /^[0-9A-Za-z][0-9A-Za-z.+-]{0,79}$/.test(value);
  function toldVersions(cubby) { const told = cubby.settings?.versions; return told && told.games && typeof told.games === 'object' ? told : null; }
  // One number when the two are the same, both when a newer one is waiting, and what is happening instead when something is.
  function versionWords(told) {
    if (!told || !isVersion(told.installed)) return null;
    if (told.state === 'updating') return ['Updating…', ' busy'];
    if (told.state === 'failed') return [told.store === told.installed || !isVersion(told.store) ? 'Couldn’t check for updates' : 'Couldn’t update', ' bad'];
    return [told.installed + (isVersion(told.store) && told.store !== told.installed ? ' → ' + told.store : ''), ''];
  }
  function checkButton(link, cubby, card, told) {
    if (!told || !link.settings) return;
    const sent = checks.get(cubby.id);
    if (sent && (cubby.settingsDone?.includes(sent.id) || Date.now() - sent.at > 10 * 60 * 1000)) checks.delete(cubby.id);
    const asking = checks.has(cubby.id), busy = asking || (told.checking && cubby.connected);
    const go = add(card, 'button', !busy ? 'Check for updates' : cubby.connected ? 'Checking…' : 'Waiting for Cubby', 'quiet check-games'); go.type = 'button'; go.disabled = !!busy;
    go.addEventListener('click', () => { try { checks.set(cubby.id, {id: link.settings.send({check: {}}, {to: cubby.id}), at: Date.now()}); } catch (_) {} render(link); });
  }
  // What is on the Cubby, or null when it has not said.
  function installed(cubby, store) {
    if (!Array.isArray(cubby.companions)) return null;
    const told = new Map((store || []).map(each => [each.id, each])), rows = new Map(), versions = toldVersions(cubby);
    for (const each of cubby.companions) {
      if (!each || !/^[a-z0-9][a-z0-9-]{0,79}$/.test(each.id) || !cubby.games?.includes(each.id) || rows.has(each.id)) continue;
      try { rows.set(each.id, {id: each.id, companion: win.CubbyLinkAPI.validateCompanion(each.companion)}); } catch (_) {}
    }
    for (const each of store || []) if (each.state === 'installed' && !rows.has(each.id)) rows.set(each.id, {id: each.id});
    for (const id of cubby.games || []) if (!rows.has(id)) rows.set(id, {id});
    return [...rows.values()].map(row => {
      const known = told.get(row.id), plainId = row.id.replace(/~.*$/, '').replace(/-/g, ' ');
      return {...row, artwork: known?.artwork || row.companion?.artwork, title: known?.title || row.companion?.title || plainId.charAt(0).toUpperCase() + plainId.slice(1),
        version: versions && Object.hasOwn(versions.games, row.id) ? versions.games[row.id] : null};
    });
  }
  function addable(store) { return (store || []).filter(each => each.state !== 'installed'); }
  function gamesTab(link, cubby, page, store) {
    const games = installed(cubby, store), more = addable(store), canAdd = more.length || cubby.settings?.store?.more;
    if (!canAdd) shelf = 'installed';
    else {
      const pick = add(page, 'div', '', 'segments');
      for (const [id, label] of [['installed', 'Installed' + (games ? ' (' + games.length + ')' : '')], ['add', 'Add games' + (more.length ? ' (' + more.length + ')' : '')]]) {
        const choice = add(pick, 'button', label, 'segment' + (shelf === id ? ' on' : '')); choice.type = 'button'; choice.setAttribute('aria-pressed', String(shelf === id));
        choice.addEventListener('click', () => { shelf = id; render(link); });
      }
    }
    if (shelf === 'add') return addGames(link, cubby, page, more);
    if (!games) { add(page, 'p', 'Games show here once this Cubby is on its home screen. If they don’t, update Cubby.', 'hint'); return; }
    if (!games.length) { add(page, 'p', 'No games yet.', 'hint'); return; }
    const grid = add(page, 'div', '', 'game-grid');
    for (const each of games) {
      const tile = add(grid, 'button', '', 'game'); tile.type = 'button'; picture(tile, each.artwork);
      add(tile, 'span', each.title, 'game-title');
      const words = versionWords(each.version); if (words) add(tile, 'span', words[0], 'game-version' + words[1]);
      tile.addEventListener('click', () => go(link, 'games', each.id));
    }
    checkButton(link, cubby, page, toldVersions(cubby));
  }
  function gamePage(link, cubby, page, each) {
    const cover = add(page, 'div', '', 'game-cover'); picture(cover, each.artwork);
    add(page, 'h2', each.title, 'big');
    if (each.companion) { const open = add(page, 'button', 'Grown-up controls', 'game-controls'); open.type = 'button'; open.addEventListener('click', () => openCompanion(link, cubby, each)); }
    if (!each.version || !isVersion(each.version.installed)) return;
    const facts = add(page, 'dl', '', 'card facts');
    const fact = (label, value) => { const line = add(facts, 'div'); add(line, 'dt', label); add(line, 'dd', value); };
    fact('Installed', each.version.installed); if (isVersion(each.version.store)) fact('Store', each.version.store);
    if (each.version.state) { const [word, cls] = versionWords(each.version); add(page, 'p', word, 'game-version' + cls); }
  }
  function addGames(link, cubby, page, games) {
    const list = add(page, 'div', '', 'offers');
    const waiting = each => { const at = asked.get(cubby.id + '/' + each.id); return at && Date.now() - at <= 10 * 60 * 1000; };
    for (const each of games) {
      const key = cubby.id + '/' + each.id;
      if (asked.has(key) && (each.state !== 'store' || !waiting(each))) asked.delete(key);
      const row = add(list, 'div', '', 'offer'); picture(row, each.artwork);
      add(row, 'span', each.title, 'offer-title');
      if (each.state === 'installing') add(row, 'span', 'Installing…', 'offer-state busy');
      else if (asked.has(key)) add(row, 'span', cubby.connected ? 'Asking Cubby…' : 'Waiting for Cubby', 'offer-state busy');
      else {
        const get = add(row, 'button', each.state === 'failed' ? 'Try again' : 'Add', 'offer-add'); get.type = 'button'; get.setAttribute('aria-label', 'Add ' + each.title + ' to ' + called(cubby));
        get.addEventListener('click', () => { try { link.settings.send({install: {id: each.id}}, {to: cubby.id}); asked.set(key, Date.now()); } catch (_) {} render(link); });
      }
    }
    if (cubby.settings.store.more) add(page, 'p', 'There are more games in the Store on the Cubby itself.', 'hint');
  }
  // Home says how many games there are and what is happening to them; the games themselves are a tab away.
  function gamesCard(link, cubby, page, store) {
    const games = installed(cubby, store); if (!games) return;
    const card = add(page, 'button', '', 'card games-card'); card.type = 'button';
    const words = add(card, 'span', '', 'offer-title'); add(words, 'span', games.length ? games.length + (games.length === 1 ? ' game' : ' games') : 'No games yet');
    const count = (list, test) => list.filter(test).length, busy = [];
    for (const [many, word] of [[count(addable(store), each => each.state === 'installing'), 'installing'], [count(games, each => each.version?.state === 'updating'), 'updating']]) if (many) busy.push(many + ' ' + word);
    if (busy.length) add(words, 'span', busy.join(' · '), 'game-version busy');
    const failed = count(addable(store), each => each.state === 'failed') + count(games, each => versionWords(each.version)?.[0] === 'Couldn’t update');
    if (failed) add(words, 'span', failed + ' couldn’t install or update', 'game-version bad');
    if (games.length) { const covers = add(card, 'span', '', 'covers'); for (const each of games.slice(0, 3)) picture(covers, each.artwork); }
    chevron(card);
    card.addEventListener('click', () => { shelf = games.length ? 'installed' : 'add'; go(link, 'games'); });
  }
  // This line replaced an older one. While older-cubbies.js is part of this page it hears both kinds of Cubby,
  // and one that is away is only away. Without it, a Cubby from before cannot be heard and looks the same as
  // one that is off; so say what else it could be, until it has been heard here once.
  const unheard = cubby => !win.CubbyOlder && cubby.reached === false;
  const mayNeedUpdate = 'If it’s on and on Wi-Fi, it may need its software update: on the Cubby, open the gear tab and choose updates.';
  // The Cubby's own software: which version it runs, and a newer one installed from here. The Cubby
  // says both; this phone only asks, and the Cubby's updater does the rest by its own rules.
  const updating = new Map();   // cubby -> the version it had when this phone asked
  function software(cubby) {
    const told = cubby.settings?.update;
    if (!told || typeof told.installed !== 'string' || !/^[0-9A-Za-z.+-]{1,40}$/.test(told.installed)) return null;
    if (updating.has(cubby.id) && updating.get(cubby.id) !== told.installed) updating.delete(cubby.id);   // it restarted on the new one
    return {installed: told.installed, next: typeof told.available === 'string' && /^[0-9A-Za-z.+-]{1,40}$/.test(told.available) ? told.available : null, busy: updating.has(cubby.id) || !!told.updating};
  }
  // A family's own games come from feeds they add, and that is what most of them open this page for. So this is
  // first: the feeds they have added and how each is doing, and one button to add another.
  let feedsFor = null;   // the player whose feeds the Feeds tab opens on
  function ownFeeds(link, cubby, page) {
    if (!win.HandheldGameFeeds || !link.settings) return;
    const players = feedPlayers(cubby); if (!players.length) return;
    const card = add(page, 'section', '', 'card own-feeds'); add(card, 'h2', 'Your own games');
    const mine = new Map();
    for (const player of players) {
      const shown = shownFeeds(cubby, player.id);
      for (const feed of shown.feeds) {
        if (/^https:\/\/(play\.cubbyarcade\.com|cubby\.david\.app)\/(beta\/)?catalog$/.test(feed.url)) continue;   // Cubby's own
        const known = mine.get(feed.url); if (known) known.who.push(player); else mine.set(feed.url, {feed, who: [player], waiting: shown.waiting && !feed.state});
      }
    }
    if (mine.size) {
      const list = add(card, 'div', '', 'offers');
      for (const {feed, who, waiting} of [...mine.values()].slice(0, 3)) {
        const row = add(list, 'button', '', 'own-feed'), words = add(row, 'span', '', 'offer-title'); row.type = 'button';
        add(words, 'span', feed.name);
        const [word, cls] = waiting ? ['Waiting for Cubby', ''] : feedStatus(feed), whose = players.length > 1 ? who.map(each => each.name).join(', ') : '';
        const line = [word, whose].filter(Boolean).join(' · '); if (line) add(words, 'span', line, 'feed-line' + cls);
        chevron(row);
        row.addEventListener('click', () => { feedsFor = who[0].id; go(link, 'feeds'); });
      }
    }
    if (mine.size > 3) { const all = add(card, 'button', 'Show all ' + mine.size, 'quiet show-all'); all.type = 'button'; all.addEventListener('click', () => go(link, 'feeds')); }
    const another = add(card, 'button', 'Add a game feed', 'add-feed'); another.type = 'button'; another.addEventListener('click', () => { go(link, 'feeds'); feedsTab?.add(); });
    const links = add(card, 'div', '', 'own-links');
    makeGame(links);
  }
  function makeGame(parent) { const more = add(parent, 'a', 'How to make a game', 'text-link'); more.href = 'https://cubbyarcade.com/make-games-for-cubby'; more.target = '_blank'; more.rel = 'noopener'; }
  // Only when there is something to do or to wait for.
  function updateCard(link, cubby, page, told) {
    // Never heard on this line, so what it said is old and a request would not reach it.
    if (!told || (!told.busy && (!told.next || unheard(cubby)))) return;
    const card = add(page, 'section', '', 'card software');
    if (told.busy) { add(card, 'p', 'Updating…', 'waiting'); add(card, 'p', 'The Cubby restarts by itself. This takes a few minutes.', 'hint'); return; }
    add(card, 'h2', 'Update ready');
    add(card, 'p', 'The Cubby restarts to install it, after any game being played.', 'hint');
    const go = add(card, 'button', 'Update to ' + told.next, 'update-now'); go.type = 'button';
    go.addEventListener('click', () => {
      if (!win.confirm('Update ' + called(cubby) + ' to ' + told.next + '? It restarts when the update is installed.')) return;
      try { link.settings.send({update: {}}, {to: cubby.id}); updating.set(cubby.id, told.installed); } catch (_) {}
      render(link);
    });
  }
  function tabBar(link, parent) {
    const bar = add(parent, 'nav', '', 'tabs'); bar.setAttribute('aria-label', 'Cubby');
    for (const [id, label] of TABS) {
      const each = add(bar, 'button', '', 'tab' + (tab === id ? ' on' : '')); each.type = 'button'; if (tab === id) each.setAttribute('aria-current', 'page');
      add(each, 'span', '', 'tab-icon').innerHTML = '<svg class="px" viewBox="0 0 16 16" aria-hidden="true">' + PICTURES[id] + '</svg>'; add(each, 'span', label);
      each.addEventListener('click', () => go(link, id));
    }
  }
  function tabHead(cubby, parent) {
    parent.replaceChildren(); add(parent, 'h1', TABS.find(([id]) => id === tab)[1]);
    const which = add(parent, 'span', '', 'tab-cubby'), [word, cls] = said(cubby); add(which, 'span', called(cubby), 'cubby-name'); add(which, 'span', word, 'state' + cls);
  }
  function forget(link, cubby, parent) {
    const remove = add(parent, 'button', 'Forget ' + called(cubby), 'quiet forget'); remove.type = 'button';
    remove.addEventListener('click', () => { if (win.confirm('Forget ' + called(cubby) + '? You can pair again from its settings.')) { link.removePairing(cubby.id); list(link); } });
  }
  function hero(link, cubby) {
    const bar = add(app, 'div', '', 'page-bar');
    const back = backTo(bar, 'Cubbies', 'page-back');
    back.addEventListener('click', () => { if (win.history?.state?.cubby && !depth()) win.history.back(); else list(link); });
    const top = add(app, 'section', '', 'hero'), mark = add(top, 'span', '', 'cubby-mark big'); mark.innerHTML = CUBBY;
    const about = add(top, 'div', '', 'hero-text'); add(about, 'h1', called(cubby));
    const [word, cls] = said(cubby), line = add(about, 'div', '', 'hero-line'); add(line, 'span', word, 'state' + cls);
    if (cubby.confirmed) for (const player of cubby.players) { const who = add(line, 'span', '', 'who'); face(who, player.avatar); add(who, 'span', player.name); }
  }
  // Nothing here would look like nothing to find. A Cubby tells its settings from its home screen, so
  // silence is an older Cubby, one mid-game, or one not heard from since this app updated.
  function untold(cubby, page) { if (!cubby.settings) add(page, 'p', 'Settings show here once this Cubby is on its home screen with version 0.60 or newer. To update it, open its gear tab and choose updates.', 'hint needs-update'); }
  // Approvals belong to this Cubby, never all of the Cubbies on the phone.
  // Wait for its answer rather than treating the button press as a change.
  async function phoneAction(card, buttons, send) {
    if (buttons.some(button => button.disabled)) return;
    for (const button of buttons) button.disabled = true;
    try { await send(); }
    catch (_) { if (!card.querySelector?.('.phone-error')) add(card, 'p', 'Couldn’t reach the Cubby. Try again.', 'hint phone-error').setAttribute('role', 'alert'); }
    finally { for (const button of buttons) button.disabled = false; }
  }
  function approvals(link, cubby, page) {
    if (!cubby.connected || !cubby.owner) return;
    for (const request of cubby.requests || []) {
      const card = add(page, 'section', '', 'card');
      add(card, 'h2', 'Pair another phone?');
      add(card, 'p', 'Approve only if the new phone shows this number.', 'hint');
      add(card, 'p', request.number, 'pair-number');
      const row = add(card, 'div', '', 'pair-actions');
      const deny = add(row, 'button', 'Deny', 'quiet'), approve = add(row, 'button', 'Approve');
      for (const button of [deny, approve]) button.addEventListener('click', () =>
        phoneAction(card, [deny, approve], () => link.decideRequest(request.id, button === approve, cubby.id)));
    }
  }
  function pairedPhones(link, cubby, page) {
    if (!cubby.connected || !cubby.owner || !cubby.phones?.length) return;
    add(page, 'h2', 'Paired phones', 'section');
    const card = add(page, 'section', '', 'card settings');
    for (const phone of cubby.phones) {
      const row = add(card, 'div', '', 'setting'), name = phone.name || 'Phone';
      add(row, 'span', phone.owner ? 'This phone' : name, 'phone-name');
      if (phone.owner) { add(row, 'span', 'Owner', 'setting-value'); continue; }
      const remove = add(row, 'button', 'Remove', 'text-link'); remove.setAttribute('aria-label', 'Remove ' + name);
      remove.addEventListener('click', () => {
        if (win.confirm('Remove ' + name + ' from ' + called(cubby) + '? It will have to pair again.'))
          return phoneAction(card, [remove], () => link.revokePhone(phone.id, cubby.id));
      });
    }
  }
  function settingsTab(link, cubby, page) {
    const card = add(page, 'section', '', 'card settings'), told = software(cubby);
    const name = add(card, 'button', '', 'setting name'); name.type = 'button'; name.setAttribute('aria-label', 'Rename ' + called(cubby));
    add(name, 'span', 'Name'); const value = add(name, 'span', '', 'setting-value'); add(value, 'span', called(cubby)); pen(value);
    name.addEventListener('click', () => rename(link, cubby));
    if (told) {
      const line = add(card, 'div', '', 'setting software-line'); add(line, 'span', 'Software'); const version = add(line, 'span', '', 'setting-value');
      add(version, 'span', 'Version ' + told.installed, 'software-version'); if (!told.next && !told.busy && !unheard(cubby)) add(version, 'span', 'Up to date ✓', 'offer-state done');
    }
    pairedPhones(link, cubby, page); untold(cubby, page); updateCard(link, cubby, page, told); forget(link, cubby, page);
  }
  // Home is what a grown-up looks at first: is it on, their own games, an update, and how many games it has.
  function cubbyPage(link, cubby) {
    if (cubby.label && cubby.label === cubby.ownName) link.renamePairing(cubby.id, '');
    if (!cubby.confirmed) {
      tab = 'home'; game = null; feedsTab = null; app.replaceChildren(); hero(link, cubby);
      const page = add(app, 'div', '', 'page');
      if (cubby.setup) guide(page, cubby);
      else { const card = add(page, 'section', '', 'card'); add(card, 'p', 'Keep the Cubby on and this page open for a moment.', 'waiting'); if (unheard(cubby)) add(card, 'p', 'Still pairing? The Cubby may need its software update first: open its gear tab and choose updates, then show a new code.', 'hint may-update'); }
      return forget(link, cubby, app);
    }
    const feeds = tab === 'feeds' && win.HandheldGameFeeds && link.settings && feedPlayers(cubby).length > 0;
    if (feeds && feedsTab?.id === cubby.id) { tabHead(cubby, feedsTab.head); feedsTab.draw(); return; }
    feedsTab = null; app.replaceChildren();
    const store = offered(cubby), open = tab === 'games' && game ? (installed(cubby, store) || []).find(each => each.id === game) : null;
    let top = null;
    if (tab === 'home') hero(link, cubby);
    else if (open) { const back = backTo(add(app, 'div', '', 'page-bar'), 'Games', 'game-back'); back.addEventListener('click', () => go(link, 'games')); }
    else { top = add(app, 'div', '', 'tab-head'); tabHead(cubby, top); }
    const page = add(app, 'div', '', 'page');
    if (tab === 'home') {
      if (!cubby.connected) add(page, 'p', 'This Cubby is off or out of reach. Changes you make wait until it’s next on its home screen.' + (unheard(cubby) ? ' ' + mayNeedUpdate : ''), 'away-note');
      approvals(link, cubby, page); ownFeeds(link, cubby, page); updateCard(link, cubby, page, software(cubby)); gamesCard(link, cubby, page, store); untold(cubby, page);
    } else if (open) gamePage(link, cubby, page, open);
    else if (tab === 'games') gamesTab(link, cubby, page, store);
    else if (tab === 'settings') settingsTab(link, cubby, page);
    else if (feeds) { feedsTab = mountFeeds(link, cubby.id, page, feedsFor); feedsTab.head = top; feedsFor = null; }
    else if (cubby.settings) add(page, 'p', 'To add feeds from here, update this Cubby.', 'hint');
    else untold(cubby, page);
    tabBar(link, app);
  }
  function render(link) {
    // Keep the embedded document and any in-progress edits alive while the
    // shared connection updates; the bridge pushes state into it separately.
    if (active) return;
    if (sticker) return stickerPage(link);
    win.CubbyCarry?.();   // iPhone: keep the page's address able to hand these Cubbies to the home-screen app
    const cubbies = link.pairings();
    if (!view && !listed && cubbies.length === 1) view = cubbies[0].id;
    const open = view && cubbies.find(cubby => cubby.id === view);
    if (!open || tab !== 'feeds') feedsTab = null;
    if (newer) freshen();
    app.classList?.toggle('with-tabs', !!open?.confirmed); app.classList?.toggle('inner', !!open?.confirmed && tab !== 'home');
    if (!cubbies.length) { view = null; return unpaired(); }
    if (open) cubbyPage(link, open); else { view = null; tab = 'home'; game = null; home(link, cubbies); }
  }
  if (!win.CubbyLink) unpaired('This browser can’t connect to a Cubby. Try the phone’s own browser.');
  else win.CubbyLink.ready.then(async link => {
    if (!link) return unpaired(win.CubbyPairingCode ? 'That code couldn’t be used. Open Add a phone on the Cubby again and scan the new code.' : 'This browser can’t connect to a Cubby. Try the phone’s own browser.');
    arrive();   // a page that was reloaded opens where it was
    link.onChange(() => render(link));
    if (win.CubbySticker != null) return startSticker(link, win.CubbySticker);
    let fresh = null;
    if (win.CubbyPairingCode) { try { fresh = await link.acceptPairing(win.CubbyPairingCode, win.CubbyPairingSetup ? {keep: true} : undefined); } catch (_) {} }
    // A code just scanned opens that Cubby's own page, not the list of every Cubby.
    if (fresh && link.pairings().some(item => item.id === fresh)) show(link, fresh); else render(link);
  });
})(window);
