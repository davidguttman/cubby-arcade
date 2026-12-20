# Cubby Arcade on the RG34XXSP: a leaner image and a faster start

**Bench report · December 20, 2026 · Productized on `lean-sp`, nothing published**

The best layered hardware prototype reached a responsive 7-game Library in
**17.01 seconds** (**20.49 seconds** combined with a cold Trail Mix launch into
camp), down from **37.52 seconds** on stock Cubby 0.69.0. On the **unmodified
stock SD card, stock `SYSTEM`, and stock unpacked browser runtime** (no reflash
and no runtime download), the **tracked ~552 KiB OTA candidate** on this branch
reached a responsive 7-game Library in **24.38–25.04 seconds** (**24.49–25.04
seconds** on empty caches; **28.58–29.50 seconds** combined with a cold Trail
Mix camp launch). The separate manufacturing builders produce a **75.6% smaller
2,000 MiB image** in both `1 MiB` and `256 KiB` startup-sorted `SYSTEM` layouts.
We don't need to wait for a new card to ship a major startup improvement to
existing owners.

**My recommendation:** ship the ~552 KiB pure-OTA software update first so
existing owners immediately get the ~12.5–13.1 s cold-boot and game-launch
reduction, qualify the `2,000 MiB` (`256 KiB` startup-sorted `SYSTEM`) image on
spare SD cards across both DRAM/panel variants, and audit a Panfrost-trimmed,
startup-sorted SquashFS runtime update next to close the remaining gap to
**17.01 seconds**. Cutting more Linux startup scripts didn't help.

## What changed for production

The raw image shrank from **8,208 MiB to 2,000 MiB**. We removed unused
emulator packages, shaders, Wine and sync tools. We kept the hardware-specific
boot chain, accelerated graphics, sound, Wi-Fi, lid handling, USB recovery and
the stock rescue launcher. The new layout reserves 16 MiB for boot code,
448 MiB for the boot partition and 1,536 MiB for storage that grows on first boot.

For **100 cards**, that's **1,212.5 GiB less data** to write and read back
once. A previous production card took **9 min 32 s** to write and verify.
At the same throughput, scaling by bytes alone gives **about 2 min 19 s**
for the smaller image. That's an estimate, not a measured production rate.
It excludes handling, expansion, game preload and device checks.

We built LPDDR3/v2 and LPDDR4/standard images and verified their raw bytes,
partitions, filesystems and simulated expansion. **Neither image has been
flashed or booted.** Both have empty Libraries. Memory and panel revision
must be checked independently.

## How we got to 20 seconds

On one offline black LPDDR3/v2 SP, we restarted Linux with seven games and
the same test-generated media and graphics caches. After a card gained focus,
we sent a simulated Right and required the selection to move from Fox
Barrister to Owl the Way Home and survive two more frames. A phone camera
confirmed the visible change. The clock starts at the kernel, **not** the
power button, and stops after a response, **not** when the UI says “ready.”

**Median time to a changed selection, three restarts per configuration:**

- **37.52 s · Stock Cubby 0.69.0.** The control on the installed card.
- **28.56 s · First small update candidate** (`864f36c`). Read browser files
  during the splash, avoid repeated game scans, overlap safe startup work and
  supply a missing media index. This matched comparison saved **8.96 s
  (23.9%)**. Most of the difference showed up between server readiness and
  the first page request: **11.55 → 2.92 s**. One run still paused for over a
  second after input.
- **25.49 s · Experimental graphics package.** Start the managed session
  earlier and use a smaller graphics stack built for the SP's Panfrost GPU.
  The test package was about 5 MB.
- **20.11 s · Later browser prototype.** Start the display and launcher
  earlier, load a compact set of browser files and run Cubby's audio-enabled
  browser directly on Wayland instead of through GTK4. The three runs took
  20.106, 20.618 and 19.997 s. Two more runs on a configured Library with
  empty media and graphics caches took **20.760 and 20.786 s**.

That's **17.41 s less time (46.4%)** than the earlier stock median. This is
a comparison across studies, not the gain from Wayland alone. The camera
measured **35.30 → 17.72 s** from the returning logo, a later start point.

## Follow-up hardware study: 17.01 seconds to Library, 20.49 seconds to playable game

We took the three follow-up bets below onto the same black LPDDR3/v2 SP using
self-removing one-shot units that left the installed 0.69.0 release untouched
and restored stock startup after every trial:

1. **Single-response Hub + eliminated synchronous splash re-encoding**
   ([server.py](../rocknix/server.py), [bridge.js](../rocknix/bridge.js),
   [hub.js](../runtime/core/hub.js), [platform.js](../runtime/core/platform.js),
   [game_shell.py](../runtime/game_shell.py)): inline local CSS/JS and
   `CubbyBootstrap` (`library`, `catalog`, `status`, `feeds`) into `GET /`,
   enable HTTP/1.1 keep-alive with `TCP_NODELAY`, pass `/media/` cover URLs
   directly to the game splash instead of software-encoding a `720×480` canvas
   to JPEG (`dom0` **470 → 29–34 ms**), skip offline background update probes
   and redundant feed writes, and defer initial cold-boot trailer startup
   (`4.8 s`) so GStreamer does not stall first focus or immediate game launch.
   This cut `GET /` → confirmed selection response from **3.285 s median to
   1.430 s median** (`maxGap` **1,097 → 293 ms**, post-input `gapAfter`
   **279 → 18 ms**).
2. **Lazy cold-boot host imports and deferred maintenance**
   ([updates.py](../rocknix/updates.py), [network.py](../rocknix/network.py),
   [power.py](../rocknix/device/power.py), [chroot-run.sh](../rocknix/device/chroot-run.sh),
   [session.sh](../rocknix/session.sh)): defer non-boot stdlib imports (`urllib`,
   `http`, `zipfile`, `argparse`, `ipaddress`) and post-boot housekeeping
   threads so the supervised launcher reaches `session.sh` ~2.9 s earlier and
   starts the `/health` probe while waiting for Wayland.
3. **256 KiB SquashFS host/Python overlays, overlapped Cog launch, and locked
   boot clocks** (bench layer): mounting read-only `256 KiB`-block Zstd packs
   for the host Sway/Mesa/Python closure (`21.16 MiB`) and chroot Python 3.13
   stdlib (`7.63 MiB`) in the trial's private mount namespace cut `Wayland
   ready` from **13.50 s to 10.01 s median** (`9.77 s` best). Starting
   `cog --platform=wl` (`cog-owned.so`) at `Wayland ready` while keeping the
   CPU/GPU on `performance` (`1,416 / 648 MHz`) during boot moved `GET /` from
   **16.95 s to 15.60 s median**.

**Matched cold-reboot hardware results (kernel `0.000 s` start, 7 games, Trail Mix 0.23.5 playable in `bear0` camp with music running and 200 rendered frames):**

- **17.01 s median (`16.89 s` journal) · Responsive 7-game Library** across
  three matched restarts (`17.009, 17.056, 16.936 s` aligned; `16.890, 16.930,
  16.816 s` journal; **120 ms spread**), down **20.51 s (-54.7%)** from
  **37.52 s** stock 0.69.0 and **3.10 s** below the 20.11 s prototype (`ui-ready`
  median **16.28 s**, all 7 covers shown at **16.42 s**).
- **20.49 s median (`20.88 s` splash reveal) · Cold boot + cold Trail Mix
  launch** across the same three restarts (`3.48, 3.65, 3.54 s` to accepted `A`
  input into `bear0` camp; `3.86, 4.03, 3.94 s` to `#cubby-splash` removal),
  down from **24.01 / 24.39 s** in the prior prototype and **~42.6 s** stock.
- **21.33 s wall-clock (`21.70 s` reveal) · Uninterrupted immediate launch**
  from kernel `0.000 s` through confirmed 7-game Library selection change and
  immediate Trail Mix click without the benchmark's 2.25 s post-Library pause.
- **17.70 s (`17.58 s` journal) · Empty media and shader caches (`fresh`)**,
  down **3.07 s** from the prior 20.76–20.79 s empty-cache runs (`21.47 s`
  combined with Trail Mix).

**Negative hardware A/Bs recorded during this pass:**

- Launching cold `cog` concurrently with `rocknix.server` *before* `shelf.sq`
  readahead regressed `GET /` by **+1.10 s** due to SD seek and single-core
  SquashFS contention; overlapping `cog` only helps once `Wayland ready` arrives
  4+ seconds into sequential readahead (`-0.33 s`).
- Trimming `shelf.sq` readahead from `map2` (`132 MiB`) to `both.touched.json`
  (`85 MiB`) finished readahead 1.67 s sooner (`13.29 vs 14.96 s`) but
  regressed Library response by **+0.58 s** (`17.57–17.62 s` across two repeats)
  as `WPEWebProcess` faulted omitted WebKit pages on demand.
- Triggering multi-game `warm_installed_games()` at `ui-ready + 0–1.35 s`
  contended with Hub cover loads (`+1.42 s`) or synchronous game script loads
  (`scripts` **273 → 1,735 ms**); keeping it at `ui-ready + 10 s` (aborting
  immediately if `active_game` is set) preserved fast launches.

**Launching a game is a different clock.** In separate warm tests on the
stock OS, the combined Cubby and Trail Mix candidates cut selection to a
successful simulated A press from **3.58 to 1.99 s**, and selection to the
splash disappearing from **3.99 to 2.27 s** (three trials each). A game can
accept input before a child can see it. The game update travels separately.

## What didn't work

- **Removing more Linux jobs.** Shortened ROCKNIX startup took 20.16 s
  versus 20.11 s with normal startup. The 57 ms difference was smaller than
  run-to-run variation. Keep normal startup.
- **Treating an earlier service as an equal saving.** The guarded helper
  started the session about six seconds earlier, but setup appeared only
  2.30–2.40 s sooner on camera. That's a setup test, not another saving to
  subtract from the Library result.
- **Choosing the fastest single run.** One browser build lost music. Eight
  earlier trials crashed on exit. A **19.20 s** diagnostic run didn't hold up
  without logging. We fixed when the Wayland plugin releases its last frame.
  All eight revised runs exited cleanly. One also passed a Trail Mix check
  with input, camp music playing and 200 rendered frames. That confirms
  playback state, not speaker quality.

## What the simulated SD card taught us

We replayed two startup workloads (726 and 652 files) in an isolated ARM64
VM with four Cortex-A53 cores, 1 GiB RAM and no swap. We varied bandwidth
and small-read limits, tried 512 MiB and a CPU quota separately, and fitted
a delay per request and per byte to the SP's disk counters. We checked the
limits inside the guest, started with cold data and verified every result.

**12 sessions × 2 workloads × 3 layouts × 2 repeats = 144 cold replays.**
Grouping startup files in 256 KiB compression blocks gave the lowest median
for both workloads in every session. All three layouts matched across 10,714
regular file paths, including checks of contents, permissions, owners and links.

- **Real SP, isolated reads:** repacking files and fragments in 1 MiB blocks
  cut the two medians from 5.07 to 4.03 s and 4.09 to 3.21 s.
- **VM, SP-derived delay model:** the 256 KiB layout cut the original lean
  layout's 5.61 and 4.68 s to 4.22 and 3.56 s. That's **24–25% less time**
  versus the original and about **10%** versus the repacked 1 MiB option.
- **VM, slow card** (8 MiB/s, 180 reads/s): **39–43% less time** versus
  the original. A separate first scan of seven games took only 46–61 ms
  in the VM, so caching the game list isn't my first bet.

The 256 KiB candidate actually reads **more bytes** than the repacked 1 MiB
option. The VM can decompress on multiple cores; the SP uses one thread.
**We haven't tested 256 KiB on the SP.** It adds 13.38 MiB inside the boot
partition and is separate from the prototype's 128 KiB browser pack. None
of these percentages are whole-boot savings.

## What is now productized in `lean-sp` (and hardware-verified via pure OTA)

We promoted the safe, host/app-owned wins and builders from the bench harnesses
into tracked repository code on `lean-sp`, keeping RG353V (`--platform=gtk4`)
and shared `runtime/core` invariants intact:

1. **Bundled native-Wayland Cog module and reproducible recipe**
   ([libcogplatform-wl.so](../runtime/native/rg353v/cog-wl/libcogplatform-wl.so),
   [cog-0.18.4-wl-teardown.patch](../rocknix/patches/cog-0.18.4-wl-teardown.patch),
   [build-cog-wl.sh](../rocknix/build-cog-wl.sh),
   [session.sh](../rocknix/session.sh),
   [hardware.json](../runtime/native/rg353v/hardware.json)): ships the patched
   ARM64 Wayland Cog plugin inside both `platform.zip` and legacy `app.zip`. On
   `Anbernic RG34XX-SP`, `session.sh` launches the autoplay-enabled bundled
   `cog` with `--platform=wl`, `720×480` fullscreen view env, empty
   `LD_LIBRARY_PATH` (skipping the `11.4 MB` GTK4 dependency tree), and
   overlapped startup at `Wayland ready` while still gating on PID-verified
   `/health` (reaping `cog` if `/health` fails).
2. **Single-response Hub, direct splash cover URLs, and bounded launch fadvise**
   ([server.py](../rocknix/server.py), [bridge.js](../rocknix/bridge.js),
   [hub.js](../runtime/core/hub.js), [platform.js](../runtime/core/platform.js),
   [game_shell.py](../runtime/game_shell.py)): inlines core CSS/JS and
   `CubbyBootstrap` into `GET /`, enables HTTP/1.1 keep-alive + `TCP_NODELAY`,
   uses `/media/` cover URLs directly on `#cubby-splash` (`dom0` **470 → 38–46
   ms**), defers cold-boot trailer `<video>` startup by `4.8 s`, skips offline
   background update probes/writes, pre-caches host-injected game scripts after
   `ui-ready`, and runs a bounded (`16 MiB`) single-game `POSIX_FADV_WILLNEED`
   pass for the launching game (`scripts` **696 → 257–311 ms**).
3. **Lazy cold-boot imports, prioritized Wayland readahead, and bounded startup
   clocks** ([boot-screen.py](../runtime/native/rg353v/boot-screen/boot-screen.py),
   [chroot-run.sh](../rocknix/device/chroot-run.sh),
   [updates.py](../rocknix/updates.py), [network.py](../rocknix/network.py),
   [power.py](../rocknix/device/power.py), [link.py](../rocknix/link.py),
   [packages.py](../runtime/packages.py), [catalog.py](../runtime/catalog.py),
   [file_manifest.py](../runtime/file_manifest.py)): cuts eager `rocknix.server`
   startup imports from **240 to 180 modules**, tightens readiness polls, skips
   unlinked GTK4/Vulkan/Flite/AV1-encoder pages while ordering core Python/libc
   ahead of `libWPEWebKit` and `libLLVM` during splash readahead, and holds CPU
   (`1,416 MHz`) + Panfrost GPU on `performance` during cold boot (`< 60°C`,
   `<= 38–40 s`), capturing ROCKNIX's steady-state `ondemand` transition at
   `/run/rocknix/start.games` and restoring `ondemand` + `simple_ondemand`
   cleanly at `cubby-ui-ready`.
4. **SquashFS runtime and `256 KiB` startup-sorted `SYSTEM` builders & support**
   ([squash_runtime.py](../rocknix/squash_runtime.py),
   [lean_system.py](../rocknix/lean_system.py),
   [h700-startup.sort](../rocknix/patches/h700-startup.sort),
   [production_image.py](../rocknix/production_image.py),
   [image.py](../rocknix/image.py)): deterministic `128 KiB` Zstd SquashFS
   runtime packer (`wpe-squashfs-128k-v1`, `336.61 MiB`), private-namespace
   SquashFS + tmpfs overlay mounting in `chroot-run.sh`, SquashFS runtime
   staging/probing in `updates.py`, paced `advise_squashfs` in `boot-screen.py`,
   `--layout {1m,256k-sorted}` in `lean_system.py` (`h700-lean-bench-v2-256k`),
   and opt-in `--squashfs-runtime` in `production_image.py`.

**Hardware cold-reboot verification of the tracked ~552 KiB pure-OTA candidate
(stock SD card, stock `SYSTEM`, stock unpacked `e1859403...` runtime, 7 games,
Trail Mix 0.23.5 playable in `bear0` camp with 200 rendered frames and camp
music running):**

- **24.38–25.04 s · Responsive 7-game Library via pure app/platform OTA**: three
  initial early-queued returning-cache restarts reached **25.04 s median**
  (`24.794, 25.041, 25.088 s`; `ui-ready` **24.52 s median**; `gapAfter` **18–24
  ms**), and adding `/proc/net` (`fib_trie` + `if_inet6`) offline detection
  inside the `iproute2`-free WPE chroot plus Wayland-gated `/health` probing
  reached **24.38 s** (`ui-ready` **23.71 s**, `gapAfter` **19 ms**, zero DNS
  resolver timeouts) — down **12.48–13.14 s (-33.3% to -35.0%)** from **37.52 s**
  stock 0.69.0 and **3.52–4.18 s** faster than the earlier **28.56 s** pure-OTA
  candidate (`864f36c`), with zero runtime download or card reflash. Including a
  restart where `graphical.target` crossed the `14.35 s` early-queue cutoff
  (`27.281 s`, `18 ms` `gapAfter`), normal ROCKNIX fallback remained clean with
  zero coredumps.
- **28.58–29.50 s (`29.54–29.89 s` splash reveal) · Pure-OTA cold boot + cold
  Trail Mix launch** (`28.584 s` with chroot `/proc/net` offline detection,
  `4.20 s` click-to-accepted `A` input into `bear0` camp; `29.495, 29.333,
  29.530 s` across the three earlier restarts), down **~13.1–14.0 s** from
  **~42.6 s** stock.
- **24.49–25.09 s · Pure-OTA empty media and shader caches** across three cold
  reboots (`24.488, 25.036, 25.087 s`; `17–18 ms` `gapAfter`), reaching playable
  `bear0` camp in **29.81 s** (`30.17 s` reveal).
- **Hardware A/B on the full-rootfs `128 KiB` SquashFS runtime (`336.61 MiB`
  `rootfs.sq`):** booted cleanly through `chroot-run.sh`'s native overlay mount,
  sped up cold Trail Mix launch (`3.82 s` to input, `4.20 s` reveal, 200 frames,
  camp music), and unmounted with zero leaked loop devices or staging
  directories. Unthrottled `200 MiB` contiguous `rootfs.sq` readahead during
  `8.55–12.92 s` initially delayed `graphical.target` (`32.31 s` Library
  response); adding pre-`13.8 s` pacing in `boot-screen.py:advise_squashfs`
  restored early Sway dispatch at `12.60 s` on hardware and cut full-rootfs
  SquashFS cold boot to **29.00 s** (`ui-ready` **28.36 s**, `19 ms` `gapAfter`).
  The unpacked runtime remains default until a Panfrost-trimmed, startup-sorted
  runtime pack is audited as a signed runtime update (which accounts for the
  remaining gap between **24.38–25.04 s** pure app OTA and **17.01 s**
  SquashFS-layered prototype).

**Physical RG353V A/B regression & compatibility verification (`--platform=gtk4`, `640×480`, Mali `kbase`):**

- Reached over its dedicated USB IPv6 link via `rocknix.devices` (with two Cubby
  units attached simultaneously) and verified non-destructively using `/tmp` RAM
  staging and private-namespace `overlayfs` (`0` byte/mtime mutations anywhere
  under `/storage/cubby` during trials).
- **OTA & rollback compatibility on physical RG353V (installed `0.65.2`):** both
  the active `0.65.2` coordinator (`update.json` + `platform.zip`) and the
  retained `0.11.0` baseline coordinator (`manifest.json` + `app.zip`) verified
  and staged the signed candidate cleanly; `guard.py` passed `entry_works`,
  selected the new supervisor, and automatically rolled back a simulated failed
  trial to `0.65.2`.
- **Live `--platform=gtk4`, Mali `kbase`, and `boot-screen.py` verification:**
  unmodified release runs on **A** and **B** confirmed `cog --platform=gtk4`
  (never `--platform=wl`), `/usr/lib/rocknix-gpu/libmali.so.1` mapped into
  `WPEWebProcess`, `640×480` Sway fullscreen output, `ondemand` CPU /
  `simple_ondemand` GPU governors (`boot_clocks_lock=false`), `200` on `/`,
  `/api/battery`, `/api/power-state`, `/adult/network`, and `/adult/updates`, and
  **7.90 s → 5.56 s (-29.7%)** online session startup. Live `boot-screen.py`
  verification on the RG353V confirmed `640×480` (`stride=2560`), `/flash` art
  `STARS_ART_SHA256` (`132` stars), `fb0` sysfs geometry, RK3566 SP-clock refusal,
  and clean Sway `zwlr_layer_shell_v1` `640×480` overlay animation and exit on
  `cubby-ui-ready`.
- **12-run counterbalanced `ABBA×3` alternating A/B against exact baseline
  `82ff45d` (`hub.js` `d2595c6c`, 576 shelf selections + 12 cold Trail Mix
  launches + paired cached-`/media/` Owl the Way Home launches, identical 7-game
  Library, 10-offer cached Store, and 35-file `/media/` inventory at matched
  `63.9–67.5°C` → `81.1–83.3°C`):**
  - Cold session startup (`cubby-ui-ready`): **8.12 s → 5.85 s median (-27.9%)**;
    all 7 Library covers decoded **1,754.5 → 862.5 ms (-50.8%, `139 → 94` HTTP
    requests)**; cold first-selection frame gap **129.5 → 39.5 ms (-69.5%)** with
    settled `360×240` WebM trailers decoding cleanly (`readyState=4`, `0` video
    errors) past the `4.8 s` cold-boot window.
  - Steady-state browsing showed **no regression and no synthetic steady-state
    claim**: Library (`144` selections/variant) handler `17 → 14 ms` median,
    frame interval `17 → 17 ms` median (`p95 109 → 133 ms`), `>50 ms` stalls
    `9.40 → 8.86/s`, worst frame `209.0 → 216.0 ms` median (`214 vs 235 ms` max);
    Store (`144` selections/variant) handler `19 → 18 ms` median, frame interval
    `31 → 26 ms` median (`p95 117 → 107 ms`), `>50 ms` stalls `9.48 → 9.38/s`,
    worst frame `160.5 → 161.0 ms` median (`169 vs 167 ms` max), with `0` burst
    `<video>` allocations and 100% preview DOM reuse and 640×480 style guards
    passing.
  - Game launch from Library: for cached `/media/` hero art (`owl-the-way-home`),
    reusing the stage `/media/` URL directly eliminated `<canvas>` encoding
    (**101 → 11 ms** click, **633 → 256 ms** `dom0`, `454 ms` splash cover paint,
    **7,329 → 2,687 ms** `#cubby-splash` removal, **-4.64 s / -63.3%**). When
    `/media/` hero art was uncached/evicted offline (`trail-mix`, `1.81 MB`
    `cover.png`), hardware testing caught both `c7a9273`'s 404 `/media/` splash
    bug and a `3,351 ms` dark-splash stall when re-fetching raw
    `/games/trail-mix/cover.png` under `Cache-Control: no-store` behind Trail
    Mix's synchronous `<script>` parse/execution; encoding a compact `480×320`
    JPEG data URL from the already-decoded stage `poster` painted the splash cover
    at **606.0 ms** (vs `3,351.0 ms` raw PNG / `870.5 ms` baseline) while cutting
    synchronous click **209.5 → 103.0 ms**, `dom0` **851.0 → 532.0 ms**, and
    `#cubby-splash` removal **5,161.5 → 3,759.5 ms (-1.40 s, -27.2%)** (`word-wand`
    `78 ms` click, `333 ms` splash paint, `1,537 ms` splash removal).
  - Restored the installed `0.65.2` `essway.service` launcher afterward and
    verified zero disk mutation during trials, all 99 `current` signed release
    entries, durable `localStorage` SHA-256, governors, read-only `/flash`, zero
    loop leaks, zero coredumps, and `/tmp` cleanup.

**Offline upgrade, rollback, and `2,000 MiB` image qualification on `lean-sp`:**

- All **24 offline upgrade and forced-rollback cases** across six historical
  releases (`0.65.5, 0.66.0, 0.67.0, 0.68.0, 0.69.0, 0.69.1`) × two device
  storage layouts (embedded-image and shared-runtime) × `{success, rollback}`
  passed using each release's historical coordinator to stage and activate the
  signed candidate with byte-identical `state/` preservation and zero runtime
  downloads.
- Compact **`2,000 MiB` bench images** (`LPDDR3/v2` and `LPDDR4/standard`,
  covering both `1 MiB` `h700-lean-bench-v2` and `256 KiB` startup-sorted
  `h700-lean-bench-v2-256k` plus `--squashfs-runtime`) built and passed raw MBR,
  `fsck.fat` (`>= 64 MiB` free), `e2fsck` (`>= 256 MiB` free), negative stock
  rejection, and simulated `resize2fs` expansion to `14 GiB` and `57.27 GiB`.

## What I'd do next

**For existing owners, ship the ~550 KiB software update first.** The signed
updater delivers the native-Wayland Cog plugin, single-response Hub, lazy
imports, bounded startup clocks, and prioritized splash readahead without
replacing the card or downloading a new 350 MB runtime. It doesn't rewrite the
kernel, bootloader, Linux filesystem (`SYSTEM`) or partitions, and the early
helper falls back to normal startup outside the verified v2 configuration.

**To close the remaining gap from ~25.0 s pure-OTA to <= 17.0 s in a subsequent
platform/image release:**

1. **Audit a Panfrost-trimmed, startup-sorted SquashFS runtime update.** Removing
   the unused `117.5 MiB` `libLLVM.so.19.1` dependency from the SP's Mesa build
   and packing startup-ordered runtime pages into `256 KiB` Zstd blocks is what
   moved `GET /` from `~23.4 s` on the unpacked Debian Trixie runtime down to
   `15.60 s` (`17.01 s` Library response, `20.49 s` playable Trail Mix).
2. **Qualify the `2,000 MiB` (`256 KiB` startup-sorted `SYSTEM`) image on spare
   SD cards.** Flash and power-button-time verified spare cards on both
   `LPDDR3/v2` and `LPDDR4/standard` units, timing card write, readback,
   first-boot `fs-resize`, and game preload separately.
3. **Run full physical-device regression sign-off before publishing.** Verify
   power-button cold boot, physical controls, lid sleep/wake, headphone/speaker
   switching, Wi-Fi onboarding, game saves, and power-loss rollback across both
   panel revisions.

The black SP was rebooted cleanly into unmodified stock 0.69.0 after removing
all private bench staging. All 96 original app files and modes, `ondemand` CPU
policy, read-only `/flash`, empty Library/setup state, updater socket, and both
USB recovery paths verified clean. No customer update or production image was
published.

### Evidence and build notes

- [Compact image and warm trials](lean-sp.md) · [Hardware checks](rg34xxsp-install.md)
- [Matched restart study](sp-cold-boot.md) · [Linux, Wayland and physical read tests](sp-linux-boot.md)
- [Update and rollback design](rg353v-updates.md) · [Library performance safeguards](performance.md)
- [Boot helper](../runtime/native/rg353v/boot-screen/boot-screen.py) · [Browser launch](../rocknix/session.sh) · [Preview scheduling](../runtime/core/hub.js)
- Private bench records: `performance-20261219`, `cold-boot-20261219`,
  `linux-boot-20261219` and `vm-sd-20261219`. The VM archive includes
  `comparison.txt` and `audit.py` for offline verification.
