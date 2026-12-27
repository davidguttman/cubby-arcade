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
    {icon: 'headphones', label: 'Bluetooth headphones', caption: 'Headphones', href: '/adult/headphones', afterSaves: true},
    {icon: 'diagnostics', label: 'Diagnostics', href: '/adult/diagnostics', advanced: true}
  ]};
  // Players, saves, Phones, controller, feeds and power are the shared hub's own tiles.
  // Hold L+R+Start for the gear tab lives in the shared hub (runtime/core/hub.js).
})(window);
