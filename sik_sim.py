"""
Simulated SiK radios for testing without hardware (--sim).

Models: "+++" with guard times, echo in command mode, ATI/ATI5/ATSn=/AT&W/ATZ/ATO,
RTI/RTI5 answered only when the two radios' booted must-match params and firmware
agree, baud mismatch (bytes ignored), and port-busy when a port is opened twice.
State persists for the life of the process.
"""
from __future__ import annotations

import re
import threading
import time

from sik_core import MUST_MATCH, SERIAL_SPEED_CODES, PortBusyError

SIM_PORTS = {
    "SIM1": "Simulated SiK 2.0 radio, 57600 baud, NETID 25",
    "SIM2": "Simulated SiK 2.0 radio, 115200 baud, NETID 77",
    "SIM3": "Simulated SiK 1.9 radio (older firmware)",
}

_DEFAULTS = [
    (0, "FORMAT", 25), (1, "SERIAL_SPEED", 57), (2, "AIR_SPEED", 64), (3, "NETID", 25),
    (4, "TXPOWER", 20), (5, "ECC", 0), (6, "MAVLINK", 1), (7, "OPPRESEND", 0),
    (8, "MIN_FREQ", 915000), (9, "MAX_FREQ", 928000), (10, "NUM_CHANNELS", 50),
    (11, "DUTY_CYCLE", 100), (12, "LBT_RSSI", 0), (13, "MANCHESTER", 0),
    (14, "RTSCTS", 0), (15, "MAX_WINDOW", 131),
]

_lock = threading.RLock()
_radios: dict[str, "SimRadio"] = {}


class SimRadio:
    def __init__(self, name, version, overrides):
        self.name = name
        self.version = version
        self.names = {r: n for r, n, _ in _DEFAULTS}
        base = {r: v for r, _, v in _DEFAULTS}
        base.update(overrides)
        self.eeprom = dict(base)
        self.live = dict(base)
        self.booted = dict(base)
        self.boot_time = time.monotonic() - 30
        self.cmd_mode = False
        self.last_rx = 0.0
        self.pending_ok_at = None
        self.linebuf = ""
        self.out = bytearray()
        self.open = False

    def baud(self):
        return SERIAL_SPEED_CODES.get(self.booted[1], 57600)

    def poll(self):
        if self.pending_ok_at and time.monotonic() >= self.pending_ok_at:
            self.pending_ok_at = None
            self.cmd_mode = True
            self.out += b"OK\r\n"

    def rx(self, data: bytes, baud: int):
        now = time.monotonic()
        if baud != self.baud() or now - self.boot_time < 1.0:
            self.last_rx = now           # garbled / rebooting: ignored, breaks guard
            self.pending_ok_at = None
            return
        if not self.cmd_mode:
            if data == b"+++" and now - self.last_rx >= 1.0:
                self.pending_ok_at = now + 1.0
            else:
                self.pending_ok_at = None   # anything else is air data
            self.last_rx = now
            return
        self.last_rx = now
        for ch in data.decode("ascii", "replace"):
            if ch == "\r":
                self.out += b"\r\n"
                line, self.linebuf = self.linebuf.strip(), ""
                self._exec(line)
            elif ch != "\n":
                self.linebuf += ch
                self.out += ch.encode()

    def _say(self, *lines):
        for l in lines:
            self.out += l.encode() + b"\r\n"

    def _param_lines(self, values):
        return [f"S{r}:{self.names[r]}={values[r]}" for r in sorted(values)]

    def _peer(self):
        now = time.monotonic()
        for other in _radios.values():
            if other is self or other.version != self.version:
                continue
            if any(self.booted[int(k[1:])] != other.booted[int(k[1:])] for k in MUST_MATCH):
                continue
            if now - max(self.boot_time, other.boot_time) < 2.5:
                continue   # still syncing after reboot
            return other
        return None

    def _exec(self, line):
        u = line.upper()
        if not u:
            return
        if u == "AT":
            return self._say("OK")
        if u == "ATI":
            return self._say(self.version)
        if u == "ATI5":
            return self._say(*self._param_lines(self.live))
        if u in ("RTI", "RTI5"):
            peer = self._peer()
            if peer:
                self._say(peer.version if u == "RTI" else "")
                if u == "RTI5":
                    self._say(*peer._param_lines(peer.live))
            return
        m = re.fullmatch(r"ATS(\d+)=(-?\d+)", u)
        if m:
            reg, val = int(m.group(1)), int(m.group(2))
            if reg not in self.live or reg == 0 or (reg == 3 and not 0 <= val <= 499):
                return self._say("ERROR")
            self.live[reg] = val
            return self._say("OK")
        m = re.fullmatch(r"ATS(\d+)\?", u)
        if m and int(m.group(1)) in self.live:
            return self._say(str(self.live[int(m.group(1))]))
        if u == "AT&W":
            self.eeprom = dict(self.live)
            return self._say("OK")
        if u == "ATZ":
            self.booted = dict(self.eeprom)
            self.live = dict(self.eeprom)
            self.cmd_mode = False
            self.boot_time = time.monotonic()
            return
        if u == "ATO":
            self.cmd_mode = False
            return
        self._say("ERROR")


def _get(name):
    with _lock:
        if not _radios:
            _radios["SIM1"] = SimRadio("SIM1", "SiK 2.0 on HM-TRP", {3: 25})
            _radios["SIM2"] = SimRadio("SIM2", "SiK 2.0 on HM-TRP", {1: 115, 3: 77, 4: 11, 15: 80})
            _radios["SIM3"] = SimRadio("SIM3", "SiK 1.9 on HM-TRP", {3: 25})
        return _radios.get(name)


class SimSerial:
    """Minimal pyserial.Serial stand-in."""

    def __init__(self, port, baud):
        r = _get(port)
        if r is None:
            from sik_core import PortNotFoundError
            raise PortNotFoundError(f"{port} does not exist (simulated ports: {', '.join(SIM_PORTS)}).")
        with _lock:
            if r.open:
                raise PortBusyError(f"{port} is busy or access was denied (already open).")
            r.open = True
        self.radio = r
        self.baudrate = baud
        self.is_open = True

    @property
    def in_waiting(self):
        with _lock:
            self.radio.poll()
            return len(self.radio.out) if self.baudrate == self.radio.baud() else 0

    def read(self, n=1):
        with _lock:
            self.radio.poll()
            chunk = bytes(self.radio.out[:n])
            del self.radio.out[:n]
            return chunk

    def write(self, data):
        with _lock:
            self.radio.rx(bytes(data), self.baudrate)
        return len(data)

    def flush(self):
        pass

    def reset_input_buffer(self):
        with _lock:
            self.radio.out.clear()

    def close(self):
        with _lock:
            self.radio.open = False   # radio state (e.g. command mode) survives, like real HW
        self.is_open = False
