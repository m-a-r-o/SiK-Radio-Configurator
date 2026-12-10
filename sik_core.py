"""
SiK telemetry radio configuration core: serial/AT-command layer and workflows.

No GUI code here; both the CLI and the Tkinter GUI drive these functions.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

try:
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    raise SystemExit("pyserial is required:  pip install pyserial")

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
GUARD_TIME = 1.1            # seconds of silence before and after "+++"
ENTER_RETRIES = 3           # "+++" attempts per baud rate
# SiK factory default (57600) first, then 115200, then the other standard rates.
DEFAULT_BAUDS = [57600, 115200, 9600, 19200, 38400, 230400]

# Registers that must be identical on both radios or they will never link.
MUST_MATCH = ["S2", "S3", "S5", "S8", "S9", "S10", "S12", "S15"]
READ_ONLY = {"S0"}          # FORMAT (EEPROM format version)

# Commands that change radio state; suppressed in dry-run mode.
WRITE_PREFIXES = ("ATS", "RTS", "AT&W", "RT&W", "ATZ", "RTZ", "AT&F", "RT&F")

# SERIAL_SPEED (S1) code -> baud
SERIAL_SPEED_CODES = {1: 1200, 2: 2400, 4: 4800, 9: 9600, 19: 19200,
                      38: 38400, 57: 57600, 115: 115200, 230: 230400}

PARAM_RE = re.compile(r"S(\d+)\s*:\s*([A-Za-z0-9_]+)\s*=\s*(-?\d+)")

LogFn = Callable[[str], None]


# --------------------------------------------------------------------------
# Errors (each carries a human-readable, actionable message)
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
    title = "Link parameters differ"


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
    raise SiKError(f"Unknown parameter '{token}'. Use a register (S3) or a name "
                   f"read from the radio (NETID). Read the radio first to use names.")


def parse_assignments(tokens: Iterable[str]) -> dict[str, int]:
    """'S3=25' / 'NETID=25' -> {'S3': 25} / {'NETID': 25}; names resolved once the radio is read."""
    out = {}
    for tok in tokens:
        if "=" not in tok:
            raise SiKError(f"Bad assignment '{tok}' (expected e.g. S3=25 or NETID=25)")
        k, v = tok.split("=", 1)
        k = k.strip().upper()
        k = f"S{k}" if k.isdigit() else k
        try:
            out[k] = int(v)
        except ValueError:
            raise SiKError(f"Value for {k} must be an integer, got '{v}'")
    return out


def format_table(params: dict[str, Param], other: dict[str, Param] | None = None,
                 headers=("Radio A", "Radio B"), highlight: Iterable[str] = ()) -> str:
    hl = set(highlight)
    rows = []
    for k in sort_keys(list(params) + list(other or {})):
        p = params.get(k) or (other or {}).get(k)
        a = params.get(k)
        row = f"  {k:<4} {p.name:<14} {('' if a is None else a.value):>8}"
        if other is not None:
            b = other.get(k)
            bv = "" if b is None else b.value
            diff = a is None or b is None or a.value != b.value
            mark = ("  <-- differs" if diff else "") + ("  (must match)" if k in hl else "")
            row += f" {bv:>8}{mark}"
        rows.append(row)
    head = f"  {'Reg':<4} {'Name':<14} {headers[0]:>8}"
    if other is not None:
        head += f" {headers[1]:>8}"
    return "\n".join([head] + rows)


# --------------------------------------------------------------------------
# Ports
# --------------------------------------------------------------------------
def list_serial_ports(sim: bool = False) -> list[tuple[str, str]]:
    ports = [(p.device, p.description or "") for p in sorted(list_ports.comports(), key=lambda p: p.device)]
    if sim:
        from sik_sim import SIM_PORTS
        ports += [(name, desc) for name, desc in SIM_PORTS.items()]
    return ports


def open_serial(port: str, baud: int, sim: bool = False):
    if sim and port.upper().startswith("SIM"):
        from sik_sim import SimSerial
        return SimSerial(port.upper(), baud)
    try:
        return serial.Serial(port, baud, timeout=0.05, write_timeout=2)
    except serial.SerialException as e:
        msg = str(e)
        low = msg.lower()
        if any(s in low for s in ("permission", "access is denied", "busy", "errno 16")):
            raise PortBusyError(
                f"{port} is busy or access was denied. Close Mission Planner, QGroundControl, "
                f"MAVProxy, a serial terminal, or another copy of this tool that has it open, "
                f"then retry.\n({msg})")
        if any(s in low for s in ("filenotfound", "cannot find", "no such file")):
            raise PortNotFoundError(
                f"{port} does not exist. Check the USB cable / FTDI driver and refresh the port list.\n({msg})")
        raise SiKError(f"Could not open {port}: {msg}")


# --------------------------------------------------------------------------
# Radio
# --------------------------------------------------------------------------
class SiKRadio:
    def __init__(self, port: str, log: LogFn = print, dry_run: bool = False,
                 sim: bool = False, label: str = "A", verbose: bool = False):
        self.port = port
        self.label = label
        self.dry_run = dry_run
        self.sim = sim
        self._log = log
        self.verbose = verbose
        self.ser = None
        self.baud: int | None = None
        self.in_cmd = False
        self.version = ""
        self.params: dict[str, Param] = {}

    # -- logging --
    def log(self, msg: str):
        self._log(f"[{self.label}] {msg}")

    def debug(self, msg: str):
        if self.verbose:
            self._log(f"[{self.label}]   . {msg}")

    # -- context manager --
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
        for attempt in range(1, ENTER_RETRIES + 1):
            self.ser.reset_input_buffer()          # flush stale data / MAVLink
            time.sleep(GUARD_TIME)                 # pre guard: silence
            self.ser.write(b"+++")                 # no line ending
            self.ser.flush()
            time.sleep(GUARD_TIME)                 # post guard: silence
            data = self._read_quiet(timeout=1.0, quiet=0.3, until=b"OK\r\n")
            self.debug(f"+++ attempt {attempt}: {data[-60:]!r}")
            if b"OK\r\n" in data or data.rstrip().endswith(b"OK"):
                self.in_cmd = True
                return True
            # Maybe the radio was already in command mode (then "+++" was just
            # buffered as text). Clear the line and send a plain AT.
            self.ser.write(b"\r\nAT\r\n")
            data = self._read_quiet(timeout=0.8, quiet=0.25, until=b"OK\r\n")
            self.debug(f"AT probe: {data[-60:]!r}")
            if b"OK\r\n" in data:
                self.in_cmd = True
                return True
        return False

    def connect(self, bauds: Iterable[int] | None = None) -> int:
        bauds = list(dict.fromkeys(bauds or DEFAULT_BAUDS))
        for baud in bauds:
            if self.ser is None:
                self.ser = open_serial(self.port, baud, self.sim)  # may raise PortBusy
            else:
                self.ser.baudrate = baud
            self.log(f"{self.port}: trying {baud} baud ...")
            if self._enter_command_mode():
                self.baud = baud
                self.log(f"command mode OK at {baud} baud")
                return baud
        self.close()
        raise NoResponseError(
            f"No 'OK' from {self.port} at any baud rate ({', '.join(map(str, bauds))}), "
            f"{ENTER_RETRIES} attempts each.\nCheck: radio powered (LED on), correct COM port, "
            f"not an autopilot port, nothing else writing to the radio. If the radio was set "
            f"to an unusual SERIAL_SPEED add it with --bauds.")

    def command(self, cmd: str, timeout: float = 2.0, quiet: float = 0.3,
                expect_ok: bool = False) -> list[str]:
        if not self.in_cmd:
            raise SiKError(f"{self.label}: not in command mode (call connect first)")
        if self.dry_run and cmd.upper().startswith(WRITE_PREFIXES):
            self.log(f"[dry-run] would send: {cmd}")
            return ["OK"]
        self.ser.reset_input_buffer()
        self.ser.write(cmd.encode("ascii") + b"\r\n")
        data = self._read_quiet(timeout, quiet, until=b"OK\r\n" if expect_ok else None)
        lines = [l.strip() for l in data.decode("ascii", "replace").splitlines()]
        lines = [l for l in lines if l and l.upper() != cmd.upper()]   # drop echo
        self.debug(f"{cmd} -> {lines}")
        if expect_ok:
            if "ERROR" in lines:
                raise CommandError(f"Radio {self.label} answered ERROR to '{cmd}' "
                                   f"(value out of range, unknown register, or read-only).")
            if "OK" not in lines:
                raise CommandError(f"Radio {self.label} gave no OK to '{cmd}' (got {lines!r}).")
        return lines

    # -- high level --
    def read_info(self):
        lines = self.command("ATI", timeout=1.5)
        self.version = lines[0] if lines else ""
        if not self.version:
            raise CommandError(f"Radio {self.label} returned nothing for ATI.")
        self.log(f"firmware: {self.version}")
        self.params = parse_params(self.command("ATI5", timeout=3.0, quiet=0.4))
        if not self.params:
            raise CommandError(f"Radio {self.label} returned no parameters for ATI5.")
        self.log(f"read {len(self.params)} parameters")
        return self.version, self.params

    def set_params(self, changes: dict[str, int]):
        for key in sort_keys(changes):
            if key in READ_ONLY:
                raise CommandError(f"{key} is read-only and cannot be written.")
            if self.params and key not in self.params:
                raise CommandError(f"Radio {self.label} has no register {key} "
                                   f"(firmware '{self.version}').")
            old = self.params.get(key)
            name = old.name if old else ""
            self.log(f"set {key} {name}: {old.value if old else '?'} -> {changes[key]}")
            self.command(f"AT{key}={changes[key]}", expect_ok=True)
            if old and not self.dry_run:
                old.value = changes[key]

    def save(self):
        self.log("saving to EEPROM (AT&W)")
        self.command("AT&W", expect_ok=True)

    def reboot(self):
        self.log("rebooting (ATZ)")
        self.command("ATZ", timeout=0.5)
        if not self.dry_run:
            self.in_cmd = False
            s1 = self.params.get("S1")
            if s1 and s1.value in SERIAL_SPEED_CODES:
                self.baud = SERIAL_SPEED_CODES[s1.value]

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


# --------------------------------------------------------------------------
# Workflows
# --------------------------------------------------------------------------
@dataclass
class Options:
    dry_run: bool = False
    sim: bool = False
    verbose: bool = False
    bauds: list[int] = field(default_factory=lambda: list(DEFAULT_BAUDS))
    log: LogFn = print

    def radio(self, port: str, label: str) -> SiKRadio:
        return SiKRadio(port, self.log, self.dry_run, self.sim, label, self.verbose)


def _bauds_pref(opts: Options, first: int | None) -> list[int]:
    return ([first] if first else []) + [b for b in opts.bauds if b != first]


def read_radio(port: str, opts: Options, label: str = "A"):
    with opts.radio(port, label) as r:
        r.connect(opts.bauds)
        r.read_info()
        return r.version, r.params, r.baud


def write_radio(port: str, changes: dict[str, int], opts: Options, label: str = "A",
                reboot: bool = True):
    """Apply ATSn= changes, AT&W, and optionally ATZ. Returns (version, params-after)."""
    with opts.radio(port, label) as r:
        r.connect(opts.bauds)
        r.read_info()
        changes = {resolve_key(k, r.params): v for k, v in changes.items()}   # allow NETID=..
        changes = {k: v for k, v in changes.items() if r.params.get(k) is None or r.params[k].value != v}
        if not changes:
            r.log("nothing to change; radio already has these values")
            return r.version, r.params
        r.set_params(changes)
        r.save()
        if reboot:
            r.reboot()
            if "S1" in changes and changes["S1"] in SERIAL_SPEED_CODES:
                r.log(f"NOTE: serial speed is now {SERIAL_SPEED_CODES[changes['S1']]} baud")
        else:
            r.exit_command_mode()
        return r.version, r.params


def pair(port_a: str, port_b: str, extra: Iterable[str], opts: Options, verify: bool = True,
         settle: float = 4.0):
    """Copy must-match + extra params from radio A to radio B, save, reboot, verify link."""
    if port_a.upper() == port_b.upper():
        raise SiKError("Radio A and radio B are on the same port; pick two different ports.")
    regs = list(dict.fromkeys(MUST_MATCH + [k for k in extra if k not in READ_ONLY]))
    log = opts.log
    log(f"== Pairing {port_a} (A, source) -> {port_b} (B) ==")
    log(f"registers to copy: {', '.join(regs)}")

    with opts.radio(port_a, "A") as a:
        a.connect(opts.bauds)
        a.read_info()
        a.exit_command_mode()
    with opts.radio(port_b, "B") as b:
        b.connect(opts.bauds)
        b.read_info()
        if a.version.strip() != b.version.strip():
            raise FirmwareMismatchError(
                f"Firmware differs:\n  A ({port_a}): {a.version}\n  B ({port_b}): {b.version}\n"
                f"Flash both radios with the same SiK firmware/board build before pairing.")
        log("firmware matches")
        missing = [k for k in regs if k not in a.params or k not in b.params]
        if missing:
            raise CommandError(f"Register(s) {', '.join(missing)} not present on both radios.")
        changes = {k: a.params[k].value for k in regs if a.params[k].value != b.params[k].value}
        log("before:\n" + format_table({k: a.params[k] for k in regs},
                                         {k: b.params[k] for k in regs}, highlight=MUST_MATCH))
        if changes:
            b.set_params(changes)
            b.save()
            b.reboot()
        else:
            log("B already matches A on all selected registers; no writes needed")
            b.exit_command_mode()

    if not verify:
        return None
    if changes and not opts.dry_run:
        log(f"waiting {settle:.0f}s for B to reboot and the link to sync ...")
        time.sleep(settle)
    return verify_link(port_a, regs, opts, first_baud=a.baud)


def verify_link(port_a: str, regs: Iterable[str] | None, opts: Options, attempts: int = 5,
                delay: float = 3.0, first_baud: int | None = None):
    """Enter command mode on A, query the remote with RTI5, compare. Returns (local, remote)."""
    regs = list(regs or MUST_MATCH)
    log = opts.log
    log(f"== Verifying link via {port_a} (RTI5) ==")
    with opts.radio(port_a, "A") as a:
        a.connect(_bauds_pref(opts, first_baud))
        a.read_info()
        rver, remote = "", {}
        for i in range(1, attempts + 1):
            rver, remote = a.remote_info()
            if remote:
                break
            log(f"[A] no reply from remote (attempt {i}/{attempts})"
                + (f"; retrying in {delay:.0f}s" if i < attempts else ""))
            if i < attempts:
                time.sleep(delay)
        if not remote:
            raise RemoteNotRespondingError(
                f"Radio A got no answer to RTI5 after {attempts} attempts.\n"
                f"Check: radio B powered and rebooted (solid green LED on both = linked), "
                f"NETID / AIR_SPEED / frequencies / NUM_CHANNELS identical, antennas fitted, "
                f"radios at least 1 m apart.")
        log(f"remote firmware: {rver or '(unknown)'}")
        log("local vs remote:\n" + format_table({k: a.params[k] for k in regs if k in a.params},
                                                 {k: remote[k] for k in regs if k in remote},
                                                 headers=("Local A", "Remote"), highlight=MUST_MATCH))
        bad = [k for k in regs if k not in remote or k not in a.params or a.params[k].value != remote[k].value]
        if rver and rver.strip() != a.version.strip():
            bad.append("firmware")
        if bad:
            msg = f"Link is up but these differ between A and the remote: {', '.join(bad)}"
            if opts.dry_run:
                log(f"[dry-run] {msg} (expected: nothing was written)")
            else:
                raise LinkMismatchError(msg)
        else:
            log("LINK VERIFIED: remote matches A on all checked registers")
        return a.params, remote


# --------------------------------------------------------------------------
# Profiles
# --------------------------------------------------------------------------
def save_profile(path: str, params: dict[str, Param], firmware: str = "",
                 copy_extra: Iterable[str] = (), overrides: dict[str, int] | None = None):
    overrides = overrides or {}
    data = {
        "tool": "sik_tool",
        "format": 1,
        "firmware": firmware,
        "copy_extra": sort_keys(copy_extra),
        "params": {k: {"name": params[k].name if k in params else "",
                       "value": overrides.get(k, params[k].value if k in params else None)}
                   for k in sort_keys(list(params) + list(overrides)) if k not in READ_ONLY},
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def load_profile(path: str) -> dict:
    """Returns {'firmware': str, 'copy_extra': [..], 'params': {key: int}, 'names': {key: str}}."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError) as e:
        raise SiKError(f"Could not read profile {path}: {e}")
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
