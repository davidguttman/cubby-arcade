# Cubby for grown-ups

The phone companion lives at `https://play.cubbyarcade.com/parents/`. It is a separate
installable web app, not the wordless player at `/play/`.

## Two levels

The app opens on the list of this phone's Cubbies. Each Cubby has its own page: its
players, its games, its feeds and its settings. A phone with one Cubby
opens on that Cubby; the list is one tap back, and is where another Cubby is added.

A new Cubby's first screen shows a code whose link carries `setup=1`. It opens that
Cubby's own page before the Cubby has ever been online: the page is the setup guide
(this phone is linked; press START on the Cubby for the Wi-Fi code; come back here), and
it turns into the Cubby's ordinary page by itself once the Cubby is online. Such a
pairing waits a day for the Cubby (`keep` in `link.js`), not the usual ten minutes, on
both sides. A phone that already looks after other Cubbies lands on the new one's page
all the same.

A Cubby has four tabs along the bottom:

- **Home** is a summary: its name, whether it is on and who plays; **Your own games**, the feeds a
  family has added (three at most) and a button to add one, which is what most of them come for; an
  update, only when there is one; and one row saying how many games it has and what is happening to
  them. It never lists the games.
- **Games** has the installed games as covers, and **Add games** beside them. Tapping a game opens
  its own page, with its versions and its grown-up controls when it has them.
- **Feeds** is each player's game feeds. It is not redrawn while open, so nothing typed is lost.
- **Settings** has the Cubby's name, its software version, and Forget.

A Cubby still being set up or paired has no tabs. The phone's back button goes from a game to Games,
then Home, then the list; moving between tabs adds nothing to go back through. Each history entry
holds the Cubby, tab and game, so a reload opens where it was.

## Pairing by bottom sticker

A Buddy with a persistent Cubby serial also accepts
`/parents/#buddy=CB-0123456789AB` (12 uppercase hex digits). This is a public
locator, not a `#pair=` code. The parent app accepts a scan or pasted link,
with an explicit fallback to the screen QR if the Buddy doesn't answer.
For a new Buddy press START and join Wi-Fi as usual. The sticker replaces
the **pairing** QR, not the separate Wi-Fi QR. A phone without a sticker can
still scan the first screen. A generic label without a serial still opens the
parent app. On the bench read `serial` with `rocknix.devices --json` after
first boot, not the USB serial or card CID. Print and match in private cubby-art.

- **First phone:** the first successful private pairing wins, **without**
  approval, whether from screen or sticker. Anyone who has the sticker link
  can request that first pairing while the unclaimed Buddy is online. The
  serial alone does not authenticate either party. No registration service.
- **More phones:** compare the four digits on the requesting phone with the
  ones in the owner's open parent app (Home), or on the Buddy under the
  adult gear tab → Parent app. Approve or deny there. The owner app does not
  have to be running to approve on the Buddy. Numbers distinguish live
  requests; they are not passwords. Deliberately showing a fresh QR using
  Add a phone in adult settings still authorizes the old way of pairing.
- **Removal:** the owner can remove other phones in Settings. An adult on
  the Buddy can remove any phone. The next remaining confirmed pairing
  becomes owner; removing the last one opens first-pairing again. Forget on
  the phone is local only. Factory reset clears the list but not the serial.
  Reflashing can change the serial; recheck the label after a reflash.

The existing v1 pairing list stays readable after a rollback. Its first
remaining confirmed entry is the initial owner on upgrade (insertion order,
not wall-clock time); other pairings, keys and queued changes are retained.
The Buddy records its choice and gives each phone an opaque reference.
Only the owner gets the list of phones and requests, on its encrypted line.
Decisions are checked against that line and a live request on the Buddy.
Game channels and the embedded companion bridge don't carry these controls.

In `runtime/core/link.js` the separate BounceByte channel for the serial
carries ephemeral P-256 public keys and sealed messages. Web Crypto ECDH
and HKDF bind a temporary key to both keys and the channel. A live reply
is required before the Buddy can grant a fresh, random v1 pairing code.
Reservations are not owners: the phone has to introduce itself on that
private line. Unanswered grants expire in a minute. If the phone has heard
from the private line, it retains the key so it can reconnect even if the
final confirmation is lost. An open phone retries discovery for ten
minutes. Approval requests expire after 45 seconds without a renewal;
changing Buddy pages can give a fresh number and invalidates old decisions.
A full handheld keeps its paired connections rather than displacing a phone
for discovery. The relay does not queue notifications.

Deploy the parent app first, then the signed handheld release, then print
labels. Old software keeps using screen QRs. No update changes an existing
pairing key. Before distributing labels check first setup on a physical
Buddy, compare approval numbers, remove a phone, and retest the same sticker
after a clean handoff. See `tests/link.cjs`, `tests/network_onboarding.cjs`,
`tests/hub_views.cjs` and `tests/parents_pwa.cjs`.

## Ownership and discovery

This is only Cubby's generic pairing/device dashboard. Each **game** owns its
actual grown-up companion app and declares `companion: {url, title?, artwork?}`
in its package/release manifest; see [the game manifest contract](game-release-manifest.md#game-owned-phone-companions).
The paired Cubby announces companions from its installed versions, including
custom-feed games. The dashboard does not fetch a fixed public catalog or need
a per-game Cubby route, source change, or hosting rewrite. Updates and removal
follow the installed game manifest; when a Cubby is unreachable, the phone shows
its last successfully synced list.

Pair Cubby once. Tapping a game opens its game-owned page **inside this parent
app**, not a separate browser or another pairing flow. The parent's live connection
stays open and a generic bridge scopes messages to that game and selected Cubby.
The game receives public player/device state and game-derived keys, never raw
pairing codes, pairing management, other games' channels or other Cubbies.

Publishers vendor `runtime/core/companion.js` with their game companion and load
it instead of the standalone `link.js` transport. See [the embedded SDK](#embedded-game-sdk).
Companions must be hosted on a publisher HTTPS origin different from the parent
app, and must permit framing (no blocking `X-Frame-Options` or `frame-ancestors`).
The iframe sandbox permits scripts, publisher storage, forms and game confirmation
dialogs, but not popups or top-level navigation. This preserves game-local state
without granting access to Cubby's pairing storage.

Existing releases without companion metadata remain playable but need a new
release to appear here. Existing standalone companions must migrate to the SDK;
Cubby never falls back to asking a parent for another game-specific pairing.

## The line between a phone and a Cubby

Phone and Cubby talk through [BounceByte](https://bouncebyte.dev), a public relay that
copies each POST on a channel to whoever is listening to it at that moment. It stores
nothing, promises nothing, says nothing about who is there, and closes every connection
after five minutes. There is one path, for every host; there is no direct (WebRTC)
connection. The handheld's browser never had one, the runtime never shipped a library
for one, and it needed the relay to be introduced anyway.

Everything that makes this reliable is in `runtime/core/link.js`, the same for every
host. A host supplies only a transport, `setRooms` and `send`: `createBrowserTransport`
in the page, or `rocknix/link.py` in the handheld's server, which keeps listening while
the page changes between the hub and games.

- **Privacy.** Pairing gives both sides one 16-byte secret. The channel name is a hash of
  it, and everything posted is sealed with a key derived from it. The relay sees neither
  names nor content; it does see addresses, times and sizes. A post is
  `<sender id>.<sealed text>`; the id is only there so a device can skip its own echo
  cheaply. The sealed part also says which side spoke, which is what is trusted.
- **Presence.** An open phone page asks each Cubby `here?` every 20 seconds and shows it as
  online until it has been quiet for 50. A Cubby only answers, so with no phone page open
  it posts nothing, apart from one word each time its connection is renewed. A dropped
  connection is not "away": the five-minute renewal never shows.
- **What a device says about itself** (name, players, games, settings, changes dealt with)
  is one `hello`, under a mark of its contents. Every `here` says which mark the sender
  holds of the other, so a lost `hello` is noticed and said again.
- **Messages** are held in the sender's storage until the other side has stored them and
  said so. They are sent only while the other side is present, one at a time per game (or
  for settings) so a retry can never land after a newer change, and again after 4, 8, 16…
  up to 60 seconds. The receiver remembers ids, so a repeat is acknowledged and not used
  twice. A settings change stays in the Cubby's storage until the hub has finished with
  it; after three hubs that never finish, it is reported done and dropped.
- **Limits.** After a 429 or 503 a device sends nothing for `Retry-After` or its own
  growing wait, whichever is longer. (The relay always says one second, and does not let a
  web page read even that.) Its limits are per home address: 5 requests a second and 20
  open connections. Each paired phone costs a Cubby one connection, and each paired Cubby
  costs an open phone page one.

### Small messages only

The relay takes 16 KiB, so a message's body is at most `MAX_MESSAGE` (11,000 bytes of
JSON). `send` throws `Too big to send…` for more; a companion's `line.send` rejects with
the same words. No images: send a small description or an address. Something larger left
in the queue by an earlier version stays there, counted as waiting, and holds nothing up.

A `hello` must always fit too. `fitHello` gives things up in this order: Store pictures,
companion pictures, game versions, the tail of the Store (marked `more`, and the phone says there are
more on the Cubby), companion titles, then the whole list of games, and last the feeds. A
phone that hears no list keeps the one it had; it is never sent part of the games list,
which would look like games removed. An ordinary shelf of seven games fits whole.

### Older Cubbies, for now

Versions up to 0.74.0 use another relay (`hosting/link_relay.py`, at
`gbo-link-relay.onrender.com`) and an older protocol. Until they have updated, the **phone
page alone** speaks both, in `parents/older-cubbies.js`: a transport that stands in front of
the ordinary one and translates. `link.js` sees one line, so there is one pairing list, one
queue and one set of message ids whichever relay carries them. Nothing on a Cubby knows of
it, and the older relay must stay up while it is in use.

- **Which kind a Cubby is** is found out per pairing and remembered on the phone
  (`cubby:parent-link:kinds:v1`), never asked. A word on BounceByte, which stores nothing,
  means new. An answer to an offer made just now on the older relay means older. Nothing else
  heard there counts: that relay keeps posts for a minute and says a device is there for 40
  seconds after it left. If both answer, new wins.
- **Until it is known, and for an older Cubby,** the page listens on both. While an older
  Cubby is connected nothing is posted on BounceByte, only listened for. The older relay is
  asked no more than the older page asked it.
- **For a new Cubby** the older relay is not asked at all while it answers. Quiet for 30
  seconds (or not heard 8 seconds after the page opens), it is looked for there once, then
  again after 30 seconds, 1, 2, 4 and every 5 minutes. That is how a rollback is noticed.
- **A change is held on the phone until the Cubby says it has it**, one at a time per game, and
  a Cubby keeps the ids it has seen through an update or rollback. So a change sent on one
  relay and again on the other is used once, and in order.
- **Always through the relay.** The page offers every older Cubby the relay, never a direct
  (WebRTC) connection. All of them from 0.41.0 on accept that, desktop and web too.
- **Sizes.** A connected older Cubby still takes messages up to about 180 KB. One that is away
  gets the new limit, since it may come back updated. A large message still held when its
  Cubby updates cannot be sent any more: it stays counted as waiting, and once a newer message
  has passed it, it is never sent.

A phone page from before this one, still open or opened offline, cannot hear a new Cubby and
shows it as away. An open page looks for a newer one each time it is brought to the front and
every 15 minutes, and reloads itself unless a game's controls or the Feeds tab is open. What
was changed meanwhile is held on the phone and delivered after that.

#### Removing the older line

When no Cubby on 0.74.0 or earlier needs its phone any more:

1. Delete `parents/older-cubbies.js`, `tests/older_cubbies.cjs`, `tests/fixtures/cubby-0.74.0/`,
   and its test in `tests/parents_pwa.cjs` (`while the page also hears older Cubbies`).
2. Take its `<script>` out of `parents/index.html` and its path out of `SHELL` in
   `parents/worker.js`, and bump `CACHE`.
3. Release the phone page. Only then stop the Render service, and delete
   `hosting/link_relay.py` and `tests/test_link_relay.py`.
4. Delete this section, and say here that a Cubby on 0.74.0 or earlier looks switched off until it is
   updated from its own gear tab.

Nothing else depends on it. `max` in `link.js` (a transport that carries more) and `unheard`
in `parents.js` then do nothing and may go or stay. The page goes back to saying that a Cubby
never heard on BounceByte (`reached` in `pairings()`) may need its software update from its
own gear tab, and to offering it no update button. Pairings, names and held changes stay.

To see whether the older relay is still needed, look at its requests. This page marks its own
`GET`s with `app=2`; `GET`s without it come from older Cubbies (and older phone pages). An
older Cubby with a paired phone asks all the time it is on. The relay keeps no log itself.

`tests/link.cjs` covers the rules, `tests/link_relay.cjs` real connections and the
handheld's server, `tests/test_rocknix_link.py` the pipe, and `tests/older_cubbies.cjs` runs
0.74.0's own link code against this phone page. To run the end-to-end test
through the real relay, with a random channel and made-up data:

```sh
CUBBY_LINK_LIVE=1 node --test --test-name-pattern 'changes game feeds' tests/link_relay.cjs
```

## Cubby settings from the phone

A paired phone can change some of the Cubby's own settings, so a grown-up can paste
a long address instead of typing it with a controller. Game feeds are the first.
A Cubby's page shows **Your own games → Add a game feed** and its **Feeds** tab when that Cubby says it supports it;
an older Cubby says nothing and the card shows no settings.

- The Cubby tells every paired phone each player's feeds, and how each last loaded,
  in the same announcement that carries its players and games (`settings` in the
  link's hello, supplied by the hub from `platform.feedSettings()`). The phone keeps
  the last one it heard, so the list still shows when the Cubby is out of reach.
- A change is one player's whole feed list, sent on `link.settings`: the link's held
  line under a name no game can have (`~cubby`). `link.channel()` refuses that name and
  the game bridge only ever opens `link.channel(game)`, so no game or game companion
  can read or send settings.
- The hub applies it (`phoneSetting` in `runtime/core/hub.js`, through
  `platform.setPlayerFeeds`) with the feeds page's own rules, refreshes that player's
  Store, and fetches the new feeds so the phone hears whether each one loads. Only the
  hub handles settings: a change made while a game is the page showing waits on the
  Cubby until its home screen is back.
- When the hub has finished with a change, applied or refused, the Cubby's next
  announcement lists its id (`done`). Until then the phone shows what it sent, marked
  as waiting; after, it shows what the Cubby really has. The phone checks a change
  with `game-feeds.js` before sending, so a refusal means something changed meanwhile.

A Cubby's own name rides the same line. A Cubby that can keep a name says so by
telling it (`name` in its settings, an empty string when it has none), and the pen
beside a card's title then sends `{name: {value}}` on `link.settings`. The hub keeps
it through `platform.setDeviceName`: in the page's storage on every host
(`cubby:name:v1`, which `link.js` reads for every announcement), and, where a host
supplies `setDeviceName`, in a copy outside the page for that host's own screens. The
phone shows the new name at once from its own label and drops that label when the
Cubby says the name back, so a later rename from any phone shows on all of them. A
Cubby that tells no `name` is only labelled on the phone that named it.

To put another setting on the phone: add it to the object the hub gives
`link.setSettingsProvider`, handle its key in `phoneSetting`, and give it a screen in
`parents/parents.js`. Anything a phone may change must already sit behind the gear
tab's question on the Cubby, since pairing a phone is itself behind that question.

## Adding games from the phone

The Games tab has **Add games**: what it does not have yet from the Store of whoever is
playing on it, as its own hub shows it. The Cubby tells it in its settings (`store: {player, games: [{id, title,
artwork?, state}]}` from `phoneStore` in `runtime/core/hub.js`; `state` is `store`,
`installing`, `installed` or `failed`), and the phone sends `{install: {id}}` on
`link.settings`. The hub starts the same install as pressing download on the Cubby, only
for a game its Store offers and does not already have, and does not wait for it: the
phone follows the game's state in the announcements that come after. Like every setting,
it is taken when the Cubby is on its home screen. A Cubby from before this tells no
`store`, and its page shows no such section.

## Game versions and checking for updates

Each game in the **Games** tab shows its version (`1.0.0 → 1.1.0` when its feed has a newer one), its
own page shows both the installed and the Store version, and **Check for updates** looks for newer ones now. The Cubby tells both in its settings
(`versions: {checking, games: {id: {installed, store?, state?}}}` from `phoneVersions` in
`runtime/core/hub.js`; `state` is `updating` or `failed`). `store` is what the game's release
manifest said when the Cubby last checked, not a fresh request, so it is missing until the first
check. Hosts report it as `version` in the game's install state from the moment the manifest is
read, and keep it there when the download fails. The phone sends `{check: {}}` on `link.settings`;
the hub then runs its ordinary update sweep at once, for the games of whoever is playing. A Cubby
from before this tells no `versions`, and its page shows neither.

## Updating a Cubby from the phone

The Settings tab shows the version a Cubby runs and, when there is a newer
one, Home and Settings show **Update ready** with a button to install it. The handheld's server says both in its update-attention
answer (`installed`, `available`), the hub passes them on in its settings (`update`), and
the phone sends `{update: {}}` on `link.settings`. The hub asks its host
(`platform.updateNow`, `/api/update-now` on the handheld), which walks the updater through
check, download and apply as the updates page does with three presses (`start_update` in
`rocknix/server.py`). The updater keeps all of its own rules; nothing is applied under a
game, an install or a Wi-Fi change. A Cubby from before this tells no `update`, and its
page shows no such section.

## Embedded game SDK

The vendored SDK sets `window.CubbyLink` and a message-size constant in
`window.CubbyLinkAPI.MAX_MESSAGE`. It does not start a transport, consume QR codes
or read pairing credentials. `await CubbyLink.ready` returns a scoped facade or
`null` when opened outside Cubby or when the parent cannot connect.

```js
const link = await CubbyLink.ready;
if (!link) { /* Tell the adult to open this game in Cubby. */ }
else {
  const line = link.channel('my-game');
  line.onMessage(message => { /* message.from, message.player, message.body */ });
  for (const cubby of link.pairings()) {
    await line.send({t: 'ask'}, {to: cubby.id});
    const key = await line.key(cubby.id, 'my-game-label');
  }
  link.onChange(() => { /* Public connected/player state changed. */ });
}
```

`link.pairings()` contains only the selected Cubby. `link.onChange(fn)` and
`line.onMessage(fn)` return unsubscribe functions. `line.send(body, {to?, player?})`
is **asynchronous**: await it and handle errors. It defaults to the selected Cubby;
other peers and unknown players are rejected. `line.key(peer, label)` derives a
key for this game's channel only. `line.waiting()` returns the latest queued
message count for this game/Cubby; the shared connection delivers queued edits.
No accept/remove/rename pairing operations are exposed. `channel()` cannot select
another game. Back closes the capability. Removing the game or pairing,
or replacing the companion URL, revokes it. Connection changes push state without
reloading the iframe or discarding edits. Game pages own their own UI/state/cache;
the Cubby shell does not promise offline caching of publisher pages.

The handshake validates both publisher origin and iframe window, then uses a
single private `MessagePort`. Old frames/ports are closed when leaving/reloading.
Requests and pending responses are bounded; a missing SDK or blocked page leaves
an in-app retry/back path rather than navigating away.

## Install

**Add Cubby to your home screen** is a notice above the page. × puts it away for good on that phone, leaving a
quiet button at the foot of the page that brings it back.

The notice opens to steps for the phone it is on (iPhone, Android with or without the browser's
own install prompt, other) and a small looping picture of where to tap. It is absent in the installed app.

- Android/Chrome and desktop Chrome/Edge: **Install Cubby** when offered, or the browser's
  **Install app / Add to Home screen** menu. The installed app shares Chrome's storage, so its Cubbies
  are already there.
- iPhone/iPad: **Share → Add to Home Screen**. A home-screen app on iOS has its own storage, apart from
  Safari's, so the Cubbies linked in Safari are carried across: while the page is open in Safari on iOS its
  address holds them after `#carry=` (never sent to a server; only ids, codes and names), and the
  home-screen app takes them in the first time it opens, then cleans its address. iOS starts a
  home-screen app at the page's own address only when the page has no manifest, so `pairing.js` removes
  the manifest link in Safari on iOS; the Apple meta tags and touch icon still make it a standalone app.
  An app that already has Cubbies keeps its own, and a carry is taken once, so Cubbies forgotten in the
  app stay forgotten. **Paste pairing link** remains as the manual way.

Installation needs HTTPS (or a localhost development origin) and browser support.
The installation card is absent in the standalone app. The manifest has a stable,
code-free launch URL and regular, maskable, favicon and Apple touch icons using
Cubby, the winking console.

## Offline and updates

After one successful online visit, the companion shell and its shared pairing
code are cached. Saved pairings remain in this device's existing local storage;
the worker never stores pairing records, scanned codes, relay responses, game
settings pages, game art or catalogs. Offline, the app can show known Cubbies but
cannot promise a live connection or open uncached game settings. The offline
notice explains this. Reconnect to use those features. Clearing browser/app data
also removes pairings and the offline shell.

The worker is scoped to `/parents/`, handles only an explicit shell whitelist,
and never substitutes its home screen for legacy `/parents/<game>/` pages.
Game-owned companion pages remain outside this shell cache. Online shell
requests prefer the network; failed requests fall back to cached shell files.
A new worker waits until the previous app is closed before activating, preserving
an open pairing/settings session. Bump `CACHE` in `parents/worker.js` when changing
the offline shell; activation cleans only obsolete `cubby-parents-*` caches.
Both `web.py build` and `hosting/build.py` include the complete companion.

## Icon source

`scripts/look/build.py` writes everything in `parents/icons/`, the pixel icons in `parents.js` and
the kit at the top of `parents.css`, from the same art as the device. The app icons are Cubby on
the lake's evening sky, each at a whole-number size so no pixel is stretched; the maskable one is
smaller, keeping Cubby inside the central 80%-diameter safe circle. Players' pictures come from
`runtime/core/avatars.js`, which this page loads too.
