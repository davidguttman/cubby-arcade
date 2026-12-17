/* Runs before link.js. A scanned code arrives in the address after '#', which is
 * never sent to a server; take it out of the address bar and history at once. */
(function (win) {
  'use strict';
  const params = new URLSearchParams(win.location.hash.slice(1)), code = params.get('pair'), relay = params.get('relay');
  const name = /iPhone/.test(navigator.userAgent) ? 'iPhone' : /iPad/.test(navigator.userAgent) ? 'iPad' : /Android/.test(navigator.userAgent) ? 'Android phone' : 'Phone';
  try { if (relay && /^https:\/\/[a-z0-9.-]+(:\d+)?$|^http:\/\/127\.0\.0\.1:\d+$/.test(relay)) win.localStorage.setItem('cubby:parent-link:relay', relay); } catch (_) {}
  if (code) win.history.replaceState(null, '', win.location.pathname + win.location.search);
  // Home Screen apps cannot always receive camera links from Safari. Paste a
  // trusted Cubby link instead; never navigate to a pasted arbitrary URL.
  win.CubbyParsePairingLink = function (text) {
    const url = new URL(String(text).trim());
    const allowed = [win.location.origin, 'https://play.cubbyarcade.com', 'https://cubbyarcade.com', 'https://cubby.david.app'];
    if (!allowed.includes(url.origin) || url.username || url.password || url.pathname !== '/parents/' || url.search) throw Error('Not a Cubby pairing link');
    const values = new URLSearchParams(url.hash.slice(1)), pair = values.get('pair'), via = values.get('relay');
    if (!pair || !/^[A-Za-z0-9_-]{22}$/.test(pair) || !win.CubbyLinkAPI.validCode(pair)) throw Error('Invalid pairing code');
    if (via && !/^https:\/\/[a-z0-9.-]+(:\d+)?$|^http:\/\/127\.0\.0\.1:\d+$/.test(via)) throw Error('Invalid relay');
    return {code: pair, relay: via};
  };
  // An iPhone's home-screen app keeps its own storage, apart from Safari's. So that the Cubbies linked in
  // Safari come along, the page's address carries them (after '#', never sent to a server) while it is
  // open in Safari, and the home-screen app takes them in the first time it opens. iOS only starts a
  // home-screen app at the page's own address when the page has no manifest, so Safari on iOS gets none.
  const STATE = 'cubby:parent-link:v1', CARRIED = 'cubby:parent-link:carried';
  const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  const standalone = !!win.matchMedia?.('(display-mode: standalone)').matches || navigator.standalone === true;
  const carried = params.get('carry');
  if (carried) {
    try {
      if (standalone && win.localStorage.getItem(CARRIED) !== carried) {
        const mine = JSON.parse(win.localStorage.getItem(STATE) || 'null');
        const theirs = JSON.parse(decodeURIComponent(escape(win.atob(carried.replace(/-/g, '+').replace(/_/g, '/')))));
        const sound = theirs && typeof theirs.id === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(theirs.id) && Array.isArray(theirs.pairings) && theirs.pairings.length <= 32
          && theirs.pairings.every(item => item && typeof item.room === 'string' && typeof item.code === 'string' && /^[A-Za-z0-9_-]{22}$/.test(item.code));
        if (sound && !(mine && Array.isArray(mine.pairings) && mine.pairings.length)) win.localStorage.setItem(STATE, JSON.stringify(theirs));
        win.localStorage.setItem(CARRIED, carried);   // once: Cubbies forgotten in the app stay forgotten
      }
    } catch (_) {}
    if (!code) win.history.replaceState(win.history.state, '', win.location.pathname + win.location.search);
  }
  if (ios && !standalone) {
    win.document?.querySelector?.('link[rel="manifest"]')?.remove();
    win.CubbyCarry = function () {
      try {
        const state = JSON.parse(win.localStorage.getItem(STATE) || 'null');
        if (!state || !Array.isArray(state.pairings) || !state.pairings.length) return;
        const slim = {id: state.id, pairings: state.pairings.map(item => ({room: item.room, code: item.code, role: item.role, created: item.created,
          ...(item.confirmed ? {confirmed: true} : {}), ...(item.keep ? {keep: true} : {}), ...(item.label ? {label: item.label} : {}), ...(item.name ? {name: item.name} : {})}))};
        const text = win.btoa(unescape(encodeURIComponent(JSON.stringify(slim)))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
        if (text.length < 6000) win.history.replaceState(win.history.state, '', win.location.pathname + win.location.search + '#carry=' + text);
      } catch (_) {}
    };
  }
  win.CubbyPairingCode = code || null;
  // From a new Cubby's first screen: it has never been online, so this pairing waits for it.
  win.CubbyPairingSetup = !!code && params.get('setup') === '1';
  let own = null; try { own = win.localStorage.getItem('cubby:parent-link:name'); } catch (_) {}
  win.CubbyLinkOptions = {role: 'parent', name: own || name};   // link.js reads the stored name too, for game pages
})(window);
