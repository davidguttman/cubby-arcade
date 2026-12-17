# Cubby for grown-ups

The phone companion lives at `https://play.cubbyarcade.com/parents/`. It is a separate
installable web app, not the wordless player at `/play/`.

## Two levels

The app opens on the list of this phone's Cubbies. Each Cubby has its own page: its
players, its games' grown-up controls, its settings, and Forget. A phone with one Cubby
opens on that Cubby; the list is one tap back, and is where another Cubby is added.

A new Cubby's first screen shows a code whose link carries `setup=1`. It opens that
Cubby's own page before the Cubby has ever been online: the page is the setup guide
(this phone is linked; press START on the Cubby for the Wi-Fi code; come back here), and
it turns into the Cubby's ordinary page by itself once the Cubby is online. Such a
pairing waits a day for the Cubby (`keep` in `link.js`), not the usual ten minutes, on
both sides. A phone that already looks after other Cubbies lands on the new one's page
all the same.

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

## Cubby settings from the phone

A paired phone can change some of the Cubby's own settings, so a grown-up can paste
a long address instead of typing it with a controller. Game feeds are the first.
Each Cubby card shows **Settings → Game feeds** when that Cubby says it supports it;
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

A Cubby's page has **Add games**: the Store of whoever is playing on that Cubby, as its
own hub shows it. The Cubby tells it in its settings (`store: {player, games: [{id, title,
artwork?, state}]}` from `phoneStore` in `runtime/core/hub.js`; `state` is `store`,
`installing`, `installed` or `failed`), and the phone sends `{install: {id}}` on
`link.settings`. The hub starts the same install as pressing download on the Cubby, only
for a game its Store offers and does not already have, and does not wait for it: the
phone follows the game's state in the announcements that come after. Like every setting,
it is taken when the Cubby is on its home screen. A Cubby from before this tells no
`store`, and its page shows no such section.

## Updating a Cubby from the phone

A Cubby's page shows **Cubby software**: the version it runs and, when there is a newer
one, a button to install it. The handheld's server says both in its update-attention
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
another game. Back/All games closes the capability. Removing the game or pairing,
or replacing the companion URL, revokes it. Connection changes push state without
reloading the iframe or discarding edits. Game pages own their own UI/state/cache;
the Cubby shell does not promise offline caching of publisher pages.

The handshake validates both publisher origin and iframe window, then uses a
single private `MessagePort`. Old frames/ports are closed when leaving/reloading.
Requests and pending responses are bounded; a missing SDK or blocked page leaves
an in-app retry/back path rather than navigating away.

## Install

The installation card shows steps for the phone it is on (iPhone, Android with or without the browser's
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
the existing Cubby house mark.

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

`parents/icons/favicon.svg` is the existing `website/favicon.svg` Cubby house.
The PNGs render that vector on an opaque `#1f1633` square. The regular/Apple icons
use a 64-unit square with the 48-unit mark centered; the maskable icon uses a
76-unit square, keeping the mark inside the central 80%-diameter safe circle.
