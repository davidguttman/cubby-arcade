# Cubby Arcade on the RG34XXSP: a leaner image and a faster start

**Bench report · December 19, 2026 · Nothing shipped**

The best repeatable prototype reached a responsive Library in **20.11 seconds**,
down from **37.52 seconds** on stock Cubby. It ran on the **original SD card**.
The separate manufacturing experiment produced a **75.6% smaller image**.
We don't need to wait for a new card to improve startup for existing owners.

**My recommendation:** qualify the small software update first, test the
compact image on spare cards, and put the next speed effort into starting
the display, local server and browser together. At the **15-second** target,
the prototype hadn't even requested the Library page. Cutting more Linux
startup scripts didn't help.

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

## What I'd do next

**For existing owners, validate the small update first.** The signed updater
can deliver Cubby's launcher, early helper and browser assets without replacing
the card. It doesn't rewrite the kernel, bootloader, Linux filesystem
(`SYSTEM`) or partitions. The early helper falls back to normal startup
outside the verified v2 configuration.

The latest branch code (`5273230`) passed 522 OS tests. Its 511,149-byte
package passed 24 offline upgrade/rollback cases across six prior releases
and two storage layouts. **It doesn't include the 20.11 s prototype.** The
28.56 s result was an earlier build. Measure this exact candidate through
the real updater on a bench card, including retained saves, interruption
and forced rollback, before qualifying browser changes separately.

**For the 15-second goal, these are the experiments I'd run in order:**

1. **Overlap display, server and browser startup.** On the three clean
   normal-start runs, median milestones were display available at 13.50 s,
   server ready at 14.55 s, first page request at 16.95 s and UI-ready at
   17.90 s. From first request to confirmed selection took another
   3.16–3.52 s (median 3.285 s). Even removing the entire wait between server
   readiness and the first request leaves **17.28–18.26 s** across the three
   runs. At that median page cost, aim for the first request by **11.7 s**.
   Trace the display prerequisites and test starting independent WebKit work
   while the server comes up. Keep reset, audio, display and server-identity
   checks before use.
2. **Isolate the first trailer.** Across six returning-profile runs, waiting
   two frames after focus took **1.14–1.38 s** while the trailer started.
   Compare today's behavior with cover art only and with playback deferred
   until idle. Keep the input test unchanged. Measure the next several moves,
   first video frame and game launch. Reject a win that just moves the freeze.
3. **Test the VM winner on hardware.** Replay all three layouts from read-only
   copies on the same card, rotating order. If 256 KiB still wins, compare
   power-on times on verified spare cards with the same launcher. Time the
   full write, readback, expansion and preload separately.
4. **Build a Cubby-specific Linux path only if the traces justify it.**
   If display and storage still can't start early enough, try a minimal
   boot sequence on spare media. Prove independent recovery before retiring
   the stock rescue launcher.

Alternate control and candidate boots, separate fresh and returning profiles,
and count failures. The final test is **physical power button to a visibly
responsive Library** on both variants, followed by actual controls, audio,
gameplay, sleep/wake, clean shutdown and recovery. Keep the original card
until saves are verified on any replacement.

The black SP was restored to 0.69.0. All 96 original app files and modes
matched, and both USB recovery paths worked. No customer update or production
image was published.

### Evidence and build notes

- [Compact image and warm trials](lean-sp.md) · [Hardware checks](rg34xxsp-install.md)
- [Matched restart study](sp-cold-boot.md) · [Linux, Wayland and physical read tests](sp-linux-boot.md)
- [Update and rollback design](rg353v-updates.md) · [Library performance safeguards](performance.md)
- [Boot helper](../runtime/native/rg353v/boot-screen/boot-screen.py) · [Browser launch](../rocknix/session.sh) · [Preview scheduling](../runtime/core/hub.js)
- Private bench records: `performance-20261219`, `cold-boot-20261219`,
  `linux-boot-20261219` and `vm-sd-20261219`. The VM archive includes
  `comparison.txt` and `audit.py` for offline verification.
