"""Windows printer list (small receipt and dot matrix printer) with a fake win32print, so it runs anywhere.
Run: python tests/test_printer_windows.py"""
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

LOCAL, CONNECTIONS, NAME, SHARED = 0x2, 0x4, 0x8, 0x8


class FakeWin32Print(types.ModuleType):
    """A cashier PC with a per-user connection to an LX-310 shared by another PC."""
    PRINTER_ENUM_LOCAL, PRINTER_ENUM_CONNECTIONS, PRINTER_ENUM_NAME = LOCAL, CONNECTIONS, NAME
    PRINTER_ATTRIBUTE_SHARED = SHARED

    def __init__(self):
        super().__init__("win32print")
        self.local = ["Argox OS-214NU PPLA", "Fax", "EPSON TM-U220 Receipt"]
        self.connection = ["\\\\DMKASIR\\EPSON LX-310 ESC/P (Copy 1)", "\\\\DMKASIR\\EPSON L3210 Series",
                        "\\\\Dmkasir\\EPSON LX-310 ESC/P"]
        self.server = {   # printers on servers (level 2): name, share name, attributes
            "DMKASIR": [("EPSON LX-310 ESC/P", "EPSON LX-310 ESC/P", SHARED),
                          ("EPSON LX-300+", "LX300 Gudang", SHARED),          # shared, NOT added on the PC yet
                          ("Printer Pribadi Server", "", 0)],                # not shared
            "MATI": None,                                                    # server does not answer
        }
        self.can_opened = {"\\\\GUDANG2\\LX310"}
        self.opened = []

    def EnumPrinters(self, flags, name, level):
        if flags == (LOCAL | CONNECTIONS) and name is None:
            return [{"pPrinterName": n} for n in self.local + self.connection]
        if flags == NAME and name == "":
            return [{"pPrinterName": n} for n in self.local]        # the escpos way: without network connections
        if flags == NAME and name.startswith("\\\\"):
            items = self.server.get(name[2:].upper())
            if items is None:
                time.sleep(5)                                       # dead server: the call hangs
                raise OSError("RPC server unavailable")
            return [{"pPrinterName": f"{name}\\{p}", "pShareName": s, "Attributes": a} for p, s, a in items]
        raise AssertionError((flags, name, level))

    def OpenPrinter(self, name):
        self.opened.append(name)
        all_ = {n.casefold() for n in self.local + self.connection} | {n.casefold() for n in self.can_opened}
        if name.casefold() not in all_:
            raise OSError("printer does not exist")
        return object()

    def ClosePrinter(self, h):
        pass


FAKE = FakeWin32Print()
sys.modules["win32print"] = FAKE
import odoo_epos_bridge as bridge   # noqa: E402
import dotmatrix                    # noqa: E402


def test_1_printer_network_connected_follows_registered():
    name = bridge.list_printers()
    assert "\\\\DMKASIR\\EPSON LX-310 ESC/P (Copy 1)" in name and "\\\\DMKASIR\\EPSON L3210 Series" in name
    assert "Argox OS-214NU PPLA" in name and "EPSON TM-U220 Receipt" in name
    # two names that differ only in upper/lower case = one printer (like Windows)
    assert len([n for n in name if n.casefold() == "\\\\dmkasir\\epson lx-310 esc/p"]) == 1


def test_2_printers_shared_on_known_servers():
    name = bridge.list_printers(network=True)
    assert "\\\\DMKASIR\\LX300 Gudang" in name, "shared on the server, not added on this PC yet"
    assert not any("Printer Pribadi Server" in n for n in name), "a printer that is not shared is not shown"
    assert bridge.server_since_name(["\\\\DMKASIR\\A", "\\\\dmkasir\\B", "Lokal", "\\\\X\\Y"]) == ["DMKASIR", "X"]


def test_3_server_dead_no_holding_old():
    t0 = time.monotonic()
    result = bridge.printers_shared_on_server(["MATI", "DMKASIR"], timeout=0.5)
    old = time.monotonic() - t0
    assert old < 2.0, old
    assert "\\\\DMKASIR\\LX300 Gudang" in result and not any(h.startswith("\\\\MATI") for h in result)


def test_4_name_typed_manual_plus_diff_letter():
    bridge._PRINTER_OPENED.clear()
    assert bridge.printer_available("\\\\GUDANG2\\LX310"), "not in the list, but Windows can open it"
    assert bridge.printer_available("\\\\dmkasir\\epson l3210 series"), "upper/lower case difference"
    assert not bridge.printer_available("\\\\TIDAK\\ADA")
    assert not bridge.printer_available("")


def test_5_printer_receipt_small_win32raw():
    cfg = {"backend": "win32raw", "printer_name": "\\\\DMKASIR\\EPSON L3210 Series"}
    assert bridge.printer_is_reachable(cfg)
    from escpos import printer as esc
    tier = bridge._win32raw_wide(esc)
    for name in ("\\\\DMKASIR\\EPSON L3210 Series", "\\\\GUDANG2\\LX310", "\\\\dmkasir\\epson l3210 series"):
        p = tier.__new__(tier)
        p.printer_name = name
        assert name in p.printers, f"escpos checks 'printer_name in printers' before opening: {name}"
    p = tier.__new__(tier)
    p.printer_name = "\\\\TIDAK\\ADA"
    assert "\\\\TIDAK\\ADA" not in p.printers


def test_6_printer_dot_matrix_network():
    sent = []
    original, original_escp = dotmatrix.send_raw, dotmatrix.to_escp
    dotmatrix.send_raw = lambda name, content, title: sent.append(name)
    dotmatrix.to_escp = lambda doc, *arg, **kw: b"x"     # what is tested: the printer check
    try:
        doc = {"title": "test", "page": [[[["A", False]]]], "cpi": 10, "lpi": 6, "line_page": 33,
               "margin_lower": 0, "margin_left_mm": 0, "quality": "draft"}
        try:
            content = dotmatrix.to_escp(doc)
        except Exception:
            content = b"x"
        for name in ("\\\\DMKASIR\\LX300 Gudang", "\\\\GUDANG2\\LX310"):
            dotmatrix._last.clear()
            bridge._PRINTER_OPENED.clear()
            FAKE.can_opened.add("\\\\DMKASIR\\LX300 Gudang")
            cfg = {"dotmatrix_active": True, "dotmatrix_printer": name, "dotmatrix_anti_double_seconds": 0}
            try:
                dotmatrix.print_job(doc, cfg)
            except RuntimeError as exc:
                raise AssertionError(f"{name} should be usable: {exc}")
        assert sent == ["\\\\DMKASIR\\LX300 Gudang", "\\\\GUDANG2\\LX310"], sent
        dotmatrix._last.clear()
        try:
            dotmatrix.print_job(doc, {"dotmatrix_active": True, "dotmatrix_printer": "\\\\TIDAK\\ADA", "dotmatrix_anti_double_seconds": 0})
            raise AssertionError("a missing printer must be refused with a clear message")
        except RuntimeError as exc:
            assert "does not exist in Windows" in str(exc)
    finally:
        dotmatrix.send_raw, dotmatrix.to_escp = original, original_escp
    del content


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("PASS", t.__name__)
    print(f"\nALL WINDOWS PRINTER TESTS PASSED ({len(tests)})")
