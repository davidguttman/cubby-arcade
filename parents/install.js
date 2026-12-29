/* Installation belongs to this adult companion, not the wordless game hub. */
(function (win) {
  'use strict';
  const doc = win.document, nav = win.navigator;
  const card = doc.getElementById('install-card'), button = doc.getElementById('install-button');
  const help = doc.getElementById('install-help'), offline = doc.getElementById('offline-note');
  const demo = doc.getElementById('install-demo'), steps = doc.getElementById('install-steps');
  const display = win.matchMedia('(display-mode: standalone)');
  let prompt = null, installedHere = false;
  // A notice above everything, until it is dismissed or the app is installed. Dismissed, it is one quiet button
  // at the foot of the page, so it can still be found.
  const DISMISSED = 'cubby:parents:install-dismissed:v1';
  const details = doc.getElementById('install-details'), dismiss = doc.getElementById('install-dismiss'), again = doc.getElementById('install-again');
  let dismissed = false; try { dismissed = win.localStorage.getItem(DISMISSED) === '1'; } catch (_) {}
  function setDismissed(value) {
    dismissed = value; try { if (value) win.localStorage.setItem(DISMISSED, '1'); else win.localStorage.removeItem(DISMISSED); } catch (_) {}
    render();
  }
  dismiss?.addEventListener('click', () => setDismissed(true));
  again?.addEventListener('click', () => { setDismissed(false); if (details) details.open = true; win.scrollTo?.(0, 0); });
  const installed = () => installedHere || display.matches || nav.standalone === true;
  // A phone can say it is offline when it is not. A Cubby heard from just now proves it wrong.
  let link = null;
  function renderOffline() { offline.hidden = nav.onLine !== false || !!link?.pairings().some(cubby => cubby.connected); }
  function render() {
    renderOffline();
    const offer = !installed() && !!win.isSecureContext;
    card.hidden = !offer || dismissed; if (again) again.hidden = !offer || !dismissed;
    button.hidden = !prompt || installed();
    const ios = /iPad|iPhone|iPod/.test(nav.userAgent) || (nav.platform === 'MacIntel' && nav.maxTouchPoints > 1);
    help.hidden = !!prompt;
    // Which phone this is decides the steps, and a small looping picture shows where to tap.
    // Safari 26 moved Share off its bar and behind the menu button, and folded Add to Home Screen under
    // View More. (Checked against screenshots from a real iPhone, December 2026.) Older Safari has Share on the bar.
    const safari = Number((/Version\/(\d+)/.exec(nav.userAgent) || [])[1] || 0);
    const kind = ios ? (safari >= 26 ? 'ios26' : 'ios') : /Android/.test(nav.userAgent) ? 'android' : 'other';
    if (steps && steps.dataset?.kind !== kind + (prompt ? '+' : '')) {
      if (steps.dataset) steps.dataset.kind = kind + (prompt ? '+' : '');
      const share = '<svg class="glyph" viewBox="0 0 24 24" aria-label="Share"><path d="M12 15V3m0 0L8 7m4-4 4 4M6 11H5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-8a1 1 0 0 0-1-1h-1"/></svg>';
      const menu = '<svg class="glyph" viewBox="0 0 24 24" aria-label="menu"><path d="M5 7h14M5 12h14M5 17h9"/></svg>';
      const lines = kind === 'ios26' ? [['Tap the menu button', 'The ' + menu + ' button at the bottom of Safari, left of the address.'], ['Tap Share', 'It’s at the top of the menu.'], ['Tap View More', 'The ⌄ button at the end of the row of round buttons.'], ['Tap Add to Home Screen', 'Scroll down the list to find it.'], ['Tap Add', 'Cubby’s house appears on your home screen.']]
        : kind === 'ios' ? [['Tap Share', 'The ' + share + ' button at the bottom of Safari. In Chrome it’s at the top right.'], ['Tap Add to Home Screen', 'You may need to scroll down the list to find it.'], ['Tap Add', 'Cubby’s house appears on your home screen.']]
        : kind === 'android' && prompt ? [['Tap Install Cubby', 'The button just below.'], ['Tap Install', 'Cubby’s house appears with your other apps.']]
        : kind === 'android' ? [['Tap ⋮', 'The three dots at the top right of Chrome.'], ['Tap Add to Home screen', 'It may say Install app.'], ['Tap Install', 'Cubby’s house appears with your other apps.']]
        : [['Open your browser’s menu', ''], ['Choose Install app', 'It may say Add to Home Screen.']];
      steps.innerHTML = lines.map(([title, text]) => '<li><span class="step-mark"></span><span class="step-text"><strong>' + title + '</strong>' + (text ? '<span>' + text + '</span>' : '') + '</span></li>').join('');
      if (demo) {
        demo.hidden = kind === 'other' || (kind === 'android' && !!prompt);
        const house = '<svg viewBox="0 0 48 48"><path fill="#ffc94d" d="M24 3.5 44 18.5V39a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5V18.5Z"/><rect fill="#3a2410" x="11" y="20" width="26" height="18" rx="6"/></svg>';
        demo.className = 'demo ' + (kind === 'ios26' ? 'ios ios26' : kind);
        if (steps.classList) steps.classList.toggle('long', lines.length > 3);
        demo.innerHTML = '<div class="phone"><div class="scene one"><div class="page-lines"><i></i><i></i><i></i></div><div class="chrome">' + (kind === 'ios26' ? menu : kind === 'ios' ? share : '<b>⋮</b>') + '<span class="tap"></span></div></div>'
          + '<div class="scene two"><div class="sheet"><i></i><i class="pick">' + (kind === 'android' ? 'Add to Home screen' : 'Add to Home Screen') + '<span class="tap"></span></i><i></i></div></div>'
          + '<div class="scene three"><div class="icons"><i></i><i></i><i></i><i></i><i></i><i class="cubby">' + house + '</i></div></div></div>';
      }
    }
    help.textContent = ios ? 'Leave Open as Web App on if it’s shown. If these steps don’t match your phone, look for Share, then Add to Home Screen.' : 'In your browser’s menu, choose Install app or Add to Home Screen. If that’s missing, try Chrome.';
  }
  win.addEventListener('beforeinstallprompt', event => { event.preventDefault(); prompt = event; render(); });
  win.addEventListener('appinstalled', () => { installedHere = true; prompt = null; render(); });
  win.addEventListener('online', render); win.addEventListener('offline', render);
  display.addEventListener?.('change', render);
  button.addEventListener('click', async () => {
    if (!prompt) return;
    const current = prompt; prompt = null; button.disabled = true;
    try { await current.prompt(); await current.userChoice; } catch (_) { /* Browser menu remains available. */ }
    finally { button.disabled = false; render(); }
  });
  render();
  win.CubbyLink?.ready.then(ready => { if (!ready) return; link = ready; link.onChange(renderOffline); renderOffline(); });
  if (win.isSecureContext && nav.serviceWorker) {
    win.addEventListener('load', () => {
      nav.serviceWorker.register('worker.js', {scope: '/parents/', updateViaCache: 'none'}).catch(() => {
        // Browsing/pairing still works when offline storage is unavailable.
        help.hidden = false;
        help.textContent = 'Offline setup isn’t available right now. You can still use Cubby in this browser while connected.';
      });
    });
  }
})(window);
