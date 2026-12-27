# Handheld diagnostics

On each handheld: gear → adult question → **Advanced → Diagnostics** →
**Turn on diagnostics**. This is off by default. B returns to Advanced.
Recording continues locally across games and restarts. Nothing uploads in
the background, even with Wi-Fi on.

## Share a report

1. After a problem, open Diagnostics and leave that screen visible on Wi-Fi.
   If the handheld froze, restart it first. The saved history survives a reboot.
2. Give the five groups of four characters privately to support. Anyone with
   this one-time code can request one report while the page is open.
3. Wait for **Report received**. B, leaving the page, five minutes or
   confirmed receipt ends the session. A transfer already sent cannot be
   recalled. If the reader times out, reopen Diagnostics for a new code.

Support runs this in the repository root (the dependency is for the reader
only, not the handheld):

    uv run --script diagnostics/read.py

Enter the code at the hidden prompt, never in a URL or command argument.
The reader prints the model, version and UTC timeline with free memory in
MiB when available. It writes no report file. Treat terminal output as
private. No phone pairing, account or dedicated server is needed.

## What's recorded

- At most 64 events from the last 24 hours in the device state directory
  (diagnostics.json). The recorder runs outside the browser. A power loss
  may lose the latest events. No retroactive recording or remote retrieval
  from a unit that cannot open Diagnostics.
- Times, memory, game starts (Spell Castle or generic game), returns to
  the hub, package operations, WebKit, audio and controller errors or
  transitions. No names, saves, serials, network names, raw logs, button
  presses, exception text, sound, pictures or URLs. An audio clock stall
  isn't a microphone reading. Missing page pulses can also mean sleep or
  navigation.
- Receiving a report does not erase the local history. Turning off stops the
  recorder, closes the link and clears local history. Retry any card error
  before restarting. Factory reset removes the setting and history.

## Transport and compatibility

Only the visible adult page with logging enabled listens on BounceByte.
It generates a fresh random 100-bit code in memory. As in Cubby Link, separate
HKDF labels derive a room and AES-GCM key. The secret has its own diagnostics
prefix. No use of phone pairings, saved rooms, retry queues or local storage.
The relay sees addresses, timing, a derived room name and encrypted message
sizes, not codes or reports. It only forwards to current listeners.

The first authenticated request fixes a request ID and takes one schema-checked
snapshot through the adult page's session. The game probe can only submit
allowlisted events, never read a report. Retries repeat the same sealed reply.
The reader validates the snapshot and acknowledges its random receipt before
the page reports success. A lost final confirmation is indicated to support.

Versions 0.76 and 0.77 use the legacy memory-only receiver (diagnostics/receiver.py
and diagnostics/Dockerfile). Existing opt-ins migrate locally: history is
preserved and the old reusable credential is removed. After a successful
rewrite, older releases see no consent on rollback. Updating cannot recall
earlier uploads; legacy snapshots expire within 24 hours of the last upload.
Do not remove the legacy service as part of a preview. Retire it separately
when cutting over old clients. The new flow never calls or falls back to it.

Run the protocol and device checks with:

    node --test tests/diagnostic*.cjs
    uv run --with cryptography python -m unittest tests.test_diagnostic_read tests.test_unit_diagnostics tests.test_diagnostic_schema
    uv run --script tests/browser_diagnostics.py

With Playwright WebKit and Chromium installed, add --live to the last command
to transfer a synthetic report through the real relay. Without it, the test
blocks relay access and checks the offline flow.
