# Lean RG34XXSP image

Start with the [performance report and next experiments](sp-performance.md)
for the production impact, the 15-second goal and what existing owners can get.

The **`2,000 MiB` `256 KiB` startup-sorted `SYSTEM` (`h700-lean-bench-v2-256k`)**
with the unpacked pinned WPE runtime is the **standard image layout for RG34XXSP
sale units** (the `1 MiB` layout and `--squashfs-runtime` remain opt-in
variants). It keeps the pinned
H700 kernel and memory-specific boot chain, Sway, PipeWire, Panfrost, USB,
Wi-Fi, lid and first-boot resize. The shared read-only SYSTEM is rebuilt
from a pinned input with an exact exclusion list in `rocknix/lean_system.py`.
That list removes the large emulator payloads and associated mount units,
Wine/Box, shaders, sync tools and upstream install reporting. Keep the stock
launcher as a rescue shell for now; it no longer has all the emulators.
The normal app updater still cannot replace SYSTEM or the kernel.
See [SP full restart measurements](sp-cold-boot.md) for boot optimizations
that can travel through the existing signed launcher and app update.
The [Linux startup follow-up](sp-linux-boot.md) compares the managed start
with a separate native Wayland prototype and a cold SYSTEM read test.

## Iterate on SYSTEM without flashing

Build as a mapped root in a clean checkout, not with sudo. Reproduced using
squashfs-tools 4.7.5 and zstd 1.6.0 on Linux. Use a fresh output path.
Only the SquashFS output is intended to be byte-reproducible; individual
cards still get distinct filesystem identifiers and build records.

```sh
mkdir -p .cache/bench
unshare --map-auto --map-root-user uv run --no-project --with pyfatfs==1.1.0 \
  --with setuptools==80.9.0 python -m rocknix.lean_system \
  --rocknix "$DDR4" --memory ddr4 --layout 256k-sorted --output .cache/bench/SYSTEM
uv run --no-project python scripts/sp_bench.py --serial "$SERIAL" --system .cache/bench/SYSTEM
uv run --no-project python scripts/sp_bench.py --serial "$SERIAL" --system .cache/bench/SYSTEM --launcher-trial
```

For recipe changes, compare two independent builds and their file/mode/owner
inventories against upstream before reviewing both output pins. An unrecognized
output fails the pin check even if repacking succeeded. Never adopt a digest from
an untrusted artifact or bypass the stock input checks.

Use an authorized, idle, plugged-in stock SP with an already pinned USB
recovery identity (see [management](rg353v-management.md)). Never auto-enroll a
new host key. The host matches one exact Cubby serial and the active USB gadget,
rechecks the card CID and boot ID, and stages a hash-checked temporary SYSTEM on
the SD card under /storage. No remount of /flash or writing raw blocks. The
default smoke test runs Python and version probes inside a private read-only
SquashFS mount, not full replacement services. Results contain device identifiers;
keep them private.

The explicit launcher trial **interrupts the UI**. Do not use the SP during
the trial. It requires no active game, idle updater and a stock fallback.
A transient systemd unit runs the installed launcher with just its own /usr
from the candidate. Sway, audio, the kernel and USB recovery remain stock.
A new UI-ready acknowledgment and API checks are required on both passes.
The test starts the original service again; the unit also requests its return
on exit/failure with a 75-second runtime limit if the controller disconnects.
No persistent boot selector or service is installed. On interruption, recheck
the exact unit, essway and recovery state, loop mounts and test directory before
retrying. No launcher fallback can repair a failure before Linux starts.

## Build a compact card for cold-boot testing

Use the [RG34XXSP installation guide](rg34xxsp-install.md) for stock boot0
evidence, clean release version, input hashes, key handling and physical
acceptance. DDR4/standard is an example, not automatic detection. For DDR3
use the matching upstream image **and** working-card evidence; the builder
retains the required DDR3 overlay. Select the panel independently.

```sh
unshare --map-auto --map-root-user uv run rocknix/production_image.py \
  --model rg34xxsp --memory ddr4 --panel standard --stock-boot-prefix "$BOOT0" \
  --rocknix "$DDR4" --rootfs "$ROOTFS" --expect-version "$VERSION" \
  --lean-system .cache/bench/SYSTEM --output-directory .cache/bench
uv run rocknix/production_image.py verify --image "$IMAGE" --manifest "$IMAGE.json" \
  --expect-version "$VERSION" --expect-commit "$COMMIT" --public --lean-bench
```

The unprovisioned example above does not enable remote management. For a
dedicated managed bench card, include the operator public key at build time
and omit --public during verification. The normal verifier rejects this variant.

Both memory variants use the fixed compact `2,000 MiB` layout (`h700-lean-bench-v2-256k`
for the default `256 KiB` startup-sorted `SYSTEM`, or `h700-lean-bench-v2` for `1 MiB`):
a 16 MiB boot prefix, 448 MiB FAT32 and 1,536 MiB ext4 seed total **2,000 MiB raw**. Omit
`--storage-gib`; it is for stock images only. Build and verification require
at least 64 MiB free on FAT32 and 256 MiB available on ext4. Verify earlier
v1 artifacts with the verifier from their originating commit.

The seed must grow before use. Verify actual cold boot, resize/reboot, actual panel,
hardware services, recovery and signed update/rollback on a spare, verified card
before considering a production change. Never switch a live mounted boot card
to a host reader. Full unattended early-boot recovery requires independent
card access and control of reset/power, not just a USB data or charge cable.

## Timing baseline — 2026-12-19

One USB-connected RG34XXSP, installed Cubby 0.69.1, no Wi-Fi. The new
card has **not** been booted. These are three different clocks:

* **Stock reboot, kernel clock.** In the first activation of essway,
  `journalctl -b -u essway.service -o short-monotonic --no-pager` reported
  service start at 16.16 s, Wayland at 19.29, local HTTP at 22.74, Cog
  load start at 34.71, first-run network page loaded at 36.09,
  POST /api/network 200 at 45.80 and POST /api/ui-ready 200 at 46.21.
  Neither systemd startup (16.19 s) nor UI-ready measures power-button to
  Library. Reboot-request to host observation also includes teardown and USB
  rediscovery. Measure cold boots separately with a configured, expanded card.
* **Warm offline first-run A/B.** Used two transient launcher units with
  separate empty state directories bind-mounted over state in private mount
  namespaces. Copied the installed app, kept the same rootfs, varied only
  rocknix/network.py and restored the original launcher between runs. From
  unit start to UI-ready: 17.87 s stock, 7.87 s with the disconnected-address
  check. One run each. Restored sessions took ~17 s each. A connected USB
  gadget alone must not trigger DNS waits; a potential uplink still requires
  the real catalog HTTPS check. Do not subtract this result from cold boot.
* **Warm Library launches, Trail Mix 0.23.4.** Used disposable onboarded state
  with a manifest-verified game and a temporary copy of the app. In the test
  shell only, record performance.timeOrigin + performance.now() immediately
  before clicking the focused card. After canvas draw and two animation
  frames, wait for the visible title, send KeyZ down/up via the normal SDK
  mapping and require the game to leave title. Six successes at 720×480:
  3325, 3121, 2556 ms, then 3557, 2513, 3080 ms with shelf art and trailer
  staged. Median 3100.5 ms. No clear preload win in this small sample.
  First draw + two frames had a 2983 ms median. These are software events,
  not physical input latency or proof the splash has left the display.

Two separate lean /usr launcher trials with the installed app took 18.82
and 18.34 s to confirm ready, versus 17.16 and 17.18 s for restored stock.
The smaller SYSTEM saves flash bytes, not a demonstrated boot speedup.
For future comparisons, control for setup state, network, panel, card,
cold/warm caches and game version. Compare repeated power-on to interactive
Library and physical A to visible playable frame with external observation.

## Second device — black RG34XXSP (LPDDR3/v2), 2026-12-19

A separate disposable profile held 7 installed games and 21 cached media
files. The isolated chroot launcher used the same installed kernel and runtime,
with common timing hooks for stock and candidate files. We verified the test
inputs and restoration of stock. No new image was booted.

**Focus** estimates time to the Trail Mix card: add the journal interval from
isolated service start to `GET /` to the page timer until the card is visible,
connected to the DOM and focused after two animation frames (rAF). This is
neither power-on time nor just UI-ready. **Input** runs from card selection
until a simulated `KeyZ` (mapped to A) makes the game leave its loaded title
screen. This can happen while the splash still covers the game. **Reveal**
runs from the same selection until the probe observes splash removal. Neither
measures physical input latency.

Warm estimates in ms (n=2 per series, each metric sorted independently):

* `app-only` / `W` — stock Cubby 0.69.0 and Trail Mix 0.23.4:
  focus **6920/6937**, input **3518/3520**, reveal **3967/3973**.
* `gate-final` / `WVSUGN` — pre-release guarded server, fast safe loader and
  the exact Trail Mix 0.23.5 payload (`1368588`): focus **5014/5088**,
  input **1932/1980**, reveal **2237/2276**.

These distinct series cannot attribute gains to individual changes. In a
separate `game-only` check on the unchanged stock launcher, a late `cday5` save
took 3706 ms to leave title on 0.23.4 versus 2760 ms on the early optimized
candidate before the version bump (n=1 each).

In `gate-final`, focus took **9899 ms** with fresh caches (`VSUGN`) versus
**5212 ms** with only the per-test Mesa and GStreamer caches from a prior
clean disposable session (`MIVSUGN`, n=1 each). No production caches were
transferred. Do not preserve userdata or copy customer caches.
