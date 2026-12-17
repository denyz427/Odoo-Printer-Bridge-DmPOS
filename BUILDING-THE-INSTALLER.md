# Building the DmPOS Installer

The end result of this guide is **one file**, for example
`DmPOS-Setup-1.12.1.0.exe`. That file is copied to the cashier PC and double-clicked.
The installer installs the whole app, creates shortcuts in the Start Menu (and on the
Desktop if chosen), and registers DmPOS in **Settings → Apps** so it can be
removed cleanly.

This work is done **on one PC only** (the build PC), which does not have to be a cashier PC.
The cashier PC needs neither Python nor Inno Setup.

App version: 1.12.1 (printer bridge only: POS receipts, large dot matrix printer and laser printer; the receipt
layout and the document layouts are set in Odoo)

---

## Contents

- [1. Is Inno Setup still the best choice?](#1-is-inno-setup-still-the-best-choice)
- [2. What you need](#2-what-you-need)
- [3. Step 1 — Install Python 3.12](#3-step-1-install-python-312)
- [4. Step 2 — Install Inno Setup](#4-step-2-install-inno-setup)
- [5. Step 3 — Prepare the source code](#5-step-3-prepare-the-source-code)
- [6. Step 4 — Double-click build-installer.bat](#6-step-4-double-click-build-installerbat)
- [7. Step 5 — Check the result](#7-step-5-check-the-result)
- [8. Step 6 — Test the installer before taking it to the shop](#8-step-6-test-the-installer-before-taking-it-to-the-shop)
- [9. The manual way through the Inno Setup window](#9-the-manual-way-through-the-inno-setup-window)
- [10. Making a new version](#10-making-a-new-version)
- [11. Windows SmartScreen warnings and code signing](#11-windows-smartscreen-warnings-and-code-signing)
- [12. What the installer does](#12-what-the-installer-does)
- [13. When something goes wrong](#13-when-something-goes-wrong)
- [14. Long-term maintenance](#14-long-term-maintenance)
- [15. What has and has not been tested](#15-what-has-and-has-not-been-tested)

---

## 1. Is Inno Setup still the best choice?

**Yes, for this app.** The reasons:

- The result is **one .exe file** that installs the complete app folder, creates
  shortcuts and provides an uninstaller. That is exactly what is needed.
- The recipe is one text file (`installer\DmPOS.iss`) that can be rebuilt at any
  time with one command. There are no clicks to remember.
- It is still actively developed. As of September 2026, the latest version is **Inno Setup
  7.1.0** (released 12 August 2026). Inno Setup 6 is still updated too
  (6.7.3, May 2026). The DmPOS recipe works with both.

The alternatives:

| Method | Result | Notes |
|---|---|---|
| **Inno Setup** (chosen) | One `setup.exe` | Simple recipe, complete documentation |
| NSIS | One `setup.exe` | Works just as well; its script language is harder to read |
| WiX / MSI | An `.msi` file | Useful if PCs are managed through Group Policy/Intune. Much more complicated, not needed for one shop |
| Copy the `dist\DmPOS` folder | Folder | The old way. No Start Menu shortcut and no uninstaller |
| ~~`build.bat onefile`~~ | — | Removed in 1.9: an .exe that extracts itself is the pattern antivirus programs suspect most often. DmPOS is built as an ordinary folder without a compressor (UPX) |

### About the Inno Setup licence

Inno Setup can be downloaded and used without paying. However, since version 6.5,
its author **asks** commercial users to buy a licence. According to its official
page:

- A "commercial user" is a company with an annual revenue above
  USD 5,000. **ExampleCompany is one.**
- The request **also** applies to installers that are only used inside
  your own company.
- The licence is **not strictly enforced**, and installers made without
  a licence are not marked in any way.
- The licence is paid once, valid forever, including two years of updates.
- "Using" means running Inno Setup to build installers.
  Running an installer on a cashier PC does not count.

Prices and purchase: **jrsoftware.org → Purchase**. The decision to buy lies with
the business owner.

---

## 2. What you need

| Requirement | Notes |
|---|---|
| Windows 10/11 64-bit PC | The build PC. It does not have to be a cashier PC |
| Internet | To install Python, Inno Setup and the Python libraries (only slow the first time) |
| Python 3.12 | Step 1 |
| Inno Setup 7 (or 6.3 and newer) | Step 2 |
| Source code: this repository | Step 3 |
| About 1 GB of disk space | For `.venv`, the build result and the installer |

**Not needed**: Visual Studio, a C/C++ compiler or Node.js.

---

## 3. Step 1 — Install Python 3.12

Skip this step if `build.bat` has ever run successfully on this PC.

1. Open **python.org → Downloads → Windows** and install the **Python Install Manager**.
2. Open **Command Prompt** (press the Windows key, type `cmd`, Enter), then type:
   ```
   py install 3.12
   ```
   If it asks whether a folder should be added to PATH, any answer is fine.
3. Check:
   ```
   py -3.12 --version
   py -3.12 -c "import tkinter; print('tkinter ok')"
   ```
   It must show `Python 3.12.x` and `tkinter ok`.

**If `tkinter` fails:** on python.org/downloads/windows, download the release
**Python 3.12.x → Windows installer (64-bit)**, tick **Add python.exe to
PATH**, then **Install Now**.

**Why it must be 3.12:** the library versions in `requirements.txt` are locked and tested
with Python 3.12. `build.bat` refuses other versions.

---

## 4. Step 2 — Install Inno Setup

**Method A — through the browser**

1. Open **jrsoftware.org/isdl.php**.
2. In the **Inno Setup 7** section, download **innosetup-7.1.0-x64.exe** (the 64-bit version
   is recommended by its author). If there is a newer version, use the
   newest.
3. Run it, then follow the steps with the default choices.
    - If it asks *for all users* or *only for me*, both work.
      `build-installer.bat` looks in both locations.

**Method B — through Command Prompt (winget)**

```
winget install --id JRSoftware.InnoSetup.7 -e -s winget -i
```

**Check:** the Start Menu must contain **Inno Setup Compiler**.

> An already installed Inno Setup 6 (version 6.3 or newer) can be used too.
> Inno Setup 6 and 7 may be installed side by side; `build-installer.bat`
> prefers version 7.

---

## 5. Step 3 — Prepare the source code

1. Download this repository (on its web page: **Code** → **Download ZIP**, then right-click the
   zip → **Extract All…**) or clone it with git, to a short folder, for example `C:\src\DmPOS`.
    - **Avoid OneDrive folders, or a Desktop or Documents folder** synced by
      OneDrive: syncing can lock files in the middle of a build.
2. Make sure the content looks like this:

```
C:\src\DmPOS\
├── build-installer.bat         ← the one to click
├── build.bat                  ← called automatically by build-installer.bat
├── installer\
│   └── DmPOS.iss            ← the Inno Setup recipe
├── app\                       ← the app code
├── docs\
│   └── DmPOS-USER-GUIDE.html   ← installed on the cashier PC too
└── tests\                     ← automatic tests
```

---

## 6. Step 4 — Double-click build-installer.bat

Double-click **`build-installer.bat`**. A black window opens and
runs everything in order:

| Stage | What happens | Duration |
|---|---|---|
| 1/4 | Creates a separate Python environment `.venv` | Once only |
| 2/4 | Installs the Python libraries from the internet | 2–5 minutes the first time, fast after that |
| 3/4 | Runs the automatic tests (runner, security, text mode, dot matrix, printer list, printer connections, package integrity). **If one fails, the build stops here** | About 30 seconds |
| 4/4 | PyInstaller builds `dist\DmPOS\` | 1–3 minutes |
| Inno Setup | Packs `dist\DmPOS\` into one installer | 1–2 minutes |

Do not close the window until this appears:

```
DONE. The installer is in the folder installer_output:
DmPOS-Setup-1.12.1.0.exe

SHA-256 fingerprint (write it down or send it SEPARATELY from the installer file):
3f1c… (64 letters and digits)
```

Then press any key to close it.

---

## 7. Step 5 — Check the result

```
C:\src\DmPOS\installer_output\DmPOS-Setup-1.12.1.0.exe
```

- **Only this file** goes to the cashier PC (flash drive, Google Drive, etc.).
- The **SHA-256 fingerprint** is saved in `DmPOS-Setup-1.12.1.0.exe.sha256.txt` in the same
  folder. Send that fingerprint **through another channel** (for example a WhatsApp message),
  not together with the installer file. On the cashier PC, the fingerprint is compared before
  installing (User Guide section 1a step 2). If the file was changed on the way,
  its fingerprint is certain to differ.
- Its size is usually tens of MB, because Python and all its libraries are
  inside it.
- The version number in the file name is taken automatically from `DmPOS.exe`, and so is the
  app name shown in the installer, the Start Menu and Settings → Apps
  ([Renaming the app](#renaming-the-app)).

---

## 8. Step 6 — Test the installer before taking it to the shop

Test it first on the build PC (or a spare PC), so problems are not found when
the shop opens.

1. Double-click `DmPOS-Setup-1.12.1.0.exe`.
2. If **Windows protected your PC** appears: click **More info → Run anyway**.
   (Explained in [section 11](#11-windows-smartscreen-warnings-and-code-signing).)
3. Approve the **User Account Control** window (Yes).
4. Follow the wizard: **Next → (tick Create a desktop shortcut if wanted) → Install**.
5. On the last page, leave **Launch …** (the app name) ticked → **Finish**.

Check this list (*app name* = `APP_NAME` in `app\paths.py`, currently
**DmPOS - Odoo Printer Bridge**):

- [ ] DmPOS opens, window title = `APP_TITLE` (currently *denyz427's Odoo Printer Bridge*).
- [ ] There are five tabs: **Status, Odoo & Security, Small Receipts, Large Printer, Laser
  & Inkjet Printer**. The **Receipt Layout** tab is indeed gone since 1.8.0.
- [ ] Tab **Small Receipts → Search printers automatically…** finishes searching within a few
  seconds and shows a list of results.
- [ ] The Start Menu contains *app name* and **User Guide** *app name*;
  the old shortcuts named **DmPOS** (up to 1.9.0), **DmPOS Odoo Printer
  Bridge** (1.9.1) and **Panduan Pemakaian** *app name* (up to 1.11.1) are gone.
- [ ] **Settings → Apps → Installed apps** contains *app name*.
- [ ] `C:\Program Files\DmPOS` contains *app name*`.exe` (not `DmPOS.exe`).
  If installed over an old version with autostart ticked: the tick stays, and
  DmPOS opens by itself after the PC restarts.
- [ ] Close DmPOS (answer **Yes** if asked), then remove it through **Settings →
  Apps →** *app name* **→ Uninstall**. The folder `C:\Program Files\DmPOS` is gone, and
  the data folder `%APPDATA%\DmPOS` **is still there** (on purpose).

Once everything passes, the installer is ready to go to the shop. How to install it on the cashier
PC is in the **DmPOS User Guide**, section 1.

---

## 9. The manual way through the Inno Setup window

Used when you want to see or change the installer recipe.

1. Run **`build.bat`** until
   `DONE: dist\DmPOS\DmPOS.exe` appears.
2. Open **Inno Setup Compiler** from the Start Menu.
3. **File → Open** → choose `installer\DmPOS.iss`.
4. Menu **Build → Compile**.
5. The result is the same: `installer_output\DmPOS-Setup-<version>.exe`.

If the error *"dist\DmPOS\DmPOS.exe does not exist yet"* appears, step 1 has not
been run.

---

## 10. Making a new version

Every time the code changes:

1. Raise the version number in **one place**: `app\paths.py` → `APP_VERSION = "1.12.1"`.
   Since 1.9.1 `DmPOS.spec` fills in the version of `DmPOS.exe` from that number, and
   the installer takes it from `DmPOS.exe`.
2. Double-click `build-installer.bat`.
3. Install the new installer on the cashier PC **over** the old version. There is no need
   to remove the old version; the settings and certificates stay.

### Renaming the app

The name the user sees is set in **one place**: `app\paths.py` →
`APP_NAME` (currently `"DmPOS - Odoo Printer Bridge"`) and `APP_TITLE` (the window
title, currently `"denyz427's Odoo Printer Bridge"`). Change them, save, then double-click
`build-installer.bat`. What changes with it: the window and all app messages, the
log, error messages shown in Odoo, test pages, print job names in the Windows
queue, the `.exe` details (Properties, Task Manager), the name of the installed `.exe`
(since 1.10.0), and the name in the installer, the Start Menu, the Desktop and Settings → Apps.

- `APP_NAME` is used as the shortcut name and the `.exe` name, so it must not contain
  `\ / : * ? " < > |` nor `{ } , %` (they have a special meaning in the installer). The package
  integrity test stops the build if they appear.
- **What deliberately stays** (changing it breaks PCs that are already installed): the name of
  the built `.exe` (`dist\DmPOS\DmPOS.exe`; the installer installs it under the app
  name), the folder `C:\Program Files\DmPOS`, the data folder
  `%APPDATA%\DmPOS` (settings and certificates), `AppId`, the autostart name, and
  the addresses the Odoo modules call (`/dmpos/...`).
- Shortcuts with an old name are not removed automatically, except **DmPOS** (the name up to
  1.9.0), **DmPOS Odoo Printer Bridge** (1.9.1) and the Indonesian guide shortcut (up to 1.11.1);
  see `[InstallDelete]` in `installer\DmPOS.iss`. After renaming again, add
  `[InstallDelete]` lines for the shortcut and the `.exe` with the previous name (or delete them by hand
  on the cashier PC). An autostart pointing to the old `.exe` in the program folder is redirected
  automatically.
- The user guide (`docs\DmPOS-USER-GUIDE.md`) gives the on-screen name in
  the paragraph **App name** at the beginning; other quotes of on-screen text use
  **…** (the note *What is new in 1.9.1* is history). Update that paragraph, then
  rebuild its .html:
  `python build_tools\document_html.py docs\DmPOS-USER-GUIDE.md`.
- The Odoo modules (`dm_receipt`, `dm_invoice_do_format`) have their own texts that
  mention DmPOS; the name there does not change with it.

**Never change `AppId`** in `installer\DmPOS.iss`. Windows uses
that number to recognise that a new installer is a DmPOS update. If it is
changed, Windows treats it as another app and there will be two DmPOS installed.

Since version 1.3.0 this installer only contains the printer bridge. The Odoo modules
(`dm_receipt`, `dm_invoice_do_format`, `dm_sales_report_per_brand`) are kept in their own repositories (*Odoo 19 Free Modules* and *Odoo 19 Paid Modules*)
and imported separately. Since 1.8.0 the app no longer makes `dm_receipt.zip` either (the
Receipt Layout tab was removed): that module is in the repository *Odoo 19 Free Modules*, and the receipt
layout is set in Odoo.

This source folder contains no Odoo module at all: `dm_invoice_do_format` (all
the layouts of invoices, delivery notes and purchase documents) is also made and imported
separately (the `addon_odoo` copy that used to be here was removed in 1.9.0). The data
contract between the module and DmPOS is still tested with sample data made by that module in
`tests\fixtures` (`payload_*.json`). `build.bat` runs
`tests\test_dotmatrix.py` before building the .exe.

---

## 11. Windows SmartScreen warnings and code signing

An installer that is not signed with a **code signing certificate** shows
**"Windows protected your PC"** or *Unknown publisher* when it is
first run. This is normal for a home-made app. Click **More info
→ Run anyway**.

DmPOS works fully without a signature. What has been done so security programs
rarely get suspicious (since 1.9): DmPOS is built as an ordinary folder without
a compressor (no UPX, no one-file mode that extracts itself), with
version information and the author's name in its .exe file. There are no tricks to
"hide" from antivirus: such tricks are exactly what gets a program flagged as
dangerous.

If an antivirus ever gives a false warning, report it as a *false
positive* to the antivirus maker (Microsoft: the page *Submit a file for
malware analysis*), or add an exclusion for the DmPOS folder.

Removing the SmartScreen warning permanently needs a paid code signing
certificate from an official issuer in the company's name.
`build-installer.bat` is ready to use one: if one is ever bought, set
**one of these** in Command Prompt before running `build-installer.bat`:

```
set DMPOS_SIGN_SHA1=<SHA-1 fingerprint of the certificate installed in Windows / USB token>
```

or

```
set DMPOS_SIGN_PFX=D:\secret\certificate.pfx
set DMPOS_SIGN_PASS=<pfx password>
```

`DmPOS.exe` is signed **before** Inno Setup packs it, and the file
`DmPOS-Setup-….exe` afterwards, with `signtool` from the Windows SDK (part
*Signing Tools*) and the timestamp server `http://timestamp.digicert.com`. Without
those variables the installer is built as usual, without a signature.

---

## 12. What the installer does

| Part | Content |
|---|---|
| Program location | `C:\Program Files\DmPOS` (needs Administrator permission once, when installing) |
| Data location | `%APPDATA%\DmPOS`, belonging to the Windows account that uses DmPOS. **Not touched** when reinstalling, updating or removing |
| Shortcuts | Start Menu: *app name* (`APP_NAME`) and **User Guide** *app name*. Desktop: if ticked. Old shortcuts named **DmPOS** (up to 1.9.0), **DmPOS Odoo Printer Bridge** (1.9.1) and **Panduan Pemakaian** *app name* (up to 1.11.1) are removed when updating |
| When finished | DmPOS is opened as the normal user, **not** as Administrator |
| If DmPOS is running | The installer and uninstaller ask for DmPOS to be closed first |
| Updating | The old library version (`_internal`) is removed first, then replaced by the new one |
| Program name | The `.exe` is installed under the app name (since 1.10.0); `DmPOS.exe` from an old version is removed |
| Old autostart | An autostart to the old `.exe` in the program folder is redirected to the new `.exe` (also in silent installs). If it points to another copy (for example `C:\DmPOS`), the installer explains how to update it |
| Removing | The program and shortcuts are removed. An autostart pointing to the program folder is removed too. Data and certificates **stay** |
| System | Windows 10/11 64-bit |

The recipe is in `installer\DmPOS.iss`; every section has comments.

---

## 13. When something goes wrong

| Message / symptom | Cause and solution |
|---|---|
| `Python is not installed` / `Python 3.12 is not installed` | Repeat [Step 1](#3-step-1-install-python-312) |
| `Could not install the libraries` | Check the internet connection. An office proxy or antivirus may block pip. Try another network |
| `... TESTS FAILED - build cancelled` | A code change broke something. Run `run-tests.bat` to see which test fails. The installer is deliberately not built |
| `Inno Setup not found` | Install Inno Setup ([Step 2](#4-step-2-install-inno-setup)). If it is installed elsewhere, open Command Prompt in the source folder and type `set ISCC=D:\location\Inno Setup 7\ISCC.exe` and `build-installer.bat` |
| `dist\DmPOS\DmPOS.exe does not exist yet` | Build stage 4/4 failed, or the file was deleted. Run `build-installer.bat` again and read the stage 4/4 messages |
| Inno Setup: `Unknown identifier` or an error on a certain line of `DmPOS.iss` | The Inno Setup version is too old. Use Inno Setup 7, or 6.3 and newer |
| The build is very slow or fails with "Access is denied" | Antivirus/OneDrive locks files. Move the source to `C:\src\DmPOS`, close Explorer in the folder `dist`, try again |
| The antivirus deletes `DmPOS.exe` or the installer | Exclude the source folder from scanning during the build. Permanent solution: code signing ([section 11](#11-windows-smartscreen-warnings-and-code-signing)) |
| While installing or removing: *"Setup has detected that DmPOS is currently running"* | Close DmPOS on that PC (the × button → **Yes**), then click **OK** |
| Two "DmPOS" in Settings → Apps | `AppId` was changed at some point. Remove both, set `AppId` back to its original value, build the installer again |

---

## 14. Long-term maintenance

| When | What | Why |
|---|---|---|
| Every 6–12 months | Raise the library versions in `requirements.txt` one by one, run `run-tests.bat`, then build a new installer | Security libraries (especially `cryptography`) get regular fixes |
| Every 6–12 months | Update Inno Setup to the latest version | Security fixes in the installers it builds |
| After a major Odoo version upgrade | Print one test receipt in the new Odoo | The POS connection points may change (see User Guide section 9a) |
| Before Python 3.12 reaches the end of its support | Move the build to the next Python version and run all tests | According to the Python release schedule, 3.12 gets security fixes until about October 2028. A `DmPOS.exe` that is already built keeps running after that; only building new versions is affected |

The installed app does **not** depend on Python, Inno Setup
or the internet on the cashier PC, so Windows updates do not break it for that
reason. The full list of what happens when Windows or Odoo changes is in
User Guide section 9.

---

## 15. What has and has not been tested

**Tested automatically (on Linux):** all the app code: the bridge runner,
bridge security, text mode printing (including real receipt data recorded from
the `dm_receipt` module), dot matrix, the Windows printer list, the printer connection routes
(network printers, device files/LPT, CUPS, Windows queues, ESC/POS status,
and the printer search, with fake printers), and package integrity. The app tabs
were run on a virtual screen.

**Not tested yet, because there is no Windows and Inno Setup in the test environment:**

- Compiling `installer\DmPOS.iss` with Inno Setup. The recipe uses documented
  features (`GetVersionNumbersString`, `AppMutex`,
  `x64compatible`), but it has never been run. If Inno Setup reports
  an error, the message gives its line number.
- `build-installer.bat` and the small change in `build.bat` (no-pause mode).
- Installing, updating and removing through the installer on a real Windows.
- Windows-only printer routes with real devices: printers through a driver
  (image), v4/XPS drivers (XPS_PASS), LPT ports, and Bluetooth. In the automatic tests
  these routes use fakes.

That is why **[Step 6](#8-step-6-test-the-installer-before-taking-it-to-the-shop)
is required** before the installer is used in the shop.
