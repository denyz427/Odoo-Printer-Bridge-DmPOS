"""Name, version and file locations of DmPOS. To rename the app, change APP_NAME / APP_TITLE and rebuild.
APP_NAME must be a valid Windows file name without { } , % (checked by tests/test_package.py); a new one renames
the installed .exe, so add the replaced .exe name to the installer's [InstallDelete].
Keep every other "DmPOS" name, or existing installs break: FOLDER_DATA, the install folder, dist\\DmPOS\\DmPOS.exe,
the installer AppId/AppMutex, winutil.RUN_VALUE/APP_MUTEX_NAME, the /dmpos/* paths and dmpos_* markers of the Odoo
modules, and the IPP/LPR job user name in connection.py."""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "DmPOS - Odoo Printer Bridge"
APP_TITLE = "denyz427's Odoo Printer Bridge"      # title of the app window
APP_VERSION = "1.12.3"                         # also the version of DmPOS.exe and the installer (read by DmPOS.spec)
FOLDER_DATA = "DmPOS"                        # never change: existing installs keep their data here


def data_dir() -> Path:
    """Folder for all changing data; not the app folder, which may be read-only or replaced by an update."""
    env = os.environ.get("DMPOS_DATA_DIR")
    if env:
        base = Path(env)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home()) / FOLDER_DATA
    else:
        base = Path.home() / ".dmpos"
    base.mkdir(parents=True, exist_ok=True)
    return base


def resource_dir() -> Path:
    """Folder of the bundled files (icon). Inside the .exe: the PyInstaller bundle folder."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def write_crash_log(text: str) -> Path:
    """Append to crash.log, moving it to crash.old.log above 512 KB."""
    from datetime import datetime
    path = data_dir() / "crash.log"
    try:
        if path.exists() and path.stat().st_size > 512 * 1024:
            path.replace(path.with_name("crash.old.log"))
        with path.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== {datetime.now():%Y-%m-%d %H:%M:%S} ===\n{text}\n")
    except OSError:
        pass
    return path
