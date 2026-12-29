/* Native game installation: HTTPS file/ZIP releases and atomic activation.
 * Package checksums prove integrity, not publisher identity. Catalog is trusted by the host.
 */
const fs=require('node:fs');
const fsp=require('node:fs/promises');
const path=require('node:path');
const crypto=require('node:crypto');
const yauzl=require('yauzl');
const {validateCatalog}=require('./cloud.cjs');
const {safePackagePath,validatePackagePaths}=require('./host.cjs');
const {validateCompanion}=require('../runtime/core/link.js');
// Files, state and the active pointer are kept under the install key the core gives;
// the release itself is always checked against the game's own id.
const {installKey,gameOf}=require('../runtime/core/game-feeds.js');
const MAX_BYTES=128*1024*1024,MAX_MANIFEST=256*1024;
const idPattern=/^[a-z0-9][a-z0-9-]{0,79}$/,versionPattern=/^[a-z0-9][a-z0-9.-]{0,79}$/;
const hash=b=>crypto.createHash('sha256').update(b).digest('hex');
const safePath=safePackagePath;
const DOWNLOAD_WORKERS=6;
// Games ship as many small files, so a serial fetch is all round trips.
// Run a few at once; the first failure stops the rest, and this only settles
// once every started task has, so callers can clean up safely.
async function eachLimit(items,limit,signal,task){
 const stop=new AbortController(),any=AbortSignal.any([signal,stop.signal]);let next=0,failure;
 const worker=async()=>{while(next<items.length&&!any.aborted){const item=items[next++];try{await task(item,any);}catch(error){failure??={error};stop.abort(error);}}};
 await Promise.all(Array.from({length:Math.min(limit,items.length)},worker));
 if(failure)throw failure.error;signal.throwIfAborted();
}
function httpsURL(value){if(typeof value!=='string')throw Error('Invalid download URL');const url=new URL(value);if(url.protocol!=='https:'||!url.hostname||url.username||url.password||url.hash)throw Error('HTTPS download required');return url;}
function downloadURL(value,manifestURL){
 if(typeof value!=='string'||!value||/[\\\x00-\x20\x7f#]/.test(value)||/%(?![0-9a-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|7f|5c)/i.test(value)||value.startsWith('//'))throw Error('Invalid download URL');
 const absolute=/^[a-z][a-z0-9+.-]*:/i.test(value);
 if(absolute){if(!/^https:\/\/[^/]/i.test(value)||/^https:\/\/[^/?]*@/i.test(value))throw Error('HTTPS download required');return httpsURL(value).href;}
 const pathname=value.split('?')[0];
 if(!pathname||pathname.split('/')[0].includes(':')||!manifestURL)throw Error('Relative download URL requires the manifest URL');
 return httpsURL(new URL(value,downloadURL(manifestURL)).href).href;
}
function validateRelease(m,id,manifestURL){
 if(!m||Array.isArray(m)||![1,2].includes(m.schema_version)||m.id!==id||!idPattern.test(id)||m.runtime!=='web'||typeof m.version!=='string'||!versionPattern.test(m.version)||m.version.includes('..'))throw Error('Invalid release identity/runtime');
 safePath(id);safePath(m.version);
 safePath(m.entrypoint);
 const companion=m.companion!==undefined?validateCompanion(m.companion,value=>downloadURL(value,manifestURL)):undefined;
 if(Object.hasOwn(m,'companion')&&m.companion===undefined)throw Error('Invalid companion metadata');
 if(m.schema_version===1){
  if(Object.hasOwn(m,'files'))throw Error('Ambiguous release manifest');
  const p=m.package;if(!p||!Number.isSafeInteger(p.size)||p.size<=0||p.size>MAX_BYTES||typeof p.sha256!=='string'||!/^[a-f0-9]{64}$/.test(p.sha256))throw Error('Invalid release package');downloadURL(p.url,manifestURL);
 }else{
  if(Object.hasOwn(m,'package')||!m.files||typeof m.files!=='object'||Array.isArray(m.files))throw Error('Invalid file release');
  const names=Object.keys(m.files);if(!names.length||names.length>1000)throw Error('Invalid file inventory');
  validatePackagePaths(['manifest.json',...names]);
  let total=0;
  for(const name of names){
   safePath(name);if(/[%?#\x00-\x1f\x7f]/.test(name)||name.endsWith(' '))throw Error('Invalid file path');
   if(name==='manifest.json'||name.startsWith('manifest.json/'))throw Error('Reserved manifest path');
   const parts=name.split('/');for(let i=1;i<parts.length;i++)if(Object.hasOwn(m.files,parts.slice(0,i).join('/')))throw Error('Conflicting file paths');
   const file=m.files[name];if(!file||typeof file!=='object'||Array.isArray(file)||!Number.isSafeInteger(file.size)||file.size<0||(total+=file.size)>MAX_BYTES||typeof file.sha256!=='string'||!/^[a-f0-9]{64}$/.test(file.sha256))throw Error('Invalid file metadata');downloadURL(file.url,manifestURL);
  }
  for(const name of ['entrypoint','artwork',...(m.attract!==undefined?['attract']:[])])if(!Object.hasOwn(m.files,safePath(m[name])))throw Error('Missing game asset');
  if(m.screenshots!==undefined&&(!Array.isArray(m.screenshots)||m.screenshots.length>12))throw Error('Invalid screenshots');
  for(const name of m.screenshots||[])if(!Object.hasOwn(m.files,safePath(name)))throw Error('Missing screenshot');
  if(Buffer.byteLength(JSON.stringify(m))>MAX_MANIFEST)throw Error('Manifest too large');
 }
 if(companion!==undefined)m={...m,companion};
 if(manifestURL){
  if(m.schema_version===1)return {...m,package:{...m.package,url:downloadURL(m.package.url,manifestURL)}};
  return {...m,files:Object.fromEntries(Object.entries(m.files).map(([name,file])=>[name,{...file,url:downloadURL(file.url,manifestURL)}]))};
 }
 return m;
}
// Disk/host inventory stays schema 1; download locations are not game identity.
function fileInventory(release){return {schema_version:1,id:release.id,version:release.version,runtime:release.runtime,entrypoint:release.entrypoint,artwork:release.artwork,...(release.attract!==undefined?{attract:release.attract}:{}),...(release.screenshots!==undefined?{screenshots:release.screenshots}:{}),...(release.companion!==undefined?{companion:release.companion}:{}),files:Object.fromEntries(Object.entries(release.files).map(([name,file])=>[name,file.sha256]))};}
function sameInventory(a,b){
 const canonical=m=>JSON.stringify([m.schema_version,m.id,m.version,m.runtime,m.entrypoint,m.artwork,m.attract??null,m.screenshots??[],m.companion===undefined?null:validateCompanion(m.companion),Object.entries(m.files||{}).sort(([a],[b])=>a.localeCompare(b))]);
 return canonical(a)===canonical(b);
}
function validateInventory(m,release,digests){
 if(!m||m.schema_version!==1||m.runtime!=='web'||m.id!==release.id||m.version!==release.version||m.entrypoint!==release.entrypoint||!m.files||Array.isArray(m.files))throw Error('Package identity mismatch');
 const names=Object.keys(m.files);if(!names.length||names.length>1000||names.length!==Object.keys(digests).length-1)throw Error('Package inventory mismatch');
 validatePackagePaths(['manifest.json',...names]);
 for(const name of names){safePath(name);if(name==='manifest.json'||typeof m.files[name]!=='string'||!/^[a-f0-9]{64}$/.test(m.files[name])||digests[name]!==m.files[name])throw Error('Package checksum/inventory mismatch');}
 for(const name of ['entrypoint','artwork',...(m.attract!==undefined?['attract']:[])])if(!Object.hasOwn(m.files,safePath(m[name])))throw Error('Missing game asset');
 if(Object.hasOwn(m,'companion'))validateCompanion(m.companion);
 if(release.companion!==undefined&&JSON.stringify(m.companion===undefined?null:validateCompanion(m.companion))!==JSON.stringify(release.companion))throw Error('Release/package companion mismatch');
 return m;
}
async function readBounded(stream,limit,signal){let size=0;const parts=[];for await(const chunk of stream){signal?.throwIfAborted();size+=chunk.length;if(size>limit)throw Error('Content too large');parts.push(Buffer.from(chunk));}return Buffer.concat(parts);}
async function download(fetcher,url,limit,signal,onProgress){
 const response=await fetcher(httpsURL(url).href,{redirect:'error',cache:'no-store',signal});
 if(!response.ok||response.redirected)throw Error('Download unavailable');
 const length=response.headers.get('content-length');if(length!==null&&(!/^\d+$/.test(length)||Number(length)>limit))throw Error('Invalid download size');
 let size=0;const parts=[];if(!response.body)throw Error('Empty download');
 for await(const chunk of response.body){signal.throwIfAborted();size+=chunk.length;if(size>limit)throw Error('Download too large');parts.push(Buffer.from(chunk));onProgress?.(size);}
 return Buffer.concat(parts);
}
async function extract(buffer,directory,release){
 const zip=await new Promise((resolve,reject)=>yauzl.fromBuffer(buffer,{lazyEntries:true,autoClose:true,strictFileNames:true},(e,z)=>e?reject(e):resolve(z)));
 const digests=Object.create(null);let count=0,total=0;
 const signal=AbortSignal.timeout(120000);
 await new Promise((resolve,reject)=>{
  let settled=false;const fail=e=>{if(settled)return;settled=true;zip.close();reject(e);};
  zip.on('error',fail);zip.on('end',()=>{if(!settled){settled=true;resolve();}});
  zip.on('entry',entry=>{(async()=>{
   const name=safePath(entry.fileName),mode=(entry.externalFileAttributes>>>16)&0o170000;
   validatePackagePaths([...Object.keys(digests),name]);
   if(++count>1001||Object.hasOwn(digests,name)||mode===0o120000||(mode!==0&&mode!==0o100000)||!Number.isSafeInteger(entry.uncompressedSize)||entry.uncompressedSize<0||(total+=entry.uncompressedSize)>MAX_BYTES)throw Error('Invalid/oversized ZIP inventory');
   const limit=name==='manifest.json'?Math.min(MAX_MANIFEST,entry.uncompressedSize):entry.uncompressedSize;
   const stream=await new Promise((r,j)=>zip.openReadStream(entry,(e,s)=>e?j(e):r(s)));
   const bytes=await readBounded(stream,limit,signal);if(bytes.length!==entry.uncompressedSize)throw Error('ZIP size mismatch');
   digests[name]=hash(bytes);const target=path.join(directory,name);await fsp.mkdir(path.dirname(target),{recursive:true});await fsp.writeFile(target,bytes,{mode:0o444});
   zip.readEntry();
  })().catch(fail);});zip.readEntry();
 });
 if(!Object.hasOwn(digests,'manifest.json'))throw Error('Missing package manifest');
 const manifest=validateInventory(JSON.parse(await fsp.readFile(path.join(directory,'manifest.json'),'utf8')),release,digests);
 return manifest;
}
function noSymlinks(root,target){
 let current=root;for(const piece of path.relative(root,target).split(path.sep)){if(!piece)continue;if(piece==='..')throw Error('Path outside games');current=path.join(current,piece);try{if(fs.lstatSync(current).isSymbolicLink())throw Error('Symlinked install path');}catch(e){if(e.code!=='ENOENT')throw e;}}
}
// Windows maps mode 0444 to a read-only file attribute. Clear it only when
// removing an already ownership-validated managed game; never follow links or
// change the separate saves/profile trees. Linux keeps immutable file modes.
function writableWindowsFiles(directory){
 const stat=fs.lstatSync(directory);
 if(stat.isSymbolicLink())return;
 if(stat.isDirectory())for(const name of fs.readdirSync(directory))writableWindowsFiles(path.join(directory,name));
 else if(stat.isFile())fs.chmodSync(directory,0o600);
}
async function diskManifest(root,directory){
 const file=path.join(directory,'manifest.json');noSymlinks(root,file);
 const stat=await fsp.lstat(file);if(!stat.isFile()||stat.size>MAX_MANIFEST)throw Error('Invalid installed manifest');
 return JSON.parse(await fsp.readFile(file,'utf8'));
}
class GameInstaller{
 constructor(library,options={}){this.library=library;this.fetch=options.fetch||globalThis.fetch;this.canActivate=options.canActivate||(()=>true);this.onChange=options.onChange||(()=>{});this.catalog=[];this.states={};this.jobs=new Map();this.pending=new Map();this.checking=null;}
 setCatalog(entries){this.catalog=validateCatalog(JSON.stringify(entries));}
 status(){return structuredClone(this.states);}
 // A job carries the version its manifest named through to the end, a failure included.
 state(id,phase,details={}){const version=phase!=='checking'&&!phase.startsWith('uninstall')&&this.states[id]?.version;this.states[id]={phase,...(version?{version}:{}),...details};this.onChange(this.status());}
 install(id,{offer}={}){
  if(!installKey(id))return Promise.reject(Error('Invalid game id'));
  if(this.jobs.has(id))return this.jobs.get(id);
  const entry=offer?validateCatalog(JSON.stringify([offer]))[0]:this.catalog.find(e=>e.id===id&&e.manifest_url);if(entry&&entry.id!==gameOf(id))return Promise.reject(Error('Game source mismatch'));if(!entry)return Promise.reject(Error('Game not offered'));
  const job=this.run(entry,id).catch(e=>{this.state(id,'error');throw e;}).finally(()=>this.jobs.delete(id));this.jobs.set(id,job);return job;
 }
 // Removal is synchronous inside this async API: navigation, update discovery,
 // and installs cannot interleave between the safety check and disk removal.
 async uninstall(id){
  if(!installKey(id))throw Error('Invalid game id');
  if(!this.canActivate())throw Error('Return to hub before uninstalling');
  if(this.jobs.has(id)||this.pending.has(id))throw Error('Game installer busy');
  const root=this.library.games,game=path.join(root,id);
  if(fs.lstatSync(root).isSymbolicLink())throw Error('Symlinked games root');
  noSymlinks(root,path.join(game,'releases'));
  // A valid managed current selector proves ownership; do not remove arbitrary
  // directories or follow a symlink supplied in place of a managed game.
  const {directory}=this.library.release(id);noSymlinks(root,directory);
  this.state(id,'uninstalling');
  try{if(process.platform==='win32')writableWindowsFiles(game);fs.rmSync(game,{recursive:true});this.state(id,'uninstalled');}
  catch(error){this.state(id,'error');throw error;}
  return this.library.entries();
 }
 async run(entry,id=entry.id){
  this.state(id,'checking');const signal=AbortSignal.timeout(120000);
  const release=validateRelease(JSON.parse((await download(this.fetch,entry.manifest_url,MAX_MANIFEST,signal)).toString('utf8')),entry.id,entry.manifest_url);
  this.state(id,'checking',{version:release.version});
  const installed=this.library.entries().find(e=>e.id===id);
  // A check runs every few minutes in the hub: an unchanged release costs one manifest.
  if(release.schema_version===2&&installed?.version===release.version&&sameInventory(this.library.release(id).manifest,fileInventory(release))){this.state(id,'installed',{version:release.version});return installed;}
  if(release.schema_version===2)return this.stageFiles(release,signal,id);
  if(installed?.version===release.version){
   if(release.companion!==undefined&&JSON.stringify(this.library.release(id).manifest.companion===undefined?null:validateCompanion(this.library.release(id).manifest.companion))!==JSON.stringify(release.companion))throw Error('Immutable release conflict');
   this.state(id,'installed',{version:release.version});return installed;
  }
  this.state(id,'downloading',{received:0,total:release.package.size});
  const bytes=await download(this.fetch,release.package.url,release.package.size,signal,received=>this.state(id,'downloading',{received,total:release.package.size}));
  if(bytes.length!==release.package.size||hash(bytes)!==release.package.sha256)throw Error('Download checksum/size mismatch');
  return this.stage(bytes,release,id);
 }
 async stage(bytes,release,id=release.id){
  return this.stageRelease(release,temporary=>extract(bytes,temporary,release),id);
 }
 async stageFiles(release,signal,id=release.id){
  const manifest=fileInventory(release),total=Object.values(release.files).reduce((sum,file)=>sum+file.size,0);let received=0;
  // Resolve only the host's active release. Individual local files are verified
  // again before reuse, even when its inventory advertises the expected hash.
  let previous;try{previous=this.library.release(id);}catch{}
  return this.stageRelease(release,async temporary=>{
   const target=path.join(this.library.games,id,'releases',release.version);
   noSymlinks(this.library.games,target);
   if(fs.existsSync(target)&&!sameInventory(await diskManifest(this.library.games,target),manifest))throw Error('Immutable release conflict');
   this.state(id,'downloading',{received,total});
   const inflight=new Map(),report=()=>{let sum=received;for(const n of inflight.values())sum+=n;this.state(id,'downloading',{received:sum,total});};
   await eachLimit(Object.entries(release.files),DOWNLOAD_WORKERS,signal,async([name,file],signal)=>{
    let bytes;
    if(previous?.manifest.files[name]===file.sha256){
     try{
      const source=path.join(previous.directory,name);noSymlinks(this.library.games,source);
      const stat=await fsp.lstat(source);if(stat.isFile()&&stat.size===file.size){const local=await fsp.readFile(source);if(hash(local)===file.sha256)bytes=local;}
     }catch{/* Missing, changed or symlinked bytes must come from the release. */}
    }
    signal.throwIfAborted();
    if(bytes===undefined){try{bytes=await download(this.fetch,file.url,file.size,signal,n=>{inflight.set(name,n);report();});}finally{inflight.delete(name);}}
    if(bytes.length!==file.size||hash(bytes)!==file.sha256)throw Error('Download checksum/size mismatch');
    const destination=path.join(temporary,name);await fsp.mkdir(path.dirname(destination),{recursive:true});await fsp.writeFile(destination,bytes,{mode:0o444});
    received+=file.size;report();
   });
   const metadata=JSON.stringify(manifest);if(Buffer.byteLength(metadata)>MAX_MANIFEST)throw Error('Manifest too large');
   await fsp.writeFile(path.join(temporary,'manifest.json'),metadata,{mode:0o444});return manifest;
  },id);
 }
 async stageRelease(release,prepare,id=release.id){
  const root=this.library.games;await fsp.mkdir(root,{recursive:true});
  // The app owns this root; reject symlinked game/release paths before writes.
  if((await fsp.lstat(root)).isSymbolicLink())throw Error('Symlinked games root');
  const temporary=await fsp.mkdtemp(path.join(root,'.install-'));
  try{
   const manifest=await prepare(temporary);this.state(id,'verifying');
   const game=path.join(root,id),releases=path.join(game,'releases'),target=path.join(releases,release.version);
   noSymlinks(root,target);await fsp.mkdir(releases,{recursive:true});
   if(fs.existsSync(target)){
    if(!sameInventory(await diskManifest(root,target),manifest))throw Error('Immutable release conflict');
    // Validate existing bytes too, rather than activating a corrupt old directory.
    for(const [name,digest] of Object.entries(manifest.files)){const existing=path.join(target,name);noSymlinks(root,existing);if(hash(await fsp.readFile(existing))!==digest)throw Error('Existing release checksum mismatch');}
   }else await fsp.rename(temporary,target);
   this.pending.set(id,{game,target,release});this.state(id,'pending',{version:release.version});
   await this.activatePending();return manifest;
  }finally{await fsp.rm(temporary,{recursive:true,force:true});}
 }
 async activatePending(){
  // Synchronous check + pointer replacement prevents navigation changing state
  // between the idle check and activation. No game page ever sees mixed assets.
  if(!this.canActivate())return;
  for(const [id,{game,release}] of this.pending){
   const pointer=path.join(game,'.current-'+crypto.randomBytes(6).toString('hex'));
   try{fs.writeFileSync(pointer,JSON.stringify({version:release.version})+'\n',{flag:'wx',mode:0o600});fs.renameSync(pointer,path.join(game,'current.json'));this.pending.delete(id);this.state(id,'installed',{version:release.version});}
   finally{fs.rmSync(pointer,{force:true});}
  }
 }
}
module.exports={GameInstaller,validateRelease,extract,download,MAX_BYTES};
