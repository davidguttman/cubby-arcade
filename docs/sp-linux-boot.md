# RG34XXSP: overlapping Linux startup with Cubby

2026-12-19 follow-up to [the first cold-boot study](sp-cold-boot.md). **Research on
one USB-powered, offline H700 DDR3/v2 SP. Not a customer release.** Full system
restarts give a new kernel, process tree and page cache. The clocks below are
not physical button-to-screen times. The signed-update exercises use local test
keys, never production signing material.

## What the branch actually does

* `df0dd05`: on the first eligible native SP session, import Python modules while
  waiting for Wayland. The tmpfs claim is atomic and exhausted even on a failed
  start. An existing display override, entry probe, update trial, simulation,
  ready marker or failed claim takes the existing path. State, the media seed
  and HTTP service still wait for both the reset/network helper and display;
  the wrapper verifies the health response belongs to its own server PID.
* `5273230`: let the SP splash worker request the **existing**
  `essway.service` early. It asks once, without blocking or replacing a
  conflicting job. ROCKNIX still starts the same unit at the conventional time.
  No new installed service, mask, daemon, kernel, rootfs or firmware. No change
  to the updater journal, guard, audio routing, governor or rollback.
* The second change deliberately requires the measured v2 DTB, internal panel,
  known DRM/firmware and kiosk files, normal primary storage and runtime,
  release-local trust directory, exact guard/coordinator and launcher hashes,
  functioning Pulse socket, and the observed idle systemd graph. It times out
  rather than guessing. Configuration drift, another unit ordering edge, a
  pending activation, disabled recovery, reset, unknown launch scripts or a
  baseline coordinator select **normal** startup. This is narrower than
  merely having the early boot hook. Do not claim the standard panel or every
  old factory card receives early dispatch.
* When the OS, session, chroot or coordinator changes, first remeasure eligibility
  on hardware. A digest or unit graph mismatch is a safe performance fallback,
  not a reason to loosen the checks or update pins blindly.

## Installed-service experiment: setup, not a configured Library

A one-boot, read-only view let systemd run the package's boot-screen directory
at the normal path, with the normal command and cgroup. Its selector was removed
before use. The rest of this run was the **installed 0.69.0** launcher and its
original empty setup state, not the new session scripts. This isolates early
dispatch. The read-ahead control also logged a read-only pre-start observation.
No synthetic game trial unit was inserted before essway in this comparison:
such an ordering edge correctly disqualifies early dispatch.

* Read-ahead only, one control: Sway 19.319 s, essway 19.332 s, setup
  UI-ready **38.640 s**. Camera, returning logo to end of splash: **36.561 s**.
* Same files except for the new worker, two boots: it queued essway at
  12.424 / 13.345 s. Sway started at 13.392 / 13.440 s and essway at
  **13.399 / 13.453 s**. Setup UI-ready was **36.150 / 36.433 s**; camera
  **34.165 / 34.266 s**. No compositor restarts.
* Moving the service roughly six seconds earlier moved the visible transition
  **2.30–2.40 s** earlier, not six. Read-ahead itself completed later
  (21.64 / 21.70 s vs 18.97 s). This is a small scheduling experiment, not an
  estimate for a configured family's Library or a full update installation.

## More aggressive experiments, not in the normal update

The unchanged finish line was a real focus change after an injected Right,
not a server socket or a “ready” event. A disposable, offline seven-game
Library with the guard, coordinator, supervisor and browser ran ahead of the
stock session. The marker required natural focus, two animation frames,
a change from Fox Barrister to Owl the Way Home and two more frames.
Separately a video-only S10 stream timed the longest returning boot logo to
the visible new selection. This camera interval starts later than kernel time.
The first study's released median was 37.519 s; its fastest deep prototype
took 22.555 s. A rerun of the previous deep recipe here took 22.830 s.
A comparison to the older median is historical, not a same-run A/B.

The aggressive harness used the `df0dd05` test app as a base, not the
`5273230` early dispatcher. It queued Sway once its device prerequisites
were satisfied, mounted a read-only SquashFS browser working set privately over
the pinned runtime, ran the Panfrost-only Mesa stack from the prior study and
started imports and the isolated supervisor earlier. The normal reset/helper,
display, PID-health and audio checks still ran. The shortened ROCKNIX autostart used Bash
timestamps, skipping EmulationStation, logging, Moonlight, Pico-8 and the
common controller, UI-mode and background-CPU scripts. It retained password
setup, USB recovery, networking, display and sound. Controller testing is
synthetic; no claim about physical latency or long-term game compatibility.
GPU checks inspected both Cog and WebKit and ruled out LLVM fallback.

### Native Wayland, with audio and a clean exit

The browser starts with Cubby's autoplay-capable Cog launcher, a rebuilt
native Wayland plugin instead of GTK4, the 720×480 fullscreen view, the
normal memory limit and WebKit sandbox. The read-only browser layer is
86,335,488 bytes (257 files, Zstandard, 128 KiB blocks). A matching
read-ahead list omits GTK. Building it twice produced identical bytes.
The fast path was a **combination**, not a speedup attributable to just one
library. The original GTK4 comparison with shortened autostart reached
20.952 s (one run, camera 18.722 s).

The unmodified Wayland backend could appear fast and then crash when
the app was closed. One build also lost music. Both count as failures.
A first diagnostic patch, compiled with exit tracing, reached **19.203 s**
(camera 16.924 s) on shortened Linux. Without those traces, two variants
still crashed. That low point is not a repeatable release result.

The revised plugin clears references when the compositor releases a
buffer and releases the last frame while its owning backend is still
alive. It does not use the diagnostic logging. Six boots used the same
plugin and synthetic, SP-generated media and shader caches, with new
processes and a new kernel every time. The order was normal, shortened,
shortened, normal, shortened, normal; a separate setup boot intervened
after the first pair. Numbers are in run order within each group.

* **Normal ROCKNIX autostart:** 20.106, 20.618, 19.997 s. Median **20.106 s**;
  median logo to visible selection **17.724 s**.
* **Shortened autostart:** 20.032, 20.583, 20.163 s. Median **20.163 s**;
  median logo to visible selection **17.859 s**.
* The 57 ms difference is smaller than run-to-run variation. **Keep the
  normal autostart.** The tests did not show a payoff for deleting more
  startup scripts. Both paths still use the experimental early display,
  browser, graphics stack and launch order. Neither is the signed app alone.

For each of the six runs, the loaded plugin matched its hash, the kernel
showed the GPU in use, and the first selection change was confirmed on
camera. No core dump at teardown. The isolated supervisor exited before
the stock service started and the stock setup screen returned. In one of
the six, Trail Mix also showed its title, accepted a simulated A press,
entered camp with music playing and rendered 200 game frames.

**Empty-cache check, separate from those six:** with normal autostart,
the same revised browser and no imported media or shader caches,
response took **20.760 / 20.786 s** and camera time was
**18.416 / 18.456 s**. The wait from first natural focus to the input
probe was 2.067 / 1.804 s. The largest frame gap after the measured response
was 159 / 164 ms. This is an already configured, synthetic seven-game
profile, not the network setup screen or an SD-card resize.

### Where the remaining seconds go

On the normal-autostart trio, median kernel timestamps were 5.399 s to
start read-ahead, 9.380 s to request Sway, 10.993 s for its service to
start, 13.500 s for the session to see Wayland, 14.551 s to HTTP-ready,
16.950 s to the first page request and 17.898 s to UI-ready. The median
selection response was another 2.2 s beyond that UI-ready milestone.
These are separate medians, not the timeline of a single boot.

Across all six, first trailer playback was requested between natural focus
and the simulated Right press. Waiting two animation frames there took
1.137–1.382 s. The median time from sending Right to the focus change was
106 ms; the longest observed frame gap in the subsequent 1.8 s after the
response was 290 ms. This identifies a first-paint/media interval to
investigate, not proof that delaying video would remove that cost.
At 15 s the browser had not yet requested the page on the normal trio.

## Storage experiment, not a boot-time claim

The lean **SYSTEM** pin is unchanged. Separate from the browser layer, an
offline search over block sizes, layout and fragment thresholds led to a
candidate using 1 MiB blocks, startup locality sorting and
`-action 'no-fragments@filesize(+16383)'`. It is **340,262,912 bytes** vs
330,788,864 for the pin (+9.04 MiB). On the SP both private files were
hash-checked and mounted read-only, noexec, nosuid and nodev in isolated mount
namespaces, never mounted over the running OS. For each workload the order
was pin, candidate, candidate, pin; only the private backing file was evicted,
zero resident pages verified before each replay. SHA-256 matched across all
four reads of each logical data set.

* 726 files, 83,864,228 requested bytes: median **5.067 → 4.031 s**;
  SD reads **42.70 → 23.22 MiB**.
* 652 files, 63,982,769 requested bytes: median **4.091 → 3.207 s**;
  SD reads **33.19 → 17.48 MiB**.

These are serialized cold-read microbenchmarks including mount, reads and
hashes. The second workload is a cross-check, not an independent population.
Do not subtract those seconds from a real reboot. The kernel is configured
for single-threaded SquashFS decompression. The smaller SD footprint has to
be tested on a separately authorized boot card before changing SYSTEM.

## Verification and boundaries

* 522 offline OS tests at `5273230`. The 511,149-byte local update contains
  101 files. One changed from the 506,368-byte `df0dd05` package: the splash
  helper. Payload SHA-256:
  `aa2e4f76d972d6681492f8b09fcb45b561fd834b3a501f4ae97fa3437e764d49`.
* 24 offline paths from 0.65.5, 0.66.0, 0.67.0, 0.68.0, 0.69.0 and 0.69.1:
  success and rollback with both runtime layouts. State unchanged, runtime
  reused, relaunch checked. Neither the synthetic update version nor the bench
  image version is a release reservation.
* Rebuilt both **bench-only** DDR3/v2 and DDR4/standard images. Each is
  2,097,152,000 raw bytes. FAT, ext4, simulated first-boot expansion, partition
  bounds, compressed and raw hashes checked. All 100 shared non-version
  payloads matched the update byte-for-byte. **Neither image was flashed.**
  The experimental browser, graphics, bench-only launch order, shortened
  autostart and filesystem changes are not in those artifacts.
* 47 complete timed restarts in this follow-up, 39 with clean handoff and
  applicable game checks, 28 of those with camera clocks. Eight earlier
  Wayland runs with teardown crashes were excluded from clean results.
  Five additional exploratory reboots lacked complete or unambiguous
  measurement evidence and are not included in the 47.
* After removing the private test directory, the unmodified card rebooted
  to its original setup UI-ready at **45.316 s**. All 96 original
  app files and modes, updater socket, both USB management paths, empty
  setup state, original CPU policy, stock display and lack of test mounts,
  jobs or units were verified. The camera was closed.

The private `linux-boot-20261219` archive contains the checksummed test
artifacts, source patches, numeric timings, presentation timestamps, and
an offline verifier (`uv run --offline --no-project python -B audit-report.py`).
Camera timestamps can be replayed; the source frames cannot. No setup
footage is retained. No firmware, production release or live update was
issued. The prototype still needs real power-on, hardware controls, lid,
hotplug, game compatibility, power loss, recovery and repeated clean
shutdown tests on both panel variants before a rollout.
