# Cubby Arcade project rules

## Audience: pre-literate children

- Child-facing UI defaults to **no words**: launcher, library/store discovery,
  prompts, instructions, status, errors, and games.
- Any proposed visible word requires a specific, compelling justification for
  why pictures, animation, sound, or demonstrated actions cannot do the job.
  It must be short, simple, and phonetic. Never require reading to proceed.
- A physical button glyph may identify the matching control; it must not become
  a written instruction or the only way to understand the action.
- A player's own name is the one sanctioned word in child-facing UI: children
  recognize their own names early, so it shows under their face in the
  player picker and beside it on the hub. A face always comes with it, and
  nothing else may require reading. Typing a name shows the keyboard's letters.
- Players: a fresh Cubby has one player, "Cubby", wearing Cubby, the winking console in the
  logo's spot. A child adds themselves from that chip with + (no adult question):
  the first + turns Cubby into them in place, keeping its saves; later ones add
  players. Renaming, re-picturing and removing stay behind the gear tab; removing
  the last player returns a fresh Cubby. The rules live in `runtime/core/profiles.js`.
- Setup and management may use text only in an explicitly separate adult flow.
- Line Cutter is an unchanged technical test payload, **not** the intended
  audience, game design, art direction, or UX template. Its text is not precedent.

## Controller ownership — invariant

- Cubby owns the on-screen controller, just like a USB/gamepad input device.
- OSD layout, visibility, lifecycle and key-binding policy live in the host/input layer, never in a game package. Games consume standard controller input.
- Do not vendor OSD changes into games or release games to update the controller. Preserve immutable game bytes; legacy bundled overlays are suppressed at host delivery.

## One core — invariant

- Every host (desktop, browser, handheld) mounts the same hub in `runtime/core`. Behavior belongs there. A host only does what its platform forces it to: file or cache access, and when a version may safely switch. Never give one host its own copy of a behavior.
- Game updates are the worked example. `runtime/core/hub.js` alone decides when games update and which ones; hosts never schedule. A host supplies `install`, and that alone gets it updates (`platform.update` falls back to it). `tests/game_updates.cjs` runs each host's real bridge through the shared code, so add any new host there.

## One game per feed and id — invariant

- An installed game is its feed and its id, never its id alone. `runtime/core/game-feeds.js` works out what this Cubby calls it (its install key: the plain id for the feed that owns that name here, otherwise the id, `~` and a mark of the feed's address) and hands that to hosts. The hub's `id` is always that key; `game` is the game's own id.
- A host stores, serves and keeps saves under the key and never works one out. It checks the release inside is the game the key names (`gameOf`, `game_of`). Game pages still see their plain id (`link.js`), and a copy's page gets its own storage inside the player's (`profiles.js`).
- Plain names stay in the feed state's `sources`, exactly as every earlier Cubby wrote them; copies live in `copies` and grandfathered names in `claims`, which an earlier Cubby ignores. Don't put a key with `~` anywhere an earlier Cubby validates: a handheld must read its feeds after a rollback.
- Anything already installed keeps its plain name, through an uninstall too. Never rename an install: its saves are found by that name.
- `tests/feed_hosts.cjs` and `tests/test_rocknix_game_updates.py` run every host's real install code with the same game from two feeds. Add a new host there.

## Adult settings and notices

- Always order settings by importance and frequency: everyday settings first,
  one-time setup and advanced features later, and
  exit/restart/power actions last. Device pages start with Wi-Fi, updates, Players,
  then game feeds; other hosts start with Players (when supported), then feeds.
  Game feeds are a main feature, never an advanced one.
  Keep visual, DOM, and default-focus order aligned. New settings must be placed
  intentionally in this hierarchy, never prepended simply because they are new.
- The phone page is the exception: a family's own game feeds come first there, because adding them is what most
  parents open it for.
- After the math check, settings are for parents: pair each menu icon with a
  visible label. Put diagnostics, controller setup and game saves under
  **Advanced**. Keep the child-facing top row picture-only.
- The hub's gear tab is the only settings screen, on every host, and it shows the math question until answered. Leaving the tab locks it again; returning from a worded page does not. On the device, add a page by listing it in `settings` in `rocknix/bridge.js`. Never add a second entry point or skip the question.
- A paired phone may change settings that already sit behind the question, so an adult can paste instead of typing with a controller: game feeds today. They travel on `link.settings` and only the hub applies them; see `docs/companion-app.md`. Never give a game or its companion a way onto that line.
- A Cubby has a name of its own, set from a paired phone (`platform.setDeviceName`, told on every announcement by `link.js`). Don't add per-phone or per-host names beside it. On the handheld the name and serial show on the updates page; to reach plugged-in units by name use `rocknix/devices.py` (`docs/rg353v-management.md`), never a bare USB address: every unit has the same one.
- To flag something an adult should act on, use the shimmer: the `has-notice` class on a button (`runtime/core/hub.css`). Things look normal and a glint of light sweeps across them. No dots, badges, or color changes.
- The update notice is wired through `updateAttention` in `rocknix/bridge.js` and `update_attention()` in `rocknix/server.py`; `notice: true` on a `settings` entry marks its tile. `check_for_update()` runs in the background, and only from idle or a past failure.
- A signed update can replace everything Cubby owns under `/storage/cubby`: app, Cog, runtime, coordinator (`rocknix/updates.py`), device files (`rocknix/device/`) and trust. Don't work around the update path or present it as a limit; see `docs/rg353v-updates.md`.
- `rocknix/device/guard.py` runs outside every release and is what rolls back a bad one. Keep it small and stdlib-only, and keep every older coordinator able to read what newer ones leave behind (`tests/test_update_everything.py` runs the 0.11.0 baseline).
- Legacy `app.zip` still only carries what `app_path()` allows, because the baseline coordinator refuses anything else. A device on that coordinator bridges with the files under `runtime/native/rg353v/`, so that release must keep working on the baseline runtime.
- Releasing: bump `package.json` and `package-lock.json`, then push `main` (see `docs/releases.md`). That only publishes; a device installs it from the updates tile.

## Handheld performance

- Preserve the browsing performance invariants and functional regression guards in
  [docs/performance.md](docs/performance.md).
- Changes to selection hot paths, rendering effects, layout, or media lifecycle
  and sizing require an actual RG353V A/B comparison against exact source with
  identical games/media. Desktop/browser/VM checks do not establish hardware
  performance; record negative results and restoration/cleanup evidence too.

## RG34XXSP sale images

- All RG34XXSP sale units use the **`2,000 MiB` `256 KiB` startup-sorted lean `SYSTEM`** (`h700-lean-bench-v2-256k`, built via `python -m rocknix.lean_system --layout 256k-sorted`, passed to `rocknix/production_image.py --lean-system`, verified with `--lean-bench`) paired with the **unpacked pinned WPE runtime** (do not pass `--squashfs-runtime` until a trimmed LLVM-free runtime is audited) and the latest published `main` release (`0.70.0+`).
- Do **not** ask whether to use stock `8,208 MiB` `SYSTEM` vs `h700-lean-bench-v2-256k` or treat `h700-lean-bench-v2-256k` as a blocker for customer handoff — it is the approved standard for RG34XXSP sale cards. Still verify each unit's exact `DDR3`/`DDR4` (`--stock-boot-prefix`) and `--panel` (`standard`/`v2`) explicitly.

## Scope

This repo owns the Linux/OS integration, launcher, development VM, and future
catalog/download/install infrastructure. Games are separate dependencies.
This repository is public and holds only Cubby itself: never add games, box wraps,
stickers, store artwork, or marketing pages (cubbyarcade.com is a separate Ploy site). Each game has its own repository; print and store art
goes in the private `cubby-art`. Checks that need a game use `tests/sample_game.py`.
The product name is **Cubby Arcade**; use `cubby-arcade` for project slugs.
Existing package/storage/guest compatibility identifiers are documented in
`MIGRATION.md`; do not break them just to remove an old internal prefix.

Do not claim that VM results prove RG353V performance or hardware support.
Do not flash the QEMU development disk onto a handheld.
