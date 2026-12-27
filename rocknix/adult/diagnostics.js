(() => {
  'use strict';
  const token = document.querySelector('meta[name="cubby-session"]').content;
  const $ = id => document.getElementById(id);
  const back = $('back'), action = $('action');
  const delivery = {sent: 'Report sent', pending: 'Waiting to send', retry: 'Upload failed. Retrying…'};
  let ready = false, next = null, timer, generation = 0;

  function render(state) {
    const enabled = state?.enabled === true;
    $('consent').hidden = enabled;
    $('access').hidden = !enabled;
    $('code').textContent = enabled ? state.code.match(/.{4}/g).join(' ') : '';
    $('status').textContent = !state ? 'Could not check diagnostics.' :
      enabled ? 'On · ' + delivery[state.delivery] : 'Off';
    action.textContent = !state ? 'Check again' : enabled ? 'Turn off and clear local logs' : 'Turn on diagnostics';
    next = !state ? 'status' : enabled ? 'disable' : 'enable';
    if (state?.clearFailed) {
      $('status').textContent = 'Off for now. Card error: sharing may restart on reboot.';
      action.textContent = 'Retry clearing local logs';
      next = 'disable';
    }
    action.setAttribute('aria-disabled', 'false');
  }

  async function request(command, poll = false) {
    clearTimeout(timer);
    const current = ++generation;
    if (!poll) {
      next = null;
      action.setAttribute('aria-disabled', 'true');
    }
    let state;
    try {
      const response = await fetch('/api/diagnostics', {
        method: 'POST', cache: 'no-store', redirect: 'error',
        headers: {'Content-Type': 'application/json', 'X-Cubby-Session': token},
        body: JSON.stringify({action: command})
      });
      if (!response.ok) throw Error();
      state = await response.json();
      if (typeof state.enabled !== 'boolean' || (state.enabled &&
          (!/^[A-Z2-7]{20}$/.test(state.code) || !Object.hasOwn(delivery, state.delivery)))) throw Error();
    } catch {
      state = null;
    }
    // Turning off must not have to wait for a status read, or be undone by its late reply.
    if (current !== generation) return;
    if (poll && !state) $('status').textContent = 'Could not refresh. Retrying…';
    else render(state);
    if (state && !ready) { ready = true; window.CubbyUIReady?.(); }
    if (state?.enabled || (poll && !state)) timer = setTimeout(() => request('status', true), 3000);
  }

  action.onclick = () => {
    if (!next) return;
    back.focus();
    request(next);
  };
  back.onclick = () => location.replace('/#options');
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') back.click();
    else if (['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(event.key)) {
      event.preventDefault();
      (['ArrowUp','ArrowLeft'].includes(event.key) ? back : action).focus();
    }
  });

  let last;
  function pollPad() {
    requestAnimationFrame(pollPad);
    let pad;
    try { pad = [...(navigator.getGamepads?.() || [])].find(p => p?.connected); }
    catch { return; }
    const down = pad?.buttons.map(b => b.pressed);
    if (down && pad.axes) {
      down[12] ||= pad.axes[1] < -.6;
      down[13] ||= pad.axes[1] > .6;
      down[14] ||= pad.axes[0] < -.6;
      down[15] ||= pad.axes[0] > .6;
    }
    // Ignore the held A that opened the page.
    if (last && down) {
      const edge = n => down[n] && !last[n];
      if (edge(1)) back.click();
      else if (edge(0)) document.activeElement?.click();
      else if (edge(12) || edge(14)) back.focus();
      else if (edge(13) || edge(15)) action.focus();
    }
    last = down;
  }
  back.focus();
  requestAnimationFrame(pollPad);
  request('status');
})();
