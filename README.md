# SiK Radio Configurator

A small Windows app to set up and pair SiK telemetry radios (3DR, RFD, HolyBro, HM-TRP and clones).

> **Vibed with Claude.** Written with [Claude](https://claude.ai) by Anthropic.

## Download and run

Download **SiK-Radio-Tool.exe** from the [Releases](../../releases) page and double-click it.
No install needed. Windows may say the app is unrecognised (it isn't code-signed): click
**More info → Run anyway**.

Prefer Python? Clone the repo and double-click `SiK-Radio-Tool.cmd`. It installs `pyserial` on first run.

## How to use

Plug the radios in by USB and close Mission Planner / QGroundControl first (they hold the port).

1. Pick the ports for **Radio A** and **Radio B** and click **Read radios**.
   Settings that differ between the two radios show in red.
2. **Change a setting** (e.g. NETID): double-click its row, type the new value, then click
   **Save to radio A**. The radio saves and reboots.
3. **Pair A → B** copies A's settings to B, reboots B, and checks that the two radios can hear each
   other. These settings are always copied because the radios won't link otherwise:
   AIR_SPEED, NETID, ECC, MIN_FREQ, MAX_FREQ, NUM_CHANNELS, LBT_RSSI, MAX_WINDOW.
   To copy others too (e.g. TXPOWER), double-click their **Copy to B** cell.
4. **Copy to remote** does the same as Pair, but over the air, for a radio you can't plug in
   (e.g. the one on the drone). Plug in only the ground radio as **Radio A**; the two radios must
   already be linked. A sends its required settings to the remote radio, applies any yellow changes
   to *both* radios, then reboots both and checks they find each other again. This is how to change
   the NETID on both radios without unplugging the drone's radio.
5. **Check link** asks radio A for the other radio's settings over the air and compares them.
   The remote values appear in the **Radio B / remote** column.

**Save profile / Load profile** stores settings in a JSON file so you can set up more radios the same way.

If something goes wrong you get a plain message saying what and why: port in use, radio not
answering, firmware mismatch, other radio not responding, or a value the radio rejected.

## Build the exe yourself

Run `build_exe.cmd`; the result is `dist\SiK-Radio-Tool.exe`. Pushing a tag like `v1.0.0` makes
GitHub build it and attach it to a release.

## Credits and license

Vibed with [Claude](https://claude.ai) by Anthropic. MIT License, see `LICENSE`.
Not affiliated with 3DR, RFDesign or any radio vendor.
