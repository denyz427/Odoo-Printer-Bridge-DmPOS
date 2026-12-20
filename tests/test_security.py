"""Bridge security tests: each one reproduces one hole and must pass. Run: python tests/test_security.py"""
import http.client, ipaddress, os, socket, ssl, subprocess, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp())
os.environ["DMPOS_DATA_DIR"] = str(DATA)
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)
sys.path.insert(0, str(ROOT / "app"))
import odoo_epos_bridge as bridge  # noqa: E402

ODOO = "https://toko.odoo.com"
EXECUTED: list = []
bridge.execute = lambda actions, cfg: EXECUTED.extend(actions)   # never touch a real printer


def free_port() -> int:
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def start(**overrides):
    cfg = dict(bridge.DEFAULT_CONFIG)
    cfg.update(use_tls=False, listen_host="127.0.0.1", listen_port=free_port(), allowed_origins=[ODOO],
               duplicate_window_seconds=0)
    cfg.update(overrides)
    httpd = bridge.build_server(cfg)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, cfg


def post(cfg, body: bytes, origin: str | None = ODOO, tls_ctx=None, timeout=5):
    if tls_ctx:
        c = http.client.HTTPSConnection("127.0.0.1", cfg["listen_port"], context=tls_ctx, timeout=timeout)
    else:
        c = http.client.HTTPConnection("127.0.0.1", cfg["listen_port"], timeout=timeout)
    headers = {"Content-Type": "text/plain"}
    if origin:
        headers["Origin"] = origin
    c.request("POST", "/cgi-bin/epos/service.cgi", body=body, headers=headers)
    r = c.getresponse(); data = r.read(); c.close()
    return r.status, data


PULSE = b'<epos-print xmlns="http://www.epson-pos.com/schemas/2011/03/epos-print"><pulse/></epos-print>'


def test_1_empty_allowlist_does_not_accept_every_website():
    """An empty Odoo address list must NOT mean that any site may open the cash drawer."""
    EXECUTED.clear()
    httpd, cfg = start(allowed_origins=[])
    status, _ = post(cfg, PULSE, origin="https://site-malicious.example")
    httpd.shutdown(); httpd.server_close()
    assert status == 403 and not EXECUTED, f"status {status}, aksi dijalankan: {EXECUTED}"


def test_2_foreign_origin_rejected_and_odoo_accepted():
    EXECUTED.clear()
    httpd, cfg = start()
    bad, _ = post(cfg, PULSE, origin="https://site-malicious.example")
    assert bad == 403 and not EXECUTED
    good, _ = post(cfg, PULSE)
    httpd.shutdown(); httpd.server_close()
    assert good == 200 and EXECUTED == [("pulse", None)]


def test_3_huge_image_dimensions_rejected_before_allocation():
    """<image width=100000 height=100000> with 3 bytes of data must not trigger a ~10 GB allocation."""
    body = b'<epos-print><image width="100000" height="100000">AAAA</image></epos-print>'
    # 1 GB memory cap where possible (Linux/macOS): a failure shows as MemoryError, not an exhausted test machine.
    limit = ("import resource; resource.setrlimit(resource.RLIMIT_AS,(1<<30,1<<30));"
             if sys.platform != "win32" else "")
    code = ("import os,sys;" + limit +
            f"sys.path.insert(0,{str(ROOT / 'app')!r});"
            "import odoo_epos_bridge as b\n"
            "try:\n"
            f"  acts=b.parse_epos_request({body!r})\n"
            "  [b.decode_odoo_image(*a[1]) for a in acts if a[0]=='image']\n"
            "  print('PROCESSED')\n"
            "except MemoryError: print('MEMORYERROR')\n"
            "except ValueError as e: print('REFUSED', e)\n")
    env = dict(os.environ)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, timeout=60)
    result = (out.stdout.strip() or out.stderr.strip().splitlines()[-1])
    assert result.startswith("REFUSED"), result


def test_4_image_with_too_little_data_rejected():
    body = b'<epos-print><image width="400" height="3000">' + b"A" * 40 + b"</image></epos-print>"
    try:
        acts = bridge.parse_epos_request(body)
        [bridge.decode_odoo_image(*a[1]) for a in acts if a[0] == "image"]
    except ValueError:
        return
    raise AssertionError("an image with far less data than its size should be refused")


def test_5_doctype_and_entities_rejected():
    body = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaaaaaaaa">]>'
            b'<epos-print><pulse/></epos-print>')
    try:
        bridge.parse_epos_request(body)
    except ValueError:
        return
    raise AssertionError("XML with DOCTYPE/ENTITY should be refused")


def test_6_action_flood_rejected():
    body = b"<epos-print>" + b"<cut/>" * 5000 + b"</epos-print>"
    try:
        bridge.parse_epos_request(body)
    except ValueError:
        return
    raise AssertionError("5000 cut commands in one request should be rejected")


def test_7_idle_tls_connection_does_not_freeze_server():
    """One silent connection without a TLS handshake must not freeze the whole server."""
    bridge.make_certificate(dict(bridge.DEFAULT_CONFIG), "127.0.0.1", install=False)
    EXECUTED.clear()
    httpd, cfg = start(use_tls=True)
    idle = socket.create_connection(("127.0.0.1", cfg["listen_port"]))   # never sends a ClientHello
    time.sleep(0.3)
    ctx = ssl.create_default_context(cafile=str(bridge.APP_DIR / "ca.pem"))
    t0 = time.time()
    try:
        status, _ = post(cfg, PULSE, tls_ctx=ctx, timeout=4)
    except (TimeoutError, socket.timeout) as exc:
        status = f"timeout: {exc}"
    finally:
        idle.close()
        threading.Thread(target=httpd.shutdown, daemon=True).start()
    assert status == 200, f"permintaan sah tertahan ({status}, {time.time() - t0:.1f} dtk)"


def test_8_ca_is_name_constrained():
    """The local CA may only be valid for local addresses, not for internet sites."""
    from cryptography import x509
    from cryptography.x509.oid import ExtensionOID
    ca = x509.load_pem_x509_certificate((bridge.APP_DIR / "ca.pem").read_bytes())
    ext = ca.extensions.get_extension_for_oid(ExtensionOID.NAME_CONSTRAINTS)
    assert ext.critical
    permitted = ext.value.permitted_subtrees
    nets = [g.value for g in permitted if isinstance(g, x509.IPAddress)]
    assert ipaddress.ip_network("127.0.0.0/8") in nets
    assert not any(n.supernet_of(ipaddress.ip_network("8.8.8.0/24")) for n in nets if n.version == 4)


def test_9_forged_certificate_for_other_site_rejected():
    """A fake certificate for bank.example signed by the local CA must be REFUSED by the verifier."""
    from datetime import datetime, timedelta, timezone
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    ca = x509.load_pem_x509_certificate((bridge.APP_DIR / "ca.pem").read_bytes())
    ca_key = serialization.load_pem_private_key((bridge.APP_DIR / "ca-key.pem").read_bytes(), None)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.now(timezone.utc)
    forged = (x509.CertificateBuilder()
              .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "bank.example")]))
              .issuer_name(ca.subject).public_key(key.public_key())
              .serial_number(x509.random_serial_number())
              .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=30))
              .add_extension(x509.SubjectAlternativeName([x509.DNSName("bank.example")]), critical=False)
              .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
              .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
              .sign(ca_key, hashes.SHA256()))
    d = Path(tempfile.mkdtemp())
    (d / "forged.pem").write_bytes(forged.public_bytes(serialization.Encoding.PEM))
    import shutil
    if shutil.which("openssl"):
        real = subprocess.run(["openssl", "verify", "-CAfile", str(bridge.APP_DIR / "ca.pem"),
                               str(bridge.APP_DIR / "cert.pem")], capture_output=True, text=True)
        fake = subprocess.run(["openssl", "verify", "-CAfile", str(bridge.APP_DIR / "ca.pem"),
                               str(d / "forged.pem")], capture_output=True, text=True)
        assert real.returncode == 0, "a valid server certificate must still be accepted: " + real.stdout + real.stderr
        assert fake.returncode != 0, "the fake certificate for bank.example was ACCEPTED"
    # Without OpenSSL (Windows): check directly with the bridge's name constraint rules.
    nc = bridge.ca_name_constraints(ca)
    assert not bridge.san_permitted(nc, x509.DNSName("bank.example"))
    assert bridge.san_permitted(nc, x509.IPAddress(ipaddress.ip_address("127.0.0.1")))


def test_10_lan_client_allowlist():
    """LAN mode: if allowed_clients is filled in, addresses outside the list are refused."""
    EXECUTED.clear()
    httpd, cfg = start(listen_host="0.0.0.0", allowed_clients=["10.0.0.0/8"])
    status, _ = post(cfg, PULSE)                           # comes from 127.0.0.1, not 10.x
    httpd.shutdown(); httpd.server_close()
    assert status == 403 and not EXECUTED, status
    EXECUTED.clear()
    httpd, cfg = start(listen_host="0.0.0.0", allowed_clients=["127.0.0.1"])
    status, _ = post(cfg, PULSE)
    httpd.shutdown(); httpd.server_close()
    assert status == 200 and EXECUTED, status


def test_11_old_unconstrained_ca_is_replaced():
    """An old-style CA (without constraints) is replaced; the old fingerprint is returned for removal from Windows."""
    from datetime import datetime, timedelta, timezone
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    now = datetime.now(timezone.utc)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Odoo ePOS Bridge Local CA")])
    old = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
           .serial_number(x509.random_serial_number()).not_valid_before(now - timedelta(days=1))
           .not_valid_after(now + timedelta(days=9125))
           .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
           .sign(key, hashes.SHA256()))
    (bridge.APP_DIR / "ca.pem").write_bytes(old.public_bytes(serialization.Encoding.PEM))
    (bridge.APP_DIR / "ca-key.pem").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    assert bridge.ca_is_constrained(bridge.APP_DIR / "ca.pem") is False
    old_thumb = bridge.ca_thumbprint(bridge.APP_DIR / "ca.pem")
    returned = bridge.replace_ca(dict(bridge.DEFAULT_CONFIG), "127.0.0.1", install=False)
    assert returned == old_thumb and len(returned) == 40
    assert bridge.ca_is_constrained(bridge.APP_DIR / "ca.pem") is True
    assert bridge.ca_thumbprint(bridge.APP_DIR / "ca.pem") != old_thumb
    assert (bridge.APP_DIR / "cert.pem").exists()


def test_14_several_address_odoo():
    """Several Odoo addresses: separated by commas, semicolons, spaces or new lines; tidied and without duplicates."""
    text = "https://perusahaan-testing.odoo.com/odoo/action-pos,https://perusahaan.odoo.com; HTTPS://PERUSAHAAN.odoo.com\nhttps://x.odoo.com"
    assert bridge.separate_origins(text) == ["https://perusahaan-testing.odoo.com/odoo/action-pos", "https://perusahaan.odoo.com",
                                          "HTTPS://PERUSAHAAN.odoo.com", "https://x.odoo.com"]
    result = bridge.normalize_allowed_origins({"allowed_origins": [text]})
    assert result == ["https://perusahaan-testing.odoo.com", "https://perusahaan.odoo.com", "https://x.odoo.com"], result
    # a hand-written config.json as one text is accepted too
    assert bridge.normalize_allowed_origins({"allowed_origins": "https://a.odoo.com;https://b.odoo.com"}) == \
        ["https://a.odoo.com", "https://b.odoo.com"]
    assert bridge.DEFAULT_CONFIG["allowed_origins"] == ["https://<your-testing-database>.odoo.com", "https://<your-database>.odoo.com"]
    assert all(bridge.is_placeholder_origin(o) for o in bridge.normalize_allowed_origins(bridge.DEFAULT_CONFIG))
    assert not bridge.is_placeholder_origin("https://perusahaan.odoo.com")
    assert bridge.normalize_allowed_origins({"allowed_origins": " ; , "}) == [], "empty stays empty (everything refused)"


def test_13_black_threshold_is_capped():
    """threshold_black 254 turns almost the whole paper black: it must be limited."""
    from PIL import Image
    cal = dict(bridge.DEFAULT_CONFIG, calibration_width_mm=63.4, calibration_height_mm=70.6)
    white_speckled = Image.new("L", (240, 200), 252)    # white with leftover compression specks
    black = lambda img: sum(1 for p in img.getdata() if p == 0) / (img.size[0] * img.size[1])
    assert black(bridge.fit_to_printer(white_speckled.copy(), dict(cal, threshold_black=254))) < 0.01
    assert black(bridge.fit_to_printer(white_speckled.copy(), dict(cal, threshold_black=160))) < 0.01


def test_15_negative_content_length_rejected():
    """Content-Length -1 must be refused at once, not read without a limit until the client closes."""
    EXECUTED.clear()
    httpd, cfg = start()
    request = (b"POST /cgi-bin/epos/service.cgi HTTP/1.1\r\nHost: 127.0.0.1\r\nOrigin: " + ODOO.encode()
               + b"\r\nContent-Type: text/plain\r\nContent-Length: -1\r\n\r\n" + PULSE)
    with socket.create_connection(("127.0.0.1", cfg["listen_port"]), timeout=5) as s:
        s.sendall(request)       # the connection stays open: an unlimited read would wait here
        answer = s.recv(200)
    httpd.shutdown(); httpd.server_close()
    assert answer.startswith(b"HTTP/1.0 400") or answer.startswith(b"HTTP/1.1 400"), answer[:40]
    assert not EXECUTED, EXECUTED


if __name__ == "__main__":
    import logging
    logging.disable(logging.CRITICAL)
    only = sys.argv[1:]
    failed = 0
    tests = [(k, v) for k, v in dict(globals()).items() if k.startswith("test_")]
    for name, fn in sorted(tests, key=lambda kv: int(kv[0].split("_")[1])):
        if only and not any(o in name for o in only):
            continue
        try:
            fn(); print(f"PASS  {name}")
        except Exception as exc:
            failed += 1; print(f"FAIL  {name}: {type(exc).__name__}: {exc}")
    print(f"\n{'ALL SECURITY TESTS PASSED' if not failed else f'{failed} TESTS FAILED'}")
    sys.exit(1 if failed else 0)
