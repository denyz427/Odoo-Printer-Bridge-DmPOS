"""
DmPOS app window (Tkinter). The receipt layout is set in Odoo (module dm_receipt); DmPOS only prints.
Odoo picks the printer by the address path (do_POST in odoo_epos_bridge.py), so one PC may enable small and large
receipts at the same time.
"""
from __future__ import annotations

import json
import queue
import threading
import time
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk
from typing import Any, Callable

import bridge_runner as br
import dotmatrix
import connection
import laser
import odoo_epos_bridge as bridge
import paths
import winutil

DATA = paths.data_dir()
PREFS_JSON = DATA / "aplikasi.json"
NAME_KIND = dict(connection.KINDS)
CODE_KIND = {name_: code for code, name_ in connection.KINDS}
NAME_KIND_DM = connection.NAME_KIND_DOTMATRIX          # large printer: "through driver" draws text
CODE_KIND_DM = {NAME_KIND_DM[k]: k for k in connection.KIND_DOTMATRIX}
SEPARATOR_USB = "  |  "                                 # display "description  |  USB device path"


def lane_usb(text_: str) -> str:
    """Direct USB entry -> device path (the part after SEPARATOR_USB, if any)."""
    return text_.split(SEPARATOR_USB)[-1].strip()


def listing_profile() -> list[str]:
    """Receipt printer models from the python-escpos library (printer capability profiles)."""
    try:
        from escpos.capabilities import CAPABILITIES
        return sorted(CAPABILITIES.get("profiles", {}), key=str.casefold)
    except Exception:
        return ["TM-U220B", "default"]

def _load_prefs() -> dict[str, Any]:
    prefs = {"auto_start_bridge": True}
    try:
        prefs.update(json.loads(PREFS_JSON.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError):
        pass
    return prefs


def _number(text: str, kind: type, label: str) -> int | float:
    try:
        return kind(str(text).strip().replace(",", "."))
    except ValueError:
        raise ValueError(f"{label}: enter a number") from None


class ScrollFrame(ttk.Frame):
    """
    A scrollable frame. The scroll region is at least as tall as the canvas: otherwise Tk lets wheel-up push short
    content down, leaving blank space above it.
    """

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        bar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._adjust_region)
        self.canvas.bind("<Configure>", self._adjust_width)
        self.canvas.configure(yscrollcommand=bar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.canvas.bind("<Enter>", lambda e: self.canvas.bind_all("<MouseWheel>", self._wheel))
        self.canvas.bind("<Leave>", lambda e: self.canvas.unbind_all("<MouseWheel>"))

    def _adjust_width(self, event: tk.Event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)
        self._adjust_region()

    def _adjust_region(self, _event: tk.Event | None = None) -> None:
        height = max(self.inner.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(scrollregion=(0, 0, self.canvas.winfo_width(), height))

    def _wheel(self, event: tk.Event) -> None:
        self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")


class App(tk.Tk):
    def __init__(self, log_queue: "queue.Queue[str]", autostart: bool = False) -> None:
        super().__init__()
        self.log_queue = log_queue
        self.ui_calls: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self.runner = br.BridgeRunner()
        self.prefs = _load_prefs()

        self.title(paths.APP_TITLE)
        icon = paths.resource_dir() / "assets" / "dmpos.png"
        if icon.exists():
            self._icon = tk.PhotoImage(file=str(icon))      # keep a reference so it is not lost
            self.iconphoto(True, self._icon)
        self.geometry("1000x720")
        self.minsize(860, 600)
        style = ttk.Style(self)
        if "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Status.TLabel", font=("Segoe UI", 14, "bold"))
        style.configure("Hint.TLabel", foreground="#666666")
        style.configure("Warn.TLabel", foreground="#8a5200")
        style.configure("Stop.TButton", foreground="#b42318")
        # The wheel over a Combobox or Spinbox scrolls the tab instead of changing the value: Tk's default would change
        # settings by accident while scrolling.
        for widget_class in ("TCombobox", "TSpinbox"):
            for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.unbind_class(widget_class, sequence)

        # Settings tabs: name -> (tab, raw input, collect), and their content as last loaded or saved.
        self._settings: dict[str, tuple[ttk.Frame, Callable[[], Any], Callable[[], dict[str, Any]]]] = {}
        self._stored: dict[str, Any] = {}
        self._dialog_save_unclosed = False
        book = ttk.Notebook(self)
        book.pack(fill="both", expand=True, padx=8, pady=8)
        self.book = book
        self._build_status(book)
        self._build_odoo(book)
        self._build_printer(book)
        self._build_dotmatrix(book)
        self._build_laser(book)

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._next_supervise = 0.0
        self._last_error_popup = 0.0
        self._last_checks: list | None = None
        self.after(150, self._poll)
        self.after(300, self._refresh_checks)
        bridge.setup_logging(self.runner.config())      # log file active from the start
        if autostart or self.prefs.get("auto_start_bridge", True):
            self.after(400, self.runner.start)
        if autostart:
            self.after(700, self.iconify)

    def call_in_ui(self, fn: Callable[[], None]) -> None:
        """Other threads must not touch Tkinter directly; hand it over through a queue."""
        self.ui_calls.put(fn)

    def _poll(self) -> None:
        chunks = []
        try:
            while True:
                chunks.append(self.log_queue.get_nowait())
        except queue.Empty:
            pass
        if chunks:
            self.log.configure(state="normal")
            self.log.insert("end", "".join(chunks))
            lines = int(self.log.index("end-1c").split(".")[0])
            if lines > 3000:
                self.log.delete("1.0", f"{lines - 3000}.0")
            self.log.see("end")
            self.log.configure(state="disabled")
        try:
            while True:
                self.ui_calls.get_nowait()()
        except queue.Empty:
            pass
        self._refresh_status()
        now = time.monotonic()
        if now >= self._next_supervise:
            self._next_supervise = now + 5
            self.runner.supervise()
        self.after(150, self._poll)

    def report_callback_exception(self, exc, val, tb) -> None:
        """Error in a button: logged to the log and crash.log; the app and the bridge keep running."""
        text = "".join(traceback.format_exception(exc, val, tb))
        print("ERROR in the app window (the bridge keeps running):\n" + text)
        crash = paths.write_crash_log(text)
        now = time.monotonic()
        if now - self._last_error_popup > 60:            # do not flood the cashier with messages
            self._last_error_popup = now
            messagebox.showerror(paths.APP_NAME, f"An error occurred: {val}\n\n"
                                 f"Printing keeps running. Details: {crash}")

    def _row(self, parent: tk.Misc, r: int, label: str, widget: tk.Widget, hint: str = "") -> ttk.Label | None:
        ttk.Label(parent, text=label).grid(row=r, column=0, sticky="w", padx=(8, 12), pady=3)
        widget.grid(row=r, column=1, sticky="w", pady=3)
        if hint:
            label = ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=430, justify="left")
            label.grid(row=r, column=2, sticky="w", padx=(10, 8))
            return label
        return None

    def _row_hint_below(self, parent: tk.Misc, r: int, label: str, widget: tk.Widget, hint: str = "") -> None:
        """Like _row, but with the hint BELOW the input (for boxes with wide inputs)."""
        ttk.Label(parent, text=label).grid(row=2 * r, column=0, sticky="w", padx=(8, 12), pady=(4, 0))
        widget.grid(row=2 * r, column=1, sticky="w", pady=(4, 0))
        if hint:
            ttk.Label(parent, text=hint, style="Hint.TLabel", wraplength=640, justify="left").grid(
                row=2 * r + 1, column=1, sticky="w", pady=(0, 2))

    def _tool(self, name: str, busy: str, ok_msg: str = "") -> None:
        print(f"\n--- {busy} ---")

        def done(ok: bool, msg: str) -> None:
            def show() -> None:
                if ok and ok_msg:
                    messagebox.showinfo(paths.APP_NAME, ok_msg)
                elif not ok:
                    messagebox.showerror(paths.APP_NAME, msg or "Failed. See the log in tab Status.")
            self.call_in_ui(show)
        br.run_tool(name, done)

    # Tab Status
    def _build_status(self, book: ttk.Notebook) -> None:
        tab = ttk.Frame(book, padding=12)
        book.add(tab, text="  Status  ")

        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.status_label = ttk.Label(top, text="", style="Status.TLabel")
        self.status_label.pack(side="left")
        self.btn_start = ttk.Button(top, text="Start", command=self.runner.start)
        self.btn_stop = ttk.Button(top, text="Stop", command=lambda: self.runner.stop())
        self.btn_stop.pack(side="right", padx=4)
        self.btn_start.pack(side="right", padx=4)
        self.btn_cancel = ttk.Button(top, text="■  Stop Printing", style="Stop.TButton",
                                     command=self._cancel_printing)
        self.btn_cancel.pack(side="right", padx=(4, 18))

        addr = ttk.Frame(tab)
        addr.pack(fill="x", pady=(10, 4))
        ttk.Label(addr, text="Enter in the ePos Printer field in Odoo:").pack(side="left")
        self.addr_var = tk.StringVar()
        ttk.Entry(addr, textvariable=self.addr_var, width=28, state="readonly").pack(side="left", padx=8)
        ttk.Button(addr, text="Copy", command=self._copy_address).pack(side="left")

        opts = ttk.Frame(tab)
        opts.pack(fill="x", pady=4)
        self.var_autostart = tk.BooleanVar(value=winutil.autostart_enabled())
        ttk.Checkbutton(opts, text=f"Run {paths.APP_NAME} automatically when Windows starts",
                        variable=self.var_autostart, command=self._toggle_autostart).pack(anchor="w")
        self.var_autobridge = tk.BooleanVar(value=bool(self.prefs.get("auto_start_bridge", True)))
        ttk.Checkbutton(opts, text="Start the bridge automatically when the app opens",
                        variable=self.var_autobridge, command=self._save_prefs).pack(anchor="w")

        self.checks = ttk.LabelFrame(tab, text="Checks", padding=6)
        self.checks.pack(fill="x", pady=(6, 2))

        old = winutil.old_bridge_shortcut()
        if old:
            warn = ttk.Frame(tab)
            warn.pack(fill="x", pady=(6, 2))
            ttk.Label(warn, style="Warn.TLabel", wraplength=720, text=(
                "The OLD bridge autostart (Python) is still installed. If left, the two bridges "
                "will fight over the port and one of them fails to run.")).pack(side="left")
            ttk.Button(warn, text="Remove old autostart",
                       command=lambda: self._remove_old_shortcut(old, warn)).pack(side="right")

        links = ttk.Frame(tab)
        links.pack(fill="x", pady=(6, 6))
        ttk.Button(links, text="Open data folder", command=lambda: winutil.open_path(DATA)).pack(side="left")
        ttk.Button(links, text="Open log file",
                   command=lambda: winutil.open_in_notepad(DATA / "bridge.log")).pack(side="left", padx=6)
        ttk.Label(links, text=f"Data stored in {DATA}", style="Hint.TLabel").pack(side="left", padx=10)

        box = ttk.LabelFrame(tab, text="Log", padding=4)
        box.pack(fill="both", expand=True)
        self.log = scrolledtext.ScrolledText(box, height=18, state="disabled", wrap="word",
                                             font=("Consolas", 9))
        self.log.pack(fill="both", expand=True)

    def _refresh_status(self, force: bool = False) -> None:
        running = self.runner.running
        if not force and running == getattr(self, "_last_running", None):
            return
        self._last_running = running
        self.status_label.configure(
            text="●  Bridge running" if running else "●  Bridge stopped",
            foreground="#1a7f37" if running else "#b42318")
        self.btn_start.state(["disabled"] if running else ["!disabled"])
        self.btn_stop.state(["!disabled"] if running else ["disabled"])
        if running and self.runner.address:
            self.addr_var.set(self.runner.address)
        elif not running:
            try:
                self.addr_var.set(bridge.advertised_address(self.runner.config()))
            except Exception:
                self.addr_var.set("127.0.0.1")

    def _refresh_checks(self) -> None:
        """Refresh the Checks panel every 3 s, in a worker thread so the window does not stutter."""
        def work() -> None:
            try:
                items = br.health(self.runner.config(), self.runner)
            except Exception as exc:
                items = [(False, f"Could not check: {exc}", "")]
            self.call_in_ui(lambda: self._show_checks(items))
        threading.Thread(target=work, name="checks", daemon=True).start()

    def _show_checks(self, items: list) -> None:
        self.after(3000, self._refresh_checks)
        if items == self._last_checks:
            return
        self._last_checks = items
        try:
            self._refresh_cert_label()
        except Exception:
            pass
        for child in self.checks.winfo_children():
            child.destroy()
        tabs = {"printer": "tab_small", "odoo": "tab_odoo", "dotmatrix": "tab_big", "laser": "tab_laser"}
        for r, (ok, text, target) in enumerate(items):          # ok None = neutral: not in use yet
            ttk.Label(self.checks, text="✔" if ok else "–" if ok is None else "!", width=2,
                      foreground="#1a7f37" if ok else "#667085" if ok is None else "#b42318",
                      font=("Segoe UI", 10, "bold")).grid(row=r, column=0, sticky="w")
            ttk.Label(self.checks, text=text).grid(row=r, column=1, sticky="w")
            if not ok and target == "cert":
                ttk.Button(self.checks, text="Install now", command=self._install_ca_only).grid(
                    row=r, column=2, sticky="w", padx=8)
            elif not ok and target == "replace_ca":
                ttk.Button(self.checks, text="Replace CA", command=self._replace_ca).grid(
                    row=r, column=2, sticky="w", padx=8)
            elif not ok and target == "folder":
                ttk.Button(self.checks, text="Open folder", command=lambda: winutil.open_path(DATA)).grid(
                    row=r, column=2, sticky="w", padx=8)
            elif not ok and target == "log":
                ttk.Button(self.checks, text="Open log",
                           command=lambda: winutil.open_in_notepad(DATA / "bridge.log")).grid(
                    row=r, column=2, sticky="w", padx=8)
            elif not ok and target in tabs:
                ttk.Button(self.checks, text="Open", command=lambda t=tabs[target]: self.book.select(getattr(self, t))).grid(
                    row=r, column=2, sticky="w", padx=8)

    def _replace_ca(self) -> None:
        if not messagebox.askyesno(paths.APP_NAME, (
                "The old CA will be replaced by a new CA that is only valid for local addresses.\n\n"
                "The steps:\n"
                "1. Windows asks to confirm installing the new CA — press Yes.\n"
                "2. Windows asks for confirmation/UAC to REMOVE the old CA — press Yes.\n"
                "3. Close all Chrome/Edge windows, then open them again.\n\nContinue?")):
            return
        try:
            old = br.replace_ca(self.runner)
        except Exception as exc:
            messagebox.showerror(paths.APP_NAME, f"The new CA could not be created:\n{exc}")
            return
        installer = winutil.install_ca_all_users if self.var_all_users.get() else winutil.install_ca_current_user
        ok, detail = installer(br.ca_path())
        if ok:
            br.mark_ca_installed()
        notes = winutil.remove_ca(old) if old else []
        if self.runner.running:
            self.runner.restart()
        self._refresh_cert_label()
        text = ("New CA installed." if ok else f"New CA created but installing it FAILED:\n{detail}")
        if notes:
            text += "\n\nRemoving the old CA:\n• " + "\n• ".join(notes)
        text += "\n\nClose ALL Chrome/Edge windows, then open them again."
        (messagebox.showinfo if ok else messagebox.showwarning)(paths.APP_NAME, text)

    def _install_ca_only(self) -> None:
        ok, detail = winutil.install_ca_current_user(br.ca_path())
        if ok:
            br.mark_ca_installed()
            messagebox.showinfo(paths.APP_NAME, "Certificate installed.\n\n"
                                "Close ALL Chrome/Edge windows, then open them again.")
        else:
            messagebox.showerror(paths.APP_NAME, f"Could not install the certificate:\n{detail}")

    def _cancel_printing(self) -> None:
        """Emergency button: clears every place print data can pile up, other programs' queues too; never waits."""
        self.btn_cancel.state(["disabled"])
        print("\n--- EMERGENCY STOP ---")

        def work() -> None:
            try:
                was_printing, notes = br.emergency_stop(self.runner.config())
            except Exception as exc:
                was_printing, notes = False, [f"failed: {exc}"]

            def display() -> None:
                self.btn_cancel.state(["!disabled"])
                message = ("Stop command sent." if was_printing else
                         "No receipt from this app was printing, "
                         "but the queues were cleared anyway.")
                message += "\n\n" + "\n".join(f"• {c}" for c in notes)
                message += ("\n\nStill printing? Press Yes to restart the Windows print "
                          "service (Print Spooler). All print jobs will be thrown away.")
                if messagebox.askyesno(paths.APP_NAME, message, icon="warning"):
                    ok, detail = winutil.restart_spooler_elevated()
                    (messagebox.showinfo if ok else messagebox.showerror)(paths.APP_NAME, detail)
            self.call_in_ui(display)
        threading.Thread(target=work, name="emergency-stop", daemon=True).start()

    def _copy_address(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.addr_var.get())

    def _toggle_autostart(self) -> None:
        try:
            winutil.set_autostart(self.var_autostart.get())
        except OSError as exc:
            self.var_autostart.set(False)
            messagebox.showerror(paths.APP_NAME, f"Autostart could not be changed:\n{exc}")

    def _save_prefs(self) -> None:
        self.prefs["auto_start_bridge"] = self.var_autobridge.get()
        PREFS_JSON.write_text(json.dumps(self.prefs, indent=2), encoding="utf-8")

    def _remove_old_shortcut(self, path: Path, frame: ttk.Frame) -> None:
        try:
            path.unlink()
            frame.destroy()
            messagebox.showinfo(paths.APP_NAME, "Old autostart removed. If the old bridge is still "
                                "running in a black window, close that window.")
        except OSError as exc:
            messagebox.showerror(paths.APP_NAME, f"Could not delete:\n{exc}")

    def _on_close(self) -> None:
        """The × button: asks to stop a running bridge or minimise, then about unsaved settings."""
        if self._dialog_save_unclosed:                # × pressed again while the Save / Don't Save dialog is open
            return
        if self.runner.running:
            answer = messagebox.askyesnocancel(
                paths.APP_NAME,
                f"Closing {paths.APP_NAME} will STOP all printing through it on this PC: POS receipts, the cash "
                "drawer, dot-matrix documents and direct PDF printing.\n\n"
                "Yes = close and stop\nNo = just minimise (keeps printing)")
            if answer is None:
                return
            if not answer:
                self.iconify()                         # not closed: unsaved inputs stay
                return
        if self._settings_pending_saved("closing") is None:
            return
        if self.runner.running:
            self.runner.stop()
        self.destroy()

    # Unsaved settings: asked when the app closes and on Reload
    @staticmethod
    def _value_of(raw_input: Callable[[], Any], collect: Callable[[], dict[str, Any]]) -> Any:
        """
        Tab content to compare: what Save would write (so "9600 " versus "9600" is no change), or the raw input when
        it is not valid yet.
        """
        try:
            return collect()
        except ValueError:
            return ("not valid", raw_input())

    def _listing_settings(self, name_: str, tab: ttk.Frame, raw_input: Callable[[], Any],
                        collect: Callable[[], dict[str, Any]]) -> None:
        """Called at the end of each _build_*: registers the tab; its current content counts as saved."""
        self._settings[name_] = (tab, raw_input, collect)
        self._stored[name_] = self._value_of(raw_input, collect)

    def _save(self, name_: str, updates: dict[str, Any]) -> None:
        """Write one tab's settings to config.json; its content then counts as saved."""
        self.runner.save_config(updates)
        self._stored[name_] = updates

    def _settings_pending_saved(self, before: str) -> bool | None:
        """
        Ask Save / Don't Save / Cancel when a tab has unsaved changes. True = saved (a running bridge needs a restart);
        False = no changes or Don't Save; None = stop: Cancel, or an invalid input (nothing saved, its tab shown).
        """
        changed = [name_ for name_, (_tab, raw_input, collect) in self._settings.items()
                   if self._value_of(raw_input, collect) != self._stored[name_]]
        if not changed:
            return False
        choice = self._ask_save(changed, before)
        if choice != "save":
            return False if choice == "dont" else None
        updates: dict[str, Any] = {}
        for name_ in changed:                           # check all tabs first, then write at once
            tab, _raw, collect = self._settings[name_]
            try:
                updates.update(collect())
            except ValueError as exc:
                self.book.select(tab)
                messagebox.showerror(paths.APP_NAME, f"Tab {name_}: {exc}\n\nNothing has been saved yet. Fix "
                                     "the input and try again, or choose Don't Save.")
                return None
        self.runner.save_config(updates)
        return True

    def _ask_save(self, tab: list[str], before: str) -> str | None:
        """Returns "save", "dont" (Don't Save), or None (Cancel, Esc, ×). Enter presses the focused button."""
        if self.state() in ("iconic", "withdrawn"):   # closed from the taskbar while minimised: show it first
            self.deiconify()
        win = tk.Toplevel(self)
        win.withdraw()                                 # shown once centred on the main window
        win.title(paths.APP_NAME)
        win.transient(self)
        win.resizable(False, False)
        result: list[str | None] = [None]

        def choose(value_: str | None) -> None:
            result[0] = value_
            win.destroy()

        body = ttk.Frame(win, padding=(20, 16, 20, 14))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=f"Save settings changes before {before}?",
                  font=("Segoe UI", 11, "bold")).pack(anchor="w")
        ttk.Label(body, text=f"Not saved yet: tab {', '.join(tab)}.", wraplength=440,
                  justify="left").pack(anchor="w", pady=(6, 16))
        line_frame = ttk.Frame(body)
        line_frame.pack(anchor="e")
        buttons = [ttk.Button(line_frame, text=text_, command=lambda n=value_: choose(n))
                  for text_, value_ in (("Save", "save"), ("Don't Save", "dont"), ("Cancel", None))]
        for t in buttons:
            t.pack(side="left", padx=(6, 0))
        win.protocol("WM_DELETE_WINDOW", lambda: choose(None))
        win.bind("<Escape>", lambda _e: choose(None))
        win.bind("<Return>", lambda e: e.widget.invoke() if isinstance(e.widget, ttk.Button) else None)
        win.update_idletasks()
        x = self.winfo_rootx() + (self.winfo_width() - win.winfo_reqwidth()) // 2
        y = self.winfo_rooty() + (self.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        win.deiconify()
        win.wait_visibility()
        win.grab_set()
        buttons[0].focus_set()
        self._dialog_save_unclosed = True
        try:
            self.wait_window(win)
        finally:
            self._dialog_save_unclosed = False
        return result[0]

    # Tab Small Receipts (roll paper receipt printer)
    def _build_printer(self, book: ttk.Notebook) -> None:
        tab = ScrollFrame(book)
        book.add(tab, text="  Small Receipts  ")
        self.tab_small = tab
        root = tab.inner
        cfg = self.runner.config()
        self.pv: dict[str, tk.Variable] = {}
        ttk.Label(root, text="Small POS receipts, roll paper (e.g. Epson TM-U220).",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))

        def var(key: str, kind: type = str) -> tk.Variable:
            v = tk.BooleanVar(value=bool(cfg[key])) if kind is bool else tk.StringVar(value=str(cfg[key]))
            self.pv[key] = v
            return v

        role = ttk.Frame(root)
        role.pack(fill="x", padx=10, pady=(10, 0))
        ttk.Checkbutton(role, text="Enable small receipt printing on this PC", variable=var("receipt_active", bool)).grid(
            row=0, column=0, sticky="nw")
        ttk.Label(role, style="Hint.TLabel", wraplength=560, justify="left", text=(
            "Tick if this PC prints small receipts, or opens the cash drawer through the small receipt printer. Large "
            "POS receipts and dot-matrix documents (invoices, delivery slips, quotations, purchase documents) only need "
            "the tick in tab Large Printer, laser PDFs the tick in tab Laser & Inkjet Printer. If both receipt printers "
            "are ticked, every printout from Odoo goes to its own printer automatically.")).grid(row=0, column=1, sticky="w", padx=10)
        ttk.Checkbutton(role, text="Open the cash drawer through this printer", variable=var("receipt_drawer", bool)).grid(
            row=1, column=0, sticky="nw", pady=(6, 0))
        ttk.Label(role, style="Hint.TLabel", wraplength=560, justify="left", text=(
            "Ticked by default. A cash drawer plugged into the small receipt printer opens when Odoo asks for it "
            "(cash payment, cash in / out). Needs the tick above.")).grid(
            row=1, column=1, sticky="w", padx=10, pady=(6, 0))

        box = ttk.LabelFrame(root, text="Receipt printer connection", padding=8)
        box.pack(fill="x", padx=10, pady=(10, 6))
        search_row = ttk.Frame(box)
        search_row.grid(row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 8))
        ttk.Button(search_row, text="Search printers automatically…", command=lambda: self._search_printer("receipt")).pack(side="left")
        ttk.Button(search_row, text="Check printer status", command=self._status_printer).pack(side="left", padx=6)
        ttk.Label(search_row, style="Hint.TLabel", wraplength=520, justify="left", text=(
            "Searches COM ports (including Bluetooth and Epson virtual ports), Windows printers and "
            "shared printers on servers, network printers (port 9100), LPT and CUPS.")).pack(side="left", padx=8)

        self.pv["backend"] = tk.StringVar(value=NAME_KIND.get(str(cfg["backend"]), str(cfg["backend"])))
        cb = ttk.Combobox(box, textvariable=self.pv["backend"], state="readonly", width=38,
                          values=[name_ for _k, name_ in connection.KINDS])
        self._row_hint_below(box, 1, "Connection type", cb, "Printer through driver: for printers that do not understand "
                  "ESC/POS (office printers, labels, PDF); image mode only, no cash drawer")

        port_row = ttk.Frame(box)
        self.cb_ports = ttk.Combobox(port_row, textvariable=var("serial_device"), width=14)
        self.cb_ports.pack(side="left")
        ttk.Button(port_row, text="Refresh", command=self._refresh_ports).pack(side="left", padx=6)
        self._row_hint_below(box, 2, "COM port", port_row, "Epson printer through the Virtual Port: usually COM3. "
                  "Bluetooth printer: the COM port \"Standard Serial over Bluetooth link\" (outgoing)")
        serial_row = ttk.Frame(box)
        for text_, key, value_, width_ in (("Baud", "serial_baudrate", ["9600", "19200", "38400", "57600", "115200", "4800"], 8),
                                         ("Data bits", "serial_bytesize", ["8", "7"], 3),
                                         ("Parity", "serial_parity", list(connection.PARITIES), 3),
                                         ("Stop bits", "serial_stopbits", ["1", "2"], 3)):
            ttk.Label(serial_row, text=text_).pack(side="left", padx=(0, 4))
            ttk.Combobox(serial_row, textvariable=var(key), values=value_, width=width_).pack(side="left", padx=(0, 10))
        self._row_hint_below(box, 3, "COM port settings", serial_row, "Epson virtual port: the defaults are fine. "
                  "Real serial printer: match the printer's settings (usually 8-N-1)")
        self.pv["serial_flow"] = tk.StringVar(value=dict(connection.FLOW_CONTROLS).get(str(cfg["serial_flow"]), connection.FLOW_CONTROLS[0][1]))
        self._row_hint_below(box, 4, "Flow control", ttk.Combobox(box, textvariable=self.pv["serial_flow"], state="readonly",
                                                           width=22, values=[n for _k, n in connection.FLOW_CONTROLS]),
                    "Missing/random characters on long receipts with a real serial printer: try RTS/CTS or XON/XOFF")
        self.cb_printers = ttk.Combobox(box, textvariable=var("printer_name"), width=40)
        self._row_hint_below(box, 5, "Windows / CUPS printer", self.cb_printers,
                  "Name exactly as in Printers & scanners, also \\\\SERVER\\Printer")
        net_row = ttk.Frame(box)
        ttk.Entry(net_row, textvariable=var("printer_host"), width=24).pack(side="left")
        ttk.Label(net_row, text="Port").pack(side="left", padx=(10, 4))
        ttk.Entry(net_row, textvariable=var("printer_port"), width=7).pack(side="left")
        ttk.Label(net_row, text="Timeout (seconds)").pack(side="left", padx=(10, 4))
        ttk.Entry(net_row, textvariable=var("printer_timeout"), width=5).pack(side="left")
        self._row_hint_below(box, 6, "Network printer", net_row, "IP (IPv4/IPv6) or host name; usually port 9100")
        self.cb_file = ttk.Combobox(box, textvariable=var("file_device"), width=24,
                                    values=["LPT1", "LPT2", "LPT3"] if winutil.IS_WINDOWS else ["/dev/usb/lp0"])
        self._row_hint_below(box, 7, "Parallel port / file", self.cb_file, "Printer on a parallel port (LPT1) or /dev/usb/lp0")
        self._row_hint_below(box, 8, "Receipt width (through driver, mm)", ttk.Entry(box, textvariable=var("gdi_width_mm"), width=8),
                  "Only for a printer through its driver. 0 = calibration result, or 72 mm (80 mm paper)")
        self._row_hint_below(box, 9, "IPP address", ttk.Entry(box, textvariable=var("ipp_url"), width=44),
                    "Connection type IPP: e.g. ipp://192.168.1.50/ipp/print (also ipps://, http://, https://)")
        lpr_row = ttk.Frame(box)
        ttk.Entry(lpr_row, textvariable=var("lpr_queue"), width=16).pack(side="left")
        ttk.Label(lpr_row, text="Port").pack(side="left", padx=(10, 4))
        ttk.Entry(lpr_row, textvariable=var("lpr_port"), width=7).pack(side="left")
        self._row_hint_below(box, 10, "LPR queue", lpr_row, "Connection type LPR: the printer address goes in the line Network "
                    "printer; queue name e.g. lp, raw, PASSTHRU (see the printer / print server manual), port 515")
        usb_row = ttk.Frame(box)
        self.cb_usbprint = ttk.Combobox(usb_row, textvariable=var("usbprint"), width=60)
        self.cb_usbprint.pack(side="left")
        ttk.Button(usb_row, text="Refresh", command=self._refresh_ports).pack(side="left", padx=6)
        self._row_hint_below(box, 11, "Direct USB", usb_row, "Connection type Direct USB: a USB printer already installed in "
                    "Windows, data sent without a print queue (Windows only)")

        box = ttk.LabelFrame(root, text="Paper and print result", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        self._row(box, 0, "Printer model / profile", ttk.Combobox(box, textvariable=var("profile"), width=24,
                                                                  values=listing_profile()),
                  "Model from the python-escpos library (dot width and the commands the printer knows). "
                  "TM-U220B for an Epson TM-U220 with a cutter (applies to: both)")
        checks = (("cut_enabled", "Cut paper automatically  (applies to: both)"),
                  ("printout_one_direction", "Print images one-way — sharper, slower; default  "
                                      "(applies to: image, also the receipt logo)"),
                  ("text_one_direction", "Print text one-way — slower; default two-way  (applies to: text)"),
                  ("cut_snug", "Snug cut without a blank tail — test it first, support is not certain  "
                                 "(applies to: both)"),
                  ("trim_white", "Remove white space above & below the receipt (needs calibration)  (applies to: image)"))
        for i, (key, text) in enumerate(checks, start=1):
            ttk.Checkbutton(box, text=text, variable=var(key, bool)).grid(
                row=i, column=0, columnspan=3, sticky="w", padx=8, pady=2)
        self._row(box, 6, "Black threshold", ttk.Spinbox(box, from_=1, to=240, width=6,
                                                      textvariable=var("threshold_black")),
                  "1–240. Raise it if characters are thin/broken, lower it if they clump (initially 160). "
                  "Above 240 almost the whole paper turns black: very slow printing and "
                  "clumped characters (applies to: image)")
        self._row(box, 7, "Top space (mm)", ttk.Entry(box, textvariable=var("room_upper_mm"), width=8),
                  "Applies to: image")
        self._row(box, 8, "Bottom space (mm)", ttk.Entry(box, textvariable=var("room_lower_mm"), width=8),
                  "Applies to: image")

        box = ttk.LabelFrame(root, text="Text mode (the printer's built-in font) — applies to: text", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        self._row(box, 0, "Characters per line", ttk.Spinbox(box, from_=20, to=80, width=6,
                                                         textvariable=var("column_text")),
                  "TM-U220 usually 40 (42 if set by DIP switch). Check it with Test text mode: "
                  "the last number on a ruler line before the line wraps.")
        text_row = ttk.Frame(box)
        self._row(box, 2, "Characters per line (large size)", ttk.Spinbox(box, from_=10, to=80, width=6,
                                                                        textvariable=var("column_text_big")),
                  "For large lines (shop name). The number of block FONT A in Test text mode.")
        self._row(box, 3, "Font", ttk.Combobox(box, textvariable=var("text_font"), state="readonly", width=10,
                                               values=[bridge.FONT_BUILTIN, "A", "B"]),
                  "built-in = the printer's own font (recommended)")
        text_row.grid(row=4, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 0))
        ttk.Button(text_row, text="Test text mode", command=lambda: self._tool(
            "trial_text", "Test text mode", "Ruler and sample text receipt printed.")).pack(side="left")
        ttk.Button(text_row, text="Reset printer", command=lambda: self._tool(
            "reset_printer", "Resetting the printer",
            "Reset command sent. If \"RESET OK - ready\" was printed, "
            "the printer is back to normal.")).pack(side="left", padx=6)
        ttk.Label(text_row, style="Hint.TLabel", wraplength=430, justify="left",
                  text="Reset printer: use it when the printer prints pages of random "
                       "characters after printing was cut off.").pack(side="left", padx=8)

        box = ttk.LabelFrame(root, text="Size calibration (once per printer) — applies to: image and receipt logo",
                             padding=8)
        box.pack(fill="x", padx=10, pady=6)
        ttk.Label(box, wraplength=820, text=(
            "1. Press \"Print calibration box\".  2. Measure the box from outer edge to outer edge.  "
            "3. Enter width & height below, press Save.  4. Press \"Copy width for Odoo\" and "
            "paste it in Odoo: Settings > Point of Sale > Small receipt layout > Print area width.")).grid(
            row=0, column=0, columnspan=3, sticky="w", padx=8, pady=(0, 6))
        self._row(box, 1, "Box width (mm)", ttk.Entry(box, textvariable=var("calibration_width_mm"), width=8),
                  "0 = not calibrated yet")
        self._row(box, 2, "Box height (mm)", ttk.Entry(box, textvariable=var("calibration_height_mm"), width=8))
        row = ttk.Frame(box)
        row.grid(row=3, column=0, columnspan=3, sticky="w", padx=8, pady=(6, 0))
        ttk.Button(row, text="Print calibration box",
                   command=lambda: self._tool("calibrate", "Printing the calibration box",
                                              "Box printed. Measure its width and height.")).pack(side="left")
        ttk.Button(row, text="Copy width for Odoo", command=self._use_calibration_width).pack(
            side="left", padx=6)

        bar = ttk.Frame(root)
        bar.pack(fill="x", padx=10, pady=(8, 14))
        ttk.Button(bar, text="Save", command=self._save_printer).pack(side="left")
        ttk.Button(bar, text="Test print", command=lambda: self._tool(
            "selftest", "Test print", "Test receipt sent to the printer.")).pack(side="left", padx=6)
        ttk.Button(bar, text="Test settings", command=self._trial_printer_small).pack(side="left", padx=(0, 6))
        ttk.Button(bar, text="System check", command=lambda: self._tool(
            "doctor", "System check (result in tab Status)")).pack(side="left")
        self._refresh_ports()
        self._listing_settings("Small Receipts", tab, lambda: {k: v.get() for k, v in self.pv.items()},
                             self._collect_printer)

    def _widget(self, name_: str) -> ttk.Combobox | None:
        """A widget that is still alive (a tab may be rebuilt by Reload / Import)."""
        w = getattr(self, name_, None)
        try:
            return w if w is not None and w.winfo_exists() else None
        except tk.TclError:
            return None

    def _content_choice(self, network: bool = True) -> None:
        """Fill the port/printer lists in a worker thread: reading server printers can take seconds."""
        name_receipt = w.get() if (w := self._widget("cb_printers")) else ""
        name_dm = w.get() if (w := self._widget("cb_dm_printer")) else ""

        name_laser = w.get() if (w := self._widget("cb_laser_printer")) else ""

        def work() -> None:
            ports = [dev for dev, _ in br.serial_ports()]
            printers = br.windows_printers([name_receipt, name_dm, name_laser]) if network else []
            if not winutil.IS_WINDOWS:
                printers = list(dict.fromkeys(printers + connection.listing_cups()))
            lpt = connection.listing_port_parallel()
            try:
                usb = [f"{desc}{SEPARATOR_USB}{path_}" for path_, desc in connection.listing_usbprint()]
            except Exception:
                usb = []

            def display() -> None:
                default = ["LPT1", "LPT2", "LPT3"] if winutil.IS_WINDOWS else ["/dev/usb/lp0"]
                for name_, value_ in (("cb_ports", ports), ("cb_dm_ports", ports), ("cb_printers", printers),
                                    ("cb_dm_printer", printers), ("cb_file", list(dict.fromkeys(lpt + default))),
                                    ("cb_dm_file", list(dict.fromkeys(lpt + default))), ("cb_laser_printer", printers),
                                    ("cb_usbprint", usb), ("cb_dm_usbprint", usb)):
                    if w := self._widget(name_):
                        w.configure(values=value_)
            self.call_in_ui(display)
        threading.Thread(target=work, name="printer-list", daemon=True).start()

    def _refresh_ports(self) -> None:
        self._content_choice()

    def _collect_printer(self) -> dict[str, Any]:
        v = self.pv
        out: dict[str, Any] = {k: v[k].get().strip() for k in ("serial_device", "printer_name", "printer_host",
                                                               "profile", "file_device", "ipp_url", "lpr_queue")}
        out["usbprint"] = lane_usb(v["usbprint"].get())
        out["backend"] = CODE_KIND.get(v["backend"].get(), v["backend"].get())
        for k in ("receipt_active", "receipt_drawer", "cut_enabled", "printout_one_direction", "text_one_direction", "cut_snug",
                  "trim_white"):
            out[k] = bool(v[k].get())
        out["lpr_port"] = int(_number(v["lpr_port"].get(), int, "LPR port"))
        if not 1 <= out["lpr_port"] <= 65535:
            raise ValueError("LPR port: enter 1 to 65535")
        out["serial_baudrate"] = int(_number(v["serial_baudrate"].get(), int, "Baud"))
        if not 300 <= out["serial_baudrate"] <= 4_000_000:
            raise ValueError("Baud: enter 300 to 4000000")
        out["serial_bytesize"] = int(_number(v["serial_bytesize"].get(), int, "Data bits"))
        if out["serial_bytesize"] not in (5, 6, 7, 8):
            raise ValueError("Data bits: 5, 6, 7 or 8")
        out["serial_parity"] = v["serial_parity"].get().strip().upper()[:1] or "N"
        if out["serial_parity"] not in connection.PARITIES:
            raise ValueError("Parity: N, E, O, M or S")
        out["serial_stopbits"] = float(_number(v["serial_stopbits"].get(), float, "Stop bits"))
        if out["serial_stopbits"] not in (1, 1.5, 2):
            raise ValueError("Stop bits: 1, 1.5 or 2")
        if out["serial_stopbits"] == int(out["serial_stopbits"]):
            out["serial_stopbits"] = int(out["serial_stopbits"])
        out["serial_flow"] = {n: k for k, n in connection.FLOW_CONTROLS}.get(v["serial_flow"].get(), "dsrdtr")
        columns = int(_number(v["column_text"].get(), int, "Characters per line"))
        if not 20 <= columns <= 80:
            raise ValueError("Characters per line: enter 20 to 80")
        out["column_text"] = columns
        out["column_text_big"] = int(_number(v["column_text_big"].get(), int, "Characters per line (large size)"))
        out["text_font"] = v["text_font"].get() if v["text_font"].get() in (bridge.FONT_BUILTIN, "A", "B") else bridge.FONT_BUILTIN
        out["printer_port"] = int(_number(v["printer_port"].get(), int, "Network printer port"))
        if not 1 <= out["printer_port"] <= 65535:
            raise ValueError("Network printer port: enter 1 to 65535")
        out["printer_timeout"] = float(_number(v["printer_timeout"].get(), float, "Timeout"))
        if not 1 <= out["printer_timeout"] <= 120:
            raise ValueError("Network printer timeout: enter 1 to 120 seconds")
        threshold = int(_number(v["threshold_black"].get(), int, "Black threshold"))
        if not 1 <= threshold <= 240:
            raise ValueError("Black threshold: enter 1 to 240. A higher value turns "
                             "almost the whole paper black, prints very slowly, and clumps the characters.")
        out["threshold_black"] = threshold
        for k, label in (("room_upper_mm", "Top space"), ("room_lower_mm", "Bottom space"),
                         ("calibration_width_mm", "Box width"), ("calibration_height_mm", "Box height"),
                         ("gdi_width_mm", "Receipt width through driver")):
            num = float(_number(v[k].get(), float, label))
            if num < 0:
                raise ValueError(f"{label}: must not be negative")
            out[k] = num
        required = {"serial": ("serial_device", "COM port"), "win32raw": ("printer_name", "Windows printer"),
                 "win32gdi": ("printer_name", "Windows printer"), "cups": ("printer_name", "CUPS queue"),
                 "network": ("printer_host", "Network printer IP"), "file": ("file_device", "Parallel port / file"),
                 "ipp": ("ipp_url", "IPP address"), "lpr": ("printer_host", "LPR printer address (line Network printer)"),
                 "usbprint": ("usbprint", "Direct USB printer")}
        if out["receipt_active"] and out["backend"] in required and not out[required[out["backend"]][0]]:
            raise ValueError(f"{required[out['backend']][1]} is still empty for this connection type")
        return out

    def _save_printer(self) -> bool:
        try:
            updates = self._collect_printer()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return False
        self._save("Small Receipts", updates)
        if self.runner.running:
            self.runner.restart()
            messagebox.showinfo(paths.APP_NAME, "Saved. The bridge was restarted with the new settings.")
        else:
            messagebox.showinfo(paths.APP_NAME, "Saved.")
        return True

    def _trial_printer_small(self) -> None:
        """Save the inputs, then print the settings test page."""
        try:
            updates = self._collect_printer()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return
        self._save("Small Receipts", updates)
        self._tool("trial_printer_small", "Small printer settings test",
                   "Test page printed: the border and cross of the test logo must be straight, the characters upright.")

    def _status_printer(self) -> None:
        """Receipt printer status from the CURRENT inputs (no need to save first), without printing."""
        try:
            cfg = {**self.runner.config(), **self._collect_printer()}
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return
        print("\n--- Receipt printer status ---")

        def work() -> None:
            try:
                line_frame = bridge.inspect_status(cfg)
            except Exception as exc:
                line_frame = [f"failed: {exc}"]
            for b in line_frame:
                print(f"  - {b}")
            self.call_in_ui(lambda: messagebox.showinfo(paths.APP_NAME, "Receipt printer status:\n\n• "
                                                        + "\n• ".join(line_frame)))
        threading.Thread(target=work, name="printer-status", daemon=True).start()

    def _use_calibration_width(self) -> None:
        try:
            width = float(_number(self.pv["calibration_width_mm"].get(), float, "Box width"))
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return
        if width <= 0:
            messagebox.showerror(paths.APP_NAME, "First enter the measured box width.")
            return
        value = f"{width:g}mm"
        self.clipboard_clear()
        self.clipboard_append(value)
        messagebox.showinfo(paths.APP_NAME, f"{value} copied.\n\nPaste it in Odoo: Settings > Point of Sale > "
                            "Bills & Receipts > Small receipt layout > Print area width, then Apply. "
                            "No need to re-import the module.")

    # Automatic printer search (tabs Small Receipts and Large Printer)
    def _search_printer(self, target: str) -> None:
        win = tk.Toplevel(self)
        win.title("Search printers automatically")
        win.geometry("900x460")
        win.transient(self)
        top_row = ttk.Frame(win, padding=8)
        top_row.pack(fill="x")
        v_serial = tk.BooleanVar(value=True)
        v_network = tk.BooleanVar(value=True)
        ttk.Checkbutton(top_row, text="Ask COM ports for their status (prints nothing)", variable=v_serial).pack(side="left")
        ttk.Checkbutton(top_row, text="Scan the local network (ports 9100-9102)", variable=v_network).pack(side="left", padx=12)
        button_search = ttk.Button(top_row, text="Search again")
        button_search.pack(side="right")
        status_note = ttk.Label(win, style="Hint.TLabel", padding=(8, 0))
        status_note.pack(fill="x")
        middle = ttk.Frame(win, padding=8)
        middle.pack(fill="both", expand=True)
        tree = ttk.Treeview(middle, columns=("kind", "address", "remark"), show="headings", selectmode="browse")
        for col, heading, width_ in (("kind", "Connection type", 220), ("address", "Address / name", 260),
                                  ("remark", "Description", 380)):
            tree.heading(col, text=heading)
            tree.column(col, width=width_, anchor="w")
        scroll = ttk.Scrollbar(middle, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        bottom_row = ttk.Frame(win, padding=8)
        bottom_row.pack(fill="x")
        result: dict[str, Any] = {}

        def use(use_for: str) -> None:
            choose = tree.selection()
            if not choose:
                messagebox.showinfo(paths.APP_NAME, "Choose a printer in the list first.", parent=win)
                return
            k = result[choose[0]]
            if use_for == "dotmatrix" and k.kind not in connection.KIND_DOTMATRIX:
                messagebox.showerror(paths.APP_NAME, "This connection type cannot be used by a dot matrix printer.",
                                     parent=win)
                return
            self._apply_candidate(k.settings(use_for), use_for)
            win.destroy()
            messagebox.showinfo(paths.APP_NAME, f"{k.display} filled into tab "
                                f"{'Large Printer' if use_for == 'dotmatrix' else 'Small Receipts'}.\n\nPress Save, then "
                                f"{'Print test page' if use_for == 'dotmatrix' else 'Test print'}.")

        ttk.Button(bottom_row, text="Use for small receipts", command=lambda: use("receipt")).pack(side="left")
        ttk.Button(bottom_row, text="Use for large printer", command=lambda: use("dotmatrix")).pack(side="left", padx=6)
        ttk.Button(bottom_row, text="Close", command=win.destroy).pack(side="right")

        def start_search() -> None:
            button_search.state(["disabled"])
            tree.delete(*tree.get_children())
            result.clear()
            status_note.configure(text="Searching... (at most about 8 seconds)")
            try:
                cfg = {**self.runner.config(), **self._collect_printer()}
            except ValueError:
                cfg = self.runner.config()
            ask_serial, scan = v_serial.get(), v_network.get()

            def work() -> None:
                start_t = time.monotonic()
                try:
                    found = br.search_printer(cfg, trial_serial=ask_serial, scan_network=scan)
                    error_text = ""
                except Exception as exc:
                    found, error_text = [], str(exc)

                def display() -> None:
                    if not win.winfo_exists():
                        return
                    for i, k in enumerate(found):
                        desc = "; ".join([k.description, *k.notes]).strip("; ")
                        iid = str(i)
                        result[iid] = k
                        tree.insert("", "end", iid=iid, values=(connection.NAME_KIND.get(k.kind, k.kind),
                                                                 k.display, desc))
                    if found:
                        tree.selection_set("0")
                    elapsed = time.monotonic() - start_t
                    status_note.configure(text=(f"Search failed: {error_text}" if error_text else
                                          f"{len(found)} possible printers found in {elapsed:.1f} seconds. "
                                          "Top = most likely. Choose one, then press Use."))
                    button_search.state(["!disabled"])
                self.call_in_ui(display)
            threading.Thread(target=work, name="search-printer", daemon=True).start()

        button_search.configure(command=start_search)
        start_search()

    def _apply_candidate(self, settings: dict[str, Any], target: str) -> None:
        """Fill the fields of tab Small Receipts / Large Printer from a search result (not saved yet)."""
        fields = self.dv if target == "dotmatrix" else self.pv
        for key_, value_ in settings.items():
            if key_ not in fields:
                continue
            if key_ == "backend":
                value_ = NAME_KIND.get(value_, value_)
            elif key_ == "dotmatrix_backend":
                value_ = NAME_KIND_DM.get(value_, value_)
            fields[key_].set(value_)
        if target == "dotmatrix":
            self.dv["dotmatrix_active"].set(True)
            self.book.select(self.tab_big)
        else:
            self.pv["receipt_active"].set(True)
            self.book.select(self.tab_small)

    # Tab Large Printer (invoices, delivery notes, large receipts)
    def _build_dotmatrix(self, book: ttk.Notebook) -> None:
        tab = ScrollFrame(book)
        book.add(tab, text="  Large Printer  ")
        self.tab_big = tab
        root = tab.inner
        cfg = self.runner.config()
        self.dv: dict[str, tk.Variable] = {k: tk.BooleanVar(value=bool(cfg.get(k, default))) for k, default in (
            ("dotmatrix_active", True), ("dotmatrix_drawer", False), ("dotmatrix_one_direction", False),
            ("dotmatrix_image_one_direction", True))}
        for k in ("dotmatrix_printer", "dotmatrix_serial_device", "dotmatrix_serial_baudrate", "dotmatrix_host",
                  "dotmatrix_port", "dotmatrix_file", "dotmatrix_ipp_url", "dotmatrix_lpr_queue",
                  "dotmatrix_lpr_port", "dotmatrix_usbprint"):
            self.dv[k] = tk.StringVar(value=str(cfg[k]))
        self.dv["dotmatrix_backend"] = tk.StringVar(value=NAME_KIND_DM.get(str(cfg["dotmatrix_backend"]),
                                                                            NAME_KIND_DM["win32raw"]))
        self.dv["dotmatrix_serial_flow"] = tk.StringVar(
            value=dict(connection.FLOW_CONTROLS).get(str(cfg["dotmatrix_serial_flow"]), connection.FLOW_CONTROLS[0][1]))
        self.dv["dotmatrix_emulation"] = tk.StringVar(value=dict(dotmatrix.EMULATIONS)[dotmatrix.emulation(cfg)])
        self.dv["dotmatrix_needle"] = tk.StringVar(value=dict(dotmatrix.PINS)[dotmatrix.pins(cfg)])
        ttk.Label(root, text="Invoices, delivery slips, quotations, sales and purchase documents, and large POS "
                  "receipts, on continuous-form paper (e.g. Epson LX-310).",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        ttk.Label(root, wraplength=820, justify="left", text=(
            "Printed with the printer's built-in font. In Odoo: the buttons Print Invoice / Print Delivery Order / Print SO "
            "and the like, or the gear menu (Print) for purchase documents; Dot Matrix Preview to "
            "see it on screen.")).pack(anchor="w", padx=12, pady=(4, 4))
        ttk.Label(root, style="Hint.TLabel", wraplength=820, justify="left", text=(
            "Layout, font size, paper height, margins and the letterhead logo are set in Odoo (module "
            "dm_invoice_do_format and Settings > Point of Sale > Large receipt layout), not here. "
            f"{paths.APP_NAME} only forwards finished pages to the printer.")).pack(
            anchor="w", padx=12, pady=(0, 6))

        box = ttk.LabelFrame(root, text="Printer", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        top_row = ttk.Frame(box)
        top_row.grid(row=0, column=0, columnspan=2, sticky="w", padx=8, pady=2)
        ttk.Checkbutton(top_row, text="Enable the large printer on this PC",
                        variable=self.dv["dotmatrix_active"]).pack(side="left")
        ttk.Button(top_row, text="Search printers automatically…", command=lambda: self._search_printer("dotmatrix")).pack(
            side="left", padx=16)
        drawer_row = ttk.Frame(box)
        drawer_row.grid(row=1, column=0, columnspan=2, sticky="w", padx=8, pady=(4, 2))
        ttk.Checkbutton(drawer_row, text="Open the cash drawer through this printer", variable=self.dv["dotmatrix_drawer"]).pack(
            side="left", anchor="n")
        ttk.Label(drawer_row, style="Hint.TLabel", wraplength=600, justify="left", text=(
            "Not ticked by default. Only for large printers that have a cash drawer socket (DK) and understand the ESC/POS "
            "drawer command. Continuous-form printers such as the Epson LX-310 / LQ-310 have no drawer socket: do not "
            "tick it, the command may print as strange characters. Needs the Enable tick above; not possible "
            "through a driver.")).pack(side="left", padx=10)
        self._row_hint_below(box, 1, "Connection type", ttk.Combobox(
            box, textvariable=self.dv["dotmatrix_backend"], state="readonly", width=46,
            values=[NAME_KIND_DM[k] for k in connection.KIND_DOTMATRIX]),
            "Default: Windows printer (also \\\\SERVER\\Printer). Through driver: for printers that refuse raw "
            "data (text drawn by the Windows driver; paper = the paper setting of the driver). The others are for printers "
            "without a Windows queue")
        row = ttk.Frame(box)
        self.cb_dm_printer = ttk.Combobox(row, textvariable=self.dv["dotmatrix_printer"], width=40)
        self.cb_dm_printer.pack(side="left")
        ttk.Button(row, text="Refresh", command=self._refresh_dm_printers).pack(side="left", padx=6)
        self._row_hint_below(box, 2, "Windows / CUPS printer", row,
                  "Name of the LX-310 printer exactly as in Windows (Printers & scanners)")
        serial_row = ttk.Frame(box)
        self.cb_dm_ports = ttk.Combobox(serial_row, textvariable=self.dv["dotmatrix_serial_device"], width=10)
        self.cb_dm_ports.pack(side="left")
        ttk.Label(serial_row, text="Baud").pack(side="left", padx=(10, 4))
        ttk.Combobox(serial_row, textvariable=self.dv["dotmatrix_serial_baudrate"], width=8,
                     values=["9600", "19200", "4800", "2400", "38400"]).pack(side="left")
        ttk.Label(serial_row, text="Flow control").pack(side="left", padx=(10, 4))
        ttk.Combobox(serial_row, textvariable=self.dv["dotmatrix_serial_flow"], state="readonly", width=20,
                     values=[n for _k, n in connection.FLOW_CONTROLS]).pack(side="left")
        self._row_hint_below(box, 3, "COM port", serial_row, "LX-310 with a serial interface: usually 9600, DSR/DTR")
        net_row = ttk.Frame(box)
        ttk.Entry(net_row, textvariable=self.dv["dotmatrix_host"], width=24).pack(side="left")
        ttk.Label(net_row, text="Port").pack(side="left", padx=(10, 4))
        ttk.Entry(net_row, textvariable=self.dv["dotmatrix_port"], width=7).pack(side="left")
        self._row_hint_below(box, 4, "Network", net_row, "Print server / printer with a network card, usually port 9100 "
                    "(this address is also used by LPR)")
        self.cb_dm_file = ttk.Combobox(box, textvariable=self.dv["dotmatrix_file"], width=24,
                                       values=["LPT1", "LPT2", "LPT3"] if winutil.IS_WINDOWS else ["/dev/usb/lp0"])
        self._row_hint_below(box, 5, "Parallel port / file", self.cb_dm_file, "LX-310 on a parallel cable: LPT1")
        self._row_hint_below(box, 6, "IPP address", ttk.Entry(box, textvariable=self.dv["dotmatrix_ipp_url"], width=44),
                    "Connection type IPP: e.g. ipp://192.168.1.50/ipp/print, or a print server queue "
                    "ipp://server:631/printers/LX310")
        lpr_row = ttk.Frame(box)
        ttk.Entry(lpr_row, textvariable=self.dv["dotmatrix_lpr_queue"], width=16).pack(side="left")
        ttk.Label(lpr_row, text="Port").pack(side="left", padx=(10, 4))
        ttk.Entry(lpr_row, textvariable=self.dv["dotmatrix_lpr_port"], width=7).pack(side="left")
        self._row_hint_below(box, 7, "LPR queue", lpr_row, "Connection type LPR: address in the line Network; queue e.g. lp, "
                    "raw, PASSTHRU (see the print server manual), port 515")
        usb_row = ttk.Frame(box)
        self.cb_dm_usbprint = ttk.Combobox(usb_row, textvariable=self.dv["dotmatrix_usbprint"], width=60)
        self.cb_dm_usbprint.pack(side="left")
        ttk.Button(usb_row, text="Refresh", command=self._refresh_dm_printers).pack(side="left", padx=6)
        self._row_hint_below(box, 8, "Direct USB", usb_row, "Connection type Direct USB: a USB printer already installed in "
                    "Windows, data sent without a print queue (Windows only)")

        box = ttk.LabelFrame(root, text="Printer language and print direction", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        self._row_hint_below(box, 0, "Printer language", ttk.Combobox(
            box, textvariable=self.dv["dotmatrix_emulation"], state="readonly", width=50,
            values=[n for _k, n in dotmatrix.EMULATIONS]),
            "Epson ESC/P: LX, FX, LQ, DFX, and other brands set to Epson emulation. IBM Proprinter: "
            "printers set to IBM / Proprinter / 2380 / 2390. Plain text: any other printer; the character "
            "size and page length are set on the printer (applies to: both)")
        self._row_hint_below(box, 1, "Print head", ttk.Combobox(
            box, textvariable=self.dv["dotmatrix_needle"], state="readonly", width=24,
            values=[n for _k, n in dotmatrix.PINS]),
            "For the letterhead logo (applies to: image). LX-310 / LX-350 / FX / DFX: 9 pins; LQ / DLQ: 24 pins")
        ttk.Checkbutton(box, text="Print text one-way — slower, for printers whose line starts are not straight; "
                                  "default two-way  (applies to: text)",
                        variable=self.dv["dotmatrix_one_direction"]).grid(row=4, column=0, columnspan=2, sticky="w",
                                                                      padx=8, pady=(6, 2))
        ttk.Checkbutton(box, text="Print images (letterhead logo) one-way — so the image pieces line up; default  "
                                  "(applies to: image)",
                        variable=self.dv["dotmatrix_image_one_direction"]).grid(row=5, column=0, columnspan=2,
                                                                             sticky="w", padx=8, pady=2)

        bar = ttk.Frame(root)
        bar.pack(fill="x", padx=10, pady=(8, 4))
        ttk.Button(bar, text="Save", command=self._save_dotmatrix).pack(side="left")
        ttk.Button(bar, text="Print test page", command=self._trial_dotmatrix).pack(side="left", padx=6)
        ttk.Label(root, style="Hint.TLabel", wraplength=820, justify="left", text=(
            "The test page prints the settings in use, a test logo (if the printer language can print images: its border, "
            "cross and flat lines must be straight without gaps between lines), and a character ruler 1 to 96 to "
            "set the paper position and margin-left-mm / width in the Odoo template. Load the paper with the perforation exactly "
            "under the print head (top of form) before printing.")).pack(anchor="w", padx=12, pady=(4, 12))
        self._content_choice()
        self._listing_settings("Large Printer", tab, lambda: {k: v.get() for k, v in self.dv.items()},
                             self._collect_dotmatrix)

    def _refresh_dm_printers(self) -> None:
        self._content_choice()

    def _collect_dotmatrix(self) -> dict[str, Any]:
        d = self.dv
        out: dict[str, Any] = {k: bool(d[k].get()) for k in ("dotmatrix_active", "dotmatrix_drawer",
                                                              "dotmatrix_one_direction", "dotmatrix_image_one_direction")}
        out["dotmatrix_backend"] = CODE_KIND_DM.get(d["dotmatrix_backend"].get(), "win32raw")
        for k in ("dotmatrix_printer", "dotmatrix_serial_device", "dotmatrix_host", "dotmatrix_file",
                  "dotmatrix_ipp_url", "dotmatrix_lpr_queue"):
            out[k] = d[k].get().strip()
        out["dotmatrix_usbprint"] = lane_usb(d["dotmatrix_usbprint"].get())
        out["dotmatrix_emulation"] = {n: k for k, n in dotmatrix.EMULATIONS}.get(d["dotmatrix_emulation"].get(), "escp")
        out["dotmatrix_needle"] = {n: k for k, n in dotmatrix.PINS}.get(d["dotmatrix_needle"].get(), 9)
        out["dotmatrix_serial_baudrate"] = int(_number(d["dotmatrix_serial_baudrate"].get(), int,
                                                       "Large printer baud"))
        for k, label in (("dotmatrix_port", "Large printer network port"),
                         ("dotmatrix_lpr_port", "Large printer LPR port")):
            out[k] = int(_number(d[k].get(), int, label))
            if not 1 <= out[k] <= 65535:
                raise ValueError(f"{label}: enter 1 to 65535")
        out["dotmatrix_serial_flow"] = {n: k for k, n in connection.FLOW_CONTROLS}.get(d["dotmatrix_serial_flow"].get(),
                                                                             "dsrdtr")
        if out["dotmatrix_drawer"] and out["dotmatrix_backend"] == "win32gdi":
            raise ValueError("The cash drawer cannot be opened through the Windows driver. Choose another connection type, or "
                             "untick Open the cash drawer through this printer.")
        if out["dotmatrix_active"]:
            try:
                dotmatrix.target(out)
            except connection.PendingSelected:
                pass                         # may be saved: not used until the printer is chosen
            except ValueError as exc:
                raise ValueError(f"{exc}. Fill in the field for the chosen connection type, or untick "
                                 "Enable.") from None
        return out

    def _save_dotmatrix(self) -> bool:
        try:
            updates = self._collect_dotmatrix()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return False
        self._save("Large Printer", updates)
        if self.runner.running:
            self.runner.restart()
            messagebox.showinfo(paths.APP_NAME, "Saved. The bridge was restarted with the new settings.")
        else:
            messagebox.showinfo(paths.APP_NAME, "Saved.")
        return True

    def _trial_dotmatrix(self) -> None:
        try:
            updates = self._collect_dotmatrix()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return
        if not updates["dotmatrix_active"]:
            messagebox.showerror(paths.APP_NAME, "Tick \"Enable the large printer on this PC\", then Save first.")
            return
        self._save("Large Printer", updates)
        self._tool("trial_dotmatrix", "Printing the large printer test page", "Test page sent to the large printer.")

    # Tab Laser & Inkjet Printer (purchase document PDFs from Odoo)
    def _build_laser(self, book: ttk.Notebook) -> None:
        tab = ScrollFrame(book)
        book.add(tab, text="  Laser & Inkjet Printer  ")
        self.tab_laser = tab
        root = tab.inner
        cfg = self.runner.config()
        self.lv: dict[str, tk.Variable] = {"laser_active": tk.BooleanVar(value=bool(cfg.get("laser_active")))}
        for k in ("laser_printer", "laser_ipp_url", "laser_anti_double_seconds"):
            self.lv[k] = tk.StringVar(value=str(cfg[k]))
        self.lv["laser_backend"] = tk.StringVar(value=dict(laser.BACKEND)[laser.backend(cfg)])
        ttk.Label(root, text="Purchase document PDFs to a laser / inkjet printer, without a print dialog.",
                  font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        ttk.Label(root, wraplength=820, justify="left", text=(
            "The buttons Print PO / Print RFQ / Print Bill in Odoo send the PDF straight to this printer. If the laser "
            "printer is not enabled here (or fails), Odoo opens the browser print dialog with the same PDF, "
            "so nothing is lost. Odoo's own PDF buttons and menus do not change.")).pack(
            anchor="w", padx=12, pady=(4, 6))

        box = ttk.LabelFrame(root, text="Printer", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        ttk.Checkbutton(box, text="Enable the laser printer on this PC", variable=self.lv["laser_active"]).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=8, pady=2)
        self._row_hint_below(box, 1, "Connection type", ttk.Combobox(
            box, textvariable=self.lv["laser_backend"], state="readonly", width=70,
            values=[n for _k, n in laser.BACKEND]),
            "Windows printer: every printer already installed in Windows (USB, network cable, Wi-Fi, WSD, IPP / "
            "LPR added in Windows, shared printers on a server, RDP printers); paper size and type "
            "follow the printer settings in Windows. IPP: a network printer that accepts PDF directly (most "
            "recent Epson / HP / Brother / Canon printers)")
        row = ttk.Frame(box)
        self.cb_laser_printer = ttk.Combobox(row, textvariable=self.lv["laser_printer"], width=44)
        self.cb_laser_printer.pack(side="left")
        ttk.Button(row, text="Refresh", command=self._content_choice).pack(side="left", padx=6)
        self._row_hint_below(box, 2, "Windows printer", row,
                    "Printer name exactly as in Windows, also \\\\SERVER\\Printer")
        self._row_hint_below(box, 3, "IPP address", ttk.Entry(box, textvariable=self.lv["laser_ipp_url"], width=44),
                    "Connection type IPP: e.g. ipp://192.168.1.60/ipp/print (see the printer's status page)")
        self._row_hint_below(box, 4, "Double click (seconds)", ttk.Entry(box, textvariable=self.lv["laser_anti_double_seconds"],
                                                            width=6),
                    "The same PDF within a few seconds is printed once. 0 = off")

        bar = ttk.Frame(root)
        bar.pack(fill="x", padx=10, pady=(8, 12))
        ttk.Button(bar, text="Save", command=self._save_laser).pack(side="left")
        ttk.Button(bar, text="Print test page", command=self._trial_laser).pack(side="left", padx=6)
        self._content_choice()
        self._listing_settings("Laser & Inkjet Printer", tab, lambda: {k: v.get() for k, v in self.lv.items()},
                             self._collect_laser)

    def _collect_laser(self) -> dict[str, Any]:
        v = self.lv
        out: dict[str, Any] = {"laser_active": bool(v["laser_active"].get()),
                               "laser_backend": {n: k for k, n in laser.BACKEND}.get(v["laser_backend"].get(),
                                                                                    "windows"),
                               "laser_printer": v["laser_printer"].get().strip(),
                               "laser_ipp_url": v["laser_ipp_url"].get().strip()}
        out["laser_anti_double_seconds"] = float(_number(v["laser_anti_double_seconds"].get(), float, "Double click"))
        if not 0 <= out["laser_anti_double_seconds"] <= 600:
            raise ValueError("Double click: enter 0 to 600 seconds")
        if out["laser_active"]:
            try:
                laser.target(out)
                if out["laser_backend"] == "ipp":
                    connection.parse_address_ipp(out["laser_ipp_url"])
            except connection.PendingSelected:
                pass                         # may be saved: not used until the printer is chosen
            except (ValueError, RuntimeError) as exc:
                raise ValueError(f"{exc}. Fill in the field for the chosen connection type, or untick "
                                 "Enable.") from None
        return out

    def _save_laser(self) -> bool:
        try:
            updates = self._collect_laser()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return False
        self._save("Laser & Inkjet Printer", updates)
        if self.runner.running:
            self.runner.restart()
            messagebox.showinfo(paths.APP_NAME, "Saved. The bridge was restarted with the new settings.")
        else:
            messagebox.showinfo(paths.APP_NAME, "Saved.")
        return True

    def _trial_laser(self) -> None:
        try:
            updates = self._collect_laser()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return
        if not updates["laser_active"]:
            messagebox.showerror(paths.APP_NAME, "Tick \"Enable the laser printer\", then Save first.")
            return
        self._save("Laser & Inkjet Printer", updates)
        self._tool("trial_laser", "Printing the laser printer test page", "PDF test page sent to the laser printer.")

    # Tab Odoo & Security
    def _build_odoo(self, book: ttk.Notebook) -> None:
        tab = ScrollFrame(book)
        book.add(tab, text="  Odoo & Security  ")
        self.tab_odoo = tab
        root = tab.inner
        cfg = self.runner.config()

        box = ttk.LabelFrame(root, text="Odoo addresses allowed to print", padding=8)
        box.pack(fill="x", padx=10, pady=(10, 6))
        ttk.Label(box, style="Hint.TLabel", wraplength=740, justify="left", text=(
            "One or more addresses, separated by commas (,) or semicolons (;), for example:\n"
            "https://<your-testing-database>.odoo.com, https://<your-database>.odoo.com\n"
            "Replace <your-database> with your database's name, or copy the address from the browser's address bar "
            "while Odoo is open.\n"
            "EMPTY = every print request is refused.")).grid(row=0, column=0, sticky="w", padx=8, pady=(0, 4))
        self.txt_origins = tk.Text(box, height=3, width=60, font=("Consolas", 10), wrap="word")
        self.txt_origins.insert("1.0", ", ".join(bridge.normalize_allowed_origins(cfg)))
        self.txt_origins.grid(row=1, column=0, sticky="ew", padx=8)
        box.columnconfigure(0, weight=1)

        box = ttk.LabelFrame(root, text="Server bridge", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        self.ov = {"listen_host": tk.StringVar(value=cfg["listen_host"]),
                   "listen_port": tk.StringVar(value=str(cfg["listen_port"])),
                   "use_tls": tk.BooleanVar(value=bool(cfg["use_tls"]))}
        self._row(box, 0, "Mode", ttk.Combobox(box, textvariable=self.ov["listen_host"], width=14,
                                               values=["127.0.0.1", "0.0.0.0"], state="readonly"),
                  "127.0.0.1 = this PC only (recommended) · 0.0.0.0 = also from other PCs on the LAN")
        self._row(box, 1, "Port", ttk.Entry(box, textvariable=self.ov["listen_port"], width=8),
                  "443 by default. Change it on a conflict, then add :port in the POS ePos Printer field and in Odoo: "
                  "Settings > Sales > Document Letterhead > DmPOS Address (e.g. https://127.0.0.1:8443)")
        ttk.Checkbutton(box, text="HTTPS (required for Odoo Online)", variable=self.ov["use_tls"]).grid(
            row=2, column=0, columnspan=3, sticky="w", padx=8, pady=2)

        box = ttk.LabelFrame(root, text="HTTPS certificate", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        self.cert_label = ttk.Label(box, text="")
        self.cert_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=8)
        self.var_all_users = tk.BooleanVar(value=False)
        ttk.Checkbutton(box, text="Install for all Windows users (shows the Administrator/UAC window)",
                        variable=self.var_all_users).grid(row=1, column=0, columnspan=2, sticky="w",
                                                          padx=8, pady=4)
        cert_buttons = ttk.Frame(box)
        cert_buttons.grid(row=2, column=0, sticky="w", padx=8)
        ttk.Button(cert_buttons, text="Create & install certificate", command=self._make_cert).pack(anchor="w")
        ttk.Button(cert_buttons, text="Replace CA…", command=self._replace_ca).pack(anchor="w", pady=(4, 0))
        ttk.Label(box, style="Hint.TLabel", wraplength=560, justify="left", text=(
            "Without the option above: Windows shows \"Security Warning\" — press Yes. "
            "Then close ALL Chrome/Edge windows and open them again.\n"
            "Replace CA: creates a new CA and removes the old CA from Windows. Required once "
            "for a CA from the old bridge, and use it again if the CA key may have leaked.")).grid(
            row=2, column=1, sticky="w", padx=10)
        self._refresh_cert_label()

        box = ttk.LabelFrame(root, text="Moving from the old bridge (Python)", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        ttk.Label(box, wraplength=820, text=(
            "Copy config.json and the certificates from the old bridge folder, so the calibration and "
            "the certificate the browser already trusts stay in use.")).pack(anchor="w", padx=8)
        ttk.Button(box, text="Import from the old bridge folder…", command=self._migrate).pack(
            anchor="w", padx=8, pady=6)

        box = ttk.LabelFrame(root, text="Advanced", padding=8)
        box.pack(fill="x", padx=10, pady=6)
        ttk.Label(box, wraplength=820, text=(
            "Other settings (automatic IP sync to Odoo, cash drawer, etc.) are in config.json. "
            "Open it, change it, save it, then press \"Reload\".")).pack(anchor="w", padx=8)
        row = ttk.Frame(box)
        row.pack(anchor="w", padx=8, pady=6)
        ttk.Button(row, text="Open config.json",
                   command=lambda: winutil.open_in_notepad(bridge.CONFIG_PATH)).pack(side="left")
        ttk.Button(row, text="Reload", command=self._load_repeat).pack(side="left", padx=6)

        bar = ttk.Frame(root)
        bar.pack(fill="x", padx=10, pady=(8, 14))
        ttk.Button(bar, text="Save", command=self._save_odoo).pack(side="left")
        self._listing_settings("Odoo & Security", tab,
                             lambda: (self.txt_origins.get("1.0", "end"), *(v.get() for v in self.ov.values())),
                             self._collect_odoo)

    def _refresh_cert_label(self) -> None:
        cfg = self.runner.config()
        days = bridge.cert_days_left(bridge.APP_DIR / cfg["certfile"])
        installed = bridge.read_state().get("ca_installed")
        constrained = bridge.ca_is_constrained(bridge.APP_DIR / "ca.pem")
        if days is None:
            text = "No certificate yet."
        else:
            text = f"Certificate present, valid for {days} more days. "
            text += "CA installed in Windows. " if installed else "CA NOT installed in Windows yet. "
            text += ("CA limited to local addresses (safe)." if constrained
                     else "OLD CA without constraints — press Replace CA.")
        self.cert_label.configure(text=text)

    def _collect_odoo(self) -> dict[str, Any]:
        port = int(_number(self.ov["listen_port"].get(), int, "Port"))
        if not 1 <= port <= 65535:
            raise ValueError("Port: enter 1 to 65535")
        origins = bridge.separate_origins(self.txt_origins.get("1.0", "end"))
        return {"allowed_origins": bridge.normalize_allowed_origins({"allowed_origins": origins}),
                "listen_host": self.ov["listen_host"].get(), "listen_port": port,
                "use_tls": bool(self.ov["use_tls"].get())}

    def _save_odoo(self) -> bool:
        try:
            updates = self._collect_odoo()
        except ValueError as exc:
            messagebox.showerror(paths.APP_NAME, str(exc))
            return False
        invalid = [o for o in bridge.separate_origins(self.txt_origins.get("1.0", "end")) if not bridge.normalize_origin(o)]
        if invalid:
            messagebox.showwarning(paths.APP_NAME, "Ignored because they are not web addresses:\n" + "\n".join(invalid))
        self._save("Odoo & Security", updates)
        self.txt_origins.delete("1.0", "end")
        self.txt_origins.insert("1.0", ", ".join(updates["allowed_origins"]))
        restarted = self.runner.running
        if restarted:
            self.runner.restart()
        self._refresh_status(force=True)
        messagebox.showinfo(paths.APP_NAME, "Saved." + (" Bridge restarted." if restarted else ""))
        return True

    def _make_cert(self) -> None:
        all_users = self.var_all_users.get()

        def done(ok: bool, msg: str) -> None:
            def install() -> None:
                if not ok:
                    messagebox.showerror(paths.APP_NAME, msg)
                    return
                installer = winutil.install_ca_all_users if all_users else winutil.install_ca_current_user
                success, detail = installer(br.ca_path())
                if success:
                    br.mark_ca_installed()
                    was_running = self.runner.running
                    if was_running:
                        self.runner.restart()
                    messagebox.showinfo(paths.APP_NAME, "Certificate created and installed.\n\n"
                                        "Close ALL Chrome/Edge windows, then open them again.")
                else:
                    messagebox.showerror(paths.APP_NAME, "Certificate created, but installing it in "
                                         f"Windows failed:\n{detail}")
                self._refresh_cert_label()
            self.call_in_ui(install)

        print("\n--- Creating the HTTPS certificate ---")
        br.run_tool("make_cert", done)

    def _migrate(self) -> None:
        folder = filedialog.askdirectory(title="Choose the old bridge folder (containing config.json)")
        if not folder:
            return
        if not (Path(folder) / "config.json").exists():
            messagebox.showerror(paths.APP_NAME, "That folder does not contain config.json.")
            return
        was_running = self.runner.running
        self.runner.stop()
        copied = br.migrate_from(Path(folder))
        self._reload_all()
        if was_running:
            self.runner.start()
        messagebox.showinfo(paths.APP_NAME, "Copied: " + ", ".join(copied))

    def _load_repeat(self) -> None:
        """
        Reload button: rereads the settings tabs from config.json after asking about unsaved inputs. A running bridge
        is restarted only when config.json differs from the settings it uses.
        """
        if self._settings_pending_saved("reloading") is None:
            return
        if self.runner.config_changed():
            self.runner.restart()
        self._reload_all()

    def _reload_all(self) -> None:
        """Rebuild all settings tabs (after Status) from the latest config.json, in the same order."""
        current = self.book.index(self.book.select())
        for idx in reversed(range(1, len(self.book.tabs()))):
            widget = self.book.nametowidget(self.book.tabs()[idx])
            self.book.forget(idx)
            widget.destroy()
        self._build_odoo(self.book)
        self._build_printer(self.book)
        self._build_dotmatrix(self.book)
        self._build_laser(self.book)
        self.book.select(min(current, len(self.book.tabs()) - 1))
