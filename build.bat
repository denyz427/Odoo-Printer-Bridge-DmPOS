@echo off
setlocal
cd /d "%~dp0"
title Building DmPOS.exe

rem When called by build-installer.bat, do not stop and wait for a key.
set "PAUSE_CMD=pause"
rem "type nul" = an empty command. NOT "rem": rem would also switch off "& exit /b 1".
if defined DMPOS_WITHOUT_PAUSE set "PAUSE_CMD=type nul"

rem Builds the folder dist\DmPOS, not a single .exe: antivirus often suspects an .exe that unpacks itself.

where py >nul 2>&1
if errorlevel 1 (
    echo Python is not installed. See BUILDING-THE-INSTALLER.html, step 1.
    %PAUSE_CMD%
    exit /b 1
)

rem Python is locked to 3.12: the pinned versions in requirements.txt are tested with it.
py -3.12 --version >nul 2>&1
if errorlevel 1 (
    echo Python 3.12 is not installed. Open Command Prompt and type:
    echo     py install 3.12
    echo then run build.bat again.
    %PAUSE_CMD%
    exit /b 1
)
if not exist .venv (
    echo [1/4] Creating a separate Python 3.12 environment .venv ...
    py -3.12 -m venv .venv
    if errorlevel 1 ( echo Could not create .venv & %PAUSE_CMD% & exit /b 1 )
)

echo [2/4] Installing libraries (needs internet, only slow on the first build) ...
.venv\Scripts\python -m pip install --upgrade pip >nul
.venv\Scripts\python -m pip install -r requirements-build.txt
if errorlevel 1 ( echo Could not install the libraries & %PAUSE_CMD% & exit /b 1 )

echo [3/4] Testing the bridge, printers and security ...
.venv\Scripts\python tests\test_runner.py
if errorlevel 1 ( echo RUNNER TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_security.py
if errorlevel 1 ( echo SECURITY TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_text.py
if errorlevel 1 ( echo TEXT MODE TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_dotmatrix.py
if errorlevel 1 ( echo DOT MATRIX TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_printer_windows.py
if errorlevel 1 ( echo PRINTER LIST TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_connection.py
if errorlevel 1 ( echo PRINTER CONNECTION TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_package.py
if errorlevel 1 ( echo PACKAGE INTEGRITY TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )
.venv\Scripts\python tests\test_logo_laser.py
if errorlevel 1 ( echo LOGO AND LASER PRINTER TESTS FAILED - build cancelled & %PAUSE_CMD% & exit /b 1 )

echo [4/4] Building the .exe ...
.venv\Scripts\python -m PyInstaller --noconfirm --clean DmPOS.spec
if errorlevel 1 ( echo Build FAILED & %PAUSE_CMD% & exit /b 1 )
if exist build rmdir /s /q build

echo.
echo DONE: dist\DmPOS\DmPOS.exe
echo Copy the WHOLE folder dist\DmPOS to each PC that prints from Odoo, not just the .exe file.
%PAUSE_CMD%
