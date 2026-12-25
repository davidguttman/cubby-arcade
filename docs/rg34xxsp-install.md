# Cubby Arcade on Anbernic RG34XXSP

See also the [opt-in lean bench profile](lean-sp.md) for isolated USB trials and compact test images.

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
or direct boot/display testing, not the case, screen dimensions, or stock panel
label. One commissioned unit reports `lcd_driver_name=rg34xxsp_v1` in stock
firmware but renders vertical lines with ROCKNIX's standard DTB and a clear
launcher only with its official **v2** DTB. That unit's two stock boot0 copies
both specify LPDDR3/type 7 at 672 MHz. Fully shut down before swapping cards:
early no-light attempts were also affected by uncertain cold power state, so
the observations do not isolate every failure to memory selection alone.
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

From clean committed source, with `VERSION` equal to the package version, build
the standard **`2,000 MiB` `256 KiB` startup-sorted `SYSTEM`** (`h700-lean-bench-v2-256k`)
RG34XXSP sale image (unpacked pinned WPE runtime; omit `--squashfs-runtime`):

```sh
unshare --map-auto --map-root-user uv run --no-project --with pyfatfs==1.1.0 \
  --with setuptools==80.9.0 python -m rocknix.lean_system \
  --rocknix /path/to/ROCKNIX-H700.aarch64-20261101-DDR3.img.gz --memory ddr3 \
  --layout 256k-sorted --output /path/to/SYSTEM-256k-sorted

unshare --map-auto --map-root-user uv run rocknix/production_image.py \
  --model rg34xxsp --memory ddr3 --panel standard \
  --stock-boot-prefix /private/path/working-stock-boot-prefix.bin \
  --rocknix /path/to/ROCKNIX-H700.aarch64-20261101-DDR3.img.gz \
  --rootfs /path/to/rootfs-gtk4-kiosk.tar.xz \
  --lean-system /path/to/SYSTEM-256k-sorted \
  --expect-version "$VERSION" --output-directory /path/to/candidate
```

This example is for boot0-confirmed LPDDR3; use `--memory ddr4` and the official
DDR4 input only when boot0 confirms LPDDR4. The filename includes RG34XXSP,
memory profile, panel, `LEAN-BENCH-256K`, version and exact commit. It has a
matching `.img.gz.json` receipt and `.img.gz.sha256` checksum. The receipt is not
a signature; select the trusted source commit independently. Verify both actual
filesystems and compressed bytes before selecting a physical disk:

```sh
uv run rocknix/production_image.py verify \
  --image /path/to/IMAGE.img.gz --manifest /path/to/IMAGE.img.gz.json \
  --expect-version "$VERSION" --expect-commit "$COMMIT" --public --lean-bench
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
`CUBBY-DISABLED` is present. These optional listeners use connected Wi-Fi or
native USB networking. The image also starts the read-only USB diagnostics at
`http://169.254.170.2:8765/status` independently of Cubby, using ROCKNIX's prepared
NCM gadget and its `gadget` interface. `CUBBY-USB-DISABLED` opts out of automatic
USB diagnostics. The pinned H700 firmware includes the MUSB OTG controller,
NCM/configfs support and native `usbgadget` startup; actual cable enumeration,
status access, opt-out and recovery with Cubby stopped remain hardware gates.
This does not apply the RG353V-specific Wi-Fi chip retry to H700. The services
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

For wireless sound, see [Bluetooth headphones](bluetooth-headphones.md).

## Customer acceptance is a separate hardware gate

The native `rocknix/device/commissioning.py` actions accept an explicitly enrolled
RG34 target over pinned recovery SSH. Its `expected` record must contain the
exact `model` (`Anbernic RG34XX-SP`), image `version` and `commit`, the **actual
SD card's** 32-character lowercase `cid`, Cubby `serial` (`CB-` plus 12 uppercase
hex digits), and observed `flash`/`storage` device paths. The latter must be
partitions 1 and 2 of the same `mmcblkN` card. Native checks require sysfs card
type `SD`, matching CID, the stored Cubby serial, and explicitly unbound
(`device_cid: null`) provenance. The kernel `removable` flag is separately pinned:
older expectations require `1`; an operator may explicitly enroll `"removable": "0"`
when that exact SD slot reports `0`, as this unit does. A missing, invalid or
mismatched flag still fails validation; `0` never authorizes MMC/eMMC media.
Enroll these observations only after
verifying the image receipt, physical card and pinned SSH host identity; do not
invent an eMMC binding or reuse another unit's enrollment. The RG353V default
continues to require its existing bound eMMC CID and fixed partition pair.

The native snapshot and host `validate_snapshot()` support this expected record;
the existing `rocknix/commission.py` CLI's stock-provision journal workflow still
requires an RG353V internal-install checkpoint and is **not** an RG34 installer
or automatic commissioning entry point. Do not fabricate that checkpoint.
RG34 boot images use the separate full-bleed 3:2 composition and 720×480 rasters in
`rocknix/splash/rg34xxsp/`, not a padded/stretched RG353V splash. Progress and
model-specific stars animate on both framebuffer and Wayland; see
`rocknix/splash/README.md` for deterministic asset regeneration. Physical boot
appearance still needs checking on the built image.
RG34 artwork presence checks use 720×480 and management checks test the local
listener rather than assuming an RG353V USB address. Listener, input/audio device
presence and updater-idle checks are not proof of remote reachability, working
controls/sound, a compatible published update, or customer readiness.

### Read-only power route evidence

The guarded RG34 native `snapshot` additionally returns a `power` diagnostic.
It validates the enrolled card/model/release **before** probing. This is evidence
collection for a later power adapter, not power parity or a hardware acceptance
pass; it does not change `rocknix/device/power.py`, the RG353V snapshot contract,
native suspendmode, logind, or RTC configuration.

The diagnostic reads only:

- `/sys/power/mem_sleep` and `/sys/power/state`: original text, read status,
  supported tokens and the explicitly bracket-selected memory sleep mode.
  Missing/malformed selection is unknown, not evidence of fake suspend.
- The two power settings in `/storage/.config/system/configs/system.cfg`:
  `system.suspendmode` and `system.suspend.enable`, with the pinned
  `/etc/profile.d/001-functions:get_setting` precedence. For each requested key,
  `system.<key>`, `<key>`, then `global.<key>` are searched; the first occurrence
  of the first nonempty key wins. Thus `system.system.suspendmode` can override
  `system.suspendmode`. Only matching entries and their provenance are returned;
  passwords and unrelated configuration are never included. Conflicting duplicate
  entries are conservatively unknown rather than repaired.
- `systemd-analyze cat-config systemd/sleep.conf`: only explicit `[Sleep]`
  `AllowSuspend`, `SuspendState`, and `MemorySleepMode` assignments and their
  source filenames are retained. Defaults/comments are not treated as effective
  evidence. Differing repeated directives remain ambiguous instead of attempting
  to emulate all systemd list/override semantics.

No profile scripts, `suspendmode`, or fake-suspend scripts are executed: sourcing
`/etc/profile` can create directories and execute arbitrary user profile hooks.
No suspend, RTC writes, service changes or settings writes are performed.

| `power.route` | Required consistent observed configuration |
| --- | --- |
| `hardware_deep` | Explicit `mem`, `AllowSuspend=yes`, `SuspendState` starts with `mem`, kernel supports `mem`, selected `[deep]`; any explicit `MemorySleepMode` agrees. |
| `hardware_other` | Consistent explicit `freeze`/`standby` supported by the kernel, or explicit `mem` with a selected non-deep mode. |
| `configured_fake` | Explicit `off`, `AllowSuspend=no`, fake-suspend enabled. An absent enable setting uses the pinned script's explicit default `1`, recorded as `effective` with `default_source`. Explicit disabled/malformed/conflicting enable is unknown. |
| `unknown` | Necessary facts missing, malformed, unavailable, unsupported or conflicting; inspect `power.issues` and source-specific statuses. No fallback to fake is inferred. |

These names describe a **configured route**, not verified behavior of power/lid
buttons or a completed hardware suspend. `power.validation` always reports
`suspend`, `rtc_wake`, and `dark_wake` as `unverified`. Runtime logind state,
inhibitors, actual event handling, resume/display recovery, RTC alarms, wake
attribution and battery behavior still need direct hardware evidence. Diagnostic `power` does not add a passing
commissioning readiness check or mark a card customer-ready.

The runtime reuses this same read-only classifier when selected deep sleep is
absent. A positively configured `hardware_other` route now receives the shared
logind sleep/save acknowledgment, Cog freeze/thaw, idle/busy/external-power policy,
and display/audio restoration. Lid switch transitions count as activity; logind
still owns the lid action and native H700 post-suspend hooks remain intact.
An observed lid opening also disqualifies an unattended timer wake, independently
of power-key events. If a dark re-suspend is already underway, the opening is
remembered through it and restores the session at resume without another suspend
request. This event handling still needs physical lid/RTC acceptance testing.
`configured_fake` and `unknown` remain stock-owned, without Cubby inhibitors or
a competing suspend/shutdown timer. No settings are changed by this selection.

Ordinary hardware lifecycle is separate from timed battery protection: the
non-deep adapter **never reads IRQ counts or arms/clears RTC alarms**, never
classifies a wake as an unattended dark wake, and always restores the session
on resume. This is not full power parity: asleep drain estimation and low-battery
shutdown still need a proven device-specific timed-wake path. The existing deep
RG353V path is unchanged. Neither a route classification nor unit tests establish
physical button/lid operation, speaker recovery, or customer readiness.

On timed routes, a DBus resume notification can arrive before the evdev lid-open
event. Before classifying a dark wake, and again after reading the battery before
shutdown or re-suspend, the runtime reads kernel `SW_LID` state with `EVIOCGSW`.
The sysfs switch capability identifies lid devices, not model names. An open lid
or missing/unreadable switch evidence restores the session instead of taking the
dark path. Devices proven to have no lid switch retain the existing RTC behavior;
ordinary non-deep resumes do not run this dark-wake probe. This is read-only input
reconciliation, not evidence of working RTC or physical suspend on this unit.

The pinned H700 SYSTEM (`sha256`
`34ffff4a7247e119ce502045771ebd8debcfb377dfdc8ea9e6eeab055c2916fd`)
was inspected directly. Its
`/usr/lib/autostart/quirks/platforms/H700/030-suspend_mode` migrates the former
`off` quirk and defaults an absent mode to **`mem`**. `/usr/bin/suspendmode`
writes `/storage/.config/sleep.conf.d/sleep.conf`, reached through
`/etc/systemd/sleep.conf.d`; native logind defaults power/lid to `suspend`.
`rocknix-fake-suspend` exits unless mode is explicitly `off` and fake suspend is
enabled. A model name, H700 defaults, script presence, or failure to observe
`[deep]` therefore does **not** prove fake suspend. Actual unit `mem_sleep` and
sleep/wake behavior remain unknown until collected from that unit.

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


### H700 timed-wake characterization gate

The observed RG34XXSP exposes system-time `rtc0` (`rtc-pcf8563`) without a
wakealarm, and a separate `rtc1` (`sun6i-rtc 7000000.rtc`) with one. The shared
native power/probe adapter selects the **unique alarm-capable RTC**, pins its
name/resolved sysfs identity, uses relative `+seconds` alarms despite the RTC's
incorrect calendar, and clears only its own unchanged alarm. Existing foreign
alarms are preserved. Missing/ambiguous RTC or characterized IRQ sources disable
timed-wake classification; IRQ counts include CPU columns only.

For H700, `rtc_wake_verified` defaults to **false** in `power.json`; only the
literal JSON boolean `true` enables runtime alarms. Enable it only after a
successful bounded RTC wake characterization on **this same unit**, recorded
with pre/post RTC/power/lid IRQ and boottime evidence. Selected `[deep]`, an empty
wakealarm, or an accepted alarm write are not that proof. Until then ordinary
logind lifecycle/idle sleep remains available but asleep battery protection is
not certified.

The opt-in detached `sleep_probe.py` uses the same RTC adapter and verifies the
opened `KEY_POWER` input descriptor rather than requiring an RG353V input name.
On H700 it separately owns a 30-second recovery alarm while runtime alarms stay
gated off, and requires an actual suspend interval plus a new RTC IRQ without
power/lid IRQ changes. Its output includes `rtc_wake_evidence` and explicitly
leaves `dark_wake_verified: false`: this first characterization does not certify
dark battery measurements, physical switches, or complete power parity. Preserve
its recorded evidence and run the remaining human-wake, dark-wake, battery and
audio/display acceptance checks before customer handoff.

### Opt-in dark-wake policy bench probe

`rocknix/device/dark_wake_probe.py` is an acceptance tool, not an automatic
commissioning checkpoint. Run only after installing a reviewed compatible
runtime and retaining this unit's successful RTC-only bright-restoration proof.
Supply `--reviewed-runtime` JSON containing exact SHA-256 values for
`rocknix/network.py`, `runtime/native/rg353v/device/power.py`, and its sibling
`commissioning.py`; `--rtc-proof` points to the retained native sleep-probe JSON.
The installed runtime must match these values, including the probe's power and
commissioning siblings. It does not modify signed release files.

Start `preflight` or `run` with `--mode resuspend` or `--mode low-battery` under a
separate systemd service with `RuntimeMaxSec=150` (or 180) and pass its exact name
with `--unit`. Keep the lid open initially. After the emitted
`ready_for_physical_lid_close` stage, **physically close the lid**; the probe must
capture real closed-switch evidence before the first suspend. Never inject or
override lid state. Kernel RTC failure cannot be recovered by a userspace timer;
the retained prior proof is mandatory and a physical recovery path must remain
available.

The probe temporarily creates exclusive settings and simulated battery fixtures:
70%, discharging for re-suspend; 9%, discharging for low-battery **dry run**. It
uses only the runtime-owned RTC alarm. Success requires real suspended-time and
RTC-only IRQ evidence, the corresponding policy log, actual dark/muted state,
and stopped browser processes during re-suspend. Re-suspend additionally needs
a second real sleep interval and bright recovery. The dry-run policy is never
allowed to invoke real shutdown. Cleanup stops the bench-configured session,
restores display/audio, removes only unchanged owned settings/fixtures, restarts
normal defaults and verifies no armed alarm. The probe never adopts or clears an
alarm merely because it observes one: only the running power helper owns its
alarms. Any alarm remaining after recovery is preserved and fails acceptance,
while display/audio and unchanged probe settings are still restored. Changed
state is preserved and reported as failure. Save the full result, not only the
exit status.

This verifies policy with **simulated battery readings**, not physical switches,
real drain calibration, physical speaker quality, or complete customer parity.
The tool deliberately refuses old installed runtimes and unavailable evidence;
copying a new power helper beside the probe is not a runtime update.
### Signed bench acceptance candidates

The existing **Cubby builds and releases** Actions workflow has an opt-in manual
`bench` mode, restricted to `rg34xxsp-customer` and an exact reviewed
`approved_sha`. It builds three **good-code** signed temporary acceptance
candidates (`0.62.1-rg34bench.1`–`.3`, sequences 620003–620005), not product
releases or a second release counter. A normal 0.63.0 release remains newer.
The mode does not run desktop signing, create tags/releases, or advance stable.
It refuses a changed base version until this narrow acceptance plan is reviewed.

The existing Actions signing secret stays in a private runner temporary file,
is checked against the tracked release public key, and is removed on exit.
Artifacts contain only signed archives/manifests and source/hash receipts.
Artifacts in this public repository are **not private**: authenticated repository
readers may download them. Do not put credentials or deliberately broken software
in these builds. Exercise failed-trial recovery by interrupting the good
candidate's session on the bench unit, never by publishing a broken stable build.

The archive URLs deliberately use `bench.invalid`; they are not a delivery feed.
Authenticated Actions downloads require a separate signed-offline acceptance
harness retaining the updater's normal signature, inventory, sequence, staging
and rollback checks. This does **not** prove normal feed transport. Customer
acceptance still requires a genuinely newer compatible release through the
normal trusted production route, persisted saves, rollback, and a subsequent
good update. Never edit signed installed files or trust to force bench access.

### Signed-offline bench staging (not public-feed acceptance)

`rocknix/device/offline_stage.py` is an opt-in external bench helper. Copy it
and the reviewed sibling `commissioning.py` to a separate bench directory over
pinned recovery SSH; never copy over installed release or trust files. Supply a
previously enrolled expectation JSON containing:

- `target`: the full commissioning identity expectation (including explicit SD
  removable value; for a signed installed release, include its verified
  `release_manifest` as required by commissioning).
- `current`: the exact enrolled relative `current` link (`releases/...`).
- `record`: the complete observed installed `updates/record.json`, including its
  sequence and any rejected candidates.
- `hashes`: operator-verified SHA-256 values for exactly
  `current/app/rocknix/updates.py` and `updater/coordinator.py`.

Run from a clean environment, outside the installed release, as native root:

```sh
python3 -I /storage/cubby/bench/offline-stage/offline_stage.py \
  --expect /storage/cubby/bench/offline-stage/enrolled.json \
  --artifacts /storage/cubby/bench/signed/candidate-1 \
  --stage-signed-offline-bench
```

The artifacts directory must contain downloaded `update.json`,
`update.json.sig` and `platform.zip`. The helper exclusively locks its own bench
operation, pins the enrolled state, stops `essway`, and imports the **installed**
coordinator without writing bytecode into the installed release. A stopped
`failed` state (for example, launcher exit 143 on SIGTERM) is accepted only with
systemd reporting zero main/control PIDs and no remaining processes in the
service's captured control group or descendants. PID enumeration is corroborated
by the mounted kernel hierarchy: cgroup v2's `cgroup.events` must report
`populated 0` (including descendants), or the kernel must have removed the group.
Retained v1 groups fail closed because they lack an equivalent atomic population
indicator; a verified removed v1 group is acceptable. Missing, ambiguous or
changing mount/population evidence refuses staging. The helper rechecks both
systemd state and native population; it does not clear failure diagnostics or
change restart policy.
Only feed and archive transport are substituted. The installed coordinator still authenticates
signatures and checks sequence, hardware inventory, archive contents and runtime;
the signed runtime must match that installed coordinator's pinned baseline
`RUNTIME`. After authenticating the candidate and checking its hardware inventory,
the helper calls the installed coordinator's normal `Manager.layout()` policy.
This permits a composed image's first update to migrate its existing embedded
`current/rootfs` into `runtimes/<RUNTIME>` and replace it with the ordinary shared
runtime link. It does not fetch a runtime or manually edit release metadata,
`current`, or trust. The helper then requires that exact shared runtime to remain
active before normal staging. Already-shared baselines use the same path.
Unknown downloads, pending trials, and unrelated staged candidates are refused.
`essway` is restarted even when staging fails; existing inactive applications
are not started.

A successful result only means **staged**. The normal restarted coordinator must
reconstruct the candidate, and the ordinary update socket's `apply` action must
activate it. Do not call `confirm`, inject readiness, edit trust, or flip `current`
manually. After the first confirmed candidate, cold-boot before trial rollback
testing so the installed guard is used. Use good signed candidates, interrupt only
the verified matching trial session, then verify rollback/save persistence and a
subsequent good update. None of this proves production HTTPS delivery: a newer
compatible release through the ordinary trusted feed is still required.
