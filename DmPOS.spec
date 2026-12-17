# -*- mode: python ; coding: utf-8 -*-
# PyInstaller recipe for DmPOS, used by build.bat. Builds a folder, without UPX or one-file mode: a self-unpacking
# .exe is what antivirus programs suspect most often. A folder also opens faster and can be signed.
import os
import sys
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                 VarFileInfo, VarStruct, VSVersionInfo)

sys.path.insert(0, os.path.join(SPECPATH, "app"))
import paths  # noqa: E402  - app name and version: one source (app/paths.py)

ICON = os.path.join("app", "assets", "dmpos.ico")

# installer/DmPOS.iss reads ProductName and the version from DmPOS.exe. The installer installs it as
# paths.APP_NAME + ".exe".
NUMERIC_VERSION = tuple(int(x) for x in paths.APP_VERSION.split(".")) + (0,)
INFO_VERSION = VSVersionInfo(
    ffi=FixedFileInfo(filevers=NUMERIC_VERSION, prodvers=NUMERIC_VERSION, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1,
                      subtype=0x0, date=(0, 0)),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "denyz427"),
            StringStruct("FileDescription", f"{paths.APP_NAME} - Bridge between the cashier printers and Odoo POS"),
            StringStruct("FileVersion", paths.APP_VERSION),
            StringStruct("InternalName", "DmPOS"),
            StringStruct("OriginalFilename", f"{paths.APP_NAME}.exe"),      # the installed name
            StringStruct("ProductName", paths.APP_NAME),
            StringStruct("ProductVersion", paths.APP_VERSION)])]),
        VarFileInfo([VarStruct("Translation", [1033, 1200])]),
    ],
)

datas = [
    (os.path.join("app", "assets"), "assets"),
]
datas += collect_data_files("escpos")                  # capabilities.json of python-escpos
datas += collect_data_files("pypdfium2") + collect_data_files("pypdfium2_raw")   # PDFium: tab Laser & Inkjet Printer
binaries = collect_dynamic_libs("pypdfium2_raw")       # pdfium.dll

hiddenimports = collect_submodules("escpos") + collect_submodules("pypdfium2") + [
    "serial.tools.list_ports",
    "win32print", "win32api", "win32con", "win32ui", "pywintypes",   # win32ui: printer through driver (GDI)
]

a = Analysis(
    [os.path.join("app", "main.py")],
    pathex=["app"],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["matplotlib", "scipy", "pandas", "IPython", "pytest"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="DmPOS", console=False, icon=ICON, upx=False,
          version=INFO_VERSION)
coll = COLLECT(exe, a.binaries, a.datas, name="DmPOS", upx=False)
