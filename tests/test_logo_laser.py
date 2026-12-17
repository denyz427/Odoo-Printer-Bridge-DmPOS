"""Capabilities query, large printer logo (payload v3), ESC/P / IBM / plain text, laser PDF, IPP / LPR against fake
servers, small receipt logo and escpos cache. Printer data is captured. Logo contract:
tests/fixtures/payload_dotmatrix_logo.json (from dm_invoice_do_format's renderer). Run: python tests/test_logo_laser.py"""
import base64, copy, http.client, http.server, json, os, socket, socketserver, sys, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp())
os.environ["DMPOS_DATA_DIR"] = str(DATA)
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)
sys.path.insert(0, str(ROOT / "app"))
import dotmatrix as dm  # noqa: E402
import connection  # noqa: E402
import laser  # noqa: E402
import odoo_epos_bridge as bridge  # noqa: E402

ODOO = "https://toko.odoo.com"
FIX = ROOT / "tests" / "fixtures"
LOGO = json.loads((FIX / "payload_dotmatrix_logo.json").read_text())
INVOICE = json.loads((FIX / "payload_dotmatrix_invoice.json").read_text())
SENT: list = []
dm.send_raw = lambda name, data, title: SENT.append(("raw", name, data))
dm.send_connection = lambda cfg, data, title: SENT.append(("connection", cfg.get("dotmatrix_backend"), data))
dm.send_gdi = lambda name, doc, title: SENT.append(("gdi", name, doc))
dm.listing_printer = lambda: ["EPSON LX-310"]
PRINTOUT_LASER: list = []
laser.printout_windows = lambda name, pdf, title: PRINTOUT_LASER.append(("windows", name, pdf, title)) or 2
laser.send_ipp = lambda address, pdf, title, fmt, deadline: PRINTOUT_LASER.append(("ipp", address, pdf, fmt))
bridge.execute = lambda actions, cfg: (_ for _ in ()).throw(AssertionError("receipt printer touched"))
ORIGINAL_EXECUTE_TEXT = bridge.execute_text
bridge.execute_text = lambda data, cfg: (_ for _ in ()).throw(AssertionError("receipt printer touched"))


def cfg(**kw):
    c = dict(bridge.DEFAULT_CONFIG, dotmatrix_active=True, dotmatrix_printer="EPSON LX-310",
             dotmatrix_anti_double_seconds=0)
    c.update(kw)
    return c


def body(data) -> bytes:
    return json.dumps(data).encode()


def logo_using(**with_changes):
    d = copy.deepcopy(LOGO)
    d["logo"].update(with_changes)
    return d


def pdf_example(pages: int = 1) -> bytes:
    """A small valid PDF with n A4 pages."""
    kids = " ".join(f"{3 + i} 0 R" for i in range(pages))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode()]
    objs += [b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] >>"] * pages
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    return bytes(out)


# Capabilities
def test_1_capability_since_settings():
    k = bridge.capabilities(cfg())
    assert k == {"logo_big": True, "logo_small": True, "laser": False}, k
    assert bridge.capabilities(cfg(dotmatrix_active=False))["logo_big"] is False
    assert bridge.capabilities(cfg(dotmatrix_emulation="text"))["logo_big"] is False
    assert bridge.capabilities(cfg(dotmatrix_emulation="ibm"))["logo_big"] is True
    assert bridge.capabilities(cfg(dotmatrix_emulation="ibm", dotmatrix_needle=24))["logo_big"] is False
    assert bridge.capabilities(cfg(dotmatrix_needle=24))["logo_big"] is True
    assert bridge.capabilities(cfg(dotmatrix_backend="win32gdi", dotmatrix_emulation="text"))["logo_big"] is True
    assert bridge.capabilities(cfg(backend="win32gdi"))["logo_small"] is False
    assert bridge.capabilities(cfg(receipt_active=False))["logo_small"] is False
    assert bridge.capabilities(cfg(laser_active=True, laser_backend="ipp", laser_ipp_url="ipp://10.0.0.5/ipp/print"))["laser"]
    assert not bridge.capabilities(cfg(laser_active=True, laser_backend="ipp", laser_ipp_url=""))["laser"]
    # the Windows driver needs PDFium + pywin32: Windows only
    assert bridge.capabilities(cfg(laser_active=True, laser_printer="EPSON L3210"))["laser"] is laser.can_pdf_windows()
    assert bridge.ask_capability(b'{"ask": "capabilities", "dmpos_dotmatrix": 2}')
    assert not bridge.ask_capability(b'{"ask": "lain"}') and not bridge.ask_capability(b"<epos/>")
    assert not bridge.ask_capability(b'{"ask": "capabilities", "x": "' + b"a" * 600 + b'"}')


# Logo: checks
def test_2_payload_logo_since_addon_odoo_accepted():
    doc = dm.read_request(body(LOGO))
    lg = doc["logo"]
    assert lg and lg["width"] == LOGO["logo"]["width"] and len(lg["gray"]) == lg["w"] * lg["h"], {k: v for k, v in lg.items() if k != "gray"}
    # version 2 is still accepted, without a logo
    assert dm.read_request(body(INVOICE))["logo"] is None


def test_3_payload_logo_no_reasonable_rejected():
    gray_short = base64.b64encode(b"\x00" * 10).decode()
    error = [
        logo_using(height=7), logo_using(width=1), logo_using(width=41), logo_using(w=999), logo_using(h=7),
        logo_using(gray=gray_short), logo_using(gray="not base64!!"), logo_using(line=40), logo_using(column=-1),
        logo_using(height=True), {**LOGO, "logo": "x"}, {k: v for k, v in LOGO.items() if k != "logo"},
    ]
    for d in error:
        try:
            dm.read_request(body(d))
        except ValueError:
            continue
        raise AssertionError(f"must be refused: { {k: v for k, v in d.get('logo', {}).items() if k != 'gray'} if isinstance(d.get('logo'), dict) else d.get('logo')}")
    # logo box overwrites text: refused (the image must not cover characters)
    d = copy.deepcopy(LOGO)
    d["page"][0][LOGO["logo"]["line"]] = [["XXXXXXXXXXXXXXXXXXXX", False]]
    try:
        dm.read_request(body(d)); raise AssertionError("a box over text must be refused")
    except ValueError as exc:
        assert "overwrite" in str(exc)


# Logo: printer data
def _forward(content: bytes) -> list[int]:
    """All n of ESC J n, in order."""
    out, i = [], 0
    while (i := content.find(b"\x1bJ", i)) >= 0:
        out.append(content[i + 2]); i += 3
    return out


def test_4_escp_logo_two_sweep_distance_line_steady():
    doc = dm.read_request(body(LOGO))
    lg, n_pg = doc["logo"], len(doc["page"])
    for needle, uom_line in ((9, 36), (24, 30)):                       # 1/6 inch: 36/216, 30/180
        content = dm.to_escp(doc, pins=needle)
        column = lg["width"] * 12                                          # 10 cpi: 12 dots per character
        command = b"\x1b*\x01" + bytes([column & 0xFF, column >> 8])
        assert content.count(command) >= lg["height"] * n_pg, (needle, content.count(command))
        forward = _forward(content)
        assert len(forward) == 2 * lg["height"] * n_pg, forward
        for k in range(0, len(forward), 2):
            assert forward[k] == 24 and forward[k] + forward[k + 1] == uom_line, (needle, forward[k:k + 2])
        # other lines stay CR LF; number of line feeds + logo lines = number of lines of all pages
        assert content.count(b"\r\n") + lg["height"] * n_pg == sum(len(h) for h in doc["page"]) + doc["margin_upper"] * n_pg
        # images one-way (default) only on the logo lines, text stays two-way
        assert content.count(dm.ONE_DIRECTION_ON) == n_pg and content.count(dm.ONE_DIRECTION_OFF) == n_pg
        assert not dm.to_escp(doc, image_one_direction=False, pins=needle).count(dm.ONE_DIRECTION_ON)
    # text next to the logo is still printed whole and bold stays bold
    text_letterhead = "".join(t for t, _ in doc["page"][0][lg["line"]])[lg["column"] + lg["width"]:].strip()
    assert text_letterhead and text_letterhead.split()[0].encode() in dm.to_escp(doc)


def test_5_without_logo_same_identical_using_version_2():
    doc3 = dm.read_request(body(LOGO))
    doc2 = dict(doc3, logo=None)
    regular = dm.to_escp(doc2)
    assert b"\x1b*" not in regular and b"\x1bJ" not in regular
    d = copy.deepcopy(LOGO); d["dmpos_dotmatrix"] = 2; del d["logo"]
    assert dm.to_escp(dm.read_request(body(d))) == regular


def test_6_ribbon_logo_dot_black_white():
    doc = dm.read_request(body(LOGO))
    ribbon = dm.ribbon_logo(doc["logo"], 10, 6, 9)
    assert len(ribbon) == doc["logo"]["height"]
    upper, lower, a, b = ribbon[0]
    assert len(upper) == len(lower) == doc["logo"]["width"] * 12 and (a, b) == (24, 12)
    assert any(upper), "the sample logo has black dots"
    assert all(v & 0x0F == 0 for v in lower), "second pass with 9 pins: only the top 4 dots are used"
    try:
        dm.ribbon_logo(doc["logo"], 10, 8, 24); raise AssertionError("24 pins + 8 lpi must be refused")
    except ValueError:
        pass
    # a clean white image -> no dots
    white = dict(doc["logo"], gray=b"\xff" * (doc["logo"]["w"] * doc["logo"]["h"]))
    assert not any(any(p[0]) or any(p[1]) for p in dm.ribbon_logo(white, 10, 6, 9))


def test_7_ibm_plus_text_plain():
    doc = dm.read_request(body(INVOICE))
    ibm = dm.to_ibm(doc)
    assert not ibm.startswith(b"\x1b@") and dm.PITCH_IBM[doc["cpi"]] in ibm[:4], ibm[:12]
    assert dm.LPI_IBM[doc["lpi"]] in ibm[:12] and b"\x1bC" + bytes([doc["line_page"]]) in ibm[:20]
    doc_logo = dm.read_request(body(LOGO))
    assert b"\x1bL" in dm.to_ibm(doc_logo) and b"\x1b*" not in dm.to_ibm(doc_logo)
    plain = dm.to_text_plain(doc)
    assert b"\x1b" not in plain and plain.count(b"\x0c") == len(doc["page"])
    assert all(32 <= c < 127 or c in (13, 10, 12) for c in plain)
    # to_printer chooses by the settings; default ESC/P = to_escp
    assert dm.to_printer(doc, cfg()) == dm.to_escp(doc)
    assert dm.to_printer(doc, cfg(dotmatrix_emulation="ibm")) == ibm
    assert dm.to_printer(doc, cfg(dotmatrix_emulation="TEXT")) == plain
    assert dm.to_printer(doc, cfg(dotmatrix_emulation="weird")) == dm.to_escp(doc)
    assert dm.to_printer(doc, cfg(dotmatrix_one_direction=True)) == dm.to_escp(doc, True)


def test_8_printout_logo_according_capability_printer():
    doc = dm.read_request(body(LOGO))
    SENT.clear()
    dm.print_job(doc, cfg())
    assert SENT[-1][0] == "raw" and b"\x1b*\x01" in SENT[-1][2]
    for c in (cfg(dotmatrix_emulation="text"), cfg(dotmatrix_emulation="ibm", dotmatrix_needle=24)):
        try:
            dm.print_job(doc, c); raise AssertionError("a printer language without images must refuse a logo (400)")
        except ValueError:
            pass
    d8 = copy.deepcopy(LOGO); d8["lpi"] = 8; d8["line_page"] = 44
    doc8 = dm.read_request(body(logo_using_lpi8(d8)))
    try:
        dm.print_job(doc8, cfg(dotmatrix_needle=24)); raise AssertionError("24 pins at 8 lpi must refuse a logo")
    except ValueError:
        pass
    dm.print_job(doc8, cfg())                                                   # 9 pins at 8 lpi: 24 + 3 = 27/216
    assert all(n in (24, 3) for n in _forward(SENT[-1][2]))
    # Windows driver: the whole document (with logo) to the drawer
    dm.print_job(doc, cfg(dotmatrix_backend="win32gdi"))
    assert SENT[-1][0] == "gdi" and SENT[-1][2]["logo"]
    # IPP / LPR / direct USB through send_connection
    for kind, key in (("ipp", {"dotmatrix_ipp_url": "ipp://10.0.0.9/ipp/print"}), ("lpr", {"dotmatrix_host": "10.0.0.9"}),
                         ("usbprint", {"dotmatrix_usbprint": "\\\\?\\usb#vid_04b8&pid_0005"})):
        dm.print_job(dm.read_request(body(INVOICE)), cfg(dotmatrix_backend=kind, **key))
        assert SENT[-1][:2] == ("connection", kind), SENT[-1][:2]


def logo_using_lpi8(d):
    """Example at 8 lines per inch: the image height adapts (height / 8 inch x 240)."""
    lg = d["logo"]
    h = round(lg["height"] / 8 * 240)
    lg["gray"] = base64.b64encode(b"\x80" * (lg["w"] * h)).decode()
    lg["h"] = h
    return d


# Over HTTP
def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def start(**overrides):
    c = cfg(use_tls=False, listen_host="127.0.0.1", listen_port=free_port(), allowed_origins=[ODOO])
    c.update(overrides)
    httpd = bridge.build_server(c)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, c


def post(c, data: bytes, path, origin=ODOO, kind="application/json"):
    k = http.client.HTTPConnection("127.0.0.1", c["listen_port"], timeout=10)
    headers = {"Content-Type": kind}
    if origin:
        headers["Origin"] = origin
    k.request("POST", path, body=data, headers=headers)
    r = k.getresponse(); content = r.read(); k.close()
    return r.status, content


def test_9_capability_plus_laser_via_http():
    SENT.clear(); PRINTOUT_LASER.clear()
    httpd, c = start(laser_active=True, laser_backend="ipp", laser_ipp_url="ipp://10.0.0.5/ipp/print",
                     laser_anti_double_seconds=5)
    try:
        ask = b'{"ask": "capabilities", "dmpos_laser": 1}'
        for lane in ("/dmpos/laser", "/dmpos/dotmatrix", "/cgi-bin/epos/service.cgi"):
            status, content = post(c, ask, lane, kind="text/plain")
            j = json.loads(content)
            assert status == 200 and j["success"] and j["capabilities"]["laser"] and j["capabilities"]["logo_big"], (lane, content)
        assert not SENT and not PRINTOUT_LASER, "a question must not print anything"
        status, _ = post(c, ask, "/dmpos/laser", origin="https://site-malicious.example", kind="text/plain")
        assert status == 403
        pdf = pdf_example(2)
        status, content = post(c, pdf, "/dmpos/laser?title=P00001", kind="application/pdf")
        j = json.loads(content)
        assert status == 200 and j["success"] and j["page"] == 2 and not j["double"], content
        assert PRINTOUT_LASER == [("ipp", "ipp://10.0.0.5/ipp/print", pdf, "application/pdf")], PRINTOUT_LASER
        status, content = post(c, pdf, "/dmpos/laser?title=P00001", kind="application/pdf")
        assert json.loads(content)["double"] and len(PRINTOUT_LASER) == 1, "a double click prints once"
        status, content = post(c, b"MZ\x90\x00 not pdf", "/dmpos/laser", kind="application/pdf")
        assert status == 400 and len(PRINTOUT_LASER) == 1, content
        status, content = post(c, b"%PDF-1.4 damaged no end", "/dmpos/laser", kind="application/pdf")
        assert status == 400
        status, _ = post(c, pdf, "/dmpos/laser", origin="https://site-malicious.example", kind="application/pdf")
        assert status == 403 and len(PRINTOUT_LASER) == 1
    finally:
        httpd.shutdown(); httpd.server_close()
    httpd, c = start(laser_active=False)
    try:
        status, content = post(c, pdf_example(), "/dmpos/laser", kind="application/pdf")
        assert status == 409 and "not enabled" in json.loads(content)["error"]
        status, content = post(c, b'{"ask": "capabilities"}', "/dmpos/laser", kind="text/plain")
        assert json.loads(content)["capabilities"]["laser"] is False
    finally:
        httpd.shutdown(); httpd.server_close()


def test_10_logo_via_http_plus_dmpos_old_steady_safe():
    SENT.clear()
    httpd, c = start(dotmatrix_emulation="text")
    try:
        status, content = post(c, body(LOGO), "/dmpos/dotmatrix")
        assert status == 400 and not SENT, "plain text refuses a logo -> Odoo resends without a logo"
        d2 = copy.deepcopy(LOGO); d2["dmpos_dotmatrix"] = 2; del d2["logo"]
        status, content = post(c, body(d2), "/dmpos/dotmatrix")
        assert status == 200 and SENT and b"\x1b" not in SENT[-1][2], content
    finally:
        httpd.shutdown(); httpd.server_close()


def test_11_pdf_inspected_before_printed():
    pdf = pdf_example(1)
    assert laser.read_pdf(pdf) == pdf
    for error in (b"", b"MZ" + b"\x00" * 50, b"%PDF-1.7\n" + b"x" * 5000, b"\x00" * (laser.MAX_PDF + 1)):
        try:
            laser.read_pdf(error); raise AssertionError("must be refused")
        except ValueError:
            pass
    assert laser.title_since("/dmpos/laser?title=BILL%2F2026%2F10%2F0001") == "BILL/2026/10/0001"
    assert laser.title_since("/dmpos/laser?title=%1b%5B2Jx") == "[2Jx"
    try:
        import pypdfium2  # noqa: F401
        assert laser.amount_page(pdf_example(3)) == 3
        try:
            laser.amount_page(b"%PDF-1.4 damaged\n%%EOF"); raise AssertionError("a damaged PDF must be refused")
        except ValueError:
            pass
    except ImportError:
        print("  (pypdfium2 not installed: page count not tested)")
    PRINTOUT_LASER.clear()
    result = laser.print_job(pdf, "PO", cfg(laser_active=True, laser_printer="EPSON L3210", laser_anti_double_seconds=0))
    assert PRINTOUT_LASER[-1][:2] == ("windows", "EPSON L3210") and result["page"] == 2


# IPP and LPR
class _IPP(http.server.BaseHTTPRequestHandler):
    received: list = []
    status = 0x0000

    def do_POST(self):
        n = int(self.headers["Content-Length"])
        _IPP.received.append((self.path, self.headers["Content-Type"], self.rfile.read(n)))
        reply = b"\x01\x01" + _IPP.status.to_bytes(2, "big") + b"\x00\x00\x00\x01\x01\x03"
        self.send_response(200); self.send_header("Content-Type", "application/ipp")
        self.send_header("Content-Length", str(len(reply))); self.end_headers(); self.wfile.write(reply)

    def log_message(self, *a):
        pass


def test_12_ipp_print_job():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _IPP)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = f"ipp://127.0.0.1:{srv.server_port}/ipp/print"
        connection.send_ipp(url, b"%PDF-1.4 body", "PO P00001", "application/pdf")
        lane, kind, content = _IPP.received[-1]
        assert lane == "/ipp/print" and kind == "application/ipp"
        assert content[:4] == b"\x01\x01\x00\x02", content[:8]                       # IPP 1.1 Print-Job
        for word in (b"attributes-charset", b"printer-uri", url.encode(), b"job-name", b"PO P00001",
                     b"document-format", b"application/pdf"):
            assert word in content, word
        assert content.endswith(b"\x03%PDF-1.4 body")
        _IPP.status = 0x040A
        try:
            connection.send_ipp(url, b"x", "test"); raise AssertionError("an error status must become a RuntimeError")
        except RuntimeError as exc:
            assert "document type not supported" in str(exc), exc
        _IPP.status = 0
        try:
            connection.send_ipp("ftp://x/y", b"x", "test"); raise AssertionError("wrong scheme")
        except RuntimeError:
            pass
    finally:
        srv.shutdown(); srv.server_close()


def test_13_lpr():
    received: dict = {}

    class LPD(socketserver.BaseRequestHandler):
        def handle(self):
            s = self.request
            f = s.makefile("rb")
            received["antrean"] = f.readline(); s.sendall(b"\x00")
            header = f.readline(); s.sendall(b"\x00")
            n = int(header[1:].split(b" ")[0]); received["kendali"] = f.read(n + 1); s.sendall(b"\x00")
            header = f.readline(); s.sendall(b"\x00")
            n = int(header[1:].split(b" ")[0]); received["data"] = f.read(n + 1); s.sendall(b"\x00")

    srv = socketserver.ThreadingTCPServer(("127.0.0.1", 0), LPD)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        connection.send_lpr("127.0.0.1", "raw queue!", b"\x1b@HALO\x0c", "Invoice\nINV/1", srv.server_address[1])
        assert received["antrean"] == b"\x02rawqueue\n", received["antrean"]
        assert b"\nl" in received["kendali"] and b"JInvoiceINV/1\n" in received["kendali"], received["kendali"]
        assert received["data"] == b"\x1b@HALO\x0c\x00"
    finally:
        srv.shutdown(); srv.server_close()


def test_14_no_exists_file_lingering():
    """PDF and logo only in memory: no temporary file in the data folder."""
    before = set(DATA.rglob("*"))
    laser.print_job(pdf_example(), "X", cfg(laser_active=True, laser_printer="P", laser_anti_double_seconds=0))
    dm.print_job(dm.read_request(body(LOGO)), cfg())
    assert set(DATA.rglob("*")) == before


# Small receipts
def _receipt_text(**with_changes) -> dict:
    data = json.loads((FIX / "payload_text_dm_receipt.json").read_text())
    data.update(with_changes)
    return data


def _logo_receipt(w=60, h=30, width_mm=30) -> dict:
    gray = bytes(0 if (x // 10) % 2 == 0 else 255 for y in range(h) for x in range(w))     # vertical lines
    return {"gray": base64.b64encode(gray).decode(), "w": w, "h": h, "width_mm": width_mm}


def _printout_receipt(data: dict, **change_cfg) -> bytes:
    from escpos.printer import Dummy
    dev = Dummy(profile="TM-U220B")
    dev.close = lambda: None
    original = bridge.open_printer_with_retry, bridge.execute_text
    bridge.open_printer_with_retry = lambda c: dev
    bridge.execute_text = ORIGINAL_EXECUTE_TEXT
    try:
        assert ORIGINAL_EXECUTE_TEXT(bridge.parse_text_job(body(data)), cfg(**change_cfg))
    finally:
        bridge.open_printer_with_retry, bridge.execute_text = original
    return dev.output


def test_15_logo_receipt_small_plus_direction_text():
    regular = _printout_receipt(_receipt_text())
    assert b"\x1bU" not in regular, "no logo and text two-way: no direction command"
    one = _printout_receipt(_receipt_text(), text_one_direction=True)
    assert one.count(bridge.ESC_U_ON) == 1 and one.count(bridge.ESC_U_OFF) == 1
    assert one.replace(bridge.ESC_U_ON, b"").replace(bridge.ESC_U_OFF, b"") == regular, "apart from direction, the text is identical"
    withlogo = _printout_receipt(_receipt_text(logo=_logo_receipt()))
    i = withlogo.find(b"\x1bt\x00\x1b2")
    assert withlogo.startswith(regular[:i - 0][:2]) and len(withlogo) > len(regular) + 100, "logo image sent"
    initial_logo = withlogo[:i]
    assert initial_logo.count(bridge.ESC_U_ON) == 1 and initial_logo.count(bridge.ESC_U_OFF) == 1, "image one-way (default)"
    assert withlogo[i:] == regular[regular.find(b"\x1bt\x00\x1b2"):], "text after the logo is identical to without a logo"
    without_direction = _printout_receipt(_receipt_text(logo=_logo_receipt()), printout_one_direction=False)
    assert bridge.ESC_U_ON not in without_direction
    # logo in the middle: an image as wide as the paper (400 dots TM-U220B), the 30 mm logo in the middle
    img = bridge.image_logo_receipt(bridge.read_logo_receipt(_logo_receipt()), cfg())
    assert img.width == bridge.printer_width(cfg()) and img.mode == "1"
    column_black = [x for x in range(img.width) if any(img.getpixel((x, y)) == 0 for y in range(img.height))]
    middle = (column_black[0] + column_black[-1]) / 2
    assert abs(middle - img.width / 2) < img.width * 0.08, (column_black[0], column_black[-1])
    for error in (_logo_receipt(width_mm=200), _logo_receipt(w=2000), dict(_logo_receipt(), gray="xx"),
                  dict(_logo_receipt(), w=True), "logo"):
        try:
            bridge.parse_text_job(body(_receipt_text(logo=error))); raise AssertionError(f"must be refused: {error!r:.60}")
        except ValueError:
            pass


def test_16_printer_small_ipp_lpr_usb_one_job():
    """IPP / LPR / direct USB: one receipt is sent as one job when the printer is closed."""
    sent = []
    original = connection.send_ipp, connection.send_lpr, connection.send_usbprint
    connection.send_ipp = lambda url, data, title, *a: sent.append(("ipp", url, data))
    connection.send_lpr = lambda host, queue, data, title, port=515: sent.append(("lpr", f"{host}/{queue}:{port}", data))
    connection.send_usbprint = lambda lane, data: sent.append(("usbprint", lane, data))
    try:
        for c in (cfg(backend="ipp", ipp_url="ipp://10.0.0.7/ipp/print"), cfg(backend="lpr", printer_host="10.0.0.7",
                  lpr_queue="raw"), cfg(backend="usbprint", usbprint="\\\\?\\usb#vid_04b8&pid_0202")):
            dev = bridge.open_printer(c)
            dev._raw(b"\x1b@HALO")
            dev._raw(b"\n")
            assert not sent or sent[-1][0] != c["backend"], "not sent before closing"
            dev.close()
            assert sent[-1][0] == c["backend"] and sent[-1][2] == b"\x1b@HALO\n", sent[-1]
        assert sent[1][1] == "10.0.0.7/raw:515"
    finally:
        connection.send_ipp, connection.send_lpr, connection.send_usbprint = original


def test_17_cache_profile_escpos_one_file():
    """python-escpos keeps its profile cache in one folder, not a new temporary folder on every start."""
    assert os.environ["ESCPOS_CAPABILITIES_PICKLE_DIR"] == str(DATA / "cache")
    import escpos.capabilities  # noqa: F401
    assert list((DATA / "cache").glob("*.capabilities.pickle")), list((DATA / "cache").iterdir())


def test_18_page_laser_no_truncated_edge_printer():
    """Content inside the printable area stays centred at 100%; content on the unprintable edge is shifted just enough,
    and shrunk only when larger than the printable area. PDF margins and printer edges are not added up."""
    from PIL import Image
    layout = connection.layout_page
    paper, area, size = (4960, 7016), (100, 100, 4860, 6916), (4958, 7014)   # A4 600 dpi, edge 4.2 mm
    old = ((4960 - 4958) // 2, (7016 - 7014) // 2, 4958, 7014)                  # plain centred placement
    assert layout(paper, area, size, None) == old                               # blank page
    assert layout(paper, area, size, (300, 300, 4600, 6700)) == old             # content already in the printable area
    x, y, w, h = layout(paper, area, size, (300, 94, 4600, 6000))              # content 4 mm from the top of the paper
    assert (x, w, h) == (1, 4958, 7014) and y + 94 == 100, (x, y, w, h)           # moved down 5 dots only, not shrunk
    x, y, w, h = layout(paper, area, size, (40, 300, 4950, 6000))              # content too wide for the printable area
    assert w < 4958 and abs(w / 4958 - h / 7014) < 0.001, (w, h)                  # shrunk proportionally
    assert x + int(40 * w / 4958) >= 100 and x + int(4950 * w / 4958) <= 4860 + 1, (x, w)
    white = Image.new("RGB", (40, 30), "white")
    assert connection.box_ink(white) is None
    white.putpixel((5, 7), (250, 250, 250))                                       # a very light shadow = paper
    assert connection.box_ink(white) is None
    white.putpixel((9, 11), (200, 200, 200)); white.putpixel((20, 3), (0, 0, 0))
    assert connection.box_ink(white) == (9, 3, 21, 12)


def test_19_pdf_laser_windows_employing_area_printout():
    """Windows printer route (with a fake driver): content that enters the top edge is moved down, other pages do not change."""
    import io, types
    from PIL import Image, ImageDraw, ImageWin
    page = []
    for upper in (16, 400):                       # pixels from the top at 100 dpi: 16 = 4 mm, 400 = 10 cm
        img = Image.new("RGB", (827, 1169), "white")
        ImageDraw.Draw(img).rectangle([80, upper, 747, upper + 40], fill="black")
        page.append(img)
    buf = io.BytesIO()
    page[0].save(buf, "PDF", resolution=100, save_all=True, append_images=page[1:])
    consts = types.SimpleNamespace(LOGPIXELSX=88, LOGPIXELSY=90, PHYSICALWIDTH=110, PHYSICALHEIGHT=111,
                                  PHYSICALOFFSETX=112, PHYSICALOFFSETY=113, HORZRES=8, VERTRES=10)
    value = {88: 600, 90: 600, 110: 4960, 111: 7016, 112: 100, 113: 100, 8: 4760, 10: 6816}
    drawn = []

    class DC:
        def CreatePrinterDC(self, name): pass
        def GetDeviceCaps(self, k): return value[k]
        def StartDoc(self, title): pass
        def StartPage(self): pass
        def EndPage(self): pass
        def EndDoc(self): pass
        def AbortDoc(self): raise AssertionError("cancelled")
        def DeleteDC(self): pass
        def GetHandleOutput(self): return 1

    class Dib:
        def __init__(self, image): self.image = image
        def draw(self, hdc, box): drawn.append((box, self.image.size))

    keep = {k: sys.modules.get(k) for k in ("win32con", "win32ui")}
    dib_original, windows_original = getattr(ImageWin, "Dib", None), connection.IS_WINDOWS
    sys.modules["win32con"], sys.modules["win32ui"] = consts, types.SimpleNamespace(CreateDC=DC)
    ImageWin.Dib, connection.IS_WINDOWS = Dib, True
    try:
        assert connection.printout_pdf_windows("PRINTER", buf.getvalue(), "TEST", dpi_max=100) == 2
    finally:
        for k, v in keep.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        ImageWin.Dib, connection.IS_WINDOWS = dib_original, windows_original
    (k1, size1), (k2, size2) = drawn
    width, height = k2[2] - k2[0], k2[3] - k2[1]
    assert k2 == ((4960 - width) // 2 - 100, (7016 - height) // 2 - 100, (4960 - width) // 2 - 100 + width,
                  (7016 - height) // 2 - 100 + height), k2                     # page 2: plain centred placement
    upper_content = k1[1] + int(16 * (k1[3] - k1[1]) / size1[1])                      # printer dot of the topmost inked part
    assert k1[2] - k1[0] == width and 0 <= upper_content <= 1, (k1, upper_content)     # page 1: shifted in, not shrunk


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items(), key=lambda kv: int(kv[0].split("_")[1]) if kv[0].startswith("test_") else 0) if k.startswith("test_")]
    failures = 0
    for t in tests:
        try:
            t()
            print("PASS ", t.__name__)
        except Exception:
            failures += 1
            import traceback
            print("FAIL ", t.__name__); traceback.print_exc()
    print(f"\n{failures} LOGO/LASER TESTS FAILED" if failures else f"\nALL LOGO/LASER TESTS PASSED ({len(tests)})")
    sys.exit(1 if failures else 0)
