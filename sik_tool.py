#!/usr/bin/env python3
"""SiK Radio Configurator: read, edit, pair and check SiK telemetry radios."""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import json  # noqa: E402

from sik_core import (MUST_MATCH, READ_ONLY, Param, SiKError, check_link, copy_to_remote,  # noqa: E402
                      list_serial_ports, load_profile, pair, read_radio, resolve_key,
                      save_profile, sort_keys, write_radio)
from sik_help import BUTTON_HELP, COLUMN_HELP, MUST_MATCH_NOTE, PARAM_HELP  # noqa: E402

if sys.platform == "win32":
    _CONFIG_DIR = os.environ.get("APPDATA") or os.path.expanduser("~")
    UI_FONT, MONO_FONT = "Segoe UI", "Consolas"
else:
    _CONFIG_DIR = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    UI_FONT, MONO_FONT = "DejaVu Sans", "DejaVu Sans Mono"
SETTINGS_FILE = os.path.join(_CONFIG_DIR, "SiK-Radio-Configurator", "settings.json")


def load_settings() -> dict:
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def store_settings(data: dict):
    try:
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError:
        pass   # not critical


class Tips:
    """Hover tooltips. One tip window at a time; shown after a short delay."""

    def __init__(self, root: tk.Tk, enabled: tk.BooleanVar):
        self.root = root
        self.enabled = enabled
        self.win = None
        self.job = None
        self.key = None

    def schedule(self, key, text, x, y):
        if key == self.key:
            return
        self.hide()
        self.key = key
        if text and self.enabled.get():
            self.job = self.root.after(450, lambda: self._show(text, x, y))

    def _show(self, text, x, y):
        self.job = None
        self.win = tk.Toplevel(self.root)
        self.win.wm_overrideredirect(True)
        self.win.attributes("-topmost", True)
        tk.Label(self.win, text=text, justify="left", wraplength=380, background="#ffffe6",
                 relief="solid", borderwidth=1, padx=7, pady=5, font=(UI_FONT, 9)).pack()
        self.win.update_idletasks()
        # keep the tip on screen
        w, h = self.win.winfo_width(), self.win.winfo_height()
        x = min(x + 14, self.root.winfo_screenwidth() - w - 4)
        y = y + 20 if y + 20 + h < self.root.winfo_screenheight() else y - h - 8
        self.win.geometry(f"+{x}+{y}")

    def hide(self, _=None):
        self.key = None
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        if self.win:
            self.win.destroy()
            self.win = None

    def attach(self, widget, text):
        widget.bind("<Enter>", lambda e: self.schedule(widget, text, e.x_root, e.y_root), add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

HINT = ("1. Pick ports and click Read radios.   2. Double-click a Radio A value, type, press Enter, "
        "then Save to radio A.   3. Pair A → B (both on USB) or Copy to remote (other radio on the "
        "drone, over the air) makes the radios match.")


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("SiK Radio Configurator")
        root.geometry("920x700")
        root.minsize(760, 560)
        self.q: queue.Queue = queue.Queue()
        self.params_a: dict[str, Param] = {}
        self.params_b: dict[str, Param] = {}
        self.names: dict[str, str] = {}
        self.version_a = ""
        self.pending: dict[str, int] = {}
        self.extra: set[str] = set()
        self.busy = False
        self.buttons: list[ttk.Button] = []
        self.port_a = tk.StringVar()
        self.port_b = tk.StringVar()
        self.status = tk.StringVar(value="Ready")
        self.settings = load_settings()
        self.show_tips = tk.BooleanVar(value=self.settings.get("show_tips", True))
        self.tips = Tips(root, self.show_tips)
        self._build()
        self.refresh_ports()
        root.after(100, self._drain)

    # ------------------------------------------------------------ layout
    def _build(self):
        top = ttk.Frame(self.root, padding=(8, 8, 8, 2))
        top.pack(fill="x")
        ttk.Label(top, text="Radio A").pack(side="left")
        self.cb_a = ttk.Combobox(top, textvariable=self.port_a, width=30, state="readonly")
        self.cb_a.pack(side="left", padx=(4, 14))
        self.tips.attach(self.cb_a, BUTTON_HELP["Radio A"])
        ttk.Label(top, text="Radio B").pack(side="left")
        self.cb_b = ttk.Combobox(top, textvariable=self.port_b, width=30, state="readonly")
        self.cb_b.pack(side="left", padx=(4, 8))
        self.tips.attach(self.cb_b, BUTTON_HELP["Radio B"])
        self._btn(top, "Refresh", self.refresh_ports).pack(side="left")

        bar = ttk.Frame(self.root, padding=(8, 4))
        bar.pack(fill="x")
        for text, fn in [("Read radios", self.read), ("Save to radio A", self.write_a),
                         ("Pair A → B", self.pair), ("Copy to remote", self.copy_remote),
                         ("Check link", self.check)]:
            self._btn(bar, text, fn).pack(side="left", padx=(0, 4))
        for text, fn in [("Save profile…", self.save_profile), ("Load profile…", self.load_profile)]:
            self._btn(bar, text, fn).pack(side="right", padx=(4, 0))

        ttk.Label(self.root, text=HINT, foreground="#555", padding=(8, 0, 8, 4),
                  wraplength=900).pack(fill="x")

        mid = ttk.Frame(self.root, padding=(8, 0))
        mid.pack(fill="both", expand=True)
        cols = ("reg", "name", "a", "b", "copy")
        heads = ("Reg", "Setting", "Radio A  (double-click to change)", "Radio B / remote", "Copy to B")
        widths = (50, 150, 210, 90, 100)
        self.tree = ttk.Treeview(mid, columns=cols, show="headings", height=16)
        for c, t, w in zip(cols, heads, widths):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w" if c == "name" else "center")
        self.tree.tag_configure("edited", background="#fff3c4")
        self.tree.tag_configure("differs", foreground="#b00000")
        self.tree.pack(side="left", fill="both", expand=True)
        sb = ttk.Scrollbar(mid, orient="vertical", command=self.tree.yview)
        sb.pack(side="left", fill="y")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Double-1>", self._on_dbl)
        # scrolling or clicking elsewhere ends an in-place edit (focus-out saves it)
        self.tree.bind("<MouseWheel>", lambda _: self.tree.focus_set(), add="+")
        self.tree.bind("<Button-1>", lambda _: self.tree.focus_set(), add="+")
        self.tree.bind("<Motion>", self._tree_tip, add="+")
        self.tree.bind("<Leave>", self.tips.hide, add="+")
        self.tree.bind("<ButtonPress>", self.tips.hide, add="+")

        logf = ttk.Frame(self.root, padding=8)
        logf.pack(fill="both", expand=True)
        bottom = ttk.Frame(logf)
        bottom.pack(side="bottom", fill="x", pady=(4, 0))
        tips_cb = ttk.Checkbutton(bottom, text="Show tips", variable=self.show_tips, command=self._tips_toggled)
        tips_cb.pack(side="right")
        self.tips.attach(tips_cb, BUTTON_HELP["Show tips"])
        ttk.Label(logf, textvariable=self.status, font=(UI_FONT, 10, "bold")).pack(anchor="w")
        self.logw = ScrolledText(logf, height=10, font=(MONO_FONT, 9), state="disabled")
        self.logw.pack(fill="both", expand=True, pady=(4, 0))
        self.logw.tag_configure("err", foreground="#c00000")
        self.logw.tag_configure("ok", foreground="#007000")

    def _btn(self, parent, text, fn):
        b = ttk.Button(parent, text=text, command=fn)
        self.buttons.append(b)
        self.tips.attach(b, BUTTON_HELP.get(text, ""))
        return b

    # ------------------------------------------------------------ tips
    def _tips_toggled(self):
        if not self.show_tips.get():
            self.tips.hide()
        self.settings["show_tips"] = self.show_tips.get()
        store_settings(self.settings)

    def _tree_tip(self, ev):
        region = self.tree.identify_region(ev.x, ev.y)
        if region == "heading":
            col = self.tree.column(self.tree.identify_column(ev.x), "id")
            return self.tips.schedule(("head", col), COLUMN_HELP.get(col, ""), ev.x_root, ev.y_root)
        k = self.tree.identify_row(ev.y)
        if region != "cell" or not k:
            return self.tips.hide()
        name = self.tree.set(k, "name")
        text = PARAM_HELP.get(name, "")
        if k in MUST_MATCH:
            text = f"{text}\n\n{MUST_MATCH_NOTE}" if text else MUST_MATCH_NOTE
        self.tips.schedule(("row", k), f"{k} {name}\n{text}" if text else "", ev.x_root, ev.y_root)

    # ------------------------------------------------------------ log / threading
    def log(self, msg: str):                  # safe from worker threads
        self.q.put(("log", msg))

    def _append(self, msg: str):
        tag = "err" if msg.startswith(("ERROR", "WARNING")) else "ok" if "LINK OK" in msg or "connected" in msg else None
        self.logw.configure(state="normal")
        for line in msg.splitlines() or [""]:
            self.logw.insert("end", f"{time.strftime('%H:%M:%S')}  {line}\n", tag)
        self.logw.see("end")
        self.logw.configure(state="disabled")

    def run_bg(self, label, fn, on_done=None):
        if self.busy:
            return
        self.busy = True
        for b in self.buttons:
            b.state(["disabled"])
        self.status.set(f"{label} …")
        self._append(f"--- {label} ---")

        def work():
            try:
                self.q.put(("done", on_done, fn(), label))
            except SiKError as e:
                self.q.put(("error", e, label))
            except Exception as e:
                self.q.put(("log", traceback.format_exc()))
                self.q.put(("error", SiKError(f"Unexpected error: {e}"), label))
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
                elif kind == "done":
                    if item[1]:
                        item[1](item[2])
                    self.status.set(f"{item[3]}: done")
                elif kind == "error":
                    e = item[1]
                    self._append(f"ERROR: {e}")
                    self.status.set(f"{item[2]}: failed ({e.title})")
                    messagebox.showerror(e.title, str(e))
                elif kind == "idle":
                    self.busy = False
                    for b in self.buttons:
                        b.state(["!disabled"])
        except queue.Empty:
            pass
        self.root.after(100, self._drain)

    # ------------------------------------------------------------ table
    def refresh_table(self):
        self.tree.delete(*self.tree.get_children())
        for k in sort_keys(list(self.params_a) + list(self.params_b) + list(self.pending)):
            pa, pb = self.params_a.get(k), self.params_b.get(k)
            name = (pa or pb).name if (pa or pb) else self.names.get(k, "")
            copy = ("always" if k in MUST_MATCH else "—" if k in READ_ONLY else
                    "yes" if k in self.extra else "no")
            tags = []
            if k in self.pending:
                tags.append("edited")
            if pa and pb and pa.value != pb.value:
                tags.append("differs")
            if k in self.pending:
                aval = f"{pa.value} → {self.pending[k]}" if pa else str(self.pending[k])
            else:
                aval = pa.value if pa else ""
            self.tree.insert("", "end", iid=k, tags=tags, values=(
                k, name, aval, pb.value if pb else "", copy))

    def _on_dbl(self, ev):
        k = self.tree.identify_row(ev.y)
        if not k:
            return
        if self.tree.identify_column(ev.x) == "#5":           # Copy to B: toggle
            if k not in MUST_MATCH and k not in READ_ONLY:
                self.extra ^= {k}
                self.refresh_table()
            return
        if k in READ_ONLY:
            return messagebox.showinfo("Read-only", f"{k} cannot be changed.")
        self._edit_inline(k)

    def _edit_inline(self, k):
        """Put an entry box right over the Radio A cell; Enter saves, Esc cancels."""
        bbox = self.tree.bbox(k, "a")
        if not bbox:
            return
        x, y, w, h = bbox
        cur = self.pending.get(k, self.params_a[k].value if k in self.params_a else "")
        e = ttk.Entry(self.tree, justify="center")
        e.insert(0, str(cur))
        e.select_range(0, "end")
        e.place(x=x, y=y, width=w, height=h)
        e.focus_set()

        state = {"done": False}

        def cancel(_=None):
            state["done"] = True
            e.destroy()

        def commit(_=None):
            if state["done"]:
                return
            state["done"] = True
            s = e.get().strip()
            e.destroy()
            if not s or (k in self.params_a and s == str(self.params_a[k].value)):
                self.pending.pop(k, None)
            else:
                try:
                    self.pending[k] = int(s)
                except ValueError:
                    messagebox.showerror("Invalid value", f"'{s}' is not a whole number.")
            self.refresh_table()

        e.bind("<Return>", commit)
        e.bind("<KP_Enter>", commit)
        e.bind("<FocusOut>", commit)
        e.bind("<Escape>", cancel)

    # ------------------------------------------------------------ ports
    @staticmethod
    def _dev(s: str) -> str:
        return s.split(" ", 1)[0].strip()

    def _port(self, var, which):
        p = self._dev(var.get())
        if not p:
            raise SiKError(f"Pick a COM port for radio {which}.")
        return p

    def refresh_ports(self):
        ports = [f"{d}  {desc}" for d, desc in list_serial_ports()]
        self.cb_a["values"] = ports
        self.cb_b["values"] = [""] + ports
        devs = [self._dev(p) for p in ports]
        if self._dev(self.port_a.get()) not in devs:
            self.port_a.set(ports[0] if ports else "")
        if self._dev(self.port_b.get()) not in devs or self.port_b.get() == self.port_a.get():
            self.port_b.set(ports[1] if len(ports) > 1 else "")
        self.status.set(f"{len(ports)} radio port(s) found" if ports else
                        "No COM ports found. Plug in a radio and click Refresh.")

    # ------------------------------------------------------------ actions
    def read(self):
        try:
            pa = self._port(self.port_a, "A")
        except SiKError as e:
            return messagebox.showerror(e.title, str(e))
        pb = self._dev(self.port_b.get())
        pb = pb if pb and pb != pa else ""

        def job():
            a = read_radio(pa, "A", self.log)
            b = read_radio(pb, "B", self.log) if pb else None
            return a, b

        def done(res):
            (self.version_a, self.params_a, _), b = res
            self.params_b = b[1] if b else {}
            if b and b[0].strip() != self.version_a.strip():
                self._append(f"WARNING: the radios run different firmware  A: {self.version_a}   B: {b[0]}")
            self.refresh_table()
        self.run_bg("Read radios", job, done)

    def write_a(self):
        try:
            pa = self._port(self.port_a, "A")
        except SiKError as e:
            return messagebox.showerror(e.title, str(e))
        if not self.pending:
            return messagebox.showinfo("Nothing to save", "Double-click a setting to change it first.")
        changes = dict(self.pending)
        summary = "\n".join(f"  {k} {self.tree.set(k, 'name')} = {v}" for k, v in
                            sorted(changes.items(), key=lambda kv: int(kv[0][1:])))
        if not messagebox.askyesno("Save to radio A", f"Write these to {pa} and reboot it?\n\n{summary}"):
            return

        def done(res):
            self.version_a, self.params_a = res
            self.pending.clear()
            self.refresh_table()
        self.run_bg("Save to radio A", lambda: write_radio(pa, changes, self.log), done)

    def pair(self):
        try:
            pa, pb = self._port(self.port_a, "A"), self._port(self.port_b, "B")
        except SiKError as e:
            return messagebox.showerror(e.title, str(e))
        if self.pending:
            return messagebox.showwarning("Unsaved changes", "Click 'Save to radio A' first. "
                                          "Pairing copies what is stored on radio A.")
        extra = sort_keys(self.extra)
        if not messagebox.askyesno("Pair A → B", f"Copy A's settings ({', '.join(MUST_MATCH + extra)}) "
                                   f"to B on {pb}, reboot B, and check the link?"):
            return

        self.run_bg("Pair A → B", lambda: pair(pa, pb, extra, self.log), self._show_remote)

    def _show_remote(self, res):
        local, remote = res
        self.params_a, self.params_b = local, remote
        self.refresh_table()

    def copy_remote(self):
        try:
            pa = self._port(self.port_a, "A")
        except SiKError as e:
            return messagebox.showerror(e.title, str(e))
        extra = sort_keys(self.extra)
        changes = dict(self.pending)
        lines = [f"Through radio A on {pa}, over the air:", "",
                 f"• The remote radio gets A's {', '.join(MUST_MATCH + extra)}"]
        if changes:
            lines.append("• Your changes go to both radios: " +
                         ", ".join(f"{self.tree.set(k, 'name') or k}={v}" for k, v in sorted(
                             changes.items(), key=lambda kv: int(kv[0][1:]))))
        lines += ["• Both radios save and reboot, then the link is checked", "",
                  "The two radios must be linked now (same NETID etc.). Continue?"]
        if not messagebox.askyesno("Copy to remote", "\n".join(lines)):
            return

        def done(res):
            self.pending.clear()
            self._show_remote(res)
        self.run_bg("Copy to remote", lambda: copy_to_remote(pa, changes, extra, self.log), done)

    def check(self):
        try:
            pa = self._port(self.port_a, "A")
        except SiKError as e:
            return messagebox.showerror(e.title, str(e))
        self.run_bg("Check link", lambda: check_link(pa, MUST_MATCH + sort_keys(self.extra), self.log),
                    self._show_remote)

    def load_profile(self):
        path = filedialog.askopenfilename(filetypes=[("Radio profile", "*.json"), ("All files", "*.*")])
        if not path:
            return
        try:
            prof = load_profile(path)
            params = {resolve_key(k, self.params_a): v for k, v in prof["params"].items()}
        except SiKError as e:
            return messagebox.showerror(e.title, str(e))
        self.names.update(prof["names"])
        self.pending = {k: v for k, v in params.items()
                        if k not in READ_ONLY and (k not in self.params_a or self.params_a[k].value != v)}
        self.extra = set(prof["copy_extra"]) - set(MUST_MATCH)
        self.refresh_table()
        self._append(f"Loaded {os.path.basename(path)}: {len(self.pending)} change(s) ready. "
                     f"Click 'Save to radio A' to apply.")
        if prof["firmware"] and self.version_a and prof["firmware"].strip() != self.version_a.strip():
            messagebox.showwarning("Different firmware", f"Profile is from '{prof['firmware']}', "
                                   f"radio A runs '{self.version_a}'. Check the values before saving.")

    def save_profile(self):
        if not self.params_a:
            return messagebox.showinfo("Nothing to save", "Click Read radios first.")
        path = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("Radio profile", "*.json")])
        if path:
            save_profile(path, self.params_a, self.version_a, self.extra, self.pending)
            self._append(f"Profile saved: {path}")


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
