@echo off
setlocal
cd /d "%~dp0"
title Building the DmPOS installer

rem One click: build.bat, then Inno Setup packs installer_output\DmPOS-Setup-<version>.exe.
rem Optional code signing (fewer SmartScreen warnings): set DMPOS_SIGN_SHA1=<certificate SHA-1>, or
rem DMPOS_SIGN_PFX=<file.pfx> with DMPOS_SIGN_PASS. See BUILDING-THE-INSTALLER, section 11.

echo.
echo === Step 1 of 2: building dist\DmPOS (build.bat) ===
set DMPOS_WITHOUT_PAUSE=1
call build.bat
if errorlevel 1 (
    echo.
    echo build.bat FAILED. Read the messages above. The installer was not made.
    pause
    exit /b 1
)
set DMPOS_WITHOUT_PAUSE=
if not exist "dist\DmPOS\DmPOS.exe" (
    echo dist\DmPOS\DmPOS.exe not found. The installer was not made.
    pause
    exit /b 1
)
call :endorse "dist\DmPOS\DmPOS.exe"
if errorlevel 1 ( pause & exit /b 1 )

echo.
echo === Step 2 of 2: building the installer with Inno Setup ===
rem The location of ISCC.exe can be forced: set ISCC=D:\tools\Inno Setup 7\ISCC.exe
set "PF64=%ProgramFiles%"
set "PF86=%ProgramFiles(x86)%"
set "PFUSR=%LOCALAPPDATA%\Programs"
if not defined ISCC if exist "%PF64%\Inno Setup 7\ISCC.exe" set "ISCC=%PF64%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%PFUSR%\Inno Setup 7\ISCC.exe" set "ISCC=%PFUSR%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%PF86%\Inno Setup 7\ISCC.exe" set "ISCC=%PF86%\Inno Setup 7\ISCC.exe"
if not defined ISCC if exist "%PF86%\Inno Setup 6\ISCC.exe" set "ISCC=%PF86%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%PFUSR%\Inno Setup 6\ISCC.exe" set "ISCC=%PFUSR%\Inno Setup 6\ISCC.exe"
if not defined ISCC for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do if not defined ISCC set "ISCC=%%I"
if not defined ISCC (
    echo Inno Setup not found. Install it first - see BUILDING-THE-INSTALLER.html, step 2.
    echo The folder dist\DmPOS is ready; once Inno Setup is installed, run this file again.
    pause
    exit /b 1
)
echo Using: %ISCC%

"%ISCC%" "installer\DmPOS.iss"
if errorlevel 1 (
    echo.
    echo Inno Setup FAILED to build the installer. Read the messages above.
    pause
    exit /b 1
)

for %%F in (installer_output\DmPOS-Setup-*.exe) do (
    call :endorse "%%F"
    if errorlevel 1 ( pause & exit /b 1 )
)

rem SHA-256 lets each PC check that the installer was not damaged or changed on the way.
for %%F in (installer_output\DmPOS-Setup-*.exe) do (
    certutil -hashfile "%%F" SHA256 > "%%F.sha256.txt"
)

echo.
echo DONE. The installer is in the folder installer_output:
dir /b installer_output\DmPOS-Setup-*.exe
echo.
echo SHA-256 fingerprint (write it down or send it SEPARATELY from the installer file):
for %%F in (installer_output\DmPOS-Setup-*.exe) do certutil -hashfile "%%F" SHA256 | findstr /v /c:"CertUtil" /c:"hash"
echo.
echo Copy only the installer file to each PC that prints from Odoo, then double-click it.
pause
exit /b 0

rem :endorse <file> - sign it when a certificate is set (see top), otherwise skip.
:endorse
if not defined DMPOS_SIGN_SHA1 if not defined DMPOS_SIGN_PFX (
    echo No code signing: %~1
    exit /b 0
)
set "SIGNTOOL="
for /f "delims=" %%S in ('where signtool.exe 2^>nul') do if not defined SIGNTOOL set "SIGNTOOL=%%S"
if not defined SIGNTOOL for /f "delims=" %%S in ('dir /b /s "%ProgramFiles(x86)%\Windows Kits\10\bin\*signtool.exe" 2^>nul ^| findstr /i "\\x64\\"') do set "SIGNTOOL=%%S"
if not defined SIGNTOOL (
    echo signtool.exe not found: install the Windows SDK ^(part "Signing Tools"^), or clear
    echo DMPOS_SIGN_SHA1 / DMPOS_SIGN_PFX to build the installer without signing.
    exit /b 1
)
if defined DMPOS_SIGN_SHA1 (
    "%SIGNTOOL%" sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /sha1 %DMPOS_SIGN_SHA1% "%~1"
) else (
    "%SIGNTOOL%" sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 /f "%DMPOS_SIGN_PFX%" /p "%DMPOS_SIGN_PASS%" "%~1"
)
if errorlevel 1 (
    echo Signing FAILED for %~1
    exit /b 1
)
echo Signed: %~1
exit /b 0
