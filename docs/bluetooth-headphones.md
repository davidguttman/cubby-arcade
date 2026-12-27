# Bluetooth headphones on the RG353V and RG34XXSP

Open the **gear**, answer the adult question, and select the **headphones** tile.
Put the headphones into pairing mode, choose **Scan**, then choose **Pair** beside
their name. A scan takes about ten seconds. Cubby supports classic Bluetooth
stereo (A2DP) headphones that pair without a PIN. It doesn't set up microphones,
phone calls, or LE Audio-only devices.

On the launcher, a headphones icon appears beside Wi-Fi only while Cubby
is using Bluetooth headphones for audio. It disappears when you switch to
the speaker or the headphones disconnect, even if they’re still paired.

- Use the volume buttons as usual. Cubby remembers a level for the speaker and
  for each headset. Start with the headphones off your ears and check the level.
- Cubby retries the preferred headphones when they turn on, including after
  a restart. If a connection fails, wait about half a minute or select **Connect**.
  If another phone has taken the connection, disconnect it there first.
- Turning the headphones off during a game returns sound to the local output
  at its own level. The speaker can become audible. Turning the headphones back
  on can move sound back without restarting the game.
- Choose **Use speaker** (or **Stay on speaker** while disconnected) to stop
  reconnecting. Choose **Connect** beside a saved pair to use them again.
  **Forget** asks for confirmation and removes that pairing.

## Device acceptance

Run on **each model** with a real headset. An adult should listen first.
Record firmware, headset model, connection time, and any transient volume jump.
Check game sound against a visible button press for lag. Test separate levels
including zero, a cold boot, powering the headset off and on mid-game, waking
with the headset near and out of range, and lid sleep on the SP. Verify no
audio while asleep, no stuck mute on wake, and that choosing speaker or
forgetting survives a reboot. Check Wi-Fi and wired audio still work.

For UI-only verification use
`uv run --script tests/browser_headphones.py --cdp http://127.0.0.1:18800`
with a running Chromium CDP endpoint. This exercises the controller, gate,
page, HTTP handler, native socket and policy with simulated outputs. It cannot
establish radio compatibility, actual volume or latency.
