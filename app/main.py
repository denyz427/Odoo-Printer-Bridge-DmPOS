"""DmPOS entry point. ODOO_EPOS_BRIDGE_HOME is set before the bridge import: the bridge reads it at import time."""
from __future__ import annotations

import argparse
import os
import queue
import sys
import traceback

import paths

DATA = paths.data_dir()
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)


class QueueWriter:
    """Replacement for sys.stdout/sys.stderr that forwards text to the log window (in the windowed .exe the
    original stream is None)."""

    encoding = "utf-8"

    def __init__(self, q: "queue.Queue[str]", original) -> None:
        self._q = q
        self._original = original

    def write(self, text: str) -> int:
        if text:
            self._q.put(text)
            if self._original is not None:
                try:
                    self._original.write(text)
                except Exception:
                    pass
        return len(text)

    def flush(self) -> None:
        if self._original is not None:
            try:
                self._original.flush()
            except Exception:
                pass

    def isatty(self) -> bool:
        return False


def _dpi_aware() -> None:
    """Without this, the window looks blurry on screens scaled to 125%/150%."""
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


PAUSE_TAKE_OVER_MS = 3000


def _wait_turn(minimized: bool) -> bool:
    """Wait until another Windows user's DmPOS closes, then take over; False = the user closed the window.
    That DmPOS keeps serving Odoo meanwhile, because 127.0.0.1 is shared by all users of this PC."""
    import tkinter as tk
    import winutil
    root = tk.Tk()
    root.title(paths.APP_NAME)
    root.resizable(False, False)
    tk.Label(root, justify="left", wraplength=470, padx=18, pady=14, text=(
        f"{paths.APP_NAME} is being run by another Windows user on this computer.\n\n"
        "Printing from Odoo is still served by that DmPOS, so you can start working right away. If your browser refuses "
        "the connection to DmPOS (certificate not trusted), ask that user to install its certificate for all "
        "users of this computer (in their DmPOS, HTTPS certificate section: tick \"Install for all Windows users\", "
        "then install again).\n\n"
        "This window waits, and your DmPOS takes over automatically when that user's DmPOS is closed. "
        "Close this window if you do not want to wait.")).pack()
    tk.Button(root, text="Close", width=12, command=root.destroy).pack(pady=(0, 14))
    result = {"take_over": False}

    def attempt() -> None:
        if winutil.take_over_instance():
            result["take_over"] = True
            root.destroy()
        else:
            root.after(PAUSE_TAKE_OVER_MS, attempt)

    root.after(PAUSE_TAKE_OVER_MS, attempt)
    if minimized:
        root.iconify()
    root.mainloop()
    return result["take_over"]


def main() -> None:
    ap = argparse.ArgumentParser(prog="DmPOS")
    ap.add_argument("--autostart", action="store_true",
                    help="used when Windows starts: start right away, minimised")
    args, _ = ap.parse_known_args()

    log_queue: "queue.Queue[str]" = queue.Queue()
    sys.stdout = QueueWriter(log_queue, sys.__stdout__)
    sys.stderr = QueueWriter(log_queue, sys.__stderr__)
    print(f"{paths.APP_TITLE} {paths.APP_VERSION}  —  data: {DATA}")

    import winutil
    role = winutil.claim_instance()
    if role == winutil.INSTANCE_SAME_SESSION:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(paths.APP_NAME, f"{paths.APP_NAME} is already running.\n"
                            "Look for its icon in the taskbar.")
        root.destroy()
        return
    if role == winutil.INSTANCE_OTHER_SESSION and not _wait_turn(minimized=args.autostart):
        return

    if winutil.repair_autostart():
        print(f"Autostart redirected to {sys.executable}")
    _dpi_aware()
    from gui import App
    App(log_queue=log_queue, autostart=args.autostart).mainloop()


if __name__ == "__main__":
    try:
        main()
    except Exception:
        crash = paths.write_crash_log(traceback.format_exc())
        try:
            import tkinter as tk
            from tkinter import messagebox
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror(paths.APP_NAME, f"{paths.APP_NAME} stopped because of an error.\n"
                                 f"Details saved in:\n{crash}")
        except Exception:
            pass
        raise
