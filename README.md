# SiK Radio Configurator

A small Windows app to set up and pair SiK telemetry radios (3DR, RFD, HolyBro, HM-TRP and clones).

## Download and run

Download **SiK-Radio-Tool.exe** from the [latest release](../../releases/latest) and double-click it.
No install needed. Windows may say the app is unrecognised (it isn't code-signed): click
**More info → Run anyway**.

**Linux** (Debian 12, Ubuntu 22.04, Raspberry Pi OS Bookworm, or newer): releases after v1.1.0 also
have a `.deb` on the same page. Install it with
`sudo apt install ./sik-radio-configurator_*_all.deb`, then open **SiK Radio Configurator** from the
applications menu. If the radio's port can't be opened, run `sudo usermod -aG dialout $USER`, then log
out and back in.

Prefer Python? Clone the repo and double-click `SiK-Radio-Tool.cmd`. It installs `pyserial` on first run.

## Quick tutorial

Close Mission Planner / QGroundControl first; they hold the radio's COM port.

### Part 1: set up both radios over USB

![Both radios read side by side, NETID being changed on radio A](docs/tutorial-1-read-and-edit.png)

1. Plug in both radios and pick their ports as **Radio A** and **Radio B**.
2. Click **Read radios**. All settings show side by side; rows in **red** differ between the two radios.
3. To change a setting, **double-click its Radio A value**, type the new value and press Enter.
   The row turns **yellow** and shows old → new (here NETID 70 → 42).
4. Click **Save to radio A**. Radio A saves the change and reboots.
5. Click **Pair A → B**. B gets A's link settings, reboots, and the tool checks the two radios can
   hear each other.

### Part 2: change the drone's radio without unplugging it

![Copy to remote finished: both radios on NETID 42 and the link confirmed](docs/tutorial-2-copy-to-remote.png)

Plug in only the ground radio as **Radio A** and leave **Radio B** empty. The two radios must
already be linked.

6. Change any values on Radio A (step 3 above), then click **Copy to remote**. Over the air,
   the drone's radio gets A's link settings and your changes, then both radios reboot together.
   If anything fails before the reboot, both keep their old settings, so you can't lose the link halfway.
7. The **Radio B / remote** column fills with the drone radio's values, read over the air.
8. The log ends with **LINK OK** when both radios found each other on the new settings.

### Good to know

- **Always copied** when pairing (the radios won't link otherwise): AIR_SPEED, NETID, ECC,
  MIN_FREQ, MAX_FREQ, NUM_CHANNELS, LBT_RSSI, MAX_WINDOW. To copy another one too, such as
  TXPOWER, double-click its **Copy to B** cell to switch it to *yes*.
- **Check link** tests the link at any time and shows the other radio's values.
- **Save profile / Load profile** keep a set of settings in a file for setting up more radios.
- **Hover** over any setting or button for an explanation; untick **Show tips** to hide them.
- When something fails you get a plain message: port in use, radio not answering, firmware
  mismatch, other radio not responding, or a value the radio rejected.

## Build the exe yourself

Run `build_exe.cmd`; the result is `dist\SiK-Radio-Tool.exe`. Pushing a tag like `v1.0.0` makes
GitHub build it and attach it to a release.

On Linux, `./build_deb.sh` builds the `.deb` into `dist/`. GitHub builds and attaches it the same way.

## Credits and license

Vibed with [Claude](https://claude.ai) by Anthropic. MIT License, see `LICENSE`.
