"""Starts and stops the ePOS bridge (odoo_epos_bridge.py) in a thread, so the app window stays responsive."""
from __future__ import annotations

import copy
import http.client
import json
import logging
import shutil
import ssl
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable

import odoo_epos_bridge as bridge
import paths

log = logging.getLogger("dmpos")

# The emergency button also clears the Windows print queues (jobs of other programs too); the bridge has no Windows
# code, so the hook is set here.
try:
    import winutil
    bridge.purge_hook = winutil.purge_print_queues
except Exception:                                        # not Windows / module missing
    pass

# Defaults when there is no config.json yet: an Epson TM-U220B through the Epson virtual COM port.
FIRST_RUN_DEFAULTS: dict[str, Any] = {"backend": "serial", "serial_device": "COM3",
                                      "profile": "TM-U220B"}

MIGRATE_FILES = ("config.json", "cert.pem", "key.pem", "ca.pem", "ca-key.pem", "state.json")


class BridgeRunner:
    """One bridge server per process, can be started/stopped any number of times."""

    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        # The bridge watchdogs keep a reference to this dict: update it in place, never replace it.
        self._cfg: dict[str, Any] = {}
        # config.json as it was at the last start (self._cfg changes afterwards), for config_changed.
        self._cfg_start: dict[str, Any] = {}
        self._watchdogs_started = False
        self.address: str = ""
        self.last_error: str = ""
        # The supervisor restarts the bridge as long as this is True.
        self.want_running = False
        self.auto_restarts = 0
        self.notice = ""                 # config recovery message, shown in Checks
        self._started_at = 0.0
        self._retry_at = 0.0
        self._backoff = 5.0
        self._next_probe = 0.0
        self._probe_failures = 0
        self._restarting = False

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def config(self) -> dict[str, Any]:
        """Settings from config.json. Never fails: creates a missing file, restores a damaged one from the backup."""
        path = bridge.CONFIG_PATH
        if not path.exists():
            _write_json(path, _first_run_config())
        try:
            cfg = bridge.load_config(quiet=True)
        except SystemExit as exc:
            return self._recover_config(str(exc).strip())
        backup = _backup_path(path)
        if not backup.exists():
            shutil.copy2(path, backup)
        return cfg

    def _recover_config(self, reason: str) -> dict[str, Any]:
        path = bridge.CONFIG_PATH
        broken = path.with_name(f"config.damaged-{time.strftime('%Y%m%d-%H%M%S')}.json")
        try:
            path.replace(broken)
        except OSError:
            pass
        backup = _backup_path(path)
        if _is_valid_json(backup):
            shutil.copy2(backup, path)
            self.notice = (f"config.json was damaged and has been restored from the last backup. "
                           f"The damaged file was saved as {broken.name}.")
        else:
            _write_json(path, _first_run_config())
            self.notice = (f"config.json was damaged and there is no backup: the printer settings are back "
                           f"to the defaults. The damaged file was saved as {broken.name}.")
        log.error("%s\nCause: %s", self.notice, reason.splitlines()[0] if reason else "-")
        return bridge.load_config(quiet=True)

    def config_changed(self) -> bool:
        """True when config.json changed since the start: the bridge reads it only at start, so it needs a restart."""
        return self.running and self.config() != self._cfg_start

    def save_config(self, updates: dict[str, Any]) -> None:
        """Write changes to config.json without dropping other keys that already exist."""
        path = bridge.CONFIG_PATH
        try:
            current = bridge.upgrade_legacy_config(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            current = dict(bridge.DEFAULT_CONFIG)
        current.update(updates)
        _write_json(path, current)
        shutil.copy2(path, _backup_path(path))          # backup = last healthy version

    def start(self) -> None:
        """The user wants the bridge to run (button Start / autostart)."""
        self.want_running = True
        self._backoff = 5.0
        self._start_thread()

    def _start_thread(self) -> None:
        with self._lock:
            if self.running:
                return
            self.last_error = ""
            self._started_at = time.monotonic()
            self._next_probe = self._started_at + 15      # give the server time to get ready
            self._probe_failures = 0
            self._thread = threading.Thread(target=self._run, name="bridge-server", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 8.0) -> None:
        """The user stops the bridge: the supervisor will not start it again."""
        self.want_running = False
        self._stop_thread(timeout)

    def _stop_thread(self, timeout: float = 8.0) -> None:
        with self._lock:
            thread = self._thread
            if thread is None or not thread.is_alive():
                return
            # So serve_resilient does not take this stop for a "rebuild after sleep" request.
            bridge._restart_requested.clear()
            httpd = bridge._httpd
            if httpd is not None:
                threading.Thread(target=httpd.shutdown, daemon=True).start()
        thread.join(timeout)

    def restart(self) -> None:
        want = self.want_running
        self._stop_thread()
        if want:
            self._start_thread()

    def supervise(self) -> None:
        """
        Called by the app window every few seconds. Restarts a dead bridge with a pause doubling from 5 s up to
        5 minutes (so the log is not flooded), and an alive bridge that failed two probes in a row.
        """
        if not self.want_running or self._restarting:
            return
        now = time.monotonic()
        if not self.running:
            if now >= self._retry_at:
                self.auto_restarts += 1
                reason = self.last_error.splitlines()[0] if self.last_error else "stopped unexpectedly"
                log.warning("Bridge not running (%s). Restarting automatically...", reason)
                self._retry_at = now + self._backoff
                self._backoff = min(self._backoff * 2, 300.0)
                self._start_thread()
            return
        if now - self._started_at > 120:
            self._backoff = 5.0                           # stable: short pause again
        if now < self._next_probe:
            return
        self._next_probe = now + 30
        if probe(self._cfg):
            self._probe_failures = 0
            return
        self._probe_failures += 1
        if self._probe_failures >= 2:
            self._probe_failures = 0
            self.auto_restarts += 1
            log.warning("Bridge did not answer two checks in a row. Restarting...")

            def do_restart() -> None:
                self._restarting = True
                try:
                    self.restart()
                finally:
                    self._restarting = False
            threading.Thread(target=do_restart, name="bridge-restart", daemon=True).start()

    def _run(self) -> None:
        cfg = self.config()
        self._cfg_start = copy.deepcopy(cfg)
        self._cfg.clear()
        self._cfg.update(cfg)
        cfg = self._cfg
        bridge.setup_logging(cfg)
        try:
            ensure_certificate(cfg)
            self.address = bridge.sync_ip(cfg)
            httpd = bridge.build_server(cfg)
        except SystemExit as exc:                       # bridge message for the user
            self.last_error = str(exc).strip()
            log.error("Bridge could not be started:\n%s", self.last_error)
            return
        except Exception:
            self.last_error = traceback.format_exc()
            log.error("Bridge could not be started:\n%s", self.last_error)
            return

        scheme = "https" if cfg["use_tls"] else "http"
        log.info("=" * 60)
        log.info("Bridge ready: %s://%s:%s  (backend %s)", scheme, cfg["listen_host"],
                 cfg["listen_port"], cfg["backend"])
        density = bridge.dots_per_mm(cfg)
        if not cfg.get("receipt_active", True):
            log.info("Small receipts: OFF on this PC.")
        elif density:
            log.info("Calibration: %.2f x %.2f dots/mm, print area %.1f mm",
                     density[0], density[1], float(cfg["calibration_width_mm"]))
        else:
            log.warning("Calibration NOT filled in yet. The receipt size is not exact yet (tab Small Receipts).")
        if cfg.get("receipt_active", True):
            log.info("Enter in the ePos Printer field in Odoo: %s", self.address)
        if cfg.get("dotmatrix_active"):
            import dotmatrix
            try:
                dotmatrix.target(cfg)
                log.info("Dot matrix: ON, printer \"%s\", address %s://127.0.0.1:%s%s", cfg.get("dotmatrix_printer"),
                         scheme, cfg["listen_port"], bridge.DOTMATRIX_PATH)
            except ValueError as exc:
                log.info("Dot matrix: on, not in use yet: %s.", exc)
        log.info("=" * 60)

        if not self._watchdogs_started:                 # endless daemons: start once per process
            bridge.start_cert_watchdog(cfg)
            bridge.start_resume_watchdog(cfg)
            self._watchdogs_started = True
        try:
            bridge.serve_resilient(httpd, cfg)
        except Exception:
            log.error("Server stopped because of an error:\n%s", traceback.format_exc())
        finally:
            try:
                (bridge._httpd or httpd).server_close()
            except Exception:
                pass
            bridge._httpd = None
            bridge._restart_requested.clear()
            log.info("Bridge stopped.")


# One-off actions (run in a worker thread by the GUI)

def _backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def _is_valid_json(path: Path) -> bool:
    try:
        json.loads(path.read_text(encoding="utf-8"))
        return True
    except (OSError, ValueError):
        return False


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Atomic write: the old file stays whole until the new file is completely written."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def _first_run_config() -> dict[str, Any]:
    cfg = dict(bridge.DEFAULT_CONFIG)
    cfg.update(FIRST_RUN_DEFAULTS)
    return cfg


def probe(cfg: dict[str, Any]) -> bool:
    """
    True when the server answers HTTP. A port connect is not enough: the OS accepts it even when the server is
    stuck. Any answer (200, 403) and certificate errors count as alive: those are for the Checks panel, not a restart.
    """
    if not cfg:
        return True
    port = int(cfg.get("listen_port", 443))
    try:
        if cfg.get("use_tls"):
            ca = bridge.APP_DIR / "ca.pem"
            if not ca.exists():
                return bridge.server_is_healthy(cfg)
            ctx = ssl.create_default_context(cafile=str(ca))
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                "127.0.0.1", port, timeout=5, context=ctx)
        else:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET", "/")
            conn.getresponse().read()
            return True
        finally:
            conn.close()
    except ssl.SSLCertVerificationError:
        return True
    except (OSError, ssl.SSLError, http.client.HTTPException):
        return False


def run_tool(name: str, done: Callable[[bool, str], None]) -> None:
    """Run a bridge action in a separate thread; done(ok, message) is called afterwards."""
    def work() -> None:
        try:
            cfg = bridge.load_config(quiet=True)
            bridge.setup_logging(cfg)
            if name == "selftest":
                bridge.selftest(cfg)
            elif name == "calibrate":
                bridge.calibrate(cfg)
            elif name == "reset_printer":
                bridge.reset_printer(cfg)
            elif name == "trial_text":
                bridge.trial_text(cfg)
            elif name == "trial_dotmatrix":
                bridge.trial_dotmatrix(cfg)
            elif name == "trial_printer_small":
                bridge.trial_printer_small(cfg)
            elif name == "trial_laser":
                bridge.trial_laser(cfg)
            elif name == "doctor":
                bridge.doctor()
            elif name == "status":
                print("\nReceipt printer status:")
                for text in bridge.inspect_status(cfg):
                    print(f"  - {text}")
            elif name == "make_cert":
                if not bridge.make_certificate(cfg, bridge.detect_lan_ip(), install=False):
                    done(False, "The certificate could not be created. See the log.")
                    return
            else:
                raise ValueError(name)
            done(True, "")
        except SystemExit as exc:
            done(False, str(exc).strip())
        except Exception as exc:
            log.error("%s failed:\n%s", name, traceback.format_exc())
            done(False, f"{type(exc).__name__}: {exc}")
    threading.Thread(target=work, name=f"tool-{name}", daemon=True).start()


def ensure_certificate(cfg: dict[str, Any]) -> None:
    """
    Create a missing certificate WITHOUT installing the CA. The bridge alone would install it into the machine store,
    which fails without Administrator rights; the app installs it with a button into the user store.
    """
    if cfg.get("use_tls") and cfg.get("auto_cert") and not (bridge.APP_DIR / cfg["certfile"]).exists():
        bridge.make_certificate(cfg, bridge.detect_lan_ip(), install=False)


def health(cfg: dict[str, Any], runner: "BridgeRunner | None" = None) -> list[tuple[bool | None, str, str]]:
    """(ok, message, target tab) for the Checks panel. ok None = neutral: a printer enabled but not chosen yet."""
    import sys
    items: list[tuple[bool | None, str, str]] = []
    if runner is not None and runner.notice:
        items.append((False, runner.notice, "folder"))
    if runner is not None and runner.auto_restarts >= 3:
        items.append((False, f"The bridge has been restarted automatically {runner.auto_restarts} times since "
                             "the app was opened. Check the log if it keeps growing.", "log"))
    if cfg.get("use_tls"):
        days = bridge.cert_days_left(bridge.APP_DIR / cfg["certfile"])
        installed = bool(bridge.read_state().get("ca_installed"))
        if days is None:
            items.append((False, "No HTTPS certificate yet (created automatically when the bridge starts).", "odoo"))
        elif sys.platform == "win32" and not installed:
            items.append((False, "The HTTPS certificate is not trusted by Windows yet — browsers will refuse it.", "cert"))
        elif days < 30 and not (bridge.APP_DIR / "ca-key.pem").exists():
            items.append((False, f"The HTTPS certificate expires in {days} days and CANNOT be renewed "
                                 "automatically (the CA key was removed). Press Replace CA.", "replace_ca"))
        elif days < 30:
            items.append((True, f"HTTPS certificate: {days} days left — renewed automatically.", ""))
        else:
            items.append((True, f"HTTPS certificate ready ({days} days left).", ""))
    constrained = bridge.ca_is_constrained(bridge.APP_DIR / "ca.pem")
    if constrained is False:
        items.append((False, "Old CA without constraints: if its key is stolen, it could be used to "
                             "fake any site (including banks) on this PC.", "replace_ca"))
    allowed = bridge.normalize_allowed_origins(cfg)
    items.append((bool(allowed), "Odoo address filled in." if allowed
                  else "Odoo address not filled in — EVERY print request is refused.", "odoo"))
    # Deliberately no Allow button: one click on Yes could let a foreign site print and open the cash drawer.
    for origin in sorted(bridge.Handler.rejected_origins - set(allowed)):
        items.append((False, f"Refused: print request from {origin}. If this is your shop's Odoo, type or paste "
                             "its address in tab Odoo & Security, then Save.", "odoo"))
    receipts_on = bool(cfg.get("receipt_active", True))
    calibrated = bridge.dots_per_mm(cfg) is not None
    if receipts_on:
        items.append((calibrated, "Size calibration filled in." if calibrated
                      else "Size calibration not filled in — receipts print narrow and too long.", "printer"))
    big_items = _health_dotmatrix(cfg) if cfg.get("dotmatrix_active") else []
    pdf = _health_laser(cfg) if cfg.get("laser_active") else []
    if not receipts_on and all(ok is None for ok, _t, _k in big_items + pdf):      # off, or no printer chosen yet
        items.append((False, "Small receipts are not enabled, and neither the large printer nor the laser printer is "
                             "enabled or chosen: this PC prints nothing.", "printer"))
    items += big_items + pdf
    if receipts_on and cfg.get("backend") == "serial":
        ports = [dev for dev, _ in serial_ports()]
        device = str(cfg.get("serial_device", ""))
        ok = not ports or device.upper() in (p.upper() for p in ports)   # no list: do not guess
        items.append((ok, f"Printer on {device}." if ok
                      else f"{device} not found. Available ports: {', '.join(ports)}", "printer"))
    elif receipts_on and cfg.get("backend") in ("win32raw", "win32gdi"):
        name_ = str(cfg.get("printer_name") or "")
        known = _printer_cache()
        ok = bool(name_) and (not known or name_.casefold() in {n.casefold() for n in known}
                             or bridge.printer_can_opened(name_))
        items.append((ok, f"Receipt printer: {name_}." if ok else
                      ("Windows printer for receipts not chosen yet." if not name_
                       else f"Printer \"{name_}\" not found in Windows."), "printer"))
        if ok and cfg.get("backend") == "win32gdi":
            items.append((True, "Printer through driver: choose Image mode in Odoo; the cash drawer cannot be opened "
                                "through this route.", ""))
    elif receipts_on and cfg.get("backend") == "file":
        import connection
        path_ = str(cfg.get("file_device") or "")
        ok = connection.exists_device(path_)
        items.append((ok, f"Printer on {path_}." if ok else f"{path_} does not exist.", "printer"))
    return items


_cache_printer: tuple[float, list[str]] = (0.0, [])


def _printer_cache() -> list[str]:
    """
    Windows printer list, cached for 60 s. The Checks panel refreshes every 3 s and the list can be slow with
    network printers, so reading it each time would make the window stutter.
    """
    global _cache_printer
    stamp, names = _cache_printer
    if time.monotonic() - stamp > 60:
        names = windows_printers()
        _cache_printer = (time.monotonic(), names)
    return names


def _health_dotmatrix(cfg: dict[str, Any]) -> list[tuple[bool | None, str, str]]:
    """Large printer checks (only when enabled; printer not chosen yet = neutral)."""
    import dotmatrix
    import connection
    try:
        kind, name_ = dotmatrix.target(cfg)
    except connection.PendingSelected:
        return [(None, "Large printer not chosen yet: this PC does not print large receipts, invoices and delivery notes yet.",
                 "dotmatrix")]
    except ValueError as exc:
        return [(False, f"Large printer: {exc}.", "dotmatrix")]
    if kind in ("win32raw", "win32gdi"):
        known = _printer_cache()
        if known and name_.casefold() not in {n.casefold() for n in known} and not bridge.printer_can_opened(name_):
            return [(False, f"Large printer \"{name_}\" not found in Windows.", "dotmatrix")]
    elif kind == "serial":
        ports = [dev.upper() for dev, _ in serial_ports()]
        if ports and name_.upper() not in ports:
            return [(False, f"Large printer port {name_} not found. Available ports: {', '.join(ports)}",
                     "dotmatrix")]
    elif kind == "file" and not connection.exists_device(name_):
        return [(False, f"Large printer port/file {name_} does not exist.", "dotmatrix")]
    shown = name_ if kind != "usbprint" else connection.remark_usbprint(name_)
    return [(True, f"Large printer: {shown} ({connection.NAME_KIND_DOTMATRIX.get(kind, kind)}).", "")]


def _health_laser(cfg: dict[str, Any]) -> list[tuple[bool | None, str, str]]:
    """Laser printer checks (only when enabled; printer not chosen yet = neutral)."""
    import connection
    import laser
    try:
        name_ = laser.target(cfg)
    except connection.PendingSelected:
        return [(None, "Laser printer not chosen yet: PDFs from Odoo are printed through the browser as usual.", "laser")]
    except ValueError as exc:
        return [(False, f"Laser printer: {exc}.", "laser")]
    if laser.backend(cfg) == "windows":
        if not laser.can_pdf_windows():
            return [(False, f"Laser printer through Windows only works in {paths.APP_NAME} for Windows.", "laser")]
        known = _printer_cache()
        if known and name_.casefold() not in {n.casefold() for n in known} and not bridge.printer_can_opened(name_):
            return [(False, f"Laser printer \"{name_}\" not found in Windows.", "laser")]
    return [(True, f"Laser printer: {name_}.", "")]


def replace_ca(runner: "BridgeRunner") -> str | None:
    """Create a new constrained CA (without installing it). Returns the fingerprint of the old CA."""
    was_running = runner.running
    runner.stop()
    try:
        return bridge.replace_ca(runner.config(), bridge.detect_lan_ip(), install=False)
    finally:
        if was_running:
            runner.start()


def cancel_printing() -> bool:
    """Stop the printing in progress. True if it was actually printing."""
    return bridge.cancel_printing()


def emergency_stop(cfg: dict[str, Any]) -> tuple[bool, list[str]]:
    """Returns (was printing, notes). Run in a worker thread: opening the port can take seconds."""
    was_printing = bridge.is_printing()
    return was_printing, bridge.emergency_stop(cfg)


def is_printing() -> bool:
    return bridge.is_printing()


def serial_ports() -> list[tuple[str, str]]:
    try:
        return bridge.list_serial_ports()
    except Exception:
        return []


def search_printer(cfg: dict[str, Any], trial_serial: bool = True, scan_network: bool = True) -> list[Any]:
    """Automatic search on all routes (connection.search_printer), including shared printers on servers."""
    import connection
    return connection.search_printer(
        cfg, trial_serial=trial_serial, scan_network=scan_network,
        listing_shared=lambda name_: bridge.printers_shared_on_server(bridge.server_since_name(name_)))


def windows_printers(name_extra: list[str] | None = None) -> list[str]:
    """For the Refresh button: includes known shared printers on servers (slower)."""
    try:
        return bridge.list_printers(network=True, name_extra=name_extra)
    except Exception:
        return []


def ca_path() -> Path:
    return bridge.APP_DIR / "ca.pem"


def mark_ca_installed() -> None:
    state = bridge.read_state()
    state["ca_installed"] = True
    bridge.write_state(state)


def migrate_from(folder: Path) -> list[str]:
    """Copy config & certificates from the old bridge folder. Returns the names of the copied files."""
    copied = []
    for name in MIGRATE_FILES:
        src = folder / name
        if src.is_file():
            shutil.copy2(src, bridge.APP_DIR / name)
            copied.append(name)
    return copied
