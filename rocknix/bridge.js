/* The local WPE host supplies installs; browser service workers are not used. */
(function (win) {
  'use strict';
  async function request(path, body) {
    const options = body === undefined ? {} : {method: 'POST',
      headers: {'Content-Type': 'application/json', 'X-Cubby-Session': win.CubbyDeviceToken},
      body: JSON.stringify(body)};
    const response = await win.fetch(path, options);
    if (!response.ok) throw Error('Local package operation failed');
    return response.json();
  }
  const listeners = new Set();
  let timer;
  let boot = win.CubbyBootstrap && typeof win.CubbyBootstrap === 'object' ? win.CubbyBootstrap : null;
  if (boot) {
    delete win.CubbyBootstrap;
    win.setTimeout(() => { boot = null; }, 10000);
  }
  function dropBoot() { boot = null; }
  function bootValue(key) {
    if (boot && Object.prototype.hasOwnProperty.call(boot, key)) {
      return Promise.resolve(JSON.parse(JSON.stringify(boot[key])));
    }
    return null;
  }
  async function status() {
    const seeded = bootValue('status');
    if (seeded) {
      delete boot.status;
      const states = await seeded;
      listeners.forEach(fn => fn(states));
      return states;
    }
    const states = await request('/api/status');
    listeners.forEach(fn => fn(states));
    return states;
  }
  const bridge = {
    library: () => bootValue('library') || request('/api/library'),
    catalog: () => bootValue('catalog') || request('/api/catalog'),
    readFeedState: () => bootValue('feeds') || request('/api/feeds/read', {}),
    writeFeedState: value => { dropBoot(); return request('/api/feeds/write', value); },
    fetchCatalog: url => request('/api/feeds/fetch', {url}).then(entries => { dropBoot(); return entries; }),
    // A copy outside the page, for the updates page and for tools on a plugged-in computer.
    setDeviceName: name => request('/api/device-name', {name}),
    installStatus: status,
    async install(id, {offer} = {}) {
      dropBoot();
      await request('/api/install', offer ? {id,offer} : {id});
      for (;;) {
        const states = await status();
        // Pending is verified and waiting for the hub: it switches on the next hub entry.
        if (['installed', 'pending'].includes(states[id]?.phase)) return;
        if (states[id]?.phase === 'error') throw Error('Install failed');
        await new Promise(resolve => setTimeout(resolve, 400));
      }
    },
    async update(id, {offer} = {}) {
      const reply=await request('/api/install', offer ? {id,offer,update:true} : {id});
      if(reply.skipped)return reply;
      dropBoot();
      for (;;) {
        const states=await status();
        if(['installed','pending'].includes(states[id]?.phase))return;
        if(states[id]?.phase==='error')throw Error('Install failed');
        await new Promise(resolve=>setTimeout(resolve,400));
      }
    },
    uninstall: id => { dropBoot(); return request('/api/uninstall', {id}); },
    power: mode => request('/api/power', {mode}),
    updateAttention: () => request('/api/update-attention'),
    updateNow: () => request('/api/update-now', {}),
    factoryReset: () => request('/api/factory-reset', {}),
    version: () => request('/api/version'),
    onInstallState(fn) {
      listeners.add(fn);
      if (!timer) timer = setInterval(() => status().catch(() => {}), 800);
      return () => {listeners.delete(fn); if (!listeners.size) {clearInterval(timer); timer = null;}};
    }
  };
  // The hub's gear tab is the only settings screen. It asks an adult math question,
  // then shows labeled buttons for the device pages alongside shared settings.
  win.HandheldPlatformOptions = {kind: 'kiosk', bridge, settings: [
    {icon: 'wifi', label: 'Wi-Fi settings', caption: 'Wi-Fi', href: '/adult/network'},
    {icon: 'update', label: 'Cubby updates', caption: 'Updates', href: '/adult/updates', notice: true},
    {icon: 'headphones', label: 'Bluetooth headphones', caption: 'Headphones', href: '/adult/headphones', afterFeeds: true},
    {icon: 'diagnostics', label: 'Diagnostics', href: '/adult/diagnostics', advanced: true}
  ]};
  // The browser under this page has grown and wants a fresh start (rocknix/server.py). The screen keeps this picture
  // while that happens but takes no presses, so wait until the plain shelf has been left alone for a moment.
  function refreshWhenQuiet(quiet) {
    const doc = win.document, STEP = 50;
    let still = 0;
    const touched = () => { if (still > 0) still = 0; };
    const pressed = () => [...(win.navigator.getGamepads?.() || [])].some(pad => pad?.connected
      && (pad.buttons.some(b => b.pressed) || pad.axes.some(a => Math.abs(a) > .5)));
    // The library's shelf with nothing over it: what the fresh page opens on by itself.
    const shelfCard = () => {
      if (doc.querySelector('dialog[open],.launch-splash,.player-picker:not([hidden]),.options-panel:not([hidden])')) return null;
      if (doc.querySelector('.view-nav [aria-current="page"]')?.getAttribute('aria-label') !== 'library') return null;
      return doc.querySelector('.game-card.is-selected');
    };
    // A tap can fall between two looks at the pad; the focus it moves does not.
    for (const name of ['keydown', 'pointerdown', 'focusin']) win.addEventListener(name, touched, true);
    const watch = win.setInterval(async () => {
      const card = shelfCard();
      if (!card || pressed()) { touched(); return; }
      if ((still += STEP) < Math.max(quiet, 500)) return;
      still = -Infinity; // one question at a time
      try {
        win.sessionStorage.setItem('cubby:game-return', card.dataset.gameId);
        await request('/api/web-refresh', {});
        win.clearInterval(watch);
      } catch { still = 0; } // something is being checked or installed: ask again after another quiet moment
    }, STEP);
  }
  if (Number.isFinite(boot?.webRefresh)) refreshWhenQuiet(boot.webRefresh);
  // Players, saves, Phones, controller, feeds and power are the shared hub's own tiles.
  // Hold L+R+Start for the gear tab lives in the shared hub (runtime/core/hub.js).
})(window);
