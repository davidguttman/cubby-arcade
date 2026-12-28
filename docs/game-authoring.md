# Make a game for Cubby Arcade

Cubby Arcade is a controller-first arcade for pre-literate children. This guide
is for adults and coding agents; the games themselves must not require reading.

## Start with the player

Use pictures, animation, sound and demonstrated actions, not written tutorials,
menus or error messages. A button glyph can supplement an action but must not
be the only explanation. Support keyboard and standard controller input. Cubby supplies the on-screen
virtual controller; games must not own or bundle it. Line Cutter is a technical test payload, not a UX template.

## Start from the starter

Begin from the [Cubby game starter](https://github.com/davidguttman/cubby-game-starter),
a public template repository. It is a small finished game with everything this guide
asks for already working: input as press and release, pause and quit, one save per
player, the version on the title, sound effects made from tuned instruments, password
links, a scripted player, contract tests, a sprite cutter and a release build that
writes the files, manifest and feed Cubby installs from. Copy it, follow its README,
and spend your effort on the game. The sections below explain what it does and why;
read them either way.

## Make it look, sound and play good

Getting the plumbing below right is the easy part. Games for Cubby usually fall
short on taste: shapes drawn in code, beeping sound effects, a tiny player on a
big screen, a mechanic with no game around it. These rules come from the games
that worked. Read them before you pitch anything.

### Pick the game first

- Start from a named, popular, proven game (a SNES, Game Boy or GBA classic works
  well) and make it far easier. Write the pitch in one paragraph: the game it is
  based on, what you keep, what you cut so a child who can't read yet can play
  it, the one skill it teaches, and why using that skill is how you win. A quiz
  standing in front of a door is not a game.
- Check that the pitch is still fun with the lesson taken out.
- Nobody can lose. Setbacks are fine; game over, lives and timers that end play
  are not. Any hidden help only ever helps the player.
- Use the D-pad, A, B and Start only. Chance uses things a child can see, like
  dice or coin flips. Don't make winning depend on tactics or on combining two
  things.
- Small is fine; broken is not. The first build should be something that looks
  finished and plays right away, even if it is short: a goal the child can see and
  one core action that feels good. Your user grows it from there.
- Every level asks for something no earlier level did. If two levels need the
  same input, cut one.
- Only the thing to act on moves or glows. Nothing seen or heard may change when
  an answer is right before the child commits to it, or they learn to watch for
  that tell instead of learning the skill.

### The screen: 3:2, widen never cut

Cubby games are 3:2. The new Buddy's screen is 720 by 480, and a game's canvas is
one of the sizes below, each filling that screen whole:

| Canvas | On the new Buddy | Safe middle (4:3) | Side each way |
|---|---|---|---|
| 720 by 480 | 1x | x 40 to 680, 640 by 480 | 40 |
| 360 by 240 | 2x | x 20 to 340, 320 by 240 | 20 |
| 270 by 180 | 2.67x | x 15 to 255, 240 by 180 | 15 |
| 180 by 120 | 4x | x 10 to 170, 160 by 120 | 10 |

- **The safe middle** is the centred 4:3 part of the canvas, the whole height.
  Everything a child needs stays inside it: the player, targets, the cursor,
  menus, the HUD, words and the version on the title.
- **The old Buddy** has a 4:3 screen (640 by 480). Cubby shows a 3:2 game there at
  full height and crops the sides to the safe middle, so the game must play
  completely from the middle alone.
- **The sides are real art**: more of the map, the room or the scene. Never a black
  or flat band, never a frame.
- **Widen, never cut.** The one rule for moving a 4:3 game: keep its height and
  grow its width to 3:2 (320 by 240 becomes 360 by 240). Today's picture becomes
  the safe middle, unchanged, and the new sides get painted. Nothing is cut off the
  top or bottom and nothing in the middle moves.
- A game still at 4:3 keeps working: Cubby shows it whole with bars on the new
  Buddy. A new game starts at 3:2.
- Keep the page's canvas at its own shape. Size it from its width and height
  (`aspect-ratio: 360 / 240`), never a fixed 4:3, or the picture is stretched or
  boxed and never fills the screen.

### Show pictures before code

- Before writing code, generate a few rough images of the core moment at the real
  3:2 game size, side by side, and show them to your user with one question.
- Then build one screen with real art and the core action looping. Add menus,
  story and levels only after that screen is fun to play.
- Keep all content (levels, rounds, enemies) in one data list with a fixed shape,
  and write the rules as short "always true" lines before building them.

### Art: make it pixel art

Make the game pixel art: chunky 16-bit pixels like a SNES or Game Boy Advance
game. Image models do it well when the result is shrunk by whole numbers, and it
looks sharp on the handheld's small screen. Paintings, 3D renders and cut-paper
styles turn soft and muddy at 360 by 240.

Make the art in this order. The starter's README has each step in detail, and its
sample game was made exactly this way.

1. **Mock.** Generate rough pictures of the core moment and pick one with your
   user. The mock sets the look and is never used as a game picture: never crop
   it, shrink it or draw sprites over it.
2. **Layout.** Write every position the code uses in one file, and for each
   screen a list of flat-colour blocks (sky, floor, path, walls) with outlined
   boxes where sprites will stand. The code draws only from these numbers.
3. **Block sketch.** Draw those blocks as a flat-colour picture.
4. **Paint each screen** with the block sketch and the mock as reference
   pictures, the sketch for the layout and the mock for the style, then shrink it
   to the canvas size. One painted picture per screen, so the paths, floors and
   open spaces land exactly where the code puts the sprites.
5. **Sprites** separately, on a flat background colour that appears nowhere in
   them, one per cell in an even grid at one scale, cut and shrunk to game size.
6. **Look.** Put every screen at game size on one page beside the mock. Anything
   broken, misplaced, smeared, cut off or unlike the mock is a bug, even when
   every test passes. Fix it before you show anyone.

- Every picture comes from an image model: characters, backgrounds, menus, icons,
  the title and the pause screen. Never ship shapes drawn in code, emoji or
  placeholder boxes. If you can't generate images, stop and tell your user
  instead of drawing in code.
- Name the look as a console or a shipped game ("GBA, like Advance Wars"). Pass
  the first approved image to every later image job as the style reference,
  along with one shared style prompt.
- Frame big and close: the player should be large on a 720 by 480 screen, inside
  the safe middle. Keep a size table relative to the player sprite. Use one of
  the canvas sizes above; 360 by 240 and 180 by 120 divide 720 by 480 by a whole
  number, so scale up by whole numbers and the pixels stay crisp.
- Paint every full-screen picture (title, rooms, story panels) at 3:2, edge to
  edge. Lay out its block sketch at the canvas size, with the sprites' boxes
  inside the safe middle.
- Draw all of a character's poses on one sheet at one scale. Look at every cut
  sprite at game size on a contrasting color before using it. Draw things lower
  on the screen last.
- Give the game its own title lettering and pause art.

### Sound

- Use real music from the first build: generated or licensed tracks, never a tune
  sequenced from oscillators in code. One song per area, changing rarely.
- If you make sound effects in code, model real instruments (marimba, xylophone,
  glockenspiel, kalimba): a few partials with a struck attack, tuned to the key of
  the music. Never a bare square or sine beep. Keep effects few and soft, with
  none on cursor moves or story panels.
- You can't hear. Record the game's audio output and measure it: loudness,
  clipping, hiss, and what plays when. Tell your user it was measured, not heard.
- Start audio with the game. Stop it on pause, the system menu, lost focus and
  quit.

### Check it like a player

- Play it yourself in a real browser at real speed after a normal reload. Bots
  that teleport don't count.
- Run two scripted players: one that never touches the controls (the game must
  stay alive and nobody loses) and one that only uses the simplest action (it must
  still be able to finish). Check that every button does something visible in
  every state you can reach.
- Add password links (a URL hash) that rebuild a point in the game from its rules,
  so you, your tests and a trailer can jump anywhere without touching the
  player's save.
- Put a screenshot of every screen at game size beside your approved image. If it
  looks like a prototype, it isn't done.
- Give your user a short video with sound, plus separate lists of what you
  played, what only tests covered and what you didn't check. Don't ask them to
  test it for you.

## Build an offline web game

Ship static HTML, JavaScript, styles, artwork and audio with relative asset
references. The entrypoint and all required assets must work without a network.
Do not depend on your website's server routes, root-relative game assets, logins,
CDNs or browser storage tied to the publishing domain. Cubby installs each game
under `/games/<id>/`; it does not navigate to the remote game's website.

Use a stable lowercase game ID such as `my-game`. Keep saves compatible between
versions or migrate them. Keep old release files available.

### Show the version on the title screen (required)

Every game shows its release version on its title screen: small, quiet and out of
the way (tiny numerals in a corner of the safe middle are enough, so the old
Buddy shows them too), but readable against the art.
It is how anyone holding a Cubby can tell which build is installed. The game
cannot read a `VERSION` file at runtime, so keep the number as a constant in the
game's code, and add a test that fails when the constant and the release version
differ and when the title does not draw it. Bump both with every release.

Game-specific phone/parent companion apps belong to the game's repository and
release, not Cubby's code, catalog, or hosting routes. Declare the optional
[`companion` manifest metadata](game-release-manifest.md#game-owned-phone-companions)
so Cubby's generic phone dashboard can discover the app from installed games,
including games installed through custom feeds. The parent pairs once; game pages
run inside its app using the [embedded SDK](companion-app.md#embedded-game-sdk),
not a separate game pairing. The game owns its companion's
UI, assets, offline behavior, and interaction model.

## Headless multiplayer

Two players can pair once in one game and invite each other in another.
Each game supplies its own art, input, screen flow, command validation and
results. The SDK has no UI. Nothing advertises the player at game launch.

Use `kit.multiplayer` in the kit's `createRules(kit)`, or `host.multiplayer`
from `HandheldSDK.createGameHost` if you bundle the SDK directly. The service
comes with `sdk.js`; it needs a Cubby host with Friends. Keep solo play available
if the capability is missing, opening fails, or there is no network.
`available` means the host supports Friends, not that the peer is reachable.

```js
// Call once when the player enters Friends. Pass your own game's callbacks.
async function enterFriends(multiplayer, game) {
  if (!multiplayer?.available) return null;
  let lobby;
  try { lobby = await multiplayer.open(); }
  catch (error) { game.failed(error); return null; }
  lobby.on('friends', cards => game.roster(cards));
  lobby.on('code', ({code, expiresAt}) => game.pairing(code, expiresAt));
  lobby.on('invite', friend => game.invited(friend));
  lobby.on('connected', ({friend, asHost}) => game.begin(friend, asHost));
  lobby.on('message', command => game.receive(command));
  lobby.on('status', state => game.status(state));
  lobby.on('ended', reason => game.ended(reason));
  lobby.on('error', error => game.failed(error));
  return lobby;
}
```

- One lobby per game host. `open()` shares an existing lobby or pending open.
  Each `on(name, fn)` returns an unsubscribe function. Friends and status
  listeners get their current value immediately. Keep callbacks synchronous
  and buffer commands in game state if gameplay is paused.
- `lobby.friends` contains immutable local cards: `{id, slot, online, invited}`.
  The slot is stable for that player. Use `focus(id)` to prioritize discovery.
  At `lobby.limit` (16), new pairings are refused, not evicted. Only call
  `forget(id)` after deliberate confirmation: this affects every game.
- For a new friend, call `lobby.host()` and privately show the six digits
  from the code event. They expire after ten minutes (`expiresAt` is Unix
  time in milliseconds) or first use. The guest calls `lobby.join(code)`
  with a string, including leading zeros. Both devices remember the pairing.
- For a saved friend open Friends in the same title on both devices.
  Use `invite(id)` on an online friend. The recipient chooses `accept(id)`
  or `decline(id)`. An explicit decline notifies the inviter via `declined`
  with the card. If both invite each other at once the original pairing host
  hosts this match. Discovery stops on connection. Other titles share the
  roster, not invitations or match messages.
- Actions return false if refused. Use `cancel()` to abandon a pending
  connection. A pre-match `ended` event (cancelled, declined, expired or
  failed) normally returns to idle for a retry. The error event reports
  local bridge or storage failures. Check `lobby.status`: idle, hosting,
  joining, inviting, accepting, online, offline or closed.
- Start a match only on `connected`. The host may now send a seed or first
  command. `send(json)` accepts up to 512 UTF-8 bytes of JSON per message;
  true means queued, not delivered. Do not commit a move on false. Validate
  turn, sequence and legality on receipt. Temporary outages change status to
  offline, then online on recovery, without another connected event. Games
  decide when a long outage should end the match. This is not a frame stream.
- `lobby.close()` ends this visit or match; `multiplayer.close()` also cancels
  an unfinished open. Leave on exit to solo; quitting or disposing the host
  closes automatically. A remote goodbye closes the lobby with `ended` reason
  closed. Closing is best effort, not a guaranteed resignation. Reopen only
  on a new visit. A game can never resume a match just by sharing a pairing.

See `kit/examples/turns.js` for a complete, presentation-free two-player
example and run `node --test kit/tests/turns.test.js` in a new game. The
Cubby SDK integration tests in `tests/friend_games.mjs` exercise two titles
over a simulated relay with the actual pairing and message transport.

## Friends between Cubbies

Most games should use the SDK above. These are the lower-level calls for
custom integrations or migration from an existing game-owned roster.

In an installed game, feature-detect `window.CubbyFriends` and call
`const friends = await CubbyFriends.open()`. Older hosts may lack it. Leave solo
play available offline. This is independent of a parent's phone, companion
channels and settings. As with saves, only install trusted games: a scoped
API is not an isolation boundary against code on the same origin.

- `friends.list()` returns this player's up to 16 local cards: `{id, slot, host}`.
  A slot (0–15) is stable until forgotten; map it to your own art. The local
  id is not the other player's id. The original host bit breaks simultaneous
  offers; either person can host next time. No names, phone links or secrets.
- For a new friend call `friends.connect({onCode, onReady, onMessage, onStatus})`
  on the host. Show the six digits from `onCode(code, expiresAt)` privately;
  the first guest to join gets the seat. The guest calls the same function
  with `code` (a string including any leading zeroes). Expires after ten
  minutes or use. Both receive `onReady(card)` after saving the pairing.
- Only while the Friends screen is open, call
  `const lobby = friends.watch({onChange(id, online, ticket) { … }})` and
  `lobby.focus(id)` for the selected portrait. Only peers in the same title
  can see invitations. To invite, use `const ticket = lobby.offer(id)` and
  `friends.connect({friend:id, ticket, asHost:true, …callbacks})`. The other
  player explicitly accepts the ticket from onChange with `asHost:false`.
  Or call `lobby.decline(id, ticket)` to refuse it and notify the inviter
  through `onDecline(id, ticket)`. Withdraw an offer with `lobby.cancel(id, ticket)`.
  Both actions only affect the current ticket.
  Keep the inviting lobby open until connected. Call `lobby.close()` on join
  or exit. The returned match has `send(json)` (small commands, up to 512 bytes)
  and `close()`. Handle status changes (online, offline, expired, closed, failed)
  and close when leaving. The game still owns turn validation and the result.
- `friends.forget(id)` removes a local pairing **across games**. Require deliberate
  confirmation. A game reset leaves the roster intact; removing the player
  clears it. Titles upgrading a compatible older local pairing may use
  `friends.importPairing({secret, host, slot})` and drop the old record only
  after success. Imports deduplicate and never evict another friend.

## Controls, lifecycle and saves

The optional shared JavaScript modules live in `runtime/core/` in the
[Cubby repository](https://github.com/davidguttman/cubby-arcade/tree/main/runtime/core).
They are not an npm package. Existing `Handheld*` names are compatibility APIs,
not outdated instructions. Inspect those modules before integrating:

- `preferences.js` and `input.js`: `HandheldInput.createInput({onAction})`
  provides semantic input. Direction buttons retain their names; `a` maps to
  `confirm`, `b` to `back`, and `start` to `pause`. The event also contains
  `button` and `source`. Keyboard mappings follow user preferences.
- `platform.js`: `HandheldPlatform.createPlatform()` exposes capability-based
  services. `platform.saves(gameId)` returns `get(name)`, `set(name, value)`
  and `remove(name)` for JSON saves. The native bridge is host supplied;
  do not invent a server-side save or wallet API.
- `sdk.js`: `HandheldSDK.createGameHost({gameId, platform})` connects shared
  input, pause/resume and saves. Its game instance must have `press(button)` and
  `release(button)`, plus `stop()`, `wake()` and optionally `start()`. Follow the
  actual source and its tests for lifecycle details.

**Input is one layer.** Your game has its own controls; something connects to
them. In a plain browser your page connects keyboard and gamepad events to
`press` and `release`. Under Cubby the host connects to those same two functions.
Nothing below that line changes between the two.

- `press` comes when a button goes down, `release` when it comes up. Nothing repeats,
  so a held direction is one `press` and later one `release`: while it's down, keep
  walking. "Hold a direction and press A" is just knowing what's down.
- In Cubby, take input from the host, not `keydown` or `getGamepads()`. Remapping
  happens before the host calls you, so reading devices yourself loses it.
- `createInput({repeat:true})` is for moving through menus, which is what the hub uses.
- Cubby's on-screen controller is host-owned, like a USB controller. Consume
  it through the host like any other button, not through OSD UI callbacks. Do not include `host-osd.js`/CSS in a game package. Legacy
  `controls.js` is a standalone fallback; hosted `createControls` calls are
  suppressed so old packages continue working without an update.

OSD layout/visibility/lifecycle and keyboard binding policy belong to Cubby.
Updating them must not require releasing or rewriting a game package.

### Draw button prompts where the buttons are

A and B are not in the same place on every controller: on the Cubby Buddy A is
the right button and B the bottom one; on an Xbox-style pad A is the bottom one
and B the right; controller setup can move them. If a prompt shows *where* a
button is (a little A/B/X/Y diamond, say), ask Cubby instead of drawing one
layout:

```js
// {a:'right', b:'bottom', x:'top', y:'left'}: each is 'bottom', 'right', 'left' or 'top'
const faces = window.HandheldGameShell?.faceLayout?.() || {a:'right', b:'bottom', x:'top', y:'left'};
addEventListener('handheld:face-layout', event => { /* event.detail: the new layout */ });
```

It follows the controller the player last pressed (Cubby's on-screen buttons
too) and setup saves, and starts each page with the last one seen. Reading it
every frame is cheap. CSS can use `html[data-cubby-face-a="bottom"]` (also
`-b`, `-x`, `-y`). Keep the fallback: a plain browser or an older Cubby has no
`faceLayout`. A prompt that only shows the letter (one A over the thing to
press) needs none of this.

Cubby injects a host-owned game menu even if you do not use the SDK. Escape,
Select + Start, or both shoulders open it. Do not intercept or repurpose that
system menu. Listen for `handheld:system-menu` (`event.detail.open`) to pause
your own simulation and audio while it is open; pause on lost focus/visibility.
The injected menu alone cannot automatically pause an arbitrary game loop.

### Quitting from your own game menu

When a player chooses Quit, save their progress and return your game to a
playable title screen, clearing held input and stopping gameplay audio as needed.
Then dispatch this window event:

```js
window.dispatchEvent(new CustomEvent('handheld:quit'));
```

The event has no required detail. Cubby's injected host shell listens for it and
returns to the library (`/play` in a browser, `/` on native hosts), without opening
the system menu. This works without an SDK or with an older bundled SDK; the
listener belongs to Cubby, not to immutable game packages. Outside Cubby, no host
handles the event, so the game stays at its title and can be played again. Do not
navigate to a blank page, close the tab, or call `HandheldGameShell.home()` from
game code. This event is separate from the controller's system-menu exit action.

Cubby also tells games about system events. You don't have to listen; a game that
doesn't is simply frozen and resumed. Each one is a window event carrying
`event.detail`:

- `handheld:sleep`: the device is about to sleep. `detail.reason` is `button`,
  `idle` or `system`. It may not wake again before the battery runs out, so this
  is a good moment to save if your game needs to.
- `handheld:wake`: the device is back. `detail.reason` is `button` or `other`.

```js
addEventListener('handheld:sleep', event => {
  save();                                  // Synchronous work just happens.
  event.waitUntil(saveToServer());         // Or ask for a moment; about a second, not more.
});
```

Cubby injects this, so no SDK or package change is involved, and the display and
sound are already off when you hear `handheld:sleep`. Don't start music or
animations in response to it. On hosts with no such signal, these events don't fire.

## Publish once, without a ZIP

1. Build offline files into `dist/game/`.
2. Download the standalone [manifest generator](/tools/cubby_manifest.py).
3. Generate sizes, SHA-256 hashes and versioned URLs from those exact files.
4. Upload the unchanged files to your own HTTPS domain under a versioned path.
5. Verify the upload, then publish the stable manifest last, in that same
   GitHub release workflow. No second release or hand-entered checksums.

```sh
uv run python tools/cubby_manifest.py dist/game \
  --id my-game --version "$RELEASE_VERSION" \
  --entrypoint index.html --artwork cover.png \
  --base-url "/releases/$RELEASE_VERSION/" \
  --output dist/release-manifest.json
```

The generator is Python 3.11+ and standard-library only; copying it into your
repo does not require installing Cubby. Keep its output outside `dist/game/`.
The game does not need to know its deployment domain. Omit `--base-url` when
the payload files sit beside the hosted manifest (the default is `./`). For a
stable manifest pointing at versioned files, supply a relative directory such
as `releases/$RELEASE_VERSION/`, or a root-relative directory as above. Cubby
resolves download references against the requested manifest URL, not the
catalog's origin. Explicit absolute HTTPS bases remain supported for CDNs.
If the same manifest is served at both a stable and version-specific path,
use a root-relative base so its download references mean the same thing at both.
See the [complete release manifest specification](/docs/game-release-manifest.html)
for fields, validation, size limits, media and compatibility.

## Play it on your own Cubby

You don't need anyone's permission to put your game on a Cubby. Host your own
game feed and the player's adult adds it once on the device.

1. Publish the game as above, on any static HTTPS host (GitHub Pages, Netlify,
   Cloudflare Pages, your own server).
2. Publish a feed beside it: a JSON array of listings like the one below. One
   feed can hold all your games.
3. Check that the feed URL answers `200` with that JSON directly, with no
   redirect. Cubby doesn't follow redirects for feeds.
4. Give the user the feed URL.
5. Add it for a player. From a paired phone: open Cubby's grown-ups app, choose the
   Cubby, **Add a game feed**, pick the player and paste the URL. Or on the
   Cubby: select the player, open the gear, pass the adult check, open **Advanced →
   Game feeds**, press **+**, give the feed a name and type the URL. The game appears in
   that player's Store; install it and play.

```json
[
  {
    "id": "my-game",
    "title": "My Game",
    "manifest_url": "https://my-games.example/my-game/manifest.json",
    "artwork": "https://my-games.example/my-game/cover.png",
    "attract": "https://my-games.example/my-game/trailer.webm",
    "screenshots": []
  }
]
```

### Optional marketing metadata

Listings may also include these independent, optional fields. Existing feeds
need no changes, and omitted values remain omitted in the exported JSON:

- `tagline`: one short, nonempty line describing the game (up to 160 characters).
- `teaches`: a short, nonempty phrase naming the skill (up to 120 characters),
  such as `counting` or `letters and sounds`. This is the primary marketing
  lead; use a concrete skill, not a slogan.
- `ages`: an inclusive age range as a string, such as `"3–5"` (hyphen `"3-5"`
  also accepted). Bounds are whole ages from 0 to 99 in ascending order.
- `web_url`: an absolute HTTPS address where the game or app can be played in
  a browser. Omit it when there is no browser version.
- `kind`: `"game"` or `"app"`. Marketing consumers can exclude apps from game
  lists without hard-coding IDs. This does not remove apps from Cubby's Store.
- `added`: a real calendar date as a `"YYYY-MM-DD"` string, recording when the
  listing joined **this feed**, not its latest release or deployment. Keep it
  unchanged on updates; consumers can use it for new badges and post planning.

For example, add `"teaches": "counting"`, `"ages": "3–5"`,
`"kind": "game"`, and `"added": "2026-11-18"` to a listing. In YAML,
**quote dates** (`added: "2026-11-18"`) so they remain JSON-compatible strings.
Do not guess age guidance or invent teaching claims: omit unknown values.
These fields are adult-facing discovery data, not words shown in the child's
launcher. They do not change game manifests, installation, or save data.

`attract` (trailer) is optional; every URL is HTTPS. The feed holds the stable
manifest URL and discovery media; the game owns its release manifest and files.
Later releases update that stable manifest, not the feed. Browsing does not
fetch the install manifest.

Installs are pinned to their feed and manifest URL. To move a game's manifest to
a new address, list the earlier addresses in `moved_from` (for example
`moved_from: [https://old-host.example/arcade/manifest.json]`); installs pinned to
them then update from, and re-pin to, the new `manifest_url`. Without it, a new
manifest URL is treated as a different source and existing installs stop updating.
Cubby releases older than 0.52.0 ignore `moved_from`: their moved games keep
working but update only after Cubby itself updates.

Cubby re-reads every enabled feed when the Store loads, so a new game added to
the same feed, or a new release behind an existing manifest URL, shows up
without adding the feed again. Pick a game ID that isn't already in Cubby
Arcade's own feed; a custom feed can't take over one of its IDs. If you also
want the game to work in the browser version of Cubby, serve the feed, manifest
and files with CORS allowed (`Access-Control-Allow-Origin: *`).

Each player profile has its own feed list; the face/name at the top of Game
feeds shows which player is being configured, and adding a feed for your player
does not add it for the kids. Disabling or removing a feed hides its games in
Store and Library without deleting installed packages or saves. This is
visibility, not private distribution: a feed is a public URL, and installed
packages are shared on the device.

### A test feed beside your release feed

Feeds are set per player, and a Cubby tells games apart by feed as well as id. So
you can publish the same game, with the same `id`, in two feeds: the one players
use, and a test feed you add only to your own player.

- Both install side by side and show as two cards for a player who has both feeds on.
  A player with only the release feed sees one.
- Each copy updates only from its own feed, and removing one leaves the other.
- Each copy keeps its own saves, per player. A test build can't touch the released
  game's save. Your game does nothing for this: it still sees its own `id`.
- A game with a phone companion talks to it by `id`, so two copies share that line
  and show as one game in the grown-ups app.

Keep the `id` the same in both feeds. Don't invent `my-game-test`: that is a
different game to every Cubby, with different saves when you release it.

## Understand the launcher boundary

Downloads, updates and play are free on every host. There is no timer. Do not
implement charging inside the game. There are no real-money payments, creator payouts or cloud accounts.

Cubby verifies every file, stages a complete release and activates updates only
outside gameplay. Existing ZIP schema 1 releases remain supported. New schema 2
file releases with absolute URLs require Cubby Arcade desktop 0.3.0 or newer.
Relative download URLs require Cubby Arcade desktop **0.4.0 or newer**; existing
0.3.0 bundles do not support them. Update the executable before switching a
game's stable manifest to relative URLs. A child's existing 0.2.0 executable
must also be replaced to gain the file installer.

## Before handing off

Run the checks under "Check it like a player" above.
Check the title screen shows the version being released, readable on the real art.
Test a fresh offline install, keyboard/controller input, pause/resume, return to
library, save/restart and an update from a prior version. Verify all payload URLs
use direct HTTPS (no redirects), and that uploaded byte sizes/hashes match.
Physical controller and target-device performance need real hardware testing.
Finish by giving the user the feed URL and the **Game feeds** steps above.

## Cover and trailer shape

The hub shows every cover and trailer in a 3:2 frame, the shape of the game, and
never stretches them. Make `cover.png` and the attract video 3:2 (for example 1620
by 1080 and 720 by 480); a 4:3 cover or trailer from an older game is shown whole
with bars at the sides. Keep a title a sixth of the way in from the top and the
sides: the store's back button sits over the top left corner of the large preview.

## Memory and frame time on the smallest Buddy

The RG34XXSP (Allwinner H700: four Cortex-A53 at 1.4 GHz, Mali-G31, 1 GB, no swap) is the reference device. A game that
holds 60 FPS and stays inside its memory there is fine on the RG353V. Measured problems in 2026-12 releases set these rules:

- Decoded sound is raw samples, about 0.38 MB a second (48 kHz stereo float), some twenty times its MP3. Never decode
  every tune up front and never keep a decoded buffer for longer than a play. Load `core/audio-cache.js` and ask its
  `get(url)` each time; call `keep([...])` with what this moment can play. Pin only short effects. A game should keep
  under ~100 MB in all, sound included.
- Stop a music source you have faded out. A loop left running at gain 0 still holds its samples and costs mixing time.
- Budget the frame at ~8 ms of JavaScript on the SP (slowest tenth under 12 ms). Draw into a small canvas and scale up
  by whole numbers; at full 720x480, draw static parts (panels, frames, text, tile highlights) once into a canvas and
  reuse it.
- On the handheld's WebKit, `drawImage` from an `<img>` costs about a third of drawing from a canvas (0.045 ms against
  0.145 ms a call on the SP). Cache generated art, then swap it for a decoded `<img>` copy (`canvas.toBlob`).
- Work out shared state once a frame, not once per drawn screen or object.
