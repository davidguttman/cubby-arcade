# Handheld diagnostics

On each handheld: gear → adult question → **Advanced → Diagnostics** →
**Turn on diagnostics**. This is off by default. B returns to Advanced.
Recording continues locally across games and restarts. Nothing uploads in
the background, even with Wi-Fi on.

## Share a report

1. After a problem, open Diagnostics and leave that screen visible on Wi-Fi.
   If the handheld froze, restart it first. The saved history survives a reboot.
2. Tell support the three words on screen in order, privately. For example:
   **apple river moon**. No need to spell them or read out punctuation.
3. Wait for **Report received**. B, leaving the page, five minutes or
   confirmed receipt ends the session. A transfer already sent cannot be
   recalled. If the reader times out, reopen Diagnostics for new words.

Support runs the reader from the repository root with its dedicated signing
key (P-256 PEM, mode 0600, outside the checkout):

    uv run --script diagnostics/read.py --signing-key /private/path/to/reader.pem

Enter the words at the hidden prompt, never in a URL or command argument.
Capitalization, repeated spaces, commas and hyphens are fine. The reader
prints the model, version and UTC timeline with free memory in MiB when
available. It writes no report file. Treat terminal output as private.
No phone pairing, account or dedicated server is needed.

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
The page picks three distinct words from a list of 1,024. They find a room;
they are **not** the key protecting the report. Treat the room as public.
A reader signs its fresh P-256 ECDH public key and the session phrase with
a dedicated ECDSA key. The page verifies the signature against the public
key pinned in diagnostic-link.js and returns its own fresh public key.
Cubby Link's HKDF and AES-GCM protect the request, report and receipts
using the shared ECDH secret and session context. A repeated signed hello
alone cannot fetch a report. No use of phone pairings or saved rooms.

The relay sees timing, addresses, a derived room name, the public handshake
and encrypted message sizes. It only forwards to current listeners.
The device authenticates support, not the reverse: this is not a hardware
identity or attestation. Never reuse a release or management key for support.
To rotate the reader key, distribute an updated verification key via the
signed handheld update; keep the matching signer available to support for
each supported release. Only the public verification key goes in the app.

The first authenticated request fixes a request ID and takes one schema-checked
snapshot through the adult page's session. The game probe can only submit
allowlisted events, never read a report. Retries repeat the same sealed reply.
The reader validates the snapshot and acknowledges its random receipt before
the page reports success. A lost final confirmation is indicated to support.

**Upgrade from 0.76 or 0.77:** choose Settings → Updates on each unit.
Opted-in units on those versions still try to send reports to the old
receiver until updated or switched off. That service retires when the
0.78.0 update is available. Do not reuse its hostname for another service.
Old support codes do not work with the live reader.

Existing opt-ins migrate locally: history is preserved and the old reusable
credential is removed. After a successful rewrite, older releases see no
consent on rollback. 0.78.0 never calls or falls back to the old receiver.

Run the protocol and device checks with:

    node --test tests/diagnostic*.cjs
    uv run --with cryptography python -m unittest tests.test_diagnostic_read tests.test_unit_diagnostics tests.test_diagnostic_schema
    uv run --script tests/browser_diagnostics.py

With Playwright WebKit and Chromium installed, add --live to the last command
to transfer a synthetic report through the real relay using a disposable
test signer and matching test verification key. Without it, the test
blocks relay access and checks the offline flow.
