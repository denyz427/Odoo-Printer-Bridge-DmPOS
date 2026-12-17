"""Dot matrix bridge tests; run: python tests/test_dotmatrix.py. DmPOS only checks, cleans and converts to ESC/P the
finished pages from the Odoo module dm_invoice_do_format; the Windows queue data is captured, no printer needed.
Data contract: tests/fixtures/payload_dotmatrix_*.json, made by that module's real renderer."""
import copy, http.client, json, os, socket, sys, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp())
os.environ["DMPOS_DATA_DIR"] = str(DATA)
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)
sys.path.insert(0, str(ROOT / "app"))
import dotmatrix as dm  # noqa: E402
import odoo_epos_bridge as bridge  # noqa: E402
from paths import APP_NAME  # noqa: E402

ODOO = "https://toko.odoo.com"
SENT: list = []
dm.send_raw = lambda name, data, title: SENT.append((name, data, title))
dm.listing_printer = lambda: ["EPSON LX-310", "Microsoft Print to PDF"]
bridge.execute = lambda actions, cfg: (_ for _ in ()).throw(AssertionError("receipt printer touched"))
bridge.execute_text = lambda data, cfg: (_ for _ in ()).throw(AssertionError("receipt printer touched"))
INVOICE = json.loads((ROOT / "tests" / "fixtures" / "payload_dotmatrix_invoice.json").read_text())
SJ = json.loads((ROOT / "tests" / "fixtures" / "payload_dotmatrix_dispatch_slip.json").read_text())


def cfg(**kw):
    c = dict(bridge.DEFAULT_CONFIG, dotmatrix_active=True, dotmatrix_printer="EPSON LX-310",
             dotmatrix_anti_double_seconds=0)
    c.update(kw)
    return c


def body(data) -> bytes:
    return json.dumps(data).encode()


def with_changes(**kw):
    d = copy.deepcopy(INVOICE)
    d.update(kw)
    return d


def test_1_contract_since_addon_odoo():
    """A payload exactly as made by the Odoo renderer is accepted and turned into ESC/P without changing its text."""
    for payload in (INVOICE, SJ):
        doc = dm.read_request(body(payload))
        original = ["".join(t for t, _ in b) for h in payload["page"] for b in h]
        clean = ["".join(t for t, _ in b) for h in doc["page"] for b in h]
        assert original == clean, "text from Odoo must not be changed when it is already clean"
        content = dm.to_escp(doc)
        assert content.startswith(b"\x1b@") and content.count(dm.FF) == len(payload["page"])
        assert b"\x1bC" + bytes([payload["line_page"]]) in content and b"\x1bM" in content   # 12 cpi
    text = dm.to_escp(dm.read_request(body(INVOICE)))
    for expected in (b"FAKTUR PENJUALAN", b"INV/2026/00012", b"PELANGGAN CONTOH & CO.", b"5.300.000",
                  b"Disiapkan Oleh", b"Halaman 1/1"):
        assert expected in text, expected
    assert b"\x1bE" + b"TOTAL" in text, "bold from Odoo is passed on"


def test_2_content_entrusted_no_becoming_command_printer():
    d = with_changes()
    d["page"][0][0] = [["JAHAT\x1bC\x01\x0c\x1b@\x07\x7f é", True]]
    doc = dm.read_request(body(d))
    content = dm.to_escp(doc)
    assert content.count(b"\x1bC") == 1 and content.count(b"\x1b@") == 1 and b"\x07" not in content and b"\x7f" not in content
    assert content.count(dm.FF) == 1
    assert doc["page"][0][0][0][0] == "JAHAT C   @   e", repr(doc["page"][0][0][0][0])


def test_3_request_no_reasonable_rejected():
    error = [
        b"{", b"[]", body({"x": 1}), body(with_changes(dmpos_dotmatrix=1)), body(with_changes(cpi=15)), body(with_changes(cpi="12")),
        body(with_changes(lpi=7)), body(with_changes(line_page=200)), body(with_changes(line_page=True)), body(with_changes(margin_upper=11)),
        body(with_changes(quality="super")), body(with_changes(page=[])), body(with_changes(page=[[]] * 61)),
        body(with_changes(page=[[[["x", True]]]] * 1 + [[[["y", "ya"]]]])), body(with_changes(page=[[[["x" * 200, False]]]])),
        body(with_changes(page=[[[]] * 33])),            # 33 lines + top margin 1 on a 33-line sheet: does not fit
        b" " * (dm.MAX_BODY + 1),
    ]
    for b in error:
        try:
            dm.read_request(b)
        except ValueError:
            continue
        raise AssertionError(b[:80])
    try:
        dm.read_request(body(with_changes(dmpos_dotmatrix=1)))
    except ValueError as exc:
        assert "old Odoo module version" in str(exc)
    dm.read_request(body(with_changes(page=[[[]] * 31])))   # 31 + 1 = 32 <= 33 - 1: fits


def test_4_active_printer_plus_click_double():
    SENT.clear()
    doc = dm.read_request(body(SJ))
    for c, error in ((cfg(dotmatrix_active=False), PermissionError), (cfg(dotmatrix_printer=""), ValueError),
                     (cfg(dotmatrix_printer="Printer Hilang"), RuntimeError)):
        try:
            dm.print_job(doc, c)
        except error:
            continue
        raise AssertionError(error)
    assert not SENT
    h1 = dm.print_job(doc, cfg(dotmatrix_anti_double_seconds=5))
    h2 = dm.print_job(doc, cfg(dotmatrix_anti_double_seconds=5))
    assert not h1["double"] and h2["double"] and len(SENT) == 1
    assert SENT[0][0] == "EPSON LX-310" and SENT[0][2] == f"{APP_NAME} WH/OUT/00007"


def test_5_page_trial():
    SENT.clear()
    trial = dm.page_trial()
    dm.read_request(body({**trial, "dmpos_dotmatrix": 2, "page": [[[list(s) for s in b] for b in h]
                                                                       for h in trial["page"]]}))
    bridge.trial_dotmatrix(cfg())
    assert len(SENT) == 1 and b"123456789012345678901234567890" in SENT[0][1]


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def start(**overrides):
    c = cfg(use_tls=False, listen_host="127.0.0.1", listen_port=free_port(), allowed_origins=[ODOO])
    c.update(overrides)
    httpd = bridge.build_server(c)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, c


def post(c, data: bytes, path="/dmpos/dotmatrix", origin=ODOO):
    k = http.client.HTTPConnection("127.0.0.1", c["listen_port"], timeout=5)
    headers = {"Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    k.request("POST", path, body=data, headers=headers)
    r = k.getresponse(); content = r.read(); k.close()
    return r.status, content, r.getheader("Access-Control-Allow-Origin")


def test_6_via_http():
    SENT.clear()
    httpd, c = start()
    try:
        status, _, _ = post(c, body(INVOICE), origin="https://site-malicious.example")
        assert status == 403 and not SENT
        status, content, cors = post(c, body(INVOICE))
        result = json.loads(content)
        assert status == 200 and result["success"] and result["page"] == 1 and cors == ODOO, content
        assert len(SENT) == 1
        status, content, _ = post(c, body(with_changes(cpi=99)))
        assert status == 400 and not json.loads(content)["success"]
    finally:
        httpd.shutdown(); httpd.server_close()
    httpd, c = start(dotmatrix_active=False)
    try:
        status, content, _ = post(c, body(INVOICE))
        assert status == 409 and "not enabled" in json.loads(content)["error"], content
    finally:
        httpd.shutdown(); httpd.server_close()


def test_7_pc_without_receipt_rejecting_receipt_without_touching_printer():
    httpd, c = start(receipt_active=False)
    try:
        epos = (b'<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">'
                b'<pulse/></epos-print>')
        status, content, _ = post(c, epos, path="/cgi-bin/epos/service.cgi")
        assert status == 200 and b'success="false"' in content, content
        status, content, _ = post(c, b'{"dmpos_text": 2, "line": []}', path="/cgi-bin/epos/service.cgi")
        assert status == 200 and json.loads(content)["error"] == "receipt_inactive"
    finally:
        httpd.shutdown(); httpd.server_close()


def test_8_receipt_still_prints_on_receipt_pc():
    called = []
    original = bridge.execute
    bridge.execute = lambda actions, c: called.append(actions)
    httpd, c = start(duplicate_window_seconds=0)
    try:
        epos = (b'<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">'
                b'<pulse/></epos-print>')
        status, content, _ = post(c, epos, path="/cgi-bin/epos/service.cgi")
        assert status == 200 and b'success="true"' in content and called, content
    finally:
        bridge.execute = original
        httpd.shutdown(); httpd.server_close()


def test_9_no_layout_settings_in_dmpos():
    """DmPOS is a pure bridge: no layout settings in the config or the code."""
    for key in ("dotmatrix_cpi", "dotmatrix_lpi", "dotmatrix_tinggi_kertas_in", "dotmatrix_margin_kiri_mm"):
        assert key not in bridge.DEFAULT_CONFIG, key
    code = (ROOT / "app" / "dotmatrix.py").read_text(encoding="utf-8")
    for word in ("Disiapkan Oleh", "terbilang", "FAKTUR PENJUALAN", "def susun"):
        assert word not in code, word



def test_10_printout_one_direction_only_when_selected():
    """Off by default: data exactly as before (no ESC U). Ticked: ESC U 1 before the content, ESC U 0 at the end."""
    doc = dm.read_request(body(INVOICE))
    regular = dm.to_escp(doc)
    assert b"\x1bU" not in regular
    assert bridge.DEFAULT_CONFIG["dotmatrix_one_direction"] is False
    SENT.clear()
    dm.print_job(doc, cfg())
    assert SENT[-1][1] == regular, "the default setting changed the printer data"
    one = dm.to_escp(doc, True)
    initial = one.index(dm.ONE_DIRECTION_ON)
    assert one.count(dm.ONE_DIRECTION_ON) == 1 and initial < one.index(b"\r\n")
    assert one.endswith(dm.ONE_DIRECTION_OFF)
    assert one.replace(dm.ONE_DIRECTION_ON, b"", 1)[:-len(dm.ONE_DIRECTION_OFF)] == regular
    SENT.clear()
    dm.print_job(doc, cfg(dotmatrix_one_direction=True))
    assert SENT[-1][1] == one


def test_11_receipt_big_without_receipt_small_plus_printer_selected_automatic():
    """Large receipts need only the large receipt tick. With small receipts on too, each request goes to its own printer
    by path, also when both arrive at the same time."""
    SENT.clear()
    httpd, c = start(receipt_active=False)
    try:
        status, content, _ = post(c, body(INVOICE))
        assert status == 200 and json.loads(content)["success"] and len(SENT) == 1, content
        status, content, _ = post(c, body({"ask": "capabilities", "dmpos_dotmatrix": 2}))
        capable = json.loads(content)["capabilities"]
        assert status == 200 and capable["logo_big"] and not capable["logo_small"], content
    finally:
        httpd.shutdown(); httpd.server_close()

    receipt_small, results = [], {}
    original = bridge.execute
    bridge.execute = lambda actions, c: receipt_small.append(actions)
    SENT.clear()
    httpd, c = start(duplicate_window_seconds=0)         # small receipts (on by default) and large receipts enabled
    try:
        epos = (b'<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">'
                b'<pulse/></epos-print>')

        def send(key, *args, **kw):
            results[key] = post(c, *args, **kw)
        threads = [threading.Thread(target=send, args=("small", epos), kwargs={"path": "/cgi-bin/epos/service.cgi"}),
                  threading.Thread(target=send, args=("large", body(SJ)))]
        for b in threads:
            b.start()
        for b in threads:
            b.join(10)
        assert results["small"][0] == 200 and b'success="true"' in results["small"][1], results
        assert results["large"][0] == 200 and json.loads(results["large"][1])["success"], results
        assert len(receipt_small) == 1 and len(SENT) == 1 and SENT[0][0] == "EPSON LX-310"
    finally:
        bridge.execute = original
        httpd.shutdown(); httpd.server_close()


EPOS = b'<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print">%s</epos-print>'


def test_12_drawer_cash_per_printer():
    """Odoo's <pulse> goes to each printer ticked "Open the cash drawer through this printer": small receipts
    (default), large printer (same ESC/POS command), both, or none."""
    from escpos.constants import CD_KICK_2, CD_KICK_5
    assert dm.DRAWER_CASH == {2: CD_KICK_2, 5: CD_KICK_5}, "large printer drawer command = small receipt printer"
    assert bridge.DEFAULT_CONFIG["receipt_drawer"] is True and bridge.DEFAULT_CONFIG["dotmatrix_drawer"] is False
    small = []
    original = bridge.execute
    bridge.execute = lambda actions, c: small.append([a for a, _ in actions])
    try:
        for settings, n_small, send_big, ok in (
                ({}, 1, None, True),                                                # default: small receipt printer
                ({"receipt_drawer": False}, 0, None, False),                             # no drawer ticked
                ({"dotmatrix_drawer": True}, 1, CD_KICK_2, True),                     # both
                ({"receipt_active": False, "dotmatrix_drawer": True, "cashdraw_pin": 5}, 0, CD_KICK_5, True),
                ({"receipt_active": False}, 0, None, False),                            # small receipt printer off
                ({"dotmatrix_active": False, "dotmatrix_drawer": True, "receipt_drawer": False}, 0, None, False),
                ({"receipt_active": False, "dotmatrix_drawer": True, "dotmatrix_backend": "win32gdi"}, 0, None, False)):
            small.clear(); SENT.clear()
            httpd, c = start(max_drawer_pulses_per_minute=0, **settings)
            try:
                status, content, _ = post(c, EPOS % b"<pulse/>", path="/cgi-bin/epos/service.cgi")
            finally:
                httpd.shutdown(); httpd.server_close()
            assert status == 200 and (b'success="true"' in content) == ok, (settings, content)
            assert small == [["pulse"]] * n_small, (settings, small)
            assert SENT == ([("EPSON LX-310", send_big, f"{APP_NAME} cash drawer")] if send_big else []), \
                (settings, SENT)
        # the per-minute limit counts once per command, even when two drawers open; a limited one is answered as success
        bridge._pulse_times.clear(); small.clear(); SENT.clear()
        httpd, c = start(max_drawer_pulses_per_minute=1, dotmatrix_drawer=True)
        try:
            first = post(c, EPOS % b"<pulse/>", path="/cgi-bin/epos/service.cgi")[1]
            second = post(c, EPOS % b"<pulse/>", path="/cgi-bin/epos/service.cgi")[1]
        finally:
            httpd.shutdown(); httpd.server_close()
        assert b'success="true"' in first and b'success="true"' in second
        assert small == [["pulse"]] and len(SENT) == 1, (small, SENT)
    finally:
        bridge.execute = original
        bridge._pulse_times.clear()


def test_13_receipt_double_reported_to_odoo():
    """A just-printed identical receipt is skipped and reported: image receipts with code DMPOS_RECEIPT_DOUBLE_<seconds>,
    text receipts (dm_receipt) with "double" and "remainder_seconds"."""
    original, original_text = bridge.execute, bridge.execute_text
    printed = []
    bridge.execute = lambda actions, c: printed.append("image")
    bridge.execute_text = lambda data, c: printed.append("text") or True
    bridge._recent_jobs.clear()
    image = EPOS % b'<image width="8" height="2">AAA=</image><cut type="feed"/>'
    text = (ROOT / "tests" / "fixtures" / "payload_text_dm_receipt.json").read_bytes()
    httpd, c = start()
    try:
        assert b'success="true"' in post(c, image, path="/cgi-bin/epos/service.cgi")[1]
        content = post(c, image, path="/cgi-bin/epos/service.cgi")[1]
        code = content.split(b'code="')[1].split(b'"')[0].decode()
        assert b'success="false"' in content and code.startswith(f"{bridge.CODE_RECEIPT_DOUBLE}_"), content
        assert 1 <= int(code.rsplit("_", 1)[1]) <= 60, code
        assert json.loads(post(c, text, path="/cgi-bin/epos/service.cgi")[1]) == {"success": True}
        reply = json.loads(post(c, text, path="/cgi-bin/epos/service.cgi")[1])
        assert reply["success"] is True and reply["double"] is True and 1 <= reply["remainder_seconds"] <= 60, reply
    finally:
        httpd.shutdown(); httpd.server_close()
        bridge.execute, bridge.execute_text = original, original_text
        bridge._recent_jobs.clear()
    assert printed == ["image", "text"], "a double receipt must not be printed"



def test_14_printer_big_plus_laser_default_active_without_printer_neutral():
    """Both are on by default. Without a chosen printer: not in use yet (Checks neutral), prints nothing."""
    import bridge_runner as br
    import connection
    import laser
    assert bridge.DEFAULT_CONFIG["dotmatrix_active"] is True and bridge.DEFAULT_CONFIG["laser_active"] is True
    empty = dict(bridge.DEFAULT_CONFIG, receipt_active=False)          # new PC with no large / laser printer chosen
    for destination in (dm.target, laser.target):
        try:
            destination(empty)
            raise AssertionError(f"{destination.__module__}: must be PendingSelected")
        except connection.PendingSelected:
            pass
    line = [(ok, k) for ok, _t, k in br.health(empty) if k in ("dotmatrix", "laser")]
    assert line == [(None, "dotmatrix"), (None, "laser")], line
    assert any(ok is False and "prints nothing" in t for ok, t, _k in br.health(empty))
    assert bridge.capabilities(empty)["laser"] is False, "Odoo uses normal PDF printing"
    SENT.clear()
    try:
        dm.print_job(dm.read_request(body(INVOICE)), empty)
        raise AssertionError("must not print without a printer")
    except connection.PendingSelected:
        pass
    assert not SENT, "nothing sent to the printer"
    selected = dict(empty, dotmatrix_backend="network", dotmatrix_host="10.0.0.9")
    assert not any("prints nothing" in t for _ok, t, _k in br.health(selected))
    result = [(ok, t) for ok, t, _k in br.health(selected) if t.startswith(("Large printer", "Laser printer"))]
    assert [ok for ok, _t in result] == [True, None], result


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    failures = 0
    tests = sorted(((k, v) for k, v in dict(globals()).items() if k.startswith("test_")),
                   key=lambda kv: int(kv[0].split("_")[1]))
    for name, fn in tests:
        try:
            fn(); print(f"PASS  {name}")
        except Exception as exc:
            failures += 1; print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
    print("\nALL DOT MATRIX TESTS PASSED" if not failures else f"\n{failures} TESTS FAILED")
    sys.exit(1 if failures else 0)
