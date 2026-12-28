// Private, temporary presence in the Friends screen. No directory: one room
// per saved friendship. Each visit requires an answer to a fresh challenge;
// replaying an old invitation cannot make an absent friend appear online.
const token = () => Array.from(crypto.getRandomValues(new Uint8Array(16)),
  b => b.toString(16).padStart(2,'0')).join('');
const valid = value => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value);
export const MAX_FRIENDS = 16;
// BounceByte allows 20 listeners per IP. Two full lists plus their rematch
// streams must fit, even if the players are on the same Wi-Fi.
const LISTENERS = 9, ROTATE = 2000, INVITE = 600000;

export function watch({friends, onChange}, {friendRoom, read, post}) {
  const rooms = new Map();
  let stopped = false, allowed = 0, failures = 0, rotateAt = 0;
  let focused, activeFriend, invitation;
  for (const {secret, host} of friends.slice(0, MAX_FRIENDS)) {
    if (rooms.has(secret) || typeof host !== 'boolean') continue;
    const r = {secret, host, mine: token(), echo: null, peer: null, seen: new Map(),
      listened: -Infinity, next: Date.now(), sent: 0, invite: null};
    rooms.set(secret, r);
    friendRoom(secret, host, 'presence').then(link => { r.link = link; })
      .catch(() => rooms.delete(secret));
  }
  async function receive(r, source, line) {
    if (!line.startsWith(r.host ? 'g.' : 'h.') || line.length > 512) return;
    const msg = await r.link.open(line);
    if (stopped || r.stream !== source || !valid(msg.from) ||
        !Number.isSafeInteger(msg.id) || msg.id <= (r.seen.get(msg.from) || 0) ||
        (msg.offer !== null && !valid(msg.offer))) return;
    if (r.echo !== msg.from || msg.to !== r.mine) {
      r.echo = msg.from;
      r.next = 0;
    }
    if (msg.to !== r.mine) return;
    if (r.peer && r.peer !== msg.from) r.seen.set(r.peer, Infinity);
    if (r.seen.size >= 8 && !r.seen.has(msg.from)) {
      r.mine = token();
      r.seen.clear();
      r.next = 0;
      return;
    }
    const changed = !r.peer || r.invite !== msg.offer;
    // Keep a real responder connected while probing the other rooms.
    if (!activeFriend || msg.offer) activeFriend = r;
    r.peer = msg.from;
    r.seen.set(msg.from, msg.id);
    r.heard = Date.now();
    r.invite = msg.offer;
    if (changed) onChange(r.secret, true, r.invite);
  }
  function backoff(error) {
    const ms = Math.min(30000, 1000 * 2 ** Math.min(failures++, 5));
    allowed = Math.max(allowed, Date.now() + Math.max(ms, Number(error) || 0));
  }
  async function listen(r) {
    const began = Date.now(), source = r.stream = {abort: new AbortController(), last: began};
    r.listened = began;
    let error;
    try {
      await read(r.link.room, source, () => {
        if (r === focused || r === invitation?.room) r.next = 0;
      }, line => receive(r, source, line));
    } catch (e) { error = e; }
    finally {
      if (r.stream === source) { // not an intentional listener rotation
        r.stream = null;
        if (!stopped && (error || Date.now() - began < 60000)) backoff(error);
      }
    }
  }
  async function announce(r) {
    const abort = r.sending = new AbortController();
    const offer = invitation?.room === r ? invitation.ticket : null;
    r.began = Date.now();
    r.next = r.began + (offer ? 3200 : 10000);
    try {
      const body = await r.link.seal({from: r.mine, to: r.echo, id: ++r.sent, offer});
      if (stopped) return;
      await post(r.link.room, body, abort.signal);
      failures = 0;
    } catch (error) {
      if (!stopped) { r.next = 0; backoff(error); }
    } finally { r.sending = null; }
  }
  function tick() {
    const now = Date.now();
    if (invitation && now >= invitation.expires) {
      invitation.room.next = 0;
      invitation = null;
    }
    const priority = invitation?.room || focused;
    // A large list can miss a heartbeat while listening on other channels.
    const away = rooms.size > LISTENERS ? 45000 : 26000;
    let due, waiting, oldest, active = 0;
    for (const r of rooms.values()) {
      if (r.peer && now - r.heard >= away) {
        if (activeFriend === r) activeFriend = null;
        r.peer = r.echo = r.invite = null;
        r.mine = token();
        r.seen.clear();
        r.next = 0;
        onChange(r.secret, false, null);
      }
      if (r.stream && now - r.stream.last >= 35000) r.stream.abort.abort();
      if (r.sending && now - r.began >= 10000) r.sending.abort();
      if (!r.link) continue;
      if (r.stream) {
        active++;
        if (r !== priority && r !== activeFriend && (!oldest || r.listened < oldest.listened)) oldest = r;
      } else if (!invitation && (!waiting || r.listened <= waiting.listened)) waiting = r;
      if (invitation && invitation.room !== r) continue;
      // Announce even while our own listener is elsewhere. Otherwise two
      // lists in different orders may forever wait for each other.
      if (!r.sending && r.next <= now && (!due || r.next <= due.next)) due = r;
    }
    // All friends share a request budget, even when their streams renew at once.
    if (stopped || now < allowed) return;
    if (priority?.link && !priority.stream) waiting = priority;
    if (priority?.link && !priority.sending && !priority.next) due = priority;
    // Keep at least seven rolling listeners. Each channel stays open for
    // 14s, longer than a full 16-friend announcement round.
    const rotate = active < LISTENERS || now - oldest.listened >= (LISTENERS - 2) * ROTATE;
    if (waiting && now >= rotateAt && (waiting === priority || rotate)) {
      if (active >= LISTENERS) {
        oldest.stream.abort.abort();
        oldest.stream = null;
      }
      rotateAt = now + (active < LISTENERS ? 1000 : ROTATE);
      listen(waiting);
    } else if (due) announce(due);
    else return;
    allowed = now + 500;
  }
  const timer = setInterval(tick, 100);
  return {
    focus(secret) {
      const r = rooms.get(secret);
      if (!r || r === focused) return;
      focused = r;
      r.next = 0;
    },
    offer(secret, ticket) {
      const r = rooms.get(secret);
      if (stopped || !r || (ticket !== null && !valid(ticket))) return false;
      // Only this friend can join the pending game. Reserve the next request
      // slots for the rematch handshake instead of probing everyone else.
      invitation = ticket ? {room: r, ticket, expires: Date.now() + INVITE} : null;
      if (invitation) allowed = Math.max(allowed, Date.now() + 1000);
      r.next = 0;
      return true;
    },
    close() {
      stopped = true;
      clearInterval(timer);
      for (const r of rooms.values()) {
        r.stream?.abort.abort();
        r.sending?.abort();
      }
      rooms.clear();
    },
  };
}
