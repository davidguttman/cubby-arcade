# RG34XXSP: boot to a responsive Library

**Bench results, not a customer release.** 2026-12-19, black RG34XXSP
(LPDDR3, v2 panel), H700 ROCKNIX 20261101, original expanded SD card, USB
power, offline. These are repeated **full Linux restarts**, not warm app
restarts. None of the times below starts at a physical power-button press.
No kernel, bootloader, SYSTEM, persistent launch override or firmware swap.

For the next set of measurements, see [Linux startup and the native Wayland
prototype](sp-linux-boot.md). The branch results below refer to the first
study, before those changes.

## Matched Library results

Three supervised boots of released 0.69.0 and three of the **505,874-byte**
branch package on the stock SP, using the same returning-owner cache
fixture, a new process tree and cold kernel page cache each time:

* **Stock:** 37.365, 37.519, 37.861 s to response. Median UI-ready 35.513 s,
  median response **37.519 s**, median visible logo to selection **35.297 s**.
* **Branch:** 26.411, 28.560, 31.540 s to response. Median UI-ready 26.725 s,
  median response **28.560 s**, median visible logo to selection **26.411 s**.
  That is **8.959 s (23.9%)** off the kernel-to-response median. One trial
  paused for 1.066 s shortly after that first input; do not describe this as
  hitch-free. The other two had no post-input gap over 250 ms.

A separate one-file early dispatch change without altering the browser or
graphics (507,662-byte lab package) started the session at 10.450 s but
took **27.814 s** to respond (logo to Owl **25.612 s**). Starting a
process sooner is not a sufficient
benchmark; the SP was still reading browser pages until 22.50 s.

### First use is different

Without an existing graphics or media cache, the paired **experimental**
registry-off vs registry-on runs reached first response at **40.809 vs
29.378 s**. After choosing Skip on the setup screen the observed interval
to Library response was 12.073 vs 2.781 s. These are single-run diagnostics,
not a number to subtract from every startup. On the final small package
a separate empty-cache, already-onboarded boot took **28.538 s** to
response (26.344 s on camera); native GStreamer reported the expected
258-entry inventory and matching excluded plugin. It still had a
**1.347 s** gap after input. Hiding the first trailer stall by stopping
the clock sooner would not make this an uninterrupted experience.

An unmodified reboot of the original empty card took 45.151 s to
**first-run setup**, not Library. Do not use that as the denominator for a
configured-owner speedup. Two exploratory sessions whose test supervisor
timed out during teardown were excluded; both returned to stock. The final
bench asks the isolated coordinator to exit before systemd cleans its group.

## What was in the first study’s branch build

The measured baseline is the released 0.69.0 installation, not the earlier
warm-start branch. The small update fixture is from `864f36ca9f45`; 0.69.2
was a synthetic version in an offline rehearsal, not a version reservation.

* Overlap read-ahead with the existing SP boot screen. No service dependency
  on the worker: it only advises Linux about selected ranges of the pinned
  browser runtime. 63 files, up to 204,447,440 bytes, 8.5–22.5 s window;
  low priority, headroom and layout checks, reset/disable/upgrade/trial
  exclusions. The kernel decides what is actually read. It never writes a
  cache or delays the boot screen waiting for completion.
* Use one validated release per Library entry for metadata and artwork.
  Keep validation, release and game boundaries intact.
* Seed a **missing** SP GStreamer index from the audited AArch64 runtime
  after reset handling. Never overwrite an existing index, copy a customer's
  profile or carry a GPU cache across hardware. Requires the pinned registry
  and plugin metadata; fallback is normal native discovery. This addresses
  first use after reset, not every boot.
* The branch also includes the earlier startup gate, guarded import overlap,
  offline detection, parser and game asset improvements. The paired result
  is for the bundle, not a causal attribution to one patch.

Rebuild the media artifact from the pinned public browser tarball, offline:

```sh
uv run --offline --no-project scripts/build-sp-media-index.py "$ROOTFS" --verify
```

Use the host prerequisites in the script. Compare both the raw and gzip
digests. An unexpected plugin list or runtime version needs a fresh audit;
do not change a digest to make a failing build pass.

## How a run is counted

1. Match the designated device, card, panel, installed version and **both**
   pinned USB endpoints. Require external power, sufficient charge, idle
   launcher, intact recovery and no reset or update in progress. Check the
   camera framing and temperature. Never target a USB interface by number.
2. Verify the staged file inventory before instrumentation. Use the same
   seven verified games and 21 media files, synthetic setup state and empty
   saves. Copy only benchmark-generated GStreamer and Mesa cache directories
   for the returning-owner case. A fresh case starts without either cache.
   A separate setup case starts without an onboarded profile.
3. Stage a one-boot trial with an on-device timeout and stock fallback.
   Keep the installed boot chain. Use private mount namespaces, isolated
   state, the ordinary launch trampoline, guard, coordinator, network helper,
   real Wayland compositor and browser. A disposable worker invokes the
   packaged boot-screen code alongside the installed splash; it is **not**
   an OTA installation. No updater credentials or acceptance tokens go to
   the device. Verify a new kernel boot ID after each restart.
4. Count from kernel time zero. Keep the journal's UI-ready milestone
   separate from **response**. Require seven entries, a visible enabled
   focused card, two animation frames, a synthetic Right key, a different
   focused card and two more frames. Align browser monotonic time to the
   main HTTP request and cross-check the response receipt in the journal.
   Watch at least 1.75 s longer for missed frames, errors or lost focus.
   This is not a mechanical input-latency measurement.
5. Independently record video-only on the S10, 1080p nominal 30 fps.
   Check decoded presentation timestamps. Measure first sustained Cubby
   logo to the visible second selection (Owl), not first light, USB
   enumeration or power button. Keep timing data, not raw footage or QR
   codes. Different start points mean these intervals must not be added.
6. Require a second stock UI-ready response on the same boot, original
   release and recovery, no surviving test unit, mount, loop device,
   process or update. Exclude timeouts even if stock came back. Reboot
   again without any test harness after retiring the private test data.

## Deployment boundary

On this card both pinned USB shells are root. The H700 image's early hook
selects a root service that already executes
`/storage/cubby/current/app/runtime/native/rg353v/boot-screen/boot-screen.py`.
The normal launcher is `/storage/cubby/current/device/launch.sh`.
All six release tags in the upgrade matrix contain the same early unit.
All six archived Dec 16–17 production-build manifests, including a fallback
build, match the tested post-sysroot hook and boot unit digests. That checks
the entry path, not the state or panel compatibility of every shipped card.
The signed platform updater can replace those files and carry assets, so
early work does **not** intrinsically require a reflash. USB root on the
bench is not remote root on a customer's device. Normal app updates do not
manage the kernel, firmware partition or bootloader.

For each package rehearsal use the release builder, disposable host test key,
the exact pinned runtime, and local fake transport. Check upgrade and forced
rollback from 0.65.5, 0.66.0, 0.67.0, 0.68.0, 0.69.0 and 0.69.1 against
both the image and already-updated storage layouts (24 cases). Verify
release selection, saved-state bytes, sequence and runtime reuse. These
are host filesystem simulations, not network downloads, physical power
loss or health confirmation on a customer's card.

## Reproduction notes

The private, access-controlled `cold-boot-20261219` bench archive contains
the package inventories, camera event timestamps, per-run counters,
text diffs of lab variants, update/rollback cases, both card build
receipts and a standalone replay check. From its root run
`uv run --no-project --offline python -B proof/replay.py`. No raw video,
enrollment QR, player profile, updater private key or customer credential
is needed. The offline test signing keys were ephemeral. Archive payloads
are neither signed production releases nor a substitute for release QA.

## What else worked in the lab

**These are isolated experiments, not defaults in this branch.** We tested
whether the early service could request the existing `essway.service` while
ROCKNIX still ran other autostart work. The managed service already requires
Sway, and Sway already orders itself after storage and seat management.
It is not necessary to delete those dependencies or edit the firmware.
The prototype checks the kiosk config and screen/driver fingerprint, the
Cubby launcher override, the effective service command and dependencies,
driver/service readiness, update/reset/rescue markers and a short time
window before making one nonblocking request. An unmatched profile stays on
the normal path. This is deliberately specific to the tested unit; validate
other revisions, desktop/HDMI transitions and recovery races before enabling
elsewhere. The original ROCKNIX startup script can still rewrite Sway config.

* **Smaller graphics stack:** rebuild the four AArch64 Mesa Panfrost/GBM/EGL
  files without the unused LLVM path, carry them as signed assets and bind
  read-only inside the SP launcher namespace. Verify the GPU's open render
  descriptors and actual library mappings, not just process names. The
  4,980,720-byte package reached a responsive Library in **25.488 / 25.835 / 25.248 s**
  (median **25.488 s**, 32.1% less than stock). Camera: 23.249 / 23.681 / 23.049 s
  (median **23.249 s**). The game probe ran after measuring the second
  boot: the benchmark Trail Mix fixture accepted A after **5.090 s** from
  selection, entered camp, rendered 200 frames, started camp music and
  prepared three effects. That cold first launch is not the earlier warm
  result and not a test of a newly published game update.
* **Compressed subset:** 8 libraries including WebKit, served from a temporary
  read-only SquashFS. The four non-Mesa files are byte-identical to the
  pinned browser runtime. Two packs matched and all eight files matched
  again after extraction. Verified the backing loop, file mappings, WebKit,
  hardware rendering and removal of the mount. 51,038,507-byte package:
  **24.923 s** (logo to Owl **22.750 s**). One run cannot establish that
  the extra 46 MB buys a repeatable gain. No system libraries replaced.
* **Deeper prototype:** private full compressed browser runtime + SP Mesa
  + earlier display; no change to installed SYSTEM. The three supervised
  variations took **23.059 / 22.743 / 22.555 s** to response (respectively
  **20.852 / 20.553 / 20.319 s** on camera). These are distinct recipes,
  not three repeats of a single package. The first also launched Trail Mix,
  accepted A, entered camp, delivered 200 animation frames and ran music
  and all three effect buffers. This is a functional check, not measured
  sound pressure or a claim that a production card boots in 22 seconds.

Do not infer deployment from the zip size. The three corrected
early-dispatch packages passed 23 mocked eligibility cases apiece (one request and 22 no-ops)
and the local upgrade/rollback matrix. A real rollout needs an on-card
trial and rollback through the signed release process, power interruption
tests and a check that recovery still works if the early service fails.
Retain the old card when sending a replacement: replacing media alone
does not transfer locally saved games.

### Verification

Of 56 verified full restart/restore pairs, 19 used the normal supervisor
and 27 have independent camera timing. Only the matched subsets above are
used for speed comparisons. 479 OS tests passed against the code commit, including the model checks,
startup gate, update rollback and hardware file fixtures. Host tests:
585 passed, one Windows-only skip. The three experimental add-ons were
separate host and hardware trials, not additions to the release test suite.
All numbers here use one LPDDR3 device. A mixed hardware fleet, true cold
power-on, unassisted install, power loss and return from lid sleep remain
distinct acceptance tests.

## Manufacturing evidence

Both **bench-only** images rebuilt from the same code (LPDDR3/v2 and
LPDDR4/standard). Independently decompressed the archived files and
checked SHA-256, MBR boundaries, and all 2,097,152,000 bytes per card.
The 100 common payload files match the small platform test zip; the only
different payload is the synthetic version stamp. The 1.5 GiB seed has
472,834,048 free bytes; the ext4 checks and growth to 14 GiB retained
21,445 used inodes on both variants. DDR3 also passed growth to 57.27 GiB.
These images are not the source of the timings and have not been physically
booted. Do not infer LPDDR4 or first-boot resize speed from this LPDDR3 run.
