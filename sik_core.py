"""
SiK telemetry radio core: serial / AT-command layer, pairing, link check, profiles.
Used by sik_tool.py (the GUI).
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Callable, Iterable

import serial
from serial.tools import list_ports

GUARD_TIME = 1.1            # seconds of silence before and after "+++"
ENTER_RETRIES = 3           # "+++" attempts per baud rate
BAUDS = [57600, 115200, 9600, 19200, 38400, 230400]   # SiK default first

# Registers that must be identical on both radios or they will never link.
MUST_MATCH = ["S2", "S3", "S5", "S8", "S9", "S10", "S12", "S15"]
READ_ONLY = {"S0"}          # FORMAT

# SERIAL_SPEED (S1) code -> baud
SERIAL_SPEED_CODES = {1: 1200, 2: 2400, 4: 4800, 9: 9600, 19: 19200,
                      38: 38400, 57: 57600, 115: 115200, 230: 230400}

PARAM_RE = re.compile(r"S(\d+)\s*:\s*([A-Za-z0-9_]+)\s*=\s*(-?\d+)")

LogFn = Callable[[str], None]

_port_baud: dict[str, int] = {}     # port -> baud that last worked; kept until the app closes


# --------------------------------------------------------------------------
# Errors: each carries a short title and an actionable message
# --------------------------------------------------------------------------
class SiKError(Exception):
    title = "Radio error"


class PortBusyError(SiKError):
    title = "Port busy"


class PortNotFoundError(SiKError):
    title = "Port not found"


class NoResponseError(SiKError):
    title = "No response from radio"


class CommandError(SiKError):
    title = "Command rejected"


class FirmwareMismatchError(SiKError):
    title = "Firmware mismatch"


class RemoteNotRespondingError(SiKError):
    title = "Remote radio not responding"


class LinkMismatchError(SiKError):
    title = "Link settings differ"


# --------------------------------------------------------------------------
# Parameters
# --------------------------------------------------------------------------
@dataclass
class Param:
    reg: int
    name: str
    value: int

    @property
    def key(self) -> str:
        return f"S{self.reg}"


def parse_params(lines: Iterable[str]) -> dict[str, Param]:
    out: dict[str, Param] = {}
    for line in lines:
        m = PARAM_RE.search(line)
        if m:
            p = Param(int(m.group(1)), m.group(2).upper(), int(m.group(3)))
            out[p.key] = p
    return out


def sort_keys(keys: Iterable[str]) -> list[str]:
    return sorted(set(keys), key=lambda k: int(k[1:]) if k[1:].isdigit() else 999)


def resolve_key(token: str, params: dict[str, Param] | None = None) -> str:
    """Accept 'S3', '3' or 'NETID' and return 'S3'."""
    t = token.strip().upper()
    if re.fullmatch(r"S\d+", t):
        return t
    if t.isdigit():
        return f"S{t}"
    for p in (params or {}).values():
        if p.name == t:
            return p.key
    raise SiKError(f"Unknown parameter '{token}'. Read the radio first so names like NETID are known.")


def format_table(a: dict[str, Param], b: dict[str, Param], headers=("A", "B")) -> str:
    rows = [f"  {'Reg':<4} {'Name':<14} {headers[0]:>8} {headers[1]:>8}"]
    for k in sort_keys(list(a) + list(b)):
        p = a.get(k) or b.get(k)
        av = a[k].value if k in a else ""
        bv = b[k].value if k in b else ""
        mark = "  <-- differs" if av != bv else ""
        rows.append(f"  {k:<4} {p.name:<14} {av:>8} {bv:>8}{mark}")
    return "\n".join(rows)


# --------------------------------------------------------------------------
# Ports
# --------------------------------------------------------------------------
def list_serial_ports() -> list[tuple[str, str]]:
    # On Linux, comports() also lists built-in /dev/ttyS* placeholders with no hardware
    # behind them (hwid "n/a"); hide them so the radio is the first port offered.
    ports = [p for p in list_ports.comports() if p.hwid != "n/a"]
    return [(p.device, p.description or "") for p in sorted(ports, key=lambda p: p.device)]


def open_serial(port: str, baud: int):
    try:
        return serial.Serial(port, baud, timeout=0.05, write_timeout=2)
    except serial.SerialException as e:
        msg = str(e)
        low = msg.lower()
        if any(s in low for s in ("permission", "access is denied", "busy", "errno 16")):
            raise PortBusyError(
                f"{port} is in use by another program. Close Mission Planner, QGroundControl, "
                f"MAVProxy or any serial terminal using it, then try again.")
        if any(s in low for s in ("filenotfound", "cannot find", "no such file")):
            raise PortNotFoundError(
                f"{port} is not connected. Check the USB cable, then click Refresh.")
        raise SiKError(f"Could not open {port}: {msg}")


# --------------------------------------------------------------------------
# Radio
# --------------------------------------------------------------------------
class SiKRadio:
    def __init__(self, port: str, label: str, log: LogFn):
        self.port = port
        self.label = label
        self._log = log
        self.ser = None
        self.baud: int | None = None
        self.in_cmd = False
        self.version = ""
        self.params: dict[str, Param] = {}

    def log(self, msg: str):
        self._log(f"[{self.label}] {msg}")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.ser is not None:
            if self.in_cmd:
                try:
                    self.exit_command_mode()
                except Exception:
                    pass
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None

    # -- low level --
    def _read_quiet(self, timeout: float, quiet: float, until: bytes | None = None) -> bytes:
        """Read until `until` appears, `quiet` s of silence after data, or `timeout`."""
        buf = bytearray()
        end = time.monotonic() + timeout
        last = None
        while time.monotonic() < end:
            n = self.ser.in_waiting
            if n:
                buf += self.ser.read(n)
                last = time.monotonic()
                if until and until in buf:
                    break
            else:
                if last is not None and time.monotonic() - last >= quiet:
                    break
                time.sleep(0.02)
        return bytes(buf)

    def _enter_command_mode(self) -> bool:
        for _ in range(ENTER_RETRIES):
            self.ser.reset_input_buffer()          # flush stale data / MAVLink
            time.sleep(GUARD_TIME)                 # silence before
            self.ser.write(b"+++")                 # no line ending
            self.ser.flush()
            time.sleep(GUARD_TIME)                 # silence after
            data = self._read_quiet(timeout=1.0, quiet=0.3, until=b"OK\r\n")
            if b"OK\r\n" in data or data.rstrip().endswith(b"OK"):
                self.in_cmd = True
                return True
            # The radio may already be in command mode: clear the line, send AT.
            self.ser.write(b"\r\nAT\r\n")
            if b"OK\r\n" in self._read_quiet(timeout=0.8, quiet=0.25, until=b"OK\r\n"):
                self.in_cmd = True
                return True
        return False

    def connect(self) -> int:
        """Try the baud rate that last worked on this port, then all the others."""
        known = [_port_baud[self.port]] if self.port in _port_baud else []
        for baud in dict.fromkeys(known + BAUDS):
            if self.ser is None:
                self.ser = open_serial(self.port, baud)
            else:
                self.ser.baudrate = baud
            self.log(f"{self.port}: trying {baud} baud ...")
            if self._enter_command_mode():
                self.baud = _port_baud[self.port] = baud
                self.log(f"connected at {baud} baud")
                return baud
        self.close()
        raise NoResponseError(
            f"No answer from {self.port} at any baud rate.\nCheck that the radio is powered "
            f"(LED on), this is the right COM port, and nothing else is sending data to it.")

    def command(self, cmd: str, timeout: float = 2.0, quiet: float = 0.3,
                expect_ok: bool = False) -> list[str]:
        self.ser.reset_input_buffer()
        self.ser.write(cmd.encode("ascii") + b"\r\n")
        data = self._read_quiet(timeout, quiet, until=b"OK\r\n" if expect_ok else None)
        lines = [l.strip() for l in data.decode("ascii", "replace").splitlines()]
        lines = [l for l in lines if l and l.upper() != cmd.upper()]   # drop echo
        if expect_ok:
            # remote replies may carry a prefix such as "[1] OK"
            if any(l == "ERROR" or l.endswith(" ERROR") for l in lines):
                raise CommandError(f"Radio {self.label} rejected '{cmd}' (value out of range "
                                   f"or setting not supported).")
            if not any(l == "OK" or l.endswith(" OK") or l.endswith("]OK") for l in lines):
                raise CommandError(f"Radio {self.label} did not confirm '{cmd}'.")
        return lines

    # -- high level --
    def read_info(self):
        lines = self.command("ATI", timeout=1.5)
        self.version = lines[0] if lines else ""
        if not self.version:
            raise CommandError(f"Radio {self.label} returned no firmware version (ATI).")
        self.log(f"firmware: {self.version}")
        self.params = parse_params(self.command("ATI5", timeout=3.0, quiet=0.4))
        if not self.params:
            raise CommandError(f"Radio {self.label} returned no settings (ATI5).")
        return self.version, self.params

    def set_params(self, changes: dict[str, int]):
        for key in sort_keys(changes):
            if key in READ_ONLY:
                raise CommandError(f"{key} is read-only.")
            if key not in self.params:
                raise CommandError(f"Radio {self.label} has no setting {key}.")
            old = self.params[key]
            self.log(f"{key} {old.name}: {old.value} -> {changes[key]}")
            self.command(f"AT{key}={changes[key]}", expect_ok=True)
            old.value = changes[key]

    def save_and_reboot(self):
        self.log("saving (AT&W) and rebooting (ATZ)")
        self.command("AT&W", expect_ok=True)
        self.reboot()

    def reboot(self):
        self.command("ATZ", timeout=0.5)
        self.in_cmd = False
        speed = self.params.get("S1")       # the radio comes back at its saved serial speed
        if speed and speed.value in SERIAL_SPEED_CODES:
            _port_baud[self.port] = SERIAL_SPEED_CODES[speed.value]

    def exit_command_mode(self):
        if self.in_cmd:
            self.command("ATO", timeout=0.4)
            self.in_cmd = False

    def remote_info(self) -> tuple[str, dict[str, Param]]:
        params = parse_params(self.command("RTI5", timeout=4.0, quiet=0.6))
        ver = ""
        if params:
            lines = self.command("RTI", timeout=2.0, quiet=0.5)
            ver = lines[0] if lines else ""
        return ver, params

    def query_remote(self, attempts: int = 5, delay: float = 3.0) -> tuple[str, dict[str, Param]]:
        """remote_info() with retries; raises if the other radio never answers."""
        for i in range(1, attempts + 1):
            ver, params = self.remote_info()
            if params:
                return ver, params
            self.log(f"no reply from the other radio ({i}/{attempts})")
            if i < attempts:
                time.sleep(delay)
        raise RemoteNotRespondingError(
            "Radio A cannot hear the other radio.\nCheck that it is powered, both have the same "
            "NETID / AIR_SPEED / frequencies, antennas are fitted, and the radios are at least "
            "1 m apart.")

    def remote_command(self, cmd: str, retries: int = 3):
        """Send an RT... command over the air and wait for the remote's OK.
        Packets can drop on the air, so retry; setting a value twice is harmless."""
        last = None
        for _ in range(retries):
            try:
                return self.command(cmd, timeout=3.0, quiet=0.6, expect_ok=True)
            except CommandError as e:
                if "rejected" in str(e):
                    raise CommandError(f"The remote radio rejected '{cmd}' (value out of range "
                                       f"or setting not supported).")
                last = e
        raise RemoteNotRespondingError(f"The remote radio did not confirm '{cmd}' after {retries} "
                                       f"tries. The link may be weak; move the radios closer.") from last


# --------------------------------------------------------------------------
# Workflows (each opens and closes its own ports)
# --------------------------------------------------------------------------
def read_radio(port: str, label: str, log: LogFn):
    with SiKRadio(port, label, log) as r:
        r.connect()
        r.read_info()
        return r.version, r.params, r.baud


def write_radio(port: str, changes: dict[str, int], log: LogFn):
    """ATSn= for each change, AT&W, ATZ. Returns (version, params-after)."""
    with SiKRadio(port, "A", log) as r:
        r.connect()
        r.read_info()
        changes = {k: v for k, v in changes.items() if r.params.get(k) is None or r.params[k].value != v}
        if not changes:
            r.log("already set; nothing to change")
            return r.version, r.params
        r.set_params(changes)
        r.save_and_reboot()
        if "S1" in changes and changes["S1"] in SERIAL_SPEED_CODES:
            r.log(f"note: serial speed is now {SERIAL_SPEED_CODES[changes['S1']]} baud")
        return r.version, r.params


def pair(port_a: str, port_b: str, extra: Iterable[str], log: LogFn, settle: float = 4.0):
    """Copy must-match + extra settings from A to B, save, reboot B, then check the link."""
    if port_a == port_b:
        raise SiKError("Radio A and radio B are the same port. Pick two different ports.")
    regs = list(dict.fromkeys(MUST_MATCH + [k for k in extra if k not in READ_ONLY]))
    log(f"Pairing {port_a} (A) -> {port_b} (B); copying {', '.join(regs)}")

    with SiKRadio(port_a, "A", log) as a:
        a.connect()
        a.read_info()
        a.exit_command_mode()
    with SiKRadio(port_b, "B", log) as b:
        b.connect()
        b.read_info()
        if a.version.strip() != b.version.strip():
            raise FirmwareMismatchError(
                f"The radios run different firmware:\n  A: {a.version}\n  B: {b.version}\n"
                f"Flash both with the same SiK firmware (e.g. in Mission Planner) before pairing.")
        missing = [k for k in regs if k not in a.params or k not in b.params]
        if missing:
            raise CommandError(f"Setting(s) {', '.join(missing)} not present on both radios.")
        changes = {k: a.params[k].value for k in regs if a.params[k].value != b.params[k].value}
        if changes:
            b.set_params(changes)
            b.save_and_reboot()
        else:
            log("[B] already matches A")
            b.exit_command_mode()

    if changes:
        log(f"waiting {settle:.0f} s for B to reboot ...")
        time.sleep(settle)
    return check_link(port_a, regs, log)


def check_link(port_a: str, regs: Iterable[str], log: LogFn, attempts: int = 5,
               delay: float = 3.0):
    """Ask radio A for the remote radio's settings over the air (RTI5) and compare."""
    regs = list(regs)
    log(f"Checking link through {port_a} ...")
    with SiKRadio(port_a, "A", log) as a:
        a.connect()
        a.read_info()
        rver, remote = a.query_remote(attempts, delay)
        log("A vs remote:\n" + format_table({k: a.params[k] for k in regs if k in a.params},
                                             {k: remote[k] for k in regs if k in remote},
                                             headers=("A", "Remote")))
        bad = [k for k in regs if k not in remote or k not in a.params or a.params[k].value != remote[k].value]
        if rver and rver.strip() != a.version.strip():
            bad.append("firmware")
        if bad:
            raise LinkMismatchError(f"Linked, but these differ between the radios: {', '.join(bad)}. "
                                    f"Run Pair A → B to fix.")
        log("LINK OK: both radios match")
        return a.params, remote


def copy_to_remote(port_a: str, local_changes: dict[str, int], extra: Iterable[str], log: LogFn,
                   settle: float = 5.0):
    """Over the air: give the linked remote radio A's required settings (plus extras), applying
    any pending changes to both radios, then reboot both together and check the link.

    Order keeps the radios safe: nothing changes until both have saved, so if any step fails
    before the reboots, both keep running on their old settings."""
    regs = list(dict.fromkeys(MUST_MATCH + [k for k in extra if k not in READ_ONLY]))
    log(f"Copying to remote through {port_a}: {', '.join(regs)}")
    with SiKRadio(port_a, "A", log) as a:
        a.connect()
        a.read_info()
        rver, remote = a.query_remote()
        if rver and rver.strip() != a.version.strip():
            raise FirmwareMismatchError(
                f"The radios run different firmware:\n  A: {a.version}\n  Remote: {rver}\n"
                f"Flash both with the same SiK firmware before copying settings.")
        desired = {k: p.value for k, p in a.params.items()}
        desired.update(local_changes)
        missing = [k for k in regs if k not in remote]
        if missing:
            raise CommandError(f"The remote radio has no setting(s) {', '.join(missing)}.")
        remote_changes = {k: desired[k] for k in regs if remote[k].value != desired[k]}
        local_changes = {k: v for k, v in local_changes.items()
                         if k not in a.params or a.params[k].value != v}
        if not remote_changes and not local_changes:
            log("Both radios already have these settings; nothing to do.")
            return a.params, remote

        # 1. remote: set and save (takes effect only after its reboot)
        for k in sort_keys(remote_changes):
            log(f"[remote] {k} {remote[k].name}: {remote[k].value} -> {remote_changes[k]}")
            a.remote_command(f"RT{k}={remote_changes[k]}")
        if remote_changes:
            log("[remote] saving (RT&W)")
            a.remote_command("RT&W")
        # 2. local: set and save
        if local_changes:
            a.set_params(local_changes)
            a.log("saving (AT&W)")
            a.command("AT&W", expect_ok=True)
        # 3. reboot remote first (needs the link), then local
        if remote_changes:
            log("[remote] rebooting (RTZ)")
            a.command("RTZ", timeout=1.0)
        a.log("rebooting (ATZ)")
        a.reboot()

    log(f"waiting {settle:.0f} s for both radios to reboot and find each other ...")
    time.sleep(settle)
    return check_link(port_a, regs, log)


# --------------------------------------------------------------------------
# Profiles (JSON)
# --------------------------------------------------------------------------
def save_profile(path: str, params: dict[str, Param], firmware: str, copy_extra: Iterable[str],
                 overrides: dict[str, int]):
    data = {
        "firmware": firmware,
        "copy_extra": sort_keys(copy_extra),
        "params": {k: {"name": params[k].name if k in params else "",
                       "value": overrides.get(k, params[k].value if k in params else None)}
                   for k in sort_keys(list(params) + list(overrides)) if k not in READ_ONLY},
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_profile(path: str) -> dict:
    """Returns {'firmware', 'copy_extra': [keys], 'params': {key: int}, 'names': {key: str}}."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        params, names = {}, {}
        for k, v in (data.get("params") or {}).items():
            key = resolve_key(k) if re.fullmatch(r"[Ss]?\d+", k) else k.upper()
            if isinstance(v, dict):
                if v.get("value") is None:
                    continue
                params[key] = int(v["value"])
                names[key] = v.get("name", "")
            else:
                params[key] = int(v)
        return {"firmware": data.get("firmware", ""),
                "copy_extra": [resolve_key(k) for k in data.get("copy_extra", [])],
                "params": params, "names": names}
    except (OSError, ValueError, TypeError, AttributeError) as e:
        raise SiKError(f"Could not read profile {path}: {e}")
