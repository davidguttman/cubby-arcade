(() => {
  'use strict';
  const token = document.querySelector('meta[name="cubby-session"]').content;
  const $ = id => document.getElementById(id);
  const back = $('back'), action = $('action');
  const messages = {
    connecting: 'Connecting…', ready: 'One-time support code',
    sending: 'Sending report…', waiting: 'Waiting for confirmation…',
    retry: 'Reconnecting… Check Wi-Fi.', sent: 'Report received',
    expired: 'Code expired', failed: 'Could not share the report'
  };
  let ready = false, next = null, generation = 0, close, countdown;

  function display(status, code, deadline) {
    clearInterval(countdown);
    $('status').textContent = messages[status];
    $('code').textContent = code || '';
    $('instruction').textContent = code
      ? 'Share these three words privately with support. Keep this screen open.'
      : status === 'sent' ? '' : 'Reopen Diagnostics for a new code.';
    $('expiry').textContent = '';
    if (code) {
      const update = () => {
        const seconds = Math.max(0, Math.ceil((deadline - performance.now()) / 1000));
        $('expiry').textContent = 'Expires in ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0') + ' or when you leave';
      };
      update();
      countdown = setInterval(update, 1000);
    }
  }

  function stop() {
    ++generation;
    close?.();
    close = null;
    clearInterval(countdown);
    $('code').textContent = $('instruction').textContent = $('expiry').textContent = '';
  }

  async function post(command) {
    const response = await fetch('/api/diagnostics', {
      method: 'POST', cache: 'no-store', redirect: 'error',
      headers: {'Content-Type': 'application/json', 'X-Cubby-Session': token},
      body: JSON.stringify({action: command})
    });
    if (!response.ok) throw Error();
    return response.json();
  }

  async function request(command) {
    stop();
    const current = generation;
    next = null;
    action.setAttribute('aria-disabled', 'true');
    let state;
    try {
      state = await post(command);
      if (typeof state.enabled !== 'boolean') throw Error();
    } catch { state = null; }
    if (current !== generation || document.hidden) return;
    const enabled = state?.enabled === true;
    $('consent').hidden = enabled;
    $('access').hidden = !enabled;
    action.textContent = !state ? 'Check again' : enabled ? 'Turn off and clear local logs' : 'Turn on diagnostics';
    next = !state ? 'status' : enabled ? 'disable' : 'enable';
    if (enabled) {
      try {
        close = window.openDiagnosticLink({
          api: window.CubbyLinkAPI, crypto: window.crypto, fetch: window.fetch.bind(window),
          snapshot: () => post('snapshot'), display
        });
      } catch { display('failed'); }
    } else if (state?.clearFailed) {
      $('status').textContent = 'Off for now. Card error: logging may restart on reboot.';
      action.textContent = 'Retry clearing local logs';
      next = 'disable';
    } else {
      $('status').textContent = state ? 'Off' : 'Could not check diagnostics.';
    }
    action.setAttribute('aria-disabled', 'false');
    if (state && !ready) { ready = true; window.CubbyUIReady?.(); }
  }

  window.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) stop();
    else request('status');
  });
  action.onclick = () => {
    if (!next) return;
    back.focus();
    request(next);
  };
  back.onclick = () => { stop(); location.replace('/#options'); };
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
