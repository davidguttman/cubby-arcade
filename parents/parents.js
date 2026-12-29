/* Generic phone dashboard. Games declare their own companion in their release
 * manifest; the paired Cubby advertises only its installed versions. No catalog,
 * game-specific route, or game-specific code belongs here. */
(function (win) {
  'use strict';
  const doc = win.document, app = doc.getElementById('app');
  let active = null;
  const FACES = {cubby: '🏠', fox: '🦊', frog: '🐸', bear: '🐻', bunny: '🐰', panda: '🐼', owl: '🦉', cat: '🐱', chick: '🐥'};
  function add(parent, tag, text, cls) { const node = doc.createElement(tag); if (text) node.textContent = text; if (cls) node.className = cls; parent.appendChild(node); return node; }
  function head() { const h = add(app, 'header'); h.innerHTML = '<svg class="logo" viewBox="0 0 48 48" aria-hidden="true"><path class="roof" d="M24 3.5 44 18.5V39a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V18.5Z"/><rect class="door" x="11" y="20" width="26" height="18" rx="6"/><g class="face"><circle cx="19" cy="27.5" r="2.4"/><circle cx="29" cy="27.5" r="2.4"/><path d="M19.5 32.5q4.5 3.4 9 0"/></g></svg>'; const t = add(h, 'div'); add(t, 'h1', 'Cubby'); add(t, 'p', 'for grown-ups', 'tagline'); }
  const phoneStep = 'Choose Parent app (the phone icon), then Add a phone.';
  function unpaired(note) {
    app.replaceChildren(); head();
    const card = add(app, 'section', '', 'card');
    add(card, 'h2', 'Pair with a Cubby');
    add(card, 'p', note || 'This phone isn’t paired with a Cubby yet.');
    if (!note) { const steps = add(card, 'ol'); for (const step of ['On the Cubby, open the gear tab and answer the question.', phoneStep, 'Scan the code with this phone’s camera.']) add(steps, 'li', step); }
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
    add(parent, 'p', 'Show a new code on the Cubby. Copy the link your camera shows, before opening it, and paste it here.', 'hint');
    const error = add(parent, 'p', '', 'hint'); error.hidden = true; error.setAttribute('role', 'status');
    paste.addEventListener('click', async () => {
      const text = win.prompt('Paste the fresh Cubby link copied from the camera’s QR preview before opening it');
      if (!text) return;
      error.hidden = true;
      try {
        const parsed = win.CubbyParsePairingLink(text);
        let relay = null; try { relay = win.localStorage.getItem('cubby:parent-link:relay'); } catch (_) {}
        if (parsed.relay && parsed.relay !== relay) {
          // The transport reads its relay at startup. Restart only this app;
          // pairing.js consumes and clears the transient fragment immediately.
          win.history.replaceState(null, '', win.location.pathname + '#pair=' + parsed.code + '&relay=' + encodeURIComponent(parsed.relay));
          win.location.reload();
          return;
        }
        const link = await win.CubbyLink.ready;
        if (!link) throw Error('Pairing unavailable');
        const room = await link.acceptPairing(parsed.code); if (link.pairings().some(item => item.id === room)) show(link, room); else render(link);
      } catch (_) {
        error.textContent = 'That link couldn’t be used. Show a fresh Cubby code and copy its camera preview link before opening it. Your existing pairings are unchanged.';
        error.hidden = false;
      }
    });
  }

  function openCompanion(link, cubby, game) {
    if (active) return;
    app.replaceChildren();
    const panel = add(app, 'section', '', 'companion-panel');
    const bar = add(panel, 'div', '', 'companion-bar');
    const back = add(bar, 'button', '‹ All games', 'companion-back'); back.type = 'button';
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
    win.history?.pushState({cubbyCompanion: true}, '', win.location.pathname);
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
  function openFeeds(link, cubbyId, adding, who) {
    if (active) return;
    let player = who || null, editing = false;
    const cubbyNow = () => link.pairings().find(item => item.id === cubbyId && item.confirmed);
    app.replaceChildren();
    const panel = add(app, 'section', '', 'feeds-panel'), bar = add(panel, 'div', '', 'companion-bar');
    const back = add(bar, 'button', '‹ Back', 'companion-back'); back.type = 'button';
    const heading = add(bar, 'span', '', 'companion-title');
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
      for (const [label, by] of [['↑', -1], ['↓', 1]]) {
        const move = add(tools, 'button', label, 'quiet feed-move'); move.type = 'button'; move.setAttribute('aria-label', (by < 0 ? 'Move up: ' : 'Move down: ') + feed.name);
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
      if (!players.length) return close();
      if (!players.some(each => each.id === player)) player = players[0].id;
      heading.textContent = 'Game feeds · ' + (cubby.name || 'Cubby');
      chips.replaceChildren(); chips.hidden = players.length < 2;
      for (const each of players) {
        const chip = add(chips, 'button', '', 'feed-player' + (each.id === player ? ' on' : '')); chip.type = 'button'; chip.setAttribute('aria-pressed', String(each.id === player));
        add(chip, 'span', FACES[each.avatar] || '🙂', 'face'); add(chip, 'span', each.name);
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
    const stopWatching = link.onChange(draw);
    function close() { if (!active) return; active = null; stopWatching(); app.classList?.remove('with-feeds'); render(link); }
    active = {close}; app.classList?.add('with-feeds');
    back.addEventListener('click', () => { if (win.history?.state?.cubbyCompanion) win.history.back(); else close(); });
    win.history?.pushState({cubbyCompanion: true}, '', win.location.pathname);
    draw(); if (active) (adding && !form.hidden ? url : back).focus?.();
  }
  win.addEventListener?.('popstate', () => { if (active) active.close(); else if (view && win.CubbyLink) win.CubbyLink.ready.then(link => { if (link) list(link); }); });
  win.addEventListener?.('pagehide', () => active?.close());
  // A newer app is out when the site's stamp is no longer the one this page loaded. The
  // shell is always fetched fresh, so a reload is the whole update; it happens only on
  // the home screen, never under open game controls or a feed being typed. An app left
  // in the background is not reloaded by the phone, so look each time it comes back.
  let looked = 0, newer = null;
  async function freshen() {
    const mine = win.CubbyShell; if (!mine || !win.fetch) return;
    if (!newer && Date.now() - looked > 10000) {
      looked = Date.now();
      try { const reply = await win.fetch('shell.js', {cache: 'no-store'}), found = reply.ok && /CubbyShell='([0-9a-f]+)'/.exec(await reply.text()); if (found && found[1] !== mine) newer = found[1]; } catch (_) {}
    }
    if (!newer || active || doc.visibilityState === 'hidden') return;
    // Once per version: a host serving mixed copies must never spin the page.
    try { if (win.sessionStorage.getItem('cubby:parents:reloaded') === newer) return; win.sessionStorage.setItem('cubby:parents:reloaded', newer); } catch (_) { return; }
    win.location.reload();
  }
  doc.addEventListener?.('visibilitychange', () => { if (doc.visibilityState === 'visible') freshen(); });
  win.addEventListener?.('pageshow', freshen);
  win.setInterval?.(freshen, 15 * 60 * 1000);
  // Two levels, like any app: the list of this phone's Cubbies, and one Cubby's own page. `view` is the
  // Cubby whose page is open. A phone with one Cubby opens on that Cubby until its owner goes back to the list.
  let view = null, listed = false;
  const HOUSE = '<svg class="house" viewBox="0 0 48 48" aria-hidden="true"><path class="roof" d="M24 3.5 44 18.5V39a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V18.5Z"/><rect class="door" x="11" y="20" width="26" height="18" rx="6"/><g class="face"><circle cx="19" cy="27.5" r="2.4"/><circle cx="29" cy="27.5" r="2.4"/><path d="M19.5 32.5q4.5 3.4 9 0"/></g></svg>';
  const called = cubby => cubby.name || (cubby.setup && !cubby.confirmed ? 'New Cubby' : 'Cubby');
  function said(cubby) { return cubby.connected ? ['Online', ' on'] : cubby.confirmed ? ['Away', ''] : cubby.setup ? ['Setting up', ' new'] : ['Pairing…', ' new']; }
  function show(link, id) { view = id; listed = false; win.history?.pushState({cubbyPage: true}, '', win.location.pathname); render(link); win.scrollTo?.(0, 0); }
  function list(link) { view = null; listed = true; render(link); }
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
      const row = add(app, 'button', '', 'cubby-row'); row.type = 'button'; row.setAttribute('aria-label', called(cubby) + ', ' + said(cubby)[0]);
      const mark = add(row, 'span', '', 'cubby-mark'); mark.innerHTML = HOUSE;
      const text = add(row, 'span', '', 'cubby-text'); add(text, 'span', called(cubby), 'cubby-name');
      const [word, cls] = said(cubby), line = add(text, 'span', '', 'cubby-line'); add(line, 'span', word, 'state' + cls);
      if (cubby.confirmed && cubby.players.length) add(line, 'span', cubby.players.map(player => FACES[player.avatar] || '🙂').join(' '), 'cubby-faces');
      add(row, 'span', '›', 'chevron');
      row.addEventListener('click', () => show(link, cubby.id));
    }
    const another = fold(app, 'another', 'Add another Cubby', 'card');
    const steps = add(another, 'ul');
    for (const step of ['New Cubby: point this phone’s camera at the code on its first screen.', 'Already set up: on the Cubby, open the gear tab and answer the question. ' + phoneStep + ' Scan the code with this phone’s camera.']) add(steps, 'li', step);
    pasteInstead(another);
    // What this phone calls itself on the Cubby; the Cubby hears it next time they connect.
    const me = add(app, 'button', '', 'quiet self'); me.type = 'button';
    add(me, 'span', 'This phone: ' + (win.CubbyLinkOptions.name || 'Phone')); add(me, 'span', '✎', 'pen');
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
  const FEW = 3, everything = new Set();   // Cubbies whose whole Store is unfolded
  function picture(row, artwork) { if (artwork) { const img = add(row, 'img'); img.src = artwork; img.alt = ''; img.loading = 'lazy'; img.referrerPolicy = 'no-referrer'; } else add(row, 'span', '', 'offer-blank').innerHTML = HOUSE; }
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
  function versionLine(words, told) {
    if (!told || !isVersion(told.installed)) return;
    add(words, 'span', 'Installed ' + told.installed + (isVersion(told.store) ? ' · Store ' + told.store : ''), 'game-version');
    if (told.state === 'updating') add(words, 'span', 'Updating…', 'game-version busy');
    else if (told.state === 'failed') add(words, 'span', told.store === told.installed || !isVersion(told.store) ? 'Couldn’t check for updates' : 'Couldn’t update', 'game-version bad');
  }
  function checkButton(link, cubby, card, told) {
    if (!told || !link.settings) return;
    const sent = checks.get(cubby.id);
    if (sent && (cubby.settingsDone?.includes(sent.id) || Date.now() - sent.at > 10 * 60 * 1000)) checks.delete(cubby.id);
    const asking = checks.has(cubby.id), busy = asking || (told.checking && cubby.connected);
    const go = add(card, 'button', !busy ? 'Check for updates' : cubby.connected ? 'Checking…' : 'Waiting for Cubby', 'quiet check-games'); go.type = 'button'; go.disabled = !!busy;
    go.addEventListener('click', () => { try { checks.set(cubby.id, {id: link.settings.send({check: {}}, {to: cubby.id}), at: Date.now()}); } catch (_) {} render(link); });
  }
  // What is on the Cubby. A game with grown-up controls is a row that opens them; the others are only listed.
  function ownGames(link, cubby, page, store) {
    const card = add(page, 'section', '', 'card own-games'); add(card, 'h2', 'On this Cubby');
    if (!Array.isArray(cubby.companions)) { add(card, 'p', 'Games show here once this Cubby is on its home screen. If they don’t, update Cubby.', 'hint'); return; }
    const told = new Map((store || []).map(game => [game.id, game])), rows = new Map(), versions = toldVersions(cubby);
    for (const game of cubby.companions) {
      if (!game || !/^[a-z0-9][a-z0-9-]{0,79}$/.test(game.id) || !cubby.games?.includes(game.id) || rows.has(game.id)) continue;
      try { rows.set(game.id, {id: game.id, companion: win.CubbyLinkAPI.validateCompanion(game.companion)}); } catch (_) {}
    }
    for (const game of store || []) if (game.state === 'installed' && !rows.has(game.id)) rows.set(game.id, {id: game.id});
    for (const id of cubby.games || []) if (!rows.has(id)) rows.set(id, {id});
    if (!rows.size) { add(card, 'p', 'No games yet.', 'hint'); return; }
    const list = add(card, 'div', '', 'offers');
    for (const game of rows.values()) {
      const known = told.get(game.id), row = add(list, game.companion ? 'button' : 'div', '', game.companion ? 'game' : 'offer');
      picture(row, known?.artwork || game.companion?.artwork);
      const words = add(row, 'span', '', 'offer-title'), plainId = game.id.replace(/~.*$/, '').replace(/-/g, ' ');
      add(words, 'span', known?.title || game.companion?.title || plainId.charAt(0).toUpperCase() + plainId.slice(1));
      if (versions && Object.hasOwn(versions.games, game.id)) versionLine(words, versions.games[game.id]);
      if (!game.companion) continue;
      row.type = 'button'; add(words, 'span', 'Grown-up controls', 'game-controls'); add(row, 'span', '›', 'chevron');
      row.addEventListener('click', () => openCompanion(link, cubby, game));
    }
    checkButton(link, cubby, card, versions);
  }
  function addGames(link, cubby, page, store) {
    if (!store) return;
    const more = cubby.settings.store.more, games = store.filter(game => game.state !== 'installed');
    if (!games.length && !more) return;
    const card = add(page, 'section', '', 'card add-games'); add(card, 'h2', 'Add games');
    const list = add(card, 'div', '', 'offers');
    // A game on its way, or one that failed, is never folded out of sight.
    const waiting = game => { const at = asked.get(cubby.id + '/' + game.id); return at && Date.now() - at <= 10 * 60 * 1000; };
    const all = everything.has(cubby.id) || games.length <= FEW + 1; let room = FEW;
    for (const game of games) {
      const key = cubby.id + '/' + game.id;
      if (asked.has(key) && (game.state !== 'store' || !waiting(game))) asked.delete(key);
      if (!all && game.state === 'store' && !asked.has(key) && room-- <= 0) continue;
      const row = add(list, 'div', '', 'offer'); picture(row, game.artwork);
      add(row, 'span', game.title, 'offer-title');
      if (game.state === 'installing') add(row, 'span', 'Installing…', 'offer-state busy');
      else if (asked.has(key)) add(row, 'span', cubby.connected ? 'Asking Cubby…' : 'Waiting for Cubby', 'offer-state busy');
      else {
        const go = add(row, 'button', game.state === 'failed' ? 'Try again' : 'Add', 'offer-add'); go.type = 'button'; go.setAttribute('aria-label', 'Add ' + game.title + ' to ' + called(cubby));
        go.addEventListener('click', () => { try { link.settings.send({install: {id: game.id}}, {to: cubby.id}); asked.set(key, Date.now()); } catch (_) {} render(link); });
      }
    }
    if (!all) { const show = add(card, 'button', 'Show all ' + games.length, 'quiet show-all'); show.type = 'button'; show.addEventListener('click', () => { everything.add(cubby.id); render(link); }); }
    if (more) add(card, 'p', 'There are more games in the Store on the Cubby itself.', 'hint');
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
      for (const {feed, who, waiting} of mine.values()) {
        const row = add(list, 'button', '', 'own-feed'), words = add(row, 'span', '', 'offer-title'); row.type = 'button';
        add(words, 'span', feed.name);
        const [word, cls] = waiting ? ['Waiting for Cubby', ''] : feedStatus(feed), whose = players.length > 1 ? who.map(each => each.name).join(', ') : '';
        const line = [word, whose].filter(Boolean).join(' · '); if (line) add(words, 'span', line, 'feed-line' + cls);
        add(row, 'span', '›', 'chevron');
        row.addEventListener('click', () => openFeeds(link, cubby.id, false, who[0].id));
      }
    }
    const go = add(card, 'button', 'Add a game feed', 'add-feed'); go.type = 'button'; go.addEventListener('click', () => openFeeds(link, cubby.id, true));
    const links = add(card, 'div', '', 'own-links');
    const all = add(links, 'button', 'All game feeds', 'text-link'); all.type = 'button'; all.addEventListener('click', () => openFeeds(link, cubby.id));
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
  // In the order a grown-up needs it: is it on, their own games, an update, the other games, then what is rarely touched.
  function cubbyPage(link, cubby) {
    app.replaceChildren();
    const bar = add(app, 'div', '', 'page-bar');
    const back = add(bar, 'button', '‹ Cubbies', 'page-back'); back.type = 'button';
    back.addEventListener('click', () => { if (win.history?.state?.cubbyPage) win.history.back(); else list(link); });
    const hero = add(app, 'section', '', 'hero'), mark = add(hero, 'span', '', 'cubby-mark big'); mark.innerHTML = HOUSE;
    const about = add(hero, 'div', '', 'hero-text');
    const title = add(about, 'button', '', 'name'); title.type = 'button';
    add(title, 'span', called(cubby)); add(title, 'span', '✎', 'pen'); title.setAttribute('aria-label', 'Rename ' + called(cubby));
    if (cubby.label && cubby.label === cubby.ownName) link.renamePairing(cubby.id, '');
    title.addEventListener('click', () => rename(link, cubby));
    const [word, cls] = said(cubby), line = add(about, 'div', '', 'hero-line'); add(line, 'span', word, 'state' + cls);
    if (cubby.confirmed) for (const player of cubby.players) { const who = add(line, 'span', '', 'who'); add(who, 'span', FACES[player.avatar] || '🙂', 'face'); add(who, 'span', player.name); }
    const page = add(app, 'div', '', 'page');
    if (!cubby.confirmed && cubby.setup) guide(page, cubby);
    else if (!cubby.confirmed) { const card = add(page, 'section', '', 'card'); add(card, 'p', 'Keep the Cubby on and this page open for a moment.', 'waiting'); if (unheard(cubby)) add(card, 'p', 'Still pairing? The Cubby may need its software update first: open its gear tab and choose updates, then show a new code.', 'hint may-update'); }
    else {
      if (!cubby.connected) add(page, 'p', 'This Cubby is off or out of reach. Changes you make wait until it’s next on its home screen.' + (unheard(cubby) ? ' ' + mayNeedUpdate : ''), 'away-note');
      const told = software(cubby), store = offered(cubby);
      ownFeeds(link, cubby, page);
      updateCard(link, cubby, page, told);
      ownGames(link, cubby, page, store);
      addGames(link, cubby, page, store);
      const untold = win.HandheldGameFeeds && link.settings && !cubby.settings;
      const settings = untold || told ? add(page, 'section', '', 'card settings') : null; if (settings) add(settings, 'h2', untold ? 'Settings' : 'Cubby software', 'settings-head');
      // Nothing here would look like nothing to find. A Cubby tells its settings from its home screen, so
      // silence is an older Cubby, one mid-game, or one not heard from since this app updated.
      if (untold) add(settings, 'p', 'Settings show here once this Cubby is on its home screen with version 0.60 or newer. To update it, open its gear tab and choose updates.', 'hint needs-update');
      if (told) { const version = add(settings, 'div', '', 'software-line'); add(version, 'span', 'Version ' + told.installed, 'software-version'); if (!told.next && !told.busy && !unheard(cubby)) add(version, 'span', 'Up to date ✓', 'offer-state done'); }
    }
    const remove = add(app, 'button', 'Forget ' + called(cubby), 'quiet forget'); remove.type = 'button';
    remove.addEventListener('click', () => { if (win.confirm('Forget ' + called(cubby) + '? You can pair again from its settings.')) { link.removePairing(cubby.id); list(link); } });
  }
  function render(link) {
    // Keep the embedded document and any in-progress edits alive while the
    // shared connection updates; the bridge pushes state into it separately.
    win.CubbyCarry?.();   // iPhone: keep the page's address able to hand these Cubbies to the home-screen app
    if (active) return;
    if (newer) freshen();
    const cubbies = link.pairings();
    if (!cubbies.length) { view = null; return unpaired(); }
    if (!view && !listed && cubbies.length === 1) view = cubbies[0].id;
    const open = view && cubbies.find(cubby => cubby.id === view);
    if (open) cubbyPage(link, open); else { view = null; home(link, cubbies); }
  }
  if (!win.CubbyLink) unpaired('This browser can’t connect to a Cubby. Try the phone’s own browser.');
  else win.CubbyLink.ready.then(async link => {
    if (!link) return unpaired(win.CubbyPairingCode ? 'That code couldn’t be used. Open Add a phone on the Cubby again and scan the new code.' : 'This browser can’t connect to a Cubby. Try the phone’s own browser.');
    link.onChange(() => render(link));
    let fresh = null;
    if (win.CubbyPairingCode) { try { fresh = await link.acceptPairing(win.CubbyPairingCode, win.CubbyPairingSetup ? {keep: true} : undefined); } catch (_) {} }
    // A code just scanned opens that Cubby's own page, not the list of every Cubby.
    if (fresh && link.pairings().some(item => item.id === fresh)) show(link, fresh); else render(link);
  });
})(window);
