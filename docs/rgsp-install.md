# Cubby Arcade on Anbernic RGSP

This image targets **RGSP (RG-SP), with the 720×480 display**. It is not an
RG35XXSP image. Do not flash it to an RG353V or internal storage.

The card contains ROCKNIX H700, the ARM64 browser runtime, and Cubby. It starts
clean: no prior player's profiles, saves, games, Wi-Fi credentials, or management
keys. Adult Wi-Fi setup comes first; install games from Cubby's Store afterward.
Installed games and saves remain on the card and can be used offline.

## Choose the image

RGSP firmware has separate **DDR3 and DDR4** memory variants. Use the variant
matching the handheld's working firmware or confirmed hardware revision. The
screen and case alone do not identify memory type. If it is unknown, preserve
the working original card and establish the variant before flashing a spare.
Each variant includes its matching upstream bootloader and DDR3 overlay when
applicable; do not swap only the device-tree file or bootloader between images.

The filename identifies the model, memory variant, Cubby version, and source
commit: `Cubby-Arcade-RGSP-DDR3-v<VERSION>-<COMMIT>.img.gz` (or `DDR4`).
Keep its matching `.img.gz.json` build receipt and `.img.gz.sha256` checksum.

## Flash and first start

You need a charged RGSP, a reliable **16 GB or larger** microSD card, and a
computer with a card reader. Use a spare card to retain the working original.

1. Check the download against its checksum. On Linux, run
   `sha256sum -c <IMAGE>.img.gz.sha256` from the download directory.
2. Open [balenaEtcher](https://etcher.balena.io/), select the `.img.gz`, and
   carefully select the spare microSD card. Flash it with verification enabled.
   **Flashing erases the selected card.** No decompression or second installer
   is needed.
3. With the handheld powered off, put the card in **TF1/OS**, open the lid,
   and power on. Allow the initial storage expansion and automatic reboot to
   finish without interrupting power.
4. Complete adult Wi-Fi setup. Cubby opens with a fresh default player and an
   empty library. Add players and install games through Cubby.
5. If physical button labels do not match, use controller setup in the adult
   settings. The saved calibration also applies to Wi-Fi and Updates.

## Updates and recovery

The adult Updates page handles **Cubby updates**, not ROCKNIX, kernel, or
bootloader upgrades. RGSP updates must explicitly declare compatible hardware
support in their signed payload; a publisher signature alone does not make an
RG353V-only release suitable for RGSP. Games update separately through Cubby.

To temporarily return to stock ROCKNIX, power off and open the card's visible
boot partition on a computer. Create an empty file named `CUBBY-DISABLED`
(without `.txt`), safely eject, and reboot. Remove the file to re-enable Cubby.
This does not erase games or saves. Reflashing does.

The RG353V maintenance/eMMC installer and its USB diagnostic procedures are
**not RGSP installation instructions**. The complete SD image is the RGSP route.

## Verification boundary

Build receipts record exact source/input hashes and `hardware_validated: false`.
Filesystem audits, ARM executable probes, and browser simulations do not prove
physical RGSP operation. Before describing a card as hardware-accepted, check
first boot/expansion, Wi-Fi association, Store install and offline play, each
physical control, sound/headphones, brightness/volume, lid sleep/wake, saved
profiles/games, and a compatible signed update with rollback on the actual unit.

## Maintainer composition

Use the clean committed source checkout and its package version, the pinned
ROCKNIX H700 20261101 image for the selected memory, and the pinned GTK4 runtime:

```sh
unshare --map-auto --map-root-user uv run rocknix/production_image.py \
  --model rgsp --memory ddr3 \
  --rocknix /path/to/ROCKNIX-H700.aarch64-20261101-DDR3.img.gz \
  --rootfs /path/to/rootfs-gtk4-kiosk.tar.xz \
  --expect-version <VERSION> --output-directory /path/to/output

uv run rocknix/production_image.py verify \
  --image /path/to/IMAGE.img.gz --manifest /path/to/IMAGE.img.gz.json \
  --expect-version <VERSION> --expect-commit <FULL_COMMIT> --public
```

For DDR4, change both `--memory` and the upstream filename. Do not use a
provisioning key or device CID for a shareable image. The independent verifier
checks the actual FAT/ext4 filesystems and active payload as well as compressed
bytes. The JSON receipt is not a publisher signature: obtain it and the image
from the trusted sender and independently select the expected source commit.
