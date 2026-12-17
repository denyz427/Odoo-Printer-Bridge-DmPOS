"""Package integrity: values that must match across several files, so they never drift apart silently.
Run: python tests/test_package.py"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import paths
import winutil

ISS = (ROOT / "installer" / "DmPOS.iss").read_text(encoding="utf-8")


def test_version_plus_name_exe_since_paths():
    """DmPOS.spec builds the version information of DmPOS.exe from app/paths.py (one source)."""
    assert re.fullmatch(r"\d+\.\d+\.\d+", paths.APP_VERSION), "APP_VERSION: three numbers, e.g. 1.9.1"
    spec = (ROOT / "DmPOS.spec").read_text(encoding="utf-8")
    for content in ("paths.APP_VERSION.split", 'StringStruct("ProductName", paths.APP_NAME)',
                'StringStruct("FileVersion", paths.APP_VERSION)', 'StringStruct("ProductVersion", paths.APP_VERSION)',
                'StringStruct("OriginalFilename", f"{paths.APP_NAME}.exe")', "version=INFO_VERSION",
                'name="DmPOS", console=False'):
        assert content in spec, content
    assert not (ROOT / "build_tools" / "file_version_info.txt").exists(), "the old version file is no longer used"


def test_name_app_one_source():
    """APP_NAME is used as the shortcut name and in the installer; the data folder stays DmPOS."""
    name = paths.APP_NAME
    assert name and name == name.strip() and not name.endswith("."), "APP_NAME empty / has spaces at the edges"
    assert not set(name) & set('\\/:*?"<>|{},%') and name.isprintable(), \
        "APP_NAME must not contain \\ / : * ? \" < > | { } , % (shortcut and installer name)"
    assert paths.APP_TITLE and paths.APP_TITLE.isprintable()
    assert paths.FOLDER_DATA == "DmPOS", "the data folder %APPDATA%\\DmPOS must not change"
    code = (ROOT / "app" / "paths.py").read_text(encoding="utf-8")
    assert '/ FOLDER_DATA' in code and '/ APP_NAME' not in code, "the data folder must not follow APP_NAME"


def test_installer_match_using_app():
    assert f"AppMutex={winutil.APP_MUTEX_NAME}" in ISS, "installer mutex name = app"
    assert f"RunValue = '{winutil.RUN_VALUE}'" in ISS, "installer autostart name = app"
    assert f"RunKey = '{winutil.RUN_KEY}'" in ISS
    assert re.search(r"^AppId=\{\{8F3C2A51-6B7D-4E0A-9C1F-3D5E7A9B2C41\}$", ISS, re.M), "AppId must not change"
    assert "runasoriginaluser" in ISS, "the app must not be opened as Administrator"
    # Installer name = ProductName of DmPOS.exe (= paths.APP_NAME); the install folder stays DmPOS
    assert '#define AppName Str(GetStringFileInfo(DistDir + "\\" + ExeBuild, PRODUCT_NAME))' in ISS
    assert '#define AppName   "' not in ISS, "the app name must no longer be written in the installer"
    assert re.search(r"^DefaultDirName=\{autopf\}\\DmPOS$", ISS, re.M)
    for old in ("{autoprograms}\\DmPOS.lnk", "{autoprograms}\\Panduan Pemakaian DmPOS.lnk",
                 "{autodesktop}\\DmPOS.lnk", "{autoprograms}\\DmPOS Odoo Printer Bridge.lnk",
                 "{autoprograms}\\Panduan Pemakaian DmPOS Odoo Printer Bridge.lnk",
                 "{autodesktop}\\DmPOS Odoo Printer Bridge.lnk", "{autoprograms}\\Panduan Pemakaian {#AppName}.lnk"):
        assert f'Type: files; Name: "{old}"' in ISS, f"old shortcut removed on update: {old}"
    for rel in re.findall(r'Source: "\{#Root\}([^"]+)"', ISS):
        assert (ROOT / rel.replace("\\", "/")).is_file(), f"installer file missing: {rel}"
    assert (ROOT / "app" / "assets" / "dmpos.ico").is_file()



def test_exe_installed_named_app():
    """DmPOS.exe is installed under the app name; the old .exe is removed and an autostart into the app folder is
    redirected to the new .exe with the same text as winutil.launch_command."""
    assert '#define ExeBuild  "DmPOS.exe"' in ISS and '#define ExeName   AppName + ".exe"' in ISS
    assert "ExpandConstant('{app}\\{#ExeNameCode}')" in ISS, ".exe name in [Code]: quotes doubled"
    assert ('Source: "{#DistDir}\\*"; DestDir: "{app}"; Excludes: "\\{#ExeBuild}"; Flags: ignoreversion '
            'recursesubdirs createallsubdirs') in ISS, "the build result must not also be installed under the old name"
    assert 'Source: "{#DistDir}\\{#ExeBuild}"; DestDir: "{app}"; DestName: "{#ExeName}"; Flags: ignoreversion' in ISS
    assert 'Type: files; Name: "{app}\\{#ExeBuild}"' in ISS, "the old .exe is removed on update"
    for key in ("Filename: \"{app}\\{#ExeName}\"", "UninstallDisplayIcon={app}\\{#ExeName}"):
        assert key in ISS, key
    assert ISS.count("{app}\\{#ExeBuild}") == 1, "the old name is only for removal, not for shortcuts / autostart"
    # The autostart content written by the installer = winutil.launch_command of the installed .exe.
    assert "RegWriteStringValue(HKCU, RunKey, RunValue, '\"' + NewExe + '\" --autostart')" in ISS
    old_frozen, old_exe = getattr(sys, "frozen", None), sys.executable
    try:
        sys.frozen, sys.executable = True, r"C:\Program Files\DmPOS\X.exe"
        assert winutil.launch_command() == '"C:\\Program Files\\DmPOS\\X.exe" --autostart'
    finally:
        sys.executable = old_exe
        if old_frozen is None:
            del sys.frozen
        else:
            sys.frozen = old_frozen
    # Program in the autostart command (used by winutil.repair_autostart).
    for command, expect in (('"C:\\Program Files\\DmPOS\\DmPOS.exe" --autostart',
                             "C:\\Program Files\\DmPOS\\DmPOS.exe"),
                            ('"C:\\a b\\x.exe"', "C:\\a b\\x.exe"), ("C:\\x.exe --autostart", "C:\\x.exe"),
                            ('"C:\\no close.exe', "C:\\no close.exe"), ("  ", None), ('""', None)):
        result = winutil.exe_command(command)
        assert (str(result) if result else None) == expect, (command, result)
    assert winutil.repair_autostart() is False, "not from an .exe (tests, source code): autostart not touched"
    _trial_repair_autostart()


def _trial_repair_autostart():
    """winutil.repair_autostart with a fake registry (even on Windows the real registry is not touched)."""
    import tempfile, types
    folder = Path(tempfile.mkdtemp())
    new = folder / "DmPOS - App Name.exe"
    new.write_bytes(b"")
    reg: dict[str, str] = {}
    fake = types.SimpleNamespace(
        HKEY_CURRENT_USER=1, KEY_SET_VALUE=2, REG_SZ=1,
        QueryValueEx=lambda key, name: (reg[name], 1) if name in reg else (_ for _ in ()).throw(OSError(name)),
        SetValueEx=lambda key, name, _r, _j, value: reg.__setitem__(name, value),
        DeleteValue=lambda key, name: reg.pop(name))

    class Lock:
        def __enter__(self): return self
        def __exit__(self, *a): return False
    fake.OpenKey = lambda *a: Lock()
    keep = (sys.modules.get("winreg"), winutil.IS_WINDOWS, getattr(sys, "frozen", None), sys.executable)
    try:
        sys.modules["winreg"], winutil.IS_WINDOWS, sys.frozen, sys.executable = fake, True, True, str(new)
        assert winutil.repair_autostart() is False, "no autostart: none is created"
        other = folder.parent / "lain" / "DmPOS.exe"
        for value, expect in ((f'"{folder / "DmPOS.exe"}" --autostart', True),       # old .exe, already removed
                             (f'"{new}" --autostart', False),                          # already correct
                             (f'"{other}" --autostart', False)):                         # another copy: left alone
            reg[winutil.RUN_VALUE] = value
            assert winutil.repair_autostart() is expect, value
            assert reg[winutil.RUN_VALUE] == (f'"{new}" --autostart' if expect else value), reg
    finally:
        winreg_original, winutil.IS_WINDOWS, frozen, sys.executable = keep
        if winreg_original is None:
            sys.modules.pop("winreg", None)
        else:
            sys.modules["winreg"] = winreg_original
        if frozen is None:
            del sys.frozen
        else:
            sys.frozen = frozen


def test_script_bat_safe():
    build = (ROOT / "build.bat").read_text(encoding="utf-8")
    # "rem" would also switch off "& exit /b 1" on the same line.
    assert 'set "PAUSE_CMD=rem"' not in build and 'set "PAUSE_CMD=type nul"' in build
    for name in ("test_runner", "test_security", "test_text", "test_dotmatrix",
                 "test_printer_windows", "test_connection", "test_package", "test_logo_laser"):
        assert f"tests\\{name}.py" in build, f"build.bat must run {name}"
        assert f"tests\\{name}.py" in (ROOT / "run-tests.bat").read_text(encoding="utf-8")
    for bat in ROOT.glob("*.bat"):
        assert b"\r\n" in bat.read_bytes(), f"{bat.name} must use Windows line endings (CRLF)"


def test_content_app():
    """Printer bridge only: the receipt layout is set in Odoo (dm_receipt), so no zip generator or Receipt Layout tab.
    The Odoo modules are not kept here; their data contract is tested from tests/fixtures."""
    app = ROOT / "app"
    for missing in ("laporan_builder.py", "modul_siap.py", "nota_builder.py", "metode.py", "template"):
        assert not (app / missing).exists(), missing
    gui = (app / "gui.py").read_text(encoding="utf-8")
    for text in ("Laporan PDF", "Modul Lain", "import laporan_builder", "import nota_builder", "Tampilan Nota  "):
        assert text not in gui, text
    for tab in ("Status", "Odoo & Security", "Small Receipts", "Large Printer", "Laser & Inkjet Printer"):
        assert f'text="  {tab}  "' in gui, tab
    sequence = [gui.index(f"self._build_{n}(book)") for n in ("status", "odoo", "printer", "dotmatrix", "laser")]
    assert sequence == sorted(sequence), "tab order: Status, Odoo & Security, Small Receipts, Large Printer, Laser & Inkjet Printer"
    spec = (ROOT / "DmPOS.spec").read_text(encoding="utf-8")
    assert "template" not in spec
    assert "modul_odoo" not in spec and "modul_odoo" not in ISS and not (ROOT / "modul_odoo").exists()
    assert (ROOT / "tests" / "fixtures" / "payload_text_dm_receipt.json").is_file(), "text mode contract with dm_receipt"
    assert (ROOT / "tests" / "fixtures" / "payload_dotmatrix_logo.json").is_file(), "letterhead logo contract (version 3)"


def test_without_compressor_plus_ready_mark_hand():
    """No one-file mode / UPX (the pattern antivirus suspects most often); signing optional."""
    spec = (ROOT / "DmPOS.spec").read_text(encoding="utf-8")
    build = (ROOT / "build.bat").read_text(encoding="utf-8")
    assert "ONEFILE" not in spec and "onefile" not in build.lower().replace("mode \"onefile\"", "")
    assert "upx=True" not in spec and spec.count("upx=False") == 2
    assert "pypdfium2_raw" in spec, "PDFium is bundled (tab Laser & Inkjet Printer)"
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    assert "pypdfium2==" in req, "pypdfium2 version is locked"
    install = (ROOT / "build-installer.bat").read_text(encoding="utf-8")
    assert ":endorse" in install and "DMPOS_SIGN_SHA1" in install and "/tr http" in install
    assert '{userappdata}\\DmPOS\\cache' in ISS, "escpos profile cache removed on uninstall"


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_")]
    for t in tests:
        t()
        print("PASS", t.__name__)
    print(f"\n{len(tests)} package tests passed")
