/* Players: each one has its own game saves and favorites.
 *
 * The first player keeps exactly the storage every earlier Cubby used, so nothing
 * is migrated and a device that rolls back still finds those saves. Every other
 * player's storage sits under one prefix that no game or older Cubby reads.
 *
 * Hosts inject this script into game pages after their own modules and before the
 * game's scripts. There it gives the page the launching player's storage, so frozen
 * game releases, including ones that use localStorage directly, save per player
 * without a byte of the game changing. The hub loads it without that marker. */
(function (root, factory) {
  const api = factory(root);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else { root.HandheldProfiles = api; api.enterGamePage(root); }
})(typeof globalThis !== 'undefined' ? globalThis : this, function (root) {
  'use strict';
  const FIRST = 'p_first';
  const REGISTRY_KEY = 'cubby:profiles:v1';
  // Per tab: the player the hub launched with. A game page always runs as that
  // player, whatever another tab chooses; switching happens only on the hub.
  const PIN_KEY = 'cubby:profile';
  const FRIENDS_KEY = 'cubby:friends:v1';
  const AVATARS = Object.freeze(['fox', 'frog', 'bear', 'bunny', 'panda', 'owl', 'cat', 'chick']);
  // A fresh Cubby has one player, Cubby, wearing the Cubby house. The first child to
  // press + takes that player over: same id, same saves, their animal and name.
  const CUBBY = 'cubby';
  // A player is called after their animal until an adult gives them a name.
  const ANIMAL_NAMES = Object.freeze({cubby: 'Cubby', fox: 'Fox', frog: 'Frog', bear: 'Bear', bunny: 'Bunny', panda: 'Badger', owl: 'Owl', cat: 'Cat', chick: 'Duck'});
  const PICTURES = [CUBBY, ...AVATARS];
  // A child's own name is the one word the child-facing hub shows (see AGENTS.md).
  // Short enough to read under a face: letters and the marks names use.
  const NAME_LENGTH = 12;
  function cleanName(raw) {
    if (typeof raw !== 'string') throw Error('Name required');
    const name = raw.normalize('NFC').trim().replace(/\s+/g, ' ');
    if (!name) throw Error('Name required');
    if ([...name].length > NAME_LENGTH) throw Error('Name too long');
    if (!/^[\p{L}\p{M}\p{N}][\p{L}\p{M}\p{N} '’.-]*$/u.test(name)) throw Error('Use letters in a name');
    return name;
  }
  const sameName = (a, b) => a.toLocaleLowerCase() === b.toLocaleLowerCase();
  const nameOf = profile => profile.name || ANIMAL_NAMES[profile.avatar];
  // Cubby's own settings, which every player shares, even when read from a game page.
  const SHARED_KEYS = new Set(['handheld:preferences:v1', 'cubby:controller-labels:v1']);
  // The underscore keeps player ids apart from every game id and system id, which
  // allow only lowercase letters, digits and hyphens.
  const ID = /^p_[a-z0-9]{1,24}$/;
  const validId = id => typeof id === 'string' && ID.test(id);
  function prefix(id) {
    if (!validId(id)) throw Error('Invalid player');
    return id === FIRST ? '' : 'cubby:profile:' + id + ':';
  }
  // The same game from a second feed is a copy with its own key (game-feeds.js owns the
  // grammar: id, '~', the feed's mark). A copy's page gets storage of its own inside the
  // player's, so a test build never reads or writes the released game's saves.
  const COPY = /^[a-z0-9][a-z0-9-]{0,79}~[a-f0-9]{12}$/;
  function copyPrefix(key) {
    if (typeof key !== 'string' || !COPY.test(key)) throw Error('Invalid game copy');
    return 'cubby:copy:' + key + ':';
  }
  // The copy a game page belongs to, from where the host serves it; null for a plain install.
  function copyOf(pathname) {
    const match = /^\/(?:games|__cubby_games__)\/([a-z0-9][a-z0-9-]{0,79}~[a-f0-9]{12})\//.exec(String(pathname || ''));
    return match ? match[1] : null;
  }

  function scopeStorage(storage, id, copy) {
    const pre = prefix(id) + (copy ? copyPrefix(copy) : '');
    if (!pre || !storage) return storage;
    const name = key => { key = String(key); return SHARED_KEYS.has(key) ? key : pre + key; };
    function own() {
      const keys = [];
      for (let i = 0; i < storage.length; i++) { const key = storage.key(i); if (key && key.startsWith(pre)) keys.push(key.slice(pre.length)); }
      return keys;
    }
    const scoped = {
      getItem: key => storage.getItem(name(key)),
      setItem: (key, value) => storage.setItem(name(key), String(value)),
      removeItem: key => storage.removeItem(name(key)),
      key: index => own()[index] ?? null,
      clear() { for (const key of own()) storage.removeItem(pre + key); },
      get length() { return own().length; }
    };
    // A real Storage also answers named access (storage.x = 1); keep that scoped too.
    const named = key => typeof key === 'string' && !(key in scoped);
    return new Proxy(scoped, {
      get: (target, key) => named(key) ? target.getItem(key) ?? undefined : target[key],
      set: (target, key, value) => { if (!named(key)) return false; target.setItem(key, value); return true; },
      deleteProperty: (target, key) => { if (named(key)) target.removeItem(key); return true; },
      has: (target, key) => key in target || (named(key) && target.getItem(key) !== null)
    });
  }

  function implicit() { return {stored: false, profiles: [{id: FIRST, avatar: CUBBY}], active: FIRST}; }
  function readRegistry(storage) {
    try {
      const value = JSON.parse(storage.getItem(REGISTRY_KEY));
      if (!value || !Array.isArray(value.profiles) || !value.profiles.length || value.profiles.length > AVATARS.length) return implicit();
      const profiles = [], ids = new Set(), avatars = new Set();
      for (const entry of value.profiles) {
        if (!entry || !validId(entry.id) || ids.has(entry.id) || !PICTURES.includes(entry.avatar) || avatars.has(entry.avatar)) return implicit();
        ids.add(entry.id); avatars.add(entry.avatar);
        // A damaged name falls back to the animal; it never costs the player their saves.
        let name; try { if (entry.name !== undefined) name = cleanName(entry.name); } catch (_) {}
        profiles.push(name && name !== ANIMAL_NAMES[entry.avatar] ? {id: entry.id, avatar: entry.avatar, name} : {id: entry.id, avatar: entry.avatar});
      }
      return {stored: true, profiles, active: ids.has(value.active) ? value.active : profiles[0].id};
    } catch (_) { return implicit(); }
  }
  function readPin(session, registry) {
    try { const id = session && session.getItem(PIN_KEY); return registry.profiles.some(p => p.id === id) ? id : null; } catch (_) { return null; }
  }
  function current({storage, session}) {
    const registry = readRegistry(storage);
    return readPin(session, registry) || registry.active;
  }

  // The hub's view of the players. `platform` supplies host file access for saves.
  function createProfiles(options) {
    const {storage, session} = options, platform = options.platform || {};
    const random = options.random || (() => { const value = new Uint32Array(1); root.crypto.getRandomValues(value); return value[0] / 2 ** 32; });
    let registry = readRegistry(storage);
    const find = id => registry.profiles.find(p => p.id === id);
    function write(profiles, active) {
      const next = {profiles: profiles.map(p => p.name ? {id: p.id, avatar: p.avatar, name: p.name} : {id: p.id, avatar: p.avatar}), active};
      storage.setItem(REGISTRY_KEY, JSON.stringify(next));
      registry = {stored: true, ...next};
    }
    function pin(id) { try { if (session) session.setItem(PIN_KEY, id); } catch (_) {} }
    // Only animals are chosen; the Cubby house belongs to a fresh Cubby alone.
    function freeAvatar(avatar, except) {
      if (!AVATARS.includes(avatar)) throw Error('Unknown picture');
      if (registry.profiles.some(p => p.avatar === avatar && p.id !== except)) throw Error('Picture already used');
    }
    // No two players share a name, whether an adult chose it or it is their animal's.
    function freeName(name, except) {
      if (registry.profiles.some(p => p.id !== except && sameName(nameOf(p), name))) throw Error('Name already used');
    }
    function newId() {
      for (;;) {
        let id = 'p_';
        for (let i = 0; i < 10; i++) id += '0123456789abcdefghijklmnopqrstuvwxyz'[Math.floor(random() * 36)];
        if (id !== FIRST && !find(id)) return id;
      }
    }
    // The host must be playing as this player before any game page can save.
    async function enter(id) {
      if (!find(id)) throw Error('Unknown player');
      if (platform.useProfile) await platform.useProfile(id);
      pin(id);
    }
    // Still the fresh Cubby: one player, wearing the house. + takes it over.
    const fresh = () => registry.profiles.length === 1 && registry.profiles[0].avatar === CUBBY;
    const add = (avatar, raw) => {
      if (registry.profiles.length >= AVATARS.length) throw Error('No pictures left');
      freeAvatar(avatar);
      const name = raw === undefined ? undefined : cleanName(raw);
      const profile = {id: newId(), avatar, ...(name && name !== ANIMAL_NAMES[avatar] ? {name} : {})};
      freeName(nameOf(profile));
      write([...registry.profiles, profile], registry.active);
      return {id: profile.id, avatar, name: nameOf(profile), named: !!profile.name};
    };
    return {
      list: () => registry.profiles.map(p => ({id: p.id, avatar: p.avatar, name: nameOf(p), named: !!p.name})),
      fresh,
      freeAvatars: () => AVATARS.filter(avatar => !registry.profiles.some(p => p.avatar === avatar)),
      // The player + names: the fresh Cubby it takes over, or null for a new one.
      claimTarget: () => fresh() ? registry.profiles[0].id : null,
      // A child's +: an animal and a name, both required. On a fresh Cubby this is the
      // same player renamed, keeping its saves; after that it adds a player.
      claim(avatar, raw) {
        const name = cleanName(raw);
        if (!fresh()) return add(avatar, name);
        const target = registry.profiles[0];
        freeAvatar(avatar, target.id); freeName(name, target.id);
        const next = {id: target.id, avatar, ...(name !== ANIMAL_NAMES[avatar] ? {name} : {})};
        write([next], target.id);
        return {id: next.id, avatar, name, named: !!next.name};
      },
      current: () => readPin(session, registry) || registry.active,
      pinned: () => readPin(session, registry),
      storageFor: id => scopeStorage(storage, id),
      enter,
      async select(id) {
        await enter(id);
        if (registry.stored && registry.active !== id) write(registry.profiles, id);
      },
      add,
      setAvatar(id, avatar) {
        const current = find(id);
        if (!current) throw Error('Unknown player');
        freeAvatar(avatar, id);
        const next = {...current, avatar};
        freeName(nameOf(next), id);
        write(registry.profiles.map(p => p.id === id ? next : p), registry.active);
      },
      // Why a name can't be this player's, or null when it can: the hub checks as an adult types.
      // id null: a name for a new player.
      nameProblem(id, raw) {
        try { if (id !== null && !find(id)) throw Error('Unknown player'); freeName(cleanName(raw), id); return null; } catch (error) { return error.message; }
      },
      // An adult names a player; their animal's name means no name of their own.
      rename(id, raw) {
        const current = find(id);
        if (!current) throw Error('Unknown player');
        const name = cleanName(raw);
        freeName(name, id);
        const {name: _old, ...rest} = current;
        write(registry.profiles.map(p => p.id === id ? (name === ANIMAL_NAMES[current.avatar] ? rest : {...rest, name}) : p), registry.active);
        return name;
      },
      // Saves go first: if that fails the player stays listed, so an adult can retry.
      // Removing the only player leaves a fresh Cubby, as on a new device; a fresh
      // Cubby has no player to remove.
      async remove(id) {
        if (!find(id)) throw Error('Unknown player');
        if (fresh()) throw Error('Already fresh');
        if (!platform.removeProfile) throw Error('Player removal unavailable');
        const wasPinned = readPin(session, registry) === id;
        await platform.removeProfile(id);
        if (registry.profiles.length === 1) {
          storage.removeItem(REGISTRY_KEY); registry = implicit();
          if (wasPinned) pin(FIRST);
          return;
        }
        const profiles = registry.profiles.filter(p => p.id !== id), active = registry.active === id ? profiles[0].id : registry.active;
        write(profiles, active);
        if (wasPinned) pin(active);
      }
    };
  }

  // Runs in a game page that a host marked. Pin the player before applying a
  // feed-copy prefix: friendships belong to the player, game saves to the copy.
  function enterGamePage(win) {
    const script = win.document && win.document.currentScript;
    if (!script || !script.hasAttribute || !script.hasAttribute('data-cubby-profile')) return null;
    let storage, session;
    try { storage = win.localStorage; session = win.sessionStorage; } catch (_) { return null; }
    if (!storage) return null;
    const id = current({storage, session}), copy = copyOf(win.location && win.location.pathname);
    const game = /^\/(?:games|__cubby_games__)\/([a-z0-9][a-z0-9-]{0,79})(?:~[a-f0-9]{12})?\//.exec(win.location?.pathname || '');
    if (game) {
      const key = prefix(id) + FRIENDS_KEY;
      // Loading a game never advertises a child. Only an explicit watch or
      // connection in its multiplayer screen starts network activity.
      win.CubbyFriends = Object.freeze({async open() {
        const {createFriends} = await import('./friends.js');
        const directory = createFriends(game[1], {
          read: () => JSON.parse(storage.getItem(key) || '[]'),
          write: rows => storage.setItem(key, JSON.stringify(rows))
        });
        directory.list(); // fail here, not in the game's first input handler
        return directory;
      }});
    }
    if (id === FIRST && !copy) return id;
    const scoped = scopeStorage(storage, id, copy);
    try { Object.defineProperty(win, 'localStorage', {configurable: true, enumerable: true, get: () => scoped}); } catch (_) {}
    // Games build their platform from these options, so their saves stay scoped
    // even if a browser refused to replace localStorage above. Hosts with their own
    // options (desktop) scope native saves themselves.
    if (win.HandheldPlatformOptions === undefined) win.HandheldPlatformOptions = {storage: scoped};
    return id;
  }

  return {FIRST, REGISTRY_KEY, PIN_KEY, FRIENDS_KEY, AVATARS, CUBBY, ANIMAL_NAMES, NAME_LENGTH, SHARED_KEYS, cleanName, validId, prefix, copyPrefix, copyOf, scopeStorage, readRegistry, current, createProfiles, enterGamePage};
});
