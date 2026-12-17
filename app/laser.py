"""
Laser / inkjet printer: prints PDFs from Odoo (dm_invoice_do_format, POST /dmpos/laser) without a print dialog,
through the Windows driver or IPP. On any failure Odoo opens the browser print dialog instead.
Allowed Odoo addresses are checked in odoo_epos_bridge. Here: only real PDFs within size and page limits, one job
at a time, a double click prints once; the PDF stays in memory.
"""
from __future__ import annotations

import hashlib
import threading
import time
from typing import Any, Callable
from urllib.parse import parse_qs, urlsplit

import connection
from paths import APP_NAME

PATH = "/dmpos/laser"
MAX_PDF = 25 * 1024 * 1024
MAX_PAGE = 300
BACKEND: tuple[tuple[str, str], ...] = (
    ("windows", "Windows printer (USB, network, WSD, shared printer on a server, IPP/LPR in Windows)"),
    ("ipp", "IPP directly to a network printer / print server (PDF)"),
)


def read_pdf(body: bytes) -> bytes:
    """ValueError if the body is not a sensible PDF, checked before PDFium opens it."""
    if not body:
        raise ValueError("empty PDF")
    if len(body) > MAX_PDF:
        raise ValueError(f"PDF larger than {MAX_PDF // (1024 * 1024)} MB")
    if not body[:1024].lstrip().startswith(b"%PDF-") or b"%%EOF" not in body[-2048:]:
        raise ValueError("not a PDF file")
    return body


def title_since(path: str) -> str:
    """?title=P00001 -> 'P00001' (printable characters only, max. 60)."""
    value = (parse_qs(urlsplit(path).query).get("title") or [""])[0]
    return "".join(ch for ch in value if ch.isprintable())[:60]


def backend(cfg: dict[str, Any]) -> str:
    value = str(cfg.get("laser_backend") or "windows").lower()
    return value if value in dict(BACKEND) else "windows"


def target(cfg: dict[str, Any]) -> str:
    """Windows printer name / IPP address. connection.PendingSelected (ValueError) if not filled in yet."""
    address = str(cfg.get("laser_printer" if backend(cfg) == "windows" else "laser_ipp_url") or "").strip()
    if not address:
        raise connection.PendingSelected(f"laser printer not chosen yet in {APP_NAME} (tab Laser & Inkjet Printer)")
    return address


def can_pdf_windows() -> bool:
    """PDFium and pywin32 are available (always in the Windows .exe)."""
    if not connection.IS_WINDOWS:
        return False
    from importlib.util import find_spec                  # looks them up without loading them
    return all(find_spec(name) is not None for name in ("pypdfium2", "win32ui"))


def ready(cfg: dict[str, Any]) -> bool:
    """Capability answer "laser": enabled, printer filled in, and the route can be used on this PC."""
    if not cfg.get("laser_active"):
        return False
    try:
        target(cfg)
    except ValueError:
        return False
    return backend(cfg) == "ipp" or can_pdf_windows()


def amount_page(pdf: bytes) -> int:
    """Page count (PDFium); 0 if PDFium is missing. ValueError if the PDF is damaged / has too many pages."""
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return 0
    try:
        doc = pdfium.PdfDocument(pdf)
    except Exception as exc:
        raise ValueError(f"damaged PDF: {exc}") from None
    try:
        n = len(doc)
    finally:
        doc.close()
    if not 1 <= n <= MAX_PAGE:
        raise ValueError(f"PDF must have 1 to {MAX_PAGE} pages")
    return n


# Replaced during tests
printout_windows: Callable[[str, bytes, str], int] = connection.printout_pdf_windows
send_ipp: Callable[..., None] = connection.send_ipp
_lock = threading.Lock()
_last: dict[str, float] = {}


def print_job(pdf: bytes, title: str, cfg: dict[str, Any]) -> dict[str, Any]:
    """
    Print a PDF checked by read_pdf. {"printer": name, "page": n, "double": was a double}.
    PermissionError = not enabled; ValueError = settings / PDF; RuntimeError = printer.
    """
    if not cfg.get("laser_active"):
        raise PermissionError(f"laser printer not enabled in {APP_NAME} on this PC (tab Laser & Inkjet Printer)")
    kind, address = backend(cfg), target(cfg)
    pages = amount_page(pdf)
    window = float(cfg.get("laser_anti_double_seconds", 5) or 0)
    fingerprint = hashlib.sha256(pdf + f"{kind}:{address}".encode()).hexdigest()
    with _lock:                                                    # one laser job at a time
        currently = time.monotonic()
        for k in [k for k, t in _last.items() if currently - t > max(window, 1)]:
            del _last[k]
        if window > 0 and fingerprint in _last:
            return {"printer": address, "page": pages, "double": True}
        name_job = f"{APP_NAME} {title or 'PDF'}"
        if kind == "ipp":
            send_ipp(address, pdf, name_job, "application/pdf", 120)
        else:
            pages = printout_windows(address, pdf, name_job) or pages
        _last[fingerprint] = time.monotonic()
    return {"printer": address, "page": pages, "double": False}
