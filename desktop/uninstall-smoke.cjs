/* Offline, isolated, self-terminating smoke using a checked-in historical ZIP. */
const fs=require('node:fs/promises'),path=require('node:path'),crypto=require('node:crypto'),assert=require('node:assert/strict');
async function run(win,installer,library,registry,store,options={}){
 const id='sample-game',origin='https://uninstall-smoke.invalid';
 win.webContents.debugger.attach('1.3');await win.webContents.debugger.sendCommand('Emulation.setFocusEmulationEnabled',{enabled:true});
 const bytes=await fs.readFile(options.package);
 const manifest={schema_version:1,id,version:'1.0.0',runtime:'web',entrypoint:'play.html',package:{url:origin+'/game.zip',size:bytes.length,sha256:crypto.createHash('sha256').update(bytes).digest('hex')}};
 await require('./install-smoke.cjs').setCatalog(options.feeds,installer,[{id,title:'Sample Game',manifest_url:origin+'/manifest.json',artwork:origin+'/cover.png'}]);
 installer.fetch=async url=>new Response(String(url)===origin+'/manifest.json'?JSON.stringify(manifest):bytes);
 const evaluate=script=>win.webContents.executeJavaScript(script);
 async function wait(check,label){const until=Date.now()+12000;while(Date.now()<until){if(await check())return;await new Promise(r=>setTimeout(r,30));}throw Error('Uninstall smoke timed out: '+label);}
 async function capture(name){if(!options.output)return;await fs.mkdir(options.output,{recursive:true});await new Promise(r=>setTimeout(r,300));await fs.writeFile(path.join(options.output,name+'.png'),(await win.webContents.capturePage()).toPNG());}
 async function home(){await win.loadURL('hub://app/');if(installer.checking)await installer.checking;await wait(()=>evaluate('!!document.querySelector(".game-card")'),'installed library');
  // Library games only play; Uninstall lives on the owned game in the Store.
  await evaluate('document.querySelector("[aria-label=store]").click()');await wait(()=>evaluate('!!document.querySelector(".game-card.is-owned")'),'owned store game');await evaluate('document.querySelector(".game-card.is-owned").click()');await wait(()=>evaluate('!!document.querySelector(".uninstall-game")'),'store uninstall');assert(!await evaluate('!!document.querySelector(".download-game")'));}
 async function open(){await evaluate('document.querySelector(".uninstall-game").click()');assert(await evaluate('document.querySelector(".uninstall-confirm").open'));assert(await evaluate('document.activeElement.classList.contains("cancel-uninstall")'));assert(await evaluate('(()=>{const key=node=>getComputedStyle(node).borderImageSource,focused=document.activeElement;return key(focused).includes("f9f871")&&[...document.querySelectorAll(".uninstall-confirm button")].filter(node=>key(node).includes("f9f871")).length===1;})()'));}
 async function key(code,repeat=false){await evaluate("window.dispatchEvent(new Event('focus'))");await evaluate(`window.dispatchEvent(new KeyboardEvent('keydown',{code:${JSON.stringify(code)},repeat:${repeat}}));`);if(!repeat)await evaluate(`window.dispatchEvent(new KeyboardEvent('keyup',{code:${JSON.stringify(code)}}));`);}
 await installer.install(id);store.set(id,'uninstall-test',{level:9});await home();
 // Stars older versions saved are left alone.
 const favorites='["sample-game"]';await evaluate(`localStorage.setItem("handheld:favorites:v1",${JSON.stringify(favorites)})`);
 await capture('uninstall-detail-desktop');await open();assert(await evaluate('document.querySelector(".uninstall-picture img").getAttribute("src").includes("/games/sample-game/")'));
 await capture('uninstall-confirm-desktop');
 await win.webContents.debugger.sendCommand('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:false});await capture('uninstall-confirm-mobile');await win.webContents.debugger.sendCommand('Emulation.clearDeviceMetricsOverride');
 // Held confirm cannot jump to destruction: focus is Cancel and input latches repeats.
 await key('KeyZ',true);assert(await evaluate('document.querySelector(".uninstall-confirm").open'));await key('KeyZ');assert(!await evaluate('document.querySelector(".uninstall-confirm").open'));assert.equal(library.entries().length,1);
 await open();await key('Escape');assert(!await evaluate('document.querySelector(".uninstall-confirm").open'));assert.equal(library.entries().length,1);
 await open();await evaluate('document.querySelector(".cancel-uninstall").click()');assert.equal(library.entries().length,1);
 // A host failure keeps the selected game and exposes a retry, with safe focus.
 const disk=require('node:fs'),remove=disk.rmSync;disk.rmSync=function(target,...args){if(target===path.join(library.games,id))throw Error('Smoke temporary failure');return remove.call(this,target,...args);};
 await open();await evaluate('document.querySelector(".confirm-uninstall").click()');await wait(()=>evaluate('!!document.querySelector(".uninstall-error")'),'retry error');assert(await evaluate('document.activeElement.classList.contains("cancel-uninstall")'));await capture('uninstall-retry');disk.rmSync=remove;await evaluate('document.querySelector(".cancel-uninstall").click()');assert(!await evaluate('document.querySelector(".uninstall-game").disabled'));await open();
 // Navigate confirmation with the shared keyboard/controller action path.
 await key('ArrowRight');assert(await evaluate('document.activeElement.classList.contains("confirm-uninstall")'));await key('KeyZ');
 await wait(()=>evaluate('!document.querySelector(".uninstall-confirm").open'),'removed');assert.equal(library.entries().length,0);assert.equal(await fs.stat(path.join(library.games,id)).then(()=>true,()=>false),false);assert.deepEqual(store.get(id,'uninstall-test'),{level:9});assert.equal(await evaluate('localStorage.getItem("handheld:favorites:v1")'),favorites);
 await evaluate('document.querySelector("[aria-label=library]").click()');assert(!await evaluate('!!document.querySelector(".game-card")'));await capture('uninstall-empty-library');
 await evaluate('document.querySelector("[aria-label=store]").click();document.querySelector(".game-card").click()');assert(await evaluate('!!document.querySelector(".download-game")'));assert(!await evaluate('!!document.querySelector(".uninstall-game")'));assert(!await evaluate('document.querySelector(".preview-media").getAttribute("src").startsWith("/games/")'));
 await evaluate('document.querySelector(".download-game").click()');await wait(()=>evaluate('!!document.querySelector(".detail.is-plain:not([hidden])")'),'reinstalled');assert.deepEqual(store.get(id,'uninstall-test'),{level:9});
 await evaluate('document.querySelector(".game-card.is-selected").click()');await wait(()=>win.webContents.getURL().includes('/games/sample-game/'),'game');
 assert(await evaluate('HandheldPlatformOptions.bridge.uninstall("sample-game").then(()=>false,()=>true)'));assert.equal(library.entries().length,1);
 const report={uninstall:true,cancelDefault:true,repeatSafe:true,backCancels:true,retry:true,reopenAfterFailure:true,libraryRefresh:true,storeRefresh:true,bytesRemoved:true,savesPreserved:true,favoritesPreserved:true,reinstall:true,gameIPCRejected:true};
 if(options.output)await fs.writeFile(path.join(options.output,'uninstall-report.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report));
}
module.exports={run};
