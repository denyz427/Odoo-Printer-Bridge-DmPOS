"""Tests of the bridge start/stop cycle inside the app (no printer, no TLS)."""
import http.client, json, os, socket, sys, tempfile, threading, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(tempfile.mkdtemp())
os.environ["DMPOS_DATA_DIR"] = str(DATA)
os.environ["ODOO_EPOS_BRIDGE_HOME"] = str(DATA)
sys.path.insert(0, str(ROOT / "app"))
import bridge_runner as br
import odoo_epos_bridge as bridge


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def bind_blocker():
    """Socket of "another program" on a fresh port, for the port conflict test. Windows may refuse a bind for a while
    (WinError 10013/10048: TIME_WAIT, or a range reserved by Hyper-V/WSL/Docker); that is the test machine, not a
    DmPOS error, so several ports are tried."""
    for _ in range(10):
        port = free_port()
        s = socket.socket()
        try:
            s.bind(("127.0.0.1", port)); s.listen(1)
            return s, port
        except OSError as exc:
            s.close()
            print(f"  port {port} refused by Windows ({exc}); trying another port")
            time.sleep(0.2)
    return None, None


def wait_for(cond, timeout=8.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond(): return True
        time.sleep(0.05)
    return False


def request(port):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    c.request("OPTIONS", "/cgi-bin/epos/service.cgi", headers={"Origin": "https://contoh.odoo.com"})
    r = c.getresponse(); status = r.status; c.close(); return status


def trial_bind_rejected_windows():
    """WinError 10013/10048 on bind (port held by another program, reserved range, antivirus) must give a clear
    message, not a traceback. Simulated, so it also runs outside Windows."""
    original = bridge.ThreadingHTTPServer
    for code, message in ((10013, "An attempt was made to access a socket in a way forbidden"),
                        (10048, "Only one usage of each socket address")):
        def failures(*a, **k):
            exc = PermissionError(13, message)
            exc.winerror = code
            raise exc
        bridge.ThreadingHTTPServer = failures
        try:
            bridge.build_server(dict(bridge.DEFAULT_CONFIG, use_tls=False, listen_host="127.0.0.1",
                                     listen_port=free_port()))
        except SystemExit as exc:
            assert "already used by another program or blocked by Windows" in str(exc), exc
            assert "excludedportrange" in str(exc)
        else:
            raise AssertionError("must be SystemExit")
        finally:
            bridge.ThreadingHTTPServer = original
    print("bind refused by Windows (10013/10048): clear message, not a traceback")


def main():
    trial_bind_rejected_windows()
    assert bridge.APP_DIR == DATA, "the bridge must use the app data folder"
    port = free_port()
    runner = br.BridgeRunner()
    runner.config()                                     # creates the default config.json
    runner.save_config({"use_tls": False, "listen_port": port, "backend": "file",
                        "allowed_origins": ["https://contoh.odoo.com"]})
    cfg = json.loads((DATA / "config.json").read_text())
    assert cfg["listen_port"] == port and "_1_backend" in "".join(cfg)   # old keys are kept

    for round_no in (1, 2, 3):
        runner.start()
        assert wait_for(lambda: runner.running and bridge._httpd is not None), "server did not start"
        status = request(port)
        print(f"round {round_no}: server answering HTTP {status}")
        assert status in (200, 204)
        runner.stop()
        assert wait_for(lambda: not runner.running), "server did not stop"
        assert bridge.port_is_free(port), "port not released after stopping"
        print(f"round {round_no}: stopped cleanly, port released")

    watchdogs = [t.name for t in threading.enumerate() if "watchdog" in t.name]
    print("watchdogs running:", watchdogs)
    assert watchdogs.count("resume-watchdog") <= 1, "watchdogs must not multiply"

    # Port conflict: must fail with a message, not crash
    blocker, port_clash = bind_blocker()
    if blocker is None:
        print("SKIPPED: port conflict test (Windows refuses all test ports; see the message above)")
    else:
        runner.save_config({"listen_port": port_clash})
        runner.start()
        assert wait_for(lambda: not runner.running)
        assert "already used" in runner.last_error, runner.last_error
        print("port conflict: refused with a message ->", runner.last_error.splitlines()[0])
        blocker.close()
        runner.save_config({"listen_port": port})
    # Security flow: a foreign address is refused and listed in Checks with no Allow button; it is accepted only after
    # it is typed or pasted in tab Odoo & Security and saved.
    runner.save_config({"allowed_origins": []})
    runner.start()
    assert wait_for(lambda: runner.running and bridge._httpd is not None)
    assert request(port) == 403, "an empty list must refuse"
    items = br.health(runner.config())
    rejected = [(ok, txt, t) for ok, txt, t in items if "https://contoh.odoo.com" in txt]
    assert rejected and all(ok is False and t == "odoo" and "type or paste" in txt for ok, txt, t in rejected), items
    assert not any(t.startswith("izinkan:") for _, _, t in items) and not hasattr(br, "allow_origin")
    assert any("EVERY print request is refused" in txt for _, txt, _ in items)
    runner.save_config({"allowed_origins": ["https://contoh.odoo.com"]})   # = typed in tab Odoo & Security, Save
    runner.restart()
    assert wait_for(lambda: runner.running and bridge._httpd is not None)
    assert request(port) in (200, 204), "after its address is saved it must be accepted"
    assert not any("https://contoh.odoo.com" in txt for _, txt, _ in br.health(runner.config()))
    print("security flow: refused -> shown in Checks (no Allow) -> address saved -> accepted")
    # Reload restarts the bridge only if config.json differs from the settings it uses.
    assert not runner.config_changed(), "just started: same as config.json"
    runner.save_config({"duplicate_window_seconds": 7})   # = changed in Notepad
    assert runner.config_changed(), "a config.json change must be visible"
    runner.restart()
    assert wait_for(lambda: runner.running and bridge._httpd is not None and not runner.config_changed())
    runner.stop()
    assert not runner.config_changed(), "bridge stopped: nothing needs restarting"
    print("config_changed: same -> changed in Notepad -> restarted -> same again")
    # Supervisor 1: the server dies suddenly (not stopped by the user) -> restarted.
    runner.save_config({"allowed_origins": ["https://contoh.odoo.com"]})
    runner.start()
    assert wait_for(lambda: runner.running and bridge._httpd is not None)
    bridge._httpd.shutdown()                            # "crash": the server thread ends
    assert wait_for(lambda: not runner.running)
    before = runner.auto_restarts
    runner.supervise()
    assert wait_for(lambda: runner.running and bridge._httpd is not None), "the supervisor did not restart it"
    assert runner.auto_restarts == before + 1 and request(port) in (200, 204)
    print("supervisor: server died suddenly -> restarted automatically")

    # Supervisor 2: the server is alive but did not answer twice -> restarted.
    real_probe = br.probe
    br.probe = lambda cfg: False
    first = bridge._httpd
    runner._next_probe = 0; runner.supervise()
    runner._next_probe = 0; runner.supervise()
    br.probe = real_probe
    assert wait_for(lambda: bridge._httpd is not None and bridge._httpd is not first and runner.running), \
        "a stuck server was not restarted"
    print("supervisor: server not answering -> restarted")

    # Supervisor 3: stopped by the USER -> not started again.
    runner.stop()
    runner._retry_at = 0; runner.supervise(); time.sleep(0.5)
    assert not runner.running, "the supervisor must not fight the Stop button"
    print("supervisor: stopped by the user -> stays off")

    # The health check really sends HTTP, not just opening the port.
    silent = socket.socket(); silent.bind(("127.0.0.1", 0)); silent.listen(5)   # accepts, never answers
    assert br.probe({"listen_port": silent.getsockname()[1], "use_tls": False}) is False
    silent.close()
    print("probe: port open but not answering HTTP -> treated as stuck")

    # config.json damaged (power cut while saving / typo) -> restored from the backup.
    (DATA / "config.json").write_text('{"backend": "serial", "listen_port": ', encoding="utf-8")
    cfg = runner.config()
    assert cfg["listen_port"] == port, "must be restored from config.json.bak"
    assert "restored from the last backup" in runner.notice
    assert list(DATA.glob("config.damaged-*.json")), "the damaged file must be kept"
    assert any(runner.notice == t for _, t, _ in br.health(cfg, runner))
    print("config.json damaged -> restored from the backup, shown in Checks")
    print("\nALL RUNNER TESTS PASSED")


if __name__ == "__main__":
    main()
