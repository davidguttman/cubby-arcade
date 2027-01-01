# Preserving handheld browsing performance

Library and Store share `runtime/core/hub.js` and `hub.css`. Changes to the
shared hub must retain the following safeguards unless a real RG353V comparison
justifies replacing them:

- Selection uses cached shelf geometry and updates only the previous/new cards
  and their circular copies. Do not add steady-selection layout reads, full
  shelf scans, or markup serialization.
- Reuse the preview shell, poster and applicable action controls. Actions must
  resolve the current game, not a stale captured selection.
- On RG353V, artwork and actions update immediately; trailer construction and
  playback wait until browsing settles (currently 280ms, beyond controller repeat).
  Cancel pending work on navigation, launch and disposal. Retired video elements
  must release their decoder and ignore delayed playback/frame events.
- Use thumbnail/hero/trailer media variants with original-media fallback. Keep
  the verified offline media cache separate from immutable signed game packages.
- A picture that has not arrived is one static inline SVG chosen by `data-art` (`hub.js` `artState`): no
  extra elements, no blur, and on the handheld no animation or fade. A reused picture only switches to it
  after 160ms, so browsing fetched covers repaints nothing extra. `tests/browser_image_loading.py` checks this
  in a browser; it has not been A/B measured on hardware.
- Handheld cards use a solid gold selection ring, not blurred shadows. Keep
  the blurred backdrop hidden, card effects non-interpolated, and idle decorative
  animations disabled. 0.53.0 intentionally also removes shelf card transitions;
  preserving older motion is not a performance requirement.

## Regression gates

CI runs these functional guards against the exact source being built:

```sh
node --test tests/hub_views.cjs
uv run python -m unittest discover -s tests -p test_media_cache.py -v
uv run --with playwright==1.65.2 python -m playwright install --with-deps chromium
uv run --script tests/browser_hub_performance.py --verify-guards
```

`hub_views.cjs` checks hot-path operation counts, preview reuse, delayed allocation,
media fallback and video retirement. `test_media_cache.py` checks cache integrity,
offline reuse, bounded downloads and preservation of signed game files.
`browser_hub_performance.py` loads the real shared hub/CSS without a server and
checks computed styles in Library and Store at 640×480, including selected,
focused and idle original/copy cards. In-memory late CSS overrides prove the
guards reject blurred shadows, shadow transitions, visible backdrop and idle
animation regressions. Local runs may pass `--browser-executable /path/to/chromium`.

## Hardware evidence and limits

The optimization releases were measured using synthetic navigation on a physical
RG353V, not physical button-to-pixel instrumentation:

- 0.51.0 / PR #43 (`d173e56`): smaller media and offline derivatives; media sizing
  alone did not materially improve selection-handler time.
- 0.51.1 / PR #44 (`fd776fa`): shelf caching/preview reuse, eight runs and 192
  selections against exact 0.51.0. Median selection work was 21–22ms → 18–20ms;
  input-to-next-animation-frame scheduling was 32–33ms → 19–21ms. Stalls remained.
- 0.52.1 / PR #45 (`df41e9f`): deferred video construction removed intermediate
  allocations but did not demonstrate a responsiveness gain on its own. Separate
  paint experiments against `68be483` used 20 runs and 480 selections with identical
  games/media. Simpler shadows reduced >50ms stalls roughly 58% in Library and
  70% in Store while retaining motion and rounded corners. Worst frames still
  reached about 120ms. Variants were tested separately, not as a combined result.
- `lean-sp` (`hub.js` `d2595c6c` vs exact baseline `82ff45d`):
  12 counterbalanced `ABBA×3` runs (6 A + 6 B, 576 total selections: 144 Library
  and 144 Store selections per variant, plus 12 cold Trail Mix 0.23.4 launches,
  paired Owl the Way Home 0.18.3 cached-`/media/` launches, and Word Wand 0.5.1
  no-`/media/` launch) on a physical RG353V (`cog --platform=gtk4` at 640×480 on
  Mali `kbase`, identical 7-game Library, 10-offer cached Store, and 35-file
  `/media/` inventory via private-namespace `overlayfs` at matched 63.9–67.5°C
  start → 81.1–83.3°C end). Cold session startup (`systemd-run` → `cubby-ui-ready`)
  improved **8.12s → 5.85s** median (-27.9%; online unmodified **7.90s → 5.56s**,
  -29.7%), all 7 covers decoded **1,754.5ms → 862.5ms** (`139 → 94` HTTP requests),
  cold first-selection frame gap **129.5ms → 39.5ms** (cold `<4.8s` `<video>`
  spinup suppressed while settled `360×240` WebM trailers decoded cleanly at
  `readyState=4` with 0 video errors). Steady-state post-boot browsing did **not**
  materially change: Library handler median 17ms → 14ms (p95 50ms → 48ms),
  input-to-rAF median 27.5ms → 38.0ms (p95 78ms → 81ms), frame interval median
  17ms → 17ms (p95 109ms → 133ms), >50ms stalls 9.40/s → 8.86/s, worst frame
  median 209.0ms → 216.0ms (max 214ms vs 235ms, driven on both variants by offline
  hero-cover `/media/` → `/games/` fallbacks on three installs whose hero
  derivatives were uncached); Store handler median 19ms → 18ms (p95 26ms → 25ms),
  input-to-rAF median 24ms → 23ms (p95 77ms → 58ms), frame interval median
  31ms → 26ms (p95 117ms → 107ms), >50ms stalls 9.48/s → 9.38/s, worst frame
  median 160.5ms → 161.0ms (max 169ms vs 167ms), with 0 burst `<video>`
  allocations during 190ms repeat bursts. Hardware testing caught two launch-splash
  failure modes when `/media/` hero art was uncached offline: `c7a9273` passed an
  uncached `/media/` URL (404 dark `#1a1420` splash), and falling back directly to
  `/games/trail-mix/cover.png` (`1.81 MB` PNG under `Cache-Control: no-store`)
  queued behind Trail Mix's synchronous `<script>` parse/execution and left
  `#cubby-splash` blank dark `#1a1420` until `3,351ms` (`278ms` before splash
  removal). Reusing an already-loaded `/media/` stage URL directly (zero canvas
  encode: Owl the Way Home **101ms → 11ms** click, **633ms → 256ms** `dom0`,
  `454ms` splash paint, **7,329ms → 2,687ms** `#cubby-splash` removal) while
  encoding a compact `480×320` JPEG data URL when stage fell back to a decoded
  package `cover.png` improved cold Trail Mix launch across the 12-run `ABBA×3`
  pass (**209.5ms → 103.0ms** click, **851.0ms → 532.0ms** `dom0`, **606.0ms**
  splash cover paint vs `3,351.0ms` raw PNG / `870.5ms` baseline, and
  **5,161.5ms → 3,759.5ms** `#cubby-splash` removal, -1.40s / -27.2%; Word Wand
  `78ms` click, `333ms` splash paint, `1,537ms` splash removal). Live
  `boot-screen.py` `640×480` `/flash` art (`132` stars), `fb0` sysfs geometry,
  RK3566 SP-clock refusal, and Sway `zwlr_layer_shell_v1` Wayland overlay were
  also verified on the RG353V, and the normal 0.65.2 launcher was restored with
  zero disk mutation during trials, all 99 `current` signed release entries,
  durable `localStorage` SHA-256, `ondemand`/`simple_ondemand` governors,
  read-only `/flash`, zero coredumps, and `/tmp` cleanup verified.
- `san/simpler-hub` (`6149812` vs exact `3d87e8b`, 0.71.1; Library without star, Play and Back):
  16 counterbalanced runs (8 A + 8 B in two `ABBABAAB` batches, 768 selections) on a
  physical RG353V, same 7-game Library, cached Store and media, starting at
  42.5–56.11°C. Library >50ms stalls fell **4.85/s → 1.49/s** median with no
  overlap between variants; frame interval p95 57ms → 44ms. Library handler median
  (15ms), input-to-rAF median (18ms → 17ms) and worst frame (median 125.0ms → 118.0ms,
  max 145ms → 136ms) did not materially change. Store stalls did not improve
  (9.32/s → 9.43/s). Startup 5.78s → 5.68s; Trail Mix splash removal 3687.0ms → 3843.0ms,
  within noise (launch cover decode was late in 2 of 8 A runs and 3 of 8 B runs).
  No Library media errors or burst `<video>` allocations. The normal launcher, release files and
  durable `localStorage` were verified unchanged afterwards; the only file touched
  during trials was SQLite's `-shm` index.

- `david-brand` (pixel look, `69f5e31`+phone page, vs exact `5251eba`, 0.81.0), on a physical **RG34XX-SP**, not an
  RG353V: 8 counterbalanced runs (`ABBABAAB`), both run from a scratch folder in a private mount namespace with a
  copy-on-write state, 6-game Library and 18-game Store, starting at 46.4–47.9°C. Presses were written to the unit's own gamepad
  device, 60 per view at 190ms. Medians (A → B): Library 39.8 → 60.0 fps, >50ms stalls 6.38/s → 0.17/s, frame interval
  p95 58ms → 28ms, worst frame 147ms → 98ms; Store 26.9 → 47.0 fps, stalls 6.17/s → 1.92/s, p95 135ms → 46ms, worst 238ms → 218ms.
  No overlap between variants in fps or stalls, and no video errors. Presses that moved the selection: Library 60 of 60 for
  both; Store 49 → 60. Startup to `cubby-ui-ready` did not change (4.24s → 4.28s; one B run took 8.9s, unexplained).
  The boot screen's 120 stars first cost 5.3s of CPU in 12s against 1.4s before. Drawing at 20 a second rather than at
  the compositor's pace, and working out each colour once, brought that to 3.4s, most of it in the first seconds; its effect on a
  real cold boot was not measured. An RG353V has not been measured: David
  released on the SP result (January 2027), since the SP is what customers have.

Functional guards do **not** prove frame rate, latency, decoder support or thermal
behavior. For changes to selection work, media lifecycle/sizing, shelf effects or
layout, repeat an alternating RG353V A/B using exact source hashes and identical
game/media inventories. Record frame intervals, >50ms stalls per second, worst
frames, media errors and thermal conditions; report negative results too. Restore
the normal launcher and verify signed files and temporary-server cleanup afterward.
Chromium/desktop/VM results must not be presented as RG353V performance evidence.

## A fresh web process, out of sight (RG34XXSP)

Cubby replaces WebKit's web process once it has grown past `WEB_LIMIT` (`rocknix/server.py`).
Doing that as a game was left froze the game's last picture, then showed plain white, for
3.1 and 5.8 s (two restarts measured on a 1 GB unit running 0.82.0). Now the shelf comes up
first. `rocknix/bridge.js` asks for the fresh start once the plain library shelf has had no
press for 2 s, and the bundled Cog module keeps the shelf's picture up until the new page
posts `/api/ui-ready`, plus half a second for its artwork (10 s at most). Measured on the same unit: shelf back in
0.5-1.3 s and no white picture in any sample, at the real limit and with it lowered so every
exit restarted. Until the fresh page has painted, about 1.7 s, the unit takes no presses. The RG353V's GTK4 Cog cannot
hold a picture, so it keeps the old behaviour.
