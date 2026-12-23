# Cubby Arcade

An independent home for Linux/OS integration, a picture-first launcher, and the
ARM64 development VM. The dedicated RG353V image is separate from the QEMU disk;
never flash the QEMU disk to a handheld.

For a physical **Anbernic RG353V**, use the separate
[all-in-one SD-card image and adult setup guide](docs/rg353v-install.md): flash
one image, insert the card, and power on. ROCKNIX, WPE and Cubby startup are
preinstalled, with an empty Library and a stock-launcher recovery path. VM
results are not a substitute for testing on the handheld.

For the **RG34XXSP**, the model-specific [maintainer image and commissioning
guide](docs/rg34xxsp-install.md) describes the separate H700/DDR4 candidate.
It is not an RG-SP or RG353V image; physical acceptance is required before
customer handoff.

Repository: https://github.com/davidguttman/cubby-arcade . See `MIGRATION.md`
for preserved profile, game-package and prepared-VM compatibility, plus
deployment boundaries.

## Audience: pre-literate children

**No words by default** in child-facing launchers, libraries, prompts, errors,
instructions or games. Use pictures, animation, sound and demonstrated actions.
Any word needs a compelling reason and must be short, simple and phonetic;
reading must never be necessary. Text is allowed in separate adult management.
See `AGENTS.md`.

Line Cutter is an unchanged **technical test payload**, not the product design
or intended audience. Its internal written menus are not precedent. Its package
title/start controls and play affordance use no words; the cover shows the
game's title. The attract loop is a 46.6-second gameplay trailer, played
muted from the installed package. Original game text inside this test footage
is not precedent for child-facing games. No reading is required to start or exit.

## Disk-installed example game

OS and games have independent lifecycles:

```text
/opt/handheld/runtime/                     OS launcher, server, installer
/var/lib/handheld/games/line-cutter/
  releases/0.3.0/                          complete installed package
    manifest.json                         identity/version/integrity inventory
    cover.png                             cover art
    play.html                             game-owned browser/input adapter
    line-cutter.js                        unchanged upstream game
    title-loop.mp3
    match-loop.mp3
    trailer-handheld.webm                 recorded gameplay, local/offline
  current -> releases/0.3.0                atomically selected active release
```

`GET /library` discovers installed manifests, never an upstream repo or catalog.
The generic launcher consumes package artwork and entrypoint; it contains no
Line Cutter-specific logic. `/games/<id>/<asset>` serves only inventoried files
from that game's active release. The package owns title/start/attract, its input
adapter, actual gameplay and all audio. Everything plays offline after install.

Manifest schema 1 has `id`, `version`, `runtime: web`, `entrypoint`, `artwork`, an
optional `attract` media asset (WebM/MP4 for inline discovery previews), capabilities/provenance metadata and a SHA-256
inventory. These are local integrity checks, **not publisher authentication or
signatures**. Use only trusted developer-built packages. Web games currently
share the kiosk origin/profile, so this is **not isolation for untrusted games**.

The installer bounds archive size/count, rejects traversal/symlinks/extra files,
and checks every hash before activation. It stages on the same filesystem,
retains prior releases and atomically replaces `current`. A failed validation
leaves the active install untouched. Identical reinstall is idempotent; reusing
a version with different bytes fails. Old releases are intentionally retained.
Adult catalog/download/install management is described below. There is no
automatic rollback UI, garbage collection, package signing or power-loss
durability guarantee. Atomic selector changes
protect against process interruption, not arbitrary storage failure.

### Build and install

From this repo, with the development VM prepared (see below):

```sh
./vm.py fetch-games
./vm.py sync
./vm.py build-example
./vm.py install-game "$CUBBY_ARCADE_VM_DIR/line-cutter-0.3.0.game.zip"
./vm.py view
```

`games.lock.json` pins the **complete upstream Line Cutter 0.3.0 package**
from `davidguttman/line-cutter`, including its full source commit, public immutable
HTTPS archive URL, byte size and SHA-256. The game, adapter, pinned SDK, audio,
cover and trailer are maintained/released by that repository, not rebuilt from
this repo's legacy example wrapper.

`fetch-games` needs only public HTTPS access using Python's standard library; no
GitHub credential, FFmpeg or Node is needed for the current package. Verified
bytes stay in ignored `.cache/games`. `build-example` rechecks package integrity
and identity, then copies the exact archive to the VM state directory. It works
offline from a verified cache and cannot silently repackage different game bytes.
The older individual-asset lock format and `examples/line-cutter/` remain only for
legacy developer/test compatibility, not as the current game's release source.

`sync` updates **only OS runtime/services**, not packages or saves. Fresh bootstrap
starts with an empty pictorial library; install is explicit. New games supply the
same complete-package contract; the launcher contains no game-specific code.

### Controls and saves

Library: arrows/D-pad choose; A/Enter opens the selected game's detail preview. Play launches the game directly, without another trailer screen. Store: only games not yet in the Library can be selected. Owned games stay on the shelf as dimmed pictures with a check, and a finished download goes straight to its Library Play button. Gameplay: Z/Space=A, X=B,
arrows=D-pad, Enter/P=Start, M/right Shift=Select. Escape, Select+Start, or L1+R1 opens the
wordless system menu to resume or return to the library.

The 240×160 surfaces display at 480×320, centered on the 640×480 output.
Persistent saves remain in the existing guest user's WebKit profile, outside
all replaceable game directories. The origin stays `http://127.0.0.1:8080`, and
Line Cutter keeps its existing `linecutter_run` key: prior saves are preserved
without copying/resetting the profile. This example is compatible with existing
saves; the shared SDK provides per-game save namespaces for new games.

## ARM64 development VM

```sh
# First initialization only (existing disk/saves are preserved):
./vm.py init
./vm.py start
./vm.py sync
./vm.py status
./vm.py view
./vm.py screenshot
./vm.py key ret
./vm.py key esc
./vm.py ssh 'cat /var/lib/handheld/browser-report.json'
./vm.py stop
```

Uses QEMU `virt`, 4 Cortex-A55 CPUs, 2GB RAM, Debian 13 ARM64 and WPE/Cog/Weston.
Guest packages include GStreamer GL video sinks for the WPE media path. Existing
VMs made before video support need `./vm.py ssh 'sudo apt-get install -y
gstreamer1.0-gl'` once (from the pinned guest package snapshot).
VM software rendering is **not** an RG353V speed/GPU benchmark. Hardware graphics,
controls, audio latency, suspend and ROCKNIX integration need device validation.
The guest uses a loopback Python server. VNC is on host loopback port 5907 and
SSH on port 12222, with a VM-specific SSH key; there is no public server.
Forward VNC over SSH for remote access.

The executable uses `uv` with pinned utility dependencies. An optional rootless
QEMU toolchain is looked up under `<VM state>/toolchain/root/usr`. Prerequisites are `uv`, `curl`,
`ssh`, `ssh-keygen`, `vncviewer`, plus QEMU ARM64/image tools/EDK2 firmware (system
or the prepared rootless toolchain), QEMU GPU/audio modules and host PipeWire/PA.
`CUBBY_ARCADE_FIRMWARE_DIR` overrides system EDK2 paths; `CUBBY_ARCADE_VM_DIR` selects
the VM state directory. Fixed ports mean only one VM at a time.

Debian cloud image build 20261026-2643 is SHA-512 pinned in `vm.py`; signed guest
packages use snapshot 20261027T000000Z. Installed versions are recorded in
`/var/lib/handheld/packages.lock.tsv`. VM disks, keys, logs, screenshots, generated
packages and firmware state stay outside Git in the VM state directory.
No host filesystem is mounted into the guest. Never replace a disk to migrate
saves. Inspect serial/bootstrap/session logs there and under
`/var/lib/handheld` for diagnostics; gameplay posts the browser report to `/report`.

## Verification

```sh
uv run python -m unittest discover -s tests -v
bash -n guest/bootstrap.sh guest/run-kiosk.sh
```

Tests cover pinned fetch/cache integrity, deterministic offline packaging,
OS/game bundle separation, install/update validation, invalid install preservation,
version immutability, traversal and manifest-only offline discovery/HTTP serving.
The trailer is included in deterministic offline builds and the integrity inventory.
The loopback server supports bounded single-byte-range requests so WPE can
seek packaged media without downloading external media. The title reopens
the local file on completion because native WPE loop seeking stalls in the VM.
Trailers use VP8/WebM because H.264 MP4 stalled after the first frames in the VM.
Title diagnostics at `/report` include advancing media time, dimensions, ready
state and decode errors for VM verification. QEMU playback is not a handheld
benchmark.

## Shared runtime core

`runtime/core/input.js` normalizes keyboard, pointer and standard Gamepad API
input for both WPE and ordinary browsers. Actions are `confirm`, `back`, `pause`,
`select`, directions and `exit`; events also carry the logical game button
(`a`, `b`, `start`, etc.) and source. Analog dead zones, directional repeat,
reconnect/neutral latching and listener teardown live here, not in individual
screens. A/Start confirms in launcher/title; Escape or L1+R1 exits gameplay.

`runtime/core/preferences.js` supplies `HandheldPreferences.preferences` (one
shared instance per page). Preferences live under `handheld:preferences:v1` in
host-origin/profile localStorage, separate from game saves; launcher, title and
game packages read the same values. A denied/unavailable store falls back to
session-only values. Controller visibility is always automatic: hidden on desktop,
shown for touch-capable devices or a coarse pointer. Legacy `on`/`off` values
normalize to `auto` without changing saved keyboard bindings. Controls react
immediately to pointer-capability changes; there is no manual visibility setting.

Adult Options UI API (load preferences before input/controls):

```js
const prefs = HandheldPreferences.preferences;
prefs.get(); // detached {touchOverlay: 'auto', keyboard: {up: ['ArrowUp'], …}}
const edit = prefs.editKeyboard();
const stopCapture = input.captureKeyboard(code => {
  // No navigation/game actions while capturing; rejects unknown physical codes.
  edit.setBinding('exit', [code]); // throws on conflicts/invalid codes
  stopCapture();
});
// edit.get(), edit.set(fullMap), edit.reset() only change the draft.
edit.apply(); // persists and updates all live input instances; edit.cancel() discards
prefs.reset(); // restore keyboard defaults
const unsubscribe = prefs.subscribe(value => { /* detached current value */ });
```

All nine logical buttons (`up/down/left/right/a/b/start/select/exit`) must have
1–16 unique physical `KeyboardEvent.code` bindings, with no key assigned twice.
`BUTTONS`, `DEFAULT_KEYBOARD`, `isKeyboardCode` and `validateKeyboard` are exported
for the remapping editor. Remapping is based on physical codes, not translated
key labels. Defaults preserve Z/Space, X, Enter/P, M/right Shift and Escape.
New mappings take effect without reload; old/captured held keys must release
before activating anything. Capture returns a cancellation function; always call
it on apply/cancel. It also suppresses pointer/gamepad actions until cancelled.
Inputs accept an optional `preferences` instance for embedding/tests, expose it
as `input.preferences`, and unsubscribe on disposal. SDK `createGameHost` forwards
that option. Other same-origin windows receive changes via the storage event.
Installed packages contain pinned copies, so existing old packages require an
explicit package update to adopt this preferences contract.

`runtime/core/platform.js` is the capability bridge. `createPlatform(options)`
accepts a library URL/fetch, storage and an optional native bridge. Web/WPE
share HTTP library loading and browser-profile saves. Desktop supplies a native
per-game save bridge; unsupported system controls are not advertised. Fullscreen is detected,
and unsupported install/volume/sleep capabilities stay false. Future desktop
hosts supply bridge methods without changing the launcher. `window.HandheldPlatformOptions`
can configure hosts before boot; these screens use the same default `/library`.

`runtime/core/sdk.js` owns input/lifecycle and a game-scoped JSON saves API.
New games use `host.saves.get/set/remove`; Line Cutter remains byte-for-byte
upstream and uses its existing storage internally. Its explicit compatibility
alias maps `run` to `linecutter_run`, preserving old saves at the existing origin.
Games may bundle optional input/lifecycle/save SDK modules, checksummed with the
package. Those game-owned SDK bytes still change only with a versioned game
update. **The on-screen controller is not part of that SDK contract.** Cubby
loads `runtime/core/host-osd.js` and `host-osd.css` before game scripts at the
browser-worker, desktop-protocol and WPE delivery boundaries. Installed package
bytes remain unchanged. The OSD lives in an isolated host-owned Shadow DOM and
presents a standard virtual controller through `navigator.getGamepads()`; games
need no OSD module or Cubby-specific input API. Old bundled `createControls`
calls become no-ops only while hosted, preventing duplicate overlays.

The host-owned touch deck places a compact cross-shaped D-pad on the left and a
lettered Xbox face-button diamond on the right (Y top, X left, B right, A bottom).
Adjacent circular buttons sit roughly 5px apart without shrinking touch targets.
L/R shoulder buttons sit in a separate row above the clusters. Select (−) and
Start (+) sit
below; Exit remains separate in the upper-left.
Pointer presses emit the matching logical button; standard browser gamepads
retain A/B on indices 0/1 and provide X/Y on indices 2/3 and L/R on indices 4/5.
Shoulders never switch hub views; pressing both consumes individual
shoulder input and opens the system menu. Existing keyboard preferences are
unchanged; X/Y and L/R are available through touch or gamepad.

**Adult controller calibration** needs only the controller. Open the hub's gear
tab, answer its math question, then choose the controller icon. Setup opens
straight to a big **A**: release everything, then press the button physically
printed **A**, then **B**, **X** and **Y** as each letter appears, releasing
between presses. The four letters below fill in as each is taken. Whichever
controller presses first after everything is released is the one being set up;
other controllers are ignored until setup closes. Pressing two buttons at once,
or a button already taken, flashes the letter red and asks again. After **Y** the
mapping saves itself, all four letters light up for a second, and setup closes
back to the controller icon. Pressing A, B, X, Y onto the controller's default
buttons removes its calibration instead of storing one, so that is the reset.

To leave without changes, press **Start**, or wait ten seconds without touching
anything. On a controller the browser reports with the standard mapping, the
four face buttons are always buttons 0-3, so Start, Select, the D-pad, shoulders
and every other non-face button exit. A controller without the standard mapping
may report a face button at any index, so its buttons are always captured and it
leaves only by waiting. Escape and the corner close button also exit, for a
mouse, touch or keyboard, but none is required. The last press cannot activate
the hub after setup closes: all physical controls must return to neutral first.

Calibration is saved locally per browser-reported controller identity (ID,
mapping, button and axis counts), not by guessing the brand (Steam may call a
Nintendo pad an Xbox controller). Steam Input modes that change this identity
need a separate calibration; indistinguishable pads share a profile. If browser
storage is unavailable, setup ends on an amber alert instead of the green check:
the mapping applies until the page changes.
The shared host module applies this mapping before both the hub and every game,
including games reading `navigator.getGamepads()` directly. Logical buttons stay
A=0, B=1, X=2, Y=3. Touch buttons are merged afterwards and are never remapped.
Without calibration, ordinary browser pads and the RG353V's existing built-in
adapter retain their current behavior. Keyboard preferences are unchanged, and
installed game files are never edited.

A controller the browser cannot map (an empty `mapping`, common for third-party
Xbox-style pads on macOS and Linux) needs no calibration either. The same host
module presents it to the hub and every game as a standard pad: face buttons
0-3 (or the calibrated ones), Select, Start, the D-pad and the left stick. The
defaults follow Chromium's own mappings: 11 buttons is the Linux xpad order
(Select 6, Start 7, D-pad hat on axes 6/7), 15 buttons is the macOS
360Controller order (Start 8, Back 9, D-pad buttons 11-14), anything else uses
Select 8 and Start 9. A D-pad reported as one hat axis (resting above 1) is
found and decoded too. Triggers, shoulders and the right stick are left out, so
an axis resting at -1 never looks held. Only the left stick counts when deciding
a pad is released.

Several controllers can be connected at once (a second pad, a virtual pad from
Steam or another program, a wheel), and Windows lists them all from the start, so
the pad being played may not be first. The first pad the hub and games read
speaks for all of them: every pad's buttons count, and the stick follows the pad
that last pressed a new button. Controller setup takes a fresh press from any pad,
then waits only on the pad being set up; a device that never sits still cannot
hold setup or the input after it.

The host reserves screen space for the `.screen`/`canvas#screen`/`canvas.library`
layout conventions. Shadow DOM isolates controls and styles, not the browser
viewport: arbitrary games that calculate their layout from `innerHeight` still
need responsive canvas sizing. Hidden controls restore the normal viewport.
Targets stay at least 44px. `tests/fixtures/host-osd.html` checks a plain Gamepad
API consumer, or `?legacy` checks an unchanged legacy input/overlay consumer.
Call `verifyHostOSD()` in the browser after loading beside `/runtime/core/`.

Run shared input/platform/lifecycle regression tests with
`node --test tests/shared_core.cjs` or `uv run python -m unittest discover -s tests`.

## Delete a game's saves

Open the hub's gear tab, select the trash-can **Game saves** tile, and answer
its adult math check. Choose a game, then **Delete saves** to confirm, or
**Cancel** to keep its progress. This adult-only page also lists saved games
that are no longer installed. It deletes the selected game's saves, not the
game itself; other games, favorites, controls and settings stay unchanged.

This works with browser/device localStorage and desktop native saves. The
published Line Cutter `linecutter_run` alias is included so old progress cannot
reappear after reset. Standalone games on other origins and arbitrary storage
outside Cubby's SDK namespace are not managed by this flow. Uninstall still
keeps saves; it does not imply a reset. With more than one player, the page
first asks whose saves, and deletes only that player's.

## Players

Each player has their own name and game saves. A fresh Cubby has one
player, Cubby, wearing the Cubby house in the logo's spot on the hub. Pressing
that chip opens the picker: every player's face and name, and a + while an
animal is free. A child's + picks an animal and types a name (✓ stays dim until
the name is valid; a taken or bad name shakes red). The first + turns Cubby into
that child in place, same saves; later ones add a player and switch to them.
With two or more players Cubby starts on the picker; with one it goes straight
to the hub. Behind the gear tab's adult check, the people tile renames,
re-pictures or removes players (removing deletes their saves;
removing the last one returns a fresh Cubby). Names are trimmed, up to 12
letters, and unique; on the handheld, and in a child's +, they are typed on
Cubby's one on-screen keyboard (`runtime/core/keyboard.js`, also the Wi-Fi
password's). Player screens show no words but names and keyboard letters.

`runtime/core/profiles.js` holds the rules. The first player is exactly the
storage every earlier Cubby used (`handheld:<game>:<key>`, `userData/saves` on
desktop), so nothing migrates and a rolled-back device still finds those saves.
Other players live under `cubby:profile:<id>:` in browser storage and
`userData/profile-saves/<id>` on desktop; ids look like `p_x7k2…`, which no
game or system id can. Hosts inject `profiles.js` into game pages after their
own modules, where it gives the page the launching player's `localStorage` and
`HandheldPlatformOptions.storage`, so frozen game releases, including ones
that write `localStorage` directly, save per player without a byte changing.
A host with native saves also supplies `useProfile` and `removeProfile`; one
without them (an older desktop app under a newer cloud hub) keeps one player.
`desktop/players-smoke.cjs` (`--players-smoke`) checks this end to end.

## Web host: same launcher and packages

```sh
uv run python web.py build
```

The public browser app and package registry use https://play.cubbyarcade.com .
For a local preview, the repo's compose file serves the export with a Python
static server; put it behind HTTPS to test browser installs. Re-run the build
after editing shared code/package sources.
`web.py build path/to/game.game.zip ...` exports any explicitly selected trusted
packages to Store routes after the same installer validation. The default build
exports only the launcher and discovery pointers, with an empty Library and no
game payloads. Generated `.cache/web` is ignored, not checked in.

The export copies `runtime/index.html` and shared core bytes, never preinstalled
`/games/<id>/` assets. It is not a second launcher. Package changes are released
by their game repository; native and browser hosts install validated releases through the Store. A browser's saves stay
local to its HTTPS origin/profile; they are not synced to the VM or another host.

Library arrow pictures select, the play picture opens the title/trailer, and
its play picture starts the game. A back-arrow picture returns. Gameplay has
pictorial pointer/touch controls alongside keyboard and standard browser gamepads.
New games should draw their own input demonstrations instead of written instructions.
All surfaces fit narrow screens without scrolling. These controls are also shared
with WPE; the 240×160 content remains centered at up to 480×320 on 640×480.
The web preview is for UX testing, not RG353V hardware/performance validation.


## Desktop / Steam host

### Windows (adult setup)

The landing-page download defaults to Windows (including without JavaScript),
switching to Linux for desktop Linux user agents, not Android. Both CTAs target
the latest release's stable platform filenames `CubbyArcade-win32-x64.zip` and
`CubbyArcade-linux-x64.tar.gz`. The desktop release workflow publishes both
automatically, together with their SHA-256 checksum files.

### Automatic product releases (adult/developer flow)

Bump the shared product version in `package.json` and `package-lock.json`
according to SemVer, commit, then push `main` once. **Cubby builds and releases**
builds on native Windows and Linux runners, runs packaged
install/update/play/offline and uninstall/save-retention smokes, and signs the
handheld app update from the same commit and version.
Only after **both** platform jobs succeed does its publishing job create the
matching `vX.Y.Z` tag and draft GitHub Release, upload all ten assets, verify
every remote asset's size and SHA-256 digest, then publish the complete release
and advance the signed handheld feed. The landing-page download links follow
the latest release without source edits or manual uploads. Independently,
Render automatically deploys the website and cloud launcher used by desktop
apps from `main` with **On Commit**, without waiting for release checks; no
separate tag push or manual deploy is needed. A handheld installs the published update only when an adult chooses
the gear tab's updates tile. No npm, app-store or executable self-update
publication is involved. See [release details and retries](docs/releases.md).

Main pushes without a version bump still run checks/builds and deploy the
website On Commit, but never overwrite a published platform release.
New platform artifacts require a new version. Matching tag pushes and manual
runs on `main` can retry publication; other branches only build/test.

An upload failure leaves an unpublished draft, never a half-complete latest
release. Matching reruns can resume missing uploads; differing draft assets
are rejected rather than overwritten (inspect and remove only that failed
draft before retrying if new builds produce different bytes). Published
release assets are immutable: a rerun must match every archive and checksum.

Windows 10/11 x64 uses the same launcher, Store, controller input and offline
game library as Linux. Download the portable
[`CubbyArcade-win32-x64.zip`](https://github.com/davidguttman/cubby-arcade/releases/latest/download/CubbyArcade-win32-x64.zip)
from the [latest GitHub Release](https://github.com/davidguttman/cubby-arcade/releases/latest).
Extract **the entire ZIP**, then
open `CubbyArcade-win32-x64/CubbyArcade.exe`; moving only the EXE will not work.
No Python, Node, administrator access or Developer Mode is needed to play or
install games. There is no installer. Every EXE and DLL is Authenticode-signed
through Azure Artifact Signing ([Windows code signing](docs/windows-signing.md)),
so Smart App Control and SmartScreen can verify the publisher. No Microsoft
Store certification is claimed.

Saves, downloaded games and settings live outside the extracted folder,
normally under `%APPDATA%/CubbyArcade`. Existing recognized legacy profiles are
preserved. Replacing the application folder does not reset that profile.
Desktop game selectors use atomic regular files, with legacy Linux symlink
selectors still readable. Game package bytes are unchanged.

Developers can build the complete Windows folder and ZIP on Windows or Linux:

```sh
npm ci
npm run desktop:build:windows
# dist/CubbyArcade-win32-x64/CubbyArcade.exe
# dist/CubbyArcade-win32-x64.zip and .zip.sha256
```

Building requires `uv` and Node; running the packaged app does not. The Windows
desktop GitHub Actions job tests the installer and runs the packaged EXE through
isolated install/update/play/offline and uninstall/save-retention smokes. Its
screenshots and JSON reports are separate build artifacts. A Linux cross-build
alone is not evidence of native Windows behavior.

The Electron shell opens the same exported launcher and validated game assets;
it does not run a Node HTTP server or create another launcher implementation.
Electron and the packaging tool are pinned in `package-lock.json`.

```sh
npm ci
npm run desktop:prepare
npm run desktop:start
npm run desktop:build
# Result: dist/CubbyArcade-linux-x64/CubbyArcade
# Archive: dist/CubbyArcade-linux-x64.tar.gz and .tar.gz.sha256
```

The Linux x64 folder is a self-contained local distribution (runtime and games
included). Add its `CubbyArcade` executable as a non-Steam game to open one
fullscreen hub. In Steam, use **Games → Add a Non-Steam Game → Browse**, select that executable, then **Properties → Controller → Enable Steam Input** and the **Gamepad** template. Leave forced compatibility/Proton disabled for this native Linux build; keep the entire distribution folder intact. Steam account integration, Steam Cloud, achievements, store
publishing and Steam Deck verification are **not** implemented or claimed.
There is no macOS build.
Standard keyboard/Gamepad API/pictorial controls are the shared implementations.
Exit using the pictorial power control in Settings and its cancel/confirm pictures,
or the window-manager/Steam close action (e.g. Alt+F4). The child UI has no text menus. Blur suppresses input, suspends the game loop/audio and pauses
video; focus resumes. Existing gameplay state is retained within that session.

The `hub://app` protocol reads the generated launcher export and serves media byte
ranges, without opening a network listener. With a managed games directory it
discovers installed releases and serves only manifest-inventoried assets from
their active selectors (see catalog commands below). Node integration is disabled in
renderers, with context isolation and renderer sandbox enabled. The isolated
preload exposes only game-scoped JSON saves; the main process validates sender
origin, top-level frame, game scope, key and size. This is not an arbitrary-game
sandbox: installed developer packages still share an origin/profile.

SDK saves use `<Electron userData>/saves/<game>/<key>.json`, atomically written
outside package assets. Native bridge calls are synchronous to preserve the
existing SDK API. Explicit legacy aliases can migrate old browser saves on read.
Unchanged Line Cutter still writes its original localStorage internally, so its
legacy progress stays in the desktop browser profile; it is not automatically
mirrored to disk JSON or Steam Cloud. Web/VM profiles remain separate and untouched.

Run isolated, self-terminating smoke checks without using the live VM profile:

```sh
CUBBY_ARCADE_USER_DATA=/tmp/cubby-arcade-desktop-test CUBBY_ARCADE_SMOKE_DIR=/tmp/cubby-arcade-desktop-evidence npm run desktop:smoke -- --ozone-platform=x11 --disable-gpu
```

Smoke mode uses a hidden offscreen window and exits itself (X11 is needed for
full-size screenshots; headless Ozone can return a 1×1 capture); it checks local library,
trailer playback, native saves and absent renderer Node APIs, writing screenshots
and `report.json` when `CUBBY_ARCADE_SMOKE_DIR` is set. Without `CUBBY_ARCADE_USER_DATA`, smoke mode
uses a dedicated temporary-directory profile, not the real app profile. The same
`--smoke` arguments work with the built executable. No Steam credentials or App ID
are required. Rebuild the web export and desktop bundle after package updates;
OS/VM package installation is still explicit.

## Adult catalog and install management

`runtime.catalog` is the adult/developer management CLI, not a child-facing
store screen. It runs on the host or handheld; there is no public write endpoint,
no extra child text, and no account/payment system.
The static browser host installs schema-2 web game files into Cache Storage, with
IndexedDB atomically selecting the verified active release. A root service worker
serves installed files and caches the launcher for offline play. Installation
requires HTTPS, service workers, IndexedDB and site storage. Publisher downloads
must allow CORS. No application server is required. Browser installs are local
to the current origin/profile; clearing site data removes them. Browsers may
evict storage despite the best-effort persistence request. Uninstall uses the
same Cancel-default confirmation as native, removes managed releases, and keeps
saves and favorites. Native game files are not installed into a browser.

The browser hub checks installed, still-listed games on entry, every five minutes
while the tab is visible, and when visibility or connectivity returns. Background
tabs may have their timers throttled; closing/navigating away from the hub stops
checks and cancels its pending update work. Returning via browser Back restarts
the hub and checks. Each check fetches the current catalog and stable manifests;
an unchanged release identity does not download game files again. A complete new
release is verified in a private cache before an IndexedDB transaction switches
the active release. Existing game tabs retain their old, version-isolated URLs,
so an update never reloads a running game or mixes its assets. Failed/offline
checks keep the current release and saves; a later check retries. There is no
background-service update promise when the hub is closed, and browser storage
eviction remains possible.

A schema-1 catalog contains `games`, one entry per game, with `id`, `version`,
adult `title`, HTTPS package `url`, exact compressed `size` and `sha256`.
`list` validates the full catalog; `install` downloads to temporary storage,
checks size/hash and catalog/archive identity, validates every inventory entry,
then atomically activates the versioned release using the existing installer.
`update` requires an already installed game and selects the version in the
chosen catalog; it does not guess version ordering or silently choose a catalog.
Previous releases remain available on disk. Bad downloads/archives leave the
active release unchanged. `remove` removes only the named game's package folder;
SDK saves, legacy localStorage and browser profiles are never removed.

HTTPS is required by default. Catalogs are limited to 1 MiB, packages to 128 MiB,
with exact expected size/hash, 20-second request timeouts, 120-second transfer
deadlines, and at most three redirects (no redirect to a file). The explicit
`--developer-local` flag additionally allows file URIs and loopback-only HTTP
for development. It does not allow arbitrary plain-HTTP hosts.

Create an offline example catalog and manage a disposable desktop profile:

```sh
./vm.py build-example
uv run python -m runtime.catalog create "$CUBBY_ARCADE_VM_DIR/line-cutter-0.3.0.game.zip" --output .cache/catalog/catalog.json
uv run python -m runtime.catalog --developer-local list "file://$PWD/.cache/catalog/catalog.json"
uv run python -m runtime.catalog --developer-local --root .cache/desktop-profile/games install "file://$PWD/.cache/catalog/catalog.json" line-cutter
CUBBY_ARCADE_USER_DATA="$PWD/.cache/desktop-profile" npm run desktop:start
# After publishing a newer version into the selected catalog:
uv run python -m runtime.catalog --developer-local --root .cache/desktop-profile/games update "file://$PWD/.cache/catalog/catalog.json" line-cutter
uv run python -m runtime.catalog --root .cache/desktop-profile/games installed
uv run python -m runtime.catalog --root .cache/desktop-profile/games remove line-cutter
```

A fresh desktop starts with an empty Library. Explicit Store or CLI installs
are stored in `<userData>/games`, which is the **entire** game library, including
when empty. Existing installs and saves remain intact; no bundled copies are
imported or used as a fallback. `CUBBY_ARCADE_GAMES_DIR` can explicitly select
another managed directory (create it before launching).
The launcher/core still come from the app export; game bytes come from installed
releases. Close/reopen a library page after management changes to refresh it.
Run management operations serially and close a running game before updating or
removing it. The desktop app does not need Python to play installed games; adult
management currently uses the separate Python CLI.

For a hosted trusted catalog, publish the created archives and catalog together:

```sh
uv run python -m runtime.catalog create path/to/game.game.zip --output .cache/publish/catalog.json --base-url https://your-host.example/games/
uv run python -m runtime.catalog --root path/to/installed-games install https://your-host.example/games/catalog.json line-cutter
```

On the VM, `./vm.py sync` copies the management module without touching games or
saves. Then use `./vm.py ssh 'cd /opt/handheld && sudo python3 -m runtime.catalog list https://your-host.example/games/catalog.json'`, or replace `list` with
`install <catalog-url> <game-id>`, `update ...` or `remove <game-id>`.
The guest defaults to `/var/lib/handheld/games`; restart `handheld-kiosk` or return
to a fresh library page after changes. Existing `./vm.py install-game <archive>`
remains the offline side-loading path for an already downloaded archive.

These are **trusted developer catalogs/packages**. HTTPS and hashes detect
transport/corruption mistakes; they are not publisher authentication or game
isolation. Games still share an origin/profile. Publisher signing, third-party
trust, permissions and publisher onboarding are not provided. Browser and native installation use separate storage adapters with
the same release integrity checks; browser downloads currently require schema-2
file manifests rather than legacy ZIP releases.

### Store registry and stable release manifests

Native installation also accepts **schema-2 file manifests**, without ZIPs:
see [Game-owned releases](docs/game-release-manifest.md) for the contract and
single-release workflow. Schema-1 ZIP releases below remain compatible.

`web.py build` exports both the playable web preview and a hosted registry. The
public root defaults to `https://play.cubbyarcade.com`; override it
with `--base-url https://your-host.example/`. All advertised media, manifests,
and ZIP archives are written into the selected export, not just referenced.

Registry `/catalog` is a JSON array. A game entry contains `id`, adult `title`,
`manifest_url`, `artwork`, optional `attract` (trailer), and `screenshots` (array).
Discovery URLs are absolute HTTPS URLs independent of the installed `/games/`
assets. Browsing never follows the manifest or downloads a game archive.

The stable `/store/<id>/manifest.json` describes the currently offered release:

```json
{
  "schema_version": 1,
  "id": "line-cutter",
  "version": "0.2.0",
  "runtime": "web",
  "entrypoint": "play.html",
  "package": {
    "url": "https://play.cubbyarcade.com/store/line-cutter/0.2.0/line-cutter-0.2.0.game.zip",
    "size": 12345,
    "sha256": "<64 lowercase hexadecimal characters>"
  }
}
```

`size` above is illustrative; generated manifests contain the exact ZIP byte
count and checksum. The ZIP's own `manifest.json` inventories every file and
must match the release's identity, version, runtime, and entrypoint. Release
manifests are bounded to 256 KiB and use the same HTTPS/explicit-local transport
rules as the legacy catalog. This is a trusted-developer web runtime, not an
arbitrary executable installer or cryptographic publisher-authentication scheme.

To add or update a game on the existing generated host:

```sh
uv run python -m runtime.publishing path/to/new-version.game.zip --output .cache/web --base-url https://play.cubbyarcade.com/
```

This command validates before publishing, creates immutable versioned archive
and media files, then atomically replaces that game's stable manifest. Adding
a game adds one registry entry and refreshes the shell's catalog hash. Updating
an existing game preserves the registry bytes, original discovery media URLs,
and every previous version. A conflicting same-version payload is rejected;
use a new version for changed bytes. Cooperating publishers are serialized.
Publication writes **only the selected local static directory**: serve or
deploy it separately; it does not upload to a CDN.
`web.py build` regenerates the preview from its explicit package list; use the
publish command, not a rebuild, to retain previously published versions/games.

The existing management CLI accepts either this registry or the legacy schema-1
inline catalog without breaking old callers:

```sh
uv run python -m runtime.catalog list https://play.cubbyarcade.com/catalog
uv run python -m runtime.catalog --root path/to/games install https://play.cubbyarcade.com/catalog line-cutter
```

Installation/update resolves the stable manifest at the time of the operation.
Game launch accounting, automatic update scheduling, and child-facing
install controls are separate from this publication protocol; publication and
installation themselves are free.

### Library, discovery, and options

The shared hub starts on a **cover grid**, not a detail screen. Pointer hover,
keyboard/controller focus, or tapping a cover opens the actual packaged trailer,
and in the Store a download or uninstall control. The Library shows only the
picture and the shelf. There one press of A (or
one tap) on a cover plays it; Up leaves the shelf for the top row (player, Library,
shopping bag, gear). The library,
shopping-bag discovery tab, and gear options tab use pictures only, and the top row
is the only way between them: shoulders and Select never switch views. Library
games are uninstalled from the Store, where they stay checked and dimmed but selectable.
The desktop Settings power picture quits the hub after pictorial confirmation;
unsupported web/VM hosts do not show it. Accessible names are available to assistive technology.

The static/cloud `/catalog` is a **store registry**, separate from `/library`.
Entries advertise a stable manifest URL and remotely hosted cover, trailer, and
optional screenshots, so discovery does not depend on installing the game.
The VM's local catalog still reflects installed packages. The desktop can browse
the hosted registry and provides pictorial one-button installation through its
native adapter. Uninstalled entries show a download action, then become playable
after installation. Unsupported browser/VM hosts require the adult CLI.

Options use three touch-control modes: automatic detection, always shown, and
hidden. These control the game/title overlays; the hub's own large navigation and
action buttons remain usable with a pointer regardless of that setting. The
keyboard/person pictogram opens a separate **Adult setup** dialog. It captures
physical keys for all nine logical controls, rejects duplicate bindings, and has
explicit Save, Cancel, Reset keys, and Cancel capture actions. Draft edits never
change live controls until saved. Adult text is confined to that dialog.

`--smoke` also exercises the actual rendered hub (grid/hover,
discovery/options, key capture and draft cancellation). It briefly shows and
focuses its window because key capture intentionally cannot run in a hidden,
unfocused window.

The Line Cutter cover is pixel-art key art based on the gameplay trailer's
palette and archery theme, with the LINE CUTTER title; it is not a gameplay
screenshot. The earlier wordless version is preserved as `cover-wordless.png`.


### System-owned game menu

Games do not need a Quit button or SDK to return to the library. Every host
injects `/runtime/core/game-shell.js` into served game HTML **before game
scripts**, leaving installed archives and their checksums unchanged.

- **Keyboard:** Escape opens the wordless menu. Escape again resumes; arrows
  select the play/resume or grid/library picture, Enter confirms.
- **Controller:** Select + Start opens the menu (L1 + R1 is also supported).
  Release the shortcut, choose with left/right, A confirms, B resumes.
- **Touch:** the pictorial menu button follows Options → touch visibility.
  It remains outside the game's UI; no reading is required.

SDK games pause while this menu is open, and resume only when dismissed.
Non-SDK games still have blocked keyboard/pointer/controller input and a reliable
route out, but may keep simulating or playing audio behind the menu. This is not
a browser/process-crash recovery mechanism, nor a sandbox against malicious games.
The shared-origin catalog continues to require trusted developer game packages.

### Game frame (3:2 with a 4:3 middle)

Games are 3:2, with everything a player needs inside the 4:3 middle; a game not
yet moved is 4:3. `game-shell.js` decides how every host shows the game's canvas
(`canvas#screen`, or a lone canvas in `<body>`), from the box it is shown in and
the canvas's own width and height:

- a canvas wider than its box, when the box is at least 4:3 and the canvas at
  most 3:2, fills the box's height and loses equal sides, never more than its
  4:3 middle. A 3:2 game on the old 640x480 Buddy looks like a 4:3 game today.
- anything else keeps the game's own fit: a 3:2 game fills the new 720x480
  Buddy whole, and a 4:3 game is pillarboxed there at full height.

The canvas is never stretched (`object-fit: contain` backs that up), and the
game's own `image-rendering` is kept. The host-owned stylesheet outranks the
game's sizing, including a whole-number `fit()` width, without touching game
bytes. Unit cases: `tests/game_frame.cjs`; real layout and screenshots on both
panels: `tests/browser_game_frame.py [--shots DIR]`.

### Cloud-backed desktop launcher

The desktop executable is a thin, sandboxed shell. On launch it requests
`https://play.cubbyarcade.com/hub-manifest.json`, downloads the small
launcher UI/core snapshot (with a fallback catalog), verifies its size/hash
inventory, and caches it coherently before opening the hub. Rebuilding/publishing the web export is
all that is needed to deliver launcher/store UI changes on the next app launch.
There is no binary self-updater, update menu, mid-game reload, or restart loop.

The internal `hub://app` origin remains stable, preserving browser preferences,
favorites, and legacy localStorage. `/library`, `/games/`, and native SDK saves
remain local. Shell refreshes do not download or update game packages. Independently,
the shared hub checks installed games' stable manifests on hub entry and every five
minutes in the hub; the host downloads updates in the background and activates them
only while in the hub.
Installed-game previews work offline; store media for uninstalled games requires
connectivity. A failed or incompatible refresh retains the last verified cached
shell; first-run offline falls back to the bundled shell. Startup network work
has a five-second deadline per shell/catalog refresh. The current shell code stays
fixed for that process, but discovery does not: the hub polls `/catalog` every
five minutes and catches up when it becomes visible or comes back online.
Desktop discovery uses a separate bounded, validated last-known-good cache; it
never modifies the hash-verified launcher snapshot. The native installer and
Store share the refreshed offers. Browser discovery keeps its existing validated
offline cache; the handheld refreshes its cached catalog in the background every
five minutes while idle. Invalid responses or an unavailable network keep the
last valid catalog, and removing an offer never uninstalls a game or deletes saves.

To add, change, or remove offers, edit `hosting/catalog.yaml` and deploy the static
web export. Catalog-only deployments require no product-version bump, executable
release, launcher restart, or adult update action. Existing desktop executables
and handheld app builds need a one-time host update to acquire this independent
polling behavior; subsequent catalog changes are data-only.

The HTTPS cloud host is trusted to supply launcher JavaScript, but never gets
Node access or arbitrary filesystem/native bridge access. `bridge_version: 1`
is the compatibility gate; future native-runtime changes still require a new
executable. The default browser preview/catalog host is
https://play.cubbyarcade.com.
`CUBBY_ARCADE_CLOUD_ORIGIN` can select another HTTPS root for adult deployment/testing.
For the built-executable offline smoke only, `CUBBY_ARCADE_SMOKE_OFFLINE=1` simulates a
network failure while keeping the same origin/profile and cache.

### Desktop downloads and automatic game updates

The desktop bridge exposes installation only to the main launcher frame. A Store
entry with a release manifest gets a pictorial download control; downloading
shows progress and disables duplicate requests, and an interrupted download shows
a retry picture. Installed games appear in Library and retain offline play.
Unsupported browser/VM hosts do not pretend to install packages.

The native host resolves the selected ID from its validated catalog, fetches its
HTTPS release manifest and archive, verifies compressed size/SHA-256 and every
inventory file, and rejects unsupported runtimes, identity mismatches, ZIP path
traversal, duplicate/unlisted files, directories, symlinks, and oversized content.
It requires no system Python. A pristine desktop starts with an empty Library.
Only an explicit Store install adds a game; launchers never import bundled games.
Existing disk installs and separate saves remain authoritative and are not deleted.

Every hub entry, and every five minutes in the hub, the shared hub
(`runtime/core/hub.js`) checks installed games' stable manifest URLs in the
background. This is the same code on desktop, browser and handheld; a host only has
to be able to install. Downloads may finish during gameplay, but activation waits
until the host has returned to the hub. Previous releases and separate saves are
retained; failed or offline checks leave the current game playable. Downloads
and updates are free. Native capabilities are optional, so the shared
shell remains compatible with bridge-version-1 hosts that lack installation.

Run the native archive regressions with:

```sh
node --test tests/desktop_installer.cjs
```

The self-terminating `--install-smoke` option additionally accepts an isolated
`CUBBY_ARCADE_USER_DATA`, a freshly generated `CUBBY_ARCADE_SMOKE_SITE`, and
`CUBBY_ARCADE_SMOKE_INSTALL_DIR` containing `demo-1.zip` and `demo-2.zip` fixture packages
(ID `demo`, entrypoint `index.html`). It exercises the real Electron IPC and UI
with HTTPS fetch fixtures, without running a server. `CUBBY_ARCADE_SMOKE_DIR` captures
retry/progress/installed/mobile screenshots. Keep fixture profiles separate from
real player profiles; this smoke installs its demo and stages updates.

### Desktop play is unlimited

Desktop game launches are free and unlimited. The hub has no token counter,
one-token Play decoration, exhausted-budget gate, or adult test-token refill.
The native launcher still validates installed game entrypoints, shares duplicate
activation, rejects game-frame launch IPC, and preserves session and save scope.
Downloads, updates, profiles, and saved progress are unchanged.

Install a newly built desktop executable to remove the native token requirement;
a cloud hub refresh alone cannot change an older executable's native budget.
Existing `account.json` files are ignored and left untouched, including empty or
corrupt accounts. No profile reset, balance migration, or token refill is needed.
The shared hub no longer knows about tokens at all, so an executable that old can
still refuse a launch but the hub cannot show or refill its budget.

Run native launcher tests with `node --test tests/desktop_launch.cjs`. The isolated
`--free-play-smoke` mode uses the checked-in historical Line Cutter ZIP through
the verified installer, without a server or network access. It checks the real
hub UI, more than ten launches with both zero and corrupt legacy accounts,
duplicate activation, missing games, resume/reload, encoded direct navigation,
save scope, and game-frame IPC rejection. Use a fresh `CUBBY_ARCADE_USER_DATA`,
`CUBBY_ARCADE_SMOKE_SITE` pointing to a newly generated export, and optionally
`CUBBY_ARCADE_SMOKE_DIR` for screenshots. Never use smoke modes with a real player
profile.

To publish a game release to a local directory served by the configured HTTPS host:

```sh
uv run python -m runtime.publishing new-release.game.zip --output .cache/web --base-url https://play.cubbyarcade.com/
```

Installed games on every host check their stable manifest on hub entry, download
updates in the background, and activate only outside gameplay. Publishing game
updates is independent of rebuilding the desktop. This command writes the
selected local served directory; it is not a remote uploader. An explicit
`web.py build` replaces its generated export, so include all desired packages
when rebuilding or use the incremental publishing command above.

Versioning uses SemVer: new backward-compatible product/distribution capabilities
are minor releases; fixes are patches; breaking runtime or install contracts
require a major release. Game package versions are immutable.

For game-owned, ZIP-free releases, see [the standalone manifest generator and
single release workflow](docs/game-release-manifest.md#generate-in-the-games-repository).
The desktop and adult catalog CLI accept schema-2 per-file manifests while
retaining compatibility with existing ZIP releases.


### Separate marketing and interactive sites

`https://play.cubbyarcade.com/` is a **Render Static Site** built from this repository.
`https://cubbyarcade.com/` is not: it is the separate Ploy site (its own repository,
published with the `ploy` tool), and `website/` here no longer serves it.

- `https://cubbyarcade.com/` and `https://www.cubbyarcade.com/` contain marketing,
  waitlist signup and download links only.
- `https://play.cubbyarcade.com/` opens the wordless Cubby Buddy browser demo.
  All technical documentation lives under `/docs/` there, with the standalone
  manifest generator at `/tools/cubby_manifest.py`. The native launcher,
  catalogs, retained packages, and phone companion (`/parents/`) also live there.
- Keep legacy `cubby.david.app` attached to the interactive service, with its
  CNAME targeting that service. Existing installed clients fetch feeds from
  that origin and **reject redirected feeds**; a redirect is not compatibility.
  New client defaults use `https://play.cubbyarcade.com/catalog` and `/beta/catalog`.
  Existing saved feed settings, cached catalogs and installed-game source pins
  retain their original URLs; no custom or legacy feed is silently rewritten.

Build/publish settings (Python runs only at build time):

```sh
# Marketing service: publish .cache/marketing
python3 -m pip install -r requirements.txt && python3 hosting/build.py --surface marketing
# Interactive service: publish .cache/play
python3 -m pip install -r requirements.txt && python3 hosting/build.py --surface play
# Local equivalents:
uv run python hosting/build.py --surface marketing
uv run python hosting/build.py --surface play
```

The marketing build does not fetch games or export the native runtime, catalogs,
technical docs, tools, phone companion, or play page. The interactive export
contains no waitlist page/scripts or marketing SDK; its root is the same photo
wrapper as `/site/play.html`, embedding `/native/index.html` on the same origin.
The native inventory still hashes the native shell as `/index.html`; never
replace those inventory bytes with the root wrapper. The browser worker caches
both root aliases and `/play` aliases for offline use on the interactive origin.
New browsers have separate origin storage; previous browser saves do not migrate
automatically across domains. Installed desktop/device storage is unchanged.

Configure the play service with these **rewrites**, before any catch-all:

- `/play` and `/play/` → `/site/play.html`.
- Preserve any existing game-owned phone-companion rewrites (for example
  `/parents/good-bribes-only/*`) with their existing destinations.
- Physical `/`, `/index.html`, `/native/index.html`, `/parents/`, `/docs/*`,
  `/tools/*`, `/runtime/*`, `/store/*`, `/catalog`, `/beta/catalog`, `/library`,
  `/version.json`, `/hub-manifest.json`, and `/cubby-worker.js` serve directly.

On the marketing service, use **301 redirects** to `https://play.cubbyarcade.com`
for the following exact routes/prefixes. Preserve query strings and wildcard
suffixes, and verify those properties on the deployed provider:

- Before `/parents/*`, serve `/parents/worker.js` directly from the marketing
  export (an exact rewrite to `/cubby-worker.js` exempts it from the wildcard
  redirect; both files contain the same retirement script).
  This retirement script and `/cubby-worker.js` require `Cache-Control: no-cache`;
  neither may redirect cross-origin.
- `/play` and `/play/` → `https://play.cubbyarcade.com/`.
- `/site/play.html` → `https://play.cubbyarcade.com/`.
- `/docs/*`, `/tools/*`, `/native/*`, `/runtime/*`, `/parents/*`, `/store/*`,
  `/beta/*`, and `/games/*` → the same path on the play origin.
- `/catalog`, `/library`, `/version.json`, `/hub-manifest.json` → the same path
  on the play origin.

Do not retain an old `/play` rewrite or a broad SPA fallback on marketing.
The marketing export includes minimal retirement scripts at `/cubby-worker.js`
and `/parents/worker.js`. Serve them directly, never redirect them cross-origin,
with `Cache-Control: no-cache`. Each unregisters its old worker and refreshes
scoped windows onto the network routes,
and leaves caches, installed games and saved data untouched. Cutover verification
must include an existing browser profile as well as a fresh profile. An offline
profile cannot receive retirement until it reconnects.

Both services track `main` with auto-deploy **On Commit** after integration.
During rollout the default `python3 hosting/build.py` remains the legacy combined
export at `.cache/web`, so an existing service is not silently cut over before
its domains and redirects are configured. The repository is not a Render
Blueprint; manage the service settings through the Render API/dashboard.
Website deployments do not require a platform version bump; platform release
gates remain in [Cubby releases](docs/releases.md).

On the interactive service, preserve existing CORS, JSON and cache headers:

- On `/*`, `Access-Control-Allow-Origin: *` and
  `X-Content-Type-Options: nosniff`.
- On `/catalog`, `/beta/catalog`, `/library`, `/hub-manifest.json`,
  `Content-Type: application/json; charset=utf-8`.
- Mutable root aliases, `/play`, `/play/`, `/native/*`, `/runtime/*`, `/site/*`,
  `/docs/*`, `/tools/*`, `/catalog`, `/beta/catalog`, `/library`,
  `/hub-manifest.json`, `/version.json`, and `/cubby-worker.js` use
  `Cache-Control: public, max-age=0, must-revalidate, no-transform`.
- Apply the mutable cache policy separately to stable `/store/<game>/manifest.json`
  endpoints. Retained versioned `/store/<game>/<version>/*` artifacts use
  `Cache-Control: public, max-age=31536000, immutable, no-transform`.
  Never apply a blanket cache override or cache stable manifests as immutable.

New exports advertise Line Cutter's independent stable manifest:
`https://linecutter.david.app/store/line-cutter/manifest.json`. The previous Cubby
stable URL `/store/line-cutter/manifest.json` is a compatibility snapshot generated
at Cubby build time. The build downloads bounded metadata, validates identity and
integrity fields, resolves relative paths against the final publisher URL, and
fails if that metadata cannot be safely exported. This legacy endpoint refreshes
only when Cubby is deployed; it is not a live proxy. Current catalogs point at the
game-owned stable URLs directly, so normal game updates still need no Cubby build.
Former versioned ZIP/media URLs stay byte-identical. Little Camp is unlisted.
No private forwarding map is generated or required.

Line Cutter 0.3.0 is retained as a historical hosted ZIP, not
a requirement for new releases. New game-owned releases use the ZIP-free schema-2
file manifest and single GitHub-release workflow documented above.
That seed lock does not pin the updater: future Line Cutter releases need no new
ZIP, `games.lock.json` edit, or Cubby release.

`web.py build` exports a shell-only fallback with the reviewed pointers in
`hosting/catalog.yaml` (parsed with `yaml.safe_load` and registry validation; generated
`/catalog` remains JSON): no payload download, no `games/`, no Store archives in
the desktop bundle, and `library` is always empty. Explicit package arguments
publish those packages to Store routes only; they never preinstall them. Browser
previews show discovery metadata; installation requires a capable native host.
Native game updates resolve the publisher manifest independently on hub entry
and activate outside gameplay. Updating Line Cutter does not require a Cubby
launcher release. Existing game IDs, origins and storage keys are unchanged.

Trail Mix owns its schema-2 releases at `https://trailmix.david.app`.
The Store follows its stable `/arcade/manifest.json` pointer and uses
`/discovery/cover.png` and `/discovery/trailer.webm` for discovery media.
The publisher manifest selects immutable versioned files; Cubby neither embeds
nor pins a Trail Mix payload. Future game releases need no launcher release.
`hosting/releases.json` retains only previously published historical archives.
Never rebuild or edit game bytes inside the launcher repository.

Build dependencies are pinned in `pyproject.toml` / `uv.lock`. Regenerate Render’s
`requirements.txt` with `uv export --locked --no-dev --no-hashes --no-emit-project --output-file requirements.txt`.
Production serving is Render Static Site CDN delivery; no Python is running there.

### Uninstalling installed games

Native game previews include a separate trash control. It opens a picture-only
confirmation showing that game's cover. Cancel is initially selected; Back/Escape
also cancels. Removing a game deletes its managed downloaded releases, not saves,
favorites or settings. The Store offers it for installation again, and
reinstallation picks up the retained saves. Removal is unavailable during a launch,
an install/update, or gameplay. Discovery-only web and older native bridges do not
show an unsupported uninstall control.

An isolated offline native smoke uses the checked-in historical test package and
checks cancellation/default focus/repeat protection, failure/retry, actual IPC
removal and reinstall, save retention, and game-frame rejection:

```bash
uv run python web.py build --output /tmp/cubby-uninstall-site
CUBBY_ARCADE_USER_DATA="$(mktemp -d /tmp/cubby-uninstall-profile-XXXXXX)" \
  CUBBY_ARCADE_SMOKE_SITE=/tmp/cubby-uninstall-site \
  CUBBY_ARCADE_SMOKE_DIR=/tmp/cubby-uninstall-evidence \
  ./node_modules/.bin/electron . --uninstall-smoke --ozone-platform=x11 --disable-gpu
```

Never run smoke modes against a real player profile. The smoke captures desktop and
narrow confirmation screenshots plus a JSON report in `CUBBY_ARCADE_SMOKE_DIR`.

For a packaged `--uninstall-smoke` run, set
`CUBBY_ARCADE_SMOKE_UNINSTALL_PACKAGE` to the absolute path of the historical
`hosting/releases/line-cutter/0.2.1/line-cutter-0.2.1.game.zip` fixture. The desktop
distribution does not contain that game archive.
