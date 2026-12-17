"""
All routes to the printers (config key "backend", dot matrix "dotmatrix_backend"; list in KINDS), the automatic
printer search, and status checks. win32gdi goes through the driver: no cash drawer; small receipts print as images
only (text receipts fall back to images), the large printer draws text pages.
Does not import odoo_epos_bridge, so it can be tested on its own.
"""
from __future__ import annotations

import asyncio
import glob
import ipaddress
import math
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from typing import Any, Callable

IS_WINDOWS = sys.platform == "win32"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class PendingSelected(ValueError):
    """
    Printer enabled but not chosen yet. The large and laser printers are on by default, so this is not a settings
    error: the route is just not in use yet (Checks neutral, Save allowed).
    """

KINDS: tuple[tuple[str, str], ...] = (
    ("serial", "COM port / serial / Bluetooth"),
    ("win32raw", "Windows printer (RAW)"),
    ("win32gdi", "Windows printer through driver (image)"),
    ("network", "Network printer (IP / host name, port 9100)"),
    ("ipp", "IPP / IPPS (network printer or print server)"),
    ("lpr", "LPR / LPD (port 515)"),
    ("usbprint", "Direct USB (Windows USB printer driver)"),
    ("file", "LPT parallel port / device file"),
    ("cups", "CUPS queue (Linux/macOS)"),
    ("usb", "Direct USB (libusb, needs WinUSB driver)"),
    ("dummy", "No printer (test)"),
)
NAME_KIND = dict(KINDS)
KIND_DOTMATRIX = ("win32raw", "win32gdi", "serial", "network", "ipp", "lpr", "usbprint", "file", "cups")
NAME_KIND_DOTMATRIX = {**NAME_KIND, "win32gdi": "Windows printer through driver (text drawn by driver)"}

FLOW_CONTROLS: tuple[tuple[str, str], ...] = (
    ("dsrdtr", "DSR/DTR (default)"),
    ("rtscts", "RTS/CTS"),
    ("xonxoff", "XON/XOFF"),
    ("none", "no flow control"),
)
PARITIES = ("N", "E", "O", "M", "S")
BAUD_GENERAL = (9600, 19200, 38400, 115200, 57600, 4800)
PORT_NETWORK = (9100, 9101, 9102)              # RAW/JetDirect; multi-port print servers: 9101, 9102


def control_flow(name: Any) -> dict[str, bool]:
    """Flow control choice -> pyserial arguments. Unknown value = DSR/DTR (escpos default)."""
    name = str(name or "dsrdtr").lower()
    return {"xonxoff": name == "xonxoff", "rtscts": name == "rtscts",
            "dsrdtr": name not in ("xonxoff", "rtscts", "none")}


def to_number(value: Any, default: float, minimum: float | None = None, maximum: float | None = None) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    if minimum is not None:
        v = max(minimum, v)
    if maximum is not None:
        v = min(maximum, v)
    return v


def sanitize_host(host: Any) -> str:
    """'[fe80::1]' -> 'fe80::1'; spaces removed. Host names and IPv4 as they are."""
    h = str(host or "").strip()
    return h[1:-1] if h.startswith("[") and h.endswith("]") else h


# Windows: queue data type (RAW or XPS_PASS)
PRINTER_DRIVER_XPS = 0x00000002
_XPS: dict[str, tuple[float, bool]] = {}


def driver_xps(name: str) -> bool:
    """
    True for an XPS based (v4) driver: given RAW data it makes 0-byte jobs, so XPS_PASS is needed. Read from
    DRIVER_INFO_8 through ctypes (pywin32 only offers levels 1-6). Read failure = False (RAW). Cached for 5 minutes.
    """
    if not IS_WINDOWS or not name:
        return False
    currently = time.monotonic()
    cached = _XPS.get(name.casefold())
    if cached and currently - cached[0] < 300:
        return cached[1]
    result = False
    try:
        result = _read_attribute_driver(name) & PRINTER_DRIVER_XPS != 0
    except Exception:
        result = False
    _XPS[name.casefold()] = (currently, result)
    return result


def _read_attribute_driver(name: str) -> int:
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    LP = wintypes.LPWSTR

    class DRIVER_INFO_8W(ctypes.Structure):
        _fields_ = [("cVersion", wintypes.DWORD), ("pName", LP), ("pEnvironment", LP), ("pDriverPath", LP),
                    ("pDataFile", LP), ("pConfigFile", LP), ("pHelpFile", LP), ("pDependentFiles", LP),
                    ("pMonitorName", LP), ("pDefaultDataType", LP), ("pszzPreviousNames", LP),
                    ("ftDriverDate", FILETIME), ("dwlDriverVersion", ctypes.c_ulonglong),
                    ("pszMfgName", LP), ("pszOEMUrl", LP), ("pszHardwareID", LP), ("pszProvider", LP),
                    ("pszPrintProcessor", LP), ("pszVendorSetup", LP), ("pszzColorProfiles", LP),
                    ("pszInfPath", LP), ("dwPrinterDriverAttributes", wintypes.DWORD),
                    ("pszzCoreDriverDependencies", LP), ("ftMinInboxDriverVerDate", FILETIME),
                    ("dwlMinInboxDriverVerVersion", ctypes.c_ulonglong)]

    ws = ctypes.WinDLL("winspool.drv", use_last_error=True)
    ws.OpenPrinterW.argtypes = (wintypes.LPWSTR, ctypes.POINTER(wintypes.HANDLE), ctypes.c_void_p)
    ws.GetPrinterDriverW.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, ctypes.c_void_p,
                                     wintypes.DWORD, ctypes.POINTER(wintypes.DWORD))
    ws.ClosePrinter.argtypes = (wintypes.HANDLE,)
    h = wintypes.HANDLE()
    if not ws.OpenPrinterW(name, ctypes.byref(h), None):
        return 0
    try:
        needed = wintypes.DWORD(0)
        ws.GetPrinterDriverW(h, None, 8, None, 0, ctypes.byref(needed))
        if needed.value < ctypes.sizeof(DRIVER_INFO_8W):
            return 0
        buf = ctypes.create_string_buffer(needed.value)
        if not ws.GetPrinterDriverW(h, None, 8, buf, needed, ctypes.byref(needed)):
            return 0
        return int(DRIVER_INFO_8W.from_buffer(buf).dwPrinterDriverAttributes)
    finally:
        ws.ClosePrinter(h)


def type_data_windows(name: str) -> str:
    return "XPS_PASS" if driver_xps(name) else "RAW"


def send_raw_windows(name: str, data: bytes, title: str) -> None:
    """One RAW print job (or XPS_PASS for v4 drivers) to a Windows queue."""
    if not IS_WINDOWS:
        raise RuntimeError("Windows printers can only be used on Windows")
    import win32print
    h = win32print.OpenPrinter(name)
    try:
        win32print.StartDocPrinter(h, 1, (title[:60], None, type_data_windows(name)))
        try:
            win32print.StartPagePrinter(h)
            win32print.WritePrinter(h, data)
            win32print.EndPagePrinter(h)
        finally:
            win32print.EndDocPrinter(h)
    finally:
        win32print.ClosePrinter(h)


# Extra escpos printer classes (POS receipts)
def tier_serial(esc: Any) -> Any:
    """
    escpos.Serial with RTS/CTS and a write timeout. escpos 3.1 does not pass rtscts to pyserial, and without
    write_timeout one stuck printer (paper out with hardware flow control) holds up the whole bridge forever.
    """
    import serial
    from escpos.exceptions import DeviceNotFoundError

    class SerialWide(esc.Serial):                               # type: ignore[misc, valid-type]
        def __init__(self, *a: Any, rtscts: bool = False, write_timeout: float | None = None, **kw: Any) -> None:
            super().__init__(*a, **kw)
            self.rtscts = rtscts
            self.write_timeout = write_timeout

        def open(self, raise_not_found: bool = True) -> None:
            if self._device and self.device and self.device.is_open:
                self.close()
            try:
                self.device = serial.Serial(
                    port=self.devfile, baudrate=self.baudrate, bytesize=self.bytesize, parity=self.parity,
                    stopbits=self.stopbits, timeout=self.timeout, xonxoff=self.xonxoff, rtscts=self.rtscts,
                    dsrdtr=self.dsrdtr, write_timeout=self.write_timeout)
            except (ValueError, serial.SerialException) as exc:
                self.device = None
                if raise_not_found:
                    raise DeviceNotFoundError(f"Port {self.devfile} could not be opened:\n{exc}") from None

    return SerialWide


def tier_network(esc: Any) -> Any:
    """escpos.Network that accepts IPv6 and host names, with its own connect timeout."""
    from escpos.exceptions import DeviceNotFoundError

    class NetworkWide(esc.Network):                            # type: ignore[misc, valid-type]
        def __init__(self, host: str, port: int = 9100, timeout: float = 10, timeout_send: float = 30,
                     **kw: Any) -> None:
            super().__init__(host=sanitize_host(host), port=port, timeout=timeout, **kw)
            self.timeout_send = timeout_send

        def open(self, raise_not_found: bool = True) -> None:
            if self._device:
                self.close()
            try:
                s = socket.create_connection((self.host, int(self.port)), timeout=self.timeout)
                s.settimeout(self.timeout_send)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self.device = s
            except OSError as exc:
                self.device = None
                if raise_not_found:
                    raise DeviceNotFoundError(f"Printer {self.host}:{self.port} could not be reached: {exc}") from None

    return NetworkWide


def send_cups(name: str, data: bytes, title: str = "DmPOS") -> None:
    """One RAW job to a CUPS queue through the lp command (Linux/macOS)."""
    lp = shutil.which("lp")
    if not lp:
        raise RuntimeError("the lp command (CUPS) does not exist on this computer")
    if not name:
        raise RuntimeError("CUPS queue name is still empty")
    try:
        result = subprocess.run([lp, "-d", name, "-o", "raw", "-t", title[:60]], input=data,
                               capture_output=True, timeout=60, creationflags=NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise RuntimeError("CUPS did not answer within 60 seconds") from None
    if result.returncode:
        message = (result.stderr or result.stdout).decode("utf-8", "replace").strip()
        raise RuntimeError(f"CUPS refused: {message or result.returncode}")


def tier_cups(esc: Any) -> Any:
    """Data is collected during one receipt, then sent as ONE CUPS job when closed."""
    class QueueCups(esc.Dummy):                               # type: ignore[misc, valid-type]
        def __init__(self, name: str, **kw: Any) -> None:
            super().__init__(**kw)
            self.name = name

        def close(self) -> None:
            data = self.output
            self.clear()
            if data:
                send_cups(self.name, data)

    return QueueCups


def width_gdi_mm(cfg: dict[str, Any]) -> float:
    """Receipt width on a GDI printer: gdi_width_mm, then the calibration result, then 72 mm (80 mm paper)."""
    for key in ("gdi_width_mm", "calibration_width_mm"):
        v = to_number(cfg.get(key), 0.0)
        if v > 0:
            return min(v, 400.0)
    return 72.0


def printout_image_gdi(name: str, img: Any, width_mm: float, title: str = "DmPOS receipt",
                     stopped: Callable[[], bool] = lambda: False) -> bool:
    """Print a receipt image through the driver (GDI), centred, width_mm wide, over pages. False if stopped."""
    if not IS_WINDOWS:
        raise RuntimeError("printing through a driver is only possible on Windows")
    import win32con
    import win32ui
    from PIL import ImageWin

    dc = win32ui.CreateDC()
    dc.CreatePrinterDC(name)
    try:
        dpi_x = dc.GetDeviceCaps(win32con.LOGPIXELSX) or 203
        dpi_y = dc.GetDeviceCaps(win32con.LOGPIXELSY) or dpi_x
        area_x = dc.GetDeviceCaps(win32con.HORZRES)
        area_y = dc.GetDeviceCaps(win32con.VERTRES)
        width = max(1, min(area_x, round(width_mm / 25.4 * dpi_x)))
        left = max(0, (area_x - width) // 2)
        scale_y = width / img.width * dpi_y / dpi_x                  # printer dots per image row
        per_page = max(1, int(area_y / scale_y))
        source = img.convert("RGB")
        dc.StartDoc(title[:60])
        finished = True
        try:
            for top in range(0, source.height, per_page):
                if stopped():
                    finished = False
                    break
                piece = source.crop((0, top, source.width, min(source.height, top + per_page)))
                dc.StartPage()
                ImageWin.Dib(piece).draw(dc.GetHandleOutput(),
                                          (left, 0, left + width, max(1, round(piece.height * scale_y))))
                dc.EndPage()
        finally:
            if finished:
                dc.EndDoc()
            else:
                dc.AbortDoc()
        return finished
    finally:
        dc.DeleteDC()


# IPP / IPPS (RFC 8010 / 8011): one Print-Job operation, no extra library
IPP_STATUS = {0x0400: "request refused", 0x0401: "not allowed", 0x0402: "login required",
              0x0403: "forbidden", 0x0406: "no printer found at that address", 0x040A: "document type not supported",
              0x0500: "printer error", 0x0506: "printer busy / not accepting jobs", 0x0507: "printer busy"}


def _ipp_attribute(tag: int, name: str, value: str) -> bytes:
    n, v = name.encode("ascii"), value.encode("utf-8")[:1023]
    return bytes([tag]) + len(n).to_bytes(2, "big") + n + len(v).to_bytes(2, "big") + v


def ipp_print_job(printer_uri: str, title: str, format_doc: str, number: int = 1) -> bytes:
    """Header of an IPP 1.1 Print-Job request (the document data follows directly)."""
    return (b"\x01\x01" + (0x0002).to_bytes(2, "big") + number.to_bytes(4, "big") + b"\x01"
            + _ipp_attribute(0x47, "attributes-charset", "utf-8")
            + _ipp_attribute(0x48, "attributes-natural-language", "en")
            + _ipp_attribute(0x45, "printer-uri", printer_uri)
            + _ipp_attribute(0x42, "requesting-user-name", "DmPOS")
            + _ipp_attribute(0x42, "job-name", "".join(ch for ch in title if ch.isprintable())[:60] or "DmPOS")
            + _ipp_attribute(0x49, "document-format", format_doc)
            + b"\x03")


def parse_address_ipp(address: str) -> tuple[bool, str, int, str, str]:
    """ipp://host[:port]/path (also ipps://, http://, https://) -> (TLS, host, port, path, printer-uri)."""
    from urllib.parse import urlsplit
    u = urlsplit(str(address or "").strip())
    scheme = u.scheme.lower()
    if scheme not in ("ipp", "ipps", "http", "https") or not u.hostname:
        raise RuntimeError("the IPP address must look like ipp://192.168.1.50/ipp/print (also ipps://, http://, https://)")
    tls = scheme in ("ipps", "https")
    port = u.port or (631 if scheme in ("ipp", "ipps") else 443 if tls else 80)
    lane = u.path or "/ipp/print"
    host_uri = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return tls, u.hostname, port, lane, f"{'ipps' if tls else 'ipp'}://{host_uri}:{port}{lane}"


def send_ipp(address: str, data: bytes, title: str, format_doc: str = "application/octet-stream",
              timeout_s: float = 60) -> None:
    """
    One IPP print job; RuntimeError with a displayable message on failure. IPPS does not check the certificate:
    office printers use self-made ones (Windows and CUPS do the same).
    """
    import http.client
    import ssl

    tls, host, port, lane, uri = parse_address_ipp(address)
    if tls:
        ssl_context = ssl.create_default_context()
        ssl_context.check_hostname = False
        ssl_context.verify_mode = ssl.CERT_NONE
        conn: Any = http.client.HTTPSConnection(host, port, timeout=timeout_s, context=ssl_context)
    else:
        conn = http.client.HTTPConnection(host, port, timeout=timeout_s)
    try:
        conn.request("POST", lane, body=ipp_print_job(uri, title, format_doc) + data,
                        headers={"Content-Type": "application/ipp"})
        reply = conn.getresponse()
        content = reply.read(65536)
    except (OSError, http.client.HTTPException) as exc:
        raise RuntimeError(f"IPP {host}:{port}: {exc}") from None
    finally:
        conn.close()
    if reply.status != 200:
        raise RuntimeError(f"IPP {host}:{port}{lane}: HTTP {reply.status} {reply.reason}")
    if len(content) < 8:
        raise RuntimeError("damaged IPP answer")
    status = int.from_bytes(content[2:4], "big")
    if status >= 0x0100:
        raise RuntimeError(f"IPP printer refused: {IPP_STATUS.get(status, 'code 0x%04x' % status)}")


# LPR / LPD (RFC 1179)
def send_lpr(host: str, queue: str, data: bytes, title: str, port: int = 515, timeout_s: float = 30) -> None:
    """One LPR job: queue, control file ('l' = print as is), then data. RuntimeError on failure."""
    import random

    host = sanitize_host(host)
    queue = "".join(ch for ch in str(queue or "lp") if ch.isalnum() or ch in "-_.") or "lp"
    if not host:
        raise RuntimeError("LPR printer address is still empty")
    name_pc = "".join(ch for ch in socket.gethostname() if ch.isalnum() or ch in "-.")[:31] or "dmpos"
    number = f"{random.randint(0, 999):03d}"
    title_safe = "".join(ch for ch in title if 32 <= ord(ch) < 127)[:60] or "DmPOS"
    data_file = f"dfA{number}{name_pc}"
    control = (f"H{name_pc}\nPDmPOS\nJ{title_safe}\nl{data_file}\nU{data_file}\nN{title_safe}\n").encode("ascii")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout_s) as s:
            def send(content: bytes, what: str) -> None:
                s.sendall(content)
                if s.recv(1) != b"\x00":
                    raise RuntimeError(f"LPR printer {host} refused {what}")
            send(b"\x02" + queue.encode("ascii") + b"\n", f"queue \"{queue}\"")
            send(f"\x02{len(control)} cfA{number}{name_pc}\n".encode("ascii"), "control file")
            send(control + b"\x00", "control file")
            send(f"\x03{len(data)} {data_file}\n".encode("ascii"), "data")
            send(data + b"\x00", "data")
    except OSError as exc:
        raise RuntimeError(f"LPR {host}:{port}: {exc}") from None


# Direct USB through the Windows USB printer driver (usbprint.sys), without a print queue
GUID_USBPRINT = "{28d78fad-5a12-11d1-ae5b-0000f803a8c2}"       # GUID_DEVINTERFACE_USBPRINT


def listing_usbprint() -> list[tuple[str, str]]:
    """[(device path, VID/PID description)] of installed USB printers. Empty if not Windows."""
    if not IS_WINDOWS:
        return []
    import ctypes
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD), ("Data3", wintypes.WORD),
                    ("Data4", ctypes.c_ubyte * 8)]

    class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("InterfaceClassGuid", GUID), ("Flags", wintypes.DWORD),
                    ("Reserved", ctypes.c_size_t)]

    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p
    setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR, wintypes.HWND, wintypes.DWORD]
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                                     wintypes.DWORD, ctypes.c_void_p]
    setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                                          wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                                          ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    import uuid
    u = uuid.UUID(GUID_USBPRINT)
    guid = GUID(u.fields[0], u.fields[1], u.fields[2], (ctypes.c_ubyte * 8)(*u.bytes[8:]))
    DIGCF_PRESENT, DIGCF_DEVICEINTERFACE = 0x2, 0x10
    h = setupapi.SetupDiGetClassDevsW(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not h or h == ctypes.c_void_p(-1).value:
        return []
    result: list[tuple[str, str]] = []
    try:
        for i in range(64):
            data = SP_DEVICE_INTERFACE_DATA()
            data.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(h, None, ctypes.byref(guid), i, ctypes.byref(data)):
                break
            needed = wintypes.DWORD(0)
            setupapi.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(data), None, 0, ctypes.byref(needed), None)
            if not needed.value:
                continue
            buf = ctypes.create_string_buffer(needed.value)
            # SP_DEVICE_INTERFACE_DETAIL_DATA_W.cbSize: 8 on 64-bit Windows, 6 on 32-bit
            ctypes.c_uint32.from_buffer(buf).value = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
            if setupapi.SetupDiGetDeviceInterfaceDetailW(h, ctypes.byref(data), buf, needed, None, None):
                lane = ctypes.wstring_at(ctypes.addressof(buf) + 4)
                result.append((lane, remark_usbprint(lane)))
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(h)
    return result


def remark_usbprint(lane: str) -> str:
    r"""'\\?\usb#vid_04b8&pid_0005#...' -> 'USB VID 04B8 PID 0005 (Epson)'."""
    t = lane.lower()
    vid = t.split("vid_", 1)[1][:4].upper() if "vid_" in t else "?"
    pid = t.split("pid_", 1)[1][:4].upper() if "pid_" in t else "?"
    marque = {"04B8": "Epson", "03F0": "HP", "04F9": "Brother", "04A9": "Canon", "0519": "Star", "1504": "Bixolon",
             "0DD4": "Custom", "0FE6": "ICS/Xprinter", "154F": "SNBC", "067B": "Prolific", "1A86": "QinHeng"}.get(vid, "")
    return f"USB VID {vid} PID {pid}" + (f" ({marque})" if marque else "")


def send_usbprint(lane: str, data: bytes) -> None:
    """Write data as is to a USB printer (path from listing_usbprint). RuntimeError on failure."""
    if not IS_WINDOWS:
        raise RuntimeError("direct USB is only possible on Windows")
    if not str(lane).startswith("\\\\?\\"):
        raise RuntimeError("USB device not chosen yet (button Refresh in the printer tab)")
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                wintypes.DWORD, wintypes.HANDLE]
    k32.WriteFile.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                              ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    GENERIC_WRITE, OPEN_EXISTING, SHARE_MODE = 0x40000000, 3, 0x1 | 0x2
    h = k32.CreateFileW(lane, GENERIC_WRITE, SHARE_MODE, None, OPEN_EXISTING, 0, None)
    if not h or h == wintypes.HANDLE(-1).value:
        raise RuntimeError(f"USB printer could not be opened (Windows error {ctypes.get_last_error()}): "
                           "unplugged, switched off, or in use")
    try:
        sent = 0
        while sent < len(data):
            piece = data[sent:sent + 65536]
            n = wintypes.DWORD(0)
            if not k32.WriteFile(h, piece, len(piece), ctypes.byref(n), None) or not n.value:
                raise RuntimeError(f"failed to write to the USB printer (Windows error {ctypes.get_last_error()})")
            sent += n.value
    finally:
        k32.CloseHandle(h)


def tier_buffered(esc: Any, send: Callable[[bytes], None]) -> Any:
    """escpos printer that sends one receipt as ONE job when closed (IPP, LPR, direct USB). No status."""
    class Buffered(esc.Dummy):                                 # type: ignore[misc, valid-type]
        def close(self) -> None:
            data = self.output
            self.clear()
            if data:
                send(data)

    return Buffered


# Through the Windows driver (GDI): large printer text pages, laser printer PDFs
def printout_document_gdi(name: str, doc: dict[str, Any], title: str, ribbon_logo: Callable[..., Any] | None = None) -> None:
    """
    Large printer through the Windows driver: pages drawn in Courier New on the same grid as ESC/P (character n at
    n / cpi inch, line n at n / lpi inch from the paper top). Paper size comes from the driver setting.
    """
    if not IS_WINDOWS:
        raise RuntimeError("printing through a driver is only possible on Windows")
    import win32con
    import win32ui
    from PIL import Image, ImageWin

    cpi = {10: 10.0, 12: 12.0, 17: 17.14}[doc["cpi"]]
    dc = win32ui.CreateDC()
    dc.CreatePrinterDC(name)
    try:
        dpi_x = dc.GetDeviceCaps(win32con.LOGPIXELSX) or 180
        dpi_y = dc.GetDeviceCaps(win32con.LOGPIXELSY) or dpi_x
        shift_x = dc.GetDeviceCaps(win32con.PHYSICALOFFSETX)
        shift_y = dc.GetDeviceCaps(win32con.PHYSICALOFFSETY)
        sel_w, sel_h = dpi_x / cpi, dpi_y / doc["lpi"]
        # Courier New: character width 0.6 em, so em height = cell width / 0.6 (10 cpi = 12 pt)
        fonts = {bold: win32ui.CreateFont({"name": "Courier New", "height": -round(sel_w / 0.6),
                                            "width": round(sel_w), "weight": 700 if bold else 400})
                 for bold in (False, True)}
        logo = doc.get("logo")
        image = Image.frombytes("L", (logo["w"], logo["h"]), logo["gray"]).convert("RGB") if logo else None
        dc.StartDoc(title[:60])
        try:
            for content in doc["page"]:
                dc.StartPage()
                for i, line in enumerate(content):
                    y = round((doc["margin_upper"] + i) * sel_h) - shift_y
                    column = 0
                    for text, bold in line:
                        dc.SelectObject(fonts[bold])
                        for k, ch in enumerate(text):
                            if ch != " ":
                                dc.TextOut(round((column + k) * sel_w) - shift_x, y, ch)
                        column += len(text)
                if image is not None:
                    x0 = round(logo["column"] * sel_w) - shift_x
                    y0 = round((doc["margin_upper"] + logo["line"]) * sel_h) - shift_y
                    ImageWin.Dib(image).draw(dc.GetHandleOutput(), (x0, y0, x0 + round(logo["width"] * sel_w),
                                                                      y0 + round(logo["height"] * sel_h)))
                dc.EndPage()
        finally:
            dc.EndDoc()
    finally:
        dc.DeleteDC()


THRESHOLD_INK = 240          # gray pixels (0-255) darker than this = inked; lighter = paper


def box_ink(image: Any) -> tuple[int, int, int, int] | None:
    """Box (x0, y0, x1, y1) of the inked part of a page image (PIL), or None if the page is blank."""
    return image.convert("L").point(lambda v: 255 if v < THRESHOLD_INK else 0).getbbox()


def _shift_inbound(a0: int, a1: int, b0: int, b1: int) -> int:
    """Smallest shift so that the range [a0, a1) falls inside [b0, b1); 0 if already inside."""
    if a0 < b0:
        return b0 - a0
    if a1 > b1:
        return max(b1 - a1, b0 - a0)
    return 0


def layout_page(paper: tuple[int, int], area_printout: tuple[int, int, int, int], size: tuple[int, int],
                  content: tuple[int, int, int, int] | None) -> tuple[int, int, int, int]:
    """
    (x, y, width, height) of the page image in printer dots from the top left of the PAPER. paper = paper size;
    area_printout = printable part of the paper; size = page size at 100%; content = inked box of that page, or None.
    The page is centred at 100%; it is shifted only when ink falls on the unprintable edge, and shrunk only when the
    ink is larger than the printable area. So PDF margins and printer edges do not add up, and a fitting page stays.
    """
    (kw, kh), (cx0, cy0, cx1, cy1), (lw, lh) = paper, area_printout, size
    if content is not None:
        ix0, iy0, ix1, iy1 = content
        scale = min(1.0, (cx1 - cx0) / max(1, ix1 - ix0), (cy1 - cy0) / max(1, iy1 - iy0))
        if scale < 1.0:
            lw, lh = int(lw * scale), int(lh * scale)
            ix0, iy0, ix1, iy1 = int(ix0 * scale), int(iy0 * scale), int(ix1 * scale), int(iy1 * scale)
    x, y = (kw - lw) // 2, (kh - lh) // 2
    if content is not None:
        x += _shift_inbound(x + ix0, x + ix1, cx0, cx1)
        y += _shift_inbound(y + iy0, y + iy1, cy0, cy1)
    return x, y, lw, lh


def printout_pdf_windows(name: str, pdf: bytes, title: str, dpi_max: int = 300) -> int:
    """
    PDF to a Windows printer through its driver: each page rendered by PDFium at paper size (at most dpi_max dpi),
    turned to the paper orientation and placed by layout_page. Returns the number of pages printed.
    """
    if not IS_WINDOWS:
        raise RuntimeError("printing through a driver is only possible on Windows")
    import pypdfium2 as pdfium
    import win32con
    import win32ui
    from PIL import ImageWin

    doc = pdfium.PdfDocument(pdf)
    try:
        page_count = len(doc)
        dc = win32ui.CreateDC()
        dc.CreatePrinterDC(name)
        try:
            dpi_x = dc.GetDeviceCaps(win32con.LOGPIXELSX) or 300
            dpi_y = dc.GetDeviceCaps(win32con.LOGPIXELSY) or dpi_x
            paper_w = dc.GetDeviceCaps(win32con.PHYSICALWIDTH) or dc.GetDeviceCaps(win32con.HORZRES)
            paper_h = dc.GetDeviceCaps(win32con.PHYSICALHEIGHT) or dc.GetDeviceCaps(win32con.VERTRES)
            shift_x = dc.GetDeviceCaps(win32con.PHYSICALOFFSETX)
            shift_y = dc.GetDeviceCaps(win32con.PHYSICALOFFSETY)
            area_printout = (shift_x, shift_y, shift_x + (dc.GetDeviceCaps(win32con.HORZRES) or paper_w),
                          shift_y + (dc.GetDeviceCaps(win32con.VERTRES) or paper_h))
            dc.StartDoc(title[:60])
            finished = False
            try:
                for i in range(page_count):
                    page = doc[i]
                    try:
                        w_pt, h_pt = page.get_size()
                        turn = 90 if (w_pt > h_pt) != (paper_w > paper_h) else 0
                        if turn:
                            w_pt, h_pt = h_pt, w_pt
                        scale = min(paper_w / (w_pt / 72 * dpi_x), paper_h / (h_pt / 72 * dpi_y))
                        width, height = round(w_pt / 72 * dpi_x * scale), round(h_pt / 72 * dpi_y * scale)
                        image = page.render(scale=min(dpi_max, dpi_x, dpi_y) / 72 * min(1.0, scale),
                                            rotation=turn).to_pil()
                    finally:
                        page.close()
                    content = box_ink(image)
                    if content is not None:                  # image pixels -> printer dots
                        fx, fy = width / image.width, height / image.height
                        content = (int(content[0] * fx), int(content[1] * fy), math.ceil(content[2] * fx), math.ceil(content[3] * fy))
                    x, y, lw, lh = layout_page((paper_w, paper_h), area_printout, (width, height), content)
                    x0, y0 = x - shift_x, y - shift_y     # printer point (0, 0) = corner of the printable area, not the paper
                    dc.StartPage()
                    ImageWin.Dib(image).draw(dc.GetHandleOutput(), (x0, y0, x0 + lw, y0 + lh))
                    dc.EndPage()
                    del image
                finished = True
            finally:
                if finished:
                    dc.EndDoc()
                else:
                    dc.AbortDoc()
        finally:
            dc.DeleteDC()
    finally:
        doc.close()
    return page_count


# Raw data to any printer (dot matrix ESC/P)
def send_raw_connection(cfg: dict[str, Any], data: bytes, title: str, prefix: str = "dotmatrix_") -> None:
    """Send data as is through `{prefix}backend`. RuntimeError with a displayable message on failure."""
    kind = str(cfg.get(f"{prefix}backend") or "win32raw").lower()
    if kind == "win32raw":
        send_raw_windows(str(cfg.get(f"{prefix}printer") or ""), data, title)
        return
    if kind == "cups":
        send_cups(str(cfg.get(f"{prefix}printer") or ""), data, title)
        return
    if kind == "serial":
        import serial
        port = str(cfg.get(f"{prefix}serial_device") or "").strip()
        if not port:
            raise RuntimeError("COM port of the dot matrix printer is still empty")
        try:
            with serial.Serial(port=port, baudrate=int(to_number(cfg.get(f"{prefix}serial_baudrate"), 9600, 300)),
                               bytesize=int(to_number(cfg.get(f"{prefix}serial_bytesize"), 8, 5, 8)),
                               parity=str(cfg.get(f"{prefix}serial_parity") or "N").upper()[:1],
                               stopbits=to_number(cfg.get(f"{prefix}serial_stopbits"), 1, 1, 2),
                               timeout=1, write_timeout=to_number(cfg.get("serial_write_timeout"), 30, 1) or None,
                               **control_flow(cfg.get(f"{prefix}serial_flow"))) as port_serial:
                port_serial.write(data)
                port_serial.flush()
        except (ValueError, serial.SerialException) as exc:
            raise RuntimeError(f"port {port}: {exc}") from None
        return
    if kind == "network":
        host = sanitize_host(cfg.get(f"{prefix}host"))
        port_tcp = int(to_number(cfg.get(f"{prefix}port"), 9100, 1, 65535))
        if not host:
            raise RuntimeError("network address of the dot matrix printer is still empty")
        try:
            with socket.create_connection((host, port_tcp), timeout=to_number(cfg.get("printer_timeout"), 10, 1)) as s:
                s.settimeout(60)
                s.sendall(data)
                s.shutdown(socket.SHUT_WR)
        except OSError as exc:
            raise RuntimeError(f"{host}:{port_tcp}: {exc}") from None
        return
    if kind == "ipp":
        send_ipp(str(cfg.get(f"{prefix}ipp_url") or ""), data, title)
        return
    if kind == "lpr":
        send_lpr(str(cfg.get(f"{prefix}host") or ""), str(cfg.get(f"{prefix}lpr_queue") or "lp"), data, title,
                  int(to_number(cfg.get(f"{prefix}lpr_port"), 515, 1, 65535)))
        return
    if kind == "usbprint":
        send_usbprint(str(cfg.get(f"{prefix}usbprint") or ""), data)
        return
    if kind == "file":
        lane = str(cfg.get(f"{prefix}file") or "").strip()
        if not lane:
            raise RuntimeError("parallel port / file of the dot matrix printer is still empty")
        try:
            with open(lane, "wb") as fh:
                fh.write(data)
        except OSError as exc:
            raise RuntimeError(f"{lane}: {exc}") from None
        return
    raise ValueError(f"unknown dot matrix connection type: {kind!r}")


# ESC/POS status (DLE EOT n), without printing anything
DLE_EOT = b"\x10\x04"


def status_legit(b: int) -> bool:
    """DLE EOT answer: bit 0 = 0, bit 1 = 1, bit 4 = 1, bit 7 = 0 (Epson ESC/POS reference)."""
    return (b & 0x93) == 0x12


def unpack_status(answers: dict[int, int | None]) -> list[str]:
    """DLE EOT 1/2/4 answers -> descriptions. Only bits that are the same on every Epson model are used."""
    out: list[str] = []
    s1, s2, s4 = answers.get(1), answers.get(2), answers.get(4)
    if s1 is None or not status_legit(s1):
        return ["printer does not answer ESC/POS status commands (normal for some printers/drivers; "
                "use Test print to be sure)"]
    out.append("printer ANSWERS: " + ("offline" if s1 & 0x08 else "online"))
    if s2 is not None and status_legit(s2):
        if s2 & 0x04:
            out.append("printer cover OPEN")
        if s2 & 0x20:
            out.append("stopped because of PAPER OUT")
        if s2 & 0x40:
            out.append("printer reports an ERROR")
    if s4 is not None and status_legit(s4):
        if s4 & 0x60 == 0x60:
            out.append("sensor: paper OUT")
        elif s4 & 0x0C == 0x0C:
            out.append("sensor: paper nearly out")
        else:
            out.append("paper present")
    return out


def ask_status(write: Callable[[bytes], Any], read: Callable[[], bytes]) -> dict[int, int | None]:
    answers: dict[int, int | None] = {}
    for n in (1, 2, 4):
        write(DLE_EOT + bytes([n]))
        b = read()
        answers[n] = b[-1] if b else None
        if n == 1 and (b is None or not b or not status_legit(b[-1])):
            break                                               # no answer: no need to wait longer
    return answers


# Printer search
@dataclass
class Candidate:
    kind: str                       # backend
    address: str                      # COM3 / queue name / host / LPT1
    description: str = ""
    port: int | None = None          # network
    baud: int | None = None          # serial (if found answering)
    respons: bool | None = None      # True = answers ESC/POS status commands
    score: int = 0
    notes: list[str] = field(default_factory=list)

    @property
    def display(self) -> str:
        if self.kind == "network":
            return f"{self.address}:{self.port}"
        return self.address

    def settings(self, target: str = "receipt") -> dict[str, Any]:
        """config.json entries for using this candidate (target "receipt" or "dotmatrix")."""
        dm = target == "dotmatrix"
        a = "dotmatrix_" if dm else ""
        out: dict[str, Any] = {f"{a}backend": self.kind}
        if self.kind in ("win32raw", "win32gdi", "cups"):
            out["dotmatrix_printer" if dm else "printer_name"] = self.address
        elif self.kind == "serial":
            out[f"{a}serial_device"] = self.address
            if self.baud:
                out[f"{a}serial_baudrate"] = self.baud
        elif self.kind == "network":
            out["dotmatrix_host" if dm else "printer_host"] = self.address
            out["dotmatrix_port" if dm else "printer_port"] = self.port or 9100
        elif self.kind == "file":
            out["dotmatrix_file" if dm else "file_device"] = self.address
        return out


WORD_RECEIPT = ("tm-", "tm ", "receipt", "pos", "thermal", "xp-", "xprinter", "80mm", "58mm", "rongta", "star ",
             "tsp", "bixolon", "srp-", "citizen", "ct-s", "custom", "zjiang", "goojprt", "epson")
WORD_DOTMATRIX = ("lx-", "lq-", "fx-", "esc/p", "dot matrix", "oki", "microline", "panasonic kx-p", "tally")


def _score_name(text: str) -> int:
    t = text.lower()
    return (3 if any(k in t for k in WORD_RECEIPT) else 0) + (2 if any(k in t for k in WORD_DOTMATRIX) else 0) \
        + (1 if "generic / text only" in t else 0)


def listing_port_serial() -> list[tuple[str, str]]:
    """Real COM ports: pyserial + Windows registry (Epson virtual ports are sometimes only in the registry)."""
    ports: dict[str, str] = {}
    try:
        from serial.tools import list_ports
        for p in list_ports.comports():
            ports[p.device] = p.description or ""
    except Exception:
        pass
    if IS_WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    source, port, _ = winreg.EnumValue(key, i)
                    ports.setdefault(str(port), f"registry: {source}")
        except OSError:
            pass
    return sorted(ports.items(), key=lambda kv: (len(kv[0]), kv[0]))


def listing_port_parallel() -> list[str]:
    """LPT ports registered in Windows (HARDWARE\\DEVICEMAP\\PARALLEL PORTS) or /dev/lp* on Linux."""
    result: list[str] = []
    if IS_WINDOWS:
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\PARALLEL PORTS") as key:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    _, value, _ = winreg.EnumValue(key, i)
                    name = str(value).rsplit("\\", 1)[-1]
                    if name.upper().startswith("LPT"):
                        result.append(name.upper())
        except OSError:
            pass
    else:
        result += sorted(glob.glob("/dev/usb/lp*") + glob.glob("/dev/lp[0-9]*"))
    return sorted(set(result))


def listing_cups() -> list[str]:
    lpstat = shutil.which("lpstat")
    if not lpstat or IS_WINDOWS:
        return []
    try:
        output = subprocess.run([lpstat, "-e"], capture_output=True, text=True, timeout=3).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    return [b.split()[0] for b in output.splitlines() if b.strip()]


def _trial_serial(port: str, baud_listing: list[int], deadline: float) -> tuple[bool | None, int | None, str]:
    """Send DLE EOT 1 at several baud rates; (answering?, baud, note). Prints nothing."""
    import serial
    for baud in baud_listing:
        if time.monotonic() > deadline:
            break
        try:
            with serial.Serial(port, baudrate=baud, timeout=0.25, write_timeout=0.5) as s:
                s.reset_input_buffer()
                s.write(DLE_EOT + b"\x01")
                b = s.read(1)
                if b and status_legit(b[0]):
                    return True, baud, ""
        except serial.SerialTimeoutException:
            continue
        except (serial.SerialException, OSError, ValueError) as exc:
            text = str(exc)
            busy = any(k in text.lower() for k in ("access is denied", "permission", "busy", "akses"))
            return None, None, "in use by another program" if busy else f"cannot be opened ({text[:60]})"
    return False, None, ""


def _search_serial(cfg: dict[str, Any], probe: bool, deadline: float) -> list[Candidate]:
    ports = listing_port_serial()
    if not IS_WINDOWS:
        known = {p for p, _ in ports}
        for lane in sorted(glob.glob("/dev/rfcomm*")):
            if lane not in known:
                ports.append((lane, "Bluetooth (rfcomm)"))
    baud_cfg = int(to_number(cfg.get("serial_baudrate"), 9600, 300))
    baud = list(dict.fromkeys([baud_cfg, *BAUD_GENERAL]))
    result = [Candidate("serial", p, d, score=1 + _score_name(d)) for p, d in ports]
    for k in result:
        t = k.description.lower()
        if "bluetooth" in t or "bthenum" in t:
            k.notes.append("Bluetooth SPP")
        if "epson" in t or "tm virtual" in t:
            k.score += 3
    if probe and result:
        # Without "with": a Bluetooth port that hangs when opened must not hold up the results.
        pool = ThreadPoolExecutor(max_workers=min(16, len(result)))
        try:
            tasks = {pool.submit(_trial_serial, k.address, baud, deadline): k for k in result}
            finished, _ = wait(tasks, timeout=max(0.1, deadline - time.monotonic()))
            for t in finished:
                k = tasks[t]
                try:
                    k.respons, k.baud, note = t.result()
                except Exception as exc:
                    k.respons, note = None, str(exc)[:60]
                if note:
                    k.notes.append(note)
                if k.respons:
                    k.score += 10
                    k.notes.append(f"answers as an ESC/POS printer at {k.baud} baud")
            for k in result:
                if k.respons is None and not k.notes:
                    k.notes.append("no answer yet (Bluetooth/slow port?)")
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    return result


def _search_windows(listing_shared: Callable[[list[str]], list[str]] | None) -> list[Candidate]:
    if not IS_WINDOWS:
        return []
    try:
        import win32print
    except ImportError:
        return []
    result: list[Candidate] = []
    try:
        info = win32print.EnumPrinters(win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS, None, 2)
    except Exception:
        info = []
    name_exists: list[str] = []
    for p in info:
        name = str(p.get("pPrinterName") or "")
        if not name:
            continue
        name_exists.append(name)
        port, driver = str(p.get("pPortName") or ""), str(p.get("pDriverName") or "")
        k = Candidate("win32raw", name, f"driver {driver}, port {port}".strip(", "),
                     score=2 + _score_name(f"{name} {driver}"))
        if name.startswith("\\\\"):
            k.notes.append("shared printer on a server")
        if (p.get("Attributes", 0) or 0) & 0x400 or (p.get("Status", 0) or 0) & 0x80:
            k.notes.append("OFFLINE according to Windows")
        if (p.get("Status", 0) or 0) & 0x10:
            k.notes.append("paper out according to Windows")
        if driver_xps(name):
            k.notes.append("v4/XPS driver: sent as XPS_PASS")
        if any(x in driver.lower() for x in ("pdf", "xps document", "onenote", "fax")):
            k.score -= 5
        result.append(k)
    if listing_shared:
        try:
            known = {n.casefold() for n in name_exists}
            for name in listing_shared(name_exists):
                if name.casefold() not in known:
                    result.append(Candidate("win32raw", name, "shared on a server, not added on this PC yet",
                                          score=1 + _score_name(name)))
        except Exception:
            pass
    return result


def subnet_local(max_count: int = 4) -> list[ipaddress.IPv4Network]:
    """/24 network of every private IPv4 address of this PC (not loopback/link-local)."""
    address: set[str] = set()
    try:
        address.update(str(i[4][0]) for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:   # sends no packet
            s.connect(("192.0.2.1", 9))
            address.add(s.getsockname()[0])
    except OSError:
        pass
    networks: list[ipaddress.IPv4Network] = []
    for a in sorted(address):
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            continue
        if ip.version == 4 and ip.is_private and not ip.is_loopback and not ip.is_link_local:
            net = ipaddress.ip_network(f"{a}/24", strict=False)
            if net not in networks:
                networks.append(net)
    return networks[:max_count]


async def _scan_async(target: list[tuple[str, int]], connect_timeout: float, deadline: float) -> list[tuple[str, int]]:
    sem = asyncio.Semaphore(256)

    async def probe_one(host: str, port: int) -> tuple[str, int] | None:
        async with sem:
            try:
                _, w = await asyncio.wait_for(asyncio.open_connection(host, port), connect_timeout)
            except (OSError, asyncio.TimeoutError):
                return None
            w.close()
            try:
                await asyncio.wait_for(w.wait_closed(), 0.2)
            except (OSError, asyncio.TimeoutError):
                pass
            return host, port

    tasks = [asyncio.ensure_future(probe_one(h, p)) for h, p in target]
    if not tasks:
        return []
    finished, pending = await asyncio.wait(tasks, timeout=max(0.1, deadline - time.monotonic()))
    for t in pending:
        t.cancel()
    return [t.result() for t in finished if not t.cancelled() and t.exception() is None and t.result()]


def scan_port(target: list[tuple[str, int]], connect_timeout: float = 0.4, deadline: float | None = None) -> list[tuple[str, int]]:
    """Host:port pairs that accept a TCP connection. Only opens and closes the connection: sends no data."""
    deadline = deadline if deadline is not None else time.monotonic() + 5
    return asyncio.run(_scan_async(target, connect_timeout, deadline))


def _search_network(cfg: dict[str, Any], scan: bool, deadline: float) -> list[Candidate]:
    target: list[tuple[str, int]] = []
    host_cfg = sanitize_host(cfg.get("printer_host"))
    if host_cfg:
        target.append((host_cfg, int(to_number(cfg.get("printer_port"), 9100, 1, 65535))))
    if scan:
        for net in subnet_local():
            target += [(str(h), p) for h in net.hosts() for p in PORT_NETWORK]
    target = list(dict.fromkeys(target))
    open_ports = scan_port(target, deadline=deadline)
    result = [Candidate("network", h, "RAW/JetDirect port open", port=p, score=4 if p == 9100 else 3)
             for h, p in sorted(open_ports, key=lambda hp: (tuple(int(x) for x in hp[0].split(".")) if
                                                         hp[0].replace(".", "").isdigit() else (999,), hp[1]))]
    if result:
        pool = ThreadPoolExecutor(max_workers=min(16, len(result)))
        try:
            tasks = {pool.submit(socket.gethostbyaddr, k.address): k for k in result}
            finished, _ = wait(tasks, timeout=max(0.1, min(1.5, deadline - time.monotonic())))
            for t in finished:
                try:
                    tasks[t].notes.append(t.result()[0])
                    tasks[t].score += _score_name(t.result()[0])
                except Exception:
                    pass
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
    for k in result:
        if k.address == host_cfg:
            k.notes.append("address in the current settings")
    return result


def _search_other() -> list[Candidate]:
    result = [Candidate("file", p, "parallel port" if p.upper().startswith("LPT") else "USB printer (Linux)", score=2)
             for p in listing_port_parallel()]
    result += [Candidate("cups", n, "CUPS queue", score=2 + _score_name(n)) for n in listing_cups()]
    try:
        import usb.core
        for d in usb.core.find(find_all=True) or []:
            if d.idVendor == 0x04B8:
                result.append(Candidate("usb", f"0x{d.idVendor:04x}:0x{d.idProduct:04x}", "Epson USB device", score=1))
    except Exception:
        pass
    return result


def search_printer(cfg: dict[str, Any], trial_serial: bool = True, scan_network: bool = True,
                 limit_seconds: float = 6.0,
                 listing_shared: Callable[[list[str]], list[str]] | None = None) -> list[Candidate]:
    """Search all routes in parallel for about limit_seconds, printing nothing. Most likely printer first."""
    deadline = time.monotonic() + limit_seconds
    jobs: list[Callable[[], list[Candidate]]] = [
        lambda: _search_serial(cfg, trial_serial, deadline),
        lambda: _search_windows(listing_shared),
        lambda: _search_network(cfg, scan_network, deadline),
        _search_other,
    ]
    result: list[Candidate] = []
    pool = ThreadPoolExecutor(max_workers=len(jobs))
    try:
        tasks = [pool.submit(p) for p in jobs]
        finished, _ = wait(tasks, timeout=limit_seconds + 2.5)
        for t in finished:
            try:
                result.extend(t.result())
            except Exception:
                pass
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return sorted(result, key=lambda k: (-k.score, k.kind, k.display.casefold()))


# Small time-limited cache (printer list, ports) so the window does not stutter
class CacheTime:
    def __init__(self, seconds: float) -> None:
        self.seconds = seconds
        self._entries: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def fetch(self, key: Any, make: Callable[[], Any]) -> Any:
        currently = time.monotonic()
        with self._lock:
            known = self._entries.get(key)
            if known and currently - known[0] < self.seconds:
                return known[1]
        value = make()
        with self._lock:
            self._entries[key] = (time.monotonic(), value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


def exists_device(lane: str) -> bool:
    """Does a device file (LPT1, /dev/usb/lp0) exist? DOS device names on Windows always count as existing."""
    if not lane:
        return False
    if IS_WINDOWS and lane.upper().rstrip(":").replace("\\\\.\\", "").startswith(("LPT", "COM", "PRN")):
        return True
    return os.path.exists(lane)
