import test from 'node:test';
import assert from 'node:assert/strict';
import Profiles from '../runtime/core/profiles.js';
import Platform from '../runtime/core/platform.js';
import {createFriends} from '../runtime/core/friends.js';

function memory() {
  const items=new Map();
  return {get length(){return items.size;},key:i=>[...items.keys()][i],
    getItem:key=>items.get(key)??null, setItem:(key,v)=>items.set(key,String(v)), removeItem:key=>items.delete(key)};
}
const legacy=i=>({secret:i.toString(16).padStart(64,'0'),host:!!(i%2),slot:i%4});
const open=(storage,player,game)=> {
  const key=Profiles.prefix(player)+Profiles.FRIENDS_KEY;
  return createFriends(game,{read:()=>JSON.parse(storage.getItem(key)||'[]'),write:rows=>storage.setItem(key,JSON.stringify(rows))});
};

test('titles and copies share only the pinned player’s contacts; game reset is not player removal',async()=>{
  const storage=memory(), session=memory();
  const platform=Platform.createPlatform({storage});
  const profiles=Profiles.createProfiles({storage,session,platform});
  const first=profiles.claim('fox','Sam').id;
  const other=profiles.add('owl','Jo').id;
  const a=open(storage,first,'ice'), b=open(storage,first,'snow'), c=open(storage,other,'ice');
  const one=a.importPairing(legacy(1));
  assert.deepEqual(Object.keys(one).sort(),['host','id','slot']);
  assert.notEqual(one.id,legacy(1).secret);
  assert.deepEqual(b.list(),[one]);
  assert.deepEqual(c.list(),[]);
  const two=c.importPairing(legacy(2));
  await profiles.select(other);
  assert.deepEqual(a.list(),[one]);
  await platform.resetGameSaves('ice',first);
  assert.deepEqual(a.list(),[one]);
  assert.throws(()=>c.forget(one.id));
  assert.throws(()=>c.connect({friend:one.id,ticket:'0'.repeat(32),asHost:false}));
  b.forget(one.id);
  assert.deepEqual(a.list(),[]);
  a.importPairing(legacy(3));
  await profiles.remove(first);
  assert.deepEqual(a.list(),[]);
  assert.deepEqual(c.list(),[two]);
  await profiles.remove(other);
  assert.deepEqual(c.list(),[]);
});

test('migration is idempotent, keeps stable portraits, and never evicts on collisions or overflow',()=>{
  const s=memory(), a=open(s,Profiles.FIRST,'ice'), b=open(s,Profiles.FIRST,'snow');
  const first=a.importPairing(legacy(3));
  assert.equal(first.slot,3);
  assert.deepEqual(b.importPairing(legacy(3)),first);
  for(let i=4;i<19;i++) b.importPairing(legacy(i));
  const contacts=a.list();
  assert.equal(contacts.length,16);
  assert.equal(new Set(contacts.map(f=>f.slot)).size,16);
  assert.throws(()=>a.importPairing(legacy(19)));
  assert.throws(()=>b.importPairing({secret:'bad',host:true,slot:0}));
  assert.throws(()=>a.connect({}));
  assert.deepEqual(b.list(),contacts);
  b.forget(first.id);
  assert.equal(a.importPairing(legacy(19)).slot,3);
  assert.deepEqual(b.list().slice(0,15),contacts.slice(1));
});

test('no contacts API in the hub or for a malformed game path',()=>{
  for(const path of ['/','/games/?/bad','/games/ice~bogus/play.html','/parents/cards/','/games/ice/play.html','/__cubby_games__/ice~123456789abc/play.html']) {
    const win={localStorage:memory(),sessionStorage:memory(),document:{currentScript:{hasAttribute:()=>true}},location:{pathname:path}};
    Profiles.enterGamePage(win);
    assert.equal(typeof win.CubbyFriends?.open,path.endsWith('/play.html')&&!path.includes('bogus')?'function':'undefined');
  }
});

test('a stale game cannot invite a forgotten contact or report success on a dropped write',()=>{
  const s=memory(), a=open(s,Profiles.FIRST,'ice'), b=open(s,Profiles.FIRST,'snow');
  const f=a.importPairing(legacy(1)), watch=a.watch({onChange(){}});
  try {
    b.forget(f.id);
    assert.throws(()=>watch.offer(f.id));
    s.setItem=()=>{};
    assert.throws(()=>a.importPairing(legacy(2)));
    assert.deepEqual(b.list(),[]);
  } finally {watch.close();}
});

test('the injected game bridge pins the launch player even after a tab switches; feed copies see the roster',async()=>{
  const storage=memory(), sessionStorage=memory();
  const profiles=Profiles.createProfiles({storage,session:sessionStorage});
  const first=profiles.claim('fox','Sam').id, second=profiles.add('owl','Jo').id;
  const page=pathname=>{
    const win={localStorage:storage,sessionStorage,document:{currentScript:{hasAttribute:()=>true}},location:{pathname}};
    Profiles.enterGamePage(win);
    return win.CubbyFriends;
  };
  await profiles.enter(second);
  const ice=page('/games/ice/play.html');
  await profiles.enter(first);
  const original=(await ice.open()).importPairing(legacy(1));
  assert.deepEqual((await page('/games/ice/play.html').open()).list(),[]);
  await profiles.enter(second);
  assert.deepEqual((await page('/__cubby_games__/other~123456789abc/index.html').open()).list(),[original]);
});
