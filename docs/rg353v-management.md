# Optional native management

Consumer images do not enable an SSH shell. For an explicitly managed device,
an adult provisions **public keys only** in
`/flash/cubby-setup/authorized_keys`. The file accepts bare OpenSSH public keys
(Ed25519, RSA, or NIST ECDSA), optionally with comments; authorized-key options
are not accepted. Keep the corresponding private identity on the administrator's
computer, never in an image or release. Missing, malformed, or unreadable keys
leave management disabled and do not change USB state.

Once the running signed release has passed its update trial, the native network
helper listens on **port 2222** on the **USB link only** (IPv4 and IPv6): the socket
is bound to the `gadget` interface and each connection is handed to its own `sshd -i`.
Nothing listens on Wi-Fi, so a unit in someone's home is reached only by whoever holds
it and a cable. A second socket is bound to loopback, which only the unit itself can
reach, so commissioning can still check the door from on the device. With no USB link nothing listens at all. The recovery door on port
2223 is bound the same way. Only `root` with a provisioned public key
can authenticate; password, keyboard-interactive, host-based, and empty-password
authentication are disabled. It uses an explicit validated configuration, not
the system SSH configuration or default host identities. For example:

```sh
ssh -p 2222 -i /path/to/your/private-identity root@169.254.170.2   # over the cable; or rocknix.devices below
```

The device generates its own persistent Ed25519 host identity under
`/storage/cubby/management/private` (directory mode 0700, private key 0600).
This is deliberately **outside** `/storage/cubby/state`, which is bound into the
browser chroot. Verify and retain the host fingerprint when first connecting;
ordinary updates preserve this identity.

The worker also recovers an already prepared, unbound USB gadget by selecting
native `usbgadget network`, but only after stock `rocknix-autostart.service` has
finished. It never repeats `usbgadget --start`, initializes configfs, or writes
`/flash`. A failed recovery never drops a listener that is already working.
`/flash/CUBBY-USB-DISABLED` prevents this USB recovery; with no USB link there is then
no management either. `/flash/CUBBY-MANAGEMENT-DISABLED` disables management entirely.
Removing or invalidating the provisioned keys also stops the listener; the
worker checks at five-second intervals. These actions stop new SSH connections;
they do not forcibly terminate already authenticated administrative sessions.

The recovery door's code is the copy on `/flash`, written when the image is built. An
update replaces the port 2222 code but never `/flash`: a unit imaged before the
USB-only change keeps port 2223 open on Wi-Fi until it is reimaged or that file is
replaced over the cable.

## Which unit is which

Every unit takes the same IPv4 address on its USB link (stock `usbgadget`, and the
recovery listener outside updates is bound to it), so with two plugged into one
computer an address reaches whichever link the computer prefers. A unit is the cable
it is on. `rocknix/devices.py` lists the links, reaches each unit over that link's own
IPv6 link-local address, and believes a unit only when it reports the USB serial of
the link it answered on:

```sh
uv run --no-project python -m rocknix.devices            # name, serial, version, players, link, doors
uv run --no-project python -m rocknix.devices ssh lex    # a shell on that unit
uv run --no-project python -m rocknix.devices ssh fox -- uptime
uv run --no-project python -m rocknix.devices --json
```

A unit answers to its name, its serial, its USB serial, its link, then to its first
player, then to anyone who plays on it; any unambiguous start will do, and no name is
needed when one unit is plugged in. The key comes from `--identity` or `CUBBY_IDENTITY`;
without either, `~/.config/cubby/identity` and every private key in
`~/.config/cubby/keys/` are offered in turn, so a unit set up with another key is
still reached. Commission new units with the key already at `~/.config/cubby/identity` rather than
making one per batch: every operator key lives on the same computer, so a key per
unit or batch protects nothing and only adds keys to keep track of. If a unit does
get another key, put it in that folder (mode 600) the same day. `update` brings a unit to the current release over
its cable, with no Wi-Fi: this computer downloads the signed update, checks it carries
what its manifest names, and copies it over; the unit's own installed updater then checks
the signature, sizes and hashes exactly as for a download, the unit restarts, and the
update is applied (`update lex`, or `update --all` for every plugged-in unit). A unit
with no Wi-Fi yet, such as one being prepared for a customer, is updated this way.
Host keys are pinned per unit and door in
`~/.config/cubby/known_hosts`, never per address. Doors are tried in the order
recovery (2223), stock shell (22), management (2222): the first two outlive the
running session. Linux only.

What a unit is called comes from three places:

- **Serial** (`CB-` and 12 hex characters) with its network name (`cubby-` and the
  same characters). An image built with one carries it in its audited provenance
  record. A unit installed before identities existed makes its own the first time a
  release with `rocknix/device/identity.py`'s `start` runs, in
  `/storage/cubby/identity/device.json`: outside every release and outside customer
  state, so updates and a clean handoff keep it. The audited record is never written
  at run time, and an identity an image carries is never replaced, even a bad one.
  The native network helper also gives a still-unnamed unit its network name
  (ROCKNIX's `system.hostname` setting, the kernel name and Avahi).
- **Name**: what a grown-up calls it, set from a paired phone
  ([companion app](companion-app.md#cubby-settings-from-the-phone)). The hub hands the
  handheld a copy in `/storage/cubby/state/device-name.json`; it is customer state and
  goes with a handoff.
- **USB serial**: what the computer sees before anything answers.

The updates page shows the name and serial under the version, so a grown-up holding
two units can read which is which.

## Lifecycle and update compatibility

This listener belongs to the native `rocknix/network.py` process, outside the
browser chroot. It is stopped/reaped when that helper exits normally or receives
SIGTERM (including browser restarts), and is restarted with the next helper.
It is **not** an independent always-on rescue service: it cannot provide access
when Cubby fails before launching its native network helper. The enclosing
ROCKNIX service remains responsible for its process group after an abrupt kill.

The signed legacy app archive includes the helper as
`runtime/native/rg353v/device/management.py`; the replacement `rocknix/network.py`
loads that alias even when the existing old `chroot-run.sh` is still launching
it. Development paths, pending trials, and releases no longer selected by
`/storage/cubby/current` cannot activate management. A process lock prevents two
helpers from concurrently owning the same management identity/listener.

Installing this update still requires an existing update transport. It cannot
remotely start itself on a unit that has no reachable service; that case requires
one initial signed update through the device UI or an offline recovery path.
