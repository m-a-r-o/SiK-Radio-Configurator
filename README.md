# SiK Radio Tool

Configure and pair SiK telemetry radios (3DR / RFD / HolyBro / HM-TRP and clones) from Windows,
with a simple GUI or a command line.

> **Vibed with Claude.** This project was written with [Claude](https://claude.ai) (Anthropic).
> Test it on your own radios before relying on it.

## What it does

- Lists COM ports and finds each radio's baud rate automatically (57600, 115200, 9600, 19200, 38400, 230400).
- Reads firmware (`ATI`) and all parameters (`ATI5`) into a table.
- Changes any parameter (`ATSn=`), saves it (`AT&W`) and reboots the radio (`ATZ`).
- **Pairs two radios:** checks the firmware matches, copies the settings that must be identical
  (S2 AIR_SPEED, S3 NETID, S5 ECC, S8 MIN_FREQ, S9 MAX_FREQ, S10 NUM_CHANNELS, S12 LBT_RSSI,
  S15 MAX_WINDOW) plus any extras you pick from radio A to radio B, then reboots B.
- **Verifies the link** by asking radio A for the remote radio's settings over the air (`RTI5`).
- Saves and loads settings as JSON profiles.
- **Dry run** mode reads the radios but never writes anything.
- **Simulated radios** (`--sim`) let you try everything without hardware.
- Each failure gets a specific error message: port busy, no answer at any baud, firmware mismatch,
  remote not responding, value rejected.

## Quick start (Windows)

**No Python:** download `SiK-Radio-Tool.exe` from the
[Releases](../../releases) page and double-click it. Windows SmartScreen may warn that the app is
unrecognised (it isn't code-signed): click *More info*, then *Run anyway*.

**With Python 3.8+** ([python.org](https://www.python.org/downloads/)): download or clone this
repo and double-click `SiK-Radio-Tool.cmd`. The first run installs `pyserial` automatically.

## Changing the NETID (or any setting)

1. Plug the radio in by USB and close Mission Planner / QGroundControl, which would hold the port.
2. Pick its port as **Radio A** and click **Read A**.
3. Double-click the **New value** cell on the `S3 NETID` row, type the new number (0–499) and press OK.
   The row turns yellow.
4. Click **Write A (save+reboot)** and confirm.

Both radios need the same NETID to talk. The easiest way to make that happen: set radio A as you
like it, plug in radio B as well, pick it as **Radio B**, and click **Pair A → B**.

Command line equivalent:

```
python sik_tool.py set COM5 NETID=42
python sik_tool.py pair COM5 COM6
```

## Command line

```
python sik_tool.py                 # GUI
python sik_tool.py --sim           # GUI with simulated radios SIM1/SIM2/SIM3
python sik_tool.py list
python sik_tool.py info COM5
python sik_tool.py set COM5 NETID=42 TXPOWER=20      # ATSn=, AT&W, ATZ
python sik_tool.py pair COM5 COM6 --extra S4,S6      # copy A -> B, reboot B, verify via RTI5
python sik_tool.py verify COM5
python sik_tool.py save-profile COM5 field.json --extra S4
python sik_tool.py set COM6 --profile field.json
python sik_tool.py --dry-run pair COM5 COM6          # read everything, write nothing
python selftest_sim.py                               # end-to-end test against the simulator
```

Global flags go before the command: `--dry-run`, `--sim`, `--bauds 57600,115200,...`, `-v` (log raw
radio responses). Exit code is 2 on any radio error. The `.exe` is GUI-only; use Python for the CLI.

## How it talks to the radio

To enter command mode it flushes input, waits 1.1 s, sends `+++` with no line ending, waits 1.1 s
and looks for `OK`. If that fails it sends `AT` in case the radio was already in command mode.
It tries 3 times per baud rate. During pairing radio A is only read, never written.

## Building the .exe yourself

Run `build_exe.cmd`. It creates a private virtual environment, installs PyInstaller and writes
`dist\SiK-Radio-Tool.exe`. Pushing a tag like `v1.0.0` to GitHub makes the included workflow run
the self-test, build the exe and attach it to a release.

## Files

| File | Purpose |
|---|---|
| `sik_tool.py` | GUI and command line |
| `sik_core.py` | Serial / AT-command layer, pairing and verify logic, profiles |
| `sik_sim.py` | Simulated radios for `--sim` and the self-test |
| `selftest_sim.py` | End-to-end test (10 scenarios) |
| `SiK-Radio-Tool.cmd` | Windows launcher: finds Python, installs pyserial, shows a menu |
| `build_exe.cmd` | Builds the standalone exe |

## Credits and license

Vibed with [Claude](https://claude.ai) by Anthropic. Released under the MIT License (see `LICENSE`).
SiK is the open-source firmware originally by Mike Smith / 3D Robotics; this tool is not affiliated
with 3DR, RFDesign or any radio vendor.
