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

export function watch({friends, onChange, onDecline}, {friendRoom, read, post}) {
  const rooms = new Map();
  let stopped = false, allowed = 0, failures = 0, rotateAt = 0;
  let focused, activeFriend, invitation, closing;
  for (const {secret, host} of friends.slice(0, MAX_FRIENDS)) {
    if (rooms.has(secret) || typeof host !== 'boolean') continue;
    const r = {secret, host, mine: token(), echo: null, peer: null, seen: new Map(),
      listened: -Infinity, next: Date.now(), sent: 0, invite: null, declined: null};
    rooms.set(secret, r);
    friendRoom(secret, host, 'presence').then(link => { r.link = link; })
      .catch(() => rooms.delete(secret));
  }
  function offline(r) {
    if (activeFriend === r) activeFriend = null;
    r.peer = r.echo = r.invite = null;
    r.mine = token(); // Delayed heartbeats cannot bring back the old offer.
    r.seen.clear();
    r.next = 0;
    onChange(r.secret, false, null);
  }
  async function receive(r, source, line) {
    if (!line.startsWith(r.host ? 'g.' : 'h.') || line.length > 512) return;
    const msg = await r.link.open(line);
    if (stopped || r.stream !== source || !valid(msg.from) ||
        !Number.isSafeInteger(msg.id) || msg.id <= (r.seen.get(msg.from) || 0) ||
        (msg.offer !== null && !valid(msg.offer)) ||
        (msg.decline !== undefined && !valid(msg.decline))) return;
    if (msg.bye === true) {
      if (msg.to !== r.mine || msg.from !== (r.peer || r.echo) || msg.offer !== null) return;
      if (cancel(r.secret, msg.decline)) onDecline?.(r.secret, msg.decline);
      if (!stopped) offline(r);
      return;
    }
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
    // Reject just this ticket. Repeated offers mean our response may have
    // been lost: repeat it without presenting the same invitation again.
    if (msg.offer !== r.declined) r.declined = null;
    if (r.declined) r.next = 0;
    const invite = r.declined ? null : msg.offer;
    const changed = !r.peer || r.invite !== invite;
    // Keep a real responder connected while probing the other rooms.
    if (!activeFriend || msg.offer) activeFriend = r;
    r.peer = msg.from;
    r.seen.set(msg.from, msg.id);
    r.heard = Date.now();
    r.invite = invite;
    if (cancel(r.secret, msg.decline)) onDecline?.(r.secret, msg.decline);
    if (changed && !stopped) onChange(r.secret, true, r.invite);
  }
  function cancel(secret, ticket) {
    if (stopped || !invitation || invitation.room.secret !== secret || invitation.ticket !== ticket) return false;
    // Send the withdrawal even if another friend is invited before our next tick.
    invitation.room.withdrawal = ticket;
    invitation.room.next = 0;
    invitation = null;
    return true;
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
    const withdrawal = r.withdrawal;
    const offer = invitation?.room === r ? invitation.ticket : null;
    r.began = Date.now();
    r.next = r.began + (offer ? 3200 : 10000);
    try {
      const body = await r.link.seal({from: r.mine, to: r.echo, id: ++r.sent, offer,
        decline: r.declined || undefined});
      if (stopped) return;
      await post(r.link.room, body, abort.signal);
      if (r.withdrawal === withdrawal) r.withdrawal = null;
      failures = 0;
    } catch (error) {
      if (!stopped) { r.next = 0; backoff(error); }
    } finally { r.sending = null; }
  }
  // Closing can happen in the same button press as a decline/cancellation.
  // Use a later serial than any in-flight offer. Old peers see offer: null.
  async function depart(r) {
    const abort = new AbortController();
    const timeout = setTimeout(() => abort.abort(), 10000);
    try {
      const body = await r.link.seal({from: r.mine, to: r.peer || r.echo, id: ++r.sent,
        offer: null, decline: r.declined || undefined, bye: true});
      await post(r.link.room, body, abort.signal, true);
    } catch { /* Best effort; otherwise ordinary presence timeouts still apply. */ }
    finally { clearTimeout(timeout); }
  }
  function tick() {
    const now = Date.now();
    if (invitation && now >= invitation.expires) cancel(invitation.room.secret, invitation.ticket);
    const priority = invitation?.room || focused;
    // A large list can miss a heartbeat while listening on other channels.
    const away = rooms.size > LISTENERS ? 45000 : 26000;
    let due, waiting, oldest, active = 0;
    for (const r of rooms.values()) {
      if (r.peer && now - r.heard >= away) offline(r);
      if (r.stream && now - r.stream.last >= 35000) r.stream.abort.abort();
      if (r.sending && now - r.began >= 10000) r.sending.abort();
      if (!r.link) continue;
      if (r.stream) {
        active++;
        if (r !== priority && r !== activeFriend && (!oldest || r.listened < oldest.listened)) oldest = r;
      } else if (!invitation && (!waiting || r.listened <= waiting.listened)) waiting = r;
      if (invitation && invitation.room !== r && !r.declined && !r.withdrawal) continue;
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
      if (invitation) cancel(invitation.room.secret, invitation.ticket);
      invitation = ticket ? {room: r, ticket, expires: Date.now() + INVITE} : null;
      if (invitation) allowed = Math.max(allowed, Date.now() + 1000);
      r.next = 0;
      return true;
    },
    cancel,
    decline(secret, ticket) {
      const r = rooms.get(secret);
      if (stopped || !r || !ticket || r.invite !== ticket) return false;
      r.declined = ticket;
      r.invite = null;
      r.next = 0;
      onChange(secret, true, null);
      return true;
    },
    close() {
      if (stopped) return closing;
      stopped = true;
      clearInterval(timer);
      const pending = [];
      for (const r of rooms.values()) {
        r.stream?.abort.abort();
        r.sending?.abort();
        if (r.link && (r.peer || r.echo) && (r.declined || r.withdrawal || invitation?.room === r)) {
          pending.push(depart(r));
        }
      }
      rooms.clear();
      closing = Promise.all(pending).then(() => {});
      return closing;
    },
  };
}
