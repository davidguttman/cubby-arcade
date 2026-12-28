/* Small game lifecycle/input bridge; games keep ownership of their content. */
(function (root, factory) {
  const api = factory(typeof module === 'object' && module.exports ? require('./input.js') : root.HandheldInput);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.HandheldSDK = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function (inputAPI) {
  'use strict';
  // A capability, not a screen. Cubby pins the player and title at launch;
  // this SDK only opens the host's directory while a game opts into play.
  function createMultiplayer(target, disposed) {
    let session;
    return Object.freeze({
      get available() { return !disposed() && typeof target.CubbyFriends?.open === 'function'; },
      async open() {
        if (disposed()) throw Error('Game host disposed');
        if (session) return session.opening;
        if (!target.CubbyFriends?.open) throw Error('Cubby Friends unavailable');
        const owner = session = {};
        function release() { if (session === owner) session = null; }
        owner.opening = (async () => {
          try {
            const directory = await target.CubbyFriends.open();
            if (session !== owner) throw Error('Lobby closed');
            return owner.lobby = createLobby(directory, release);
          } catch (error) { release(); throw error; }
        })();
        return owner.opening;
      },
      close() {
        const old = session;
        session = null; // Also fences a pending open, even if another one starts.
        return old?.lobby?.close();
      }
    });
  }

  function createLobby(directory, release) {
    const listeners = new Map();
    let status = 'idle', cards, watcher, match;
    const contacts = new Map();
    const card = f => Object.freeze({id:f.id, slot:f.slot, online:f.online, invited:!!f.ticket});
    function emit(name, value) {
      for (const listener of [...(listeners.get(name) || [])]) {
        // A preceding listener may already have accepted or cancelled.
        if ((name === 'friends' && value !== cards) || (name === 'status' && value !== status)) break;
        if (!listeners.get(name)?.has(listener)) continue;
        // A game callback must not interrupt transport cleanup or acknowledgments.
        try { listener(value); } catch (error) { console.error(error); }
      }
    }
    function setStatus(next) {
      if (next === status) return;
      status = next;
      emit('status', next);
    }
    function publish() {
      cards = Object.freeze(Array.from(contacts.values(), card));
      emit('friends', cards);
    }
    function stopWatching() {
      const old = watcher;
      watcher = null;
      for (const f of contacts.values()) { f.online = false; f.ticket = null; }
      return old?.close();
    }
    function watch() {
      stopWatching();
      contacts.clear();
      for (const entry of directory.list()) contacts.set(entry.id, {...entry, online:false, ticket:null});
      const current = watcher = directory.watch({
        onChange(id, online, ticket) {
          const f = contacts.get(id);
          if (watcher !== current || !f) return;
          const before = f.ticket;
          f.online = online;
          f.ticket = online ? ticket : null;
          // Two explicit invitations to each other are mutual consent. Only
          // the original pairing host keeps its offer; the other joins it.
          if (f.ticket && status === 'inviting' && match.friend === id) {
            f.ticket = null;
            if (!f.host) {
              const old = match;
              match = null;
              old.peer.close();
              begin('accepting', {friend:id, ticket, asHost:false});
            }
            return;
          }
          publish();
          if (watcher === current && f.ticket && before !== ticket) emit('invite', card(f));
        },
        onDecline(id, ticket) {
          if (watcher !== current || status !== 'inviting' ||
              match.friend !== id || match.ticket !== ticket) return;
          const f = card(contacts.get(id));
          finish('declined');
          emit('declined', f);
        }
      });
      publish();
    }
    function close(reason) {
      if (status === 'closed') return;
      const last = match;
      match = null;
      release();
      const withdrawal = stopWatching();
      const goodbye = last?.peer?.close();
      setStatus('closed');
      publish();
      if (reason) emit('ended', reason);
      listeners.clear();
      return Promise.all([withdrawal, goodbye]).then(() => {});
    }
    function finish(reason) {
      const last = match;
      if (!last) return;
      if (last.ready) return close(reason); // Do not advertise again after a game.
      match = null;
      last.peer?.close();
      try {
        if (watcher?.cancel) watcher.cancel(last.friend, last.ticket);
        else watch();
      } catch (error) {
        emit('error', error);
        return close('failed');
      }
      if (status !== 'closed') {
        setStatus('idle');
        emit('ended', reason);
      }
    }
    function begin(mode, options) {
      // Only an outgoing invite needs the presence channel during negotiation.
      if (mode !== 'inviting') stopWatching();
      const current = match = {...options, ready:false};
      try {
        current.peer = directory.connect({...options,
          onCode(code, expiresAt) {
            if (match === current && !current.ready) emit('code', {code, expiresAt});
          },
          onReady(entry) {
            if (match !== current || current.ready) return;
            current.ready = true;
            stopWatching();
            const friend = {...entry, online:true, ticket:null};
            current.contact = friend;
            contacts.set(entry.id, friend);
            publish();
            if (match !== current) return;
            setStatus('online');
            if (match === current) emit('connected', {friend:card(friend), asHost:mode === 'hosting' || mode === 'inviting'});
          },
          onStatus(value) {
            if (match !== current) return;
            if (value === 'closed' || value === 'expired' || value === 'failed') finish(value);
            else if (current.ready && (value === 'online' || value === 'offline')) {
              current.contact.online = value === 'online';
              setStatus(value);
              if (match === current) publish();
            }
          },
          onMessage(value) { if (match === current && current.ready) emit('message', value); }
        });
      } catch (error) {
        finish('failed');
        emit('error', error);
        return false;
      }
      setStatus(mode);
      if (match === current && !watcher) publish();
      return true;
    }
    function action(fn) {
      if (status !== 'idle' || match) return false;
      try { return fn(); }
      catch (error) { emit('error', error); return false; }
    }

    watch();
    return Object.freeze({
      get friends() { return cards; },
      get limit() { return directory.limit; },
      get status() { return status; },
      on(name, listener) {
        if (status === 'closed') throw Error('Lobby closed');
        if (typeof listener !== 'function') throw TypeError('Expected a listener');
        if (!listeners.has(name)) listeners.set(name, new Set());
        const set = listeners.get(name);
        set.add(listener);
        if (name === 'friends') listener(cards);
        if (name === 'status') listener(status);
        return () => set.delete(listener);
      },
      focus:id => action(() => {
        if (!contacts.has(id)) return false;
        watcher.focus(id);
        return true;
      }),
      forget:id => action(() => {
        if (!contacts.has(id)) return false;
        directory.forget(id);
        watch();
        return true;
      }),
      host:() => action(() => contacts.size < directory.limit && begin('hosting', {})),
      join:code => action(() => contacts.size < directory.limit &&
        typeof code === 'string' && /^[0-9]{6}$/.test(code) && begin('joining', {code})),
      invite:id => action(() => {
        const f = contacts.get(id);
        if (!f?.online || f.ticket) return false;
        return begin('inviting', {friend:id, ticket:watcher.offer(id), asHost:true});
      }),
      accept:id => action(() => {
        const ticket = contacts.get(id)?.ticket;
        return !!ticket && begin('accepting', {friend:id, ticket, asHost:false});
      }),
      decline:id => action(() => {
        const f = contacts.get(id);
        if (!f?.ticket) return false;
        if (watcher.decline) return watcher.decline(id, f.ticket);
        // Early hosts have no decline signal. Dismiss the offer locally.
        f.ticket = null;
        publish();
        return true;
      }),
      cancel() {
        if (!match || match.ready) return false;
        finish('cancelled');
        return true;
      },
      send:message => status === 'online' && match.peer.send(message),
      close:() => close()
    });
  }

  function createGameHost(options) {
    const target = options.target || globalThis;
    let game = null, disposed = false, suspended = false, systemMenu = !!target.HandheldGameShell?.isOpen();
    const multiplayer = createMultiplayer(target, () => disposed);
    target.addEventListener?.('handheld:quit', multiplayer.close);
    target.addEventListener?.('pagehide', multiplayer.close);
    const document = options.document || globalThis.document;
    function pause() { if (!disposed && game && !suspended) { suspended = true; game.stop(); } }
    function resume() { if (!disposed && game && suspended && !systemMenu && !(document && document.hidden)) { suspended = false; if (game.start) game.start(); game.wake(); } }
    function systemMenuChanged(event) { systemMenu = !!event.detail.open; if (systemMenu) pause(); else resume(); }
    if (target.addEventListener) target.addEventListener('handheld:system-menu', systemMenuChanged);
    function visibility() { if (document.hidden) pause(); else resume(); }
    if (target.addEventListener) { target.addEventListener('blur', pause); target.addEventListener('focus', resume); }
    if (document && document.addEventListener) document.addEventListener('visibilitychange', visibility);
    const input = (options.inputFactory || inputAPI.createInput)({target, document, preferences:options.preferences, onAction(event) {
      if (event.action === 'exit') { if (target.HandheldGameShell) target.HandheldGameShell.open(); else if (options.onExit) options.onExit(); }
      else if (game && !suspended) game.press(event.button);
    }, onRelease(event) {
      // Always passed on, suspended or not: a button let go during a pause must not stay down in the game.
      if (event.action !== 'exit' && game) game.release(event.button);
    }});
    return {
      input, multiplayer,
      saves: options.platform.saves(options.gameId, options.legacySaveKeys),
      pause, resume,
      start(instance) {
        if (disposed) throw Error('Game host disposed');
        if (typeof instance.press !== 'function' || typeof instance.release !== 'function') throw Error('A game needs press(button) and release(button): repeat a held direction yourself, between the two');
        if (game) { multiplayer.close(); game.stop(); } game = instance; suspended = false; if (systemMenu) pause(); else game.wake(); },
      dispose() {
        if (disposed) return;
        disposed = true;
        multiplayer.close();
        input.dispose();
        target.removeEventListener?.('handheld:quit', multiplayer.close);
        target.removeEventListener?.('pagehide', multiplayer.close);
        target.removeEventListener?.('handheld:system-menu', systemMenuChanged);
        target.removeEventListener?.('blur', pause);
        target.removeEventListener?.('focus', resume);
        document?.removeEventListener?.('visibilitychange', visibility);
        if (game) game.stop();
        game = null;
      }
    };
  }
  return {createGameHost};
});
