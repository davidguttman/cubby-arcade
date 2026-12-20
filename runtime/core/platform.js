/* Capability-driven bridge. Native/Steam hosts can supply implementations. */
(function (root, factory) {
  const api = factory(typeof module === 'object' && module.exports ? require('./profiles.js') : root.HandheldProfiles, typeof module === 'object' && module.exports ? require('./game-feeds.js') : root.HandheldGameFeeds);
  if (typeof module === 'object' && module.exports) module.exports = api;
  else root.HandheldPlatform = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function (Profiles, Feeds) {
  'use strict';
  // Historical SDK alias used by published Line Cutter releases. Keep this
  // explicit: prefix guessing could erase unrelated application preferences.
  const legacySaveKeys = {'line-cutter': ['linecutter_run']};
  const systemIds = new Set(['favorites', 'preferences', 'account', 'tokens']);
  // Saves are kept per installed game: its key, which for a second feed's copy of a
  // game is the id, '~' and that feed's mark (game-feeds.js owns the grammar).
  const COPY = /^[a-z0-9][a-z0-9-]{0,79}~[a-f0-9]{12}$/;
  function gameSaveId(id) {
    if (typeof id !== 'string' || !(/^[a-z0-9][a-z0-9-]{0,79}$/.test(id) || COPY.test(id)) || systemIds.has(id)) throw Error('Invalid game save scope');
    return id;
  }
  // Save management takes the player whose saves it means. Without one it means
  // the first player's storage, which is all a Cubby without players ever had.
  function playerPrefix(profile) {
    if (profile === undefined) return '';
    if (!Profiles) throw Error('Players unavailable');
    return Profiles.prefix(profile);
  }
  function createPlatform(options) {
    options = options || {};
    const doc = options.document || globalThis.document;
    let storage = options.storage;
    const DEVICE_NAME_KEY = 'cubby:name:v1';
    function cleanDeviceName(value) {
      if (typeof value !== 'string') throw Error('Invalid name');
      const name = value.replace(/\s+/g, ' ').trim();
      if (name.length > 40 || /[\x00-\x1f\x7f]/.test(name)) throw Error('Invalid name');
      return name;
    }
    function deviceName() { try { return cleanDeviceName(storage?.getItem(DEVICE_NAME_KEY) || ''); } catch { return ''; } }
    // An empty name is no name: the Cubby is "Cubby" again.
    async function setDeviceName(value) {
      const name = cleanDeviceName(value);
      if (!storage) throw Error('Name storage unavailable');
      if (name) storage.setItem(DEVICE_NAME_KEY, name); else storage.removeItem(DEVICE_NAME_KEY);
      if (native.setDeviceName) await native.setDeviceName(name);
      return name;
    }
    if (!storage) { try { storage = globalThis.localStorage; } catch (_) {} }
    const fetcher = options.fetch || globalThis.fetch;
    const native = options.bridge || {};
    const nativeSaves = typeof native.saves === 'function';
    const existingProfiles=Profiles&&storage?Profiles.readRegistry(storage).profiles.map(p=>p.id):['p_first'];
    let profile=Profiles&&storage?Profiles.readRegistry(storage).active:'p_first',profileEpoch=0;
    const currentEpoch=epoch=>{if(epoch!==profileEpoch)throw Error('Player profile changed');};
    const playerIds=()=>Profiles&&storage?Profiles.readRegistry(storage).profiles.map(p=>p.id):['p_first'];
    function setFeedProfile(id){if(!Profiles||!Profiles.validId(id))throw Error('Invalid player');if(profile!==id){profile=id;profileEpoch++;offers=[];}}
    const feeds = Feeds && ['readFeedState','writeFeedState','fetchCatalog'].every(name => typeof native[name] === 'function')
      ? Feeds.createManager({profileIds:()=>existingProfiles,read:()=>native.readFeedState(),write:value=>native.writeFeedState(value),fetchCatalog:url=>native.fetchCatalog(url)}) : null;
    // `offers` are the manager's own issued objects: a pin is only ever made from one of
    // them. The hub gets a copy whose id is what this Cubby calls the game (its install
    // key), so two feeds' copies of one game are two cards; `game` is the game's own id.
    let offers=[];
    const shown=offer=>offer&&{...offer,id:offer._key,game:offer.id};
    const installingSources=new Map(),installJobs=new Map();
    async function rawLibrary() {
      if(native.library)return native.library();
      const response=await fetcher(options.libraryURL||'/library');
      if(!response.ok)throw Error('Library unavailable');
      const entries=await response.json();if(!Array.isArray(entries))throw Error('Invalid library');return entries;
    }
    async function library(){
      const epoch=profileEpoch,player=profile,entries=await rawLibrary();
      if(!feeds)return entries;
      await migrate();
      const visible=new Set(await feeds.visible(entries.map(game=>game.id),player));
      const config=await feeds.config(player),enabled=new Set(config.feeds.filter(feed=>feed.enabled).map(feed=>feed.url));
      currentEpoch(epoch);return entries.filter(game=>visible.has(game.id)&&(!installingSources.has(game.id)||installingSources.get(game.id).starter||enabled.has(installingSources.get(game.id).feed_url)));
    }
    // Only the library that predates this platform's managed installs is legacy.
    // A native install may expose bytes before its source pin is durable.
    let legacyIds=null,migration=Promise.resolve();
    function migrate(){
      const job=migration.then(async()=>{
        if(!legacyIds)legacyIds=new Set((await rawLibrary()).map(game=>game.id));
        await feeds.migrateInstalled([...legacyIds]);
      });
      migration=job.catch(()=>{});return job;
    }
    async function retireLegacy(id){
      legacyIds?.delete(id);
      // Drain migrations that already captured this ID before allowing native
      // bytes to change. Later migrations see the pruned legacy set.
      await migration;
      legacyIds?.delete(id);
    }
    async function catalog(requestOptions={}) {
      if(feeds){const epoch=profileEpoch,player=profile,entries=await feeds.catalog(requestOptions,player);await migrate();currentEpoch(epoch);offers=entries;return entries.map(shown);}
      if(native.catalog)return native.catalog(requestOptions);
      const response=await fetcher(options.catalogURL||'/catalog',{...requestOptions,cache:'no-store'});
      if(!response.ok)throw Error('Catalog unavailable');
      const entries=await response.json();if(!Array.isArray(entries))throw Error('Invalid catalog');return entries;
    }
    // {starter:true} is a host's configured starter game: its offer comes from
    // the feeds themselves, so it never depends on what the player browses.
    async function install(id,{starter=false,...requestOptions}={}) {
      if(!feeds)return native.install(id,requestOptions);
      requestOptions.signal?.throwIfAborted();
      const epoch=profileEpoch,player=profile;
      let offer;
      if(starter){offer=await feeds.starterOffer(id,player);await migrate();currentEpoch(epoch);}
      else{
        if(!offers.length)await catalog(requestOptions);
        await migrate();
        currentEpoch(epoch);
        const allowed=await feeds.config(player);
        offer=offers.find(entry=>entry._key===id);if(!offer||!allowed.feeds.some(feed=>feed.enabled&&feed.url===offer._source.feed_url))throw Error('Game not offered');
      }
      currentEpoch(epoch);
      const pin=await feeds.source(id),selected=Feeds.sourceOf(offer);
      if(pin&&!Feeds.sameGame(pin,offer))throw Error('Game already belongs to another source');
      if(!pin&&(await rawLibrary()).some(game=>game.id===id))throw Error('Installed game source unavailable');
      await retireLegacy(id);currentEpoch(epoch);
      if(installJobs.has(id))return installJobs.get(id);
      installingSources.set(id,starter?{...selected,starter:true}:selected);
      const job=(async()=>{
        let pinned=false;
        try{
          // Persist the exact issued offer before a host can expose game bytes.
          // Even partial activation or a restart must retain their provenance.
          await feeds.pin(id,offer);pinned=true;currentEpoch(epoch);
          return await native.install(id,{...requestOptions,offer});
        }catch(error){
          if(!pin&&pinned)try{
            if(!(await rawLibrary()).some(game=>game.id===id))await feeds.forget(id);
          }catch{/* Unknown activation/storage state: keep the durable source. */}
          throw error;
        }finally{installingSources.delete(id);installJobs.delete(id);}
      })();
      installJobs.set(id,job);return job;
    }
    async function update(id,requestOptions={}) {
      if(!feeds)return native.update?native.update(id,requestOptions):native.install(id,requestOptions);
      requestOptions.signal?.throwIfAborted();const epoch=profileEpoch,player=profile;await migrate();
      const offer=await feeds.updateOffer(id,player);currentEpoch(epoch);if(!offer)return;
      if(!(await rawLibrary()).some(game=>game.id===id))return;currentEpoch(epoch);
      const result=await (native.update?native.update(id,{...requestOptions,offer}):native.install(id,{...requestOptions,offer}));
      if(!result?.skipped&&(await rawLibrary()).some(game=>game.id===id))await feeds.pin(id,offer);return result;
    }
    function saves(gameId, legacyKeys) {
      if (!/^[a-z0-9][a-z0-9-]*$/.test(gameId)) throw Error('Invalid game id');
      const key = name => {
        if (!/^[a-zA-Z0-9_-]+$/.test(name)) throw Error('Invalid save key');
        return legacyKeys && Object.prototype.hasOwnProperty.call(legacyKeys, name) ? legacyKeys[name] : 'handheld:' + gameId + ':' + name;
      };
      function requireStorage() { if (!storage) throw Error('Save storage unavailable'); return storage; }
      if (nativeSaves) {
        const backend = native.saves(gameId);
        return {
          get(name) {
            key(name);
            const value = backend.get(name);
            if (value !== null) return value;
            // Explicit legacy aliases migrate on read; never copy another game's namespace.
            if (legacyKeys && Object.prototype.hasOwnProperty.call(legacyKeys, name) && storage) {
              const previous = storage.getItem(key(name));
              if (previous !== null) { const parsed = JSON.parse(previous); backend.set(name, parsed); return parsed; }
            }
            return null;
          },
          set(name, value) { key(name); if (JSON.stringify(value) === undefined) throw Error('Save must be JSON'); backend.set(name, value); },
          remove(name) { key(name); backend.remove(name); if (legacyKeys && Object.prototype.hasOwnProperty.call(legacyKeys, name) && storage) storage.removeItem(key(name)); }
        };
      }
      return {
        get(name) { const value = requireStorage().getItem(key(name)); return value === null ? null : JSON.parse(value); },
        set(name, value) { const encoded = JSON.stringify(value); if (encoded === undefined) throw Error('Save must be JSON'); requireStorage().setItem(key(name), encoded); },
        remove(name) { requireStorage().removeItem(key(name)); }
      };
    }
    function localSaveKeys(id, player) {
      gameSaveId(id);
      if (!storage) { if (!nativeSaves) throw Error('Save storage unavailable'); return []; }
      // Everything in a copy's own storage is that copy's: its page saw nothing else.
      const prefix = COPY.test(id) ? player + 'cubby:copy:' + id + ':' : player + 'handheld:' + id + ':', aliases = COPY.test(id) ? [] : (legacySaveKeys[id] || []).map(key => player + key), keys = [];
      // Snapshot before removal: Storage indexes shift after each deleted item.
      for (let i = 0; i < storage.length; i++) {
        const name = storage.key(i);
        if (name && (name.startsWith(prefix) || aliases.includes(name))) keys.push(name);
      }
      return keys;
    }
    function storedGames(player) {
      const ids = new Set();
      for (let i = 0; i < storage.length; i++) {
        const name = storage.key(i) || '', match = name.startsWith(player) && /^handheld:([a-z0-9][a-z0-9-]{0,79}):[a-zA-Z0-9_-]+$/.exec(name.slice(player.length));
        if (match && !systemIds.has(match[1])) ids.add(match[1]);
        const copy = name.startsWith(player) && /^cubby:copy:([a-z0-9][a-z0-9-]{0,79}~[a-f0-9]{12}):/.exec(name.slice(player.length));
        if (copy) ids.add(copy[1]);
      }
      for (const [id, aliases] of Object.entries(legacySaveKeys)) if (aliases.some(key => storage.getItem(player + key) !== null)) ids.add(id);
      return ids;
    }
    return {
      async savedGames(profile) {
        const player = playerPrefix(profile);
        const ids = new Set(native.savedGames ? await native.savedGames(profile) : []);
        if (storage) for (const id of storedGames(player)) ids.add(id);
        else if (!native.savedGames) throw Error('Save storage unavailable');
        return [...ids].filter(id => {try {gameSaveId(id);return true;} catch {return false;}}).sort();
      },
      async resetGameSaves(id, profile) {
        const keys = localSaveKeys(id, playerPrefix(profile));
        if (nativeSaves && !native.resetGameSaves) throw Error('Save reset unavailable');
        if (native.resetGameSaves) await native.resetGameSaves(id, profile);
        for (const key of keys) storage.removeItem(key);
      },
      // Everything one player saved, in every game. The first player's storage is
      // the shared unprefixed namespace, so only its game saves go, never settings.
      async removeProfile(profile) {
        if (!Profiles) throw Error('Players unavailable');
        const player = Profiles.prefix(profile);
        if (nativeSaves && !native.removeProfile) throw Error('Player removal unavailable');
        if (native.removeProfile) await native.removeProfile(profile);
        if(feeds)await feeds.removeProfile(profile);
        if (!storage) return;
        const keys = [];
        if (player) for (let i = 0; i < storage.length; i++) { const name = storage.key(i); if (name && name.startsWith(player)) keys.push(name); }
        else for (const id of storedGames('')) keys.push(...localSaveKeys(id, ''));
        for (const key of keys) storage.removeItem(key);
      },
      kind: options.kind || 'web',
      settings: options.settings || [],
      // Native saves need a host that knows which player is playing.
      capabilities: Object.freeze({saves:!!storage || nativeSaves, profiles:!!Profiles && !!storage && (!nativeSaves || typeof native.useProfile === 'function' && typeof native.removeProfile === 'function'), fullscreen:!!(doc && doc.documentElement && doc.documentElement.requestFullscreen),
        tokens:typeof native.account==='function'&&typeof native.launch==='function', quit:typeof native.quit === 'function', power:typeof native.power === 'function', install:typeof native.install === 'function', uninstall:typeof native.uninstall === 'function', volume:typeof native.setVolume === 'function', sleep:typeof native.sleep === 'function'}),
      saves,
      library,
      // Physical inventory, before per-player feed visibility. Used by the paired companion.
      installedGames: rawLibrary,
      catalog,
      // What a grown-up calls this Cubby, so two in one house can be told apart. A paired
      // phone sets it. The page's storage holds it on every host; a host may keep a copy
      // outside the page (native.setDeviceName) for its own screens and tools.
      deviceName,
      setDeviceName,
      feedConfig: feeds ? ()=>feeds.config(profile) : undefined,
      feedStatus: feeds ? ()=>feeds.status(profile) : undefined,
      // The feed a copy came from, as this player named it; null for a plain install. Two copies
      // of one game share a title, so the saves page tells them apart by this.
      copyFeed: feeds ? async(id,player=profile)=>{
        if(!String(id).includes('~'))return null;
        const pin=await feeds.source(id);if(!pin)return null;
        const named=(await feeds.config(player||undefined)).feeds.find(feed=>feed.url===pin.feed_url);
        let host=pin.feed_url;try{host=new URL(pin.feed_url).host;}catch{}
        return {url:pin.feed_url,name:named?named.name:host};
      } : undefined,
      setFeedConfig: feeds ? async config=>{const player=profile;const result=await feeds.setConfig(config,player);if(player===profile)offers=[];return result;} : undefined,
      updateOffer: feeds ? async id=>shown(await feeds.updateOffer(id,profile)) : undefined,
      // For a paired grown-up's phone: every player's feeds and how each last loaded.
      // Players are read fresh, so one added or removed since the hub opened is right.
      feedSettings: feeds ? async()=>{
        const players={};
        for(const id of playerIds()){
          const config=await feeds.config(id),status=await feeds.status(id);
          players[id]=config.feeds.map(feed=>({...feed,state:status[feed.url]?.state||'unchecked',count:status[feed.url]?.count||0}));
        }
        return {max:Feeds.MAX_FEEDS,players};
      } : undefined,
      // The phone's change to one player's feeds. The same rules as the feeds page; the
      // new feeds are then fetched, so the phone hears whether each one loads.
      setPlayerFeeds: feeds ? async(player,config)=>{
        if(!playerIds().includes(player))throw Error('Invalid player');
        await feeds.setConfig(config,player);
        const current=player===profile;if(current)offers=[];
        return {current,checked:current?null:feeds.catalog({},player).then(()=>{},()=>{})};
      } : undefined,
      async fullscreen() {
        if (!doc || !doc.documentElement || !doc.documentElement.requestFullscreen) return false;
        await doc.documentElement.requestFullscreen(); return true;
      },
      account:native.account&&native.account.bind(native),
      launch:native.launch&&native.launch.bind(native),
      refillTokens:native.refillTokens&&native.refillTokens.bind(native),
      onAccountState:native.onAccountState&&native.onAccountState.bind(native),
      quit: typeof native.quit === 'function' ? native.quit.bind(native) : undefined,
      power: typeof native.power === 'function' ? native.power.bind(native) : undefined,
      install: native.install && install,
      // Installing fetches the current release, so it is also how a game updates. A host
      // overrides this only to add safeguards; it can't opt out by forgetting it.
      update: native.install && update,
      uninstall: typeof native.uninstall === 'function' ? async id=>{const result=await native.uninstall(id);if(feeds){await retireLegacy(id);await feeds.forget(id);}return result;} : undefined,
      installStatus: native.installStatus && native.installStatus.bind(native),
      onInstallState: native.onInstallState && native.onInstallState.bind(native),
      updateAttention: native.updateAttention && native.updateAttention.bind(native),
      updateNow: native.updateNow && native.updateNow.bind(native),
      factoryReset: native.factoryReset && native.factoryReset.bind(native),
      version: native.version && native.version.bind(native),
      setFeedProfile,
      async useProfile(id){
        if(!Profiles||!Profiles.validId(id))throw Error('Invalid player');
        if(native.useProfile)await native.useProfile(id);
        setFeedProfile(id);
      },
      setVolume: native.setVolume && native.setVolume.bind(native),
      sleep: native.sleep && native.sleep.bind(native)
    };
  }
  return {createPlatform};
});
