"""Bridge text mode tests. Run: python tests/test_text.py"""
import http.client, json, os, random, socket, sys, tempfile, threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp())
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)
sys.path.insert(0, str(ROOT / "app"))
import odoo_epos_bridge as bridge  # noqa: E402
from escpos.printer import Dummy  # noqa: E402

ODOO = "https://toko.odoo.com"
SAMPLE = {
    "dmpos_text": 2,
    "letterhead": ["PT. CONTOH ABC", "JL. CONTOH NO. 10", "Telp. 081200000004"],
    "line": [{"code": "100170-17-BLAZE", "name": "100170-17 BLAZE", "qty": "1",
               "price": "451.770", "amount": "451.770"},
              {"code": "33100-K2F-N01", "name": "LAMPU DEPAN SCOOPY", "qty": "12",
               "price": "1.975.000", "amount": "23.700.000", "discount": "-2.370.000",
               "discountPercent": "10%"}],
    "totalGoods": "13",
    "detail": [{"label": "Subtotal sebelum diskon", "value": "24.151.770"},
                {"label": "Diskon", "value": "-2.370.000"},
                {"label": "TOTAL BAYAR", "value": "21.781.770", "kind": "total"},
                {"kind": "separator"}, {"label": "Tunai", "value": "22.000.000"},
                {"label": "Kembalian", "value": "218.230"}],
    "number": "No. Faktur 2610-1-000006", "date": "Tanggal transaksi: 22 Sep 2026 10:52:21",
    "thanks": "TERIMA KASIH", "info": ["Kasir: Kasir X"], "note": ["#Terima kasih"],
    "style": {"letterhead_title": {"size": "height", "bold": True, "align": "center"},
             "total_pay": {"size": "height", "bold": True}},
}


def dummy_printer():
    dev = Dummy(profile="TM-U220B")
    dev.close = lambda: None
    bridge.open_printer_with_retry = lambda c: dev
    bridge.open_printer = lambda c: dev          # used by the emergency button when the port is opened again
    bridge.purge_stale_buffer = lambda d, c: None
    return dev


def cfg(**kw):
    c = dict(bridge.DEFAULT_CONFIG, column_text=40, cut_enabled=True)
    c.update(kw)
    return c


def test_1_no_line_ever_exceeds_paper_width():
    """Fuzz: random, long, strange, damaged data -> no line wider than the paper, no error."""
    rnd = random.Random(20260922)
    word = ["LAMPU", "DEPAN", "100170-17-BLAZE", "X" * 60, "", "é~ü", "\u2013", "SUPRA-125", "\t\n",
            "9" * 25, "KAMPAS REM BELAKANG ORIGINAL"]
    for _ in range(400):
        column = rnd.choice([20, 24, 32, 40, 42, 48, 56])
        kb = rnd.choice([column, 33, 16, 24])
        data = {
            "letterhead": [" ".join(rnd.choices(word, k=rnd.randint(0, 6))) for _ in range(rnd.randint(0, 4))],
            "line": [{"code": rnd.choice(word), "name": " ".join(rnd.choices(word, k=rnd.randint(0, 5))),
                       "qty": str(rnd.randint(0, 999)), "price": f"{rnd.randint(0, 10**9):,}".replace(",", "."),
                       "amount": f"{rnd.randint(0, 10**10):,}".replace(",", "."),
                       "discount": rnd.choice(["", "-1.000", "-" + "9" * 14]), "discountPercent": "10%"}
                      for _ in range(rnd.randint(0, 6))] + rnd.choice([[], [None, 5, "x"]]),
            "totalGoods": str(rnd.randint(0, 99)),
            "detail": [{"label": rnd.choice(word), "value": rnd.choice(["", "1.000", "9" * 45]),
                         "kind": rnd.choice(["", "total", "separator", "info", None])} for _ in range(5)],
            "number": rnd.choice(word), "date": rnd.choice(word), "thanks": "TERIMA KASIH",
            "info": rnd.choices(word, k=2), "note": rnd.choices(word, k=3),
            "style": {k: {"size": rnd.choice(bridge.SIZE_TEXT + ("salah",)),
                         "bold": rnd.random() < .5, "align": rnd.choice(bridge.ALIGN_TEXT + ("?",))}
                     for k in ("letterhead_title", "letterhead_address", "table_title", "table_content", "detail",
                               "total_pay", "number", "date", "thanks", "info", "note")},
        }
        data["style"]["column"] = {
            "title": {k: rnd.choice(["", "KD", "X" * 25, "HARGA SATUAN"]) for k in ("code", "name", "qty", "price", "amount")},
            "show": {k: rnd.random() < .7 for k in ("code", "name", "qty", "price", "amount")}}
        for style, text in bridge.compose_receipt_text(data, column, kb):
            limit = bridge._width(style, column if style["size"] == "normal" else kb)
            assert len(text) <= limit, (column, kb, style, text)
            assert all(ch >= " " for ch in text), repr(text)


def test_2b_normal_lines_never_change_the_font():
    """Cause of text wrapping at column 33: ESC ! changes the font. Normal lines must not use it."""
    line = bridge.compose_receipt_text(SAMPLE, 40, 33)
    for style, content in zip((g for g, _ in line), bridge.receipt_text_bytes(line)):
        if style["size"] == "normal":
            assert b"\x1b!" not in content, content


def test_2c_large_lines_wrap_at_large_font_width():
    data = dict(SAMPLE, letterhead=["PT. CONTOH ABC PERALATAN KANTOR & RUMAH KOTA 01"])
    title = [t for gy, t in bridge.compose_receipt_text(data, 40, 33) if gy["size"] == "height"]
    assert len(title) >= 2 and all(len(t) <= 33 for t in title), title


def test_2d_custom_headers_and_hidden_columns():
    col = lambda **kw: dict(SAMPLE, style={"column": kw})           # noqa: E731
    text = lambda d: [t for _, t in bridge.compose_receipt_text(d, 40, 33)]   # noqa: E731
    t1 = text(col(title={"code": "KD", "qty": "KTB"}))
    header = next(t for t in t1 if "KTB" in t)
    assert header.startswith("KD") and not header.startswith("ID ")
    t2 = text(col(show={"price": False}))
    header2 = next(t for t in t2 if t.startswith("ID "))
    content2 = "\n".join(t2)
    assert "Price" not in header2 and "1.975.000" not in content2 and "23.700.000" in content2, content2
    t3 = text(col(show={"code": False, "name": False}))
    header3 = next(t for t in t3 if "Price @" in t)
    assert header3.rstrip().endswith("Total") and not header3.startswith("ID")
    for t in t1 + t2 + t3:
        assert len(t) <= 40, t


def test_2_money_is_never_cut_off():
    lines = [t for _, t in bridge.compose_receipt_text(SAMPLE, 40)]
    for value in ("451.770", "23.700.000", "-2.370.000", "21.781.770", "218.230"):
        assert any(value in t for t in lines), value
    assert any(t.startswith("ID ") for t in lines)


def test_3_narrow_paper_falls_back_to_two_line_items():
    lines = [t for _, t in bridge.compose_receipt_text(SAMPLE, 24)]
    assert not any(t.startswith("ID ") for t in lines), "a 5-column table does not fit in 24 columns"
    assert any("23.700.000" in t for t in lines)


def test_4_escpos_style_bytes():
    g = bridge._style
    # built-in font: normal lines do NOT use ESC ! (which silently changes the font)
    assert bridge._style_bytes(g({})) == b"\x1ba\x00\x1bE\x00"
    assert bridge._style_bytes(g({"bold": True})) == b"\x1ba\x00\x1bE\x01"
    assert bridge._style_bytes(g({"size": "height", "align": "center"})) == b"\x1ba\x01\x1b!\x10"
    # font A/B chosen explicitly through bit 0
    assert bridge._style_bytes(g({}), "A") == b"\x1ba\x00\x1b!\x00"
    assert bridge._style_bytes(g({"bold": True}), "B") == b"\x1ba\x00\x1b!\x09"
    assert bridge._style_bytes(g({"size": "large", "bold": True, "align": "right"}), "A") == b"\x1ba\x02\x1b!\x38"
    # after a large line, the printer is set back to its built-in font
    big = bridge.receipt_text_bytes([(g({"size": "height"}), "PT. CONTOH ABC")])[0]
    assert big.endswith(b"PT. CONTOH ABC\n" + bridge.ESC_RESET + b"\x1bt\x00\x1b2"), big
    out = bridge.receipt_text_bytes([(g({}), "SUPRA \u2013 125 caf\u00e9")])[0]
    assert out.endswith(b"SUPRA - 125 caf\x82\n"), out            # PC437: e-acute = 0x82


def test_5_http_text_job_prints_with_builtin_font():
    dev = dummy_printer()
    c = cfg(use_tls=False, listen_host="127.0.0.1", listen_port=free_port(), allowed_origins=[ODOO],
            duplicate_window_seconds=0)
    httpd = bridge.build_server(c)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        status, body = post(c, json.dumps(SAMPLE).encode())
    finally:
        httpd.shutdown(); httpd.server_close()
    assert status == 200 and json.loads(body) == {"success": True}, (status, body)
    out = dev.output
    assert out.startswith(bridge.ESC_RESET + b"\x1bt\x00"), out[:10]
    assert b"PT. CONTOH ABC" in out and b"TOTAL BAYAR" in out and b"23.700.000" in out
    assert b"\x1b*" not in out, "text mode must not send images"
    assert b"\x1dV" in out, "the paper must be cut"


def test_6_text_path_obeys_origin_allowlist():
    dev = dummy_printer()
    c = cfg(use_tls=False, listen_host="127.0.0.1", listen_port=free_port(), allowed_origins=[ODOO])
    httpd = bridge.build_server(c)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        status, _ = post(c, json.dumps(SAMPLE).encode(), origin="https://site-malicious.example")
    finally:
        httpd.shutdown(); httpd.server_close()
    assert status == 403 and dev.output == b""


def test_7_invalid_text_jobs_rejected():
    for body in (b"{damaged", b'{"not": "dmpos"}', b'{"dmpos_text": 1, "line": []}',
                 json.dumps({"dmpos_text": 2, "line": [{}] * (bridge.TEXT_MAX_ITEMS + 1)}).encode()):
        try:
            bridge.parse_text_job(body)
        except ValueError:
            continue
        raise AssertionError(f"should rejected: {body[:40]!r}")


def test_8_text_print_can_be_cancelled():
    dev = dummy_printer()
    original = bridge.receipt_text_bytes
    bridge.receipt_text_bytes = lambda lines, font=bridge.FONT_BUILTIN: (bridge._cancel_print.set(), original(lines, font))[1]
    try:
        ok = bridge.execute_text(SAMPLE, cfg())
    finally:
        bridge.receipt_text_bytes = original
        bridge._cancel_print.clear()
    assert ok is False
    assert bridge.DLE_ENQ_CLEAR in dev.output and b"\x1dV" not in dev.output


def test_9_payload_generated_by_real_javascript():
    """Contract with dm_receipt: real data made by its static/src/js/receipt_data.js must still be accepted and laid
    out correctly. If that file changes, record this fixture again from the module tests."""
    body = (ROOT / "tests" / "fixtures" / "payload_text_dm_receipt.json").read_bytes()
    data = bridge.parse_text_job(body)
    lines = [t for _, t in bridge.compose_receipt_text(data, 40)]
    text = "\n".join(lines)
    assert "KAMPAS" in text and "23.700.000" in text and "TOTAL BAYAR" in text, text
    assert "Disc. 10%" in text and "Kembalian" in text and "No. Struk" in text, text
    assert max(len(t) for t in lines) <= 40


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def post(c, body, origin=ODOO):
    conn = http.client.HTTPConnection("127.0.0.1", c["listen_port"], timeout=10)
    conn.request("POST", "/cgi-bin/epos/service.cgi", body=body,
                 headers={"Content-Type": "text/plain", "Origin": origin})
    r = conn.getresponse(); data = r.read(); conn.close()
    return r.status, data


def test_10_emergency_stop_reaches_every_queue():
    """Emergency button: break off the port, clear the Windows queues, send a command to the printer."""
    dev = dummy_printer()
    logged = []

    class PortFake:
        def __init__(self): self.closed = False
        def cancel_write(self): logged.append("cancel_write")
        def reset_output_buffer(self): logged.append("reset_output")
        def reset_input_buffer(self): logged.append("reset_input")
        def close(self): self.closed = True; logged.append("close")

    dev.device = PortFake()
    bridge._current_dev = dev
    bridge.purge_hook = lambda: ["queue \"EPSON TM-U220\": 3 jobs cancelled"]
    try:
        memo = bridge.emergency_stop(cfg())
    finally:
        bridge.purge_hook = None
        bridge._current_dev = None
        bridge._cancel_print.clear()
    # the port in use is cut off first, then opened again for the stop command
    assert logged[:4] == ["cancel_write", "reset_output", "reset_input", "close"], logged
    assert "reset_output" in logged[4:], logged
    assert any("3 jobs cancelled" in c for c in memo), memo
    assert bridge.DLE_ENQ_CLEAR in dev.output and bridge.ESC_RESET in dev.output
    assert bridge._needs_reset.is_set(), "the next job must reset the printer"


def test_11_next_job_recovers_a_stuck_printer():
    """After a forced stop, the next job clears the buffer and then resets."""
    dev = dummy_printer()
    bridge._needs_reset.set()
    bridge._cancel_print.clear()
    bridge.execute_text(SAMPLE, cfg())
    initial = dev.output[:20]
    assert initial.startswith(bridge.DLE_ENQ_CLEAR + bridge.ESC_RESET), initial
    assert not bridge._needs_reset.is_set()
    dev2 = dummy_printer()
    bridge.execute_text(SAMPLE, cfg())                       # normal state
    assert dev2.output.startswith(bridge.ESC_RESET), dev2.output[:12]


def test_12_every_print_path_starts_with_a_reset():
    """Image, text, test print, calibration, text ruler: all start with ESC @."""
    import base64
    raster = base64.b64encode(bytes([0b10101010] * (40 * 24))).decode()
    lane = {
        "image": lambda c: bridge.execute([("image", (raster, 320, 24))], c),
        "text": lambda c: bridge.execute_text(SAMPLE, c),
        "calibrate": bridge.calibrate,
        "text test": bridge.trial_text,
        "reset": bridge.reset_printer,
    }
    for name, fn in lane.items():
        dev = dummy_printer()
        bridge._cancel_print.clear(); bridge._needs_reset.clear()
        fn(cfg(calibration_width_mm=63.4, calibration_height_mm=70.6))
        assert bridge.ESC_RESET in dev.output[:16], (name, dev.output[:16])


def test_13_old_settings_are_converted():
    """A config.json with Indonesian keys and values (teks_font: bawaan, dotmatrix_emulation: teks) keeps its meaning."""
    assert bridge.upgrade_legacy_config({"teks_font": "bawaan"})["text_font"] == bridge.FONT_BUILTIN
    assert bridge.upgrade_legacy_config({"teks_font": "B"})["text_font"] == "B"
    assert bridge.upgrade_legacy_config({"teks_font": "bawaan", "text_font": "A"})["text_font"] == "A"
    assert bridge.upgrade_legacy_config({"text_font": ["not text"]})["text_font"] == ["not text"]
    assert bridge._mode_font("bawaan") == bridge.FONT_BUILTIN
    assert bridge.upgrade_legacy_config({"dotmatrix_emulation": "teks"})["dotmatrix_emulation"] == "text"
    assert bridge.upgrade_legacy_config({"dotmatrix_emulation": "TEKS"})["dotmatrix_emulation"] == "text"


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    failures = 0
    tests = sorted(((k, v) for k, v in dict(globals()).items() if k.startswith("test_")),
                   key=lambda kv: (int("".join(c for c in kv[0].split("_")[1] if c.isdigit())), kv[0]))
    for name, fn in tests:
        try:
            fn(); print(f"PASS  {name}")
        except Exception as exc:
            failures += 1; print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
    print("\nALL TEXT TESTS PASSED" if not failures else f"\n{failures} TESTS FAILED")
    sys.exit(1 if failures else 0)