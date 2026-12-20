#!/usr/bin/env python3
"""Odoo ePOS Bridge: pretends to be an Epson ePOS printer, so Odoo POS prints on any ESC/POS printer without an IoT Box.
Odoo POS POSTs SOAP <epos-print><image/><cut/></epos-print> to /cgi-bin/epos/service.cgi (protocol checked against
Odoo's pos_epson_printer). MIT license; contains no Odoo Enterprise code."""

from __future__ import annotations

import argparse
import base64
import hashlib
import ipaddress
import errno
import json
import logging
import math
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Final
from xml.etree import ElementTree as ET

import dotmatrix
import connection
import laser

try:
    from paths import APP_NAME, APP_VERSION
except ImportError:                                     # run without the app folder (tests / command line)
    APP_NAME, APP_VERSION = "DmPOS", ""

def _app_dir() -> Path:
    """Folder of config.json, certificates, state and logs. The app moves it out of the .exe folder (read-only or
    temporary) with ODOO_EPOS_BRIDGE_HOME."""
    home = os.environ.get("ODOO_EPOS_BRIDGE_HOME")
    if home:
        path = Path(home)
        path.mkdir(parents=True, exist_ok=True)
        return path
    return Path(__file__).resolve().parent


APP_DIR: Final[Path] = _app_dir()
# python-escpos 3.1 writes its profile pickle to a new tempfile.mkdtemp() folder on every import and never removes
# it, so the app reuses one folder in its data folder. Must run before escpos is imported.
if os.environ.get("ODOO_EPOS_BRIDGE_HOME") and not os.environ.get("ESCPOS_CAPABILITIES_PICKLE_DIR"):
    (APP_DIR / "cache").mkdir(parents=True, exist_ok=True)
    os.environ["ESCPOS_CAPABILITIES_PICKLE_DIR"] = str(APP_DIR / "cache")
# Inside the app, user messages point to the app's buttons, not to command-line options.
EMBEDDED: Final[bool] = bool(os.environ.get("ODOO_EPOS_BRIDGE_HOME"))
CONFIG_PATH: Final[Path] = APP_DIR / "config.json"
STATE_PATH: Final[Path] = APP_DIR / "state.json"

EPOS_NS: Final[str] = "http://www.epson-pos.com/schemas/2011/03/epos-print"
SOAP_NS: Final[str] = "http://schemas.xmlsoap.org/soap/envelope/"
EPSON_VENDOR_ID: Final[int] = 0x04B8
MAX_BODY_BYTES: Final[int] = 8 * 1024 * 1024   # even the biggest receipt is far below this
# Far above Odoo's longest receipt (about 600 x 12000 px, one image and one cut), but a fake request cannot use up
# memory or paper.
MAX_IMAGE_WIDTH: Final[int] = 4096
MAX_IMAGE_PIXELS: Final[int] = 24_000_000
MAX_IMAGES_PER_REQUEST: Final[int] = 10
MAX_ACTIONS_PER_REQUEST: Final[int] = 50
_DTD_RE: Final = re.compile(rb"<!\s*(doctype|entity)", re.IGNORECASE)
# Name constraints of the local CA: no public addresses, so a stolen CA key cannot fake an internet site.
LOCAL_NETWORKS: Final[tuple[str, ...]] = (
    "127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16",
    "169.254.0.0/16", "100.64.0.0/10", "::1/128", "fc00::/7", "fe80::/10")
LOCAL_DNS_SUFFIXES: Final[tuple[str, ...]] = ("localhost", "local")
CALIBRATION_HEIGHT_DOTS: Final[int] = 200        # height of the --calibrate box, in dot rows
ESC_U_ON: Final[bytes] = b"\x1bU\x01"          # ESC U 1: one-way printing (Epson ESC/POS)
ESC_U_OFF: Final[bytes] = b"\x1bU\x00"         # ESC U 0: two-way printing
DLE_ENQ_CLEAR: Final[bytes] = b"\x10\x05\x02"  # real-time command: clear the printer buffer
ESC_RESET: Final[bytes] = b"\x1b@"             # ESC @: reset the printer to its initial state
FONT_BUILTIN: Final[str] = "built-in"         # text mode font value: the printer's own font, never switched
# Images go out in bands (a multiple of 8 and 24 dot rows), so printing can be stopped halfway.
BAND_ROWS: Final[int] = 48
THRESHOLD_MAX: Final[int] = 240                  # above this, fine specks turn black too

DEFAULT_CONFIG: Final[dict[str, Any]] = {
    "_1_backend": "serial | win32raw | win32gdi | network | file | cups | usb | dummy "
                  "(see connection.py). The button Search printers automatically in tab Small Receipts fills it in.",
    "backend": "win32raw",

    "_2_win32raw": "Name of the Windows printer queue (also \\\\SERVER\\Printer) or CUPS queue. "
                   "See --list-printers. v4/XPS drivers use XPS_PASS automatically.",
    "printer_name": "",

    "_3_serial": "COM port (also Bluetooth and Epson virtual ports). See --list-ports. "
                 "serial_flow: dsrdtr (default) | rtscts | xonxoff | none. "
                 "serial_write_timeout: seconds, 0 = no limit.",
    "serial_device": "COM3",
    "serial_baudrate": 9600,
    "serial_bytesize": 8,
    "serial_parity": "N",
    "serial_stopbits": 1,
    "serial_flow": "dsrdtr",
    "serial_write_timeout": 30,

    "_4_network": "LAN printer: IPv4, IPv6 or host name; usually port 9100. "
                  "printer_timeout = connect timeout (seconds).",
    "printer_host": "192.168.1.100",
    "printer_port": 9100,
    "printer_timeout": 10,

    "_4b_gdi": "win32gdi: image receipts printed through the Windows driver. gdi_width_mm 0 = use "
               "calibration_width_mm, or 72 mm.",
    "gdi_width_mm": 0,

    "_5_usb": "See --list-usb. Hexadecimal values as text.",
    "usb_vendor_id": "0x04b8",
    "usb_product_id": "0x0202",

    "_6_file": "Windows parallel port: LPT1. Linux: /dev/usb/lp0.",
    "file_device": "/dev/usb/lp0",

    "_6b_network_other": "ipp: ipp_url e.g. ipp://192.168.1.50/ipp/print (also ipps://). "
                         "lpr: printer_host + lpr_queue (port lpr_port, 515). usbprint: USB device path "
                         "from the Refresh button (built-in Windows USB printer driver, no queue).",
    "ipp_url": "",
    "lpr_queue": "lp",
    "lpr_port": 515,
    "usbprint": "",

    "_7_server": "443 if Odoo uses https, 80 if http.",
    "_7b_listen": "127.0.0.1 = local mode, enter 127.0.0.1 in Odoo too. "
                  "0.0.0.0 = reachable from other PCs on the LAN.",
    "listen_host": "127.0.0.1",
    "listen_port": 443,
    "use_tls": True,
    "certfile": "cert.pem",
    "keyfile": "key.pem",

    "_8_printer": "TM-U220B: DO NOT change the next three lines.",
    "profile": "TM-U220B",
    "image_impl": "bitImageColumn",
    "high_density_horizontal": True,
    "high_density_vertical": False,

    "_9_size": "print_width_dots 0 = take it from the profile (TM-U220B: 400).",
    "print_width_dots": 0,
    "scale_percent": 100,

    "_9b_calibration": "Fill in from the --calibrate result, in mm (decimal point). "
                     "0 = not calibrated: the print size is not corrected.",
    "calibration_width_mm": 0,
    "calibration_height_mm": 0,

    "_9c_image": "content_full_width true = the receipt is widened to the full print width "
                  "(centred on the paper automatically), only active after calibration. "
                  "threshold_black 1-254: raise it if characters are thin/broken, "
                  "lower it if characters clump. dither true = Floyd-Steinberg dithering instead of the threshold.",
    "content_full_width": True,
    "threshold_black": 160,
    "dither": False,

    "_9d_room": "trim_white true = all white rows above & below the receipt are removed, "
                 "then replaced by room_upper_mm / room_lower_mm. Needs calibration.",
    "trim_white": True,
    "room_upper_mm": 1,
    "room_lower_mm": 1,

    "_9e_cut": "cut_snug true = the paper advances EXACTLY to the knife position and is then "
                  "cut (GS V 66 0), without extra blank space below the receipt. "
                  "false = advance 6 lines first, then cut.",
    "cut_snug": False,

    "_9f_one_direction": "printout_one_direction true = the print head prints in one "
                     "direction only (ESC U 1) while printing the receipt image. According to the "
                     "Epson ESC/POS reference, this lines up the image rows so "
                     "characters have no ghosting. Printing gets slower. false = two-way (faster).",
    "printout_one_direction": True,
    "_9f2_text_one_direction": "text_one_direction true = TEXT receipts printed one-way (ESC U 1); "
                           "default false = two-way (faster). printout_one_direction above is only for images.",
    "text_one_direction": False,

    "_9g_text": "Text mode: characters per line of the printer's built-in font. TM-U220 usually "
                "40 (42 if set by DIP switch). Check it with the button Test text mode "
                "in the app or --test-text: count the digits that fit on one line.",
    "column_text": 40,
    "_9h_font": "Text mode: \"built-in\" = the printer's built-in font (never changed), or "
                "\"A\"/\"B\". column_text_big = number of columns for large lines "
                "(shop name), which use another font. Fill in both from the button Test text mode.",
    "text_font": FONT_BUILTIN,
    "column_text_big": 33,

    "_10_extras": "cashdraw_pin 2 or 5 (also the cash drawer on the large printer). cut_enabled false for TM-U220D.",
    "cashdraw_pin": 2,
    "cut_enabled": True,

    "_10a_double": "Guard against receipts printed twice. 0 = off.",
    "duplicate_window_seconds": 60,
    "purge_stale_buffer": True,

    "_10b_resist_shock": "Recovery when the printer is unplugged or the PC wakes from sleep.",
    "printer_open_retries": 3,
    "printer_open_retry_delay": 1.5,
    "resume_check_interval_seconds": 20,
    "server_restart_attempts": 30,

    "_11_ip": "IP handling and automatic certificate renewal.",
    "auto_cert": True,
    "cert_renew_days_before": 30,
    "cert_check_interval_hours": 12,

    "_12_odoo": "Optional: update the ePos Printer field in Odoo automatically.",
    "odoo_autoupdate": False,
    "odoo_url": "https://<your-database>.odoo.com",
    "odoo_db": "",
    "odoo_username": "",
    "odoo_apikey": "",
    "odoo_pos_config_ids": [],

    "_13_security": "Odoo addresses allowed to print, e.g. [\"https://<your-database>.odoo.com\"]: replace "
                    "<your-database> with your database's name. EMPTY = every request from a browser is REFUSED.",
    # Used only for a NEW config.json; in an existing one an empty list still refuses everything. Placeholders, not
    # addresses: no browser can send such an Origin, so everything is refused until the user types their own.
    "allowed_origins": ["https://<your-testing-database>.odoo.com", "https://<your-database>.odoo.com"],
    "_13b_client": "Only for LAN mode (listen_host 0.0.0.0): IPs/networks of PCs allowed to "
                  "print, e.g. [\"192.168.1.20\", \"192.168.1.0/24\"]. Empty = every PC on the LAN.",
    "allowed_clients": [],
    "require_origin": True,
    "max_drawer_pulses_per_minute": 6,
    "delete_ca_key_after_cert": False,

    "_14_receipt": "receipt_active false = this PC does not print small receipts (tab Small Receipts). Large POS "
                "receipts, dot-matrix documents and laser PDFs do not need it (dotmatrix_active or laser_active is "
                "enough), except a cash drawer "
                "plugged into the small receipt printer (_14b_drawer). Small receipt requests are refused and the "
                "small receipt printer checks are not shown.",
    "receipt_active": True,
    "_14b_drawer": "The open-cash-drawer command from Odoo goes to the printer(s) ticked \"Open the cash "
                 "drawer through this printer\": receipt_drawer (default true) = small receipt printer, needs receipt_active; "
                 "dotmatrix_drawer (default false) = large printer, needs dotmatrix_active, only large ESC/POS printers "
                 "that have a drawer socket. If both are ticked, both are opened.",
    "receipt_drawer": True,

    "_15_dotmatrix": "Large printer: dot-matrix documents from Odoo (invoices, delivery slips, quotations, sales "
                     "and purchase documents) and large POS receipts (e.g. Epson LX-310). The "
                     "layout is set in Odoo; DmPOS only forwards finished pages to the printer. dotmatrix_active "
                     "default true: as long as no printer is chosen, this route is not used. "
                     "dotmatrix_backend: win32raw (Windows queue, default) | win32gdi (through the driver) | "
                     "serial | network | ipp | lpr | usbprint | file | cups. dotmatrix_one_direction true = "
                     "TEXT printed one-way (ESC U 1): slower, for printers whose line starts are not "
                     "straight when printing two-way. dotmatrix_image_one_direction (default true) = the same for IMAGES (logo).",
    "dotmatrix_active": True,
    "dotmatrix_drawer": False,
    "dotmatrix_backend": "win32raw",
    "dotmatrix_printer": "",
    "dotmatrix_serial_device": "COM1",
    "dotmatrix_serial_baudrate": 9600,
    "dotmatrix_serial_bytesize": 8,
    "dotmatrix_serial_parity": "N",
    "dotmatrix_serial_stopbits": 1,
    "dotmatrix_serial_flow": "dsrdtr",
    "dotmatrix_host": "",
    "dotmatrix_port": 9100,
    "dotmatrix_file": "LPT1",
    "dotmatrix_anti_double_seconds": 5,
    "dotmatrix_one_direction": False,
    "_15b_dotmatrix_19": "dotmatrix_emulation: escp (Epson ESC/P, default) | ibm (IBM Proprinter) | "
                         "text (plain text, no bold and no logo). dotmatrix_needle: 9 or 24 (for the logo). "
                         "dotmatrix_ipp_url / dotmatrix_lpr_queue / dotmatrix_usbprint: as above.",
    "dotmatrix_emulation": "escp",
    "dotmatrix_needle": 9,
    "dotmatrix_image_one_direction": True,
    "dotmatrix_ipp_url": "",
    "dotmatrix_lpr_queue": "lp",
    "dotmatrix_lpr_port": 515,
    "dotmatrix_usbprint": "",

    "_16_laser": "Laser / inkjet printer for PDFs from Odoo (buttons Print PO / Print Bill). "
                 "laser_backend: windows (any Windows printer through its driver, default) | ipp "
                 "(laser_ipp_url, a network printer that accepts PDF). laser_active default true: "
                 "as long as no printer is chosen, Odoo prints PDFs through the browser as usual.",
    "laser_active": True,
    "laser_backend": "windows",
    "laser_printer": "",
    "laser_ipp_url": "",
    "laser_anti_double_seconds": 5,

    "log_file": "bridge.log",
    "log_raw_requests": False,
}

log = logging.getLogger("epos-bridge")
_printer_lock = threading.Lock()
_cancel_print = threading.Event()     # asked to stop printing
_printing = threading.Event()         # printing right now
_current_dev: Any = None              # printer device currently open
_needs_reset = threading.Event()      # the printer may be left in the middle of a command
purge_hook: Any = None                # set by the app: cleaner of the Windows print queues


def cancel_printing() -> bool:
    """Stop sending AND clear the printer buffer (data already sent still prints otherwise).
    Requests in the next 3 seconds are dropped too, so queued receipts do not start again."""
    was_printing = _printing.is_set()
    _cancel_print.set()
    _needs_reset.set()
    threading.Timer(3.0, _cancel_print.clear).start()
    log.warning("Printing stopped by the user.")
    return was_printing


def is_printing() -> bool:
    return _printing.is_set()


def _abort_port(dev: Any, notes: list[str]) -> None:
    """Break off the write in progress and throw away the queue in the port driver."""
    port = getattr(dev, "device", None)
    if port is None:
        return
    for method, message in (("cancel_write", "write to the port cancelled"),
                          ("reset_output_buffer", "port output queue cleared"),
                          ("reset_input_buffer", "port input queue cleared")):
        try:
            getattr(port, method)()
            notes.append(message)
        except Exception:
            pass
    try:
        port.close()          # closing the port frees a hanging write
        notes.append("port force-closed")
    except Exception:
        pass


def emergency_stop(cfg: dict[str, Any]) -> list[str]:
    """Emergency button; never waits for the printer lock. Clears all four places data piles up: this program's send
    queue, the COM driver queue, the Windows spooler (purge_hook) and the printer buffer (DLE ENQ 2). Without the last
    two, jobs from other programs or old jobs keep printing after the app is closed."""
    memo: list[str] = []
    _cancel_print.set()
    _needs_reset.set()          # sending was cut off by force: the printer is reset later
    threading.Timer(5.0, _cancel_print.clear).start()

    if _current_dev is not None:
        _abort_port(_current_dev, memo)

    if purge_hook is not None:                     # Windows queues (also from other programs)
        try:
            memo.extend(purge_hook() or [])
        except Exception as exc:
            memo.append(f"Windows queues could not be cleared: {exc}")

    # Opened even when another program prints, to clear the driver queue and send the real-time command.
    try:
        dev = open_printer(cfg)
        try:
            port = getattr(dev, "device", None)
            if port is not None and hasattr(port, "reset_output_buffer"):
                port.reset_output_buffer()
            dev._raw(DLE_ENQ_CLEAR + ESC_RESET)
            memo.append("stop command sent to the printer (printer buffer cleared)")
        finally:
            try:
                dev.close()
            except Exception:
                pass
    except Exception as exc:
        memo.append(f"printer could not be opened for the stop command: {exc}")

    log.warning("EMERGENCY STOP: %s", "; ".join(memo) or "nothing could be done")
    return memo


def print_image_in_bands(dev: Any, img: Any, cfg: dict[str, Any]) -> bool:
    """Send the image band by band (each a complete ESC * command) to check Stop in between; False = cancelled."""
    impl = str(cfg["image_impl"])
    hdh = bool(cfg["high_density_horizontal"])
    hdv = bool(cfg["high_density_vertical"])
    band = max(24, int(cfg.get("height_slice_line", BAND_ROWS)) // 24 * 24)
    for upper in range(0, img.height, band):
        if _cancel_print.is_set():
            return False
        chunks = img.crop((0, upper, img.width, min(upper + band, img.height)))
        dev.image(chunks, impl=impl, high_density_horizontal=hdh, high_density_vertical=hdv)
    return True
_pulse_times: deque[float] = deque()
_pulse_lock = threading.Lock()


def drawer_pulse_allowed(limit_per_minute: int) -> bool:
    """Limit how many times per minute the cash drawer may be opened."""
    if limit_per_minute <= 0:
        return True
    now = time.monotonic()
    with _pulse_lock:
        while _pulse_times and now - _pulse_times[0] > 60.0:
            _pulse_times.popleft()
        if len(_pulse_times) >= limit_per_minute:
            return False
        _pulse_times.append(now)
        return True

OK, BAD, WARN, INFO = "  OK   ", "FAILED ", " CHECK ", "  --   "


# Configuration & log
def write_default_config() -> None:
    CONFIG_PATH.write_text(
        json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False), encoding="utf-8"
    )


# Indonesian key names accepted in config.json, with the key they are read as.
LEGACY_CONFIG_KEYS: Final[dict[str, str]] = {
    "gdi_lebar_mm": "gdi_width_mm",
    "lpr_antrean": "lpr_queue",
    "kalibrasi_lebar_mm": "calibration_width_mm",
    "kalibrasi_tinggi_mm": "calibration_height_mm",
    "isi_penuh_lebar": "content_full_width",
    "ambang_hitam": "threshold_black",
    "trim_putih": "trim_white",
    "ruang_atas_mm": "room_upper_mm",
    "ruang_bawah_mm": "room_lower_mm",
    "potong_pas": "cut_snug",
    "cetak_satu_arah": "printout_one_direction",
    "teks_satu_arah": "text_one_direction",
    "kolom_teks": "column_text",
    "kolom_teks_besar": "column_text_big",
    "nota_aktif": "receipt_active",
    "nota_laci": "receipt_drawer",
    "dotmatrix_aktif": "dotmatrix_active",
    "dotmatrix_laci": "dotmatrix_drawer",
    "dotmatrix_anti_ganda_detik": "dotmatrix_anti_double_seconds",
    "dotmatrix_satu_arah": "dotmatrix_one_direction",
    "dotmatrix_emulasi": "dotmatrix_emulation",
    "dotmatrix_jarum": "dotmatrix_needle",
    "dotmatrix_gambar_satu_arah": "dotmatrix_image_one_direction",
    "dotmatrix_lpr_antrean": "dotmatrix_lpr_queue",
    "laser_aktif": "laser_active",
    "laser_anti_ganda_detik": "laser_anti_double_seconds",
    "teks_font": "text_font",
}
# Indonesian values accepted in config.json, with the value they are read as.
LEGACY_CONFIG_VALUES: Final[dict[str, dict[str, str]]] = {"text_font": {"bawaan": FONT_BUILTIN},
                                                          "dotmatrix_emulation": {"teks": "text"}}


def upgrade_legacy_config(data: dict[str, Any]) -> dict[str, Any]:
    """Give a value saved under an Indonesian key name to its English key, unless that key is already set, and give
    Indonesian values their English spelling."""
    for old, new in LEGACY_CONFIG_KEYS.items():
        if old in data and new not in data:
            data[new] = data[old]
    for key, spelling in LEGACY_CONFIG_VALUES.items():
        value = data.get(key)
        if isinstance(value, str) and value.strip().lower() in spelling:     # the app reads values in any case
            data[key] = spelling[value.strip().lower()]
    return data


def load_config(quiet: bool = False) -> dict[str, Any]:
    if not CONFIG_PATH.exists():
        write_default_config()
        if not quiet:
            print(f"config.json created in {CONFIG_PATH}")
    cfg = dict(DEFAULT_CONFIG)
    try:
        cfg.update(upgrade_legacy_config(json.loads(CONFIG_PATH.read_text(encoding="utf-8"))))
    except json.JSONDecodeError as exc:
        raise SystemExit(
            f"\nconfig.json is damaged at line {exc.lineno}: {exc.msg}\n"
            f"Most common cause: commas. Every line ends with a comma\n"
            f"EXCEPT the last line before the closing curly brace.\n"
            f"To start over: python odoo_epos_bridge.py --make-config\n"
        ) from exc
    return cfg


def normalize_origin(value: str) -> str:
    """Reduce a URL to scheme://host[:port]: a browser Origin never has a path, so ".../POS/1" would never match."""
    import urllib.parse

    raw = str(value).strip()
    if not raw:
        return ""
    if "://" not in raw:                      # "example.odoo.com" -> https
        raw = "https://" + raw
    parsed = urllib.parse.urlparse(raw)
    if not parsed.netloc:
        return raw.rstrip("/")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def is_placeholder_origin(origin: str) -> bool:
    """True for the default placeholders such as https://<your-database>.odoo.com: < and > never occur in a real host."""
    return "<" in origin or ">" in origin


def separate_origins(text: Any) -> list[str]:
    """Text holding one or more addresses separated by commas, semicolons, spaces or new lines."""
    if isinstance(text, (list, tuple)):
        result: list[str] = []
        for t in text:
            result.extend(separate_origins(t))
        return result
    return [b for b in re.split(r"[,;\s]+", str(text or "")) if b]


def normalize_allowed_origins(cfg: dict[str, Any]) -> list[str]:
    """Clean allowed_origins, and log it when something was repaired."""
    cleaned: list[str] = []
    for entry in separate_origins(cfg.get("allowed_origins") or []):
        fixed = normalize_origin(entry)
        if not fixed:
            continue
        if fixed != str(entry).strip():
            log.info("allowed_origins: %r read as %r "
                     "(an Origin never contains a path).", entry, fixed)
        if fixed not in cleaned:
            cleaned.append(fixed)
    return cleaned


def setup_logging(cfg: dict[str, Any]) -> None:
    from logging.handlers import RotatingFileHandler

    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if cfg.get("log_file"):
        # Rotating, so the disk does not fill up after months of running.
        handlers.append(RotatingFileHandler(
            APP_DIR / cfg["log_file"], maxBytes=2_000_000, backupCount=3,
            encoding="utf-8"))
    logging.basicConfig(level=logging.INFO, force=True, handlers=handlers,
                        format="%(asctime)s  %(levelname)-7s %(message)s")


def read_state() -> dict[str, Any]:
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def write_state(state: dict[str, Any]) -> None:
    try:
        STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError as exc:
        log.warning("Could not save state.json: %s", exc)


# Network
def detect_lan_ip() -> str:
    """IP of the network card used to go out. Sends no packet."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(1.0)
            s.connect(("8.8.8.8", 80))
            return str(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            if not str(info[4][0]).startswith("127."):
                return str(info[4][0])
    except OSError:
        pass
    return "127.0.0.1"


def is_loopback_mode(cfg: dict[str, Any]) -> bool:
    """True if the server only listens on this machine itself."""
    return str(cfg.get("listen_host", "")).strip() in ("127.0.0.1", "localhost", "::1")


_lan_ip_cache: dict[str, Any] = {}


def advertised_address(cfg: dict[str, Any]) -> str:
    """Address for the ePos Printer field in Odoo: 127.0.0.1 in loopback mode (a changing LAN IP does not matter),
    else the LAN IP."""
    if is_loopback_mode(cfg):
        return "127.0.0.1"
    now = time.monotonic()
    if now - _lan_ip_cache.get("at", -1e9) > 5.0:
        _lan_ip_cache["ip"], _lan_ip_cache["at"] = detect_lan_ip(), now
    return str(_lan_ip_cache["ip"])


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


# HTTPS certificates  (built in, without mkcert)
def _cert_not_after(cert) -> datetime:
    """Expiry date, compatible across cryptography versions."""
    value = getattr(cert, "not_valid_after_utc", None)
    if value is None:                       # cryptography < 42
        value = cert.not_valid_after.replace(tzinfo=timezone.utc)
    return value


def local_name_constraints():
    """Limit the CA to local addresses (RFC 5280 name constraints). It sits in the Windows Trusted Root, so without
    limits anyone with ca-key.pem could fake any site. The computer name is left out: "BANK" would allow *.bank,
    a real internet domain."""
    from cryptography import x509
    permitted: list[Any] = [x509.DNSName(d) for d in LOCAL_DNS_SUFFIXES]
    permitted += [x509.IPAddress(ipaddress.ip_network(n)) for n in LOCAL_NETWORKS]
    return x509.NameConstraints(permitted_subtrees=permitted, excluded_subtrees=None)


def ca_name_constraints(ca_cert: Any):
    """NameConstraints of the CA, or None if the CA is not constrained."""
    from cryptography import x509
    try:
        return ca_cert.extensions.get_extension_for_class(x509.NameConstraints).value
    except x509.ExtensionNotFound:
        return None


def ca_is_constrained(ca_cert_path: Path) -> bool | None:
    """True/False, or None if there is no CA yet."""
    if not ca_cert_path.exists():
        return None
    from cryptography import x509
    try:
        cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
    except ValueError:
        return None
    return ca_name_constraints(cert) is not None


def ca_thumbprint(ca_cert_path: Path) -> str:
    """SHA-1 thumbprint (certutil format) of the CA certificate."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
    return hashlib.sha1(cert.public_bytes(serialization.Encoding.DER), usedforsecurity=False).hexdigest().upper()


def san_permitted(constraints: Any, san: Any) -> bool:
    """Is one SubjectAltName inside the CA's constraints?"""
    from cryptography import x509
    if constraints is None:
        return True
    subtrees = constraints.permitted_subtrees or []
    if isinstance(san, x509.DNSName):
        name = san.value.lower().rstrip(".")
        return any(isinstance(g, x509.DNSName) and
                   (name == g.value.lower() or name.endswith("." + g.value.lower()))
                   for g in subtrees)
    if isinstance(san, x509.IPAddress):
        return any(isinstance(g, x509.IPAddress) and san.value in g.value for g in subtrees)
    return False


def _build_ca(ca_cert_path: Path, ca_key_path: Path, allow_new: bool = True):
    """Create a local certificate authority, or use the existing one."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    if ca_cert_path.exists() and ca_key_path.exists():
        ca_cert = x509.load_pem_x509_certificate(ca_cert_path.read_bytes())
        ca_key = serialization.load_pem_private_key(ca_key_path.read_bytes(), None)
        # Browsers also refuse server certificates of a CA close to expiry, so such a CA is replaced.
        ca_left = (_cert_not_after(ca_cert) - datetime.now(timezone.utc)).days
        if ca_left > 90 or not allow_new:
            return ca_cert, ca_key, False
        print(f"Old CA has {ca_left} days left, creating a new CA.")

    ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Odoo ePOS Bridge Local CA"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Odoo ePOS Bridge"),
    ])
    now = datetime.now(timezone.utc)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(name).issuer_name(name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(local_name_constraints(), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, key_cert_sign=True, crl_sign=True,
            content_commitment=False, key_encipherment=False,
            data_encipherment=False, key_agreement=False,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    ca_cert_path.write_bytes(ca_cert.public_bytes(serialization.Encoding.PEM))
    ca_key_path.write_bytes(ca_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()))
    return ca_cert, ca_key, True


def make_certificate(cfg: dict[str, Any], ip: str, install: bool = True,
                     allow_new_ca: bool = True) -> bool:
    """Create the server certificate for the current IP. Returns True on success."""
    try:
        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.x509.oid import NameOID
        import ipaddress
    except ImportError:
        print("The 'cryptography' library is not installed.")
        print("Run:  pip install cryptography")
        return False

    ca_cert_path, ca_key_path = APP_DIR / "ca.pem", APP_DIR / "ca-key.pem"
    ca_cert, ca_key, ca_is_new = _build_ca(ca_cert_path, ca_key_path, allow_new_ca)
    if ca_is_new and not install:
        print("New CA created but not installed into Trusted Root yet. " +
              ("Install it in tab Odoo & Security." if EMBEDDED
               else "Run --make-cert as Administrator."))

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sans: list[Any] = [x509.DNSName("localhost")]
    try:                                    # computer name, stable even when the IP changes
        hostname = socket.gethostname()
        for candidate in {hostname, f"{hostname}.local"}:
            if candidate and candidate != "localhost":
                sans.append(x509.DNSName(candidate))
    except OSError:
        pass
    for addr in {ip, "127.0.0.1"}:
        try:
            sans.append(x509.IPAddress(ipaddress.ip_address(addr)))
        except ValueError:
            pass
    constraints = ca_name_constraints(ca_cert)
    if constraints is not None:
        dropped = [s for s in sans if not san_permitted(constraints, s)]
        sans = [s for s in sans if san_permitted(constraints, s)]
        for s in dropped:
            if isinstance(s, x509.IPAddress):
                log.warning("IP %s is outside the local network: the certificate is NOT valid for "
                            "that address. Use 127.0.0.1 or a private LAN IP.", s.value)

    now = datetime.now(timezone.utc)
    # The server certificate must not live longer than the CA that vouches for it.
    expires = min(now + timedelta(days=825),
                  _cert_not_after(ca_cert) - timedelta(days=1))
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, ip)]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(expires)
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.ExtendedKeyUsage(
            [x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        # RFC 5280: required in certificates that are not self-signed. Python 3.13+
        # (VERIFY_X509_STRICT) refuses certificates without an Authority Key Identifier.
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_cert.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    (APP_DIR / cfg["certfile"]).write_bytes(
        cert.public_bytes(serialization.Encoding.PEM))
    (APP_DIR / cfg["keyfile"]).write_bytes(key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.TraditionalOpenSSL,
        serialization.NoEncryption()))

    print(f"Certificate created for {ip} "
          f"(valid {(expires - now).days} days).")

    if install and sys.platform == "win32" and (ca_is_new or not read_state().get("ca_installed")):
        print("Installing the CA into the Windows Trusted Root ...")
        res = subprocess.run(
            ["certutil", "-addstore", "-f", "Root", str(ca_cert_path)],
            capture_output=True, text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if res.returncode == 0:
            state = read_state(); state["ca_installed"] = True; write_state(state)
            print("CA installed. Browsers on this computer will trust the bridge.")
        else:
            print("\nFAILED to install the CA. Run Command Prompt as")
            print("Administrator, then repeat this command.")
            print(f"Message: {(res.stderr or res.stdout).strip()[:200]}\n")
            return False
    elif install and sys.platform != "win32":
        print(f"Install {ca_cert_path} as a trusted CA in your browser.")

    if cfg.get("delete_ca_key_after_cert"):
        delete_ca_key(quiet=True)
        print("CA key removed automatically (delete_ca_key_after_cert is on).")
    return True


def delete_ca_key(quiet: bool = False) -> bool:
    """Delete the CA private key: anyone who reads it on the cashier PC can issue trusted certificates for any site."""
    ca_key = APP_DIR / "ca-key.pem"
    if not ca_key.exists():
        if not quiet:
            print("ca-key.pem no longer exists.")
        return True
    try:
        ca_key.write_bytes(b"\x00" * ca_key.stat().st_size)  # overwrite first
        ca_key.unlink()
    except OSError as exc:
        print(f"Could not delete ca-key.pem: {exc}")
        return False
    if not quiet:
        print("ca-key.pem removed. Existing certificates stay valid.")
        print("To create a new certificate later, delete ca.pem as well, then")
        print("run --make-cert (a new CA is created and must be installed again).")
    return True


def replace_ca(cfg: dict[str, Any], ip: str, install: bool = False) -> str | None:
    """Replace the CA (unconstrained, or its key may have leaked) with a local-only one. Returns the thumbprint of the
    replaced CA, so the caller can remove it from the Windows Trusted Root; None if there was no CA."""
    ca_pem = APP_DIR / "ca.pem"
    old = ca_thumbprint(ca_pem) if ca_pem.exists() else None
    delete_ca_key(quiet=True)
    for name in ("ca.pem", cfg["certfile"], cfg["keyfile"]):
        try:
            (APP_DIR / name).unlink()
        except FileNotFoundError:
            pass
    state = read_state()
    state["ca_installed"] = False
    write_state(state)
    if not make_certificate(cfg, ip, install=install):
        raise RuntimeError("the new CA could not be created")
    return old


def cert_days_left(certfile: Path) -> int | None:
    """Days left before the certificate expires. None if unreadable."""
    try:
        data = ssl._ssl._test_decode_cert(str(certfile))  # type: ignore[attr-defined]
        expires = datetime.strptime(data["notAfter"], "%b %d %H:%M:%S %Y %Z")
        expires = expires.replace(tzinfo=timezone.utc)
        return (expires - datetime.now(timezone.utc)).days
    except Exception:
        return None


def cert_needs_renewal(cfg: dict[str, Any], address: str) -> tuple[bool, str]:
    """(needs renewal, reason)."""
    cert = APP_DIR / cfg["certfile"]
    if not cert.exists():
        return True, "no certificate yet"
    if cert_covers(cert, address) is False:
        return True, f"does not cover {address}"
    days = cert_days_left(cert)
    if days is None:
        return False, "remaining lifetime unreadable"
    limit = int(cfg.get("cert_renew_days_before", 30))
    if days <= limit:
        return True, f"{days} days left (threshold {limit})"
    return False, f"{days} days left"


def ca_days_left() -> int | None:
    """Days left of the local CA. None if missing or unreadable."""
    ca = APP_DIR / "ca.pem"
    if not ca.exists():
        return None
    return cert_days_left(ca)


def can_renew_silently() -> bool:
    """Silent renewal needs the CA key and a CA with life left; a new CA must be installed again as Administrator."""
    if not ((APP_DIR / "ca-key.pem").exists() and (APP_DIR / "ca.pem").exists()):
        return False
    left = ca_days_left()
    return left is not None and left > 90


def renew_certificate(cfg: dict[str, Any], address: str, reason: str) -> bool:
    """Renew silently while the CA key exists; otherwise only warn, because a new CA needs Administrator."""
    if can_renew_silently():
        log.warning("Renewing the certificate automatically: %s", reason)
        return make_certificate(cfg, address, install=False, allow_new_ca=False)

    days = cert_days_left(APP_DIR / cfg["certfile"])
    log.warning("=" * 64)
    log.warning("CERTIFICATE NEEDS RENEWAL: %s", reason)
    log.warning("The CA key (ca-key.pem) was removed, so automatic")
    log.warning("renewal is not possible.")
    log.warning("")
    log.warning("Do this BEFORE it expires%s:",
                f" ({days} days left)" if days is not None else "")
    log.warning("  1. Delete ca.pem, cert.pem, key.pem in %s", APP_DIR)
    log.warning("  2. Run --make-cert as Administrator")
    log.warning("=" * 64)
    return False


def cert_covers(certfile: Path, ip: str) -> bool | None:
    """True/False if the SAN is readable, None if it cannot be checked."""
    try:
        data = ssl._ssl._test_decode_cert(str(certfile))  # type: ignore[attr-defined]
        return ip in {v for k, v in data.get("subjectAltName", ()) if k == "IP Address"}
    except Exception:
        return None


def sync_ip(cfg: dict[str, Any]) -> str:
    """Detect the IP; renew the certificate and update Odoo if it changed."""
    ip = detect_lan_ip()
    state = read_state()
    previous = state.get("last_ip")

    if is_loopback_mode(cfg):
        # 127.0.0.1 never changes; only the validity period needs watching.
        if cfg["use_tls"] and cfg["auto_cert"]:
            cert = APP_DIR / cfg["certfile"]
            if not cert.exists():
                make_certificate(cfg, ip, install=True)
            else:
                needed, reason = cert_needs_renewal(cfg, "127.0.0.1")
                if needed:
                    renew_certificate(cfg, "127.0.0.1", reason)
                else:
                    log.info("Certificate: %s", reason)
        if previous and previous != ip:
            log.info("LAN IP changed (%s -> %s), but local mode is on "
                     "so nothing needs updating.", previous, ip)
        state["last_ip"] = ip
        write_state(state)
        return "127.0.0.1"

    if previous and previous != ip:
        log.warning("=" * 64)
        log.warning("IP ADDRESS CHANGED:  %s  ->  %s", previous, ip)
        log.warning("Update the ePos Printer field in Odoo to %s", ip)
        log.warning("=" * 64)

    if cfg["use_tls"] and cfg["auto_cert"]:
        if not (APP_DIR / cfg["certfile"]).exists():
            make_certificate(cfg, ip, install=True)
        else:
            needed, reason = cert_needs_renewal(cfg, ip)
            if needed:
                renew_certificate(cfg, ip, reason)
            else:
                log.info("Certificate: %s", reason)

    if cfg["odoo_autoupdate"] and previous != ip:
        push_ip_to_odoo(cfg, ip)

    state["last_ip"] = ip
    write_state(state)
    return ip


def push_ip_to_odoo(cfg: dict[str, Any], ip: str) -> bool:
    """Write the new IP to pos.config.epson_printer_ip over XML-RPC."""
    import urllib.parse
    import xmlrpc.client

    url = str(cfg["odoo_url"]).rstrip("/")
    parsed = urllib.parse.urlparse(url)
    if parsed.path:                       # drop "/odoo" and other paths
        url = f"{parsed.scheme}://{parsed.netloc}"

    ctx = None
    try:
        import certifi
        ctx = ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass

    def proxy(path: str):
        return (xmlrpc.client.ServerProxy(f"{url}{path}", context=ctx)
                if ctx else xmlrpc.client.ServerProxy(f"{url}{path}"))

    db, user, key = cfg["odoo_db"], cfg["odoo_username"], cfg["odoo_apikey"]
    if not all([url, db, user, key]):
        log.warning("odoo_autoupdate is on but the credentials are incomplete.")
        return False
    try:
        uid = proxy("/xmlrpc/2/common").authenticate(db, user, key, {})
        if not uid:
            log.error("Odoo login refused. Check the username / API key.")
            return False
        models = proxy("/xmlrpc/2/object")
        ids = list(cfg.get("odoo_pos_config_ids") or []) or models.execute_kw(
            db, uid, key, "pos.config", "search",
            [[["epson_printer_ip", "!=", False]]])
        if not ids:
            log.warning("No pos.config with an active ePos Printer.")
            return False
        models.execute_kw(db, uid, key, "pos.config", "write",
                          [ids, {"epson_printer_ip": ip}])
        log.info("IP %s written to pos.config %s.", ip, ids)
        return True
    except ssl.SSLError as exc:
        log.error("Certificate verification failed while contacting Odoo: %s\n"
                  "Try: pip install --upgrade certifi", exc)
        return False
    except Exception as exc:
        log.error("Could not update Odoo: %s", exc)
        return False


# Printer backends
def being_gdi(cfg: dict[str, Any]) -> bool:
    """Windows printer through its driver: images only, no ESC/POS commands."""
    return str(cfg.get("backend", "")).lower() == "win32gdi"


def open_printer(cfg: dict[str, Any]):
    """escpos printer for the configured backend; it connects on first use (open_printer_with_retry connects at once)."""
    from escpos import printer as esc

    backend = str(cfg["backend"]).lower()
    kw = {"profile": cfg["profile"]} if cfg.get("profile") else {}

    if backend == "win32raw":
        if not esc.Win32Raw.is_usable():
            raise RuntimeError("Backend win32raw needs pywin32. "
                               "Run: pip install pywin32")
        if not cfg["printer_name"]:
            raise RuntimeError("printer_name is still empty in config.json. "
                               "See: python odoo_epos_bridge.py --list-printers")
        return _win32raw_wide(esc)(printer_name=str(cfg["printer_name"]), **kw)

    if backend == "serial":
        if not esc.Serial.is_usable():
            raise RuntimeError("Backend serial needs pyserial. "
                               "Run: pip install pyserial")
        # A busy port is often held by the EPSON TM Virtual Port Assignment Tool: close it.
        limit_write = connection.to_number(cfg.get("serial_write_timeout"), 30, 0)
        flow = connection.control_flow(cfg.get("serial_flow"))
        return connection.tier_serial(esc)(
            devfile=str(cfg["serial_device"]), baudrate=int(cfg["serial_baudrate"]),
            bytesize=int(connection.to_number(cfg.get("serial_bytesize"), 8, 5, 8)),
            parity=str(cfg.get("serial_parity") or "N").upper()[:1],
            stopbits=connection.to_number(cfg.get("serial_stopbits"), 1, 1, 2),
            xonxoff=flow["xonxoff"], dsrdtr=flow["dsrdtr"], rtscts=flow["rtscts"],
            write_timeout=limit_write or None, **kw)

    if backend == "network":
        return connection.tier_network(esc)(
            host=str(cfg["printer_host"]), port=int(cfg["printer_port"]),
            timeout=connection.to_number(cfg.get("printer_timeout"), 10, 1, 120), **kw)

    if backend == "usb":
        if not esc.Usb.is_usable():
            raise RuntimeError("Backend usb needs pyusb and libusb. "
                               "Run: pip install pyusb")
        return esc.Usb(idVendor=int(str(cfg["usb_vendor_id"]), 16),
                       idProduct=int(str(cfg["usb_product_id"]), 16), **kw)

    if backend == "file":
        return esc.File(devfile=str(cfg["file_device"]), **kw)
    if backend == "cups":
        return connection.tier_cups(esc)(str(cfg.get("printer_name") or ""), **kw)
    # One receipt is collected, then sent as one job when closed (like CUPS).
    if backend == "ipp":
        url = str(cfg.get("ipp_url") or "")
        return connection.tier_buffered(esc, lambda data: connection.send_ipp(url, data, f"{APP_NAME} receipt"))(**kw)
    if backend == "lpr":
        host, queue_ = str(cfg.get("printer_host") or ""), str(cfg.get("lpr_queue") or "lp")
        port = int(connection.to_number(cfg.get("lpr_port"), 515, 1, 65535))
        return connection.tier_buffered(esc, lambda data: connection.send_lpr(host, queue_, data, f"{APP_NAME} receipt",
                                                                           port))(**kw)
    if backend == "usbprint":
        path_ = str(cfg.get("usbprint") or "")
        return connection.tier_buffered(esc, lambda data: connection.send_usbprint(path_, data))(**kw)
    if backend == "win32gdi":
        raise RuntimeError("A printer through its driver (win32gdi) only prints image receipts, "
                           "it does not accept ESC/POS commands (text, cash drawer, cut).")
    if backend == "dummy":
        return esc.Dummy(**kw)
    raise ValueError(f"unknown backend: {backend!r}")


_recent_jobs: dict[str, float] = {}
_recent_lock = threading.Lock()


def job_fingerprint(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def remainder_seconds_double(digest: str, window: float) -> int:
    """Seconds until the same receipt may print again; 0 = not a repeat. Guards against Odoo resending after a
    timeout (the TM-U220 is slow) and a lower layer resending after a USB reconnect."""
    if window <= 0:
        return 0
    now = time.monotonic()
    with _recent_lock:
        for key, seen in list(_recent_jobs.items()):
            if now - seen > window:
                del _recent_jobs[key]
        seen = _recent_jobs.get(digest)
    return 0 if seen is None else max(1, math.ceil(window - (now - seen)))


def remember_job(digest: str) -> None:
    """Remember a receipt that printed SUCCESSFULLY. Failed ones are deliberately not remembered."""
    with _recent_lock:
        _recent_jobs[digest] = time.monotonic()
        if len(_recent_jobs) > 64:
            oldest = min(_recent_jobs, key=_recent_jobs.get)  # type: ignore[arg-type]
            del _recent_jobs[oldest]


def purge_stale_buffer(dev, cfg: dict[str, Any]) -> None:
    """Drop bytes left in the serial driver queue by a job cut off halfway (cable unplugged); they would print next."""
    if not cfg.get("purge_stale_buffer", True):
        return
    port = getattr(dev, "device", None)
    if port is None:
        return
    try:
        if hasattr(port, "reset_output_buffer"):
            port.reset_output_buffer()
        if hasattr(port, "reset_input_buffer"):
            port.reset_input_buffer()
    except Exception as exc:
        log.debug("Buffer cleaning skipped: %s", exc)


def prepare_printer(dev: Any) -> None:
    """Reset the printer at the start of every job. A graphics command cut off halfway makes the printer turn all
    following bytes into pages of random characters; DLE ENQ 2 clears the buffer, ESC @ resets the state."""
    try:
        if _needs_reset.is_set():
            dev._raw(DLE_ENQ_CLEAR)
            time.sleep(0.2)
            _needs_reset.clear()
        dev._raw(ESC_RESET)
    except Exception as exc:
        log.debug("Initial printer reset skipped: %s", exc)


def reset_printer(cfg: dict[str, Any]) -> None:
    """Recover a printer that prints random characters, then print a short proof."""
    if being_gdi(cfg):
        raise RuntimeError("Does not apply to a printer through its driver (win32gdi): size and "
                           "font are set by the Windows driver. Use Test print.")
    dev = open_printer_with_retry(cfg)
    try:
        dev._raw(DLE_ENQ_CLEAR)
        time.sleep(0.3)
        dev._raw(ESC_RESET)
        time.sleep(0.2)
        dev._raw(b"RESET OK - ready\n\n")
        if cfg["cut_enabled"]:
            dev.cut()
        _needs_reset.clear()
    finally:
        release_device()
        try:
            dev.close()
        except Exception:
            pass
    print("\nPrinter reset. If 'RESET OK - ready' was printed,")
    print("the printer is back to normal.\n")


def release_device() -> None:
    global _current_dev
    _current_dev = None


def _use_device(dev: Any) -> Any:
    """Remember the device in use so the emergency button can cut it off."""
    global _current_dev
    _current_dev = dev
    return dev


def open_printer_with_retry(cfg: dict[str, Any]):
    """Open the printer with retries: a virtual COM port needs a few seconds to come back after sleep or a replug."""
    attempts = max(1, int(cfg.get("printer_open_retries", 3)))
    delay = float(cfg.get("printer_open_retry_delay", 1.5))
    last: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            dev = open_printer(cfg)
            # escpos opens the port on the first write; reading .device opens it now, so a port not back after
            # sleep is retried here instead of failing in the middle of printing.
            getattr(dev, "device", None)
            return _use_device(dev)
        except Exception as exc:
            last = exc
            if attempt < attempts:
                log.warning("Could not open the printer (attempt %d/%d): %s. "
                            "Trying again in %.1f seconds ...",
                            attempt, attempts, exc, delay)
                time.sleep(delay)
    log.error("The printer could not be opened after %d attempts. "
              "Check the cable, the printer's power and the port in config.json.", attempts)
    raise last if last else RuntimeError("the printer could not be opened")


def printer_width(cfg: dict[str, Any]) -> int:
    configured = int(cfg.get("print_width_dots") or 0)
    if configured > 0:
        return configured
    try:
        from escpos.capabilities import get_profile
        media = get_profile(cfg["profile"]).profile_data.get("media", {})
        return int(media["width"]["pixels"])
    except Exception:
        return 400


# Device lists. python-escpos's PRINTER_ENUM_NAME misses per-user network connections ("\\SERVER\Printer"), so the
# Windows list merges LOCAL | CONNECTIONS (the print dialog list), ENUM_NAME and, with network=True, the shared
# printers of already known servers (3 s each). Names compare without case, like Windows.
SERVER_PRINTER_TIMEOUT_S: Final[float] = 3.0
_PRINTER_OPENED: dict[str, tuple[float, bool]] = {}


def _unique(name_: list[str]) -> list[str]:
    seen_keys: set[str] = set()
    result: list[str] = []
    for n in name_:
        k = (n or "").strip().casefold()
        if k and k not in seen_keys:
            seen_keys.add(k)
            result.append(n.strip())
    return result


def server_since_name(name_: list[str]) -> list[str]:
    """'\\\\SERVER\\EPSON LX-310' -> 'SERVER' (unique, ignoring case)."""
    return _unique([n[2:].split("\\", 1)[0] for n in name_
                  if isinstance(n, str) and n.startswith("\\\\") and "\\" in n[2:]])


def printers_shared_on_server(servers: list[str], timeout: float = SERVER_PRINTER_TIMEOUT_S) -> list[str]:
    """Printers SHARED on these servers, as '\\\\SERVER\\ShareName'."""
    try:
        import win32print
    except ImportError:
        return []
    from concurrent.futures import ThreadPoolExecutor, wait
    shared_flag = getattr(win32print, "PRINTER_ATTRIBUTE_SHARED", 0x8)

    def one_server(srv: str) -> list[str]:
        result = []
        for info in win32print.EnumPrinters(win32print.PRINTER_ENUM_NAME, f"\\\\{srv}", 2):
            share = info.get("pShareName") or ""
            if share and (info.get("Attributes", 0) & shared_flag):
                result.append(f"\\\\{srv}\\{share}")
        return result

    if not servers:
        return []
    pool = ThreadPoolExecutor(max_workers=min(4, len(servers)))
    tasks = [pool.submit(one_server, s) for s in servers]
    finished, _ = wait(tasks, timeout=timeout)
    pool.shutdown(wait=False, cancel_futures=True)
    result: list[str] = []
    for t in finished:
        try:
            result.extend(t.result())
        except Exception:
            pass                                          # server down / no access: skip
    return result


_CACHE_PRINTER = connection.CacheTime(5.0)


def list_printers(network: bool = False, name_extra: list[str] | None = None) -> list[str]:
    """Windows printer queues DmPOS can use; without network cached 5 s, because every print job calls it."""
    if not network:
        return list(_CACHE_PRINTER.fetch("local", lambda: _list_printers(False, None)))
    return _list_printers(True, name_extra)


def _list_printers(network: bool, name_extra: list[str] | None) -> list[str]:
    try:
        import win32print
    except ImportError:
        print("pywin32 is not installed. Run: pip install pywin32")
        return []
    name_: list[str] = []
    for flags, server in ((win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS, None),
                          (win32print.PRINTER_ENUM_NAME, "")):
        try:
            name_.extend(str(i["pPrinterName"]) for i in win32print.EnumPrinters(flags, server, 4))
        except Exception as exc:
            print(f"Could not read the printer list: {exc}")
    if network:
        name_.extend(printers_shared_on_server(server_since_name(name_ + list(name_extra or []))))
    return _unique(name_)


def printer_can_opened(name_: str, save_seconds: float = 30.0) -> bool:
    """Can be opened by Windows even if not in the list (e.g. '\\\\SERVER\\Printer' typed by hand)."""
    if not name_:
        return False
    currently = time.monotonic()
    cached = _PRINTER_OPENED.get(name_.casefold())
    if cached and currently - cached[0] < save_seconds:
        return cached[1]
    try:
        import win32print
        h = win32print.OpenPrinter(name_)
        win32print.ClosePrinter(h)
        ok = True
    except Exception:
        ok = False
    _PRINTER_OPENED[name_.casefold()] = (currently, ok)
    return ok


def printer_available(name_: str) -> bool:
    """In the printer list (ignoring case) or can be opened directly."""
    return (bool(name_) and name_.strip().casefold() in {n.casefold() for n in list_printers()}) \
        or printer_can_opened(name_)


def _win32raw_wide(esc: Any) -> Any:
    """Win32Raw that accepts DmPOS's wider list and names Windows can open: python-escpos refuses printers missing
    from its own PRINTER_ENUM_NAME list, valid network printers included."""
    class Win32RawWide(esc.Win32Raw):                     # type: ignore[misc, valid-type]
        def open(self, job_name: str = f"{APP_NAME} receipt", raise_not_found: bool = True) -> None:
            """Data type per driver: RAW, or XPS_PASS for v4/XPS drivers that silently drop RAW (connection.driver_xps)."""
            import pywintypes
            import win32print
            from escpos.exceptions import DeviceNotFoundError
            if self._device:
                self.close()
            self.job_name = job_name
            try:
                self.printer_name = self.printer_name or win32print.GetDefaultPrinter()
                assert self.printer_name in self.printers, "Incorrect printer name"
                self.device = win32print.OpenPrinter(self.printer_name)
                if self.device:
                    self.current_job = win32print.StartDocPrinter(
                        self.device, 1, (job_name, "", connection.type_data_windows(self.printer_name)))
                    win32print.StartPagePrinter(self.device)
            except (AssertionError, pywintypes.error) as exc:
                self.device = None
                if raise_not_found:
                    raise DeviceNotFoundError(f"Windows printer {self.printer_name} cannot be used:\n{exc}") from None

        @property
        def printers(self) -> dict:
            name_ = list_printers()
            if self.printer_name and self.printer_name.casefold() not in {n.casefold() for n in name_} \
                    and printer_can_opened(self.printer_name):
                name_.append(self.printer_name)
            # names exactly as in the settings, so the check "in self.printers" passes
            result = {n: {} for n in name_}
            for n in name_:
                if self.printer_name and n.casefold() == self.printer_name.casefold():
                    result[self.printer_name] = {}
            return result
    return Win32RawWide


_CACHE_PORT = connection.CacheTime(10.0)


def list_serial_ports() -> list[tuple[str, str]]:
    """pyserial plus the SERIALCOMM registry, which also holds virtual ports pyserial misses (EPSON COM Emulation USB).
    Cached 10 s: the Checks panel calls it every 3 s and one read can take hundreds of ms."""
    return list(_CACHE_PORT.fetch("port", connection.listing_port_serial))


def list_usb_devices() -> list[str]:
    try:
        import usb.core
    except ImportError:
        print("pyusb is not installed. Run: pip install pyusb")
        return []
    out = []
    try:
        for d in usb.core.find(find_all=True) or []:
            tag = " <-- EPSON" if d.idVendor == EPSON_VENDOR_ID else ""
            out.append(f"vendor=0x{d.idVendor:04x} product=0x{d.idProduct:04x}{tag}")
    except Exception as exc:
        print(f"Could not read USB devices: {exc}")
    return out


# Decoding the image from Odoo
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def decode_odoo_image(b64_text: str, width: int, height: int):
    """Odoo raster (1 bit per pixel, MSB first, 1 = black; _encodeRaster in pos_epson_printer) -> PIL 'L' image.
    Some Odoo versions pack rows without padding, the Epson spec pads each row to a byte: both are detected."""
    import numpy as np
    from PIL import Image

    raw = base64.b64decode(b64_text, validate=False)
    check_image_size(width, height, len(raw) * 8)          # defence in depth
    row_bytes = (width + 7) // 8
    padded, contiguous = row_bytes * height, (width * height + 7) // 8
    bits = np.unpackbits(np.frombuffer(raw, dtype=np.uint8))

    def take(n: int):
        return np.pad(bits, (0, max(0, n - bits.size)))[:n]

    if width % 8 == 0 or len(raw) == contiguous:
        mode = "continuous"
        bitmap = take(width * height).reshape(height, width)
    elif len(raw) == padded:
        mode = "row padding"
        bitmap = take(padded * 8).reshape(height, row_bytes * 8)[:, :width]
    else:
        mode = "continuous (estimated)"
        log.warning("Data size %d bytes does not match (%d continuous / %d padded).",
                    len(raw), contiguous, padded)
        bitmap = take(width * height).reshape(height, width)

    log.info("Image %dx%d px, %d bytes, packing %s", width, height, len(raw), mode)
    return Image.fromarray(np.where(bitmap.astype(bool), 0, 255).astype(np.uint8), "L")


def dots_per_mm(cfg: dict[str, Any]) -> tuple[float, float] | None:
    """Dots per mm (horizontal, vertical) from the --calibrate result; None if not calibrated. Dot matrix printers
    print ESC * images with different densities per direction: uncorrected, receipts print narrow and stretched."""
    try:
        w_mm = float(cfg.get("calibration_width_mm") or 0)
        h_mm = float(cfg.get("calibration_height_mm") or 0)
    except (TypeError, ValueError):
        return None
    if w_mm <= 0 or h_mm <= 0:
        return None
    return printer_width(cfg) / w_mm, CALIBRATION_HEIGHT_DOTS / h_mm


def trim_white_rows(img):
    """Cut white rows at top and bottom (CSS padding, Odoo's wrapper), so only room_upper_mm / room_lower_mm set the space."""
    import numpy as np

    arr = np.asarray(img)
    rows = np.flatnonzero((arr < 128).any(axis=1))
    if rows.size == 0:
        return img                        # blank receipt: do not cut it away completely
    top, bottom = int(rows[0]), int(rows[-1]) + 1
    if top == 0 and bottom == img.height:
        return img
    log.info("White rows removed: %d at the top, %d at the bottom",
             top, img.height - bottom)
    return img.crop((0, top, img.width, bottom))


def mm_to_rows(mm: Any, density: tuple[float, float]) -> int:
    """Convert mm to a number of vertical dot rows. Invalid value = 0."""
    try:
        return max(0, round(float(mm) * density[1]))
    except (TypeError, ValueError):
        return 0


def fit_to_printer(img, cfg: dict[str, Any]):
    """Turn an Odoo receipt image into printer dots at its physical size: widened to the print width (without
    calibration only shrunk), height corrected by the calibrated density ratio so it matches the CSS design,
    then a fixed black threshold (sharp text) or dithering."""
    from PIL import Image

    target_w = max(8, int(printer_width(cfg) * int(cfg["scale_percent"]) / 100))
    density = dots_per_mm(cfg)
    trim = bool(cfg.get("trim_white", True))
    if trim:
        img = trim_white_rows(img)

    if density and cfg.get("content_full_width", True):
        sx = target_w / img.width
    elif img.width > target_w:
        sx = target_w / img.width
    else:
        sx = 1.0
    sy = sx * (density[1] / density[0] if density else 1.0)

    size = (max(1, round(img.width * sx)), max(1, round(img.height * sy)))
    if size != img.size:
        img = img.resize(size, Image.LANCZOS)

    if trim and density:
        top = mm_to_rows(cfg.get("room_upper_mm", 1), density)
        bottom = mm_to_rows(cfg.get("room_lower_mm", 1), density)
        if top or bottom:
            canvas = Image.new("L", (img.width, img.height + top + bottom), 255)
            canvas.paste(img, (0, top))
            img = canvas
        size = img.size

    if density:
        log.info("Image -> %dx%d dots, estimated physical size %.1f x %.1f mm",
                 size[0], size[1], size[0] / density[0], size[1] / density[1])
    else:
        log.info("Image -> %dx%d dots (NOT calibrated yet, size not "
                 "corrected. Run --calibrate.)", *size)

    if cfg.get("dither", False):
        return img.convert("1")          # Floyd-Steinberg
    requested = int(cfg.get("threshold_black", 160))
    cut = max(1, min(THRESHOLD_MAX, requested))
    if requested > THRESHOLD_MAX:
        log.warning("threshold_black %d is too high: almost the whole paper would turn black "
                    "(very slow printing and clumped characters). Using %d.", requested, cut)
    return img.point(lambda v: 0 if v < cut else 255, mode="1")


def parse_epos_request(body: bytes) -> list[tuple[str, Any]]:
    """ePOS XML -> actions; ValueError if not sensible. Size checks run before image memory is allocated."""
    if _DTD_RE.search(body):
        raise ValueError("XML contains DOCTYPE/ENTITY; ePOS never uses them")
    root = ET.fromstring(body.decode("utf-8", errors="replace"))
    actions: list[tuple[str, Any]] = []
    images = 0
    for elem in root.iter():
        name = _local(elem.tag)
        if name == "image":
            try:
                w, h = int(elem.get("width", "0")), int(elem.get("height", "0"))
            except ValueError:
                raise ValueError("image size is not a number") from None
            data = (elem.text or "").strip()
            if w > 0 and h > 0 and data:
                check_image_size(w, h, len(data) * 6)      # 1 base64 character = 6 bits
                images += 1
                actions.append(("image", (data, w, h)))
        elif name in ("cut", "pulse"):
            actions.append((name, None))
        if images > MAX_IMAGES_PER_REQUEST or len(actions) > MAX_ACTIONS_PER_REQUEST:
            raise ValueError(f"too many commands in one request "
                             f"(max {MAX_ACTIONS_PER_REQUEST} actions, {MAX_IMAGES_PER_REQUEST} images)")
    return actions


def check_image_size(width: int, height: int, data_bits: int) -> None:
    """Refuse image sizes that are not sensible or do not match the amount of data."""
    if not (0 < width <= MAX_IMAGE_WIDTH and 0 < height and width * height <= MAX_IMAGE_PIXELS):
        raise ValueError(f"image size {width}x{height} outside sensible limits")
    if data_bits < width * height // 2:
        raise ValueError(f"image data ({data_bits} bits) much smaller than "
                         f"its size ({width}x{height})")


def _execute_gdi(actions: list[tuple[str, Any]], cfg: dict[str, Any]) -> None:
    """win32gdi: the driver scales and cuts the image. Drawer pulses are ESC/POS, so they are only logged."""
    name_ = str(cfg.get("printer_name") or "")
    if not name_:
        raise RuntimeError("printer_name is still empty (Windows printer through driver)")
    with _printer_lock:
        _printing.set()
        try:
            for action, arg in actions:
                if _cancel_print.is_set():
                    break
                if action == "image":
                    b64, w, h = arg
                    img = decode_odoo_image(b64, w, h)
                    if cfg.get("trim_white", True):
                        img = trim_white_rows(img)
                    span = connection.width_gdi_mm(cfg)
                    if not connection.printout_image_gdi(name_, img, span, f"{APP_NAME} receipt",
                                                    stopped=_cancel_print.is_set):
                        break
                    log.info("Image receipt sent through the driver \"%s\" (width %.0f mm).", name_, span)
                elif action == "pulse":
                    log.warning("Cash drawer NOT opened: a printer through its driver (win32gdi) cannot "
                                "send drawer pulses. Connect the drawer to an ESC/POS printer.")
        finally:
            _printing.clear()


def execute(actions: list[tuple[str, Any]], cfg: dict[str, Any]) -> None:
    if _cancel_print.is_set():
        log.warning("Print request thrown away: printing was just stopped.")
        return
    if being_gdi(cfg):
        _execute_gdi(actions, cfg)
        return
    with _printer_lock:
        dev = open_printer_with_retry(cfg)
        purge_stale_buffer(dev, cfg)
        prepare_printer(dev)
        _printing.set()
        try:
            for action, arg in actions:
                if _cancel_print.is_set():
                    break
                if action == "image":
                    b64, w, h = arg
                    one_direction = bool(cfg.get("printout_one_direction", True))
                    if one_direction:
                        dev._raw(ESC_U_ON)
                    try:
                        finished = print_image_in_bands(
                            dev, fit_to_printer(decode_odoo_image(b64, w, h), cfg), cfg)
                    finally:
                        if one_direction:
                            dev._raw(ESC_U_OFF)
                    if not finished:
                        break
                    log.info("Image sent to the printer%s.", " (one-way)" if one_direction else "")
                elif action == "cut":
                    if cfg["cut_enabled"] and cfg.get("cut_snug", False):
                        dev.cut(feed=False)   # GS V 66 0: advance exactly to the knife
                        log.info("Snug cut (no extra feed) sent.")
                    elif cfg["cut_enabled"]:
                        dev.cut(); log.info("Paper cut command sent.")
                    else:
                        dev.ln(3); log.info("Cutting disabled, feed only.")
                elif action == "pulse":              # the per-minute limit was already checked by _epos_handler
                    dev.cashdraw(int(cfg["cashdraw_pin"]))
                    log.info("Cash drawer pulse sent (pin %s).", cfg["cashdraw_pin"])
            if _cancel_print.is_set():
                try:
                    dev._raw(DLE_ENQ_CLEAR)
                    dev._raw(ESC_RESET)
                except Exception:
                    pass
                log.warning("Remaining print data thrown away and printer buffer cleared.")
        finally:
            release_device()
            _printing.clear()
            try:
                dev.close()
            except Exception:
                pass

# Text mode: the printer prints with its built-in font (sharper and faster than an image)
# The receipt module sends JSON; the bridge lays out the lines, because only it knows the paper width in characters.

TEXT_MAX_ITEMS: Final[int] = 400
TEXT_FORMAT: Final[int] = 2                 # "dmpos_text"; a request in any other format is refused
TEXT_MAX_FIELD: Final[int] = 300
TEXT_MAX_LINES: Final[int] = 3000
SIZE_TEXT: Final[tuple[str, ...]] = ("normal", "height", "width", "large")
ALIGN_TEXT: Final[tuple[str, ...]] = ("left", "center", "right")
_ESC_ALIGN: Final[dict[str, bytes]] = {"left": b"\x1ba\x00", "center": b"\x1ba\x01",
                                        "right": b"\x1ba\x02"}
# Common punctuation in product names as ASCII, so it does not print as "?" in code page PC437.
_ASCII_SUBSTITUTE: Final = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-",
    "\u2026": "...", "\u2022": "*", "\u00d7": "x", "\u00a0": " ", "\u2212": "-", "\t": " ",
    "\r": " ", "\n": " "})


def sanitize_text(value: Any) -> str:
    """One line of text that is safe for the printer: no control characters, limited length."""
    text = str(value if value is not None else "")[:TEXT_MAX_FIELD].translate(_ASCII_SUBSTITUTE)
    return "".join(ch for ch in text if ch >= " ").strip()


def _style(g: Any, default_align: str = "left") -> dict[str, Any]:
    g = g if isinstance(g, dict) else {}
    size_name = g.get("size") if g.get("size") in SIZE_TEXT else "normal"
    align = g.get("align") if g.get("align") in ALIGN_TEXT else default_align
    return {"size": size_name, "bold": bool(g.get("bold")), "align": align}


def _width(style: dict[str, Any], columns: int) -> int:
    """Double-width characters take two columns."""
    return max(1, columns // 2 if style["size"] in ("width", "large") else columns)


def _wrap(text: str, span: int) -> list[str]:
    import textwrap
    if not text:
        return []
    return textwrap.wrap(text, width=max(1, span), break_long_words=True,
                         break_on_hyphens=True) or [text[:span]]


def _sel(text: str, span: int, align: str) -> str:
    text = text[:span]
    if align == "right":
        return text.rjust(span)
    if align == "center":
        return text.center(span)
    return text.ljust(span)


def _left_right(left_text: str, right_text: str, span: int) -> list[str]:
    """Label aligned left, number aligned right, on one line as wide as the paper."""
    if not right_text:
        return _wrap(left_text, span)
    if len(right_text) >= span:
        return _wrap(left_text, span) + [right_text[-span:]]
    fit = span - len(right_text) - 1
    lines = _wrap(left_text, fit) or [""]
    return lines[:-1] + [lines[-1].ljust(span - len(right_text)) + right_text]


def _title_column(label: str, span: int) -> list[str]:
    """A title like KD_BRG that does not fit is folded at the underscore (KD_ / BRG), not in the middle of a word."""
    if len(label) <= span or "_" not in label:
        return _wrap(label, span)
    i = label.index("_") + 1
    return _wrap(label[:i], span) + _wrap(label[i:], span)


def compose_receipt_text(data: dict[str, Any], columns: int,
                    column_big: int | None = None) -> list[tuple[dict[str, Any], str]]:
    """Receipt data -> (style, line) list, no line wider than the paper. Needs no printer: used by tests and previews."""
    style_all = data.get("style") if isinstance(data.get("style"), dict) else {}
    spacing = style_all.get("space") if isinstance(style_all.get("space"), dict) else {}
    col_style = style_all.get("column") if isinstance(style_all.get("column"), dict) else {}
    out: list[tuple[dict[str, Any], str]] = []

    column_big = column_big or columns

    def g(name_: str, align: str = "left") -> dict[str, Any]:
        return _style(style_all.get(name_), align)

    def L(style: dict[str, Any]) -> int:
        """Line width in characters: large lines use another font."""
        return _width(style, columns if style["size"] == "normal" else column_big)

    def add(style: dict[str, Any], lines: list[str]) -> None:
        for b in lines:
            out.append((style, b[:L(style)]))

    def blank(name_: str) -> None:
        try:
            n = max(0, min(5, int(spacing.get(name_, 0))))
        except (TypeError, ValueError):
            n = 0
        for _ in range(n):
            out.append((_style({}), ""))

    # Letterhead
    letterhead = [sanitize_text(x) for x in (data.get("letterhead") or []) if sanitize_text(x)]
    if letterhead:
        gj = g("letterhead_title", "center")
        add(gj, _wrap(letterhead[0], L(gj)))
        ga = g("letterhead_address", "center")
        for lines in letterhead[1:]:
            add(ga, _wrap(lines, L(ga)))
    blank("afterward_letterhead")
    warning = sanitize_text(data.get("warning"))
    if warning:
        gp = _style({"bold": True, "align": "center"})
        add(gp, _wrap("! " + warning, columns))

    # Item table: number columns are as wide as their longest content; code and name share the rest by their
    # portions. With both hidden, the rest is spread evenly over the number columns.
    gi = g("table_content")
    gh = g("table_title")
    W = min(L(gi), L(gh))
    KEYS = ("code", "name", "qty", "price", "amount")
    TITLE_INITIAL = {"code": "ID", "name": "Name", "qty": "Qty", "price": "Price @", "amount": "Total"}
    title_in = col_style.get("title") if isinstance(col_style.get("title"), dict) else {}
    show_in = col_style.get("show") if isinstance(col_style.get("show"), dict) else {}
    title = {k: (sanitize_text(title_in.get(k))[:20] or TITLE_INITIAL[k]) for k in KEYS}
    visible = [k for k in KEYS if show_in.get(k, True) is not False] or list(KEYS)
    items = [b for b in (data.get("line") or [])[:TEXT_MAX_ITEMS] if isinstance(b, dict)]
    rows = [{k: sanitize_text(b.get(k)) for k in
             ("code", "name", "qty", "price", "amount", "discount", "discountPercent")} for b in items]
    align_column = {k: (col_style.get(k) if col_style.get(k) in ALIGN_TEXT else d) for k, d in
                  (("code", "left"), ("name", "left"), ("qty", "center"),
                   ("price", "right"), ("amount", "right"))}
    numeric = [k for k in visible if k in ("qty", "price", "amount")]
    textual = [k for k in visible if k in ("code", "name")]
    span: dict[str, int] = {}
    for k in numeric:            # numbers are never cut; long titles may be folded
        span[k] = max([len(r[k]) for r in rows] + [min(len(title[k]), 8), 2])
    remaining = W - sum(span.values()) - (len(visible) - 1)
    fit = False
    if textual and remaining >= 4 * len(textual):
        try:
            portion = {"code": max(1.0, float(col_style.get("portion_code", 22))),
                     "name": max(1.0, float(col_style.get("portion_name", 30)))}
        except (TypeError, ValueError):
            portion = {"code": 22.0, "name": 30.0}
        total = sum(portion[k] for k in textual)
        used = 0
        for i, k in enumerate(textual):
            if i == len(textual) - 1:
                span[k] = remaining - used
            else:
                span[k] = max(4, min(remaining - 4, round(remaining * portion[k] / total)))
                used += span[k]
        fit = True
    elif not textual and numeric and remaining >= 0:
        extra, leftover = divmod(remaining, len(numeric))
        for i, k in enumerate(numeric):
            span[k] += extra + (1 if i < leftover else 0)
        fit = True

    if fit:
        def line_table(sel: dict[str, list[str]]) -> list[str]:
            n = max([len(sel[k]) for k in visible] + [1])
            return [" ".join(_sel(sel[k][j] if j < len(sel[k]) else "", span[k], align_column[k])
                             for k in visible).rstrip() for j in range(n)]

        header = {k: _title_column(title[k], span[k]) for k in visible}
        # folded titles are aligned to the bottom line, like in image mode
        header_height = max(len(v) for v in header.values())
        add(gh, line_table({k: [""] * (header_height - len(v)) + v for k, v in header.items()}))
        for r in rows:
            add(gi, line_table({k: (_wrap(r[k], span[k]) if k in ("code", "name") else [r[k]])
                                    for k in visible}))
            if r["discount"]:
                add(g("table_discount"),
                       _left_right(f"  Disc. {r['discountPercent']}".rstrip(), r["discount"], W))
    else:
        # Paper too narrow for all columns: two lines per item.
        for r in rows:
            add(gi, _wrap(" ".join(r[k] for k in ("code", "name") if k in visible and r[k]), W))
            add(gi, _left_right(f"  {r['qty']} x {r['price']}", r["amount"], W))
            if r["discount"]:
                add(gi, _left_right(f"  Disc. {r['discountPercent']}".rstrip(), r["discount"], W))
    blank("before_total")

    # Totals and details
    gt = g("total_goods")
    if sanitize_text(data.get("totalGoods")):
        add(gt, _left_right("Total items bought", sanitize_text(data.get("totalGoods")),
                               L(gt)))
    rule_style = _style({})
    add(rule_style, ["-" * columns])
    for item in (data.get("detail") or [])[:40]:
        if not isinstance(item, dict):
            continue
        kind = item.get("kind")
        if kind == "separator":
            add(rule_style, ["-" * columns])
            continue
        gr = g("total_pay" if kind == "total" else "detail")
        add(gr, _left_right(sanitize_text(item.get("label")), sanitize_text(item.get("value")),
                               L(gr)))
    add(rule_style, ["-" * columns])

    # Closing
    for name_ in ("number", "date", "thanks"):
        content = data.get(name_)
        content = content if isinstance(content, list) else [content]
        lines = [sanitize_text(x) for x in content[:5] if sanitize_text(x)]
        if lines:
            blank(name_)
            gs = g(name_, "center")
            for b in lines:
                add(gs, _wrap(b, L(gs)))
    info = [sanitize_text(x) for x in (data.get("info") or []) if sanitize_text(x)]
    if info:
        blank("info")
        gs = g("info", "center")
        for lines in info:
            add(gs, _wrap(lines, L(gs)))
    memo = [sanitize_text(x) for x in (data.get("note") or []) if sanitize_text(x)]
    if memo:
        blank("note")
        gs = g("note")
        for lines in memo:
            add(gs, _wrap(lines, L(gs)))
    return out[:TEXT_MAX_LINES]


def _style_bytes(style: dict[str, Any], font: str = FONT_BUILTIN) -> bytes:
    """Style commands for one line. ESC ! always also selects the font: on a TM-U220, ESC ! 0 picks the 9x9 font
    (33 columns) instead of the 40-column built-in one. So in mode "built-in" normal lines use ESC E for bold."""
    if font == FONT_BUILTIN and style["size"] == "normal":
        return _ESC_ALIGN[style["align"]] + (b"\x1bE\x01" if style["bold"] else b"\x1bE\x00")
    n = 1 if font == "B" else 0
    if style["bold"]:
        n |= 0x08
    if style["size"] in ("height", "large"):
        n |= 0x10
    if style["size"] in ("width", "large"):
        n |= 0x20
    return _ESC_ALIGN[style["align"]] + b"\x1b!" + bytes([n])


def _mode_font(font: Any) -> str:
    f = str(font or FONT_BUILTIN).strip().upper()
    return f if f in ("A", "B") else FONT_BUILTIN


def receipt_text_bytes(lines: list[tuple[dict[str, Any], str]], font: str = FONT_BUILTIN) -> list[bytes]:
    """ESC/POS bytes per line (for printing and for tests)."""
    font = _mode_font(font)
    output = []
    for style, text in lines:
        # Unicode punctuation is translated at this last point too, whatever the text came from.
        b = _style_bytes(style, font) + text.translate(_ASCII_SUBSTITUTE).encode("cp437", errors="replace") + b"\n"
        if font == FONT_BUILTIN and style["size"] != "normal":
            b += ESC_RESET + b"\x1bt\x00\x1b2"      # back to the printer's built-in font
        output.append(b)
    return output


def _cut(dev: Any, cfg: dict[str, Any]) -> None:
    if cfg["cut_enabled"] and cfg.get("cut_snug", False):
        dev.cut(feed=False)
    elif cfg["cut_enabled"]:
        dev.cut()
    else:
        dev.ln(3)


def parse_text_job(body: bytes) -> dict[str, Any]:
    """Text mode receipt JSON. ValueError if its shape is not sensible."""
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"damaged text receipt JSON: {exc}") from None
    if not isinstance(data, dict) or data.get("dmpos_text") != TEXT_FORMAT:
        raise ValueError(f"not a {APP_NAME} text receipt request in format {TEXT_FORMAT}: update the Odoo module")
    if len(data.get("line") or []) > TEXT_MAX_ITEMS:
        raise ValueError(f"too many items (max {TEXT_MAX_ITEMS})")
    if data.get("logo") is not None:
        data["logo"] = read_logo_receipt(data["logo"])
    return data


LOGO_RECEIPT_MAX: Final[int] = 1200                 # pixels per side of the receipt logo from Odoo


def read_logo_receipt(value: Any) -> dict[str, Any]:
    """Text receipt logo from dm_receipt: {"gray": base64 of w x h gray bytes (0 black, 255 white), "w", "h", "width_mm"}.
    Sent only when DmPOS reports logo_small. ValueError makes Odoo print the receipt as an image."""
    if not isinstance(value, dict):
        raise ValueError("invalid receipt logo")
    w, h, span = value.get("w"), value.get("h"), value.get("width_mm")
    if any(isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= LOGO_RECEIPT_MAX for v in (w, h)):
        raise ValueError("invalid receipt logo size")
    if isinstance(span, bool) or not isinstance(span, (int, float)) or not 5 <= span <= 80:
        raise ValueError("receipt logo width must be 5 to 80 mm")
    text = value.get("gray")
    if not isinstance(text, str) or len(text) > (w * h + 2) // 3 * 4 + 4:
        raise ValueError("invalid receipt logo gray")
    try:
        gray = base64.b64decode(text, validate=True)
    except (ValueError, TypeError):
        raise ValueError("receipt logo gray is not base64") from None
    if len(gray) != w * h:
        raise ValueError("receipt logo gray does not match its size")
    return {"gray": gray, "w": w, "h": h, "width_mm": float(span)}


def image_logo_receipt(logo: dict[str, Any], cfg: dict[str, Any]):
    """Receipt logo -> 1-bit image as wide as the paper, logo centred at width_mm. Uses the calibrated density (dot
    matrix differs per direction), else the profile print width (TM-U220B: 63.4 mm = 400 dots)."""
    from PIL import Image

    width_paper = printer_width(cfg)
    density_ = dots_per_mm(cfg)
    if density_:
        per_mm, ratio = density_[0], density_[1] / density_[0]
    else:
        try:
            from escpos.capabilities import get_profile
            mm = float(get_profile(cfg["profile"]).profile_data["media"]["width"]["mm"])
        except Exception:
            mm = 72.0
        per_mm, ratio = width_paper / mm, 1.0
    w = max(8, min(width_paper, round(logo["width_mm"] * per_mm)))
    h = max(1, round(logo["h"] / logo["w"] * w * ratio))
    image = Image.frombytes("L", (logo["w"], logo["h"]), logo["gray"])
    image = image.resize((w, h), Image.Resampling.LANCZOS).convert("1")
    canvas_ = Image.new("1", (width_paper, h), 1)
    canvas_.paste(image, ((width_paper - w) // 2, 0))
    return canvas_


def execute_text(data: dict[str, Any], cfg: dict[str, Any]) -> bool:
    """Print a text mode receipt. False if cancelled with the Stop button."""
    if _cancel_print.is_set():
        log.warning("Text receipt thrown away: printing was just stopped.")
        return False
    if being_gdi(cfg):
        # ValueError -> answer 400 -> the Odoo module automatically prints the same receipt as an image.
        raise ValueError("a printer through its driver (win32gdi) only prints images; the receipt is printed as "
                         "an image. Choose Image mode in Odoo (small receipt layout) to make it faster.")
    columns = max(20, min(80, int(cfg.get("column_text", 40))))
    font = _mode_font(cfg.get("text_font"))
    big_columns = max(10, min(80, int(cfg.get("column_text_big", 33)))) if font == FONT_BUILTIN else columns
    chunks = receipt_text_bytes(compose_receipt_text(data, columns, big_columns), font)
    logo = image_logo_receipt(data["logo"], cfg) if data.get("logo") else None
    text_one_direction = bool(cfg.get("text_one_direction", False))
    with _printer_lock:
        dev = open_printer_with_retry(cfg)
        purge_stale_buffer(dev, cfg)
        prepare_printer(dev)
        _printing.set()
        finished = True
        try:
            if logo is not None:
                image_one_direction = bool(cfg.get("printout_one_direction", True))   # applies to images
                if image_one_direction:
                    dev._raw(ESC_U_ON)
                try:
                    finished = print_image_in_bands(dev, logo, cfg)
                finally:
                    if image_one_direction:
                        dev._raw(ESC_U_OFF)
            dev._raw(b"\x1bt\x00\x1b2")                     # code page PC437, default line spacing
            if text_one_direction:
                dev._raw(ESC_U_ON)
            for i in range(0, len(chunks), 8):              # 8 lines per send
                if not finished or _cancel_print.is_set():
                    finished = False
                    break
                dev._raw(b"".join(chunks[i:i + 8]))
            if text_one_direction:
                dev._raw(ESC_U_OFF)
            dev._raw(b"\x1b!\x00" + _ESC_ALIGN["left"])
            if finished:
                _cut(dev, cfg)
                log.info("Text receipt printed: %d lines, %d columns.", len(chunks), columns)
            else:
                dev._raw(DLE_ENQ_CLEAR + ESC_RESET)
                log.warning("Text receipt stopped and printer buffer cleared.")
        finally:
            release_device()
            _printing.clear()
            try:
                dev.close()
            except Exception:
                pass
    return finished


def trial_text(cfg: dict[str, Any]) -> None:
    """Width test: each line is as long as the number at its end, so the last unwrapped line gives the column count.
    Both built-in fonts are printed, because their widths differ."""
    if being_gdi(cfg):
        raise RuntimeError("Does not apply to a printer through its driver (win32gdi): size and "
                           "font are set by the Windows driver. Use Test print.")
    def block(font: str) -> bytes:
        select = {"BUILT-IN": b"", "A": b"\x1b!\x00", "B": b"\x1b!\x01"}[font]
        output = [ESC_RESET, select, f"== FONT {font} ==\n".encode()]
        for n in range(28, 49, 2):
            label = f">{n}"
            output.append(("." * (n - len(label)) + label + "\n").encode())
        output.append(b"\n")
        return b"".join(output)

    with _printer_lock:
        dev = open_printer_with_retry(cfg)
        purge_stale_buffer(dev, cfg)
        prepare_printer(dev)
        try:
            dev._raw(b"PAPER WIDTH TEST\nFind the LAST line that does\nnot wrap.\n\n")
            for font in ("BUILT-IN", "A", "B"):
                dev._raw(block(font))
            dev._raw(ESC_RESET)
            _cut(dev, cfg)
        finally:
            release_device()
            try:
                dev.close()
            except Exception:
                pass
    print("\nWidth test printed. In each FONT block, find the LAST line that is still whole")
    print("on one line (nothing left over on the next line). The number at its end =")
    print("the column count of that font. With the font \"built-in\" (recommended):")
    print("  number of block BUILT-IN -> Characters per line")
    print("  number of block A        -> Characters per line (large size)\n")


# Printer status (without printing)
_STATUS_WINDOWS: Final[tuple[tuple[int, str], ...]] = (
    (0x1, "paused"), (0x2, "error"), (0x8, "paper jam"), (0x10, "paper out"),
    (0x40, "paper problem"), (0x80, "offline"), (0x400, "printing"), (0x1000, "not available"),
    (0x40000, "ink/ribbon out"), (0x100000, "user action needed"), (0x400000, "cover open"))


def _status_windows(name_: str) -> list[str]:
    try:
        import win32print
    except ImportError:
        return ["pywin32 missing: the Windows queue status cannot be read"]
    try:
        h = win32print.OpenPrinter(name_)
    except Exception as exc:
        return [f"queue \"{name_}\" CANNOT be opened: {exc}"]
    try:
        info = win32print.GetPrinter(h, 2)
    finally:
        win32print.ClosePrinter(h)
    status, attributes = int(info.get("Status") or 0), int(info.get("Attributes") or 0)
    states = [text for bit, text in _STATUS_WINDOWS if status & bit]
    if attributes & 0x400:
        states.append("offline (Use Printer Offline)")
    out = [f"queue \"{name_}\" exists: driver {info.get('pDriverName')}, port {info.get('pPortName')}",
           "Windows status: " + (", ".join(states) if states else "ready"),
           f"jobs in the queue: {info.get('cJobs', 0)}",
           f"data type: {connection.type_data_windows(name_)}"]
    return out + ["note: USB printers often stay \"ready\" even when switched off; use Test print to be sure"]


def inspect_status(cfg: dict[str, Any]) -> list[str]:
    """Receipt printer state without printing: ESC/POS printers are asked with DLE EOT; queues are read from the system."""
    backend = str(cfg.get("backend", "")).lower()
    if backend in ("win32raw", "win32gdi"):
        return _status_windows(str(cfg.get("printer_name") or ""))
    if backend == "cups":
        name_ = str(cfg.get("printer_name") or "")
        try:
            result = subprocess.run(["lpstat", "-p", name_], capture_output=True, text=True, timeout=5)
            return [(result.stdout or result.stderr).strip() or f"queue {name_} unknown"]
        except (OSError, subprocess.TimeoutExpired) as exc:
            return [f"lpstat could not be run: {exc}"]
    if backend == "file":
        path_ = str(cfg.get("file_device") or "")
        return [f"{path_} {'exists' if connection.exists_device(path_) else 'does NOT exist'}; the status cannot be "
                "read through a device file, use Test print"]
    if not _printer_lock.acquire(timeout=3):
        return ["the printer is printing; try again in a moment"]
    try:
        dev = open_printer(cfg)
        try:
            port = dev.device                                   # opens the connection
            if backend == "network":
                port.settimeout(1.5)
                read_byte = lambda: port.recv(16)                    # noqa: E731
            elif backend == "serial":
                port.timeout = 1.0
                read_byte = lambda: port.read(1)                     # noqa: E731
            else:
                read_byte = dev._read

            def safe_read() -> bytes:
                try:
                    return read_byte() or b""
                except Exception:
                    return b""
            answers = connection.ask_status(dev._raw, safe_read)
        finally:
            try:
                dev.close()
            except Exception:
                pass
        return ["connected to the printer"] + connection.unpack_status(answers)
    except Exception as exc:
        return [f"NOT connected: {exc}"]
    finally:
        _printer_lock.release()


# HTTP server
def epos_response(success: bool, code: str = "") -> bytes:
    return (
        '<?xml version="1.0" encoding="utf-8"?>'
        f'<s:Envelope xmlns:s="{SOAP_NS}"><s:Body>'
        f'<response xmlns="{EPOS_NS}" success="{"true" if success else "false"}" '
        f'code="{code}" status="251" battery="0"/></s:Body></s:Envelope>'
    ).encode()


HEALTH_PAGE = b"""<!doctype html><meta charset="utf-8">
<title>Odoo ePOS Bridge</title>
<body style="font-family:system-ui;max-width:40em;margin:3em auto;line-height:1.6">
<h1>Odoo ePOS Bridge is running</h1>
<p>If this page shows, the server is running <b>and</b> the browser accepts
its certificate. Both requirements for Odoo are met.</p>
<p>Enter this computer's IP address in the <b>ePos Printer</b> field in the
Odoo Point of Sale settings.</p></body>"""


class Handler(BaseHTTPRequestHandler):
    server_version, sys_version = "EPSON-ePOS-Print", ""
    protocol_version = "HTTP/1.1"
    config: dict[str, Any] = {}
    seen_origins: set[str] = set()
    rejected_origins: set[str] = set()      # shown in Checks; allowed only when typed in the app

    def _peer_allowed(self) -> bool:
        """Local mode: only this machine. LAN mode: all PCs, or only allowed_clients when it is filled in."""
        peer = str(self.client_address[0])
        if is_loopback_mode(self.config):
            return peer.startswith("127.") or peer in ("::1", "::ffff:127.0.0.1")
        nets = self.config.get("_allowed_clients_net") or []
        if not nets:
            return True
        try:
            addr = ipaddress.ip_address(peer)
        except ValueError:
            return False
        if addr.version == 6 and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        return any(addr in net for net in nets)

    def _origin_verdict(self) -> tuple[bool, str]:
        """May this request be served? A web page cannot fake the browser's Origin header, so this allow-list really
        stops other sites from printing or opening the cash drawer."""
        origin = normalize_origin(self.headers.get("Origin") or "")
        allowed = self.config.get("_allowed_origins_clean") or []

        if origin and len(Handler.seen_origins) < 32:
            Handler.seen_origins.add(origin)

        if not self._peer_allowed():
            return False, origin
        if origin and origin in allowed:
            return True, origin
        if not origin and not self.config.get("require_origin", True):
            return True, origin
        # An empty list refuses: otherwise any website open on the cashier PC could print and open the drawer.
        if origin and len(Handler.rejected_origins) < 16:
            Handler.rejected_origins.add(origin)
        return False, origin

    def _cors(self, origin: str = "") -> None:
        allowed = self.config.get("_allowed_origins_clean") or []
        if origin and origin in allowed:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Max-Age", "86400")

    def _send(self, status: int, body: bytes, ctype: str,
              origin: str = "") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self._cors(origin)
        self.end_headers()
        self.wfile.write(body)

    timeout = 30            # idle connections are closed instead of hanging

    def setup(self) -> None:
        """TLS handshake in this connection's own thread with a timeout; in accept() one silent client froze the bridge."""
        super().setup()                          # sets self.timeout on the socket
        self._tls_failed = False
        if isinstance(self.connection, ssl.SSLSocket):
            try:
                self.connection.settimeout(10)
                self.connection.do_handshake()
                self.connection.settimeout(self.timeout)
            except (ssl.SSLError, OSError):
                self._tls_failed = True
                self.close_connection = True

    def handle(self) -> None:
        if not getattr(self, "_tls_failed", False):
            super().handle()

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError, ssl.SSLError, TimeoutError):
            self.close_connection = True    # client disconnected: not a server error

    def log_message(self, fmt: str, *args: Any) -> None:
        log.debug("%s - %s", self.address_string(), fmt % args)

    def do_OPTIONS(self) -> None:
        ok, origin = self._origin_verdict()
        self.send_response(204 if ok else 403)
        if ok:
            self._cors(origin)
        self.send_header("Content-Length", "0"); self.end_headers()

    def do_GET(self) -> None:
        if not self._peer_allowed():
            self.send_response(403); self.send_header("Content-Length", "0")
            self.end_headers(); return
        self._send(200, HEALTH_PAGE, "text/html; charset=utf-8")

    def do_HEAD(self) -> None:
        self.send_response(200 if self._peer_allowed() else 403)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_PUT(self) -> None: self._reject_method()
    def do_DELETE(self) -> None: self._reject_method()
    def do_PATCH(self) -> None: self._reject_method()

    def _reject_method(self) -> None:
        self.send_response(405); self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self) -> None:
        ok, origin = self._origin_verdict()
        path_ = self.path.split("?", 1)[0]
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length < 0:      # read(-1) would read until the client closes, past every limit
            log.warning("REFUSED: negative Content-Length.")
            self.close_connection = True
            self.send_response(400); self.send_header("Content-Length", "0")
            self.end_headers(); return
        limit_bytes = laser.MAX_PDF if path_ == laser.PATH else MAX_BODY_BYTES     # a PDF may be larger than a receipt
        if length > limit_bytes:
            log.warning("REFUSED: request body of %d bytes exceeds the limit of %d.",
                        length, limit_bytes)
            self.close_connection = True
            self.send_response(413); self.send_header("Content-Length", "0")
            self.end_headers(); return
        # A large body of a refused request is not read; a small one is, so the 403 reaches the browser instead of a
        # broken connection.
        body = self.rfile.read(length) if length and (ok or length <= 65536) else b""

        if not ok:
            self.close_connection = True
            if not self._peer_allowed():
                log.warning("REFUSED: request from %s not allowed.",
                            self.client_address[0])
            elif not [o for o in self.config.get("_allowed_origins_clean") or [] if not is_placeholder_origin(o)]:
                log.warning("REFUSED: allowed_origins is still EMPTY or only holds the placeholders "
                            "<your-database>, so every request is refused. If %r is your Odoo address, "
                            "add it to allowed_origins.", origin or "(no Origin)")
            else:
                log.warning("REFUSED: request from origin %r is not in "
                            "allowed_origins.", origin or "(no Origin)")
            self.send_response(403)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        log.info("POST %s (%d bytes) from %s, origin %s", self.path, len(body),
                 self.client_address[0], origin or "(no Origin)")
        if ask_capability(body):                       # on any path; prints nothing
            self._send(200, json.dumps({"success": True, "version": APP_VERSION,
                                        "capabilities": capabilities(self.config)}).encode(), "application/json", origin)
            return
        # The path picks the printer, each with its own Enable tick: /dmpos/dotmatrix = large, /dmpos/laser = laser,
        # any other (ePOS service.cgi) = small receipts; drawer commands go to the ticked printer(s) (_epos_handler).
        # Separate printer locks let small and large receipts print at the same time.
        if path_ == DOTMATRIX_PATH:                     # dot matrix invoices/delivery notes
            self._handle_dotmatrix(body, origin)
            return
        if path_ == laser.PATH:                        # PDF to the laser printer
            self._handle_laser(body, origin)
            return
        if body.lstrip()[:1] != b"{":                  # ePOS from Odoo POS: image receipts and cash drawer
            self._handle_epos(body, origin)
            return
        if not self.config.get("receipt_active", True):   # text mode receipt from module dm_receipt
            _reject_receipt_small(self, origin, text=True)
            return
        if self.config.get("log_raw_requests"):
            (APP_DIR / "last_request.xml").write_bytes(body)
        self._handle_text(body, origin)


_ssl_context: ssl.SSLContext | None = None


def _text_handler(self: Handler, body: bytes, origin: str) -> None:
    """Text mode receipt, answered {"success": bool}. A repeat just printed gets {"success": true, "double": true,
    "remainder_seconds": n}: success stays true because a dm_receipt that does not read "double" reprints a false one
    as an image."""
    try:
        data = parse_text_job(body)
        window = float(self.config.get("duplicate_window_seconds", 0) or 0)
        digest = job_fingerprint(body)
        remaining = remainder_seconds_double(digest, window)
        if remaining:
            log.warning("SKIPPED: an identical text receipt was just printed (last %.0f seconds); it may be printed "
                        "again in %d seconds.", window, remaining)
            self._send(200, json.dumps({"success": True, "double": True, "remainder_seconds": remaining}).encode(),
                       "application/json", origin)
            return
        ok = execute_text(data, self.config)
        if ok:
            remember_job(digest)
        self._send(200, json.dumps({"success": bool(ok)}).encode(), "application/json", origin)
    except ValueError as exc:
        log.warning("Text receipt refused: %s", exc)
        self._send(400, json.dumps({"success": False, "error": str(exc)}).encode(),
                   "application/json", origin)
    except Exception:
        log.error("Could not print the text receipt:\n%s", traceback.format_exc())
        self._send(200, json.dumps({"success": False, "error": "printer"}).encode(),
                   "application/json", origin)


Handler._handle_text = _text_handler

# ePOS code "<code>_<seconds>" for a skipped repeat image receipt; dm_receipt (static/src/js/duplicate.js) turns
# Odoo's "Printing failed" into a clear message. Keep both the same.
CODE_RECEIPT_DOUBLE: Final[str] = "DMPOS_RECEIPT_DOUBLE"


def _reject_receipt_small(self: Handler, origin: str, text: bool) -> None:
    log.warning("REFUSED: small receipt request, but small receipt printing is not enabled on this PC "
                "(tab Small Receipts, tick \"Enable small receipt printing on this PC\").")
    if text:
        self._send(200, json.dumps({"success": False, "error": "receipt_inactive"}).encode(), "application/json", origin)
    else:
        self._send(200, epos_response(False, "DeviceNotFound"), "text/xml; charset=utf-8", origin)


def _epos_handler(self: Handler, body: bytes, origin: str) -> None:
    """ePOS XML from Odoo POS: <image>/<cut> go to the small receipt printer, <pulse> (sent separately) to the printer(s)
    ticked for the cash drawer. Odoo shows a failed receipt answer as "Printing failed" and ignores drawer answers."""
    cfg = self.config

    def reply(ok: bool, answer_code: str = "") -> None:
        self._send(200, epos_response(ok, answer_code), "text/xml; charset=utf-8", origin)

    receipts_on = bool(cfg.get("receipt_active", True))
    try:
        actions = parse_epos_request(body)
    except Exception:
        if not receipts_on:
            _reject_receipt_small(self, origin, text=False)
        else:
            log.error("Could not process the request:\n%s", traceback.format_exc())
            reply(False, "DeviceNotFound")
        return
    drawer = [a for a in actions if a[0] == "pulse"]
    printout = [a for a in actions if a[0] != "pulse"]
    if not receipts_on and (printout or not drawer):
        _reject_receipt_small(self, origin, text=False)
        return
    if cfg.get("log_raw_requests"):
        (APP_DIR / "last_request.xml").write_bytes(body)
    if not actions:
        log.warning("No recognised action.")
        reply(True)
        return

    # Only receipts are guarded against repeats: a cashier sometimes opens the drawer twice on purpose.
    exists_receipt = any(a == "image" for a, _ in printout)
    window = float(cfg.get("duplicate_window_seconds", 0) or 0)
    digest = job_fingerprint(body) if exists_receipt else ""
    remaining = remainder_seconds_double(digest, window) if exists_receipt else 0
    if remaining:
        log.warning("SKIPPED: a receipt with identical content was just printed (within the last %.0f seconds). "
                    "Treated as a resend, not a new receipt; it may be printed again in %d seconds.", window, remaining)
        reply(False, f"{CODE_RECEIPT_DOUBLE}_{remaining}")
        return

    limited = bool(drawer) and not drawer_pulse_allowed(int(cfg.get("max_drawer_pulses_per_minute", 0)))
    if limited:
        log.warning("Cash drawer pulse REFUSED: exceeds the limit of %s times per minute.", cfg["max_drawer_pulses_per_minute"])
        drawer = []
    drawer_small = bool(drawer) and receipts_on and bool(cfg.get("receipt_drawer", True))
    drawer_big = bool(drawer) and bool(cfg.get("dotmatrix_active")) and bool(cfg.get("dotmatrix_drawer"))
    if drawer and not (drawer_small or drawer_big):
        log.warning("Cash drawer NOT opened: no enabled printer is ticked \"Open the cash drawer through this "
                    "printer\" (tab Small Receipts / Large Printer).")
        if not printout:
            reply(False, "DeviceNotFound")
            return

    succeeded: list[bool] = []                  # receipt: result of the small printer; drawer only: success if one opened
    action_small = printout + (drawer if drawer_small else [])
    if action_small:
        try:
            execute(action_small, cfg)
            if exists_receipt:
                remember_job(digest)     # remembered only after success
            succeeded.append(True)
        except Exception:
            log.error("Could not process the request:\n%s", traceback.format_exc())
            succeeded.append(False)
    if drawer_big:
        try:
            dotmatrix.open_drawer(cfg)
            log.info("Cash drawer pulse sent through the large printer (pin %s).", cfg.get("cashdraw_pin", 2))
            succeeded.append(True)
        except Exception as exc:
            log.error("Cash drawer through the large printer did not open: %s", exc)
            succeeded.append(False)
    ok = succeeded[0] if printout else (limited or any(succeeded))   # a rate-limited drawer still answers success
    reply(ok, "" if ok else "DeviceNotFound")


Handler._handle_epos = _epos_handler

DOTMATRIX_PATH: Final[str] = "/dmpos/dotmatrix"
dotmatrix.listing_printer = lambda: list_printers()
dotmatrix.printer_can_opened = printer_can_opened


def _dotmatrix_handler(self: Handler, body: bytes, origin: str) -> None:
    """Finished dot matrix pages from Odoo; JSON {"success", "page", "double", "error"}. Its lock, queue and device
    are separate from the receipt printer."""
    def reply(status: int, content: dict[str, Any]) -> None:
        self._send(status, json.dumps(content).encode(), "application/json", origin)

    try:
        doc = dotmatrix.read_request(body)
        result = dotmatrix.print_job(doc, self.config)
        if result["double"]:
            log.warning("SKIPPED: identical %s was just sent (double click).", doc["title"])
        else:
            log.info("Dot matrix: %s sent to \"%s\" (%d pages).", doc["title"],
                     dotmatrix.target(self.config)[1], result["page"])
        reply(200, {"success": True, "page": result["page"], "double": result["double"]})
    except PermissionError as exc:
        log.warning("Dot matrix refused: %s", exc)
        reply(409, {"success": False, "error": str(exc)})
    except ValueError as exc:
        log.warning("Dot matrix refused: %s", exc)
        reply(400, {"success": False, "error": str(exc)})
    except Exception as exc:
        log.error("Could not print dot matrix:\n%s", traceback.format_exc())
        reply(500, {"success": False, "error": f"printer: {exc}"})


Handler._handle_dotmatrix = _dotmatrix_handler


# Capabilities: the Odoo modules ask before sending a logo or a laser PDF. A DmPOS that does not know the question
# refuses it without printing, and Odoo then prints without logo, or the PDF through the browser.


def ask_capability(body: bytes) -> bool:
    """A small {"ask": "capabilities", ...} (max. 512 bytes)."""
    if len(body) > 512 or body.lstrip()[:1] != b"{":
        return False
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return False
    return isinstance(data, dict) and data.get("ask") == "capabilities"


def capabilities(cfg: dict[str, Any]) -> dict[str, bool]:
    """From the settings only, without touching the printer: logo_big = large printer on and its language prints
    images; logo_small = small receipts on and not through a driver; laser = laser printer on and ready."""
    return {"logo_big": bool(cfg.get("dotmatrix_active")) and dotmatrix.can_logo(cfg),
            "logo_small": bool(cfg.get("receipt_active", True)) and not being_gdi(cfg),
            "laser": laser.ready(cfg)}


def _laser_handler(self: Handler, body: bytes, origin: str) -> None:
    """PDF from Odoo to the laser printer. JSON answer {"success", "printer", "page", "double", "error"}."""
    def reply(status: int, content: dict[str, Any]) -> None:
        self._send(status, json.dumps(content).encode(), "application/json", origin)

    try:
        pdf = laser.read_pdf(body)
        title = laser.title_since(self.path)
        result = laser.print_job(pdf, title, self.config)
        if result["double"]:
            log.warning("SKIPPED: identical PDF %s was just sent (double click).", title or "")
        else:
            log.info("Laser: %s sent to \"%s\" (%s pages).", title or "PDF", result["printer"],
                     result["page"] or "?")
        reply(200, {"success": True, **result})
    except PermissionError as exc:
        log.warning("Laser refused: %s", exc)
        reply(409, {"success": False, "error": str(exc)})
    except ValueError as exc:
        log.warning("Laser refused: %s", exc)
        reply(400, {"success": False, "error": str(exc)})
    except Exception as exc:
        log.error("Could not print to the laser printer:\n%s", traceback.format_exc())
        reply(500, {"success": False, "error": f"printer: {exc}"})


Handler._handle_laser = _laser_handler


def trial_dotmatrix(cfg: dict[str, Any]) -> None:
    """Print the ruler test page (button Print test page in tab Large Printer)."""
    trial_cfg = dict(cfg)
    trial_cfg["dotmatrix_anti_double_seconds"] = 0
    dotmatrix.print_job(dotmatrix.page_trial(cfg), trial_cfg)
    log.info("Dot matrix test page sent to \"%s\".", dotmatrix.target(cfg)[1])


def reload_ssl_certificate(cfg: dict[str, Any]) -> None:
    """Load a new certificate into the running server."""
    if _ssl_context is None:
        return
    try:
        _ssl_context.load_cert_chain(certfile=str(APP_DIR / cfg["certfile"]),
                                     keyfile=str(APP_DIR / cfg["keyfile"]))
        log.info("New certificate loaded. The next connections use it.")
    except Exception as exc:
        log.error("Could not load the new certificate: %s", exc)


def start_cert_watchdog(cfg: dict[str, Any]) -> None:
    """Check the remaining lifetime of the certificate regularly while the server runs."""
    hours = float(cfg.get("cert_check_interval_hours", 12) or 12)
    if hours <= 0 or not cfg["use_tls"] or not cfg["auto_cert"]:
        return

    def loop() -> None:
        while True:
            threading.Event().wait(hours * 3600)
            try:
                address = advertised_address(cfg)
                needed, reason = cert_needs_renewal(cfg, address)
                if needed and renew_certificate(cfg, address, reason):
                    reload_ssl_certificate(cfg)
            except Exception:
                log.error("Certificate check failed:\n%s",
                          traceback.format_exc())

    threading.Thread(target=loop, daemon=True,
                     name="cert-watchdog").start()
    log.info("Certificate watchdog on, checking every %g hours.", hours)


_restart_requested = threading.Event()


def server_is_healthy(cfg: dict[str, Any]) -> bool:
    """Try to connect to our own socket to make sure it is still alive."""
    host = "127.0.0.1" if is_loopback_mode(cfg) else "127.0.0.1"
    try:
        with socket.create_connection((host, int(cfg["listen_port"])), timeout=3):
            return True
    except OSError:
        return False


def printer_is_reachable(cfg: dict[str, Any]) -> bool:
    """Check that the printer device exists without printing anything."""
    backend = str(cfg["backend"]).lower()
    if backend == "serial":
        dev = str(cfg["serial_device"]).upper()
        return dev in [d.upper() for d, _ in list_serial_ports()]
    if backend in ("win32raw", "win32gdi"):
        return printer_available(str(cfg["printer_name"]))
    if backend == "network":
        try:
            with socket.create_connection(
                    (connection.sanitize_host(cfg["printer_host"]), int(cfg["printer_port"])), timeout=3):
                return True
        except OSError:
            return False
    if backend == "file":
        return connection.exists_device(str(cfg.get("file_device") or ""))
    if backend == "cups":
        return str(cfg.get("printer_name") or "") in connection.listing_cups()
    return True          # other backends: cannot be checked cheaply


def start_resume_watchdog(cfg: dict[str, Any]) -> None:
    """After sleep (a wall-clock jump far longer than the interval), check the printer and rebuild a dead server."""
    interval = float(cfg.get("resume_check_interval_seconds", 20) or 20)
    if interval <= 0:
        return

    def loop() -> None:
        last = time.time()
        while True:
            time.sleep(interval)
            now = time.time()
            gap = now - last
            last = now
            if gap < interval * 3:          # normal pause
                continue

            log.warning("The PC seems to have just woken from sleep "
                        "(gap of %.0f seconds). Checking again ...", gap)
            if not printer_is_reachable(cfg):
                log.warning("The printer is not visible again yet. The first receipt "
                            "may fail, then it recovers by itself.")
            else:
                log.info("The printer is visible again.")

            if server_is_healthy(cfg):
                log.info("Server socket healthy.")
            else:
                log.error("Server socket dead after resume. Rebuilding ...")
                _restart_requested.set()
                if _httpd is not None:
                    try:
                        threading.Thread(target=_httpd.shutdown, daemon=True).start()
                    except Exception:
                        pass

    threading.Thread(target=loop, daemon=True, name="resume-watchdog").start()
    log.info("Sleep/resume watchdog on, checking every %g seconds.", interval)


_httpd: ThreadingHTTPServer | None = None


def rebuild_server(cfg: dict[str, Any]) -> ThreadingHTTPServer | None:
    """Rebuild the server, patiently waiting for the system to release the port."""
    attempts = max(1, int(cfg.get("server_restart_attempts", 30)))
    for attempt in range(1, attempts + 1):
        try:
            return build_server(cfg)
        except SystemExit as exc:
            log.warning("Cannot rebuild yet (attempt %d/%d): %s",
                        attempt, attempts, str(exc).strip().splitlines()[0]
                        if str(exc).strip() else exc)
        except Exception as exc:
            log.warning("Cannot rebuild yet (attempt %d/%d): %s",
                        attempt, attempts, exc)
        time.sleep(2.0)
    log.error("Could not rebuild the server after %d attempts.", attempts)
    return None


def serve_resilient(httpd: ThreadingHTTPServer, cfg: dict[str, Any]) -> None:
    """Serve, rebuilding the server when its socket breaks; one OSError after resume would stop printing silently."""
    global _httpd
    _httpd = httpd
    while True:
        try:
            httpd.serve_forever(poll_interval=0.5)
        except KeyboardInterrupt:
            raise
        except OSError as exc:
            log.error("Server socket problem: %s", exc)
            _restart_requested.set()
        except Exception:
            log.error("Unexpected error in the server:\n%s",
                      traceback.format_exc())
            _restart_requested.set()

        if not _restart_requested.is_set():
            return                       # ordinary shutdown(), exit normally

        _restart_requested.clear()
        try:
            httpd.server_close()
        except Exception:
            pass
        rebuilt = rebuild_server(cfg)
        if rebuilt is None:
            return
        httpd = rebuilt
        _httpd = httpd
        log.info("Server rebuilt and ready again.")


def parse_client_networks(cfg: dict[str, Any]) -> list[Any]:
    """allowed_clients -> list of ip_network. Invalid entries are skipped with a warning."""
    nets = []
    for entry in cfg.get("allowed_clients") or []:
        try:
            nets.append(ipaddress.ip_network(str(entry).strip(), strict=False))
        except ValueError:
            log.warning("allowed_clients: %r is not a valid IP/network, skipped.", entry)
    return nets


def build_server(cfg: dict[str, Any]) -> ThreadingHTTPServer:
    cfg["_allowed_origins_clean"] = normalize_allowed_origins(cfg)
    cfg["_allowed_clients_net"] = parse_client_networks(cfg)
    Handler.config = cfg
    port = int(cfg["listen_port"])
    if not port_is_free(port):
        raise SystemExit(
            f"\nPort {port} is already used by another program.\n"
            f"Most common suspects: Odoo Virtual IoT, IIS, Skype, or\n"
            f"this bridge already running in another window.\n"
            f"Check with:  netstat -ano | findstr :{port}\n")
    try:
        httpd = ThreadingHTTPServer((cfg["listen_host"], port), Handler)
    except OSError as exc:
        # port_is_free() can pass on Windows (SO_REUSEADDR binds 0.0.0.0 while another program holds 127.0.0.1:port);
        # then the real bind fails: 10048 (in use) or 10013 (exclusive use, reserved Hyper-V/WSL/Docker range, antivirus).
        answer_code = getattr(exc, "winerror", None) or exc.errno
        if answer_code in (10048, 10013, errno.EADDRINUSE, errno.EACCES):
            raise SystemExit(
                f"\nPort {port} is already used by another program or blocked by Windows ({exc}).\n"
                f"Check with:  netstat -ano | findstr :{port}\n"
                f"Reserved Windows ports:  netsh interface ipv4 show excludedportrange protocol=tcp\n"
                f"If nothing uses it, check the antivirus/firewall that blocks Python/{APP_NAME}.\n"
            ) from None
        raise
    if cfg["use_tls"]:
        cert, key = APP_DIR / cfg["certfile"], APP_DIR / cfg["keyfile"]
        if not cert.exists() or not key.exists():
            raise SystemExit(
                f"\nCertificate not found in {APP_DIR}\n"
                f"Create it with:  python odoo_epos_bridge.py --make-cert\n"
                f"Or set \"use_tls\": false if your Odoo is http://\n")
        global _ssl_context
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20:!aNULL:!MD5:!DSS")
        ctx.load_cert_chain(certfile=str(cert), keyfile=str(key))
        _ssl_context = ctx
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True,
                                       do_handshake_on_connect=False)
    return httpd


# Diagnostics
def doctor() -> None:
    print("\n" + "=" * 68)
    print("  SYSTEM CHECK  --  Odoo ePOS Bridge")
    print("=" * 68)
    problems: list[str] = []

    def row(status: str, label: str, detail: str = "") -> None:
        print(f"[{status}] {label}" + (f"   {detail}" if detail else ""))

    print("\n1. Python and libraries")
    v = sys.version_info
    row(OK if v >= (3, 9) else BAD, "Python", f"{v.major}.{v.minor}.{v.micro}")
    for mod, pkg, needed in [("escpos", "python-escpos", True),
                             ("PIL", "pillow", True),
                             ("numpy", "numpy", True),
                             ("cryptography", "cryptography", True),
                             ("certifi", "certifi", False),
                             ("serial", "pyserial", False),
                             ("usb", "pyusb", False),
                             ("win32print", "pywin32", False)]:
        try:
            __import__(mod)
            row(OK, pkg)
        except ImportError:
            row(BAD if needed else INFO, pkg,
                "REQUIRED - pip install " + pkg if needed else "optional")
            if needed:
                problems.append(f"pip install {pkg}")

    print("\n2. Configuration")
    if not CONFIG_PATH.exists():
        row(BAD, "config.json", "missing - DmPOS creates it when it opens (script: --make-config)")
        problems.append("Open DmPOS: it creates config.json "
                        "(script: python odoo_epos_bridge.py --make-config)")
        print("\n" + "=" * 68)
        print("Fix the items above first, then press System check again (script: --doctor).")
        return
    cfg = load_config(quiet=True)
    row(OK, "config.json", "readable, valid format")
    row(INFO, "backend", str(cfg["backend"]))
    row(INFO, "print width", f"{printer_width(cfg)} dots "
                             f"({cfg['scale_percent']}%), profile {cfg['profile']}")
    good_mode = (cfg["image_impl"] == "bitImageColumn"
                 and not cfg["high_density_vertical"])
    density = dots_per_mm(cfg)
    row(OK if density else WARN, "size calibration",
        f"{density[0]:.2f} x {density[1]:.2f} dots/mm" if density
        else "not yet - Print calibration box (tab Small Receipts)")
    row(OK if good_mode else WARN, "image mode",
        "ESC * + LDV, suitable for TM-U220"
        if good_mode else "NOT the TM-U220 mode, printouts may become random characters")

    print("\n3. Printer device")
    backend = str(cfg["backend"]).lower()
    row(INFO, "connection type", connection.NAME_KIND.get(backend, backend))
    if backend in ("win32raw", "win32gdi"):
        names = list_printers()
        if names:
            for n in names:
                row(OK if n == cfg["printer_name"] else INFO, "queue", n)
            if not printer_available(str(cfg["printer_name"])):
                row(BAD, "printer_name", f"{cfg['printer_name']!r} does not exist")
                problems.append("Choose the printer again in tab Small Receipts")
        else:
            row(BAD, "printer queue", "none at all")
            problems.append("Install a printer driver in Windows")
    elif backend == "serial":
        ports = list_serial_ports()
        if ports:
            for dev, desc in ports:
                row(OK if dev == cfg["serial_device"] else INFO, dev, desc)
            if cfg["serial_device"] not in [d for d, _ in ports]:
                row(WARN, "serial_device",
                    f"{cfg['serial_device']!r} not registered - still try "
                    f"Test print (tab Small Receipts), virtual ports are sometimes not seen")
        else:
            row(WARN, "COM port", "none registered")
            print("          Epson virtual ports are sometimes not seen here.")
            print("          If the Port Assignment Tool shows it, still")
            print("          try Test print (tab Small Receipts) before concluding it failed.")
    elif backend == "network":
        host, port = connection.sanitize_host(cfg["printer_host"]), int(cfg["printer_port"])
        try:
            with socket.create_connection((host, port), timeout=3):
                row(OK, "network printer", f"{host}:{port} answering")
        except OSError as exc:
            row(BAD, "network printer", f"{host}:{port} - {exc}")
            problems.append("Check the printer IP and the network cable")
    elif backend == "usb":
        devs = list_usb_devices()
        for d in devs:
            row(OK if "EPSON" in d else INFO, "usb", d)
        if not any("EPSON" in d for d in devs):
            row(WARN, "usb", "no Epson device detected")
    elif backend == "file":
        path_ = str(cfg.get("file_device") or "")
        ok = connection.exists_device(path_)
        row(OK if ok else BAD, "device file", f"{path_} {'exists' if ok else 'does NOT exist'}")
        if not ok:
            problems.append("Check file_device (e.g. LPT1 or /dev/usb/lp0)")
    elif backend == "cups":
        queue_ = connection.listing_cups()
        found = str(cfg.get("printer_name") or "") in queue_
        row(OK if found else BAD, "CUPS queue", f"{cfg.get('printer_name')!r} "
            + ("exists" if found else f"does not exist (existing: {', '.join(queue_) or '-'})"))
    if backend not in ("win32raw", "win32gdi", "cups", "file", "dummy"):
        for text in inspect_status(cfg):
            row(INFO, "status", text)

    print("\n4. Network and certificates")
    ip = detect_lan_ip()
    loopback = is_loopback_mode(cfg)
    row(INFO, "LAN IP of this computer", ip)
    row(OK, "mode", "local - this PC only, immune to IP changes"
        if loopback else "LAN - reachable from other PCs")
    row(OK, "enter in Odoo's ePos Printer field", advertised_address(cfg))
    last = read_state().get("last_ip")
    if last and last != ip and not loopback:
        row(WARN, "IP changed", f"previously {last} - update it in Odoo too")

    port = int(cfg["listen_port"])
    free = port_is_free(port)
    row(OK if free else BAD, f"port {port}",
        "free" if free else "IN USE by another program (Virtual IoT? IIS?)")
    if not free:
        problems.append(f"Free port {port}: netstat -ano | findstr :{port}")

    if cfg["use_tls"]:
        cert, keyf = APP_DIR / cfg["certfile"], APP_DIR / cfg["keyfile"]
        if not cert.exists() or not keyf.exists():
            missing = "cert.pem" if not cert.exists() else "key.pem"
            row(BAD, "certificate", f"{missing} does not exist")
            problems.append("Create & install certificate (tab Odoo & Security)")
        else:
            need = advertised_address(cfg)
            covered = cert_covers(cert, need)
            row(OK if covered else (WARN if covered is None else BAD), "certificate",
                f"covers {need}" if covered else
                ("content unreadable" if covered is None else f"does NOT cover {need}"))
            if covered is False:
                problems.append("Create & install certificate (tab Odoo & Security)")
            days = cert_days_left(cert)
            limit = int(cfg.get("cert_renew_days_before", 30))
            if days is not None:
                row(OK if days > limit else (WARN if days > 0 else BAD),
                    "validity",
                    f"{days} days left" if days > 0 else "ALREADY EXPIRED")
                if days <= limit and not can_renew_silently():
                    problems.append(
                        "Certificate nearly expired and the CA key was removed: "
                        "delete ca.pem/cert.pem/key.pem in the data folder, then "
                        "Create & install certificate (tab Odoo & Security)")
            ca_left = ca_days_left()
            if ca_left is not None:
                row(OK if ca_left > 90 else WARN, "CA validity",
                    f"{ca_left} days left")
            silent = can_renew_silently()
            row(OK if silent else WARN, "automatic renewal",
                "on" if silent else
                ("not possible - ca-key.pem was removed"
                 if not (APP_DIR / "ca-key.pem").exists()
                 else "not possible - CA nearly expired, must be installed again"))
        row(OK if read_state().get("ca_installed") else WARN, "CA in Trusted Root",
            "installed" if read_state().get("ca_installed")
            else "not yet - Create & install certificate (tab Odoo & Security)")
    else:
        row(INFO, "HTTPS", "off (use_tls false)")

    if loopback:
        proxies = [v for k, v in os.environ.items()
                   if k.lower() in ("http_proxy", "https_proxy", "all_proxy")]
        no_proxy = os.environ.get("no_proxy", "") + os.environ.get("NO_PROXY", "")
        if proxies and "127.0.0.1" not in no_proxy and "localhost" not in no_proxy:
            row(WARN, "proxy detected",
                "make sure 127.0.0.1 is excluded from the proxy")

    print("\n5. Security")
    origins = normalize_allowed_origins(cfg)
    if [o for o in origins if not is_placeholder_origin(o)]:
        row(OK, "allowed_origins", ", ".join(origins))
    elif origins:
        row(BAD, "allowed_origins", "only the placeholders " + ", ".join(origins) + " - replace "
                                    "<your-database> with your database's name, Odoo cannot print until then")
        problems.append("Fill in Odoo addresses allowed to print (tab Odoo & Security)")
    else:
        row(BAD, "allowed_origins", "EMPTY - EVERY request from a browser is refused, "
                                    "Odoo cannot print")
        problems.append("Fill in Odoo addresses allowed to print (tab Odoo & Security)")
    row(OK if loopback else WARN, "listen_host", str(cfg["listen_host"]))
    limit = int(cfg.get("max_drawer_pulses_per_minute", 0))
    row(OK if limit > 0 else WARN, "drawer open limit",
        f"{limit} per minute" if limit > 0 else "no limit")
    constrained = ca_is_constrained(APP_DIR / "ca.pem")
    if constrained is not None:
        row(OK if constrained else BAD, "CA constraints",
            "valid for local addresses only" if constrained
            else "NOT CONSTRAINED - could be used to fake any site")
        if not constrained:
            problems.append("Replace CA… (tab Odoo & Security)")
    ca_key = APP_DIR / "ca-key.pem"
    row(WARN if ca_key.exists() else OK, "ca-key.pem",
        "STILL PRESENT - delete it in the data folder (script: --delete-ca-key)" if ca_key.exists()
        else "already removed")
    if ca_key.exists():
        problems.append("Press Open data folder (tab Status) and delete ca-key.pem "
                        "(script: python odoo_epos_bridge.py --delete-ca-key)")

    print("\n" + "=" * 68)
    if problems:
        print("  WHAT NEEDS FIXING:\n")
        for i, p in enumerate(problems, 1):
            print(f"   {i}. {p}")
    else:
        print("  ALL CHECKS PASSED.")
        print("\n  Next step: press Test print (tab Small Receipts)")
        print(f"  Then enter in the ePos Printer field in Odoo: {advertised_address(cfg)}")
    print("=" * 68 + "\n")


def selftest(cfg: dict[str, Any]) -> None:
    from PIL import Image, ImageDraw

    if being_gdi(cfg):
        img = Image.new("L", (576, 170), 255)
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, 575, 169], outline=0, width=2)
        d.text((14, 30), f"{APP_NAME.upper()} - TEST PRINT VIA WINDOWS DRIVER", fill=0)
        d.text((14, 70), f"Printer: {cfg.get('printer_name')}", fill=0)
        d.text((14, 110), f"Width: {connection.width_gdi_mm(cfg):.0f} mm", fill=0)
        with _printer_lock:
            connection.printout_image_gdi(str(cfg.get("printer_name") or ""), img, connection.width_gdi_mm(cfg),
                                     f"{APP_NAME} test print")
        print("Test print sent through the driver. The cash drawer cannot be opened through this route.")
        return

    width = printer_width(cfg)
    img = Image.new("L", (width, 170), 255)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, width - 1, 169], outline=0)
    d.text((10, 18), "ODOO ePOS BRIDGE", fill=0)
    d.text((10, 44), "TEST PRINT OK", fill=0)
    d.text((10, 70), f"Backend : {cfg['backend']}", fill=0)
    d.text((10, 92), f"Width   : {width} dots", fill=0)
    d.text((10, 114), f"Mode    : {cfg['image_impl']}", fill=0)
    drawer = bool(cfg.get("receipt_drawer", True))
    d.text((10, 140), "Cash drawer will open." if drawer else "Cash drawer not opened (not ticked).", fill=0)

    with _printer_lock:
        dev = open_printer_with_retry(cfg)
        purge_stale_buffer(dev, cfg)
        prepare_printer(dev)
        try:
            dev.image(img.convert("1"), impl=str(cfg["image_impl"]),
                      high_density_horizontal=bool(cfg["high_density_horizontal"]),
                      high_density_vertical=bool(cfg["high_density_vertical"]))
            dev.cut() if cfg["cut_enabled"] else dev.ln(3)
            if drawer:
                dev.cashdraw(int(cfg["cashdraw_pin"]))
        finally:
            try:
                dev.close()
            except Exception:
                pass
    print("Test done. Check the printer and the cash drawer." if drawer else "Test done. Check the printer.")


def trial_laser(cfg: dict[str, Any]) -> None:
    """Laser test page: an A4 PDF made in memory (frame, colour boxes, settings), printed by the same route as Odoo PDFs."""
    import io
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (827, 1169), "white")                  # A4 at 100 dots per inch
    d = ImageDraw.Draw(img)
    d.rectangle([39, 39, 787, 1129], outline="black", width=3)    # 1 cm from the paper edge
    lines = [f"TEST {APP_NAME.upper()} - LASER", "",
             f"Connection    : {dict(laser.BACKEND)[laser.backend(cfg)]}", f"Printer       : {laser.target(cfg)}", "",
             "Frame must be 1 cm from every edge of the A4 paper and not cut off.",
             "Four boxes below: black, red, green, blue (black-and-white printer: gray)."]
    for i, text in enumerate(lines):
        d.text((80, 80 + i * 28), text, fill="black")
    for i, colour in enumerate(("black", "red", "green", "blue")):
        d.rectangle([80 + i * 120, 330, 180 + i * 120, 430], fill=colour)
    buf = io.BytesIO()
    img.save(buf, "PDF", resolution=100)
    result = laser.print_job(laser.read_pdf(buf.getvalue()), f"TEST {APP_NAME.upper()}", dict(cfg, laser_anti_double_seconds=0))
    log.info("Laser printer test page sent to \"%s\".", result["printer"])


def trial_printer_small(cfg: dict[str, Any]) -> None:
    """Small printer settings test: the settings, a crossed-box logo in the image direction and text lines in the text
    direction, exactly like a text receipt with a logo from Odoo."""
    if being_gdi(cfg):
        raise RuntimeError("Does not apply to a printer through its driver (win32gdi): use Test print.")
    from PIL import Image, ImageDraw

    gray = Image.new("L", (240, 120), 255)
    d = ImageDraw.Draw(gray)
    d.rectangle([2, 2, 237, 117], outline=0, width=4)
    d.line([0, 0, 239, 119], fill=0, width=4)
    d.line([0, 119, 239, 0], fill=0, width=4)
    logo = image_logo_receipt({"gray": gray.tobytes(), "w": 240, "h": 120, "width_mm": 30}, cfg)
    text_direction = "one-way" if cfg.get("text_one_direction", False) else "two-way"
    image_direction = "one-way" if cfg.get("printout_one_direction", True) else "two-way"
    lines = ["SMALL PRINTER SETUP TEST", f"Profile: {cfg.get('profile') or '-'}",
             f"Width  : {printer_width(cfg)} dots, {cfg.get('column_text', 40)} chars",
             f"Image  : {cfg.get('image_impl')}, {image_direction}", f"Text   : {text_direction}",
             "Logo above: edge & cross must be straight.", "Text here must be upright, left-aligned."]
    with _printer_lock:
        dev = open_printer_with_retry(cfg)
        purge_stale_buffer(dev, cfg)
        prepare_printer(dev)
        try:
            if cfg.get("printout_one_direction", True):
                dev._raw(ESC_U_ON)
            print_image_in_bands(dev, logo, cfg)
            if cfg.get("printout_one_direction", True):
                dev._raw(ESC_U_OFF)
            dev._raw(b"\x1bt\x00\x1b2" + (ESC_U_ON if cfg.get("text_one_direction", False) else b""))
            dev._raw("".join(b + "\n" for b in lines).encode("cp437", "replace"))
            if cfg.get("text_one_direction", False):
                dev._raw(ESC_U_OFF)
            _cut(dev, cfg)
        finally:
            release_device()
            try:
                dev.close()
            except Exception:
                pass
    print("Small printer settings test page printed.")


def calibrate(cfg: dict[str, Any]) -> None:
    """Print a box of known dot size by the receipt image route, unscaled, so measuring it gives the real density."""
    if being_gdi(cfg):
        raise RuntimeError("Does not apply to a printer through its driver (win32gdi): size and "
                           "font are set by the Windows driver. Use Test print.")
    from PIL import Image, ImageDraw

    w, h = printer_width(cfg), CALIBRATION_HEIGHT_DOTS
    img = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, w - 1, h - 1], outline=0, width=2)
    for x in range(50, w, 50):
        d.line([x, 0, x, 14], fill=0)
    for y in range(50, h, 50):
        d.line([0, y, 14, y], fill=0)
    d.text((24, h // 2 - 22), "CALIBRATION - MEASURE BOX", fill=0)
    d.text((24, h // 2 + 4), f"{w} x {h} dots", fill=0)

    with _printer_lock:
        dev = open_printer_with_retry(cfg)
        purge_stale_buffer(dev, cfg)
        prepare_printer(dev)
        try:
            dev.image(img.convert("1"), impl=str(cfg["image_impl"]),
                      high_density_horizontal=bool(cfg["high_density_horizontal"]),
                      high_density_vertical=bool(cfg["high_density_vertical"]))
            dev.cut() if cfg["cut_enabled"] else dev.ln(3)
        finally:
            try:
                dev.close()
            except Exception:
                pass

    print()
    print("The calibration box has been printed. Measure it with a ruler,")
    print("from the OUTER EDGE of the line to the OUTER EDGE of the line:")
    print()
    print('  box WIDTH (left to right)    -> enter in "calibration_width_mm"')
    print('  box HEIGHT (top to bottom)   -> enter in "calibration_height_mm"')
    print()
    print("in config.json (decimal POINT, e.g. 63.5), then restart")
    print("the bridge. Box WIDTH = the printer's print area width; enter the same")
    print('number in "Print area width" in Odoo (Settings > Point of Sale >')
    print("Bills & Receipts > Small receipt layout).")
    print()


def main() -> None:
    ap = argparse.ArgumentParser(description="Bridge from Odoo POS to ESC/POS printers.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--doctor", action="store_true", help="check the whole system")
    g.add_argument("--make-config", action="store_true", help="recreate config.json")
    g.add_argument("--list-printers", action="store_true", help="list Windows printers")
    g.add_argument("--list-ports", action="store_true", help="list real COM ports")
    g.add_argument("--list-usb", action="store_true", help="list USB devices")
    g.add_argument("--make-cert", action="store_true", help="create the HTTPS certificate")
    g.add_argument("--selftest", action="store_true", help="test print + cash drawer")
    g.add_argument("--calibrate", action="store_true",
                   help="print a box for receipt size calibration")
    g.add_argument("--delete-ca-key", action="store_true",
                   help="delete ca-key.pem (recommended once the certificate exists)")
    g.add_argument("--reset-printer", dest="reset_printer", action="store_true",
                   help="recover a printer that prints random characters")
    g.add_argument("--test-text", action="store_true",
                   help="print the text mode ruler to count the number of columns")
    g.add_argument("--replace-ca", action="store_true",
                   help="replace an unconstrained CA with a new safe CA (Administrator)")
    g.add_argument("--search-printers", dest="search_printer", action="store_true",
                   help="search printers on all routes: COM, Windows, network 9100, LPT, CUPS")
    g.add_argument("--printer-status", dest="status_printer", action="store_true",
                   help="read the receipt printer status without printing")
    args = ap.parse_args()

    if args.doctor:
        doctor(); return
    if args.make_config:
        write_default_config(); print(f"config.json written to {CONFIG_PATH}"); return
    if args.list_printers:
        names = list_printers()
        print("Windows printer queues (copy exactly into config.json):"
              if names else "No printer queues in Windows.")
        for n in names:
            print(f"  - {n}")
        return
    if args.list_ports:
        ports = list_serial_ports()
        if ports:
            print("COM ports that REALLY EXIST on this computer:")
            for dev, desc in ports:
                print(f"  - {dev}   {desc}")
        else:
            print("No real COM ports on this computer.")
            print("COM1-COM4 in Windows dialogs are only reserved names,")
            print("not proof that the port exists.")
        return
    if args.search_printer:
        print("Searching printers (at most about 8 seconds) ...")
        for k in connection.search_printer(load_config(quiet=True), listing_shared=lambda n: printers_shared_on_server(
                server_since_name(n))):
            print(f"  [{k.kind:8}] {k.display}  - {k.description}" + (f" ({'; '.join(k.notes)})" if k.notes else ""))
        return
    if args.status_printer:
        for text in inspect_status(load_config(quiet=True)):
            print(f"  - {text}")
        return
    if args.list_usb:
        devs = list_usb_devices()
        print("USB devices detected:" if devs else "No USB devices could be read.")
        for d in devs:
            print(f"  - {d}")
        return

    cfg = load_config()
    setup_logging(cfg)

    if args.delete_ca_key:
        delete_ca_key(); return
    if args.reset_printer:
        reset_printer(load_config()); return
    if args.test_text:
        trial_text(load_config()); return
    if args.replace_ca:
        cfg = load_config()
        old = replace_ca(cfg, detect_lan_ip(), install=True)
        if old and sys.platform == "win32":
            res = subprocess.run(["certutil", "-delstore", "Root", old], capture_output=True, text=True)
            print("Old CA removed from Trusted Root." if res.returncode == 0 else
                  f"Old CA NOT removed yet (code {res.returncode}). Run as Administrator:\n"
                  f"  certutil -delstore Root {old}")
        print("Close ALL Chrome/Edge windows, then open them again.")
        return
    if args.make_cert:
        make_certificate(cfg, detect_lan_ip(), install=True); return
    if args.selftest:
        selftest(cfg); return
    if args.calibrate:
        calibrate(cfg); return

    scheme = "https" if cfg["use_tls"] else "http"
    address = sync_ip(cfg)
    httpd = build_server(cfg)
    log.info("=" * 64)
    log.info("Odoo ePOS Bridge ready.")
    log.info("Listening    : %s://%s:%s", scheme, cfg["listen_host"], cfg["listen_port"])
    log.info("Backend      : %s", cfg["backend"])
    log.info("Print width  : %s dots (%s%%), profile %s",
             printer_width(cfg), cfg["scale_percent"], cfg["profile"])
    density = dots_per_mm(cfg)
    if density:
        log.info("Calibration  : %.2f x %.2f dots/mm, print area %.1f mm",
                 density[0], density[1], float(cfg["calibration_width_mm"]))
        log.info("               \"Print area width\" of the small receipt layout in Odoo must be %.1f mm",
                 float(cfg["calibration_width_mm"]))
    else:
        log.warning("Calibration  : NOT YET. Run --calibrate so the receipt size is exact.")
    if is_loopback_mode(cfg):
        log.info("Mode         : local (this PC only, immune to IP changes)")
    log.info("Enter in Odoo's ePos Printer field : %s", address)
    log.info("=" * 64)
    start_cert_watchdog(cfg)
    start_resume_watchdog(cfg)
    try:
        serve_resilient(httpd, cfg)
    except KeyboardInterrupt:
        log.info("Stopped by the user.")
    finally:
        try:
            (_httpd or httpd).server_close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
