# Stock Android USB provisioning (candidate, not hardware-certified)

`rocknix/provision.py` is the host-side **stock Android → internal Cubby**
transport. `rocknix/install.py` remains the separate SSH bundle installer for
an already-running ROCKNIX system. Neither a passing simulation nor an existing
Cubby/SD installation proves this stock-device path works end to end.

## Supported entry profile and limitations

The explicit `rg353v-android11` profile means the operator has independently
identified the physical handheld as the characterized RG353V. Its shared stock
Android firmware reports model `RG353P`, Android 11, and platform `rk3566` or
`rk356x` on the characterized units.
**Those Android strings alone do not distinguish the physical RG353V/RG353P.**
The characterized units used V1.20E, rooted `su 0`, root ADB recovery, and a
non-removable BJTD4R eMMC with exactly 61,071,360 or 61,079,552 sectors, or
BJNB4R with exactly 61,071,360 sectors. These are explicit model/capacity pairs;
BJNB4R at the other BJTD4R capacity is not supported. The BJNB4R stock identity
has been characterized over USB; that is not hardware acceptance of installation
or commissioning. The tool
intentionally rejects other MMC names/capacities rather than guessing compatibility. A present SD
card, unauthorized/multiple ADB devices, mounted internal partitions, battery
below 30%, unknown battery level, or missing recovery primitives stop the job.
The supported fingerprint is not a claim that every factory shipment exposes
ADB/root without interaction. A stock unit with locked/disabled ADB is a real
entry blocker, not an invitation to bypass or hide an authorization dialog.

Reflashing a unit that already runs Cubby does not exercise the factory
Android entry path. Root-mode properties, recovery mount utilities, USB
re-enumeration, DHCP/link configuration, and complete unattended installation
need to be checked on a genuinely stock unit. The host must already be able to
route the USB management address `169.254.170.2`.

## Inputs and read-only plan

Build a fresh production image for this device's eMMC CID with the operator's **public** management key.
The corresponding private client identity stays on the host. The image and
receipt must come from a trusted build/release channel: the receipt is a build
record, not a signature authenticating an arbitrary supplier's bytes. Select
the exact version and full source commit; do not select a date-only archive.

The operator performs these steps without handing setup work back to the customer:

1. Identify one authorized ADB serial and read its eMMC CID using checked
   shell-v2 (`adb -s SERIAL shell -T su 0 cat /sys/block/mmcblk0/device/cid`).
   The installer still independently checks model, capacity, mounts and CID.
2. Run the versioned production builder with `--device-cid THE_32_HEX_CID`
   **and** `--management-public-key /private/operator.pub`, then independently
   verify the result. Each build generates fresh disk/partition GUIDs,
   filesystem UUID/serial and matching boot/storage labels. No private key
   is embedded. Bound image names include a CID suffix; use distinct job outputs.
3. Pass that verified per-unit image to `plan`/`install` below. Unbound generic
   images and images built for another CID are refused before any write,
   including resume. Reconnect also checks the binding stored on actual media.

The binding and all media identities are recorded in the receipt and actual
`/storage/cubby/image-provenance/device.json`; FAT/ext4 and GPT audits compare
actual identifiers and boot references, not just the declared record. Public
release images have no CID or management key, and their release gate rejects
bound/provisioned artifacts. A generic public image is unique **per build**;
manual cloning is not the per-device fleet provisioning procedure.

Each newly built bound image also contains a random serial (`CB-` followed by
12 hexadecimal characters) and matching network hostname (`cubby-` followed by
the same characters in lowercase). Both appear in the audited
`/storage/cubby/image-provenance/device.json` as `network_identity`. Keep this
record with the commissioning receipt so the physical unit and network name
can be matched. Public images generate this record's network identity locally
on first boot, rather than sharing a prebuilt network name.

The standalone `/flash/cubby-device-identity` service runs after stock first-boot
configuration but before networking. It sets ROCKNIX's native `system.hostname`
setting and kernel hostname, which NetworkManager and Avahi use for DHCP/mDNS
(`cubby-xxxxxxxxxxxx.local` on networks with mDNS). The identity is outside both
release directories and customer state, so normal signed updates and clean
handoff preserve it. An intentional full reflash creates a new identity. Do not
clone a previously booted unit's disk or copy its provenance to another unit.

For example, from the project root (replace the paths and commit):

```sh
uv run --with pyfatfs==1.1.0 --with setuptools==80.9.0 --with pyyaml==6.0.3 \
  python -m rocknix.provision plan \
  --profile rg353v-android11 --serial STOCK_ADB_SERIAL \
  --image /path/to/verified.img.gz --manifest /path/to/verified.img.gz.json \
  --expect-version 0.35.0 --expect-commit FULL_40_CHARACTER_COMMIT \
  --public-key /private/operator.pub --identity /private/operator \
  --job /private/jobs/device-task
```

`plan` is the default action. It verifies the complete compressed image and
actual FAT/ext4 contents, checks the selected public key and matching private
client identity, hashes the entire uncompressed image, and probes the one
serial-bound stock device. It does **not** restart ADB as root, reboot, write
storage, or create a job checkpoint. The parent job directory must be private
to the host user (0700); private client keys must be usable without prompts.

Use the explicit `install` action with the **same arguments** after setup is
authorized. No separate confirmation prompt is shown; authorization to replace Android
must already be in place. Installation erases
internal Android; this procedure intentionally makes no backups. `--adb` can
select an existing platform-tools executable; it does not download one.

## Checked USB transport

Every remote shell command and binary stream uses serial-bound **`adb shell -T`
with shell-v2 framing**, never raw `exec-out`/`exec-in` or `shell -x`. Raw ADB
output does not convey remote exit status; `exec-out` also does not transmit host
stdin and combines remote diagnostics with binary output.

Before trusting shell commands, the installer checks the connected daemon's
`shell_v2` feature and executes a harmless binary-stdin echo / separate-stderr /
nonzero-exit probe. Missing support or mismatched framing blocks before image or
key transmission. The probe is repeated after root/reboot/wait transitions, so
stock Android support is not assumed to persist into recovery. Image/key stdin,
readback stdout, and remote diagnostics remain separate; failed remote commands
never authorize another stage. These semantics are covered by host regression
tests; confirm them with the stock/recovery daemon versions on the device.

## State and verification

1. Match exactly one authorized ADB serial and validate stock/hardware facts.
2. Atomically bind a locked host checkpoint to serial, profile, compressed image
   hash, version/commit, selected public key, and the actual eMMC CID.
3. Enter root Android recovery; re-probe identity, mounts (including by-name
   aliases), battery, capacity, absence of an SD card, and required tools.
   Recovery requires both ADB state `recovery` and `init.svc.recovery=running`;
   `ro.bootmode` may incorrectly remain `normal`. Transitions wait specifically
   for ADB's recovery state, then revalidate shell-v2 and root. A job may start
   in this verified recovery without `su`: direct root probes still collect and
   validate Android model/version/platform and eMMC identity before binding.
   The installer does not automatically unmount internal filesystems; a mounted
   recovery target still blocks writing.
   Require `blockdev --rereadpt /dev/block/mmcblk0` to succeed on the unmounted
   stock disk **before** writing, proving that this recovery/kernel supports
   the actual partition-table reread operation, not merely a help option.
   Also create and remove the private `/tmp/cubby-provision-storage` staging
   directory before writing, proving key-enrollment staging works without
   assuming Android recovery has `/run`. An existing destination, symlinked
   parent, or failed directory operation blocks before erasure.
   Unsupported recovery primitives block installation; they are not assumed
   to be available on every stock unit.
4. Stream gzip through recovery's pipefail-protected `gzip | dd`, fsync, check
   exit status, then read back **every image sector**. The SHA-256 covers the
   non-MiB-aligned final backup GPT sectors as well as the main range.
5. Reread the partition table again with checked `blockdev --rereadpt` after
   complete raw readback. Compare the kernel sysfs start/size for **both**
   partitions to the image's validated primary/backup GPT, rejecting missing,
   mismatched, duplicate, or extra partitions. Raw `dd` alone does not refresh
   Android's partition mapping; no mount or key enrollment occurs until this
   check succeeds.
6. Generate a unique SSH server key **on the host**, transfer it only through
   serial-bound root ADB to the written internal ext4 filesystem at
   `/storage/cubby/recovery/private/ssh_host_ed25519_key`, fsync/unmount, then
   remount read-only to verify the persisted private-key digest. This is an
   explicit per-device personalization **after** raw-image verification; the
   final personalized disk is not claimed to have the original raw-image hash.
7. Recheck eMMC identity and unmounted state, reboot, and reconnect to independent
   recovery SSH port 2223. Strict host-key checking pins the generated public
   host key, without TOFU, a password, or `StrictHostKeyChecking=no`.
8. Verify the expected image version/commit, same eMMC CID, and internal—not
   SD—boot/storage mounts. Report `commissioning_pending`, never customer-ready.

A USB disconnect, bad hash, tool failure, wrong storage identity or wrong live
image is a machine-readable `blocked` result. Child command output is never
included in errors. No host block-device pathname is accepted or written.
The SSH host key and checkpoints are private operational artifacts under the
job directory, not source files or image release assets. Preserve this directory
and pass an explicit `--serial` to resume after Linux no longer exposes ADB.

On resume in Android recovery, the tool re-probes the device and repeats the
entire raw write/readback and host-key enrollment; a stale `written` checkpoint
never skips verification. If reboot was already requested, resume only attempts
pinned SSH validation—it does not silently reflash a running Linux device.
Interrupted or failed transitions may require operator diagnosis; timeout is
never presented as a successful installation.

## Remaining commissioning gates

The transport itself does not commission the installation. The separate
commissioning tool below can check native services, test bench Wi-Fi/reboot and
clear test state, but does not install games, certify physical controls/audio/
sleep, exercise signed update rollback, or issue a customer acceptance certificate. Per-device bound builds prevent this installer from
reusing another unit's artifact, but do not certify factory USB access or
commissioning on real hardware. Do not claim this candidate
alone fulfills the plug-in-and-walk-away product contract.

## Commissioning and clean handoff

`rocknix/commission.py` continues an existing provision job whose stage is
`commissioning_pending`. It reuses that job's exclusive lock, CID/source/image
binding and enrolled recovery host key. It requires the operator's private SSH
identity and never uses password authentication, TOFU or a fresh host-key scan.
The remote module is supplied from the checked source checkout; use the same
checkout as the installation, not an unrelated downloaded script.

```sh
uv run python -m rocknix.commission check \
  --job /private/jobs/device-task --identity /private/operator
```

Every action first authenticates recovery SSH and checks the live version,
source commit, bound CID, physical eMMC CID and internal boot/storage mounts.
Automated checks include no failed systemd units, the actual early-artwork
marker and boot-progress result, idle/configured updater status at the expected
installed version with no pending trial, normal USB management connectivity,
and controller/audio/power device presence. These presence checks **do not**
certify working buttons, audible sound, game saves or sleep/wake.

The optional `bench` action accepts one JSON object containing `ssid` and
`password` on **stdin only**. Pipe them directly from a credential
store; do not type them into shell command
arguments or save them as a job artifact. Do not use an example containing real
credentials. The action scans and connects through Cubby's native network
socket, checks the persisted native Wi-Fi flag, records only newly created
profile UUIDs, requests a reboot and verifies a new authenticated boot ID and
internet connectivity afterward. No raw `nmcli` join substitutes for Cubby's
setup code. Recovery remains on USB throughout.

```sh
# stdin is supplied directly from a credential store:
uv run python -m rocknix.commission bench \
  --job /private/jobs/device-task --identity /private/operator
```

Read-only service-readiness probes wait up to 240 seconds at entry and after a
reboot: independent recovery may answer before normal management finishes
starting. The same deadline bounds each SSH probe. A new boot ID alone is not a
pass; all required native checks must become true. Explicit unhealthy checks
that never clear report `commissioning_readiness_timeout`; failure to observe a
new boot reports `commissioning_reboot_not_observed`. SSH authentication and
native target-validation failures stop immediately. Connect, reboot and handoff
mutations are never repeated by the readiness loop.
Every successful snapshot is validated before comparing boot IDs: the expected
internal-device identity, nonempty boot identifier, complete boolean checks and
canonical profile UUID list must be present. Empty or malformed snapshots fail
terminally even when the device still reports its pre-reboot boot ID.

After validating the target, the native snapshot reports missing/refused/timed-out
updater sockets, missing boot markers, unavailable systemd queries and not-yet
enumerated hardware as false readiness checks. These responses use the same
bounded wait; missing or malformed target identity, permission failures and
invalid service responses remain terminal rather than being disguised as boot
timing.

A `check` after interruption resumes a recorded reboot-pending phase. An
interruption during connection before the created profile can be recorded is
**blocked for diagnosis**, not silently adopted or wiped. A changed profile
baseline also blocks. Credentials are not written in the host checkpoint,
receipt, SSH argv or error output. NetworkManager's temporary native keyfile
necessarily contains the credential until handoff deletes that owned profile.

After software/game/physical tests, explicitly run:

```sh
uv run python -m rocknix.commission handoff \
  --job /private/jobs/device-task --identity /private/operator
```

Handoff validates the target again, rejects symlinked/special state entries and
unowned Cubby network profiles, stops `essway.service` (including its native
network helper), deletes only recorded bench profile UUIDs and contents of
`/storage/cubby/state`, and verifies that state is empty **while quiescent**.
This removes installed test games, saves, players, browser profile/cache and
network-onboarding progress: the runtime binds this exact directory as its
persistent HOME. It preserves release/update records, build/device provenance,
management/recovery keys and unrelated non-Cubby profiles. It then restarts the
launcher; normal empty-install browser files may be recreated. A failed cleanup
leaves commissioning blocked and may leave the launcher stopped for diagnosis;
it does not switch off independent recovery.

The receipt is stored atomically inside the private job checkpoint and printed
without credentials. It records the installation binding (including image
hash), CID, boot IDs, automated checks, bench reboot evidence and clean-handoff
result. `customer_ready` deliberately remains false, with physical controls,
audible speaker, sleep/wake, game-save persistence and signed update/rollback
listed as pending. This bounded tool does not execute a test-game harness or
signed trial/rollback and cannot certify those gates from source tests. The
operator must retain separate actual-device evidence and finish those gates
before customer handoff. It does not accept arbitrary operator flags to turn
pending tests into passes.

### Commissioning after a signed update

The original install journal remains bound to the original image version, source
commit and hash. Do not rewrite that binding to pretend an update was a reflash.
Signed update manifests do not carry a source commit. After verifying the
signature and publication provenance of an immutable release's `manifest.json`
(app) or `update.json` (platform), supply that exact manifest explicitly:

```sh
uv run python -m rocknix.commission check \
  --job /private/jobs/device-task --identity /private/operator \
  --release-manifest /private/verified-release/update.json
uv run python -m rocknix.commission handoff \
  --job /private/jobs/device-task --identity /private/operator \
  --release-manifest /private/verified-release/update.json
```

Use the manifest for the installed kind, not a different legacy/platform variant
of the same version. This option does not download a manifest or verify its
signature: independently authenticate the release bytes first. Native checks
still require the original build provenance, CID binding and internal mounts,
then compare the complete active manifest and every app file's inventory, size,
mode and SHA256 before cleanup. Missing, extra, modified or symlinked app files
block commissioning. Native launchers disable Python bytecode writes so normal
imports do not add unsigned caches to a fresh signed release. Existing unsigned
`__pycache__` files remain a failed inventory check, not trusted release bytes.
Readiness checks use the active update version; receipts
retain the original image `binding` and report `active_release` separately as
version, sequence and SHA256 of sorted, compact JSON metadata. They never invent
an active source commit. All trial, ownership and pending-acceptance guards
continue to apply. Without this option, the original image-only behavior is
unchanged.
