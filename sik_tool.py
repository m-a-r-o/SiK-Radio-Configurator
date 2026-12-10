#!/usr/bin/env python3
"""
SiK telemetry radio configurator / pairing tool (CLI + Tkinter GUI).

  python sik_tool.py                       # GUI
  python sik_tool.py list
  python sik_tool.py info COM5
  python sik_tool.py set COM5 NETID=42 S4=20        # ATSn=, AT&W, ATZ
  python sik_tool.py pair COM5 COM6 --extra S4,S6   # copy A -> B, reboot, verify via RTI5
  python sik_tool.py verify COM5
  python sik_tool.py save-profile COM5 myradio.json --extra S4
  python sik_tool.py set COM6 --profile myradio.json

Global flags (before the command): --dry-run  --sim  --bauds 57600,115200  -v
--sim adds simulated radios SIM1/SIM2/SIM3 so everything can be tried without hardware.
"""
from __future__ import annotations

import argparse
import os
import queue
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from sik_core import (DEFAULT_BAUDS, MUST_MATCH, READ_ONLY, Options, Param, SiKError,  # noqa: E402
                      format_table, list_serial_ports, load_profile, pair, parse_assignments,
                      read_radio, resolve_key, save_profile, sort_keys, verify_link, write_radio)


def _ts_log(msg: str):
    print(f"{time.strftime('%H:%M:%S')} {msg}", flush=True)


def _extra_list(s: str | None) -> list[str]:
    return [resolve_key(x) for x in s.split(",") if x.strip()] if s else []


# ==========================================================================
# CLI
# ==========================================================================
def run_cli(args, opts: Options) -> int:
    cmd = args.cmd
    if cmd == "list":
        ports = list_serial_ports(opts.sim)
        if not ports:
            print("No serial ports found.")
        for dev, desc in ports:
            print(f"  {dev:<10} {desc}")
        return 0

    if cmd == "info":
        ver, params, baud = read_radio(args.port, opts)
        print(f"\nPort {args.port} @ {baud} baud\nFirmware: {ver}\n" + format_table(params))
        return 0

    if cmd == "set":
        changes = {}
        if args.profile:
            prof = load_profile(args.profile)
            changes.update(prof["params"])
            opts.log(f"profile {args.profile}: {len(prof['params'])} params"
                     + (f" (made on '{prof['firmware']}')" if prof["firmware"] else ""))
        changes.update(parse_assignments(args.assign))
        changes = {k: v for k, v in changes.items() if k not in READ_ONLY}
        if not changes:
            raise SiKError("Nothing to set. Give e.g. NETID=42 or --profile file.json")
        write_radio(args.port, changes, opts, reboot=not args.no_reboot)
        opts.log("done")
        return 0

    if cmd == "pair":
        extra = _extra_list(args.extra)
        if args.profile:
            extra += load_profile(args.profile)["copy_extra"]
        pair(args.port_a, args.port_b, extra, opts, verify=not args.no_verify)
        return 0

    if cmd == "verify":
        verify_link(args.port_a, MUST_MATCH + _extra_list(args.extra), opts)
        return 0

    if cmd == "save-profile":
        ver, params, _ = read_radio(args.port, opts)
        save_profile(args.out, params, ver, _extra_list(args.extra))
        opts.log(f"profile written to {args.out}")
        return 0
    return 1


# ==========================================================================
# GUI
# ==========================================================================
def run_gui(opts: Options):
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
    from tkinter.scrolledtext import ScrolledText

    class App:
        def __init__(self, root: tk.Tk):
            self.root = root
            root.title("SiK Radio Tool" + ("  [SIMULATION]" if opts.sim else ""))
            root.geometry("900x720")
            self.q: queue.Queue = queue.Queue()
            self.params_a: dict[str, Param] = {}
            self.names: dict[str, str] = {}
            self.version_a = ""
            self.pending: dict[str, int] = {}
            self.extra: set[str] = set()
            self.busy = False
            self.buttons: list[ttk.Button] = []

            self.dry_run = tk.BooleanVar(value=opts.dry_run)
            self.verbose = tk.BooleanVar(value=opts.verbose)
            self.bauds = tk.StringVar(value=",".join(map(str, opts.bauds)))
            self.port_a = tk.StringVar()
            self.port_b = tk.StringVar()
            self.fw_a = tk.StringVar(value="Firmware A: (not read)")
            self.fw_b = tk.StringVar(value="Firmware B: (not read)")
            self._build()
            self.refresh_ports()
            root.after(100, self._drain)

        # ---------------- layout ----------------
        def _build(self):
            top = ttk.Frame(self.root, padding=6)
            top.pack(fill="x")
            ttk.Label(top, text="Radio A (source):").grid(row=0, column=0, sticky="w")
            self.cb_a = ttk.Combobox(top, textvariable=self.port_a, width=34)
            self.cb_a.grid(row=0, column=1, padx=4)
            ttk.Label(top, text="Radio B (target):").grid(row=0, column=2, sticky="w")
            self.cb_b = ttk.Combobox(top, textvariable=self.port_b, width=34)
            self.cb_b.grid(row=0, column=3, padx=4)
            self._btn(top, "Refresh ports", self.refresh_ports).grid(row=0, column=4, padx=4)
            ttk.Label(top, text="Bauds:").grid(row=1, column=0, sticky="w")
            ttk.Entry(top, textvariable=self.bauds, width=36).grid(row=1, column=1, sticky="w", padx=4)
            ttk.Checkbutton(top, text="Dry run (no writes)", variable=self.dry_run).grid(row=1, column=2, sticky="w")
            ttk.Checkbutton(top, text="Verbose log", variable=self.verbose).grid(row=1, column=3, sticky="w")
            ttk.Label(top, textvariable=self.fw_a).grid(row=2, column=0, columnspan=2, sticky="w")
            ttk.Label(top, textvariable=self.fw_b).grid(row=2, column=2, columnspan=3, sticky="w")

            bar = ttk.Frame(self.root, padding=(6, 0))
            bar.pack(fill="x")
            for text, fn in [("Read A", self.read_a), ("Read B", self.read_b),
                             ("Write A (save+reboot)", self.write_a), ("Pair A → B", self.pair),
                             ("Verify link", self.verify), ("Load profile…", self.load_profile),
                             ("Save profile…", self.save_profile), ("Clear edits", self.clear_edits)]:
                self._btn(bar, text, fn).pack(side="left", padx=2, pady=4)

            ttk.Label(self.root, padding=(8, 0), foreground="#555",
                      text="To change a setting (e.g. S3 NETID): Read A, double-click its 'New value' cell, "
                           "type the value, then Write A.  To make B match A: Pair A → B.").pack(fill="x")

            mid = ttk.Frame(self.root, padding=6)
            mid.pack(fill="both", expand=True)
            cols = ("reg", "name", "a", "new", "copy")
            self.tree = ttk.Treeview(mid, columns=cols, show="headings", height=17)
            for c, t, w in zip(cols, ("Reg", "Name", "Radio A", "New value (dbl-click)",
                                      "Copy to B (dbl-click)"), (60, 160, 100, 170, 170)):
                self.tree.heading(c, text=t)
                self.tree.column(c, width=w, anchor="w" if c == "name" else "center")
            self.tree.tag_configure("edited", background="#fff3c4")
            self.tree.pack(side="left", fill="both", expand=True)
            sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
            sb.pack(side="left", fill="y")
            self.tree.configure(yscrollcommand=sb.set)
            self.tree.bind("<Double-1>", self._on_dbl)

            logf = ttk.LabelFrame(self.root, text="Log", padding=4)
            logf.pack(fill="both", expand=True, padx=6, pady=(0, 6))
            self.logw = ScrolledText(logf, height=14, font=("Consolas", 9), state="disabled")
            self.logw.pack(fill="both", expand=True)
            self.logw.tag_configure("err", foreground="#c00000")
            self.logw.tag_configure("ok", foreground="#007000")
            self.logw.tag_configure("dry", foreground="#8a5a00")

        def _btn(self, parent, text, fn):
            b = ttk.Button(parent, text=text, command=fn)
            self.buttons.append(b)
            return b

        # ---------------- helpers ----------------
        def log(self, msg: str):                      # thread-safe
            self.q.put(("log", msg))

        def _append(self, msg: str):
            tag = ("err" if "ERROR" in msg or "FAILED" in msg else
                   "ok" if "VERIFIED" in msg or "OK at" in msg else
                   "dry" if "dry-run" in msg else None)
            self.logw.configure(state="normal")
            for line in msg.splitlines() or [""]:
                self.logw.insert("end", f"{time.strftime('%H:%M:%S')} {line}\n", tag)
            self.logw.see("end")
            self.logw.configure(state="disabled")

        def _opts(self) -> Options:
            try:
                bauds = [int(x) for x in self.bauds.get().replace(" ", "").split(",") if x]
            except ValueError:
                raise SiKError("Baud list must be comma-separated integers, e.g. 57600,115200")
            return Options(dry_run=self.dry_run.get(), sim=opts.sim, verbose=self.verbose.get(),
                           bauds=bauds or list(DEFAULT_BAUDS), log=self.log)

        @staticmethod
        def _dev(s: str) -> str:
            return s.split(" ", 1)[0].strip()

        def _port(self, var, which):
            p = self._dev(var.get())
            if not p:
                raise SiKError(f"Select a COM port for radio {which}.")
            return p

        def run_bg(self, label, fn, on_done=None):
            if self.busy:
                return
            try:
                o = self._opts()
            except SiKError as e:
                messagebox.showerror(e.title, str(e))
                return
            self.busy = True
            for b in self.buttons:
                b.state(["disabled"])
            self._append(f"--- {label}{'  [DRY RUN]' if o.dry_run else ''} ---")

            def work():
                try:
                    res = fn(o)
                    self.q.put(("done", on_done, res))
                except SiKError as e:
                    self.q.put(("error", e))
                except Exception as e:  # unexpected: show traceback in log
                    self.q.put(("log", traceback.format_exc()))
                    self.q.put(("error", SiKError(f"Unexpected error: {e}")))
                finally:
                    self.q.put(("idle",))
            threading.Thread(target=work, daemon=True).start()

        def _drain(self):
            try:
                while True:
                    item = self.q.get_nowait()
                    kind = item[0]
                    if kind == "log":
                        self._append(item[1])
                    elif kind == "done" and item[1]:
                        item[1](item[2])
                    elif kind == "error":
                        e = item[1]
                        self._append(f"ERROR ({e.title}): {e}")
                        messagebox.showerror(e.title, str(e))
                    elif kind == "idle":
                        self.busy = False
                        for b in self.buttons:
                            b.state(["!disabled"])
            except queue.Empty:
                pass
            self.root.after(100, self._drain)

        # ---------------- table ----------------
        def refresh_table(self):
            self.tree.delete(*self.tree.get_children())
            for k in sort_keys(list(self.params_a) + list(self.pending)):
                p = self.params_a.get(k)
                name = p.name if p else self.names.get(k, "")
                new = self.pending.get(k, "")
                copy = "required" if k in MUST_MATCH else ("read-only" if k in READ_ONLY else
                                                           ("yes" if k in self.extra else "no"))
                self.tree.insert("", "end", iid=k, values=(k, name, "" if p is None else p.value, new, copy),
                                 tags=("edited",) if k in self.pending else ())

        def _on_dbl(self, ev):
            k = self.tree.identify_row(ev.y)
            col = self.tree.identify_column(ev.x)
            if not k:
                return
            if col == "#4":
                if k in READ_ONLY:
                    messagebox.showinfo("Read-only", f"{k} is read-only.")
                    return
                cur = self.pending.get(k, self.params_a[k].value if k in self.params_a else "")
                s = simpledialog.askstring("Set value", f"New value for {k} {self.tree.set(k, 'name')}\n"
                                           f"(blank = no change):", initialvalue=str(cur), parent=self.root)
                if s is None:
                    return
                s = s.strip()
                if not s or (k in self.params_a and s == str(self.params_a[k].value)):
                    self.pending.pop(k, None)
                else:
                    try:
                        self.pending[k] = int(s)
                    except ValueError:
                        messagebox.showerror("Invalid value", f"'{s}' is not an integer.")
                        return
                self.refresh_table()
            elif col == "#5" and k not in MUST_MATCH and k not in READ_ONLY:
                self.extra ^= {k}
                self.refresh_table()

        def clear_edits(self):
            self.pending.clear()
            self.refresh_table()

        # ---------------- actions ----------------
        def refresh_ports(self):
            ports = [f"{d}  {desc}" for d, desc in list_serial_ports(opts.sim)]
            self.cb_a["values"] = ports
            self.cb_b["values"] = ports
            if ports and not self.port_a.get():
                self.port_a.set(ports[0])
            if len(ports) > 1 and not self.port_b.get():
                self.port_b.set(ports[1])
            self._append(f"found {len(ports)} port(s): " + ", ".join(self._dev(p) for p in ports))

        def read_a(self):
            try:
                port = self._port(self.port_a, "A")
            except SiKError as e:
                return messagebox.showerror(e.title, str(e))

            def done(res):
                self.version_a, self.params_a, baud = res
                self.fw_a.set(f"Firmware A: {self.version_a}  ({baud} baud)")
                self.refresh_table()
            self.run_bg(f"Read A ({port})", lambda o: read_radio(port, o, "A"), done)

        def read_b(self):
            try:
                port = self._port(self.port_b, "B")
            except SiKError as e:
                return messagebox.showerror(e.title, str(e))

            def done(res):
                ver, params, baud = res
                self.fw_b.set(f"Firmware B: {ver}  ({baud} baud)")
                if self.version_a and ver.strip() != self.version_a.strip():
                    self._append(f"ERROR: firmware mismatch: A='{self.version_a}' B='{ver}'")
                if self.params_a:
                    self._append("A vs B:\n" + format_table(self.params_a, params, highlight=MUST_MATCH))
                else:
                    self._append("B parameters:\n" + format_table(params))
            self.run_bg(f"Read B ({port})", lambda o: read_radio(port, o, "B"), done)

        def write_a(self):
            try:
                port = self._port(self.port_a, "A")
            except SiKError as e:
                return messagebox.showerror(e.title, str(e))
            if not self.pending:
                return messagebox.showinfo("Nothing to write", "Double-click 'New value' cells to edit first.")
            changes = dict(self.pending)
            summary = "\n".join(f"  {k} {self.names.get(k) or (self.params_a[k].name if k in self.params_a else '')}"
                                f" = {v}" for k, v in sorted(changes.items(), key=lambda kv: int(kv[0][1:])))
            if not messagebox.askyesno("Write radio A", f"Write to {port}, save (AT&W) and reboot (ATZ)?\n\n"
                                       f"{summary}" + ("\n\n(DRY RUN: nothing will be sent)" if self.dry_run.get() else "")):
                return

            def done(res):
                if not self.dry_run.get():
                    self.version_a, self.params_a = res
                    self.pending.clear()
                self.refresh_table()
                self._append("write complete" + ("" if self.dry_run.get() else "; radio A rebooted"))
            self.run_bg(f"Write A ({port})", lambda o: write_radio(port, changes, o, "A"), done)

        def pair(self):
            try:
                pa, pb = self._port(self.port_a, "A"), self._port(self.port_b, "B")
            except SiKError as e:
                return messagebox.showerror(e.title, str(e))
            if self.pending:
                return messagebox.showwarning(
                    "Unwritten edits", "Radio A has edits that are not written yet. Pairing copies the values "
                    "stored on radio A, so click 'Write A' first (or 'Clear edits').")
            extra = sorted(self.extra, key=lambda k: int(k[1:]))
            regs = MUST_MATCH + extra
            if not messagebox.askyesno("Pair radios", f"Copy {', '.join(regs)} from A ({pa}) to B ({pb}), "
                                       f"save and reboot B, then verify the link?"
                                       + ("\n\n(DRY RUN: nothing will be written)" if self.dry_run.get() else "")):
                return
            self.run_bg(f"Pair {pa} -> {pb}", lambda o: pair(pa, pb, extra, o), lambda _: None)

        def verify(self):
            try:
                pa = self._port(self.port_a, "A")
            except SiKError as e:
                return messagebox.showerror(e.title, str(e))
            regs = MUST_MATCH + sorted(self.extra, key=lambda k: int(k[1:]))
            self.run_bg(f"Verify link via {pa}", lambda o: verify_link(pa, regs, o), lambda _: None)

        def load_profile(self):
            path = filedialog.askopenfilename(filetypes=[("SiK profile", "*.json"), ("All files", "*.*")])
            if not path:
                return
            try:
                prof = load_profile(path)
                params = {}
                for k, v in prof["params"].items():
                    params[resolve_key(k, self.params_a) if not k[1:].isdigit() else k] = v
            except SiKError as e:
                return messagebox.showerror(e.title, str(e))
            self.names.update(prof["names"])
            self.pending = {k: v for k, v in params.items()
                            if k not in READ_ONLY and (k not in self.params_a or self.params_a[k].value != v)}
            self.extra = set(prof["copy_extra"]) - set(MUST_MATCH)
            self.refresh_table()
            self._append(f"loaded profile {os.path.basename(path)}: {len(self.pending)} value(s) differ "
                         f"from radio A; copy extras: {', '.join(sorted(self.extra)) or 'none'}")
            if prof["firmware"] and self.version_a and prof["firmware"].strip() != self.version_a.strip():
                self._append(f"ERROR: profile firmware '{prof['firmware']}' != radio A '{self.version_a}'")
                messagebox.showwarning("Firmware differs", f"Profile was saved from '{prof['firmware']}'\n"
                                       f"Radio A runs '{self.version_a}'. Check values before writing.")

        def save_profile(self):
            if not self.params_a and not self.pending:
                return messagebox.showinfo("Nothing to save", "Read radio A (or load a profile) first.")
            path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("SiK profile", "*.json")])
            if not path:
                return
            params = dict(self.params_a)
            for k in self.pending:
                if k not in params:
                    params[k] = Param(int(k[1:]), self.names.get(k, ""), self.pending[k])
            save_profile(path, params, self.version_a, self.extra, self.pending)
            self._append(f"profile saved to {path}")

    root = tk.Tk()
    App(root)
    root.mainloop()


# ==========================================================================
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Configure and pair SiK telemetry radios.",
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="read radios but never send ATSn=/AT&W/ATZ")
    ap.add_argument("--sim", action="store_true", help="add simulated radios SIM1/SIM2/SIM3")
    ap.add_argument("--bauds", default=",".join(map(str, DEFAULT_BAUDS)), help="baud rates to try, in order")
    ap.add_argument("-v", "--verbose", action="store_true", help="log raw radio responses")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("gui", help="open the GUI (default)")
    sub.add_parser("list", help="list serial ports")
    p = sub.add_parser("info", help="read ATI / ATI5")
    p.add_argument("port")
    p = sub.add_parser("set", help="set params, AT&W, ATZ")
    p.add_argument("port")
    p.add_argument("assign", nargs="*", help="e.g. NETID=42 S4=20")
    p.add_argument("--profile", help="JSON profile whose params to apply")
    p.add_argument("--no-reboot", action="store_true", help="save but don't send ATZ")
    p = sub.add_parser("pair", help="copy must-match (+extra) params from A to B, reboot, verify")
    p.add_argument("port_a")
    p.add_argument("port_b")
    p.add_argument("--extra", help="extra registers to copy, e.g. S4,S6 or TXPOWER")
    p.add_argument("--profile", help="take copy_extra list from this profile")
    p.add_argument("--no-verify", action="store_true")
    p = sub.add_parser("verify", help="query remote via RTI5 from radio A and compare")
    p.add_argument("port_a")
    p.add_argument("--extra", help="extra registers to compare")
    p = sub.add_parser("save-profile", help="read a radio and save its params as JSON")
    p.add_argument("port")
    p.add_argument("out")
    p.add_argument("--extra", help="registers to store in copy_extra")
    args = ap.parse_args(argv)

    try:
        bauds = [int(x) for x in args.bauds.split(",") if x.strip()]
    except ValueError:
        ap.error("--bauds must be comma-separated integers")
    opts = Options(dry_run=args.dry_run, sim=args.sim, verbose=args.verbose, bauds=bauds, log=_ts_log)

    if args.cmd in (None, "gui"):
        run_gui(opts)
        return 0
    if args.dry_run:
        _ts_log("DRY RUN: radios are read but nothing is written")
    try:
        return run_cli(args, opts)
    except SiKError as e:
        print(f"\nERROR ({e.title}): {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\ninterrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
