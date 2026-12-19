# Lean RG34XXSP bench image

This is an opt-in **bench derivative**, not a sale release. It keeps the pinned
H700 kernel and memory-specific boot chain, Sway, PipeWire, Panfrost, USB,
Wi-Fi, lid and first-boot resize. The shared read-only SYSTEM is rebuilt
from a pinned input with an exact exclusion list in `rocknix/lean_system.py`.
That list removes the large emulator payloads and associated mount units,
Wine/Box, shaders, sync tools and upstream install reporting. Keep the stock
launcher as a rescue shell for now; it no longer has all the emulators.
The normal app updater still cannot replace SYSTEM or the kernel.

## Iterate on SYSTEM without flashing

Build as a mapped root in a clean checkout, not with sudo. Reproduced using
squashfs-tools 4.7.5 and zstd 1.6.0 on Linux. Use a fresh output path.
Only the SquashFS output is intended to be byte-reproducible; individual
cards still get distinct filesystem identifiers and build records.

```sh
mkdir -p .cache/bench
unshare --map-auto --map-root-user uv run --no-project --with pyfatfs==1.1.0 \
  --with setuptools==80.9.0 python -m rocknix.lean_system \
  --rocknix "$DDR4" --memory ddr4 --output .cache/bench/SYSTEM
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
The 16 MiB prefix, 512 MiB FAT and 2 GiB ext4 seed total 2,576 MiB. The seed
must grow before use. Verify actual cold boot, resize/reboot, actual panel,
hardware services, recovery and signed update/rollback on a spare, verified card
before considering a production change. Never switch a live mounted boot card
to a host reader. Full unattended early-boot recovery requires independent
card access and control of reset/power, not just a USB data or charge cable.
