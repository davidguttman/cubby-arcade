/* Store feed policy shared by every host. Hosts supply JSON storage and bounded
 * catalog downloads; this module never touches game files, saves or the network.
 * Shared refresh IO has no caller-owned signal: fetchCatalog must enforce its
 * own deadline. A catalog caller's signal only cancels that caller's wait.
 * Hosts retain the exact catalog()/updateOffer() object across install and pass
 * it to pin() before install IO exposes bytes; IPC-returned copies are not pins.
 */
(function(root,factory){
  const api=factory();
  if(typeof module==='object'&&module.exports)module.exports=api;
  else root.HandheldGameFeeds=api;
})(typeof globalThis!=='undefined'?globalThis:this,function(){
  'use strict';
  const DEFAULT_URL='https://play.cubbyarcade.com/catalog',BETA_URL='https://play.cubbyarcade.com/beta/catalog',MAX_FEEDS=16;
  // Persisted feed URLs are source identities, not aliases to rewrite.
  const LEGACY_URL='https://cubby.david.app/catalog',LEGACY_BETA_URL='https://cubby.david.app/beta/catalog';
  const FIRST='p_first',profileId=value=>{if(typeof value!=='string'||!/^p_[a-z0-9]{1,24}$/.test(value))throw Error('Invalid player');return value;};
  const ID=/^[a-z0-9][a-z0-9-]{0,79}$/;
  const copy=value=>JSON.parse(JSON.stringify(value));
  const gameId=value=>typeof value==='string'&&ID.test(value);
  // What a Cubby calls one installed game. A game is its feed and its id, so the same
  // id from two feeds is two games, side by side: files, saves and updates apart.
  // The key is the plain id for the feed that owns that name on this Cubby, and the id
  // with a mark of the feed's address for any other. No feed can publish an id with
  // a '~', so no feed can name another's key. Hosts store and serve under the key and
  // never work one out; a game still sees only its own id (gameOf).
  const KEY=/^[a-z0-9][a-z0-9-]{0,79}(?:~[a-f0-9]{12})?$/,COPY=/^[a-z0-9][a-z0-9-]{0,79}~[a-f0-9]{12}$/;
  const installKey=value=>typeof value==='string'&&KEY.test(value);
  const copyKey=value=>typeof value==='string'&&COPY.test(value);
  const gameOf=key=>{if(!installKey(key))throw Error('Invalid game id');return key.split('~')[0];};
  // Two short hashes of the address. Nothing is trusted to this mark: an install is
  // still pinned to its feed's whole address, and a clash only refuses the second.
  function feedMark(url){
    let a=0x811c9dc5,b=0x9747b28c;
    for(const byte of new TextEncoder().encode(feedURL(url))){a=Math.imul(a^byte,0x01000193)>>>0;b=Math.imul(b^byte,0x5bd1e995)>>>0;b=(b^(b>>>15))>>>0;}
    return (a.toString(16).padStart(8,'0')+b.toString(16).padStart(8,'0')).slice(0,12);
  }
  function object(value){return value!==null&&typeof value==='object'&&!Array.isArray(value);}
  function feedURL(value){
    if(typeof value!=='string'||value.length>2048||!/^https:\/\/[^/]/i.test(value)||/[\\\x00-\x20\x7f#]/.test(value)||/%(?![0-9a-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|20|7f|5c)/i.test(value))throw Error('A feed needs an absolute HTTPS URL');
    const url=new URL(value);
    if(url.protocol!=='https:'||!url.hostname||url.username||url.password||url.hash)throw Error('A feed needs an absolute HTTPS URL');
    return url.href;
  }
  function defaultConfig(){return {schema:1,feeds:[{url:DEFAULT_URL,name:'Cubby Arcade',enabled:true},{url:BETA_URL,name:'Cubby Beta',enabled:false}]};}
  function validateConfig(value){
    if(!object(value)||value.schema!==1||!Array.isArray(value.feeds)||value.feeds.length>MAX_FEEDS)throw Error('Invalid feed configuration');
    const seen=new Set();
    return {schema:1,feeds:value.feeds.map(feed=>{
      if(!object(feed)||typeof feed.name!=='string'||!feed.name.trim()||feed.name.length>120||/[\x00-\x1f\x7f]/.test(feed.name)||typeof feed.enabled!=='boolean')throw Error('Invalid feed settings');
      const url=feedURL(feed.url);if(seen.has(url))throw Error('Feed already added');seen.add(url);
      return {url,name:feed.name.trim(),enabled:feed.enabled};
    })};
  }
  function validateEntries(entries){
    if(!Array.isArray(entries)||entries.length>1000)throw Error('Invalid Store catalog');
    const seen=new Set();
    for(const entry of entries){
      if(!object(entry)||!gameId(entry.id)||seen.has(entry.id)||typeof entry.title!=='string'||!entry.title||entry.title.length>120)throw Error('Invalid Store entry');
      seen.add(entry.id);
      for(const field of ['manifest_url','artwork',...(entry.attract!==undefined?['attract']:[])])feedURL(entry[field]);
      if(entry.media!==undefined){
        const limits={thumbnail:64*1024,artwork:512*1024,attract:8*1024*1024};
        if(!object(entry.media))throw Error('Invalid media variants');
        for(const [name,item] of Object.entries(entry.media)){
          if(!Object.hasOwn(limits,name)||!object(item)||Object.keys(item).sort().join(',')!=='sha256,size,source_sha256,url'||!Number.isSafeInteger(item.size)||item.size<=0||item.size>limits[name])throw Error('Invalid media descriptor');
          feedURL(item.url);
          for(const key of ['sha256','source_sha256'])if(typeof item[key]!=='string'||!/^[a-f0-9]{64}$/.test(item[key]))throw Error('Invalid media checksum');
        }
      }
      if(entry.screenshots!==undefined){if(!Array.isArray(entry.screenshots)||entry.screenshots.length>12)throw Error('Invalid Store screenshots');for(const url of entry.screenshots)feedURL(url);}
      // A feed that moves a game's manifest lists where it was, so installs it
      // already owns keep updating from the new address.
      if(entry.moved_from!==undefined){if(!Array.isArray(entry.moved_from)||entry.moved_from.length>8)throw Error('Invalid moved manifests');for(const url of entry.moved_from)feedURL(url);}
    }
    return copy(entries);
  }
  // A starter source was seeded by its host, not chosen while browsing: it stays
  // visible and updating from its own feed even while that feed is not enabled.
  function source(value){
    if(!object(value))throw Error('Invalid game source');
    return {feed_url:feedURL(value.feed_url),manifest_url:feedURL(value.manifest_url),...(value.starter===true?{starter:true}:{})};
  }
  // Whether a feed entry continues an install pinned to that feed: same manifest,
  // or the feed says the manifest moved from the pinned address.
  function continues(entry,pin){
    const url=feedURL(pin.manifest_url);
    return feedURL(entry.manifest_url)===url||(Array.isArray(entry.moved_from)&&entry.moved_from.some(old=>feedURL(old)===url));
  }
  function sameGame(pin,offer){
    const selected=sourceOf(offer);
    return source(pin).feed_url===selected.feed_url&&continues(offer,pin);
  }
  function sourced(entry,url,key=entry.id){return {...copy(entry),_source:{feed_url:url,manifest_url:feedURL(entry.manifest_url)},_key:key};}
  // Cubby Arcade at its two addresses is one store: its games own their plain names
  // unless this Cubby already gave that name to another feed's install.
  const HOME=new Set([DEFAULT_URL,LEGACY_URL]);
  // Only plain home games share visibility. A marked copy still needs its exact
  // feed, and an update always comes from the address on the pin.
  function visibleSource(key,pin,config){
    if(!pin||pin.starter)return true;
    const home=gameId(key)&&HOME.has(pin.feed_url);
    return config.feeds.some(feed=>feed.enabled&&(feed.url===pin.feed_url||(home&&HOME.has(feed.url))));
  }
  // owner: the feed address holding the plain name here, or null for the home store.
  function keyFor(owner,feed,id){
    if(!gameId(id))throw Error('Invalid game id');
    return (owner===null?HOME.has(feed):owner===feed||(HOME.has(owner)&&HOME.has(feed)))?id:id+'~'+feedMark(feed);
  }
  function sourceOf(offer){
    const result=source(offer?._source);
    if(result.manifest_url!==feedURL(offer.manifest_url))throw Error('Game source does not match offer');
    return result;
  }
  // keyOf(feed address, game id): what this Cubby calls that game. Two feeds that end
  // up with the same key (the home store's two addresses) show one, the first.
  function mergeCatalog(config,cache,keyOf=(url,id)=>id){
    const seen=new Set(),result=[];
    for(const feed of validateConfig(config).feeds){
      if(!feed.enabled)continue;
      for(const entry of cache[feed.url]||[]){const key=keyOf(feed.url,entry.id);if(seen.has(key))continue;seen.add(key);result.push(sourced(entry,feed.url,key));}
    }
    return result;
  }
  function updateOffer(key,pin,config,cache){
    if(!installKey(key)||!pin)return null;
    const id=gameOf(key),selected=source(pin);
    if(!selected.starter&&!visibleSource(key,selected,validateConfig(config)))return null;
    const entry=(cache[selected.feed_url]||[]).find(entry=>entry.id===id&&continues(entry,selected));
    return entry?sourced(entry,selected.feed_url,key):null;
  }
  // Old installs only ever came from the built-in catalog. Do not let a newly
  // added custom feed claim one just because it has the same short game ID.
  function legacySource(id,cache){
    for(const url of [LEGACY_URL,DEFAULT_URL]){
      const entry=(cache[url]||[]).find(entry=>entry.id===id);
      if(entry)return {feed_url:url,manifest_url:feedURL(entry.manifest_url)};
    }
    return null;
  }
  function waitFor(pending,signal){
    if(!signal)return pending;
    signal.throwIfAborted();
    return new Promise((resolve,reject)=>{
      const clear=()=>signal.removeEventListener('abort',aborted);
      const aborted=()=>{clear();reject(signal.reason);};
      signal.addEventListener('abort',aborted,{once:true});
      pending.then(value=>{clear();resolve(value);},error=>{clear();reject(error);});
    });
  }
  function createManager(options){
    if(typeof options?.read!=='function'||typeof options.write!=='function'||typeof options.fetchCatalog!=='function')throw Error('Feed storage and fetch IO required');
    let state,loading,queue=Promise.resolve(),needsPersist=false;
    const refreshing=new Map();
    const selected=(value,profile)=>value.profiles[profileId(profile)]||defaultConfig();
    // Weak keys keep provenance alive exactly as long as a host retains an
    // issued offer, without retaining an ever-growing history of old catalogs.
    const issued=new WeakMap(),outcomes=new Map();
    function issue(offer,{starter=false}={}){if(offer)issued.set(offer,{id:offer.id,key:offer._key,...sourceOf(offer),moved:(offer.moved_from||[]).map(feedURL),starter});return offer;}
    // Plain names live in `sources`, exactly as every earlier Cubby wrote them, so a
    // Cubby that rolls back still reads its feeds. Marked copies live in `copies`,
    // which an earlier Cubby neither reads nor trips over.
    const pins=(value,key)=>copyKey(key)?value.copies:value.sources;
    const pinOf=(value,key)=>Object.hasOwn(pins(value,key),key)?pins(value,key)[key]:null;
    const owner=(value,id)=>Object.hasOwn(value.sources,id)?value.sources[id].feed_url:Object.hasOwn(value.claims,id)?value.claims[id]:null;
    const keyOf=(value,feed,id)=>keyFor(owner(value,id),feed,id);
    const validate=entries=>validateEntries(options.validateCatalog?options.validateCatalog(entries):entries);
    async function load(){
      if(!loading)loading=(async()=>{
        const saved=await options.read();
        if(saved===undefined||saved===null){state={schema:1,config:defaultConfig(),profiles:{},cache:{},sources:{},copies:{},claims:{}};return;}
        if(!object(saved)||saved.schema!==1||!object(saved.cache)||!object(saved.sources))throw Error('Invalid saved feeds');
        const cache={},sources={};
        for(const [url,entries] of Object.entries(saved.cache)){
          // A bad cached response is not configuration and can be fetched again.
          try{cache[feedURL(url)]=validate(entries);}catch{}
        }
        for(const [id,pin] of Object.entries(saved.sources)){
          if(!gameId(id))throw Error('Invalid saved game source');
          sources[id]=source(pin);
        }
        const config=validateConfig(saved.config),profiles={};
        if(saved.profiles!==undefined){
          if(!object(saved.profiles))throw Error('Invalid player feeds');
          for(const [id,config] of Object.entries(saved.profiles))profiles[profileId(id)]=validateConfig(config);
        }
        // Earlier hosts could persist an empty profile map alongside their
        // device-wide choices. It is not a completed profile migration: using
        // defaults here hides installs still pinned to the old configured feed.
        const migrateProfiles=!Object.keys(profiles).length;
        if(migrateProfiles){
          // Snapshot everyone who existed before profile-scoped feeds. Later
          // players start with defaults, never another player's beta choices.
          const migrated=copy(config);
          const beta=migrated.feeds.some(feed=>feed.url===LEGACY_URL)?LEGACY_BETA_URL:BETA_URL;
          if(migrated.feeds.length&&migrated.feeds.length<MAX_FEEDS&&!migrated.feeds.some(feed=>feed.url===BETA_URL||feed.url===LEGACY_BETA_URL))migrated.feeds.push({url:beta,name:'Cubby Beta',enabled:false});
          for(const id of options.profileIds?.()||[FIRST])profiles[profileId(id)]=copy(migrated);
        }
        // Written only by this Cubby. A bad entry is one game without its feed, never
        // a reason to lose every feed.
        const copies={},claims={};
        if(object(saved.copies))for(const [key,pin] of Object.entries(saved.copies))try{if(copyKey(key))copies[key]=source(pin);}catch{}
        if(object(saved.claims))for(const [id,url] of Object.entries(saved.claims))try{if(gameId(id))claims[id]=feedURL(url);}catch{}
        // A plain name another feed's install already holds stays that feed's, through
        // an uninstall too, so putting the game back finds its saves.
        let claimed=false;
        for(const [id,pin] of Object.entries(sources))if(!HOME.has(pin.feed_url)&&claims[id]!==pin.feed_url){claims[id]=pin.feed_url;claimed=true;}
        state={schema:1,config,profiles,cache,sources,copies,claims};
        needsPersist=migrateProfiles||claimed;
      })();
      await loading;
    }
    function change(fn){
      const job=queue.then(async()=>{
        await load();const next=copy(state),result=fn(next);
        // Publish in memory only after durable write succeeds.
        await options.write(copy(next));state=next;needsPersist=false;return result;
      });
      queue=job.catch(()=>{});return job;
    }
    const manager={
      async config(profile=FIRST){await load();await queue;if(needsPersist)await change(()=>{});return copy(selected(state,profile));},
      async setConfig(config,profile=FIRST){profileId(profile);const checked=validateConfig(config);await change(next=>{next.profiles[profile]=checked;if(profile===FIRST)next.config=checked;});return copy(checked);},
      async status(profile=FIRST){
        await load();await queue;
        return Object.fromEntries(selected(state,profile).feeds.map(feed=>{
          const count=(state.cache[feed.url]||[]).length,outcome=outcomes.get(feed.url);
          const status={state:!feed.enabled?'disabled':outcome?.ok?'loaded':Object.hasOwn(state.cache,feed.url)?'cached':outcome?'unavailable':'unchecked',count};
          if(feed.enabled&&outcome?.error)status.error=outcome.error;
          return [feed.url,status];
        }));
      },
      async catalog({signal}={},profile=FIRST){
        profileId(profile);
        signal?.throwIfAborted();
        if(!refreshing.has(profile)){
          const pending=(async()=>{
            await load();await queue;
            // Refresh starters and shared home games at their pinned addresses.
            // Only enabled feeds contribute to browsing below.
            const config=selected(state,profile),urls=new Set(config.feeds.filter(feed=>feed.enabled).map(feed=>feed.url));
            for(const [key,pin] of Object.entries(state.sources))if(visibleSource(key,pin,config))urls.add(pin.feed_url);
            const results=await Promise.all([...urls].map(async url=>{
              try{return {url,entries:validate(await options.fetchCatalog(url,{}))};}
              catch(error){return {url,error:typeof error?.message==='string'?error.message.slice(0,200):'Catalog request failed'};}
            }));
            const valid=results.filter(result=>result.entries!==undefined);
            if(valid.length)await change(next=>{for(const result of valid)next.cache[result.url]=result.entries;});
            for(const result of results)outcomes.set(result.url,result.entries!==undefined?{ok:true}:{error:result.error});
          })();
          refreshing.set(profile,pending);
          // Only shared work completion releases the refresh, never a caller's
          // cancellation. Handle failures even if every waiting caller left.
          const clear=()=>{if(refreshing.get(profile)===pending)refreshing.delete(profile);};
          pending.then(clear,clear);
        }
        await waitFor(refreshing.get(profile),signal);await waitFor(queue,signal);signal?.throwIfAborted();
        return mergeCatalog(selected(state,profile),state.cache,(feed,id)=>keyOf(state,feed,id)).map(offer=>issue(offer));
      },
      async pin(key,offer){
        if(!installKey(key)||offer?.id!==gameOf(key))throw Error('Invalid game source identity');
        const pin=sourceOf(offer),id=offer.id;
        const offered=issued.get(offer);
        if(!offered||offered.id!==id||offered.key!==key||offered.feed_url!==pin.feed_url||offered.manifest_url!==pin.manifest_url)throw Error('Game source was not offered');
        await change(next=>{
          const previous=pinOf(next,key);
          if(previous&&(previous.feed_url!==pin.feed_url||(previous.manifest_url!==pin.manifest_url&&!offered.moved.includes(previous.manifest_url))))throw Error('Game already belongs to another source');
          // The name was worked out when the offer was made. If who holds the plain
          // name changed since, these bytes must not land under another feed's name.
          if(!previous&&!offered.starter&&keyOf(next,pin.feed_url,id)!==key)throw Error('Game source was not offered');
          // Catalog changes/removal during install cannot erase the provenance
          // reserved for its bytes. The issued record was checked above.
          pins(next,key)[key]=offered.starter||previous?.starter?{...pin,starter:true}:pin;
          if(!copyKey(key)&&!HOME.has(pin.feed_url))next.claims[id]=pin.feed_url;
        });
      },
      async forget(key){if(!installKey(key))throw Error('Invalid game id');await change(next=>{delete pins(next,key)[key];});},
      async migrateInstalled(ids){
        if(!Array.isArray(ids)||ids.some(id=>!installKey(id)))throw Error('Invalid installed game ids');
        // Only plain names predate feeds; a marked copy was always installed from one.
        ids=ids.filter(gameId);
        await load();await queue;
        const missing=ids.filter(id=>!Object.hasOwn(state.sources,id)&&legacySource(id,state.cache));
        if(missing.length)await change(next=>{for(const id of missing)if(!Object.hasOwn(next.sources,id)){
          // A queued refresh may have removed the legacy offer since inspection.
          const pin=legacySource(id,next.cache);if(pin)next.sources[id]=pin;
        }});
      },
      async updateOffer(key,profile=FIRST){await load();await queue;return issue(updateOffer(key,installKey(key)?pinOf(state,key):null,selected(state,profile),state.cache));},
      async visible(keys,profile=FIRST){
        await load();await queue;const config=selected(state,profile);
        return keys.filter(key=>visibleSource(key,installKey(key)?pinOf(state,key):null,config));
      },
      // A host's starter game needs no adult to enable a feed. Its offer comes
      // from the player's feeds, enabled ones first, then Cubby's own feeds,
      // fetched fresh so the installer sees the same offer it would browse.
      async starterOffer(id,profile=FIRST){
        if(!gameId(id))throw Error('Invalid game id');
        await load();await queue;
        const feeds=selected(state,profile).feeds,urls=[...new Set([...feeds.filter(feed=>feed.enabled).map(feed=>feed.url),...feeds.map(feed=>feed.url),DEFAULT_URL,BETA_URL])];
        for(const url of urls){
          let entries;
          try{entries=validate(await options.fetchCatalog(url,{}));await change(next=>{next.cache[url]=entries;});}
          catch{entries=state.cache[url]||[];}
          const entry=entries.find(entry=>entry.id===id);
          if(entry)return issue(sourced(entry,url),{starter:true});
        }
        throw Error('Starter game not offered');
      },
      async removeProfile(profile){profileId(profile);await change(next=>{delete next.profiles[profile];if(profile===FIRST)next.config=defaultConfig();});},
      async source(key){await load();await queue;const pin=installKey(key)?pinOf(state,key):null;return pin?copy(pin):null;}
    };
    return manager;
  }
  return {DEFAULT_URL,BETA_URL,MAX_FEEDS,feedURL,defaultConfig,validateConfig,validateEntries,sourceOf,sameGame,visibleSource,mergeCatalog,updateOffer,legacySource,createManager,installKey,copyKey,gameOf,keyFor,feedMark};
});
