"""Windows-only helpers (single instance, autostart, certificates, print queues); safe to call on other systems."""
from __future__ import annotations

import os
import socket
import subprocess
import sys
import webbrowser
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "DmPOS"
INSTANCE_PORT = 47291            # marker only: "the app is already running", receives no data
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

_instance_socket: socket.socket | None = None
_app_mutex: int | None = None

# Must match AppMutex in installer/DmPOS.iss, so the installer asks to close DmPOS instead of overwriting files in use.
APP_MUTEX_NAME = "DmPOS_Running_Mutex"


def _certutil(args: list[str], wait_for_user: bool = False) -> tuple[int, str]:
    """Run certutil without a console window; never raises. Output is in the local code page, hence errors="replace"."""
    try:
        res = subprocess.run(["certutil", *args], capture_output=True, text=True, errors="replace",
                             creationflags=NO_WINDOW, timeout=600 if wait_for_user else 60)
        return res.returncode, (res.stdout or res.stderr or "").strip()[-300:]
    except subprocess.TimeoutExpired:
        return -1, "Timed out waiting for certutil / Windows confirmation."
    except OSError as exc:
        return -1, f"certutil could not be run: {exc}"


# Results of claim_instance()
INSTANCE_OWNER = "owner"             # this DmPOS serves this PC
INSTANCE_SAME_SESSION = "session_this"     # another DmPOS is already running in this Windows session (same user)
INSTANCE_OTHER_SESSION = "session_other"   # DmPOS is run by another Windows user on this PC

_ERROR_ALREADY_EXISTS = 183


def claim_instance() -> str:
    """Role of this DmPOS on this PC, which shares one port for all signed-in Windows users.
    The named mutex is per Windows session (this user already runs it); the marker socket is per PC (taken while the
    mutex is new = another user's DmPOS). Windows releases both when the process ends, also after a crash."""
    if not create_app_mutex():
        return INSTANCE_SAME_SESSION
    if take_over_instance():
        return INSTANCE_OWNER
    return INSTANCE_OTHER_SESSION if IS_WINDOWS else INSTANCE_SAME_SESSION


def take_over_instance() -> bool:
    """Take the marker socket of the DmPOS that serves this PC; True = this DmPOS is now the owner."""
    global _instance_socket
    if _instance_socket is not None:
        return True
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)     # exists only on Windows
    if exclusive is not None:
        s.setsockopt(socket.SOL_SOCKET, exclusive, 1)
    try:
        s.bind(("127.0.0.1", INSTANCE_PORT))
        s.listen(1)
    except OSError:
        s.close()
        return False
    _instance_socket = s
    return True


def create_app_mutex() -> bool:
    """Hold the app mutex; False = another DmPOS runs in this Windows session (no "Global\\" prefix = per session).
    Without a mutex (not Windows, or creation failed) returns True: the marker socket is the only guard left."""
    global _app_mutex
    if not IS_WINDOWS or _app_mutex:
        return True
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.restype = ctypes.c_void_p
        kernel32.CreateMutexW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p)
        handle = kernel32.CreateMutexW(None, False, APP_MUTEX_NAME)
        if handle and ctypes.get_last_error() == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(ctypes.c_void_p(handle))
            return False
        _app_mutex = handle or None
    except Exception:
        _app_mutex = None
    return True


def launch_command() -> str:
    """Command that runs this app when Windows starts."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --autostart'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    main = Path(__file__).resolve().with_name("main.py")
    return f'"{exe}" "{main}" --autostart'


def exe_command(command: str) -> Path | None:
    """Program in an autostart command: '"C:\\a b\\x.exe" --autostart' -> C:\\a b\\x.exe (None if empty)."""
    command = command.strip()
    if command.startswith('"'):
        end = command.find('"', 1)
        path_text = command[1:end] if end > 0 else command[1:]
    else:
        path_text = command.split(" ", 1)[0]
    return Path(path_text) if path_text else None


def repair_autostart() -> bool:
    """Point an autostart at a missing .exe in this app's folder (renamed .exe) to the running .exe; True = repaired.
    The installer does this only for the installing account; this covers the other Windows accounts."""
    if not (IS_WINDOWS and getattr(sys, "frozen", False)):
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            registered, _kind = winreg.QueryValueEx(key, RUN_VALUE)
        exe = exe_command(str(registered))
        current = Path(sys.executable)
        if (exe is None or exe.exists()
                or os.path.normcase(str(exe.parent)) != os.path.normcase(str(current.parent))):
            return False
        set_autostart(True)
        return True
    except OSError:
        return False


def autostart_enabled() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(enabled: bool) -> None:
    """Register/remove in HKCU\\...\\Run. Does not need Administrator rights."""
    if not IS_WINDOWS:
        raise OSError("Autostart is only available on Windows")
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, launch_command())
        else:
            try:
                winreg.DeleteValue(key, RUN_VALUE)
            except FileNotFoundError:
                pass


def old_bridge_shortcut() -> Path | None:
    """Autostart shortcut of the old bridge package (9-install-autostart.bat), if present."""
    appdata = os.environ.get("APPDATA")
    if not appdata:
        return None
    lnk = (Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
           / "Startup" / "Odoo ePOS Bridge.lnk")
    return lnk if lnk.exists() else None


def install_ca_current_user(ca_pem: Path) -> tuple[bool, str]:
    """Install the CA into this Windows user's Trusted Root, without Administrator; the user must confirm.
    Chrome and Edge read this store, so it is enough for a cashier on this account."""
    if not IS_WINDOWS:
        return False, "Only available on Windows"
    code, msg = _certutil(["-user", "-addstore", "-f", "Root", str(ca_pem)], wait_for_user=True)
    return code == 0, msg


def _certutil_elevated(parameters: str) -> tuple[bool, str]:
    """Run certutil with Administrator rights (UAC) and wait for its exit code."""
    if not IS_WINDOWS:
        return False, "Only available on Windows"
    import ctypes
    from ctypes import wintypes

    class SHELLEXECUTEINFOW(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong),
                    ("hwnd", wintypes.HWND), ("lpVerb", wintypes.LPCWSTR),
                    ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                    ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int),
                    ("hInstApp", wintypes.HINSTANCE), ("lpIDList", ctypes.c_void_p),
                    ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                    ("dwHotKey", wintypes.DWORD), ("hIconOrMonitor", wintypes.HANDLE),
                    ("hProcess", wintypes.HANDLE)]

    see_mask_nocloseprocess, sw_hide, infinite = 0x00000040, 0, 0xFFFFFFFF
    info = SHELLEXECUTEINFOW()
    info.cbSize = ctypes.sizeof(info)
    info.fMask = see_mask_nocloseprocess
    info.lpVerb = "runas"
    info.lpFile = "certutil.exe"
    info.lpParameters = parameters
    info.nShow = sw_hide
    if not ctypes.windll.shell32.ShellExecuteExW(ctypes.byref(info)):
        err = ctypes.GetLastError()
        return False, ("Cancelled in the UAC window." if err == 1223 else f"Failed (code {err}).")
    kernel32 = ctypes.windll.kernel32
    kernel32.WaitForSingleObject(info.hProcess, infinite)
    code = wintypes.DWORD()
    kernel32.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    kernel32.CloseHandle(info.hProcess)
    return code.value == 0, f"certutil exited with code {code.value}"


def _valid_thumbprint(thumb: str) -> bool:
    """SHA-1 thumbprint: exactly 40 hexadecimal characters. Keeps other input out of certutil."""
    return len(thumb) == 40 and all(c in "0123456789ABCDEFabcdef" for c in thumb)


def install_ca_all_users(ca_pem: Path) -> tuple[bool, str]:
    """Install the CA into the machine's Trusted Root (all users). Shows UAC."""
    return _certutil_elevated(f'-addstore -f Root "{ca_pem}"')


def ca_present(thumb: str, all_users: bool) -> bool:
    """Is the CA with this fingerprint in the user / machine Trusted Root? (without Administrator)"""
    if not IS_WINDOWS or not _valid_thumbprint(thumb):
        return False
    code, _ = _certutil(["-store", "Root", thumb] if all_users else ["-user", "-store", "Root", thumb])
    return code == 0


def remove_ca(thumb: str) -> list[str]:
    """Remove the old CA from the user and machine Trusted Root; the machine store (used by the old bridge) needs UAC."""
    if not _valid_thumbprint(thumb):
        return ["Invalid CA thumbprint, removal cancelled."]
    notes = []
    if ca_present(thumb, all_users=False):
        code, msg = _certutil(["-user", "-delstore", "Root", thumb], wait_for_user=True)
        notes.append("User store: " + ("removed." if code == 0 else f"FAILED — {msg}"))
    if ca_present(thumb, all_users=True):
        ok, msg = _certutil_elevated(f"-delstore Root {thumb}")
        notes.append("Machine store: " + ("removed." if ok else f"FAILED — {msg}"))
    return notes or ["Old CA not found in Trusted Root."]


def purge_print_queues() -> list[str]:
    """Emergency stop: cancel ALL jobs on all local Windows printers, other programs' jobs included.
    Jobs already in a Windows queue keep printing after the app is closed."""
    if not IS_WINDOWS:
        return []
    report: list[str] = []
    try:
        import win32print
    except ImportError:
        return ["pywin32 not available: the Windows queues cannot be cleared"]
    try:
        printers = win32print.EnumPrinters(
            win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS, None, 1)
    except Exception as exc:
        return [f"printer list could not be read: {exc}"]
    for info in printers:
        name = info[2]
        try:
            h = win32print.OpenPrinter(name, {"DesiredAccess": win32print.PRINTER_ALL_ACCESS})
        except Exception:
            try:
                h = win32print.OpenPrinter(name)
            except Exception:
                continue
        try:
            jobs = win32print.EnumJobs(h, 0, 999, 1)
            for job in jobs:
                try:
                    win32print.SetJob(h, job["JobId"], 0, None, win32print.JOB_CONTROL_DELETE)
                except Exception:
                    pass
            try:
                win32print.SetPrinter(h, 0, None, win32print.PRINTER_CONTROL_PURGE)
            except Exception:
                pass
            if jobs:
                report.append(f"queue \"{name}\": {len(jobs)} jobs cancelled")
        except Exception as exc:
            report.append(f"queue \"{name}\" could not be cleared: {exc}")
        finally:
            try:
                win32print.ClosePrinter(h)
            except Exception:
                pass
    return report or ["Windows print queues: empty"]


def restart_spooler_elevated() -> tuple[bool, str]:
    """Last resort: restart the Print Spooler (UAC), throwing away ALL print jobs on the system."""
    if not IS_WINDOWS:
        return False, "Only available on Windows"
    import ctypes
    command = "/c net stop spooler & timeout /t 2 /nobreak & net start spooler"
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", command, None, 0)
    if int(result) <= 32:
        return False, ("Cancelled in the UAC window." if int(result) == 1223
                       else f"Could not run it (code {result}).")
    return True, "Print Spooler restarted. All print jobs were thrown away."


def open_path(path: Path) -> None:
    if IS_WINDOWS:
        os.startfile(str(path))                      # noqa: S606 - a path made by the app itself
    else:
        webbrowser.open(path.as_uri())


def open_in_notepad(path: Path) -> None:
    if IS_WINDOWS:
        subprocess.Popen(["notepad.exe", str(path)])
    else:
        open_path(path)
