"""Printer connection routes (connection.py, bridge open_printer) with fake printers: local socket, device files,
fake lp (CUPS), fake Windows queue. Run: python tests/test_connection.py"""
import os, socket, stat, sys, tempfile, threading, time, types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp())
os.environ["DMPOS_DATA_DIR"] = str(DATA)
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)
sys.path.insert(0, str(ROOT / "app"))
import connection  # noqa: E402
import odoo_epos_bridge as bridge  # noqa: E402
import dotmatrix as dm  # noqa: E402
from paths import APP_NAME  # noqa: E402

TEST_TITLE = f"TEST {APP_NAME.upper()}".encode()   # title of the large printer test page


def cfg(**kw):
    c = dict(bridge.DEFAULT_CONFIG, profile="TM-U220B", printer_open_retries=1, printer_open_retry_delay=0.1,
             purge_stale_buffer=True)
    c.update(kw)
    return c


class PrinterMock:
    """Fake network printer: receives data; answers DLE EOT n with the configured status."""

    def __init__(self, status=None, host="127.0.0.1", family=socket.AF_INET):
        self.status = status or {}
        self.data = bytearray()
        self.connections = 0
        self.s = socket.socket(family, socket.SOCK_STREAM)
        self.s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.s.bind((host, 0))
        self.s.listen(8)
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                k, _ = self.s.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self._client, args=(k,), daemon=True).start()

    def _client(self, k):
        with k:
            k.settimeout(5)
            rest = b""
            while True:
                try:
                    b = k.recv(4096)
                except OSError:
                    return
                if not b:
                    return
                self.data += b
                rest += b
                while b"\x10\x04" in rest and len(rest) >= rest.index(b"\x10\x04") + 3:
                    i = rest.index(b"\x10\x04")
                    n = rest[i + 2]
                    rest = rest[i + 3:]
                    if n in self.status:
                        k.sendall(bytes([self.status[n]]))

    def wait_for(self, content: bytes, seconds: float = 3.0) -> bool:
        """Data is received in another thread: wait until `content` arrives."""
        limit = time.monotonic() + seconds
        while content not in self.data and time.monotonic() < limit:
            time.sleep(0.02)
        return content in self.data

    def close(self):
        self.s.close()


def test_1_default_serial_same_using_escpos_old():
    """Without the serial keys in config.json, the COM port opens exactly as with escpos 3.1 defaults."""
    assert connection.control_flow(None) == {"xonxoff": False, "rtscts": False, "dsrdtr": True}
    assert connection.control_flow("rtscts") == {"xonxoff": False, "rtscts": True, "dsrdtr": False}
    assert connection.control_flow("none") == {"xonxoff": False, "rtscts": False, "dsrdtr": False}
    dev = bridge.open_printer(cfg(backend="serial", serial_device="COM9"))
    assert (dev.devfile, dev.baudrate, dev.bytesize, dev.parity, dev.stopbits) == ("COM9", 9600, 8, "N", 1)
    assert (dev.xonxoff, dev.dsrdtr, dev.rtscts, dev.write_timeout) == (False, True, False, 30)
    dev = bridge.open_printer(cfg(backend="serial", serial_device="COM4", serial_baudrate=38400, serial_bytesize=7,
                                  serial_parity="e", serial_stopbits=2, serial_flow="rtscts",
                                  serial_write_timeout=0))
    assert (dev.baudrate, dev.bytesize, dev.parity, dev.stopbits, dev.rtscts, dev.dsrdtr) == (38400, 7, "E", 2, True, False)
    assert dev.write_timeout is None, "0 = no write timeout"


def test_2_network_ipv4_name_host_ipv6_plus_text():
    p = PrinterMock()
    try:
        for host in ("127.0.0.1", "localhost", " 127.0.0.1 "):
            p.data.clear()
            ok = bridge.execute_text({"dmpos_text": 2, "letterhead": ["TEST SHOP"], "line": [], "detail": []},
                                     cfg(backend="network", printer_host=host, printer_port=p.port))
            assert ok and p.wait_for(b"TEST SHOP"), (host, bytes(p.data[:80]))
    finally:
        p.close()
    if socket.has_ipv6:
        try:
            p6 = PrinterMock(host="::1", family=socket.AF_INET6)
        except OSError:
            print("  (IPv6 not available on this machine, skipped)")
            return
        try:
            for host in ("::1", "[::1]"):
                p6.data.clear()
                bridge.execute_text({"dmpos_text": 2, "letterhead": ["IPV6"], "line": [], "detail": []},
                                    cfg(backend="network", printer_host=host, printer_port=p6.port))
                assert p6.wait_for(b"IPV6"), host
        finally:
            p6.close()


def test_3_printer_dead_fast_failed_plus_attempt_repeat_correct_correct_opening():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                               # free port: the connection is refused
    c = cfg(backend="network", printer_host="127.0.0.1", printer_port=port, printer_open_retries=3,
            printer_open_retry_delay=0.3, printer_timeout=1)
    start = time.monotonic()
    try:
        bridge.open_printer_with_retry(c)
        raise AssertionError("a dead printer must fail when OPENED (not later in the middle of printing)")
    except Exception as exc:
        assert "could not be reached" in str(exc) or "Could not" in str(exc), exc
    assert time.monotonic() - start < 5, "three attempts, not waiting 60 seconds per attempt"

    # the printer only comes on AFTER the first attempt: the retry succeeds
    alive = {}

    def enable():
        time.sleep(0.4)
        t = socket.socket()
        t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        t.bind(("127.0.0.1", port))
        t.listen(1)
        alive["s"] = t
    threading.Thread(target=enable, daemon=True).start()
    dev = bridge.open_printer_with_retry(c)
    try:
        assert dev._device, "connection already open"
    finally:
        dev.close()
        bridge.release_device()
        alive["s"].close()


def test_4_file_device_plus_lpt():
    lane = DATA / "lp0.bin"
    ok = bridge.execute_text({"dmpos_text": 2, "letterhead": ["VIA FILE"], "line": [], "detail": []},
                             cfg(backend="file", file_device=str(lane)))
    assert ok and b"VIA FILE" in lane.read_bytes()
    assert connection.exists_device(str(lane)) and not connection.exists_device(str(DATA / "missing"))
    assert bridge.printer_is_reachable(cfg(backend="file", file_device=str(lane)))


def _lp_mock() -> Path:
    folder = Path(tempfile.mkdtemp())
    output = folder / "jobs"
    script = folder / "lp"
    script.write_text(f'#!/bin/sh\necho "$@" >> "{output}.argv"\ncat >> "{output}"\necho DONE >> "{output}"\n')
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    os.environ["PATH"] = f"{folder}{os.pathsep}{os.environ['PATH']}"
    return output


def test_5_cups_one_job_raw_per_receipt():
    if sys.platform == "win32":
        print("  (CUPS: not Windows, skipped)")
        return
    output = _lp_mock()
    ok = bridge.execute_text({"dmpos_text": 2, "letterhead": ["VIA CUPS"], "line": [], "detail": []},
                             cfg(backend="cups", printer_name="TM-U220"))
    content = output.read_bytes()
    assert ok and b"VIA CUPS" in content and content.count(b"DONE") == 1, "the whole receipt = ONE lp job"
    argv = output.with_suffix(".argv").read_text()
    assert "-d TM-U220" in argv and "-o raw" in argv, argv
    try:
        connection.send_cups("", b"x")
        raise AssertionError("an empty queue must be refused")
    except RuntimeError:
        pass


def test_6_dot_matrix_via_network_file_cups():
    doc = dm.page_trial()
    p = PrinterMock()
    try:
        dm._last.clear()
        h = dm.print_job(doc, cfg(dotmatrix_active=True, dotmatrix_backend="network", dotmatrix_host="127.0.0.1",
                              dotmatrix_port=p.port, dotmatrix_anti_double_seconds=0))
        assert p.wait_for(b"\x0c")
        assert h["page"] == 1 and p.data.startswith(b"\x1b@") and TEST_TITLE in p.data and b"\x0c" in p.data
    finally:
        p.close()
    lane = DATA / "lpt1.bin"
    dm._last.clear()
    dm.print_job(doc, cfg(dotmatrix_active=True, dotmatrix_backend="file", dotmatrix_file=str(lane),
                      dotmatrix_anti_double_seconds=0))
    assert TEST_TITLE in lane.read_bytes()
    if sys.platform != "win32":
        output = _lp_mock()
        dm._last.clear()
        dm.print_job(doc, cfg(dotmatrix_active=True, dotmatrix_backend="cups", dotmatrix_printer="LX310",
                          dotmatrix_anti_double_seconds=0))
        assert TEST_TITLE in output.read_bytes()
    for error, message in ((dict(dotmatrix_backend="network", dotmatrix_host=""), "not chosen yet"),
                         (dict(dotmatrix_backend="serial", dotmatrix_serial_device=""), "not chosen yet"),
                         (dict(dotmatrix_backend="bogus"), "unknown")):
        try:
            dm.print_job(doc, cfg(dotmatrix_active=True, **error))
            raise AssertionError(error)
        except ValueError as exc:
            assert message in str(exc), exc


def test_7_status_esc_pos_without_printing():
    assert connection.status_legit(0x16) and connection.status_legit(0x12) and not connection.status_legit(0x00)
    assert connection.unpack_status({1: 0x16, 2: 0x12, 4: 0x12}) == ["printer ANSWERS: online", "paper present"]
    expired = connection.unpack_status({1: 0x1E, 2: 0x32, 4: 0x72})
    assert "offline" in expired[0] and "stopped because of PAPER OUT" in expired and "sensor: paper OUT" in expired, expired
    assert "printer cover OPEN" in connection.unpack_status({1: 0x1E, 2: 0x16, 4: 0x12})
    assert "does not answer" in connection.unpack_status({1: None})[0]

    p = PrinterMock(status={1: 0x16, 2: 0x12, 4: 0x12})
    try:
        result = bridge.inspect_status(cfg(backend="network", printer_host="127.0.0.1", printer_port=p.port))
        assert result == ["connected to the printer", "printer ANSWERS: online", "paper present"], result
        assert b"\x10\x04\x01" in p.data and b"\x1b@" not in p.data, "only asks, does not print/reset"
    finally:
        p.close()
    mute = PrinterMock(status={})
    try:
        start = time.monotonic()
        result = bridge.inspect_status(cfg(backend="network", printer_host="127.0.0.1", printer_port=mute.port))
        assert "does not answer" in result[1] and time.monotonic() - start < 4, (result, time.monotonic() - start)
    finally:
        mute.close()
    assert "NOT connected" in bridge.inspect_status(cfg(backend="network", printer_host="127.0.0.1",
                                                         printer_port=1, printer_timeout=1))[0]


def test_8_search_printer():
    p = PrinterMock()
    try:
        assert ("127.0.0.1", p.port) in connection.scan_port([("127.0.0.1", p.port), ("127.0.0.1", 1)], connect_timeout=0.5)
        start = time.monotonic()
        result = connection.search_printer(cfg(printer_host="127.0.0.1", printer_port=p.port), trial_serial=False,
                                     scan_network=False, limit_seconds=3)
        assert time.monotonic() - start < 6
        network = [k for k in result if k.kind == "network"]
        assert network and network[0].port == p.port and "address in the current settings" in network[0].notes
        assert network[0].settings("receipt") == {"backend": "network", "printer_host": "127.0.0.1", "printer_port": p.port}
        assert network[0].settings("dotmatrix") == {"dotmatrix_backend": "network", "dotmatrix_host": "127.0.0.1",
                                                    "dotmatrix_port": p.port}
        assert p.data == b"", "the network search only opens and closes connections, without sending data"
    finally:
        p.close()
    k = connection.Candidate("serial", "COM5", baud=19200)
    assert k.settings("receipt") == {"backend": "serial", "serial_device": "COM5", "serial_baudrate": 19200}
    assert k.settings("dotmatrix") == {"dotmatrix_backend": "serial", "dotmatrix_serial_device": "COM5",
                                      "dotmatrix_serial_baudrate": 19200}
    assert connection.Candidate("win32raw", "\\\\SRV\\LX").settings("dotmatrix") == {
        "dotmatrix_backend": "win32raw", "dotmatrix_printer": "\\\\SRV\\LX"}
    assert connection._score_name("EPSON TM-U220 Receipt") > connection._score_name("Microsoft Print to PDF")


def test_9_windows_xps_pass_plus_driver():
    """v4/XPS driver: StartDocPrinter uses XPS_PASS; ordinary drivers stay RAW (fake queue)."""
    assert connection.type_data_windows("anything") == ("RAW" if sys.platform != "win32" else connection.type_data_windows("anything"))
    notes = []
    fake = types.ModuleType("win32print")
    fake.PRINTER_ENUM_LOCAL, fake.PRINTER_ENUM_CONNECTIONS, fake.PRINTER_ENUM_NAME = 2, 4, 8
    fake.EnumPrinters = lambda flags, name, level: [{"pPrinterName": "TM v4"}, {"pPrinterName": "TM v3"}]
    fake.OpenPrinter = lambda name: name
    fake.StartDocPrinter = lambda h, level, info: notes.append((h, info[2])) or 1
    fake.StartPagePrinter = fake.EndPagePrinter = fake.EndDocPrinter = fake.ClosePrinter = lambda h: None
    fake.WritePrinter = lambda h, data: len(data)
    fake.GetDefaultPrinter = lambda: "TM v3"
    pywintypes = types.ModuleType("pywintypes")
    pywintypes.error = OSError
    original = {k: sys.modules.get(k) for k in ("win32print", "pywintypes")}
    sys.modules.update({"win32print": fake, "pywintypes": pywintypes})
    original_xps, original_cache = connection.driver_xps, bridge._CACHE_PRINTER
    connection.driver_xps = lambda name: name == "TM v4"
    bridge._CACHE_PRINTER = connection.CacheTime(5.0)
    try:
        from escpos import printer as esc
        from escpos.escpos import Escpos
        import escpos.printer.win32raw as w32
        w32.win32print, w32.pywintypes = fake, pywintypes
        tier = bridge._win32raw_wide(esc)
        for name, expect in (("TM v4", "XPS_PASS"), ("TM v3", "RAW")):
            dev = tier.__new__(tier)
            Escpos.__init__(dev, profile="TM-U220B")
            dev.printer_name, dev.job_name, dev._device = name, "", False
            dev.open()
            assert notes[-1] == (name, expect), notes
        connection.send_raw_windows.__globals__["IS_WINDOWS"] = True
        connection.send_raw_windows("TM v4", b"x", "test")
        assert notes[-1] == ("TM v4", "XPS_PASS")
    finally:
        connection.IS_WINDOWS = sys.platform == "win32"
        connection.driver_xps, bridge._CACHE_PRINTER = original_xps, original_cache
        for k, v in original.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_10_printer_via_driver_rejecting_text_using_neat():
    c = cfg(backend="win32gdi", printer_name="Printer Kantor")
    try:
        bridge.execute_text({"dmpos_text": 2, "letterhead": ["X"], "line": [], "detail": []}, c)
        raise AssertionError("a text receipt to a printer through a driver must be refused (Odoo then prints an image)")
    except ValueError as exc:
        assert "image" in str(exc)
    for tool in (bridge.trial_text, bridge.reset_printer, bridge.calibrate):
        try:
            tool(c)
            raise AssertionError(tool.__name__)
        except RuntimeError as exc:
            assert "driver" in str(exc)
    assert connection.width_gdi_mm({}) == 72.0
    assert connection.width_gdi_mm({"calibration_width_mm": 63.4}) == 63.4
    assert connection.width_gdi_mm({"gdi_width_mm": 48, "calibration_width_mm": 63.4}) == 48


def test_11_listing_printer_saved_briefly():
    calls = []
    original = bridge._list_printers
    bridge._list_printers = lambda network, extra: calls.append(network) or ["A"]
    bridge._CACHE_PRINTER.clear()
    try:
        for _ in range(20):
            assert bridge.list_printers() == ["A"]
        assert calls == [False], "called on every print job: once per 5 seconds is enough"
        bridge.list_printers(network=True)
        assert calls == [False, True], "the Refresh button always reads again"
    finally:
        bridge._list_printers = original
        bridge._CACHE_PRINTER.clear()


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items(), key=lambda kv: int(kv[0].split("_")[1])
                                  if kv[0].startswith("test_") else 0) if k.startswith("test_")]
    failures = 0
    for t in tests:
        try:
            t()
            print("PASS ", t.__name__)
        except Exception as exc:
            failures += 1
            import traceback
            traceback.print_exc()
            print("FAIL ", t.__name__, exc)
    print(f"\n{failures} CONNECTION TESTS FAILED" if failures else f"\nALL CONNECTION TESTS PASSED ({len(tests)})")
    sys.exit(1 if failures else 0)
