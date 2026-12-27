# Handheld diagnostics

On each handheld separately: gear → adult question → **Advanced → Diagnostics**
→ **Turn on diagnostics**. Leave the page with B. This is off by default.
Opting in creates a random, private support code. It is neither a serial number
nor a phone pairing. The first upload confirms connectivity; no USB or phone is
needed. If the unit hangs, leave it online if possible: the recorder runs in the
device server, outside the browser. Restarting the device preserves the ring
and retries delivery. There is no retroactive recording.

**Treat the code like a password.** Anyone with it can read, replace or clear
that snapshot, not control the device. Give it to support privately, not in a
public post. In the project root, run:

    uv run python -m diagnostics.read

Paste the code at the hidden prompt. Output is UTC, the part of Cubby, a
fixed event name and available system memory in MiB (when known). Compare
timestamps to the incident. A stalled audio clock is not a microphone reading;
missing page pulses can also mean sleep, navigation or an unresponsive server.
A power failure may lose the last events. A report is a clue, not a diagnosis.

- Off: no probe, diagnostic worker, recording or uploads. Turning off stops
  new uploads and clears the local ring and code. A request already sent may
  finish. A card write failure is shown; retry before restart. Opting in again
  makes an unrelated code. Factory reset removes the setting and history.
- On: up to 64 events from the last 24 hours in the device state directory,
  with model and Cubby version. Timestamps, memory, game starts (Spell Castle
  or generic game), returns to hub, package operations, WebKit, audio and
  controller errors/transitions only. No names, saves, serials, network names,
  raw logs, pressed buttons, exception text, sound, pictures or URLs. Web
  games are trusted, as elsewhere in Cubby; the adult session, origin and
  referring page are checked independently from the event-only probe.
- The device sends a snapshot after changes, throttled to one per 10 seconds,
  backs off offline to five minutes, and refreshes after 30 minutes of quiet.
  HTTPS only. Like other HTTPS requests the proxy sees the device's IP address
  and request time. The code travels in the Authorization header, not a URL.
  The receiver holds only the newest snapshot per code in memory; expires
  24 hours after the last upload, or sooner if the process restarts.

## Receiver

The separate Coolify application cubby-diagnostics in Superstruct production
runs diagnostics/Dockerfile from the repository root, behind HTTPS on
cubby-diagnostics.spa.sh, internal port 8080. No database or access log in the
receiver. No public listing. GET /health is just a readiness check. Use a
throwaway random code with a synthetic snapshot to check POST (204), GET
(200), DELETE (204), then GET (404) at /v1/snapshot. Without a code expect 401.
Deploy a backward-compatible receiver before shipping new event types.
Only the shared schema and receiver enter that container, never device data
or credentials. The receiver is not part of a handheld image.
