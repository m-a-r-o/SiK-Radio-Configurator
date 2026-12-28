"""Hover-tip text for radio settings, table columns and buttons."""

# Keyed by the setting name the radio reports in ATI5 (same across SiK builds).
PARAM_HELP = {
    "FORMAT": "Settings-storage format version, set by the firmware. Read-only.",
    "SERIAL_SPEED":
        "Baud rate of the radio's USB/serial side, as a code: 57 = 57600 (default), 115 = 115200, "
        "9 = 9600, 19 = 19200, 38 = 38400, 230 = 230400. Must match what the flight controller or "
        "ground software uses. Does not need to match the other radio.",
    "AIR_SPEED":
        "Over-the-air data rate in kbit/s (e.g. 64 default, 4–250). Lower = longer range, "
        "higher = more bandwidth. Must be the same on both radios.",
    "NETID":
        "Network ID, 0–499. Radios only talk to radios with the same NETID, so use a unique "
        "number per pair to avoid cross-talk with other systems nearby. Must match.",
    "TXPOWER":
        "Transmit power in dBm (20 = 100 mW on 3DR/HM-TRP; RFD900 up to 30 = 1 W). Higher = more "
        "range and more current draw. Stay within your local legal limit.",
    "ECC":
        "Error-correcting code. 1 = on: recovers corrupted bytes but halves throughput. "
        "0 = off (default). Must match.",
    "MAVLINK":
        "MAVLink framing. 0 = raw data, 1 = MAVLink (default, sends whole packets and adds "
        "RSSI reports), 2 = low-latency MAVLink. Use 1 for ArduPilot/PX4.",
    "OPPRESEND":
        "Opportunistic resend: resends packets when there is spare air time. "
        "0 = off (default), 1 = on.",
    "OP_RESEND":
        "Opportunistic resend: resends packets when there is spare air time. "
        "0 = off (default), 1 = on.",
    "MIN_FREQ":
        "Lowest frequency used, in kHz (e.g. 915000 = 915 MHz). Must match, and must be legal "
        "where you fly.",
    "MAX_FREQ":
        "Highest frequency used, in kHz (e.g. 928000 = 928 MHz). Must match, and must be legal "
        "where you fly.",
    "NUM_CHANNELS":
        "Number of hopping channels between MIN_FREQ and MAX_FREQ (default 50). Must match.",
    "DUTY_CYCLE":
        "Maximum % of time the radio may transmit (100 = no limit). Only lower it if local "
        "rules require it; it reduces throughput.",
    "LBT_RSSI":
        "Listen-before-talk threshold. 0 = off (default). Otherwise the radio waits for a clear "
        "channel before sending, needed in some regions. Must match.",
    "MANCHESTER":
        "Manchester encoding of the signal: more robust to some interference, roughly half the "
        "data rate. 0 = off (default). Set both radios the same.",
    "RTSCTS":
        "Hardware flow control on the serial side (RTS/CTS wires). Only turn on (1) if the "
        "device it's plugged into has RTS/CTS wired and enabled; otherwise data can stop. "
        "0 = off (default).",
    "MAX_WINDOW":
        "Longest single transmit turn in milliseconds (default 131). Lower = lower latency but "
        "less throughput. Must match.",
    "ANT_MODE":
        "RFD radios: which antenna port(s) to use. 0 = diversity (both), 1 = port 1 only, "
        "2 = port 2 only, 3 = TX on 1 / RX on 2.",
    "PKT_DROP_RSSI":
        "RFD radios: drop packets weaker than this RSSI (0 = off).",
    "GPI1_1R/CIN": "RFD radios: use GPIO1.1 as an input (R/C passthrough). 0 = off.",
    "GPO1_1R/COUT": "RFD radios: use GPIO1.1 as an output (R/C passthrough). 0 = off.",
    "ENCRYPTION_LEVEL": "RFD radios: AES encryption. 0 = off. Both radios need the same level and key.",
    "NODEID": "Multipoint firmware: this radio's ID on the network.",
    "NODEDESTINATION": "Multipoint firmware: which node to send to (65535 = broadcast).",
    "SYNCANY": "Multipoint firmware: allow syncing to any node.",
    "NODECOUNT": "Multipoint firmware: number of nodes on the network.",
}

MUST_MATCH_NOTE = "Always copied when pairing: the radios won't link unless this matches."

COLUMN_HELP = {
    "reg": "Register number the radio uses for this setting (S0, S1 ...).",
    "name": "Setting name as reported by the radio. Hover a row for what it does.",
    "a": "Value on radio A. Double-click to change it, press Enter, then click 'Save to radio A'.",
    "b": "Value on radio B (read over USB), or on the remote radio after Check link / Copy to "
         "remote (read over the air). Red rows differ from radio A.",
    "copy": "Whether Pair A → B and Copy to remote copy this setting. 'always' = required for the "
            "link. Double-click 'yes'/'no' to choose for other settings. Copy to remote also sends "
            "your yellow changes, whatever this says.",
}

BUTTON_HELP = {
    "Refresh": "Look again for plugged-in radios (COM ports).",
    "Read radios": "Connect to radio A (and B if selected) and show all their settings.",
    "Save to radio A": "Write your changed values (yellow) to radio A only, save them, and reboot it. "
                       "Changing a link setting such as NETID here will cut the link to the drone; "
                       "use Copy to remote to change both radios together.",
    "Pair A → B": "Copy A's link settings (plus any marked 'yes') to B, reboot B, and check "
                  "the two radios can talk.",
    "Copy to remote":
        "For a radio you can't plug in (e.g. on the drone). Through radio A, over the air: gives the "
        "remote A's link settings (plus any marked 'yes'), applies your yellow changes to BOTH radios, "
        "then reboots both and checks they find each other. The radios must already be linked. "
        "Use this to change NETID on both at once.",
    "Check link": "Ask radio A to fetch the other radio's settings over the air and compare them. "
                  "Tells you if they can hear each other and if anything differs.",
    "Save profile…": "Save A's settings (including unsaved changes) to a file, to reuse later.",
    "Load profile…": "Load settings from a file as changes for radio A. Click 'Save to radio A' to apply.",
    "Radio A": "The radio you configure, and the source when pairing.",
    "Radio B": "The radio that gets A's settings when pairing. Optional for everything else.",
    "Show tips": "Turn these hover descriptions on or off.",
}
