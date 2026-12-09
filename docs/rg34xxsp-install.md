# Cubby Arcade on Anbernic RG34XXSP

The **RG34XXSP** has a 720×480 panel. Memory revisions must be checked on the
actual unit. Its ROCKNIX device-tree
identity is `Anbernic RG34XX-SP`. It is not the RG-SP, RG35XXSP, or RG353V.
Those images and the RG353V eMMC/USB provisioning procedures do not apply.
Cubby runs from the TF1/OS microSD card; retain a complete backup of the original
working card and preferably install onto a spare reliable 16 GB or larger card.
Flashing erases the selected card.

## Compose an exact-source candidate

The model and memory are explicit. Both `ddr3` (LPDDR3) and `ddr4`
(LPDDR4) are supported using separately pinned official ROCKNIX images. The
default `standard` panel uses
`sun50i-h700-anbernic-rg34xx-sp.dtb`. The separate `--panel v2` profile uses
`sun50i-h700-anbernic-rg34xx-sp-v2-panel.dtb`. Select from the working firmware
or confirmed panel revision, not the case or screen dimensions. Original stock
firmware reporting `lcd_driver_name=rg34xxsp_v1` identifies the standard panel.
Memory selection must come from the **working stock card's early boot0**, not
its Linux device tree or advertised model specifications. A stock device tree
can report `dram_type=8` while both active boot0 copies actually specify type 7
(LPDDR3). This mismatch caused a no-boot DDR4 candidate on a real RG34XXSP.
The production builder requires `--stock-boot-prefix` pointing to a regular saved
working-card prefix containing both boot0 copies (at byte offsets 8192 and
262144, including their full payloads). It checks their magic, lengths, exact
agreement, and DRAM type at offset `0x3c` within each copy, and rejects a selected
memory that does not match. Type 7 (LPDDR3) selects `ddr3`; type 8 (LPDDR4)
selects `ddr4`. Keep the original full-card backup before flashing.

Both DTBs, each memory-specific bootloader prefix, kernel and system filesystem
are pinned to audited ROCKNIX 20261101 inputs. DDR3 also requires the pinned
`sun50i-h700-anbernic-rg35xx-2024-ddr3.dtbo` voltage overlay and matching
`FDTOVERLAYS` configuration supplied in the official DDR3 image. Never change
only the panel DTB or relabel a DDR4 image as DDR3.

From clean committed source, with `VERSION` equal to the package version:

```sh
unshare --map-auto --map-root-user uv run rocknix/production_image.py \
  --model rg34xxsp --memory ddr3 --panel standard \
  --stock-boot-prefix /private/path/working-stock-boot-prefix.bin \
  --rocknix /path/to/ROCKNIX-H700.aarch64-20261101-DDR3.img.gz \
  --rootfs /path/to/rootfs-gtk4-kiosk.tar.xz \
  --expect-version "$VERSION" --output-directory /path/to/candidate
```

This example is for boot0-confirmed LPDDR3; use `--memory ddr4` and the official
DDR4 input only when boot0 confirms LPDDR4. The filename includes RG34XXSP,
memory profile, panel, version and exact commit. It has a
matching `.img.gz.json` receipt and `.img.gz.sha256` checksum. The receipt is not
a signature; select the trusted source commit independently. Verify both actual
filesystems and compressed bytes before selecting a physical disk:

```sh
uv run rocknix/production_image.py verify \
  --image /path/to/IMAGE.img.gz --manifest /path/to/IMAGE.img.gz.json \
  --expect-version "$VERSION" --expect-commit "$COMMIT" --public
```

Images start without installed games, customer profiles/saves or Wi-Fi secrets.
Boot uses stock ROCKNIX networking, input, lid and sound services. The signed
launcher selects the pinned runtime's Mesa/Panfrost path for this exact model,
not the RG353V's kbase library mounts or DMA-heap sandbox adapter. This preserves
the WebKit sandbox. Every host continues to mount the same Cubby core.

## Private commissioning access

For an individually managed card, optionally add
`--management-public-key /private/path/operator.pub`, using a separate private
output directory. Only the public key is accepted. Never use a private key or
clone another customer's card. Do not pass `--device-cid`: this model has no
eMMC provisioning target. Omit `--public` when verifying this private artifact;
public verification deliberately rejects any management keys.

Normal management uses SSH port 2222 after Cubby starts; the FAT-backed recovery
listener uses port 2223 independently of a working Cubby app, including when
`CUBBY-DISABLED` is present. These optional listeners use the connected Wi-Fi;
this does not promise an RG353V-style USB diagnostic connection. The services
generate separate private host keys on the device, never inside a distributable
image. `CUBBY-MANAGEMENT-DISABLED` on FAT disables both listeners. Enroll and pin
the actual device's host keys before unattended management.

## Boot, updates and recovery

Flash with read-back verification, safely eject, insert into TF1/OS with the
handheld powered off, then boot with the lid open. Allow initial storage resize
and its automatic reboot to finish. Use adult Wi-Fi setup; install games from
the shared Store. Games and saves are available offline after installation.

Cubby updates must include a signed, exact-runtime hardware declaration bound to
the native model/GPU/host-policy/updater files. RG353V-only updates are refused
before activation; merely being signed does not make an update compatible.
The app updater does not update ROCKNIX, the kernel, bootloader or panel DTB.
An authenticated older feed may report up-to-date for a newer composed image;
installation still enforces the image's anti-replay floor.

To start stock ROCKNIX temporarily, create an empty `CUBBY-DISABLED` file on the
visible FAT boot partition while powered off. Remove it to re-enable Cubby.
This preserves games/saves; reflashing does not.

## Customer acceptance is a separate hardware gate

Build receipts retain `hardware_validated: false`. A successful build, filesystem
audit or simulated compositor does not establish actual hardware operation.
For the exact artifact and unit, record cold boot/resize, accelerated rendering,
all controls, speaker/headphone sound, brightness/volume, Wi-Fi setup and reboot
reconnect, Store install, offline game launch and saved-game persistence, lid
sleep/wake, independent recovery access, compatible signed update and rollback.
Remove only commissioning-owned games, saves, profiles and bench network data
before handoff, preserving any deliberate customer setup. Record exact source,
image checksum, device/panel and observed results; do not call an untested card
customer-ready.
