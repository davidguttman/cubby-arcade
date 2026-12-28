// One roster per player. The host binds the title and store at launch. Games
// get local identifiers, never another title's session or the saved secret.
import {connect, watchFriends} from './friend-link.js';
import {MAX_FRIENDS} from './friend-presence.js';

const token = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
  b => b.toString(16).padStart(2, '0')).join('');
const portrait = n => Number.isInteger(n) && n >= 0 && n < MAX_FRIENDS;
const valid = r => r && typeof r.secret === 'string' && /^[a-f0-9]{64}$/.test(r.secret) && typeof r.host === 'boolean';
const card = ({id, host, slot}) => ({id, host, slot});

export function createFriends(game, store) {
  if (typeof game !== 'string' || !/^[a-z0-9][a-z0-9-]{0,79}$/.test(game)) throw Error('Invalid game');
  function read() {
    const rows = store.read();
    // Never replace a damaged roster with a partial or empty one.
    if (!Array.isArray(rows) || rows.length > MAX_FRIENDS ||
        rows.some(r => !valid(r) || typeof r.id !== 'string' || !/^[a-f0-9]{32}$/.test(r.id) || !portrait(r.slot)) ||
        ['id', 'slot', 'secret'].some(k => new Set(rows.map(r => r[k])).size !== rows.length))
      throw Error('Invalid friend list');
    return rows;
  }
  function requireFriend(rows, id) {
    const row = rows.find(r => r.id === id);
    if (!row) throw Error('Unknown friend');
    return row;
  }
  function remember(pair) {
    if (!valid(pair)) throw Error('Invalid pairing');
    const rows = read(), known = rows.find(r => r.secret === pair.secret);
    if (known) return card(known);
    if (rows.length >= MAX_FRIENDS) throw Error('Friend list full');
    const taken = n => rows.some(r => r.slot === n);
    let slot = portrait(pair.slot) && !taken(pair.slot) ? pair.slot : 0;
    while (taken(slot)) slot++;
    const row = {id: token(), host: pair.host, secret: pair.secret, slot};
    store.write([...rows, row]);
    // A migrating title may remove its old record only after this read succeeds.
    return card(requireFriend(read(), row.id));
  }
  return Object.freeze({
    limit: MAX_FRIENDS,
    list: () => read().map(card),
    importPairing: remember,
    forget(id) {
      const rows = read(), friend = requireFriend(rows, id);
      store.write(rows.filter(r => r !== friend));
    },
    watch({onChange, onDecline}) {
      const friends = read();
      const line = watchFriends(game, {
        friends,
        onChange(secret, online, ticket) {
          const friend = friends.find(f => f.secret === secret);
          if (friend) onChange(friend.id, online, ticket);
        },
        onDecline(secret, ticket) {
          const friend = friends.find(f => f.secret === secret);
          if (friend) onDecline?.(friend.id, ticket);
        }
      });
      return Object.freeze({
        focus: id => line.focus(requireFriend(friends, id).secret),
        offer(id) {
          const ticket = token();
          if (!line.offer(requireFriend(read(), id).secret, ticket)) throw Error('Cannot invite');
          return ticket;
        },
        decline: (id, ticket) => line.decline(requireFriend(read(), id).secret, ticket),
        cancel: (id, ticket) => line.cancel(requireFriend(read(), id).secret, ticket),
        close: line.close
      });
    },
    connect({friend, ticket, asHost, code, onReady, onCode, onMessage, onStatus}) {
      const rows = read();
      const direct = friend !== undefined || ticket !== undefined || asHost !== undefined;
      const known = direct ? requireFriend(rows, friend) : null;
      if (!known && rows.length >= MAX_FRIENDS) throw Error('Friend list full');
      const peer = connect(game, {
        ...(known ? {friend:known.secret, ticket, asHost} : {code}),
        onStatus, onCode, onMessage,
        onReady(secret) {
          let saved;
          try { saved = known ? card(requireFriend(read(), friend)) : remember({secret, host:code === undefined}); }
          catch { peer.close(); onStatus?.('failed'); return; }
          onReady(saved);
        }
      });
      return peer;
    }
  });
}
