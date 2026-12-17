# DmPOS Desktop App: the Printer Bridge between Odoo and the Shop's Printers (`DmPOS`)

| Item | Value |
|---|---|
| Name | **DmPOS - Odoo Printer Bridge** (window title "denyz427's Odoo Printer Bridge"); called DmPOS in this document |
| What it is | A Windows desktop program, **not an Odoo module**. It is installed on every PC that prints from Odoo |
| Version | 1.12.1 (the engine inside it is the former stand-alone script "Odoo ePOS Bridge v9") |
| Source code | this repository |
| Made with | Python 3.12 and Tkinter (window); PyInstaller 6.22.3 (program folder); Inno Setup 7, or 6.3 and newer (installer) |
| Runs on | Windows 10 / 11, 64-bit. The engine and the tests also run on Linux and macOS, with fewer connection types |
| Used by these Odoo modules | `dm_receipt` (POS receipts as image, text or large receipt; cash drawer), `dm_invoice_do_format` (dot-matrix documents; purchase PDFs to a laser printer), `dm_sales_report_per_brand` (payment slip in text mode) |
| Replaces | An Epson IoT Box or an Epson printer with a network card, and the old stand-alone "Odoo ePOS Bridge" script that ran in a black console window |
| Publisher / Author | denyz427 (written in the program and installer) / denyz427 |
| Guides in this repository | `docs/DmPOS-USER-GUIDE.md` (user guide, also installed as HTML), `BUILDING-THE-INSTALLER.md` (building the installer), `docs/DM-RECEIPT-GUIDE.md` (guide of `dm_receipt`), `docs/BRIDGE-GUIDE.md` (guide of the old stand-alone script v8, history only) |

## Purpose
- Odoo Online runs on Odoo's servers and is used in a web browser. A web page cannot send data to a COM port, a parallel port or a Windows printer by itself, and printing through the browser always shows the print dialog.
- Odoo's own way to print POS receipts directly is an **Epson ePOS printer**: the POS page sends each receipt over HTTPS to the address written in the POS field **ePos Printer** (field `epson_printer_ip` of module `pos_epson_printer`).
- DmPOS **pretends to be such an Epson ePOS printer**, but it runs on the PC itself, at the address `127.0.0.1` ("this computer"). It receives the receipt from the browser and sends it to the real printer over any kind of connection: COM port, USB, network, Windows printer and others.
- On top of that, DmPOS gives the DM modules four more services:
  - **cash drawer**: opens the drawer that is plugged into the receipt printer (or into a large ESC/POS printer);
  - **text-mode receipts** of `dm_receipt`: the receipt is printed with the printer's own font, which is sharper and much faster than an image;
  - **large printer** (dot matrix, continuous form): invoices, delivery notes, quotations / sales orders, purchase documents and large POS receipts, laid out by Odoo as finished text pages;
  - **laser / inkjet printer**: PDF purchase documents are printed directly, without the browser print dialog.
- DmPOS **never decides what a receipt or document looks like**. All layouts are made in Odoo (`dm_receipt`, `dm_invoice_do_format`). DmPOS checks what it receives, turns it into printer commands and sends it to the printer.

Typical use (one PC may do everything):

| PC | What DmPOS prints there | Printer and connection |
|---|---|---|
| Cashier PC | POS receipts ("small receipts") and the cash drawer | Epson TM-U220B (9-pin impact receipt printer with cutter) on `COM3` through Epson's "TM Virtual Port Driver" |
| Admin PC | Invoices, delivery notes, sales orders, large POS receipts ("large receipts") | Epson LX-310 dot matrix, continuous form 9.5 × 5.5 inch, Windows printer queue |
| Admin PC | PDF of purchase orders, RFQs and vendor bills | Any laser / inkjet printer installed in Windows, or a printer reached by IPP |

![Figure: how a print job travels from Odoo through DmPOS to the printers](img/dmpos_flow.png)

## 1. Files of the program

### 1.1 Program files (folder `app`)

| File | Job |
|---|---|
| `main.py` | Start-up: data folder, log capture, "one DmPOS per PC", autostart repair, opens the window, crash message |
| `gui.py` | The window and its 5 tabs (section 4) |
| `bridge_runner.py` | Starts, stops and watches the print server; safe reading and writing of `config.json`; the checks of the "Checks" panel |
| `odoo_epos_bridge.py` | The engine: HTTPS server, security checks, certificates, small receipts (image and text), status questions, test prints, command-line tools |
| `dotmatrix.py` | Large printer: checks the pages from Odoo and turns them into ESC/P, IBM Proprinter, plain text or a Windows-driver drawing |
| `laser.py` | Laser / inkjet: checks the PDF and prints it through Windows (PDFium) or IPP |
| `connection.py` | All printer connection types, the automatic printer search, status questions |
| `winutil.py` | Windows only: autostart, single instance, certificate store, clearing print queues, restarting the Print Spooler, opening folders and Notepad |
| `paths.py` | Names, version, data folder, crash log |
| `assets/dmpos.ico`, `assets/dmpos.png` | Icons (program and installer; window) |

### 1.2 Build and test files (top folder)

| File | Job |
|---|---|
| `requirements.txt` | Libraries packed into the program, with **fixed versions**: `python-escpos==3.1`, `pillow==13.0.0`, `numpy==2.4.4`, `cryptography==50.0.2`, `certifi==2026.10.23`, `pyserial==3.5`, `pypdfium2==5.14.0`, `pywin32>=306` (Windows only) |
| `requirements-build.txt` | `-r requirements.txt` plus `pyinstaller==6.22.3` (only on the PC that builds) |
| `DmPOS.spec` | PyInstaller recipe (section 12.2) |
| `build.bat` | Makes `dist\DmPOS\DmPOS.exe` (section 12.1) |
| `build-installer.bat` | Build, optional code signing, Inno Setup, SHA-256 (section 12.3) |
| `installer\DmPOS.iss` | Inno Setup recipe (section 12.4) |
| `run-tests.bat` | Runs all 9 automatic test files |
| `run-from-source.bat` | Runs the app from the source code without building (`.venv\Scripts\pythonw app\main.py`) |
| `tests\test_*.py`, `tests\fixtures\payload_*.json` | Automatic tests (section 15.1); the fixtures are real data made by the Odoo modules |
| `build_tools\document_html.py` | Turns a guide `.md` into `.html`, e.g. `python build_tools\document_html.py docs\DmPOS-USER-GUIDE.md` |

## 2. Names, data folder and start-up

### 2.1 Names
- `app/paths.py` is the only place for `APP_NAME = "DmPOS - Odoo Printer Bridge"`, `APP_TITLE = "denyz427's Odoo Printer Bridge"` (window title) and `APP_VERSION = "1.12.1"`.
- `APP_NAME` appears in the window and every message, the log, error texts shown in Odoo, test pages, the names of Windows print jobs (e.g. "<APP_NAME> receipt", "<APP_NAME> <document number>"), the `.exe` details, the installed program name (`<APP_NAME>.exe`), the installer, Start Menu, Desktop and Settings → Apps. It must not contain `\ / : * ? " < > |` nor `{ } , %` (the package test stops the build).
- **Names that never change** (changing them breaks PCs that are already installed): data folder name `DmPOS`; program folder `C:\Program Files\DmPOS`; build result `dist\DmPOS\DmPOS.exe`; installer `AppId` `{8F3C2A51-6B7D-4E0A-9C1F-3D5E7A9B2C41}` (written with a double `{{` at the start in the `.iss` file); mutex `DmPOS_Running_Mutex`; autostart value `DmPOS`; addresses `/dmpos/dotmatrix` and `/dmpos/laser`; JSON markers `dmpos_text` and `dmpos_dotmatrix`; user name `DmPOS` in IPP and LPR jobs.

### 2.2 The data folder `%APPDATA%\DmPOS`
- One per Windows user account (on Linux / macOS `~/.dmpos`; the tests use the environment variable `DMPOS_DATA_DIR`). The engine finds it through the environment variable `ODOO_EPOS_BRIDGE_HOME`, which `main.py` sets before the engine is loaded.
- Installing again, updating and uninstalling never touch it (except the `cache` folder, which uninstall removes).

| File | Content |
|---|---|
| `config.json` | All settings (section 3) |
| `config.json.bak` | Last healthy copy: written after every save, and at start when it is missing |
| `config.damaged-<date>-<time>.json` | A damaged `config.json` that was put aside (section 5.1) |
| `aplikasi.json` | Window preference `{"auto_start_bridge": true}` |
| `state.json` | `last_ip` (last detected network address) and `ca_installed` (CA installed in Windows) |
| `ca.pem`, `ca-key.pem` | The local certificate authority (CA) and its private key |
| `cert.pem`, `key.pem` | The HTTPS server certificate and its key |
| `bridge.log` (+ `.1` to `.3`) | Log; a new file after 2,000,000 bytes, 3 old files kept |
| `crash.log` (+ `crash.old.log`) | Details of unexpected errors; above 512 KB the file is renamed `crash.old.log` |
| `last_request.xml` | The last request received, only when `log_raw_requests` is true |
| `cache\` | Copy of the printer profiles of python-escpos |

### 2.3 What happens at start-up (`main.py`)
1. The environment variable `ODOO_EPOS_BRIDGE_HOME` is set to the data folder. Everything the program prints goes into a queue that is shown in the log box of tab Status; the first line is "<APP_TITLE> <version> — data: <folder>".
2. **One DmPOS per PC** (`winutil.claim_instance`):
   - a Windows mutex `DmPOS_Running_Mutex` (one per Windows session; the installer uses the same name to see that the app is open), and
   - a marker socket on `127.0.0.1:47291` (exclusive use), shared by all sessions of the PC, because only one program can serve `127.0.0.1:443`.
   - Opened twice by the same user: message "<APP_NAME> is already running. Look for its icon in the taskbar." and the second copy stops.
   - Already running in **another Windows user's** session (fast user switching or Remote Desktop; since 1.11.0): a small waiting window "<APP_NAME> is being run by another Windows user on this computer." It explains that printing is still served by that other DmPOS, that the other user must install the certificate for all Windows users if this user's browser refuses the connection, and that this DmPOS takes over by itself when the other one is closed. It tries to take over every 3 seconds; the button **Close** stops waiting. When started by autostart, the waiting window is minimised.
   - Outside Windows: a marker socket in use means "already running".
3. Autostart repair: if the autostart entry points to an `.exe` that no longer exists in the same folder (an old name), it is pointed to the current `.exe`.
4. High-DPI awareness (`SetProcessDpiAwareness(1)`), then the window opens. With `--autostart` (used by the autostart entry) the bridge is started and the window is minimised 0.7 s later.
5. Unexpected error at start: the details are written to `crash.log` and the message "<APP_NAME> stopped because of an error. Details saved in: <file>" is shown.

## 3. Settings (`config.json`)
- A plain JSON file in the data folder. Keys that start with `_` are comments (explanations) and are ignored.
- Reading: the built-in defaults first, then the file on top, so **a missing key takes its default**. A damaged file gives "config.json is damaged at line N: …"; the app repairs this by itself (section 5.1).
- A brand-new file (first start) holds the defaults plus three values for the company's cashier PC: `backend` = `serial`, `serial_device` = `COM3`, `profile` = `TM-U220B`.
- A file from an older build is converted when it is read: old key names (`LEGACY_CONFIG_KEYS`, e.g. `teks_font` → `text_font`) and old values (`LEGACY_CONFIG_VALUES`: font `bawaan` → `built-in`, emulation `teks` → `text`) get their current spelling; a key already set under its current name wins.
- The default of `allowed_origins` is used only when the key is missing (a new file). An existing empty list stays empty, which means every request is refused.
- Saving from a tab writes **only that tab's keys**, keeps every other key, writes safely (a temporary `.tmp` file, then a rename) and refreshes `config.json.bak`.
- Column "Tab" says where a value is edited; "file" means only in `config.json` (tab Odoo & Security → **Open config.json**, then **Reload**).

### 3.1 Small receipt printer: connection

| Key | Default | Tab | Meaning |
|---|---|---|---|
| `receipt_active` | `true` | Small Receipts | This PC prints small receipts. Off: small-receipt requests are refused and their checks are hidden |
| `receipt_drawer` | `true` | Small Receipts | Open the cash drawer through the small printer (needs `receipt_active`) |
| `backend` | `win32raw` (new file: `serial`) | Small Receipts | Connection type (section 9) |
| `printer_name` | empty | Small Receipts | Windows printer name (also `\\SERVER\Printer`) or CUPS queue |
| `serial_device` | `COM3` | Small Receipts | COM port (also Bluetooth and Epson's virtual port) |
| `serial_baudrate`, `serial_bytesize`, `serial_parity`, `serial_stopbits` | `9600`, `8`, `N`, `1` | Small Receipts | COM port settings |
| `serial_flow` | `dsrdtr` | Small Receipts | Flow control: `dsrdtr`, `rtscts`, `xonxoff` or `none` |
| `serial_write_timeout` | `30` | file | Seconds a COM write may take (0 = no limit) |
| `printer_host`, `printer_port`, `printer_timeout` | `192.168.1.100`, `9100`, `10` | Small Receipts | Network printer (IPv4, IPv6 or host name), port, connect time limit in seconds; the host is also used by LPR |
| `gdi_width_mm` | `0` | Small Receipts | Receipt width for "through the Windows driver"; 0 = calibrated width, otherwise 72 mm |
| `usb_vendor_id`, `usb_product_id` | `0x04b8`, `0x0202` | file | USB ids for the libusb connection |
| `file_device` | `/dev/usb/lp0` | Small Receipts | Parallel port (`LPT1`) or device file |
| `ipp_url` | empty | Small Receipts | IPP address, e.g. `ipp://192.168.1.50/ipp/print` |
| `lpr_queue`, `lpr_port` | `lp`, `515` | Small Receipts | LPR queue name and port |
| `usbprint` | empty | Small Receipts | Device path of a USB printer (Windows USB printer driver) |

### 3.2 Small receipt printer: paper and printing

| Key | Default | Tab | Meaning |
|---|---|---|---|
| `profile` | `TM-U220B` | Small Receipts | Printer model profile of python-escpos (dot width, known commands) |
| `image_impl` | `bitImageColumn` | file | ESC/POS command family used for images |
| `high_density_horizontal`, `high_density_vertical` | `true`, `false` | file | Image density switches |
| `print_width_dots` | `0` | file | Print width in dots; 0 = from the profile (TM-U220B: 400) |
| `scale_percent` | `100` | file | Extra scaling of image receipts |
| `calibration_width_mm`, `calibration_height_mm` | `0`, `0` | Small Receipts | Measured size of the calibration box; 0 = not calibrated |
| `content_full_width` | `true` | file | Stretch image receipts to the full print width (only after calibration) |
| `threshold_black` | `160` | Small Receipts | Black threshold 1–240 (higher values are lowered to 240; the comment inside `config.json` still says 1–254). Raise it when letters are thin or broken, lower it when letters smudge |
| `dither` | `false` | file | Floyd–Steinberg dithering instead of the threshold (old method) |
| `trim_white` | `true` | Small Receipts | Remove white rows at the top and bottom of image receipts (needs calibration) |
| `room_upper_mm`, `room_lower_mm` | `1`, `1` | Small Receipts | White space added at the top / bottom of image receipts |
| `cut_enabled` | `true` | Small Receipts | Cut the paper (off: 3 empty lines instead, e.g. TM-U220D without cutter) |
| `cut_snug` | `false` | Small Receipts | Cut exactly at the end of the receipt (`GS V 66 0`), without a blank tail; `false` = the paper is first fed 6 lines, then cut |
| `printout_one_direction` | `true` | Small Receipts | Print images in one direction (`ESC U 1`): sharper, slower; also used for the receipt logo |
| `text_one_direction` | `false` | Small Receipts | Print text receipts in one direction |
| `column_text` | `40` | Small Receipts | Characters per line in text mode, 20–80 (TM-U220: 40; 42 when set by DIP switch) |
| `column_text_big` | `33` | Small Receipts | Characters per line for lines in a larger size, 10–80 |
| `text_font` | `built-in` | Small Receipts | `built-in` (the printer's own font, recommended), `A` or `B` |
| `cashdraw_pin` | `2` | file | Drawer pin: 2 or 5 |
| `duplicate_window_seconds` | `60` | file | The same small receipt within this time is not printed again (0 = off) |
| `purge_stale_buffer` | `true` | file | Clear leftover data in the COM port before each job |
| `height_slice_line` | not in the file (48) | file | Hidden: height of an image band in dot rows, rounded down to a multiple of 24, at least 24 |

### 3.3 Server, certificates and security

| Key | Default | Tab | Meaning |
|---|---|---|---|
| `listen_host` | `127.0.0.1` | Odoo & Security | `127.0.0.1` = local mode (only this PC); `0.0.0.0` = LAN mode |
| `listen_port` | `443` | Odoo & Security | Port |
| `use_tls` | `true` | Odoo & Security | HTTPS (required for Odoo Online) |
| `certfile`, `keyfile` | `cert.pem`, `key.pem` | file | Certificate files in the data folder |
| `auto_cert` | `true` | file | Make and renew the certificate automatically |
| `cert_renew_days_before` | `30` | file | Renew when this many days or fewer are left |
| `cert_check_interval_hours` | `12` | file | How often the certificate is checked while running |
| `allowed_origins` | `["https://ExampleCompany-testing.odoo.com", "https://ExampleCompany.odoo.com"]` | Odoo & Security | Odoo addresses allowed to print; empty = everything refused |
| `allowed_clients` | `[]` | file | LAN mode only: IP addresses or networks allowed, e.g. `"192.168.1.20"`, `"192.168.1.0/24"`; empty = all PCs |
| `require_origin` | `true` | file | Refuse requests that carry no `Origin` header |
| `max_drawer_pulses_per_minute` | `6` | file | Limit of drawer openings per minute |
| `delete_ca_key_after_cert` | `false` | file | Destroy `ca-key.pem` after a certificate is made (no automatic renewal afterwards) |
| `odoo_autoupdate` | `false` | file | LAN mode: write a changed IP address into Odoo (section 5.2) |
| `odoo_url`, `odoo_db`, `odoo_username`, `odoo_apikey`, `odoo_pos_config_ids` | `https://ExampleCompany.odoo.com`, empty, empty, empty, `[]` | file | Connection used by the IP update |
| `printer_open_retries`, `printer_open_retry_delay` | `3`, `1.5` | file | Tries to open the printer, seconds between tries |
| `resume_check_interval_seconds` | `20` | file | Interval of the sleep / resume watchdog |
| `server_restart_attempts` | `30` | file | How many times the server is rebuilt after an error |
| `log_file`, `log_raw_requests` | `bridge.log`, `false` | file | Log file name; keep the last request in `last_request.xml` |

### 3.4 Large printer (dot matrix)

| Key | Default | Tab | Meaning |
|---|---|---|---|
| `dotmatrix_active` | `true` | Large Printer | This PC prints large documents (nothing is used until a printer is chosen) |
| `dotmatrix_drawer` | `false` | Large Printer | Open the cash drawer through the large printer (only ESC/POS printers with a drawer socket) |
| `dotmatrix_backend` | `win32raw` | Large Printer | `win32raw`, `win32gdi`, `serial`, `network`, `ipp`, `lpr`, `usbprint`, `file` or `cups` |
| `dotmatrix_printer` | empty | Large Printer | Windows printer name or CUPS queue |
| `dotmatrix_serial_device`, `dotmatrix_serial_baudrate` | `COM1`, `9600` | Large Printer | COM port and speed |
| `dotmatrix_serial_bytesize`, `dotmatrix_serial_parity`, `dotmatrix_serial_stopbits` | `8`, `N`, `1` | file | Other COM settings |
| `dotmatrix_serial_flow` | `dsrdtr` | Large Printer | Flow control |
| `dotmatrix_host`, `dotmatrix_port` | empty, `9100` | Large Printer | Network printer or print server (the host is also used by LPR) |
| `dotmatrix_file` | `LPT1` | Large Printer | Parallel port or device file |
| `dotmatrix_ipp_url` | empty | Large Printer | IPP address |
| `dotmatrix_lpr_queue`, `dotmatrix_lpr_port` | `lp`, `515` | Large Printer | LPR queue and port |
| `dotmatrix_usbprint` | empty | Large Printer | USB printer device path |
| `dotmatrix_emulation` | `escp` | Large Printer | Printer language: `escp` (Epson ESC/P), `ibm` (IBM Proprinter), `text` (plain text) |
| `dotmatrix_needle` | `9` | Large Printer | Print head with 9 or 24 pins (for the logo) |
| `dotmatrix_one_direction` | `false` | Large Printer | Print text in one direction |
| `dotmatrix_image_one_direction` | `true` | Large Printer | Print the logo in one direction |
| `dotmatrix_anti_double_seconds` | `5` | file | The same document within this many seconds is a double click and is not printed again |

### 3.5 Laser / inkjet printer

| Key | Default | Tab | Meaning |
|---|---|---|---|
| `laser_active` | `true` | Laser & Inkjet Printer | This PC prints PDFs directly (nothing is used until a printer is chosen) |
| `laser_backend` | `windows` | Laser & Inkjet Printer | `windows` (any Windows printer) or `ipp` |
| `laser_printer` | empty | Laser & Inkjet Printer | Windows printer name |
| `laser_ipp_url` | empty | Laser & Inkjet Printer | IPP address of a printer that accepts PDF |
| `laser_anti_double_seconds` | `5` | Laser & Inkjet Printer | The same PDF within this many seconds is printed once (0–600; 0 = off) |

## 4. The window

### 4.1 General behaviour
- Window 1000 × 720 (minimum 860 × 600), Windows theme "vista" (otherwise "clam"), icon `dmpos.png`. Tabs in this order: **Status**, **Odoo & Security**, **Small Receipts**, **Large Printer**, **Laser & Inkjet Printer**. Long tabs scroll.
- The mouse wheel over a drop-down list or a number box scrolls the tab and **never changes the value** (since 1.10). Values change only by clicking, arrow keys or typing.
- Every 150 ms new log text is added to the log box (only the last 3000 lines are kept) and the status line is refreshed; every 5 s the bridge watchdog runs (section 5.1); every 3 s the "Checks" panel is recalculated in a background thread and redrawn only when something changed.
- An unexpected error in any button is written to the log and `crash.log`; the message "Terjadi kesalahan: … Pencetakan tetap berjalan. Rincian: <file>" appears at most once per 60 s. Printing goes on.
- Every settings tab has the button **Save**. It checks the inputs (on an error: a message and nothing is saved), writes that tab's keys and, if the bridge is running, restarts it: "Saved. The bridge was restarted with the new settings." Otherwise: "Saved."
- **Unsaved changes** (since 1.10). When the window is closed or **Reload** is pressed while a tab differs from what was last loaded or saved, a dialog asks "Save settings changes before closing?" (or "… before reloading?") with "Not saved yet: tab …" and the buttons **Save**, **Don't Save** and **Cancel** (Esc or × = Cancel; Enter presses the focused button, first Save).
  - The comparison uses the values that Save would write, so `9600 ` and `9600` are equal; a tab with invalid input counts as changed.
  - Save first checks every changed tab. If one is invalid, that tab is shown with "Tab <name>: <error> Nothing has been saved yet. Fix the input and try again, or choose Don't Save." and nothing is saved; otherwise all of them are written at once.
- **Closing (×)** while the bridge runs asks "Closing <APP_NAME> will STOP receipt printing. Yes = close and stop, No = just minimise (keeps printing)". No = the window is minimised (unsaved inputs stay); Yes = the unsaved-changes question, then the bridge stops and the window closes.

### 4.2 Tab Status
- Top: "●  Bridge running" (green) or "●  Bridge stopped" (red); buttons **Start** and **Stop**, only one of them active; red button **■  Stop Printing** (emergency stop, section 6.7).
- "Enter in the ePos Printer field in Odoo:" followed by the address (read only: `127.0.0.1` in local mode, the PC's LAN address in LAN mode) and the button **Copy**.
- Check boxes:
  - "Run <APP_NAME> automatically when Windows starts": Windows registry `HKCU\Software\Microsoft\Windows\CurrentVersion\Run`, value `DmPOS` = `"<path of the .exe>" --autostart`;
  - "Start the bridge automatically when the app opens" (default on, stored in `aplikasi.json`).
- The panel **Checks**, see the table below. Signs: ✔ green = fine; **!** red = problem; **–** grey = neutral (a printer that is switched on but not chosen yet). A problem row may have a button: **Install now** (install the CA for this user), **Replace CA**, **Open folder**, **Open log**, or **Open** (opens the right tab).
- If the startup shortcut of the old stand-alone bridge exists (`…\Start Menu\Programs\Startup\Odoo ePOS Bridge.lnk`): the warning "The OLD bridge autostart (Python) is still installed. If left, the two bridges will fight over the port and one of them fails to run." with the button **Remove old autostart**.
- Buttons **Open data folder** and **Open log file** (Notepad), the text "Data stored in <folder>", and the **Log** box.

Rows of the Checks panel, in this order:

| Shown when | Sign and text (shortened) | Button |
|---|---|---|
| `config.json` was repaired | ! "config.json was damaged and has been restored from the last backup …" or "… there is no backup: the printer settings are back to the defaults …" | Open folder |
| 3 or more automatic restarts | ! "The bridge has been restarted automatically N times since the app was opened …" | Open log |
| HTTPS on, no certificate | ! "No HTTPS certificate yet (created automatically when the bridge starts)." | Open |
| Windows, CA not installed | ! "The HTTPS certificate is not trusted by Windows yet — browsers will refuse it." | Install now |
| Fewer than 30 days left, CA key deleted | ! "The HTTPS certificate expires in N days and CANNOT be renewed automatically …" | Replace CA |
| Fewer than 30 days left | ✔ "HTTPS certificate: N days left — renewed automatically." | |
| Otherwise | ✔ "HTTPS certificate ready (N days left)." | |
| CA without name limits (old bridge) | ! "Old CA without constraints: if its key is stolen, it could be used to fake any site …" | Replace CA |
| Always | ✔ "Odoo address filled in." or ! "Odoo address not filled in — EVERY print request is refused." | Open |
| Each refused address | ! "Refused: print request from <address>. If this is your shop's Odoo, type or paste its address in tab Odoo & Security, then Save." | Open |
| Small receipts on | ✔ "Size calibration filled in." or ! "Size calibration not filled in — receipts print narrow and too long." | Open |
| Nothing would be printed | ! "Small receipts are not enabled, and neither the large printer nor the laser printer is enabled or chosen: this PC prints nothing." | Open |
| Large printer on | – "Large printer not chosen yet …"; ! an error, a printer missing in Windows, a missing COM port or file; ✔ "Large printer: <name> (<connection>)." | Open |
| Laser printer on | – "Laser printer not chosen yet: PDFs from Odoo are printed through the browser as usual."; ! an error or a printer not found; ✔ "Laser printer: <name>." | Open |
| Small receipts on | COM: ✔ "Printer on COM3." or ! "COM3 not found. Available ports: …"; Windows: ✔ "Receipt printer: <name>." or ! not chosen / not found; through the driver also ✔ "Printer through driver: choose Image mode in Odoo; the cash drawer cannot be opened through this route."; file: ✔ or ! "<path> does not exist." | Open |

- There is on purpose **no "Allow" button** for refused addresses (removed in 1.10): one click could let a foreign website print and open the cash drawer. The Odoo address must be typed or pasted in tab Odoo & Security.
- If no list of COM ports can be read, the COM check does not guess and shows ✔. The Windows printer list used by this panel is kept for 60 s.

### 4.3 Tab Odoo & Security
- **Odoo addresses allowed to print**: a text box. Several addresses are separated by commas or semicolons (spaces and new lines also work). Hints: the example `https://ExampleCompany-testing.odoo.com, https://ExampleCompany.odoo.com`, "Copy it from the browser's address bar while the POS is open." and "EMPTY = every print request is refused."
  - Every address is reduced to `scheme://host[:port]` in lower case: a path such as `/odoo/pos` is dropped and `ExampleCompany.odoo.com` becomes `https://examplecompany.odoo.com`. Entries that are not web addresses are dropped with the warning "Ignored because they are not web addresses: …". After saving, the box shows the cleaned list.
- **Server bridge**:
  - **Mode**: `127.0.0.1` ("this cashier PC only (recommended)") or `0.0.0.0` ("also from other PCs on the LAN");
  - **Port**: 1–65535, default 443. If it is changed, `:port` must be added in the POS field ePos Printer and in Odoo Settings → Sales → Document Letterhead → "DmPOS Address", e.g. `https://127.0.0.1:8443`;
  - **HTTPS (required for Odoo Online)**.
- **Sertifikat HTTPS**:
  - status line: "No certificate yet." or "Certificate present, valid for N more days." followed by "CA installed in Windows." or "CA NOT installed in Windows yet.", and by "CA limited to local addresses (safe)." or "OLD CA without constraints — press Replace CA.";
  - check box **Install for all Windows users (shows the Administrator/UAC window)**;
  - buttons **Create & install certificate** and **Replace CA…** (section 5.3).
- **Moving from the old bridge (Python)**: **Import from the old bridge folder…** — choose the old folder (it must contain `config.json`). The bridge stops, `config.json`, `cert.pem`, `key.pem`, `ca.pem`, `ca-key.pem` and `state.json` are copied, all settings tabs are rebuilt, the bridge starts again (if it was running) and "Copied: …" lists the copied files.
- **Advanced**: **Open config.json** (Notepad) and **Reload**. Reload asks about unsaved changes, restarts the running bridge only if `config.json` differs from what the bridge started with (e.g. edited in Notepad) and rebuilds all settings tabs.
- **Save** saves the addresses, mode, port and HTTPS (port must be 1–65535).

### 4.4 Tab Small Receipts (small receipts, roll paper)
- Title "Small POS receipts, roll paper (e.g. Epson TM-U220)." and the check boxes **Enable small receipt printing on this PC** (`receipt_active`) and **Open the cash drawer through this printer** (`receipt_drawer`), each with an explanation.

Box **Receipt printer connection**:

| Field | Key | Note |
|---|---|---|
| Buttons **Search printers automatically…** and **Check printer status** | – | Sections 4.7 and 9.4 |
| Connection type | `backend` | The 11 connection types by their screen names (section 9.1) |
| COM port (+ **Refresh**) | `serial_device` | Epson virtual port: usually COM3; Bluetooth: the outgoing "Standard Serial over Bluetooth link" port |
| COM port settings | `serial_baudrate` (9600, 19200, 38400, 57600, 115200, 4800), `serial_bytesize` (8, 7), `serial_parity` (N, E, O, M, S), `serial_stopbits` (1, 2) | Other values may be typed |
| Flow control | `serial_flow` | "DSR/DTR (default)", "RTS/CTS", "XON/XOFF", "no flow control" |
| Windows / CUPS printer | `printer_name` | The exact name as in Printers & scanners, also `\\SERVER\Printer` |
| Network printer | `printer_host`, `printer_port`, `printer_timeout` | IP (IPv4 / IPv6) or host name, usually port 9100 |
| Parallel port / file | `file_device` | List LPT1–LPT3 (Windows) or `/dev/usb/lp0` |
| Receipt width (through driver, mm) | `gdi_width_mm` | Only for "through the driver" |
| IPP address | `ipp_url` | Also `ipps://`, `http://`, `https://` |
| LPR queue | `lpr_queue`, `lpr_port` | The printer address is taken from "Network printer" |
| Direct USB (+ **Refresh**) | `usbprint` | Shown as "<description>  \|  <device path>"; only the path is saved |

- Box **Paper and print result**:
  - **Printer model / profile** (`profile`): list of all python-escpos profiles (if the library is missing: `TM-U220B` and `default`);
  - check boxes `cut_enabled`, `printout_one_direction`, `text_one_direction`, `cut_snug` (the label says "test it first, support is not certain") and `trim_white`;
  - **Black threshold** (1–240), **Top space (mm)**, **Bottom space (mm)**;
  - every label says what it applies to: "applies to: text / image / both".
- Box **Text mode**: **Characters per line** (20–80), **Characters per line (large size)**, **Font** (built-in / A / B; `built-in` = the printer's own font); buttons **Test text mode** and **Reset printer** (section 6.6).
- Box **Size calibration** (once per printer):
  - instructions: 1. press "Print calibration box"; 2. measure the box from outer edge to outer edge; 3. fill in width and height and press Save; 4. press "Copy width for Odoo" and paste it in Odoo;
  - **Box width (mm)** (0 = not calibrated) and **Box height (mm)**;
  - buttons **Print calibration box** and **Copy width for Odoo**: copies e.g. `63.4mm` and says to paste it in Odoo Settings → Point of Sale → Bills & Receipts → Small receipt layout → Print area width, then Apply (no module re-import needed).
- Bottom: **Save**, **Test print**, **Test settings** (saves first), **System check** (result in the log).
- Checks when saving:
  - LPR port and network port 1–65535; baud rate 300–4,000,000; data bits 5–8; parity N, E, O, M or S; stop bits 1, 1.5 or 2; characters per line 20–80; network time limit 1–120 s;
  - black threshold 1–240, otherwise "Black threshold: enter 1 to 240. A higher value turns almost the whole paper black, prints very slowly, and clumps the characters.";
  - millimetre values not negative; a comma may be used as decimal sign;
  - with `receipt_active` on, the field the chosen connection needs must be filled, otherwise "<field> is still empty for this connection type": COM → COM port; Windows (RAW or driver) → Windows printer; CUPS → CUPS queue; network → Network printer IP; file → Parallel port / file; IPP → IPP address; LPR → printer address; USB → Direct USB printer.

### 4.5 Tab Large Printer (large printer)
- Title "Invoices, delivery notes and large POS receipts, continuous-form paper (e.g. Epson LX-310)." with two hints: where these are printed from in Odoo, and that layout, font size, paper height, margins and letterhead logo are set in Odoo (`dm_invoice_do_format` and Settings → Point of Sale → Large receipt layout) — DmPOS only forwards finished pages.
- Box **Printer**:
  - **Enable large receipt printing on this PC** and the button **Search printers automatically…**;
  - **Open the cash drawer through this printer** (default off). The hint says it is only for large printers that have a drawer socket (DK) and understand the ESC/POS drawer command; continuous-form printers such as LX-310 / LQ-310 have no socket and may print the command as strange characters; it does not work through a driver;
  - **Connection type** (9 types; "through the driver" is named "Windows printer through driver (text drawn by driver)");
  - **Windows / CUPS printer** (+ Refresh); **COM port** with Baud (9600, 19200, 4800, 2400, 38400) and Flow control; **Network** (host and port, also used by LPR); **Parallel port / file** (LX-310 on a parallel cable: LPT1); **IPP address** (e.g. `ipp://server:631/printers/LX310`); **LPR queue**; **Direct USB**.
- Box **Printer language and print direction**:
  - **Printer language**: "Epson ESC/P (default)", "IBM Proprinter" or "Plain text (any printer, no bold and no logo)";
  - **Print head**: "9 pins (LX, FX, DFX)" or "24 pins (LQ, DLQ)";
  - check boxes "Print text one-way …" and "Print images (letterhead logo) one-way …".
- Buttons **Save** and **Print test page** (needs "Enable" ticked; saves first). Hint: load the paper with the perforation exactly under the print head (top of form) before printing.
- Checks when saving: ports 1–65535; drawer together with "through the driver" gives "The cash drawer cannot be opened through the Windows driver. Choose another connection type, or untick Open the cash drawer through this printer."; when active, the fields of the chosen connection must make sense ("… Fill in the field for the chosen connection type, or untick Enable."), but a printer that is not chosen yet may be saved.

### 4.6 Tab Laser & Inkjet Printer
- Title "Purchase document PDFs to a laser / inkjet printer, without a print dialog." and a hint that, when the laser printer is off or fails, Odoo opens the browser print dialog with the same PDF, so nothing is lost.
- **Enable the laser printer on this PC**; **Connection type**: "Windows printer (USB, network, WSD, shared printer on a server, IPP/LPR in Windows)" or "IPP directly to a network printer / print server (PDF)"; **Windows printer** (+ Refresh); **IPP address**; **Double click (seconds)** (0–600, 0 = off).
- Buttons **Save** and **Print test page** (needs "Enable"; saves first).
- Checks when saving: double-click seconds 0–600; when active and an address is filled, an IPP address must be valid.

### 4.7 Automatic printer search (Search printers automatically)
- A window "Search printers automatically" (900 × 460) with the options **Ask COM ports for their status (prints nothing)** and **Scan the local network (ports 9100-9102)** (both on), the button **Search again**, a list with the columns **Connection type**, **Address / name** and **Description**, and the buttons **Use for small receipts**, **Use for large printer** and **Close**.
- The search starts at once in the background, all paths in parallel (about 6–8 s): "Searching... (at most about 8 seconds)", then "N possible printers found in X seconds. Top = most likely. Choose one, then press Use." The first row is selected.
- What is searched and how the list is ordered: section 9.3.
- **Use** fills the fields of the tab (not saved yet), ticks its "Enable" box, opens the tab and says "<printer> filled into tab Small Receipts / Large Printer. Press Save, then Test print / Print test page." A connection type the large printer cannot use is refused with "This connection type cannot be used by a dot matrix printer."

## 5. The print server

### 5.1 Starting, stopping and the watchdog
- One server per program, in its own thread, so the window never freezes.
- **Start** (button Start, autostart, or "Start the bridge automatically when the app opens"):
  1. read `config.json`: create it if missing; if it is damaged, rename it `config.damaged-<date>-<time>.json` and restore `config.json.bak` (or the defaults when no healthy backup exists); the notice appears in Checks;
  2. start the log;
  3. make the HTTPS certificate if it is missing, **without** installing the CA into Windows (the app does that with a button, for the current user, without Administrator rights);
  4. work out the address (section 5.2);
  5. open the server port;
  6. write a banner to the log: "Bridge ready: https://127.0.0.1:443 (backend serial)", the calibration (or the warning "Calibration NOT filled in yet. The receipt size is not exact yet (tab Small Receipts)."), "Enter in the ePos Printer field in Odoo: <address>" and the dot-matrix state ("Dot matrix: ON, printer "<name>", address https://127.0.0.1:443/dmpos/dotmatrix" or "Dot matrix: on, not in use yet: …");
  7. start the certificate watchdog and the sleep / resume watchdog (once per program run).
- **Watchdog** (every 5 s, only while the user wants the bridge to run):
  - Server thread dead (crash, port taken by another program …): start again after 5 s, then 10, 20 … at most 300 s between tries; back to 5 s after 120 s of stable running. Log: "Bridge not running (<reason>). Restarting automatically...".
  - Server alive: every 30 s (the first time 15 s after the start) the app sends `GET /` to itself over HTTPS, trusting its own `ca.pem`, with a 5 s limit. Any HTTP answer (also 403) and even a certificate error count as alive. Two failures in a row → restart ("Bridge did not answer two checks in a row. Restarting...").
  - Automatic restarts are counted; from 3 on they appear in Checks.
- **Stop**: the server is shut down normally (not taken for a restart after sleep) and the app waits up to 8 s.
- The running bridge keeps the settings it started with. **Save** restarts it; **Reload** restarts it only if `config.json` changed in the meantime.
- Inside the engine (`serve_resilient`): when the server stops with an error it is rebuilt up to `server_restart_attempts` (30) times, 2 s apart. A busy port gives a clear message (Windows error 10048 = port already in use, 10013 = access refused or reserved port range).

### 5.2 Address: local mode and LAN mode
- **Local mode** (`listen_host` = `127.0.0.1`; default and recommended): only programs on this PC can connect. Every cashier PC writes the same value `127.0.0.1` in its POS field ePos Printer. `127.0.0.1` always means "this PC", so each PC prints on its own printer and a changing network address never matters. The printer is decided by the PC, not by the POS: opening POS 1 on PC 2 prints on PC 2's printer.
- **LAN mode** (`0.0.0.0`): other PCs may print through this PC; the address shown is this PC's LAN address.
  - If `allowed_clients` is filled, only those addresses / networks are served (IPv4 addresses written in IPv6 form are compared as IPv4).
  - When the LAN address changes, the log shows "IP ADDRESS CHANGED: <old> -> <new>" and "Update the ePos Printer field in Odoo to <new>", and the certificate is made again if it no longer covers the address.
  - Only if `odoo_autoupdate` is true, the new address is written into Odoo over XML-RPC: log in with `odoo_db`, `odoo_username` and `odoo_apikey` (the API key of a dedicated user with minimal rights, never a database password); find the `pos.config` records whose `epson_printer_ip` is filled (or the ids in `odoo_pos_config_ids`); write `epson_printer_ip`. Open POS sessions keep the old address until they are closed and opened again. The API key is stored as plain text.
- `state.json` keeps the last detected address (`last_ip`); in local mode a change is only logged.

### 5.3 HTTPS certificates
Odoo Online pages use HTTPS, and a browser lets such a page call another address only over HTTPS with a certificate it trusts. DmPOS therefore makes its own small certificate authority (CA), which is installed once into Windows' "Trusted Root Certification Authorities", and a server certificate signed by that CA.

| | CA (`ca.pem`, `ca-key.pem`) | Server certificate (`cert.pem`, `key.pem`) |
|---|---|---|
| Key | RSA 2048 | RSA 2048 |
| Name | CN "Odoo ePOS Bridge Local CA", O "Odoo ePOS Bridge" | CN = the address (e.g. `127.0.0.1`) |
| Valid | 3650 days, starting one day before it is made | 825 days, never later than one day before the CA ends |
| Contents | CA = yes with path length 0; **name constraints** that allow only local addresses: 127.0.0.0/8, 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, 100.64.0.0/10, ::1, fc00::/7, fe80::/10 and the names `localhost` and `.local`; key usage; subject key identifier | Names: `localhost`, the PC name, `<PC name>.local`, IP `127.0.0.1` and the LAN address (only names the CA allows); extended key usage "server authentication"; subject and authority key identifiers (accepted by the strict checks of Python 3.13 and newer) |

- An existing CA is reused when it has more than 90 days left.
- **Automatic renewal**: checked at every start and every `cert_check_interval_hours` (12 h). With 30 days or fewer left, a new server certificate is made silently (no Administrator rights, no reinstall) as long as `ca-key.pem` exists and the CA has more than 90 days left; the new certificate is loaded into the running server without a restart.
- **Installing the CA** (tab Odoo & Security → **Create & install certificate**, or **Install now** in Checks):
  - for the current user: `certutil -user -addstore -f Root ca.pem`; Windows shows a "Security Warning" → **Yes** (the app waits up to 600 s);
  - for all Windows users (check box ticked): `certutil -addstore -f Root ca.pem` with Administrator rights (UAC prompt);
  - success: `ca_installed` = true in `state.json`, the running bridge restarts, and the message "Certificate created and installed. Close ALL Chrome/Edge windows, then open them again." (browsers read the certificate store only when they start).
- **Replace CA…**: a confirmation with 3 steps; the bridge stops; a new limited CA is made and installed; the old CA is removed by its thumbprint (40 hexadecimal characters) from the user store and, with UAC, from the machine store; the bridge restarts; the message lists the removal notes and ends with "Close ALL Chrome/Edge windows, then open them again." Needed once for a CA made by the old stand-alone bridge (no name constraints), and whenever the CA key may have leaked.
- **Destroying the CA key**: with `delete_ca_key_after_cert` = true (or the command `--delete-ca-key`), `ca-key.pem` is overwritten with zeros and deleted. After that no automatic renewal is possible: Checks warns from 30 days before the end, and the fix is **Replace CA**.

### 5.4 Who may print: checks on every request

| Check | Rule | When refused |
|---|---|---|
| Computer | Local mode: only `127.x.x.x`, `::1`, `::ffff:127.0.0.1`. LAN mode: `allowed_clients` (empty = all) | 403 |
| Method | `GET` → information page "Odoo ePOS Bridge is running" (proves that the server runs and the certificate is accepted); `HEAD` → 200; `OPTIONS` (browser pre-check) → 204 with CORS headers when the Odoo address is allowed; `PUT`, `DELETE`, `PATCH` → 405 | 403 / 405 |
| Size | Body larger than 8 MiB (laser address: 25 MiB) | 413, connection closed |
| Odoo address (`Origin`) | The cleaned `Origin` must be in `allowed_origins`. Empty list → everything refused. No `Origin` → refused unless `require_origin` is false. Refused addresses are remembered (at most 16) for Checks | 403; the body is read only when it is at most 64 KiB |
| Encryption | TLS 1.2 or newer, ciphers `ECDHE+AESGCM:ECDHE+CHACHA20:!aNULL:!MD5:!DSS`; the handshake runs in the connection's own thread with a 10 s limit; idle connections are closed after 30 s | Connection closed |
| Content | Sections 6–8: no `DOCTYPE` / `ENTITY` in XML, image size limits, page and line limits, PDF checks; control characters removed from all text | 400 or a failure answer |
| Cash drawer | At most `max_drawer_pulses_per_minute` (6) openings per minute | Extra openings ignored |

- CORS headers: `Access-Control-Allow-Origin: <origin>` and `Vary: Origin` only for allowed addresses; always `Access-Control-Allow-Methods: POST, GET, OPTIONS`, `Access-Control-Allow-Headers: *` and `Access-Control-Max-Age: 86400`.
- The server calls itself `EPSON-ePOS-Print` and speaks HTTP/1.1.
- Log lines of refusals: "REFUSED: request from <ip> not allowed.", "REFUSED: allowed_origins is still EMPTY, so every request is refused. …" and "REFUSED: request from origin '<address>' is not in allowed_origins."

### 5.5 Which printer gets a request
After the checks, in this order:
1. **Capability question**: a body of at most 512 bytes that is a JSON object with `"ask": "capabilities"`, on any address. Nothing is printed. Answer `{"success": true, "version": "1.12.1", "capabilities": {"logo_big": …, "logo_small": …, "laser": …}}`:
   - `logo_big`: large printer active and able to print the logo (printer language ESC/P; IBM Proprinter with 9 pins; or through the Windows driver);
   - `logo_small`: small receipts active and the connection is not "through the Windows driver";
   - `laser`: laser printer active, printer chosen and usable on this PC (IPP, or Windows with PDFium and pywin32 present).
   - The Odoo modules ask this before they send a logo or a PDF. An old DmPOS refuses the question without printing, which the modules read as "not capable".
2. Address `/dmpos/dotmatrix` → large printer (section 7).
3. Address `/dmpos/laser` → laser printer (section 8).
4. A body that does not start with `{` → Odoo's ePOS XML → small printer and cash drawer (section 6.1).
5. Any other JSON → text receipt (section 6.4); refused with `{"success": false, "error": "receipt_inactive"}` when small receipts are off.

The small and the large printer have separate locks, so one PC can print on both at the same time.

## 6. Small receipts (receipt printer)

### 6.1 Image receipts and the cash drawer (Odoo's ePOS route)
- Odoo POS sends an Epson ePOS-Print XML inside a SOAP envelope (namespace `http://www.epson-pos.com/schemas/2011/03/epos-print`) to `https://<ePos Printer>/cgi-bin/epos/service.cgi?…`. DmPOS does not look at the path.
- Elements that are read: `<image width="…" height="…">` (base64 raster of the receipt that Odoo drew), `<cut>` and `<pulse>` (cash drawer). Everything else is ignored.
- Limits, checked before memory is reserved: no `DOCTYPE` / `ENTITY`; at most 10 images and 50 actions; image width 1–4096 dots, width × height at most 24,000,000, and at least half as many data bits as pixels.
- Answer (always HTTP 200, XML): `<s:Envelope><s:Body><response xmlns="…/epos-print" success="true" or "false" code="…" status="251" battery="0"/></s:Body></s:Envelope>`. `success="false"` means the receipt was not printed: Odoo reports a printing error, and `dm_receipt` reads the code to recognise duplicates (step 4).

Decision steps:
1. The XML cannot be read: with small receipts off → refused as in step 2; otherwise `success="false"`, code `DeviceNotFound`.
2. Small receipts off (`receipt_active` = false) and the request holds something to print, or holds no drawer pulse → `DeviceNotFound` (log "REFUSED: small receipt request, but small receipt printing is not enabled on this PC …"). A request with only drawer pulses goes on (the drawer may hang on the large printer).
3. No known element → `success="true"`.
4. **Duplicate guard** (only for requests with a receipt image): the SHA-256 of the whole request is compared with the receipts printed in the last `duplicate_window_seconds` (60 s). Same → not printed; answer `success="false"` with code `DMPOS_RECEIPT_DOUBLE_<seconds until it may be printed again>` (`dm_receipt` 19.0.21.4 and newer shows "Receipt not printed again"). A receipt is remembered only **after** it printed successfully (at most 64 are remembered), so a failed print can be repeated at once. This guards against Odoo sending a receipt again after waiting too long (the TM-U220 is slow) and against a lower layer resending the same data after a USB reconnect. Requests without a receipt image (e.g. only a drawer pulse) are never treated as duplicates; a duplicate receipt is skipped as a whole, including a drawer pulse inside it.
5. Drawer limit: more than 6 pulses within a minute → the pulses are dropped (log "Cash drawer pulse REFUSED: exceeds the limit of 6 times per minute."); a request with only pulses is then still answered "true" (as before 1.10).
6. Where the drawer opens: on the small printer when `receipt_active` and `receipt_drawer` are on; on the large printer when `dotmatrix_active` and `dotmatrix_drawer` are on (both is possible). Neither → log "Cash drawer NOT opened: …"; a request with only pulses is answered `DeviceNotFound`.
7. Printing: the receipt image(s), the cut and the small-printer pulse go to the small printer as one job. The large-printer pulse is sent separately as the bytes `1B 70 00 32 32` (pin 2) or `1B 70 01 32 32` (pin 5), directly and never through a driver; `cashdraw_pin` must be 2 or 5.
8. Answer: with a receipt → the result of the small printer; only pulses → true when a drawer opened (or the pulses were dropped by the limit), otherwise `DeviceNotFound`.

### 6.2 Turning the receipt image into printer dots
For ESC/POS printers:
1. Decode: base64 → 1 bit per pixel, highest bit first, 1 = black; rows are either packed or padded to whole bytes (found from the data length).
2. `trim_white` (only when calibrated): white rows at the top and bottom are removed.
3. Size: the target width is the printer width in dots (`print_width_dots`, otherwise the profile: TM-U220B 400 dots). With calibration, the horizontal density is printer width ÷ `calibration_width_mm` and the vertical density is 200 ÷ `calibration_height_mm` dots per mm. With `content_full_width` the receipt is stretched to the full width, and the height is corrected by the ratio of the two densities so the receipt keeps its real proportions on paper. Then `scale_percent`, and white space of `room_upper_mm` / `room_lower_mm`.
4. Black and white: threshold `threshold_black` (at most 240), or dithering when `dither` is true.
5. Printed in bands of 48 dot rows (`image_impl` `bitImageColumn`, high horizontal density), between `ESC U 1` and `ESC U 0` when `printout_one_direction` is on. The emergency stop is checked between bands.
6. `<cut>`: `cut_enabled` with `cut_snug` → `GS V 66 0` (cut without extra feed); `cut_enabled` only → normal cut (the paper is fed 6 lines, then cut); otherwise 3 empty lines.
7. `<pulse>`: ESC/POS drawer pulse on pin `cashdraw_pin`.

Through the Windows driver (`win32gdi`): the image is decoded, trimmed and handed to the Windows driver at the width `gdi_width_mm` (otherwise the calibrated width, otherwise 72 mm), centred, continuing on a new driver page when it is long. The driver does the scaling and cutting. Drawer pulses are impossible (log "Cash drawer NOT opened: a printer through its driver (win32gdi) cannot send drawer pulses. …").

### 6.3 Before every job on the small printer
- One job at a time (a lock). The printer is opened with up to `printer_open_retries` (3) tries, `printer_open_retry_delay` (1.5 s) apart.
- COM port: leftover data in the port buffers is cleared (`purge_stale_buffer`).
- The printer is reset with `ESC @`. If an earlier job was cut off in the middle of a command, `DLE ENQ 2` (clear the printer's buffer) is sent first.
- Right after an emergency stop, new jobs are thrown away for a short time ("Print request thrown away: printing was just stopped.").

### 6.4 Text receipts (text mode of `dm_receipt`)
Request: `POST` to any address except the two special ones, with JSON that starts with `{` and holds `"dmpos_text": 2` (format 1, with Indonesian names, was used up to DmPOS 1.11.1 and is refused). Fields:

| Field | Content |
|---|---|
| `letterhead` | Letterhead lines: the first uses style `letterhead_title`, the others `letterhead_address` (both centred by default) |
| `warning` | Warning line, printed bold and centred with "! " in front |
| `line` | Items (at most 400): `code`, `name`, `qty`, `price`, `amount`, and optionally `discount` and `discountPercent` |
| `totalGoods` | Printed as "Total items bought" with the value on the right |
| `detail` | At most 40 summary lines `{label, value, kind}`: `kind` = `separator` → dashed line; `total` → style `total_pay`; otherwise style `detail` |
| `number`, `date`, `thanks` | Text or list (at most 5 lines each), centred by default |
| `info`, `note` | Lists of lines (info centred, notes left) |
| `style` | Styles per part `{"size": normal / height / width / large, "bold": true or false, "align": left / center / right}` for `letterhead_title`, `letterhead_address`, `table_title`, `table_content`, `table_discount`, `total_goods`, `detail`, `total_pay`, `number`, `date`, `thanks`, `info`, `note`; plus `style.space` (0–5 blank lines: `afterward_letterhead` after the letterhead, `before_total` before the total, and `number`, `date`, `thanks`, `info`, `note` before those parts) and `style.column` (titles `title`, visible columns `show`, alignment per column, `portion_code`, `portion_name`) |
| `logo` | Optional `{gray, w, h, width_mm}`; sent only when DmPOS answered `logo_small` (section 6.5) |

Building the lines (no line is ever wider than the paper):
1. Every text: at most 300 characters per field; curly quotes, dashes, "…", "•", "×", non-breaking spaces, tabs and line breaks become plain ASCII; control characters are removed; the result is encoded in code page 437.
2. Width: `column_text` characters (20–80) for normal lines. Lines in another size use `column_text_big` (10–80; only with font `built-in`, with font A or B both widths are `column_text`). Double-width sizes (`width`, `large`) get half the characters.
3. Order: letterhead → `afterward_letterhead` blank lines → warning → item table (with discount lines) → `before_total` blank lines → "Total items bought" → dashed line → summary lines → dashed line → number, date, thank-you, info and notes, each with its own blank lines before it. At most 3000 lines.
4. Item table:
   - columns `code`, `name`, `qty`, `price`, `amount`; default titles `ID`, `Name`, `Qty`, `Price @`, `Total` (own titles up to 20 characters); columns can be hidden with `show` (if all are hidden, all are shown);
   - alignment: code and name left, quantity (`qty`) centred, price and amount (`amount`) right (can be changed);
   - number columns are as wide as their longest value (at least the shorter of the title length and 8, and at least 2) and are **never cut**; the remaining width goes to code and name in the ratio `portion_code` 22 : `portion_name` 30 (each at least 4 characters); without code and name the remaining width goes to the number columns; one space between columns;
   - a long title folds after `_` (`KD_` / `BRG`) and titles are aligned to the bottom; long codes and names wrap inside their column;
   - a discount line under the item: "  Disc. <discountPercent>" on the left and the discount on the right (style `table_discount`).
5. Paper too narrow for the table: two lines per item — code and name, then "  <kts> x <harga>" with the amount on the right (and the discount line).
6. Label / value lines: label left, value right on the same line; if it does not fit, the label wraps and the value stays at the end of the last line; a value as wide as the paper goes on its own line.

Printer commands:
- Before the text: the logo if present (section 6.5), then `ESC t 0` (code page 437) and `ESC 2` (normal line spacing); `ESC U 1` when `text_one_direction` is on.
- Style per line: with font `built-in` and normal size, only `ESC a n` (alignment) and `ESC E 1` / `ESC E 0` (bold), **never `ESC !`** — on the shop's TM-U220, `ESC ! 0` would switch to a 33-column font. Otherwise `ESC a n` + `ESC ! n` (bit 0x01 font B, 0x08 bold, 0x10 double height, 0x20 double width); with font `built-in` such a line is followed by `ESC @`, `ESC t 0`, `ESC 2` to go back to the built-in font.
- Lines are sent 8 at a time; the emergency stop is checked between them.
- End: `ESC U 0` (if used), `ESC ! 0`, left alignment, then the cut as in section 6.2. When stopped: `DLE ENQ 2` + `ESC @` instead of the cut.

Answers (JSON):

| Case | Answer |
|---|---|
| Printed | 200 `{"success": true}` |
| Same receipt within 60 s | 200 `{"success": true, "double": true, "remainder_seconds": n}` (true on purpose: an older `dm_receipt` would otherwise reprint it as an image) |
| Invalid data | 400 `{"success": false, "error": "…"}`, e.g. "damaged text receipt JSON: …", "not a <APP_NAME> text receipt request", "too many items (max 400)", logo errors |
| Connection "through the Windows driver" | 400 ("a printer through its driver (win32gdi) only prints images …"), so `dm_receipt` prints the same receipt as an image |
| Printer error | 200 `{"success": false, "error": "printer"}` |
| Small receipts off | 200 `{"success": false, "error": "receipt_inactive"}` |

### 6.5 Logo on the small receipt
- `logo` = `{"gray": base64 of w × h grey bytes (0 black – 255 white), "w": 1–1200, "h": 1–1200, "width_mm": 5–80}`; the length of the base64 text and the decoded size must match exactly.
- Drawn centred at the top of the paper, before the text. Width = `width_mm` × dots per mm (from the calibration; without calibration from the profile's paper width in mm, otherwise 72 mm), at least 8 dots and at most the paper width. The height keeps the picture's proportions (corrected for different horizontal and vertical densities). Resized with LANCZOS, turned black and white with dithering, printed in bands like an image receipt, in one direction when `printout_one_direction` is on.

### 6.6 Test tools (tab Small Receipts)

| Button | What it does |
|---|---|
| **Test print** | A test image with a frame: "ODOO ePOS BRIDGE", "TEST PRINT OK", backend, width in dots, image mode, and "Cash drawer will open." or "Cash drawer not opened (not ticked)."; then the cut and, with `receipt_drawer`, the drawer. Through the driver: another image "<APP_NAME in capitals> - TEST PRINT VIA WINDOWS DRIVER" with printer name and width |
| **Test settings** | Saves, then prints the settings (profile, width, image mode, text and image direction), a 30 mm test logo (a box with a cross, which must be straight) in the image direction and some text lines in the text direction — exactly like a text receipt with a logo |
| **Test text mode** | "PAPER WIDTH TEST" and, for the fonts BUILT-IN, A and B, lines of dots that end with ">28", ">30" … ">48". The last line that still fits on one line gives the number of characters: block BUILT-IN → Characters per line; block A → Characters per line (large size) |
| **Reset printer** | Sends the clear and reset commands; the printer prints "RESET OK - ready". Used when the printer prints pages of random characters after an interrupted job |
| **Print calibration box** | A box as wide as the print width and 200 dots high, with marks every 50 dots; the user measures it from outer edge to outer edge |
| **Check printer status** | Status without printing, using the current (unsaved) inputs (section 9.4) |
| **System check** | A full system check written to the log: 1. Python and libraries, 2. configuration, 3. printer devices, 4. network and certificate (also how many days are left and whether automatic renewal works) |

### 6.7 Emergency stop (■ Stop Printing)
Runs in the background and never waits for a stuck printer:
1. a stop flag for 5 s: running jobs stop between bands or lines, new jobs are thrown away;
2. a COM write in progress is aborted;
3. all Windows print queues are emptied: every job on every local and connected printer, **also jobs of other programs**;
4. `DLE ENQ 2` + `ESC @` is sent to the small printer.

The message says "Stop command sent." or "No receipt from this app was printing, but the queues were cleared anyway.", lists the notes and asks "Still printing? Press Yes to restart the Windows print service (Print Spooler). All print jobs will be thrown away." Yes → with Administrator rights: `net stop spooler & timeout /t 2 & net start spooler`.

## 7. Large printer (dot matrix)

### 7.1 The request
`POST /dmpos/dotmatrix` with JSON made by `dm_invoice_do_format` or `dm_receipt` (at most 2 MiB):

| Key | Rule |
|---|---|
| `dmpos_dotmatrix` | `2` (text pages) or `3` (text pages and logo). Other values → "old Odoo module version: import the latest dm_invoice_do_format module" |
| `title` | Document name (print job name and log), cleaned, at most 60 characters |
| `cpi` | 10, 12 or 17 characters per inch (17 counts as 17.14) |
| `lpi` | 6 or 8 lines per inch |
| `line_page` | Lines per sheet, 10–127 |
| `margin_upper` | Empty lines at the top of every page, 0–10 |
| `quality` | `draft` (default) or `nlq` |
| `page` | 1–60 pages; a page is a list of lines; a line is a list of at most 40 segments `[text, bold]` |
| `logo` (only version 3) | `{line, column, width, height, w, h, gray}` (section 7.3) |

- A line may hold at most floor(13.6 × characters per inch) characters: 136 at 10 cpi, 163 at 12 cpi, 233 at 17 cpi.
- `margin_upper` + lines of a page must be at most `line_page` − 1 (a full page plus the form feed would skip a sheet).
- Text is cleaned: accents are taken off (Unicode decomposition), control characters (also ESC) become spaces, anything else that is not ASCII is dropped; spaces are kept exactly, because Odoo's layout depends on them.
- Errors give 400 with a clear text, e.g. "page 2 line 5 longer than 136 characters" or "page 1: 34 lines + top margin 1 do not fit in 33 lines per sheet (leave 1 free)".

### 7.2 Printer languages

| | Epson ESC/P (`escp`, default) | IBM Proprinter (`ibm`) | Plain text (`text`) |
|---|---|---|---|
| Start | `ESC @`; `ESC R 0` (USA characters); `ESC t 1` (code page PC437); `ESC x 0` / `ESC x 1` (draft / NLQ); characters per inch: 10 → `ESC P DC2`, 12 → `ESC M DC2`, 17 → `ESC P SI`; lines per inch: 6 → `ESC 2`, 8 → `ESC 0`; `ESC U 1` when text is one direction; `ESC C n` (page length = `line_page` lines) | No `ESC @` and no quality choice (the printer's own setting); characters per inch: `DC2` / `ESC :` / `SI`; lines per inch: 6 → `ESC A 12` + `ESC 2`, 8 → `ESC 0`; `ESC U 1` when text is one direction; `ESC C n` | Nothing |
| Every page | `margin_upper` × CR LF, the lines (bold parts between `ESC E` and `ESC F`) each ending with CR LF, then `FF` | Same | Characters, CR LF and `FF` only: no bold, no logo; page length and character size are the printer's own settings |
| End | `DC2` + `ESC F` (+ `ESC U 0` when text was one direction) | Same | Nothing |
| Logo | Yes (9 or 24 pins) | Only with 9 pins | No |

Without a logo, the ESC/P data is exactly the same as in version 1.8.1.

### 7.3 Letterhead logo (request version 3)
- `logo` = `{line 0–20, column, width 2–40, height 1–6, w, h, gray}`: a box of `width` characters × `height` lines that starts at line `line` and character `column` **on every page**; `gray` = base64 of w × h grey bytes (0 black – 255 white) drawn at 240 dots per inch.
- Checks: `column` + `width` must fit in the line; `w` and `h` must equal the box size at 240 dots per inch (`width` ÷ characters per inch × 240 and `height` ÷ lines per inch × 240) within 2 dots; the box must be inside every page and **blank on every page** ("kotak logo overwrite tulisan"); a printer that cannot print logos → 400, and Odoo at once sends the same document without the logo (version 2).
- Dots: horizontally 120 per inch (ESC/P `ESC * 1`, IBM `ESC L`), i.e. 12 / 10 / 7 dots per character at 10 / 12 / 17 cpi; vertically one dot = 1/72 inch (9 pins) or 1/60 inch (24 pins), so a text line has 12 or 9 dots (9 pins, 6 or 8 lpi) or 10 dots (24 pins, 6 lpi). A combination with fewer than 8 dots per line or a fraction (24 pins at 8 lpi) is refused.
- The grey picture is resized with LANCZOS and turned black and white with Floyd–Steinberg dithering, so coloured logos stay readable.
- Every text line that touches the box is printed in two passes: pass 1 = spaces up to the box, the top 8 dot rows of the picture, then the rest of the text of that line; carriage return and `ESC J` (8 dots × 3 units); pass 2 (only if it has black dots) = spaces and the remaining dot rows; carriage return and `ESC J` for the rest of the line. Together this advances exactly one text line, so line spacing and page length do not change.
- With `dotmatrix_image_one_direction` (and text not already one direction), the logo lines are framed by `ESC U 1` … `ESC U 0`.

### 7.4 Through the Windows driver (`win32gdi`)
For printers that refuse raw data: every page is drawn with the font Courier New in the same character grid (bold = weight 700) and the logo in its box; paper size and cutting follow the driver settings. The cash drawer cannot be opened this way.

### 7.5 Sending, double clicks and answers
- Not active → 409 `{"success": false, "error": "printing on the large printer is not enabled in <APP_NAME> on this PC (tab Large Printer)"}`.
- No printer chosen → 400 "large printer not chosen yet in <APP_NAME> (tab Large Printer)".
- Windows printer missing → 500 "printer: printer "<name>" does not exist in Windows. Choose it again in tab Large Printer" (letter case does not matter; a name that is not in the list is still accepted when Windows can open it, e.g. a shared printer).
- Double click: the SHA-256 of the printer data plus "<type>:<printer>" is remembered for `dotmatrix_anti_double_seconds` (5 s); the same document again → not printed, answer `"double": true`.
- Windows printer (RAW): one print job named "<APP_NAME> <document>"; other connections: section 9.2.
- Answers: 200 `{"success": true, "page": n, "double": false or true}`; 400 for settings or data errors; 409 when not active; 500 `{"success": false, "error": "printer: …"}`. Odoo shows them as described in the chapter of `dm_invoice_do_format`.

### 7.6 Test page (button "Print test page")
- 12 cpi, 6 lpi, draft, 33 lines per sheet, 1 empty line on top, job name "TEST <APP_NAME in capitals>".
- If the printer can print logos: a 10-character × 3-line test logo at the top left (frame, cross and horizontal lines that must be straight without white gaps between the three text lines) and next to it "<- TEST LOGO: …" and "Setup: <printer language>, <pins> pins, text <direction>, image <direction>" (through the driver: "via Windows driver"); otherwise "Setup: … (no logo)".
- A bold title "TEST <APP_NAME in capitals> - char ruler (12 cpi, 96 chars = 8 inch)", a two-line ruler of characters 1–96 (tens and units), a note to change "margin-kiri-mm" or the width in the Odoo template when the first or last number falls on the perforated strip, and the lines "Line  1" to "Line  5" (10 without settings) with dashes.

## 8. Laser / inkjet printer (PDF)
- Request: `POST /dmpos/laser?title=<document>` with the PDF as body (at most 25 MiB). The title keeps printable characters only, at most 60.
- Checks: not empty; `%PDF-` at the start (within the first 1024 bytes) and `%%EOF` within the last 2048 bytes; 1–300 pages (counted with PDFium). Nothing is written to disk.
- One PDF at a time. The same PDF to the same printer within `laser_anti_double_seconds` (5 s) → not printed, `"double": true`.
- **Windows printer**: every page is drawn by PDFium at the printer's resolution (at most 300 dots per inch), turned when its orientation differs from the paper, printed at its real size (made smaller only when it does not fit the paper) and centred. Parts that would fall in the printer's unprintable margin are shifted into the printable area, and the page is made smaller only if its content is larger than that area. The printed page count is returned. Paper size and type follow the printer's Windows settings.
- **IPP**: the PDF is sent unchanged as `application/pdf` (IPP Print-Job, 120 s limit).
- Answers: 200 `{"success": true, "printer": "<name>", "page": n, "double": …}`; 409 when not active; 400 for an invalid PDF or settings; 500 `"printer: …"`. If DmPOS does not print, Odoo opens the browser print dialog with the same PDF (chapter `dm_invoice_do_format`).
- Test page: an A4 PDF made in memory (100 dots per inch): a frame 1 cm from every edge, the connection type and printer, the note that the frame must be 1 cm from each edge and not cut, and four squares in black, red, green and blue; sent through the same path, double-click guard off.

## 9. Printer connections

### 9.1 Connection types

| Code | Screen name | Small printer | Large printer | Note |
|---|---|---|---|---|
| `serial` | Port COM / serial / Bluetooth | Yes | Yes | Also Epson's virtual COM port |
| `win32raw` | Printer Windows (RAW) | Yes | Yes (default) | Windows queue, data passed unchanged |
| `win32gdi` | Windows printer through driver (image); large printer: "… (text drawn by driver)" | Yes | Yes | Small printer: image receipts only; no drawer |
| `network` | Network printer (IP / host name, port 9100) | Yes | Yes | Raw TCP (JetDirect) |
| `ipp` | IPP / IPPS (network printer or print server) | Yes | Yes | |
| `lpr` | LPR / LPD (port 515) | Yes | Yes | |
| `usbprint` | USB langsung (driver USB printer Windows) | Yes | Yes | Windows only, no queue |
| `file` | Port paralel LPT / file perangkat | Yes | Yes | `LPT1`, `/dev/usb/lp0` |
| `cups` | CUPS queue (Linux/macOS) | Yes | Yes | `lp -o raw` |
| `usb` | USB langsung (libusb, requires driver WinUSB) | Yes | No | `usb_vendor_id` / `usb_product_id` |
| `dummy` | No printer (test) | Yes | No | For tests |

### 9.2 Details per connection
- **COM**: pyserial with the chosen speed, data bits, parity, stop bits and flow control (`dsrdtr` default; `rtscts` or `xonxoff` help when characters get lost on long receipts with a real serial printer); write time limit `serial_write_timeout`. The port list comes from pyserial plus the Windows registry `HARDWARE\DEVICEMAP\SERIALCOMM` (Epson's virtual port is sometimes only there).
- **Windows RAW**: the data goes into the Windows queue as one job of type `RAW`; printers with a v4 / XPS driver (driver attribute 0x2, remembered 5 minutes) get type `XPS_PASS`. The printer list includes local printers, printers connected per user, and printers shared on servers that are already known (each server at most 3 s). A name not in the list is still accepted when Windows can open it.
- **Network**: TCP to host:port (IPv4, IPv6 or name), connect limit `printer_timeout`.
- **IPP**: IPP 1.1 "Print-Job" with the attributes `attributes-charset` utf-8, `attributes-natural-language` en, `printer-uri`, `requesting-user-name` DmPOS, `job-name` (at most 60 characters) and `document-format`. Addresses `ipp://`, `ipps://`, `http://`, `https://`; default ports 631 (ipp), 443 (ipps / https), 80 (http); default path `/ipp/print`. With IPPS the printer's certificate is not checked (printers use self-made certificates). An IPP status code of 0x0100 or higher is reported as an error.
- **LPR** (RFC 1179): queue `lpr_queue` at the host of "Network printer", port `lpr_port`; control file lines H (host), P DmPOS, J (job name), l (data file, printed raw), U and N.
- **USB direct**: the device of Windows' USB printer class (GUID `{28d78fad-5a12-11d1-ae5b-0000f803a8c2}`) is found with SetupDi and written with WriteFile in 64 KiB pieces, without any queue. In the list it is shown as "USB VID 04B8 PID 0005 (Epson)" and similar.
- **Parallel / file**: the data is written to `LPT1` or the device file.
- **CUPS**: `lp -d <queue> -o raw`, one job per receipt.
- **IPP, LPR, USB direct and CUPS** collect the whole receipt first and send it as one job.

### 9.3 How the automatic search ranks printers
The search runs four parts in parallel, with a limit of about 6 s (plus 2.5 s):
- **COM ports** (and on Linux `/dev/rfcomm*`): each port starts with 1 point plus the name score; +3 when the description contains "epson" or "tm virtual"; Bluetooth ports get the note "Bluetooth SPP". With "Ask COM ports for their status", each port is asked `DLE EOT 1` (prints nothing) at the configured speed and the common speeds (9600, 19200, 38400, 115200, 57600, 4800); a port that answers like an ESC/POS printer gets +10 and the note "answers as an ESC/POS printer at <baud> baud"; busy ports are reported.
- **Windows queues**: 2 points plus the name score of name and driver; −5 for PDF, "XPS Document", OneNote and fax drivers; notes for shared printers, "OFFLINE according to Windows", "paper out according to Windows" and "v4/XPS driver: sent as XPS_PASS". Printers shared on a known server but not added on this PC: 1 point plus the name score.
- **Network**: the address in the settings, and with "Scan the local network" every address of the local /24 networks on ports 9100, 9101 and 9102 (up to 256 connections at once, 0.4 s each, only opened and closed). Port 9100 = 4 points, 9101 / 9102 = 3; plus the name score of the reverse DNS name.
- **Others**: parallel ports and Linux USB printers 2 points; CUPS queues 2 plus the name score; Epson USB devices (vendor 0x04B8, libusb) 1 point.
- **Name score**: +3 when the name holds a receipt-printer word (`tm-`, `tm `, `receipt`, `pos`, `thermal`, `xp-`, `xprinter`, `80mm`, `58mm`, `rongta`, `star `, `tsp`, `bixolon`, `srp-`, `citizen`, `ct-s`, `custom`, `zjiang`, `goojprt`, `epson`); +2 for a dot-matrix word (`lx-`, `lq-`, `fx-`, `esc/p`, `dot matrix`, `oki`, `microline`, `panasonic kx-p`, `tally`); +1 for "generic / text only".
- Order: highest score first, then connection type, then name.

### 9.4 Printer status without printing (Check printer status)
- Windows queue: driver, port, Windows status (paused, error, paper jam, paper out, paper problem, offline, printing, not available, ink / ribbon out, needs user action, cover open), "Use Printer Offline", number of jobs and data type; with the note that USB printers often stay "ready" even when switched off.
- CUPS: the output of `lpstat -p <queue>`.
- Device file: only whether it exists.
- COM, network and USB: the printer is asked `DLE EOT 1`, `DLE EOT 2` and `DLE EOT 4` (it stops after the first question when there is no valid answer). An answer counts when (byte AND 0x93) = 0x12. Status 1 bit 0x08 = offline; status 2 bit 0x04 = cover open, 0x20 = paper out, 0x40 = error; status 4 bits 0x60 = paper end, 0x0C = paper nearly out. If the printer is busy for more than 3 s: "the printer is printing; try again in a moment". Failure: "NOT connected: <reason>".

## 10. Sleep, unplugged printer and power cuts
- **Sleep / resume watchdog**: every `resume_check_interval_seconds` (20 s) it compares the clock; a jump of more than 3 × 20 s means the PC slept. Then the printer and the server socket are checked, and the server is rebuilt if it no longer answers.
- **Unplugged or switched-off printer**: opening is tried 3 times, 1.5 s apart; the request then fails (Odoo shows the error) and the next request tries again, so nothing stays stuck. A receipt that failed was not remembered by the duplicate guard, so it can be printed again at once.
- **Power cut while saving**: `config.json` is always written to a temporary file first; a damaged file is repaired from `config.json.bak` (section 5.1).
- **Certificates** renew themselves (section 5.3).

## 11. Command-line tools of the engine
The engine file can also run on its own from the source folder, e.g. `python app\odoo_epos_bridge.py --doctor`. Without an option it runs the print server in the console (the old stand-alone way). These options are not used by the installed app, whose buttons call the same functions.

| Option | What it does |
|---|---|
| `--doctor` | Full system check |
| `--make-config` | Write a new `config.json` with the defaults |
| `--list-printers` | Windows printers |
| `--list-ports` | Real COM ports |
| `--list-usb` | USB devices |
| `--make-cert` | Make the certificate and install the CA into the machine store (run as Administrator) |
| `--selftest` | Test print and cash drawer |
| `--calibrate` | Print the calibration box |
| `--delete-ca-key` | Destroy `ca-key.pem` |
| `--reset-printer` | Reset the printer |
| `--test-text` | Text-mode width test |
| `--replace-ca` | Replace an old CA and remove the old one with `certutil -delstore Root <thumbprint>` |
| `--search-printers` | Automatic printer search |
| `--printer-status` | Printer status without printing |

## 12. Building the program and the installer
Needed once on one Windows 10 / 11 64-bit PC (not the cashier PC): internet, about 1 GB free disk, **Python 3.12** (`py install 3.12`, with tkinter) and **Inno Setup 7** (or 6.3 and newer). No Visual Studio, C compiler or Node.js. Download or clone this repository to a short folder such as `C:\src\DmPOS` (not a OneDrive, Desktop or Documents folder, because synchronisation can lock files during the build).

### 12.1 `build.bat`
1. Checks that `py` and Python 3.12 exist (other versions are refused: the fixed library versions were tested with 3.12).
2. [1/4] creates the separate environment `.venv` (only the first time).
3. [2/4] installs `requirements-build.txt` (internet; slow only the first time).
4. [3/4] runs the tests in this order: `test_runner`, `test_security`, `test_text`, `test_dotmatrix`, `test_printer_windows`, `test_connection`, `test_package`, `test_logo_laser`. Any failure **stops the build** ("… TESTS FAILED - build cancelled").
5. [4/4] `python -m PyInstaller --noconfirm --clean DmPOS.spec`, then deletes the `build` folder. Result: `dist\DmPOS\DmPOS.exe` plus `_internal\` — the **whole folder** is the program.
- When called by `build-installer.bat` (environment variable `DMPOS_WITHOUT_PAUSE`), it does not wait for a key press.

### 12.2 `DmPOS.spec` (PyInstaller)
- Entry `app/main.py`; one **folder**, no single-file mode and no UPX compression (since 1.9): self-extracting programs are what antivirus programs suspect most. Code signing (optional) is added by `build-installer.bat`.
- Program name `DmPOS`, no console window, icon `app\assets\dmpos.ico`.
- Version information built from `app/paths.py`: file and product version = `APP_VERSION` + ".0", CompanyName "denyz427", FileDescription "<APP_NAME> - Bridge between the cashier printers and Odoo POS", InternalName "DmPOS", OriginalFilename "<APP_NAME>.exe", ProductName `APP_NAME`, language 1033 / 1200.
- Data files: `app\assets` (as `assets`), the data files of `escpos` (capabilities.json), `pypdfium2` and `pypdfium2_raw`; binaries: the PDFium library of `pypdfium2_raw`.
- Hidden imports: all submodules of `escpos` and `pypdfium2`, `serial.tools.list_ports`, `win32print`, `win32api`, `win32con`, `win32ui`, `pywintypes`. Excluded: `matplotlib`, `scipy`, `pandas`, `IPython`, `pytest`.

### 12.3 `build-installer.bat`
1. Runs `build.bat`; stops if it fails or `dist\DmPOS\DmPOS.exe` is missing.
2. Optional code signing of `DmPOS.exe` (and later of the installer): only when one of these is set before starting: `DMPOS_SIGN_SHA1` (thumbprint of a certificate installed in Windows or on a USB token), or `DMPOS_SIGN_PFX` + `DMPOS_SIGN_PASS`. It uses `signtool` from the Windows SDK: `signtool sign /fd sha256 /tr http://timestamp.digicert.com /td sha256 …`. Without them: "No code signing: <file>".
3. Finds `ISCC.exe` in this order: the variable `ISCC`; Inno Setup 7 in Program Files, in the user's `AppData\Local\Programs` and in Program Files (x86); Inno Setup 6 in Program Files (x86) and in the user's `AppData\Local\Programs`; `where ISCC.exe`. Then it compiles `installer\DmPOS.iss`.
4. Writes the SHA-256 of `installer_output\DmPOS-Setup-<version>.exe` (e.g. `DmPOS-Setup-1.12.1.0.exe`) into `<file>.sha256.txt` and shows it. The SHA-256 should be sent separately from the installer (e.g. by message), so the cashier PC can check the file before installing: `certutil -hashfile DmPOS-Setup-….exe SHA256`.

### 12.4 The installer (`installer\DmPOS.iss`)
- Refuses to compile when `dist\DmPOS\DmPOS.exe` is missing. Version and name are read from `DmPOS.exe` (so they always match the app); the installed program is named `<APP_NAME>.exe`.
- `[Setup]`: the fixed `AppId`; publisher "denyz427"; folder `{autopf}\DmPOS` (C:\Program Files\DmPOS); Start Menu group = app name, no group page; Administrator rights; 64-bit only (`x64compatible`); Windows 10 or newer; output `installer_output\DmPOS-Setup-<version>`; `lzma2/max` solid compression; modern wizard; `AppMutex=DmPOS_Running_Mutex` with `CloseApplications=yes` and `RestartApplications=no` (installer and uninstaller ask to close a running DmPOS); English language.
- `[Tasks]`: optional desktop shortcut.
- `[InstallDelete]` (before copying): the old `_internal` folder; old shortcuts named "DmPOS", "Panduan Pemakaian DmPOS", "DmPOS Odoo Printer Bridge", "Panduan Pemakaian DmPOS Odoo Printer Bridge" and "Panduan Pemakaian <APP_NAME>" (Start Menu and Desktop); the old program file `DmPOS.exe`; the old guide `dokumen\PANDUAN-PEMAKAIAN-DmPOS.html` (renamed in 1.11.1).
- `[Files]`: everything in `dist\DmPOS` except `DmPOS.exe`, then `DmPOS.exe` installed as `<APP_NAME>.exe`, and `docs\DmPOS-USER-GUIDE.html` into `{app}\docs`.
- `[Icons]`: Start Menu shortcuts "<APP_NAME>" and "User Guide <APP_NAME>"; Desktop shortcut when chosen.
- `[Run]`: "Launch" at the end, started **as the normal user** (`runasoriginaluser`), not as Administrator, so settings and autostart land in the cashier's own account.
- `[UninstallDelete]`: `{userappdata}\DmPOS\cache`. Settings and certificates stay.
- `[Code]`:
  - after installing: when the autostart value `DmPOS` points into the program folder but to another `.exe` (old name), it is rewritten to `"<new exe>" --autostart` (also in silent installs); when it points to a copy somewhere else (e.g. `C:\DmPOS`), a message (not in silent installs) explains how to fix it (untick and tick the autostart box in tab Status);
  - after uninstalling: the autostart value is deleted if it points into the removed folder.

### 12.5 A new version
1. Raise `APP_VERSION` in `app\paths.py` — the only place.
2. Double-click `build-installer.bat`.
3. Install the new installer on top of the old version; settings and certificates stay.
- To rename the app: change `APP_NAME` / `APP_TITLE` in `app\paths.py`, add `[InstallDelete]` lines for the shortcuts and `.exe` with the previous name, update the "App name" paragraph of the user guide and rebuild its HTML. The Odoo modules (`dm_receipt`, `dm_invoice_do_format`) have their own texts that mention DmPOS; those do not change with the app name. **Never change the `AppId`**: Windows would see a different app and keep two of them.
- Every 6–12 months: raise the library versions one by one (especially `cryptography`), run `run-tests.bat`, build a new installer; update Inno Setup. Before Python 3.12 loses security support (according to Python's release schedule around October 2028), move the build to a newer Python and run all tests; the finished program keeps working, only building new versions is affected.

## 13. Installing, first setup, updating, removing
- **Installing**: check the SHA-256; run the installer ("Windows protected your PC" for an unsigned installer → **More info → Run anyway**; UAC → **Yes**); optionally a desktop shortcut; DmPOS opens at the end.
- **First setup** — follow the Checks panel; the order the user guide recommends:
  1. **Printer**: tab Small Receipts — Connection type "COM port / serial / Bluetooth", COM port `COM3`, profile `TM-U220B` (already the defaults of a new install); otherwise **Refresh** or **Search printers automatically…**; **Save**.
  2. **Odoo address**: tab Odoo & Security — the shop's Odoo addresses (new installs start with `https://ExampleCompany-testing.odoo.com, https://ExampleCompany.odoo.com`); **Save**.
  3. **Certificate**: **Create & install certificate** → "Security Warning" → **Yes**; close all Chrome / Edge windows and open them again.
  4. **Test print** in tab Small Receipts.
  5. **Test text mode**, then fill in **Characters per line** and **Characters per line (large size)**.
  6. **In Odoo**: Point of Sale → Configuration → Point of Sale → printer section → field **ePos Printer** = the address on tab Status (usually `127.0.0.1`; button **Copy**).
  7. **Browser permission**: when the POS prints the first time, Chrome / Edge may ask about access to the local network or devices → **Allow**.
  8. **Autostart**: tab Status → tick "Run … automatically when Windows starts".
  - DmPOS is ready when every Checks row shows ✔ (or – for a printer not used on this PC). The admin PC additionally sets up the large printer (tab Large Printer) and / or the laser printer, and "DmPOS Address" in Odoo if the port is not 443.
- **Daily use**: never close DmPOS while the shop is open (minimise it); back up `%APPDATA%\DmPOS` every 6–12 months; after every Odoo upgrade print one test receipt; look at the Checks panel once a month.
- **Updating**: run the new installer over the old one; close DmPOS when asked; settings stay.
- **Removing**: close DmPOS (× → Yes), Settings → Apps → DmPOS → Uninstall. On purpose **not** removed: the data folder `%APPDATA%\DmPOS`, the CA "Odoo ePOS Bridge Local CA" in Windows (remove it by hand with `certmgr.msc` → Trusted Root Certification Authorities → Certificates), the Odoo modules, and the Windows printers (DmPOS never installs, changes or removes Windows printers).
- **Coming from the old stand-alone bridge**: tab Odoo & Security → **Import from the old bridge folder…**, remove the old autostart (button on tab Status), and press **Replace CA** once if Checks reports an old unconstrained CA.

## 14. Known limits
- DmPOS is **not an official Odoo product**. It depends on Odoo's Epson ePOS protocol (module `pos_epson_printer`) and on the POS field "ePos Printer" (`epson_printer_ip`). It is confirmed in use with Odoo 19 Enterprise on Odoo Online and an Epson TM-U220B on Epson's virtual COM port.
- Image receipts on a 9-pin impact printer are slow (about 15–40 s per receipt, more with one-direction printing); text mode is much faster.
- `cut_snug` has not been confirmed on the TM-U220B.
- The ePOS protocol carries no secret token: a program that already runs on the same PC can print through DmPOS like Odoo. A PC infected with malware must be cleaned. The port must never be opened to the internet. A cashier's Odoo account should only have the right Point of Sale / User.
- A browser may need the "local network access" permission for the POS site; if it was blocked: site settings → Local network access → Allow, then reload.
- Windows-only parts: Windows printers (RAW and driver), USB direct, laser through Windows, certificate installation, autostart, emptying print queues and the Print Spooler restart.
- Not tested automatically (no Windows in the test environment): compiling the installer, installing / updating / removing on a real Windows, and the Windows-only printer paths with real devices (driver, v4 / XPS driver, LPT, Bluetooth). These must be tested by hand (section 15.2).
- Differences between the older guides and the code (the code is right):
  - `BRIDGE-GUIDE.md` was written for the old stand-alone script v8: it says the CA lasts 25 years and uses `.bat` files and folder `C:\epos-bridge`; the current code makes a CA of 3650 days (10 years) and is set up from the window;
  - the user guide still says (section 11e) to edit `views/dotmatrix_button.xml` for a port other than 443; since version 1.10 the Odoo setting "DmPOS Address" is used instead;
  - the installer guide and the user guide name the module `dm_report_pay`; its features are now part of `dm_sales_report_per_brand`;

## 15. How to test after rebuilding

### 15.1 Automatic tests (`run-tests.bat`, or `.venv\Scripts\python tests\<file>`)

| File | What it covers |
|---|---|
| `test_runner.py` | Starting and stopping the bridge inside the app (the port is released); only one sleep watchdog; a busy port gives a message instead of a crash; a refused Odoo address appears in Checks without an "Allow" button and is accepted after it is saved; Reload restarts only when `config.json` changed; the watchdog restarts a crashed or silent server but not one stopped by the user; the health probe really sends HTTP; a damaged `config.json` is restored from the backup |
| `test_security.py` | Empty address list refuses everything; foreign addresses refused, Odoo accepted; huge images, too little image data, `DOCTYPE` / `ENTITY` and too many actions refused; an idle TLS connection does not freeze the server; CA name constraints; a forged certificate for another site refused; LAN client list; old CA replaced; several Odoo addresses; printing can be stopped half-way; black threshold capped |
| `test_text.py` | No text line wider than the paper; normal lines never change the font; large lines wrap at the large width; own titles and hidden columns; money never cut; two-line fallback; style bytes; HTTP text job; address check; invalid jobs; stopping; data made by the real JavaScript of `dm_receipt`; emergency stop reaches every queue; a stuck printer recovers; every path starts with a reset; settings from an older build are converted |
| `test_dotmatrix.py` | Data contract from the Odoo module (fixtures); text from Odoo never becomes printer commands; unreasonable requests refused; activation, printer choice and double clicks; test page; HTTP; PCs without small receipts; no layout inside DmPOS; one direction only when chosen; drawer per printer; duplicate receipt reported to Odoo; large and laser printer active by default but neutral without a printer |
| `test_printer_windows.py` | Windows printer list (with an imitation of win32print): connected network printers are listed; shared printers on known servers; a dead server does not block long; names typed by hand and in other letter case; the small printer as a Windows RAW printer; the large printer on a network Windows queue |
| `test_connection.py` | Default serial path like the old escpos path; network IPv4 / name / IPv6 and text; a dead printer fails fast and retries really reopen; device file and LPT; CUPS one raw job per receipt; dot matrix over network / file / CUPS; ESC/POS status without printing; printer search; Windows XPS_PASS and driver; driver path refuses text cleanly; printer list cache |
| `test_package.py` | Package consistency: version and `.exe` name from `paths.py`; one source for the app name; installer matches the app; installed `.exe` named after the app; safe `.bat` files; app contents; no compression, ready for signing |
| `test_instance.py` | One DmPOS per PC, including two Windows users (the second waits and takes over) |
| `test_logo_laser.py` | Capability answer; logo request from the Odoo module accepted, unreasonable logos refused; ESC/P logo in two passes with unchanged line spacing; without logo identical to version 2; logo bands; IBM and plain text; logo by printer ability; capability and laser over HTTP; logo over HTTP and old DmPOS stays safe; PDF checks; IPP Print-Job; LPR; no files left behind; small-receipt logo and text direction; small printer over IPP / LPR / USB as one job; escpos profile cache as one file; laser page not cut at the printer margins; Windows laser uses the printable area |

All tests run without a printer (imitations catch the data). The fixtures `payload_dotmatrix_invoice.json`, `payload_dotmatrix_dispatch_slip.json`, `payload_dotmatrix_logo.json` and `payload_text_dm_receipt.json` are real data made by the Odoo modules; keep them in step with the modules.

### 15.2 Manual tests on Windows
1. Install on a clean Windows 10 / 11 PC; check the shortcuts, the program name and the version in Settings → Apps.
2. Checks: work through every row until all show ✔ or –.
3. Small printer: Test print (drawer opens), Test text mode (count the columns), calibration box, Test settings.
4. In Odoo POS: an image receipt, a text receipt (with and without logo), the cash drawer, Print Basic Receipt. Reprint a receipt from the receipt screen: it prints, because it carries a new print time. Duplicate guard: within 60 s of a print, send the identical request again (browser developer tools > Network > right-click the receipt request > Copy > Copy as fetch, then paste and run it in the console of the Odoo tab): the answer is `"double": true` (text receipt) or the code `DMPOS_RECEIPT_DOUBLE_<n>` (image receipt), and nothing is printed.
5. Large printer: invoice, delivery note and sales order with and without logo, test page, double click; drawer through the large printer only on an ESC/POS printer with a drawer socket.
6. Laser printer: PO / RFQ / vendor bill; test page (frame 1 cm from every edge); turn the laser printer off and check that Odoo falls back to the print dialog.
7. Security: an Odoo address that is not in the list must be refused and listed in Checks; an empty list refuses everything; in LAN mode a PC outside `allowed_clients` is refused.
8. Robustness: emergency stop during a long receipt; unplug and replug the printer; put the PC to sleep and wake it; damage `config.json` by hand and press Reload; two Windows users at the same time; an update over the previous version; uninstall (data and CA stay).

## 16. Notes for Odoo and Windows updates
- After **every Odoo upgrade**: print one test receipt. For a major version (e.g. 19 → 20) check that the POS still has the field "ePos Printer" (`epson_printer_ip`) and still sends ePOS XML to `https://<address>/cgi-bin/epos/service.cgi`. If Odoo changes `pos_epson_printer`, adapt `parse_epos_request` and `epos_response` in `odoo_epos_bridge.py`.
- The data contracts with the Odoo modules must be changed **together** on both sides: text receipt (`dmpos_text` 2, `dm_receipt` and `dm_sales_report_per_brand`), large printer (`dmpos_dotmatrix` 2 / 3 and the logo, `dm_invoice_do_format` and `dm_receipt`), laser PDF and the capability question (`dm_invoice_do_format`), the duplicate code `DMPOS_RECEIPT_DOUBLE_<n>` (`dm_receipt`, file `static/src/js/duplicate.js`). Update the fixtures in `tests\fixtures` with data made by the new module versions.
- Possible effects of Odoo changes: the receipt layouts are DM's own templates, so Odoo's default receipt template does not matter; a changed order structure gives a simpler receipt with a warning box; a changed printing entry point makes text mode stop and receipts print as images like standard Odoo.
- **Windows**: a COM port number can change after a driver update (Checks: "COM3 not found …" → Refresh / Search printers automatically → Save); Chrome / Edge may tighten access to `127.0.0.1` (allow local network access); an antivirus may quarantine the program (restore it; permanent fix: code signing). Windows 10 has received no security updates since 14 October 2025; DmPOS still runs there, but cashier PCs connected to the internet should use Windows 11.
- The installed program carries its own Python and libraries, so updates of Python or other programs on the PC do not affect it.
