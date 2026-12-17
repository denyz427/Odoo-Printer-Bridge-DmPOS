"""
Large printer (dot matrix): prints text pages laid out by Odoo (dm_invoice_do_format, dm_receipt) as ESC/P, IBM or
plain text. Allowed Odoo addresses are checked in odoo_epos_bridge. Guards here: control characters are removed so
Odoo text cannot become a printer command, size limits stop one request using up memory or paper, and a double
click within a few seconds prints once.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import sys
import threading
import time
import unicodedata
from typing import Any, Callable

import connection
from paths import APP_NAME

VERSION: int = 2                            # text pages
VERSION_LOGO: int = 3                       # text pages + letterhead logo
MAX_BODY: int = 2 * 1024 * 1024
MAX_PAGE: int = 60
MAX_SEGMENT: int = 40                      # text pieces (bold/not bold) per line

CPI_COLUMN = {10: 10.0, 12: 12.0, 17: 17.14}
PITCH_ESC = {10: b"\x1bP\x12", 12: b"\x1bM\x12", 17: b"\x1bP\x0f"}   # DC2 turns condensed off, SI turns it on
LPI_ESC = {6: b"\x1b2", 8: b"\x1b0"}                               # ESC 2 = 1/6 inch, ESC 0 = 1/8 inch
QUALITY_ESC = {"draft": b"\x1bx\x00", "nlq": b"\x1bx\x01"}
BOLD_ON, BOLD_OFF = b"\x1bE", b"\x1bF"
ONE_DIRECTION_ON, ONE_DIRECTION_OFF = b"\x1bU\x01", b"\x1bU\x00"           # ESC U 1 / ESC U 0: print one-way / two-way
FF = b"\x0c"
CRLF = b"\r\n"
CR = b"\r"
WIDTH_MAX_IN = 13.6                                               # wide-carriage printer (e.g. LX-1350)

# Config keys dotmatrix_emulation and dotmatrix_needle
EMULATIONS: tuple[tuple[str, str], ...] = (
    ("escp", "Epson ESC/P (default)"),
    ("ibm", "IBM Proprinter"),
    ("text", "Plain text (any printer, no bold and no logo)"),
)
PINS: tuple[tuple[int, str], ...] = ((9, "9 pins (LX, FX, DFX)"), (24, "24 pins (LQ, DLQ)"))
PITCH_IBM = {10: b"\x12", 12: b"\x1b:", 17: b"\x0f"}
LPI_IBM = {6: b"\x1bA\x0c\x1b2", 8: b"\x1b0"}

# Logo: gray image from Odoo at 240 dpi, printed at 120 dpi horizontally.
LOGO_DPI: int = 240
LOGO_COLUMN_PER_INCH: int = 120
LOGO_HEIGHT_MAX, LOGO_WIDTH_MAX = 6, 40                         # text lines, characters (render.js)
GRAPHICS_ESCP = b"\x1b*\x01"                                          # ESC * 1: 8 dots, 120 dpi
GRAPHICS_IBM = b"\x1bL"                                               # ESC L: 8 dots, 120 dpi
# Image dot spacing 1/72 inch (9 pins) or 1/60 inch (24 pins); ESC J n moves n/216 inch (9 pins, IBM) or
# n/180 inch (24-pin ESC/P): both 3 units per dot.
DOT_PER_INCH = {9: 72, 24: 60}
UOM_PER_DOT = 3

Line = list[tuple[str, bool]]


def clean(value: Any) -> str:
    """
    Printable ASCII only: control characters (ESC too) -> space, accents dropped, the rest removed.
    Spaces are NOT squeezed: the Odoo layout depends on them.
    """
    text = unicodedata.normalize("NFKD", str(value if value is not None else ""))
    text = "".join(" " if ord(ch) < 32 or ord(ch) == 127 else ch for ch in text)
    return text.encode("ascii", "ignore").decode("ascii")


def _int(data: dict[str, Any], key: str, choices: tuple[int, ...] | range) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value not in choices:
        raise ValueError(f"invalid {key}: {value!r}")
    return value


def read_request(body: bytes) -> dict[str, Any]:
    """Checked and cleaned pages from Odoo; ValueError with a clear message otherwise."""
    if len(body) > MAX_BODY:
        raise ValueError("request too large")
    try:
        data = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"damaged JSON: {exc}") from None
    if not isinstance(data, dict) or "dmpos_dotmatrix" not in data:
        raise ValueError(f"not a {APP_NAME} dot matrix print request")
    version = data["dmpos_dotmatrix"]
    if isinstance(version, bool) or version not in (VERSION, VERSION_LOGO):
        raise ValueError("old Odoo module version: import the latest dm_invoice_do_format module")
    cpi = _int(data, "cpi", tuple(CPI_COLUMN))
    lpi = _int(data, "lpi", tuple(LPI_ESC))
    line_page = _int(data, "line_page", range(10, 128))    # ESC C n: n max. 127
    top = _int(data, "margin_upper", range(0, 11))
    quality = data.get("quality", "draft")
    if quality not in QUALITY_ESC:
        raise ValueError(f"invalid quality: {quality!r}")
    width_max = int(math.floor(WIDTH_MAX_IN * CPI_COLUMN[cpi]))
    pages = data.get("page")
    if not isinstance(pages, list) or not 1 <= len(pages) <= MAX_PAGE:
        raise ValueError(f"page count must be 1 to {MAX_PAGE}")
    clean_pg: list[list[Line]] = []
    for h, content in enumerate(pages, start=1):
        # A full page + form feed = one blank sheet skipped: leave at least 1 line free.
        if not isinstance(content, list) or top + len(content) > line_page - 1:
            raise ValueError(f"page {h}: {len(content) if isinstance(content, list) else '?'} lines + top "
                             f"margin {top} do not fit in {line_page} lines per sheet (leave 1 free)")
        page: list[Line] = []
        for b, line in enumerate(content, start=1):
            if not isinstance(line, list) or len(line) > MAX_SEGMENT:
                raise ValueError(f"page {h} line {b} damaged")
            segments: Line = []
            for seg in line:
                if (not isinstance(seg, list) or len(seg) != 2 or not isinstance(seg[0], str)
                        or not isinstance(seg[1], bool)):
                    raise ValueError(f"page {h} line {b}: damaged text piece")
                segments.append((clean(seg[0]), seg[1]))
            if sum(len(t) for t, _ in segments) > width_max:
                raise ValueError(f"page {h} line {b} longer than {width_max} characters")
            page.append(segments)
        clean_pg.append(page)
    logo = _read_logo(data.get("logo"), cpi, lpi, clean_pg) if version == VERSION_LOGO else None
    return {"title": clean(data.get("title"))[:60], "cpi": cpi, "lpi": lpi, "quality": quality,
            "line_page": line_page, "margin_upper": top, "page": clean_pg, "logo": logo}


def _read_logo(value: Any, cpi: int, lpi: int, pages: list[list[Line]]) -> dict[str, Any]:
    """
    Letterhead logo: a box of width x height characters/lines at line `line`, character `column`, on EVERY page;
    gray = base64 of w x h gray bytes (0 black, 255 white) at 240 dpi. The box must hold only spaces on every page
    (render.js leaves it free), so the image never overwrites text.
    """
    if not isinstance(value, dict):
        raise ValueError("invalid logo")
    def number(key: str, minimum: int, maximum: int) -> int:
        v = value.get(key)
        if isinstance(v, bool) or not isinstance(v, int) or not minimum <= v <= maximum:
            raise ValueError(f"invalid logo {key}: {v!r}")
        return v
    width_max = int(math.floor(WIDTH_MAX_IN * CPI_COLUMN[cpi]))
    height, width = number("height", 1, LOGO_HEIGHT_MAX), number("width", 2, LOGO_WIDTH_MAX)
    line, column = number("line", 0, 20), number("column", 0, width_max - width)
    # Image size must match its box at 240 dpi (rounding tolerance 2 dots)
    w_expect = round(width / CPI_COLUMN[cpi] * LOGO_DPI)
    h_expect = round(height / lpi * LOGO_DPI)
    w, h = number("w", max(1, w_expect - 2), w_expect + 2), number("h", max(1, h_expect - 2), h_expect + 2)
    text = value.get("gray")
    if not isinstance(text, str) or len(text) > (w * h + 2) // 3 * 4 + 4:
        raise ValueError("invalid logo gray")
    try:
        gray = base64.b64decode(text, validate=True)
    except (ValueError, TypeError):
        raise ValueError("logo gray is not base64") from None
    if len(gray) != w * h:
        raise ValueError("logo gray does not match its size")
    for n, page in enumerate(pages, start=1):
        if len(page) < line + height:
            raise ValueError(f"page {n}: logo box outside the page")
        for b in page[line:line + height]:
            if "".join(t for t, _ in b)[column:column + width].strip():
                raise ValueError(f"page {n}: logo box overwrites text")
    return {"line": line, "column": column, "width": width, "height": height, "w": w, "h": h, "gray": gray}


def to_escp(doc: dict[str, Any], one_direction: bool = False, image_one_direction: bool = True, pins: int = 9) -> bytes:
    """
    ESC/P commands; each page ends with a form feed. one_direction prints all text one-way (ESC U 1, slower), for
    printers whose line starts are not straight two-way; image_one_direction prints only the logo lines one-way, so
    the image pieces line up.
    """
    head = b"\x1b@"                                            # ESC @: initial state
    head += b"\x1bR\x00\x1bt\x01"                             # USA character set, table PC437
    head += QUALITY_ESC[doc["quality"]] + PITCH_ESC[doc["cpi"]] + LPI_ESC[doc["lpi"]]
    if one_direction:
        head += ONE_DIRECTION_ON
    head += b"\x1bC" + bytes([doc["line_page"]])           # ESC C n: page length (lines)
    tail = b"\x12" + BOLD_OFF                                 # condensed & bold off
    if one_direction:
        tail += ONE_DIRECTION_OFF                                  # printer back to two-way for other programs
    return _assemble(doc, head, tail, True, GRAPHICS_ESCP, pins, one_direction, image_one_direction)


def to_ibm(doc: dict[str, Any], one_direction: bool = False, image_one_direction: bool = True) -> bytes:
    """IBM Proprinter commands: no ESC @ and no quality choice (IBM has none). Logo only for 9-pin printers."""
    head = PITCH_IBM[doc["cpi"]] + LPI_IBM[doc["lpi"]]
    if one_direction:
        head += ONE_DIRECTION_ON
    head += b"\x1bC" + bytes([doc["line_page"]])
    tail = b"\x12" + BOLD_OFF + (ONE_DIRECTION_OFF if one_direction else b"")
    return _assemble(doc, head, tail, True, GRAPHICS_IBM, 9, one_direction, image_one_direction)


def to_text_plain(doc: dict[str, Any]) -> bytes:
    """Plain text: characters, CR LF and form feed only. Page length and character size = printer settings."""
    return _assemble(doc, b"", b"", False, None, 9, False, False)


def _text(line: Line, bold: bool) -> bytes:
    out = bytearray()
    for text, is_bold in line:
        data = text.encode("ascii", "replace")
        out += (BOLD_ON + data + BOLD_OFF) if (is_bold and bold) else data
    return bytes(out)


def _start_since(line: Line, position: int) -> Line:
    """Piece of a line starting at character number position (0 = start)."""
    out: Line = []
    head = 0
    for text, bold in line:
        if head + len(text) > position:
            out.append((text[max(0, position - head):], bold))
        head += len(text)
    return out


def _assemble(doc: dict[str, Any], head: bytes, tail: bytes, bold: bool, graphics: bytes | None, pins: int,
           one_direction: bool, image_one_direction: bool) -> bytes:
    logo = doc.get("logo")
    ribbon = ribbon_logo(logo, doc["cpi"], doc["lpi"], pins) if logo and graphics else None
    one_way_logo = ribbon is not None and image_one_direction and not one_direction
    out = bytearray(head)
    for content in doc["page"]:
        out += CRLF * doc["margin_upper"]
        for i, line in enumerate(content):
            r = i - logo["line"] if ribbon else -1
            if 0 <= r < len(ribbon or ()):
                if r == 0 and one_way_logo:
                    out += ONE_DIRECTION_ON
                out += _line_logo(line, logo, ribbon[r], graphics, bold)        # type: ignore[arg-type]
                if r == len(ribbon) - 1 and one_way_logo:                                 # type: ignore[arg-type]
                    out += ONE_DIRECTION_OFF
                continue
            out += _text(line, bold) + CRLF
        out += FF
    out += tail
    return bytes(out)


def _line_logo(line: Line, logo: dict[str, Any], ribbon: tuple[bytes, bytes, int, int], graphics: bytes,
                bold: bool) -> bytes:
    """
    A text line holding the logo: pass 1 = the top 8 image dots plus the rest of the text, ESC J 8 dots; pass 2 = the
    remaining dots, ESC J the rest. The advances add up to one text line, so line spacing and page length stay.
    """
    top, bottom, forward_upper, forward_lower = ribbon
    lead = b" " * logo["column"]
    n = len(top)
    command = graphics + bytes([n & 0xFF, n >> 8])
    out = lead + command + top + _text(_start_since(line, logo["column"] + logo["width"]), bold)
    out += CR + b"\x1bJ" + bytes([forward_upper])
    if any(bottom):
        out += lead + command + bottom + CR
    return out + b"\x1bJ" + bytes([forward_lower])


def ribbon_logo(logo: dict[str, Any], cpi: int, lpi: int, pins: int) -> list[tuple[bytes, bytes, int, int]]:
    """
    Logo -> per text line (top 8 dots, remaining dots, advance 1, advance 2), advances in ESC J units. Dithered to
    black and white so colour logos stay readable. ValueError when a line is not whole dots (24 pins at 8 lpi).
    """
    import numpy as np
    from PIL import Image

    per_line = DOT_PER_INCH[pins] / lpi
    if per_line != int(per_line) or per_line < 8:
        raise ValueError(f"logo cannot be printed at {lpi} lines per inch with a {pins}-pin printer")
    per_line = int(per_line)
    w = logo["width"] * round(LOGO_COLUMN_PER_INCH / CPI_COLUMN[cpi])     # 12 / 10 / 7 dots per character
    h = logo["height"] * per_line
    image = Image.frombytes("L", (logo["w"], logo["h"]), logo["gray"])
    black = ~np.asarray(image.resize((w, h), Image.Resampling.LANCZOS).convert("1"), dtype=bool)

    def column(piece: Any) -> bytes:
        content = np.zeros((8, w), dtype=bool)
        content[:piece.shape[0]] = piece
        return np.packbits(content.T, axis=1).tobytes()                         # bit 7 = top pin

    return [(column(black[r * per_line:r * per_line + 8]), column(black[r * per_line + 8:(r + 1) * per_line]),
             8 * UOM_PER_DOT, (per_line - 8) * UOM_PER_DOT) for r in range(logo["height"])]


def emulation(cfg: dict[str, Any]) -> str:
    value = str(cfg.get("dotmatrix_emulation") or "escp").lower()
    return value if value in dict(EMULATIONS) else "escp"


def pins(cfg: dict[str, Any]) -> int:
    return 24 if str(cfg.get("dotmatrix_needle") or "9") == "24" else 9


def can_logo(cfg: dict[str, Any]) -> bool:
    """Can this large printer setup print a letterhead logo (answered to Odoo by odoo_epos_bridge.capabilities)."""
    if str(cfg.get("dotmatrix_backend") or "win32raw").lower() == "win32gdi":
        return True                                                  # Windows driver: logo drawn
    em = emulation(cfg)
    return em == "escp" or (em == "ibm" and pins(cfg) == 9)


def to_printer(doc: dict[str, Any], cfg: dict[str, Any]) -> bytes:
    em = emulation(cfg)
    one_direction = bool(cfg.get("dotmatrix_one_direction", False))
    image = bool(cfg.get("dotmatrix_image_one_direction", True))
    if em == "text":
        return to_text_plain(doc)
    if em == "ibm":
        return to_ibm(doc, one_direction, image)
    return to_escp(doc, one_direction, image, pins(cfg))


def page_trial(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """
    Ruler test page for setting the paper position and the <document> attributes in Odoo. With cfg it also shows the
    settings in use and, when the setup can print a logo, a test logo box whose lines must be straight and gapless.
    """
    def ruler(n: int) -> list[Line]:
        tensdigit = "".join(str((i // 10) % 10) if i % 10 == 0 else " " for i in range(1, n + 1))
        units = "".join(str(i % 10) for i in range(1, n + 1))
        return [[(tensdigit, False)], [(units, False)]]

    logo = None
    content: list[Line] = []
    if cfg is not None:
        text_direction = "one-way" if cfg.get("dotmatrix_one_direction") else "two-way"
        image_direction = "one-way" if cfg.get("dotmatrix_image_one_direction", True) else "two-way"
        gdi = str(cfg.get("dotmatrix_backend") or "").lower() == "win32gdi"
        setup = ("via Windows driver" if gdi else
                   f"{dict(EMULATIONS)[emulation(cfg)]}, {pins(cfg)} pins, text {text_direction}, image {image_direction}")
        if can_logo(cfg):
            # box of 10 characters x 3 lines (12 cpi, 6 lpi) at 240 dots per inch: border, cross, a flat line every 1/12 inch
            w, h = 200, 120
            gray = bytearray(b"\xff" * (w * h))
            for y in range(h):
                for x in range(w):
                    if x < 4 or x >= w - 4 or y < 4 or y >= h - 4 or abs(x * h - y * w) < 2 * w \
                            or abs((w - x) * h - y * w) < 2 * w or (y % 20 < 2):
                        gray[y * w + x] = 0
            logo = {"line": 0, "column": 0, "width": 10, "height": 3, "w": w, "h": h, "gray": bytes(gray)}
            content += [[(" " * 11 + "<- TEST LOGO: edges, cross, flat lines must be straight", False)],
                    [(" " * 11 + "   no white gaps between these three text lines.", False)],
                    [(" " * 11 + f"Setup: {setup}", False)], []]
        else:
            content += [[(f"Setup: {setup} (no logo)", False)], []]
    content += [[(f"TEST {APP_NAME.upper()} - char ruler (12 cpi, 96 chars = 8 inch)", True)], []]
    content += ruler(96) + [[], [("This line holds characters 1 to 96. If the first or last digit "
                                   "falls on the", False)],
                            [("perforated strip, change margin-left-mm or width in Odoo.", False)], []]
    for i in range(1, 11 if cfg is None else 6):
        content.append([(f"Line  {i:2d}  " + "-" * 40, False)])
    return {"title": f"TEST {APP_NAME.upper()}", "cpi": 12, "lpi": 6, "quality": "draft", "line_page": 33,
            "margin_upper": 1, "page": [content], "logo": logo}


# Windows printer queue: RAW, or XPS_PASS for v4 drivers (connection.driver_xps)
def send_raw_windows(name_printer: str, data: bytes, title: str) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Windows printer queues exist only on Windows; choose another connection type")
    connection.send_raw_windows(name_printer, data, title)


send_raw: Callable[[str, bytes, str], None] = send_raw_windows   # replaced during tests
# Routes other than the Windows queue. Replaced during tests.
send_connection: Callable[[dict[str, Any], bytes, str], None] = connection.send_raw_connection
# Windows driver (win32gdi). Replaced during tests.
send_gdi: Callable[[str, dict[str, Any], str], None] = lambda name, doc, title: connection.printout_document_gdi(
    name, doc, title, ribbon_logo)


def target(cfg: dict[str, Any]) -> tuple[str, str]:
    """(connection type, address) of the large printer. connection.PendingSelected if the address is empty; ValueError otherwise."""
    kind = str(cfg.get("dotmatrix_backend") or "win32raw").lower()
    key = {"win32raw": "dotmatrix_printer", "win32gdi": "dotmatrix_printer", "cups": "dotmatrix_printer",
             "serial": "dotmatrix_serial_device", "network": "dotmatrix_host", "lpr": "dotmatrix_host",
             "ipp": "dotmatrix_ipp_url", "file": "dotmatrix_file", "usbprint": "dotmatrix_usbprint"}.get(kind)
    if not key:
        raise ValueError(f"unknown large printer connection type: {kind!r} (tab Large Printer)")
    address = str(cfg.get(key) or "").strip()
    if not address:
        raise connection.PendingSelected(f"large printer not chosen yet in {APP_NAME} (tab Large Printer)")
    if kind == "network":
        address = f"{address}:{cfg.get('dotmatrix_port') or 9100}"
    elif kind == "lpr":
        address = f"{address}/{str(cfg.get('dotmatrix_lpr_queue') or 'lp').strip()}"
    return kind, address


# ESC p m t1 t2: pin 2 or 5, pulse and pause 100 ms. Same bytes as escpos CD_KICK_2 / CD_KICK_5 used by the
# small receipt printer (tested in tests/test_dotmatrix.py).
DRAWER_CASH: dict[int, bytes] = {2: b"\x1bp\x00\x32\x32", 5: b"\x1bp\x01\x32\x32"}

listing_printer: Callable[[], list[str]] = lambda: []                # filled in by the bridge
printer_can_opened: Callable[[str], bool] = lambda name: True      # filled in by the bridge
_lock = threading.Lock()
_last: dict[str, float] = {}


def open_drawer(cfg: dict[str, Any]) -> None:
    """
    Open the cash drawer plugged into the large printer. Only ESC/POS printers with a drawer socket understand it;
    ESC/P printers (e.g. LX-310) may print it as strange characters. Not through a driver (win32gdi): it does not
    pass raw data. The caller checks the per-minute limit.
    """
    if not cfg.get("dotmatrix_active"):
        raise PermissionError("printing on the large printer is not enabled on this PC (tab Large Printer)")
    kind, name = target(cfg)
    if kind == "win32gdi":
        raise ValueError("the cash drawer cannot be opened through the Windows driver (tab Large Printer, Connection type)")
    data = DRAWER_CASH.get(int(cfg.get("cashdraw_pin", 2) or 2))
    if data is None:
        raise ValueError("cashdraw_pin in config.json must be 2 or 5")
    with _lock:                              # does not interrupt a page being sent to the same printer
        if kind == "win32raw":
            send_raw(name, data, f"{APP_NAME} cash drawer")
        else:
            send_connection(cfg, data, f"{APP_NAME} cash drawer")


def print_job(doc: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """
    Print a checked document (from read_request / page_trial). Returns {"page": n, "double": was a double}.
    PermissionError = not enabled; ValueError = settings; RuntimeError = printer.
    """
    if not cfg.get("dotmatrix_active"):
        raise PermissionError(f"printing on the large printer is not enabled in {APP_NAME} on this PC (tab Large Printer)")
    kind, name = target(cfg)
    if doc.get("logo") and not can_logo(cfg):
        # ValueError -> 400 -> Odoo resends the pages without the logo
        raise ValueError("the large printer language on this PC cannot print a logo (tab Large Printer)")
    gdi = kind == "win32gdi"
    content = to_escp(doc) if gdi else to_printer(doc, cfg)        # driver: ESC/P data only for the double-click fingerprint
    window = float(cfg.get("dotmatrix_anti_double_seconds", 5) or 0)
    fingerprint = hashlib.sha256(content + f"{kind}:{name}".encode()).hexdigest()
    with _lock:
        currently = time.monotonic()
        for k in [k for k, t in _last.items() if currently - t > max(window, 1)]:
            del _last[k]
        if window > 0 and fingerprint in _last:
            return {"page": len(doc["page"]), "double": True}
        title = f"{APP_NAME} {doc['title'] or 'dot matrix'}"
        if kind in ("win32raw", "win32gdi"):
            available = listing_printer()
            if available and name.casefold() not in {t.casefold() for t in available} \
                    and not printer_can_opened(name):
                raise RuntimeError(f"printer \"{name}\" does not exist in Windows. Choose it again in tab Large Printer")
            if gdi:
                send_gdi(name, doc, title)
            else:
                send_raw(name, content, title)
        else:
            send_connection(cfg, content, title)
        _last[fingerprint] = time.monotonic()
    return {"page": len(doc["page"]), "double": False}
