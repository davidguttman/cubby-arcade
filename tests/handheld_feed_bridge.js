// Called by Python's real HTTP integration test. No server or fake host here.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {createPlatform}=require('../runtime/core/platform.js'),{sweepGameUpdates}=require('../runtime/core/hub.js');
const Feeds=require('../runtime/core/game-feeds.js'),{DEFAULT_URL}=Feeds;
const [origin,token,mode]=process.argv.slice(2),custom='https://other.test/catalog',K=Feeds.keyFor(null,custom,'demo');
const win={CubbyDeviceToken:token,addEventListener(){},fetch:(url,options={})=>fetch(origin+url,{...options,headers:{...options.headers,Origin:origin,Referer:origin+'/'}})};
vm.runInNewContext(fs.readFileSync('rocknix/bridge.js','utf8'),{window:win,setTimeout,setInterval,clearInterval,JSON,Error,Set,Promise});
const config=feeds=>({schema:1,feeds:feeds.map(([url,enabled=true])=>({url,name:url,enabled}))});
(async()=>{
 const p=createPlatform(win.HandheldPlatformOptions);
 // Two feeds offer the same game id. The home store's keeps the plain name; the other
 // feed's is a copy under its own key, installed, served and updated beside it.
 if(mode==='install'){await p.setFeedConfig(config([[custom],[DEFAULT_URL]]));assert.deepEqual((await p.catalog()).map(offer=>[offer.id,offer.game,offer.title]),[[K,'demo','Other'],['demo','demo','First']]);await p.install(K);}
 if(mode==='both'){await p.catalog();await p.install('demo');}
 if(mode==='reorder'){await p.setFeedConfig(config([[DEFAULT_URL],[custom]]));assert.deepEqual((await p.catalog()).map(offer=>offer.id),['demo',K]);await sweepGameUpdates(p);}
 if(mode==='disable'){await p.setFeedConfig(config([[DEFAULT_URL],[custom,false]]));await sweepGameUpdates(p);}
 if(mode==='remove'){await p.setFeedConfig(config([[DEFAULT_URL]]));await sweepGameUpdates(p);}
 if(mode==='offline'){await p.setFeedConfig(config([[custom],[DEFAULT_URL]]));assert.equal((await p.catalog())[0].title,'Other');}
 if(mode==='uninstall-copy'){await p.catalog();await p.uninstall(K);}
 if(mode==='replace'){await p.uninstall('demo');await p.setFeedConfig(config([[DEFAULT_URL]]));await p.catalog();await p.install('demo');}
 console.log(JSON.stringify(await p.library()));
})().catch(error=>{console.error(error);process.exitCode=1;});
