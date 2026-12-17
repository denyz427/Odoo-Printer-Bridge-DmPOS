# Complete Guide — Odoo ePOS Bridge v8

Connects an Epson TM-U220B (M188B) printer to Odoo POS **without an IoT Box**,
**without an IoT subscription**, and **without a custom Odoo module**.

Since v3, the bridge also **corrects the print size**: the receipt prints as wide as the full
print area (centred on the paper automatically) with exactly the same length as the
design in Odoo. Since v4, blank space above and below the receipt is removed automatically.
See [STEP 6b](#step-6b-receipt-size-calibration). Since v5, the receipt image is printed
one-way so characters have no ghosting — see
[Print sharpness](#print-sharpness). Since v6, several security holes were closed;
**`allowed_origins` is now REQUIRED** — see
[STEP 9](#step-9-security).

ExampleCompany's own receipt layout (letterhead, item table, payment details,
and so on) is a **separate and optional module**, `dm_receipt`, from the *Odoo 19 Free Modules* repository.
The bridge still runs without that module. See
[Receipt layout module](#receipt-layout-module-optional).

---

## Contents

- [How it works](#how-it-works)
- [Package contents](#package-contents)
- [Installation order](#installation-order)
- [Upgrading from an old version](#upgrading-from-an-old-version)
- [STEP 0 — Test the printer by itself](#step-0-test-the-printer-by-itself)
- [STEP 1 — Driver and port](#step-1-driver-and-port)
- [STEP 2 — Python and libraries](#step-2-python-and-libraries)
- [STEP 3 — Fill in config.json](#step-3-fill-in-configjson)
- [STEP 4 — HTTPS certificate](#step-4-https-certificate)
- [STEP 5 — System check](#step-5-system-check)
- [STEP 6 — Test print](#step-6-test-print)
- [STEP 6b — Receipt size calibration](#step-6b-receipt-size-calibration)
- [STEP 7 — Connect to Odoo](#step-7-connect-to-odoo)
- [STEP 8 — Automatic start](#step-8-automatic-start)
- [Receipt size, blank space and cutting](#receipt-size-blank-space-and-cutting)
- [Receipt layout module (optional)](#receipt-layout-module-optional)
- [Automatic certificate renewal](#automatic-certificate-renewal)
- [Several cashier PCs on one LAN](#several-cashier-pcs-on-one-lan)
- [STEP 9 — Security](#step-9-security)
- [Unplugged printer, PC sleep and power cuts](#unplugged-printer-pc-sleep-and-power-cuts)
- [Optional — Automatic IP update to Odoo](#optional-automatic-ip-update-to-odoo)
- [Troubleshooting](#troubleshooting)
- [Common misunderstandings](#common-misunderstandings)
- [Command list](#command-list)
- [Limitations](#limitations)

---

## How it works

There are **two separate routes**, and both must work:

```
Odoo POS (browser)  ──[route 1: IP address]──>  Bridge program
                                                     |
                                    [route 2: COM / USB / LAN]
                                                     v
                                          Printer  +  cash drawer
```

| Route | Set by | Tested with |
|---|---|---|
| 1 | `listen_host`, `listen_port`, the certificate, the address in Odoo | open `https://address` in the browser |
| 2 | `backend`, `serial_device` / `printer_name` | `6-test-printer.bat` |

> **What contacts the bridge is the browser on the cashier PC, not the Odoo server.**
> The Odoo server only hands an address to the POS page; JavaScript in the
> browser opens the connection. That is what makes `127.0.0.1` work for
> many PCs at once — see [Several cashier PCs](#several-cashier-pcs-on-one-lan).

The program pretends to be an Epson ePOS printer. Odoo uses its own module
(`pos_epson_printer`), so nothing needs changing in Odoo and nothing
breaks when Odoo moves to a new version.

---

## Package contents

| File | Function |
|---|---|
| `odoo_epos_bridge.py` | The main program |
| `test-odoo.py` | Tests the Odoo API connection (optional) |
| `requirements.txt` | The list of Python libraries |
| `BRIDGE-GUIDE.md` / `BRIDGE-GUIDE.html` | This document (HTML: double-click it, it opens in the browser) |
| `0-install-libraries.bat` | Installs all libraries |
| `1-check-system.bat` | **Complete diagnostics — your main tool** |
| `2-make-config.bat` | Creates `config.json` |
| `3-list-printers.bat` | Lists the Windows printer queues |
| `4-list-ports.bat` | Lists the COM ports |
| `5-make-certificate.bat` | Creates the HTTPS certificate |
| `6-test-printer.bat` | Test print without Odoo |
| `6b-calibrate.bat` | **New in v3** — prints the size calibration box |
| `7-execute.bat` | Runs the server |
| `7b-execute-minimize.bat` | Runs the server in a minimised window |
| `8-view-log.bat` | Shows the bridge activity live |
| `9-install-autostart.bat` | Installs the autostart through the Startup folder |
| `install-autostart.ps1` | Helper script for the file above |
| `test-odoo.bat` | Tests the Odoo API |

Created automatically, do not create them by hand: `config.json`, `state.json`,
`bridge.log`, `cert.pem`, `key.pem`, `ca.pem`, `ca-key.pem`.

---

## Installation order

Work **in order**. Skipping ahead makes you chase errors that are
really symptoms of an earlier step.

```
STEP 0  Can the printer print by itself?  -> if not: hardware
STEP 1  Is there a printer or COM port?   -> if not: driver
STEP 2  Python + libraries
STEP 3  config.json
STEP 4  HTTPS certificate
STEP 5  1-check-system.bat
STEP 6  Test print          <- the most important checkpoint
STEP 6b Size calibration    <- once only, 5 minutes
STEP 7  Connect Odoo
STEP 8  Automatic start
```

---

## Upgrading from an old version

For PCs already running bridge v2 to v5.

> **Before upgrading to v6, make sure `allowed_origins` in `config.json` already
> contains your Odoo address.** Since v6, an empty list means **every**
> print request is refused (before: everything was accepted, including from any
> website). After upgrading, also do the
> [CA replacement](#9d-replace-the-old-ca-required-for-installations-before-v6). **There is no need to repeat
the installation from the start.** Certificates, `config.json` and the autostart are still used.

1. **Stop the bridge.** Close its window, or Task Scheduler → right-click
   its task → **End**.
2. **Replace `odoo_epos_bridge.py`** with the new file. Leave the other files in the folder
   alone.
3. **Copy `6b-calibrate.bat`** into the same folder.
4. **Do not run `2-make-config.bat`.** That file overwrites `config.json`
   with the default settings, and your entries are lost. It is not needed: new settings
   that are not in `config.json` yet use their default values automatically.
5. Do [STEP 6b](#step-6b-receipt-size-calibration).
6. Run the bridge again as usual.

Until the calibration is filled in, the v5 print size is **exactly the same as v2**. The only
difference you notice right away: one-way printing is on, so receipts print more
slowly but more sharply. Safe to swap at any time.

### What changed since v2

| Version | Change |
|---|---|
| v3 | The command `--calibrate`. The receipt is widened to the full print area (centred automatically) and its length is corrected for the printer's dot density |
| v3 | Black-and-white uses a fixed threshold (`threshold_black`), sharper for text than the v2 dithering |
| v3 | The log records the estimated physical size of every receipt |
| v4 | White space above and below the receipt is removed, replaced by `room_upper_mm` / `room_lower_mm` |
| v4 | Option `cut_snug`: the paper advances exactly to the knife, without a blank tail |
| v5 | One-way printing (`printout_one_direction`) while printing the receipt image: no ghosting |
| v7 | A stop printing button/command (the printer buffer is cleared); the black threshold is limited to 240 |
| v8 | **Text mode**: receipts from the DmPOS module are printed with the printer's built-in font — as sharp as the old cashier program. `column_text`, `--test-text` |
| v6 | **Security**: an empty `allowed_origins` = refuse everything; limits on image size and number of commands; XML with a DOCTYPE is refused; a silent connection no longer freezes the server; the new CA is only valid for local addresses (`--replace-ca`); `allowed_clients` for LAN mode |

---

## STEP 0 — Test the printer by itself

Needs no computer, data cable or driver. Answers one question:
is the printer itself healthy?

1. **Switch off** the printer
2. **Hold** the paper feed button
3. While holding it, **switch on** the printer
4. **Release** it once it starts printing

| Result | Meaning |
|---|---|
| A configuration sheet comes out | Printer, ribbon and paper are healthy. Continue with STEP 1. |
| Nothing comes out | **Stop.** Check the ERC-38 ribbon, the paper, the cover, the power cable. |

Keep the sheet — it shows the exact model, the interface type and the baud rate.

---

## STEP 1 — Driver and port

The most time-consuming step. The key:

> Windows must have a driver for the printer's interface board. Before that,
> there is no port to use — and no way to force one.

### 1a. Check Device Manager

`Win + X` → **Device Manager**. Unplug the printer's data cable, see what
disappears. Plug it in again, see what appears.

| What you see | Meaning | Action |
|---|---|---|
| **Other devices → EPSON UB-U03II** with a yellow exclamation mark | No driver yet | Continue with 1b |
| **Universal Serial Bus controllers → EPSON USB Controller** | The USB driver is there, but there may not be a port yet | Continue with 1b |
| **Ports (COM & LPT) → ...(COM3)** | The port is ready | Note its number, go to STEP 2 |
| **Printers → EPSON TM-...** | The queue is ready | Go to STEP 2 |
| Nothing changes | Windows does not see the printer | Change the USB cable, try another port |

> **UB-U03II is Epson's USB interface board** in the TM-U220 and TM-T88.

### 1b. Download the driver from the right site

The old site `download.epson-biz.com` **has been closed since 16 June 2024**.
Its replacement:

```
https://epson.sn
```

Search for **TM-U220**, go to the download section. Get two packages:

| Package | Function | Required? |
|---|---|---|
| **Advanced Printer Driver (APD)** | Driver + printer queue | Yes |
| **TM Virtual Port Driver** | Creates a virtual COM port | If the APD alone is not enough |

**Choose the operating system manually** from the dropdown. Epson's automatic detection
often fails, and the file list does not appear until an OS is chosen — the page
looks empty although the files are there.

> Do not use DriverGuide, DriverScape, Solvusoft or similar aggregators.
> Epson provides it for free.

### 1c. Install the APD

During installation, watch for the window **Register, Change and Delete Printer**:

1. Leave the default configuration
2. Click **Save Settings**
3. The printer name appears in the list **Select Printer**
4. The PrintReg dialog offers a test print — click **Yes**

**Step 2 is what creates the printer queue.** If it is skipped, the APD only
installs the driver without a printer, and `--list-printers` stays empty.

Restart the computer.

### 1d. If there is still no port: TM Virtual Port Driver

Install the package, then open the **EPSON TM Virtual Port Assignment Tool**.

If the Start Menu search does not find it, search directly:

```
dir "C:\Program Files (x86)\EPSON" /s /b | findstr /i "virtual port assign"
```

Epson utilities are often not indexed by Windows search.

In the tool: choose a COM number, open the menu **Port Setting**, assign it to
the printer device, save through the menu **File**.

The correct result looks like this:

```
COM3   EPSON COM Emulation USB Port (COM3)   0000008d   ESDPRT001
```

There is a name, and Port ID and Assign Port are filled in, **without a yellow exclamation mark**.

If the number you chose has an exclamation mark (already claimed by another device),
use a higher number — COM5, COM6, COM7 rarely conflict.

### 1e. Decide which route to use

```
cd C:\epos-bridge
python odoo_epos_bridge.py --list-printers
python odoo_epos_bridge.py --list-ports
```

| Result | Backend |
|---|---|
| A name such as `EPSON TM-U220 Receipt` appears | `win32raw` |
| A COM port appears | `serial` |
| Both | Choose `serial`, it has fewer layers |
| Both empty but the Port Assignment Tool shows a COM | **Still use `serial`** — see the note below |

> **Important:** some Epson virtual ports are not seen by pyserial although they
> work normally. The program also reads the Windows registry to cover this,
> but if the list stays empty while the Port Assignment Tool shows a
> port with a Port ID filled in — just enter its number in the config and test
> print right away. An empty list is not proof that the port does not exist.

---

## STEP 2 — Python and libraries

1. Download Python from https://www.python.org/downloads/
2. **Tick "Add python.exe to PATH"** on the first screen of the installer
3. **Install Now**
4. Create the folder `C:\epos-bridge`, copy **all files** of the package into it
5. Right-click `0-install-libraries.bat` → **Run as administrator**

### About the yellow warnings

Lines `WARNING: The script ... is not on PATH` may be **ignored** — they are
about built-in commands of the libraries that we do not use.

What matters: `Successfully installed ...` at the bottom.
What must not be ignored: the word **ERROR**.

### If the zip was extracted nested

Check with `dir`. If there is a folder `epos-bridge` inside
`C:\epos-bridge`, move its content out. Or:

```
dir /s /b *.py
```

This command shows the full path of every `.py` file there is.

---

## STEP 3 — Fill in config.json

Click `2-make-config.bat`, then open `config.json` with Notepad.

### Choose the backend from the result of STEP 1e

**COM port (most common for a USB TM-U220B):**

```json
"backend": "serial",
"serial_device": "COM3",
"serial_baudrate": 9600,
```

Leave `printer_name` empty — it is not used with this backend.

**Windows printer queue:**

```json
"backend": "win32raw",
"printer_name": "EPSON TM-U220 Receipt",
```

Copy the name **exactly**, including spaces and upper/lower case.

**LAN printer:**

```json
"backend": "network",
"printer_host": "192.168.1.100",
"printer_port": 9100,
```

`printer_host` may be IPv4, IPv6 or a host name; `printer_timeout` = the connect
timeout in seconds (default 10).

**Other routes (the bridge in DmPOS 1.8):** `win32gdi` (a Windows printer through its
driver, image receipts only, no cash drawer), `file` (the parallel port `LPT1` in
`file_device`), and `cups` (Linux/macOS, the queue name in `printer_name`). A COM
port can also be set with `serial_bytesize`, `serial_parity`, `serial_stopbits`,
`serial_flow` (`dsrdtr` default, `rtscts`, `xonxoff`, `none`), and
`serial_write_timeout`. Keys that are not in `config.json` yet use their default
values; every route is explained at the start of `connection.py`.

### Fill in the Odoo address — required since v6

```json
"allowed_origins": ["https://ExampleCompany.odoo.com"],
```

Copy it from the browser address bar while the POS is open: only `https://` and the
domain name, without `/odoo/...` after it. If left empty, **every
print request is refused** and the log shows:

```
REFUSED: allowed_origins is still EMPTY, so every request is refused.
If 'https://ExampleCompany.odoo.com' is your Odoo address, add it to allowed_origins.
```

The address in that message can be copied directly.

### Match the way Odoo is opened

| Odoo is opened through | Setting |
|---|---|
| `https://` | `"use_tls": true,` and `"listen_port": 443,` |
| `http://` | `"use_tls": false,` and `"listen_port": 80,` |

### Choose the mode: local or LAN

| | Local mode (default) | LAN mode |
|---|---|---|
| `listen_host` | `"127.0.0.1"` | `"0.0.0.0"` |
| Entered in Odoo | `127.0.0.1` | The LAN IP, e.g. `192.168.1.50` |
| POS opened on | The same PC as the printer | Any PC on the LAN |
| DHCP reservation | **Not needed** | Strongly recommended |
| Visible from the network | No | Yes |

**Local mode is the default and almost always the right choice** when every
cashier has their own PC and printer. It is immune to IP changes and not
open to the network.

Use LAN mode only when the POS must be opened from another device — for example
a cashier tablet that prints to a printer on another PC, or a kitchen printer that
receives orders from several POS.

The program tells you which address to enter. Run
`1-check-system.bat` and look at the line **enter in Odoo's ePos Printer field**.

### Other adjustments

| Situation | Change it to |
|---|---|
| TM-U220**D** (no automatic cutter) | `"cut_enabled": false,` |
| The cash drawer does not open | `"cashdraw_pin": 5,` |
| The printout is cut off on the right | `"scale_percent": 80,` |
| Random characters with the serial backend | `"serial_baudrate": 38400,` |
| Port 443 is used by another program | `"listen_port": 8443,` then enter `192.168.1.50:8443` in Odoo |

### Size and image settings (v3–v4)

All already have the right default values. The only required entries are the two
calibration numbers, in STEP 6b.

| Setting | Default | Function |
|---|---|---|
| `calibration_width_mm` | `0` | The measured width of the calibration box. `0` = not calibrated yet |
| `calibration_height_mm` | `0` | The measured height of the calibration box |
| `content_full_width` | `true` | The receipt is widened to the full print area (only after calibration) |
| `threshold_black` | `160` | 1–254. Raise it if characters are thin/broken, lower it if they clump |
| `dither` | `false` | `true` = the v2 way (speckles). Usually worse for text |
| `trim_white` | `true` | Remove white rows above & below the receipt (needs calibration) |
| `room_upper_mm` | `1` | Blank space above the receipt content after trimming |
| `room_lower_mm` | `1` | Blank space below the receipt content after trimming |
| `cut_snug` | `false` | `true` = advance exactly to the knife, then cut. See [cutting](#receipt-size-blank-space-and-cutting) |
| `printout_one_direction` | `true` | Print the receipt image one-way. Sharper, slower. See [sharpness](#print-sharpness) |

Decimals in `config.json` use a **point**: `63.4`, not `63,4`.

### Do not change these three lines

```json
"image_impl": "bitImageColumn",
"high_density_vertical": false,
"profile": "TM-U220B",
```

The TM-U220B does not support the `GS v 0` command Odoo usually uses. These three
lines force the `ESC *` command instead. Changing them
produces random characters.

### Commas

Every line ends with a comma **except** the last line before `}`. If it is
wrong, the program gives its line number.

---

## STEP 4 — HTTPS certificate

**Skip it if your Odoo is `http://`.**

The program creates its own certificate. **You do not need mkcert or
any download.**

Right-click `5-make-certificate.bat` → **Run as administrator**.

The program creates a local certificate authority valid for **25 years**, creates
the server certificate, and installs the CA into the Windows Trusted Root.

**This is the only step that needs Administrator rights, and only once.**
After this the program renews its certificate by itself forever without
your help.

> **It must be as Administrator.** Without it the CA installation step fails and
> the browser keeps refusing. The program tells you if this happens.

**For other cashier computers:** copy `ca.pem` there, double-click it →
**Install Certificate** → **Local Machine** → **Place all certificates in
the following store** → **Trusted Root Certification Authorities**.

---

## STEP 5 — System check

Click `1-check-system.bat`. This is your main tool.

It checks Python, every library, the config content, the presence of the printer or
port, the IP address, the availability of the network port, and the certificate — then
shows a numbered list of what needs fixing.

Healthy output:

```
[  OK   ] python-escpos
[  OK   ] config.json   readable, valid format
[  OK   ] size calibration   6.31 x 2.83 dots/mm
[  OK   ] image mode   ESC * + LDV, suitable for TM-U220
[  OK   ] IP of this computer   192.168.1.50
[  OK   ] port 443   free
[  OK   ] certificate   covers 192.168.1.50
[  OK   ] CA in Trusted Root   installed
```

A line `[ CHECK ]` on `serial_device` may be ignored if the Port Assignment
Tool shows that port — see the note in STEP 1e.

A line `[ CHECK ] size calibration   not yet` is normal before STEP 6b is done.

---

## STEP 6 — Test print

Click `6-test-printer.bat`.

**First close the EPSON TM Virtual Port Assignment Tool.** A serial port can only
be held by one program at a time.

| Result | Fix |
|---|---|
| Prints a box "TEST PRINT OK", the drawer opens | Continue with STEP 7 |
| Printed, cut off on the right | `scale_percent` to 80 |
| Random characters | Check `image_impl` and `high_density_vertical`; if serial, try baud 38400 |
| Printing works, the drawer does not move | `cashdraw_pin` to 5 |
| `could not open port` | Close the Port Assignment Tool; or the port really does not exist yet |
| No reaction | Wrong printer name / port, repeat STEP 1e |

**This is the most important checkpoint.** If the printer does not print
by itself yet, involving Odoo only adds confusing variables.

---

## STEP 6b — Receipt size calibration

**Once per printer, about five minutes.** Without this step receipts still
print, but at the wrong size: narrow, squeezed to the left, and much longer
than the design.

### Why it is needed

Odoo sends the receipt as an image. A dot-matrix printer prints images with
**different horizontal and vertical dot densities**. Bridge v2 printed
1 pixel = 1 dot in both directions, so the size was off. A real example from
the shop: a receipt designed at 234mm came out at 336mm and only half the paper wide.

Calibration measures your printer's real density, and the bridge then uses it to
turn the Odoo image into dots at the correct physical size.

### Steps

1. Double-click `6b-calibrate.bat`. The printer prints a box.
2. Measure that box with a ruler, **from the outer edge of the line to the outer edge of the
   line**:
   - **Width** (left to right)
   - **Height** (top to bottom)
3. Open `config.json` with Notepad, fill in both numbers in mm:
   ```json
   "calibration_width_mm": 63.4,
   "calibration_height_mm": 70.6,
   ```
   (The numbers above are only an example. Use your own measurements.)
4. Restart the bridge. The log now shows:
   ```
   Calibration  : 6.31 x 2.83 dots/mm, print area 63.4 mm
                  "Print area width" of the small receipt layout in Odoo must be 63.4 mm
   ```

**Box width = the printer's print area width.** The printer cannot print up to
the edge of the paper, so this number is smaller than the paper width. If you use
the receipt layout module, enter the same number in **Print area width** in Odoo
(Settings → Point of Sale → Bills & Receipts → **Set up the small receipt layout**).
If they differ, the whole receipt prints
slightly larger or smaller than the design.

After calibration, every printed receipt records its estimated size in the
log:

```
White rows removed: 58 at the top, 12 at the bottom
Image -> 400x590 dots, estimated physical size 63.4 x 208.3 mm
```

### When to calibrate again

| Event | Calibrate again? |
|---|---|
| Changing the printer, even of the same model | Yes |
| Changing `print_width_dots`, `profile` or `high_density_*` | Yes |
| Changing the ribbon or the paper | No |
| Moving to another PC, same printer | No — just copy the numbers |

---

## STEP 7 — Connect to Odoo

### 7a. Run the server

Click `7-execute.bat`:

```
Odoo ePOS Bridge ready.
Listening    : https://127.0.0.1:443
Backend      : serial
Print width  : 400 dots (100%), profile TM-U220B
Calibration  : 6.31 x 2.83 dots/mm, print area 63.4 mm
               "Print area width" of the small receipt layout in Odoo must be 63.4 mm
Mode         : local (this PC only, immune to IP changes)
Enter in Odoo's ePos Printer field : 127.0.0.1
```

**Leave this window open.** Closing it stops printing.

### 7b. Test from the browser

Open the bridge address in the browser of the cashier computer:

- Local mode: `https://127.0.0.1`
- LAN mode: `https://192.168.1.50` (your own IP)

The page "Odoo ePOS Bridge is running" must appear **without a red warning**.

If there is still a certificate warning, STEP 4 did not succeed. Fix it first
— Odoo is certain to fail as long as this is a problem.

### 7c. Set up Odoo

1. **Point of Sale → Configuration → Settings**, choose your POS
2. Section **Connected Devices**:
   - Enable **ePos Printer**
   - Enter the address: `127.0.0.1` (local mode) or the LAN IP (LAN mode)
   - **Switch off the IoT Box** if it was enabled before
3. **Save**
4. Close the open POS session, open it again
5. Make a transaction, print

Watch the server window: every print request shows as a line
`POST /cgi-bin/epos/service.cgi ...`.

---

## STEP 8 — Automatic start

There are three ways. **Start with Method C** — the simplest and the least
troublesome.

### Method C — the Startup folder (recommended, without Task Scheduler)

Double-click `9-install-autostart.bat`.

Done. The bridge runs automatically every time you sign in, in a window
that is **minimised right away** in the taskbar and can be opened at any time.

This script also shows the full path of `python.exe` on your computer —
useful if you later still want to use Task Scheduler.

To undo it: press `Win + R`, type `shell:startup`, delete the shortcut
**Odoo ePOS Bridge**.

Its weakness: the bridge only runs after someone signs in. For cashiers whose
computer always signs in automatically, this is not a problem.

---

The next two methods use Task Scheduler.

| | Method C — Startup | Method A — hidden | Method B — minimised |
|---|---|---|---|
| Needs Task Scheduler | No | Yes | Yes |
| Window in the taskbar | Minimised | None | Minimised |
| Starts when | Sign-in | The computer starts | Sign-in |
| Python PATH problems | None | **Often** | Rarely |
| The cashier can close it by accident | Yes | No | Yes |

**Method A is more reliable** because the bridge already runs before anyone signs in, and
there is no window that can be closed by accident. Its activity can still be
viewed at any time through `8-view-log.bat`.

### Method A — hidden (recommended)

1. Start → **Task Scheduler**
2. Right panel → **Create Task** (not Basic Task)
3. Tab **General**:
   - Name: `Odoo ePOS Bridge`
   - Choose **Run whether user is logged on or not**
   - Tick **Hidden**
4. Tab **Triggers** → **New** → **At startup** → OK
5. Tab **Actions** → **New**:
   - Program/script: the **full path** to `python.exe`, see the warning
     below
   - Add arguments: `odoo_epos_bridge.py`
   - Start in: `C:\epos-bridge`
6. Tab **Settings**: tick **If the task fails, restart every** → 1 minute
7. OK, enter the Windows password
8. Restart, test print from Odoo

> **The most common cause of failure on Windows 11.** In the mode "Run whether
> user is logged on or not", the task runs in a **non-interactive session**:
> its working directory becomes `C:\Windows\System32` and the environment variables
> of the user profile are missing.
>
> A Python installed per user adds itself to the **user's** PATH,
> not the system PATH. As a result the word `python` is not found, the task
> "runs" and then ends immediately without doing anything — exactly as if
> nothing happened.
>
> **Fix:** run `where python`, copy its full path, and use
> that in the Program/script field. Or run `9-install-autostart.bat`, which
> shows it for you.
>
> **Proven in the field:** replacing the word `python` with its full path
> is enough. There is no need to add a delay to the trigger, and no need to
> tick "Run with highest privileges".

**If it still fails, capture the error message.** Change the Action to:

```
Program/script:   cmd.exe
Add arguments:    /c "C:\...\python.exe" odoo_epos_bridge.py >> task-output.log 2>&1
Start in:         C:\epos-bridge
```

The file `task-output.log` will contain the real reason for the failure.

Also turn on **Enable All Tasks History** in the right panel of Task Scheduler,
then check the **History** tab. The meaning of common codes:

| Code | Meaning |
|---|---|
| `0x0` | Success |
| `0x1` | The program that was run failed itself, not Task Scheduler |
| `0x41301` | Running |
| `0x41303` | Never triggered yet |

**Also check the Conditions tab.** These three options are on by default and often
get in the way:

- Start the task only if the computer is on AC power
- Stop if the computer switches to battery power
- Start only if the following network connection is available

Switch all three off. A bridge in local mode does not need the network at all.

> **Do not** tick "Run with highest privileges". The bridge does not need
> Administrator rights to run — only creating the certificate does, and
> that was done in STEP 4. A normal user is safer.

To see its activity at any time, double-click `8-view-log.bat`.
That window shows the log live, and closing it does not stop the
bridge.

To stop the bridge: Task Scheduler → right-click its task → **End**.

### Method B — minimised, can still be opened

The same as Method A, with three differences:

- Tab **General**: choose **Run only when user is logged on**, do not tick
  Hidden
- Tab **Triggers**: choose **At log on**, not At startup
- Tab **Actions**:
  - Program/script: `cmd.exe`
  - Add arguments: `/c start "Odoo ePOS Bridge" /min python odoo_epos_bridge.py`
  - Start in: `C:\epos-bridge`

The window appears already minimised in the taskbar. Click
it to open it, minimise it again to hide it.

You can also use `7b-execute-minimize.bat` to run it
by hand the same way, without Task Scheduler.

**Two consequences to be aware of:**

- The bridge only runs after the cashier signs in. If the computer is on but
  nobody has signed in yet, the POS cannot print.
- The cashier can close its window by accident, and printing stops at
  once. Consider still ticking **If the task fails, restart
  every 1 minute** so it comes back by itself.

There is a short flash of a black window when the task starts. That is normal —
`cmd.exe` closes itself after starting the minimised window.

---

## Receipt size, blank space and cutting

### Receipt length

The receipt length is set by the **design in Odoo**, not by the bridge or
Windows. The bridge only makes sure its physical size matches the design (after
calibration). The paper settings in Windows, the paper forms in Print Server Properties,
and the browser print dialog are **not used at all** on this route — Odoo
sends the receipt directly to the bridge, not to Windows.

### Blank space above and below

There are three sources, and only two can be removed:

| Source | Can it be removed? | How |
|---|---|---|
| Padding and wrappers in the Odoo image | Yes | Automatically by `trim_white` |
| A blank tail after the footer | Yes | `cut_snug` (see below) |
| **The distance from the print head to the cutter** | **No** | Mechanical |

`trim_white` removes all white rows above and below the image, then
adds exactly `room_upper_mm` and `room_lower_mm`. The log records it:

```
White rows removed: 58 at the top, 12 at the bottom
```

**The head-to-cutter distance cannot be removed by software.** After the paper
is cut, the paper edge is at the knife position, while the print head is a few mm
below it. The next receipt can only start printing from the head position.
Every printer with an automatic cutter has this distance. If after
`trim_white` there is still space above the title, that is the distance.

### Cutting: `cut_snug`

The default cut command of the `python-escpos` library **advances the paper 6 lines
first**, then cuts. That is what makes the blank tail below the footer.

`"cut_snug": true` sends the ESC/POS command `GS V 66 0`: "advance exactly to
the knife position, then cut". The blank tail is gone.

**Not verified on the TM-U220B yet**, so its default is `false`. Test it once:

| Result | Action |
|---|---|
| Cut, short bottom tail | Keep `true` |
| Not cut at all | Set it back to `false` |
| The last line is cut too | Set it back to `false` |

TM-U220**D** (no cutter): `cut_snug` has no effect; what applies is
`cut_enabled: false`.

### Print sharpness

The TM-U220B is a 9-pin dot-matrix printer. Its print head moves back and forth,
and by default prints in **both directions** to be fast. For the printer's built-in text
that is not a problem, but a receipt from Odoo is an **image** printed
in layers. Layers printed from the left and from the right never fall
in exactly the same position, so characters look ghosted and blurry.

Epson's official ESC/POS reference for the image command `ESC *` gives
the way out: the one-way print mode (`ESC U`) lines up the top and bottom of
the image. The TM-U220 is listed as a printer that supports that command.

Since v5, the bridge switches one-way mode on exactly before the receipt image and
switches it off again afterwards:

```
ESC U 1  ->  receipt image (ESC *)  ->  ESC U 0  ->  cut paper
```

This byte order has been tested with the `python-escpos` fake printer.
**Its effect on paper has not been verified on the shop's TM-U220B yet.**

| Compare | Action |
|---|---|
| Sharper, the speed is still acceptable | Keep `"printout_one_direction": true` |
| No difference | May be switched off to be faster |
| Too slow for busy hours | `"printout_one_direction": false` |

Other ways to add sharpness are on the side of the receipt layout module (bold,
font size) — see the module guide, section *Print sharpness*. A 9-pin printer
still has a physical limit: small characters will never be as sharp as on a thermal printer.

---

## Receipt layout module (optional)

The Odoo module `dm_receipt` (free, in the *Odoo 19 Free Modules* repository) changes the receipt layout
to the ExampleCompany format: a letterhead from the Header field, an item table (ID / Name / Qty /
Price @ / Total; KD_BRG / NM_BRG / KTS / HARGA @ / JUMLAH for users whose language is Indonesian), payment details, the transaction date and print
date to the second, the cashier name, and a footer.

| File | Content |
|---|---|
| `dm_receipt` | The module: zip the folder, then import it through Apps → Import Module |
| `DM-RECEIPT-GUIDE.md` / `.html` (this folder) | The installation guide and all settings |

This module only changes the **layout**. The bridge does not know or care whether
that module is installed. The only link between the two: the print area width
in the module must equal `calibration_width_mm` in the bridge.

Since DmPOS 1.8, the layout of the `dm_receipt` module (including **Print area
width**) is set directly in Odoo: Settings → Point of Sale → Bills & Receipts →
**Small receipt layout** / **Large receipt layout**. The module zip does not need to be rebuilt
to change the layout, and the Receipt Layout tab in DmPOS was removed.

---

## Unplugged printer, PC sleep and power cuts

Three everyday events that can stop printing without a trace.
The program handles them by itself.

### A receipt will not be printed twice

Unplugging the USB cable and plugging it in again can cause the same receipt to be printed
again. There are two sources, and the program guards against both:

**A resend from Odoo.** The TM-U220 is slow. If Odoo times out
waiting for the answer, it may send the same request again. The program
recognises a receipt with exactly the same content that was **just printed successfully**,
and skips it:

```
SKIPPED: a receipt with identical content was just printed
(within the last 60 seconds). Treated as a resend, not a new receipt.
```

**Leftover data in the driver queue.** If the cable is unplugged in the middle of sending,
the remaining bytes may stay in the serial port queue and come out when the
port is opened again. The program clears that queue before writing a new
receipt.

Three things that are **not** blocked:

| | Reason |
|---|---|
| A receipt with different content | It really is a new receipt |
| The open-cash-drawer command | A cashier sometimes opens it twice on purpose |
| A receipt that **failed** before | It must be possible to try again |

Its settings:

```json
"duplicate_window_seconds": 60,
"purge_stale_buffer": true
```

**A consequence to be aware of:** if a cashier deliberately prints the exact same
receipt again within 60 seconds — for example because the paper jammed — the second
printout is skipped. Lower the number to 20 if that happens often in
your shop, or set `0` to switch this guard off completely.

### What happens when the printer is unplugged

| Event | What the program does |
|---|---|
| The printer is unplugged while the cashier prints | The receipt fails, is written to the log, **the server stays alive** |
| The printer is plugged in again | The next receipt succeeds at once, without a restart |
| The PC wakes from sleep, the COM port is not ready yet | Opening the printer is retried 3 times, 1.5 seconds apart |
| The server socket breaks after resume | The server rebuilds itself, up to 30 attempts |
| The printer is off / the cable is broken permanently | Every receipt fails with a clear message; it recovers automatically as soon as the printer is back |

The program also recognises when the PC has just woken from sleep — detected from
a jump of the wall clock — then checks the printer and its socket again, and
writes the result to the log.

### Settings

```json
"printer_open_retries": 3,
"printer_open_retry_delay": 1.5,
"resume_check_interval_seconds": 20,
"server_restart_attempts": 30
```

Raise `printer_open_retries` if the COM port on your computer needs more
time to come back after sleep.

### Windows settings you should change

The program cannot stop Windows from switching off its USB port. These two settings
should be switched off on the cashier PC:

**USB selective suspend.** Control Panel → Power Options → Change plan
settings → Change advanced power settings → **USB settings** → USB selective
suspend setting → **Disabled**.

Without this, Windows may cut power to an idle USB port, and the Epson virtual COM
port disappears with it.

**Permission to switch off the device.** Device Manager → find the EPSON USB Controller →
right-click → Properties → tab **Power Management** → untick **Allow
the computer to turn off this device to save power**.

If the cashier PC really does not need to sleep, the simplest: set Sleep to
**Never** in Power Options.

### When the PC goes off suddenly because of a power cut

The bridge comes back by itself when Windows starts, as long as the autostart has been
installed (STEP 8). No file is damaged — the certificates and config are only
read, not written while running.

What to check after the power comes back: the POS session in the browser may
need to be reopened, and the printer needs to be switched on again.

---

## Automatic certificate renewal

After the initial installation, **there is nothing more you need to do.**

| Component | Lifetime | Renewed by |
|---|---|---|
| `ca.pem` (the guarantor) | 25 years | Installed by hand once in STEP 4 |
| `cert.pem` (the server) | 825 days | **The program, automatically, forever** |

`cert.pem` is deliberately limited to 825 days because that is the number every
browser accepts without debate. But you do not need to think about it — the program
renews it by itself well before it expires, without Administrator rights, without a
restart, and without the cashier noticing anything.

### How it works

| When it is checked | What happens |
|---|---|
| Every time the program is run | The remaining lifetime and the address are checked |
| Every 12 hours while running | Checked again by a background watchdog |
| Remaining lifetime ≤ 30 days | The certificate is renewed |

As long as `ca-key.pem` is in the folder, renewal runs **silently**: without
Administrator rights, without reinstalling the CA, and the new certificate is loaded
right away into the running server **without a restart**. The cashier
sees nothing.

If `ca-key.pem` was removed, the program cannot renew by itself.
What happens instead: a large warning in the log and in
`1-check-system.bat`, starting **30 days before** the certificate expires —
enough time to handle it without an emergency.

```
CERTIFICATE NEEDS RENEWAL: 28 days left (threshold 30)
The CA key (ca-key.pem) was removed, so automatic
renewal is not possible.

Do this BEFORE it expires (28 days left):
  1. Delete ca.pem, cert.pem, key.pem in C:\epos-bridge
  2. Run --make-cert as Administrator
```

### And after 25 years, when the CA expires?

`ca.pem` is **not** renewed automatically. A new CA must be installed into the Windows Trusted
Root, and that needs Administrator rights — a program running as a
normal user cannot do it, and indeed should not be able to. If an ordinary program
could add a trusted CA by itself, that would be a security hole.

But the program watches the CA's lifetime too, not only the server certificate. About
**90 days before the CA expires**, silent renewal switches itself off and a
warning appears in the log and in `1-check-system.bat`:

```
[ CHECK ] CA validity   87 days left
[ CHECK ] automatic renewal   not possible - CA nearly expired, must be installed again
```

So it will not stop suddenly. What to do when that time comes:

1. Delete `ca.pem`, `ca-key.pem`, `cert.pem`, `key.pem`
2. Right-click `5-make-certificate.bat` → **Run as administrator**
3. Done — the new CA is valid for another 25 years

About two minutes per cashier PC, exactly the same as STEP 4.

### Other things that trigger creating a new CA

Much more likely to happen before 25 years, and all handled with
the same steps as above:

| Event | Action |
|---|---|
| Replacing the cashier computer | `5-make-certificate.bat` as Administrator on the new PC |
| Reinstalling Windows | The same |
| The folder `C:\epos-bridge` was deleted | The same |
| Moving from local mode to LAN mode | The same (the address on the certificate changes) |

### Settings

```json
"cert_renew_days_before": 30,
"cert_check_interval_hours": 12,
```

Raise `cert_renew_days_before` if you want an earlier warning.

### Checking at any time

```
python odoo_epos_bridge.py --doctor
```

Section 4 shows the remaining lifetime and the automatic renewal status:

```
[  OK   ] certificate   covers 127.0.0.1
[  OK   ] validity   824 days left
[  OK   ] automatic renewal   on
```

---

## Several cashier PCs on one LAN

When every cashier has their own PC and printer, this is the simplest way —
**no API, no DHCP reservation, not a single address that can go stale.**

### How it works

```
PC-1   Odoo POS (browser) ──> 127.0.0.1 ──> bridge PC-1 ──> printer 1
PC-2   Odoo POS (browser) ──> 127.0.0.1 ──> bridge PC-2 ──> printer 2
PC-3   Odoo POS (browser) ──> 127.0.0.1 ──> bridge PC-3 ──> printer 3
```

All POS in Odoo get the **same** value: `127.0.0.1`.

This causes no confusion, because `127.0.0.1` is not an address on the
network — it means "this computer itself". Every PC has its own `127.0.0.1`,
and its traffic never leaves the network
card. Your router and access points will never see it.

### Installation

On **every** PC, do exactly the same:

1. STEP 0 to 6 as usual
2. Make sure `"listen_host": "127.0.0.1"` is in `config.json` (this is the default)
3. Right-click `5-make-certificate.bat` → **Run as administrator**
4. In Odoo, for that POS, enter ePos Printer: `127.0.0.1`

Every PC has its own CA that is only trusted there. That is safer
than sharing one CA, and nothing needs to be copied between computers.

### What to understand

**The printer is determined by the PC, not by the POS.** If the cashier on PC-2
opens POS-1, the receipt still comes out of the PC-2 printer.

In cashier practice this is exactly what is wanted — the receipt comes out at the counter where
the cashier stands. But if you need a certain POS to always print to a certain printer
whatever the computer, local mode is not the right tool. For that,
use LAN mode with fixed IPs.

### What you no longer need

With local mode, these three things can be forgotten completely:

| | Reason |
|---|---|
| DHCP reservation | `127.0.0.1` never changes |
| `odoo_autoupdate` | There is no address to update |
| An API key on the cashier computer | No credentials are stored |

Just leave the `odoo_*` section in `config.json` empty and keep
`"odoo_autoupdate": false`.

---

## STEP 9 — Security

**Do this after printing from Odoo works.** Three steps, about five
minutes, and they close real risks.

### 9a. Check the origin list

Since v6 this step is already done in STEP 3 — without it Odoo cannot
print at all. Up to v5, an empty list meant **any website**
the cashier opened could make the printer print and **open the cash drawer**.

Make sure it only contains your Odoo address. The address Odoo uses is recorded in
`bridge.log`:

```
POST /cgi-bin/epos/service.cgi (28258 bytes) from 127.0.0.1, origin https://ExampleCompany.odoo.com
```

Content of `config.json`:

```json
"allowed_origins": ["https://ExampleCompany.odoo.com"],
"require_origin": true,
```

Restart the bridge. Requests from other addresses are now refused with code 403.

> The `Origin` header is set by the browser and **cannot be faked by a
> web page**. So this allow-list really blocks other sites,
> it does not just make it harder.

#### What about paths such as `/POS/1`?

They do not need to be written. **The Origin header never contains a path** — only
the scheme, host and port.

| The page the cashier opens | The Origin sent |
|---|---|
| `https://ExampleCompany.odoo.com/POS/1` | `https://ExampleCompany.odoo.com` |
| `https://ExampleCompany.odoo.com/odoo/point-of-sale` | `https://ExampleCompany.odoo.com` |
| `https://ExampleCompany.odoo.com/web#action=99` | `https://ExampleCompany.odoo.com` |

One domain line covers all your POS pages, however many there are.

If you already wrote a full address with a path, the program
cleans it up by itself and records it in the log. The following forms are all
accepted and give the same result:

```
"https://ExampleCompany.odoo.com/POS/1"
"https://ExampleCompany.odoo.com/"
"ExampleCompany.odoo.com"
"HTTPS://Perusahaan.Odoo.COM"
```

**The protection boundary is the domain, not the page.** Every page on
that domain can send print requests. For you that is fine — the whole
domain is your own Odoo. And it is not a limitation of the program: the origin
is the security boundary on the web, a path never is.

### 9b. The CA key — just keep it

**Recommendation: leave `ca-key.pem` where it is.**

That file is indeed dangerous if an attacker reads it — its holder can
issue trusted certificates for any site on that computer.
But the trade-off is this: an attacker who can already read files on the cashier
PC already controls that machine, and can do things far
worse than faking a certificate.

Meanwhile, this key is what makes the certificate renew automatically
forever. Deleting it trades a risk that is already lost (the PC is already hacked)
for a certain nuisance (manual work every two years, and the risk that the cashier
cannot print if the warning is missed).

If you still want to delete it:

```
python odoo_epos_bridge.py --delete-ca-key
```

The consequence: every ~2 years you must delete `ca.pem`, `cert.pem`,
`key.pem`, then run `5-make-certificate.bat` as Administrator —
and install the new CA on every cashier PC. The program warns 30 days
before, but a warning only helps if someone reads it.

A middle way if you are unsure: copy `ca-key.pem` to a flash drive as a backup,
**and leave the original on the PC**.

### 9c. Limit the cash drawer

Already on by default:

```json
"max_drawer_pulses_per_minute": 6,
```

This limits the damage if someone tries to open the drawer over and over.
Raise it if your cashiers are very busy, but do not set `0` (no limit).

### 9d. Habits the program cannot enforce

| Practice | Reason |
|---|---|
| Do not use the cashier PC for general browsing | Fewer chances of a malicious page opening there |
| Run the bridge as a normal user, not Administrator | COM port access does not need admin rights |
| Lock physical access to the cashier PC | The program cannot tell who is typing |

### 9d. Replace the old CA — required for installations before v6

The CA created by bridge v5 and older is installed in the Windows Trusted Root **without
constraints**, valid for 25 years. Anyone who gets `ca-key.pem` can
create fake certificates for **any** site — including internet banking
— and the browser on the cashier PC trusts them without a warning. This was
proven with Chromium: a fake site `bank.example` with a certificate from the
old CA opened normally; with the v6 CA it was refused (`ERR_CERT_INVALID`), while
the bridge was still reachable.

The v6 CA is limited (*name constraints*) to `localhost`, `*.local` and
local network IP addresses, with a validity of 10 years.

How to replace it, once, from Command Prompt **as Administrator**:

```
python odoo_epos_bridge.py --replace-ca
```

This command creates a new CA and certificate, installs the new CA, and removes the old
CA from Trusted Root. Then close **all** Chrome/Edge windows and open them
again. `--doctor` shows `CA constraints` with status `OK` when it worked.

Users of the DmPOS app: just press **Replace CA** in the Checks panel.

### 9e. LAN mode: limit the PCs allowed to print

Only applies when `listen_host` is `0.0.0.0`. The `Origin` header cannot
be faked by a web page, but it **can** be faked by another program
on the network. Limit the addresses of the cashier PCs allowed to send print jobs:

```json
"allowed_clients": ["192.168.1.20", "192.168.1.21"],
```

It can also be a whole network: `"192.168.1.0/24"`. Empty = every PC on the LAN.

### What the program already closes

| Defence | What it stops |
|---|---|
| `listen_host: 127.0.0.1` | All other devices on the LAN |
| Checking the client address | Non-loopback connections, layered with the one above |
| The `allowed_origins` allow-list — empty means refuse everything (v6) | Any website other than your Odoo |
| `allowed_clients` (LAN mode, v6) | Other PCs on the network that fake the `Origin` |
| A CA with *name constraints* (v6) | A stolen CA key used to fake internet sites |
| Limits on image size, number of images and number of commands (v6) | One fake request using up memory or paper |
| XML with DOCTYPE/ENTITY refused (v6) | XML entity attacks |
| TLS handshake in the connection thread, 10-second limit (v6) | One silent connection freezing the whole bridge |
| `require_origin` | Requests without an origin identity |
| 8 MB limit per request | Attempts to flood memory |
| Drawer opening limit per minute | Repeated misuse |
| TLS 1.2 minimum, modern ciphers | Downgrades and weak ciphers |
| Methods other than GET/POST/OPTIONS | Probing with PUT, DELETE, PATCH |
| 30-second timeout per connection | Hanging connections |
| Rotating log of at most 8 MB | A full disk after months |

### What still cannot be closed

**Other programs on that computer can still make it print and open the drawer.**
Unlike web pages, a local program is free to send any `Origin` header
it wants.

This cannot be fixed with code, because the ePOS protocol Odoo uses
carries no secret token we could check. The real mitigation is
operational: keep malware off the cashier PC. It is worth noting
that any program that can already run on that computer can usually
do far worse things than opening the cash drawer.

---

## Optional — Automatic IP update to Odoo

**Skip this section if you use local mode (`127.0.0.1`) or have already
fixed the IP through a DHCP reservation.** This section is only relevant for LAN mode
with a changing IP.

### What is automatic and what is not

| When the IP changes | Local mode | LAN mode |
|---|---|---|
| Something breaks | Nothing | Yes |
| The certificate is recreated | Not needed | Automatically |
| The IP is written to Odoo | Not needed | Only when `odoo_autoupdate: true` |

The default value of `odoo_autoupdate` is `false`. With that value, **you must
copy the new IP into Odoo by hand**.

### Enabling it

```json
"odoo_autoupdate": true,
"odoo_url": "https://ExampleCompany.odoo.com",
"odoo_db": "nama-database",
"odoo_username": "cashier-bot@ExampleCompany.com",
"odoo_apikey": "kunci-api-anda",
"odoo_pos_config_ids": [],
```

**`odoo_url` without `/odoo` at the end.** The XML-RPC endpoint is at the root of the
domain. The program cleans it up automatically, but it is better to get it right from
the start.

### An API key is not the database password

| | API key | Database password |
|---|---|---|
| Belongs to | One Odoo user | The whole instance |
| For | XML-RPC login | Creating/deleting databases |
| Where | My Profile → Account Security | `odoo.conf`, `admin_passwd` |
| If it leaks | The attacker becomes that user | **Every database can be deleted** |

What is needed is the **API key**. Never put the database password
in `config.json`.

How to create one: log in to Odoo → your name at the top right → **My Profile** → tab
**Account Security** → **New API Key**. Copy its value immediately, Odoo only
shows it once. If the button does not appear, first enable two-factor
authentication.

Create a **dedicated user** with minimal rights, do not use the admin account.

### Finding the database name

| Hosting | How |
|---|---|
| Odoo Online | The subdomain before `.odoo.com` |
| All | `https://your-address/web/database/manager` |
| All | Settings → scroll to the bottom of the page |

### Testing

```
python test-odoo.py
```

Tests step by step: the server is reachable, the login is accepted, read rights on `pos.config`,
then shows a table of all POS with their ePos Printer IP value.

To test write rights:

```
python test-odoo.py --write
```

This writes the IP value again with its own value, so the data does not change.

### Important notes

- **A POS session that is open keeps using the old IP.** It must be closed and
  opened again. This cannot be avoided.
- The API key is stored as plain text on the cashier computer.

---

## Troubleshooting

**The first step, always: `1-check-system.bat`.**

| Symptom | Cause | Fix |
|---|---|---|
| Odoo: "Connection to the printer failed", the server log is empty | The certificate is not trusted yet | Open `https://IP` in the cashier's browser. Is there a warning? Repeat STEP 4 as Administrator |
| The same, the certificate is clean | Wrong port | Odoo `https` needs 443, `http` needs 80 |
| The same, Chrome blocks local devices | Local Network Access permission | Click the padlock icon in the Odoo address bar, allow local network access |
| `Port 443 is already used by another program` | Conflict | `netstat -ano \| findstr :443` then `tasklist /fi "pid eq <PID>"`. Suspects: Odoo Virtual IoT, IIS, Skype |
| `could not open port 'COM3'` | The port is held by another program | Close the EPSON TM Virtual Port Assignment Tool |
| `--list-ports` is empty but the Port Assignment Tool shows a COM | A virtual port pyserial cannot see | Ignore the list, enter its number in the config and test print |
| `Printing with Serial requires pyserial` | A missing library | `pip install pyserial` |
| `Backend win32raw needs pywin32` | A missing library | `pip install pywin32` |
| `CERTIFICATE_VERIFY_FAILED` with `test-odoo.py` | Python cannot validate the Odoo certificate | `pip install --upgrade certifi`; switch off the antivirus HTTPS scanning; confirm the cause with `python test-odoo.py --ignore-ssl` |
| `can't open file ... No such file or directory` | A nested zip, or hidden extensions | `dir /s /b *.py`; switch on File name extensions in File Explorer |
| Printouts of random characters | Not the ESC * mode | Check `image_impl`, `high_density_vertical`; serial: try baud 38400 |
| The printout is cut off on the right | Too wide | `scale_percent`: 90, 80, 75 |
| Printing is very slow | Normal for the TM-U220 | See [Limitations](#limitations) |
| `config.json is damaged at line N` | Commas | Fix it, or `2-make-config.bat` |
| It stops working after a few days | The IP changed | Move to local mode, or see the autoupdate section |
| Receipts print on another PC's printer | The POS was opened on the wrong PC | Normal behaviour of local mode — the printer follows the PC |
| `CA validity` has < 90 days left | The CA is near the end of its 25-year life | Delete `ca.pem`, `ca-key.pem`, `cert.pem`, `key.pem`, then `5-make-certificate.bat` as Administrator |
| Log: `CERTIFICATE NEEDS RENEWAL` | Nearly expired, the CA key was removed | Follow the two steps in that message; there are still ~30 days |
| The browser refuses `https://127.0.0.1` | The CA is not installed on that PC yet | Run `5-make-certificate.bat` as Administrator on that PC |
| Odoo fails to print after STEP 9a | Wrong origin in `allowed_origins` | See the line `origin ...` in `bridge.log`, copy it exactly including `https://` |
| Odoo stopped printing after the upgrade to v6, log: `REFUSED: allowed_origins is still EMPTY` | Since v6 an empty list = refuse everything | Copy the address from that log message into `allowed_origins` |
| `--doctor`: `CA constraints ... NOT CONSTRAINED` | A CA from a version before v6 | [9d](#9d-replace-the-old-ca-required-for-installations-before-v6) |
| Log: `image size ... outside sensible limits` | A request not from Odoo, or Odoo sent a damaged image | Check the origin on the line before |
| Log: `Cash drawer pulse REFUSED` | The per-minute limit was reached | Raise `max_drawer_pulses_per_minute` |
| Receipts are narrow, squeezed to the left and too long | Not calibrated yet | [STEP 6b](#step-6b-receipt-size-calibration) |
| Log: `NOT calibrated yet` | The same | The same |
| The receipt size is slightly larger/smaller than the design | **Print area width** in the module ≠ `calibration_width_mm` | Make them equal |
| There is still blank space above the title | The distance from the print head to the knife | Mechanical, cannot be removed. See [blank space](#receipt-size-blank-space-and-cutting) |
| A long blank tail below the receipt | The default cut advances 6 lines first | Try `"cut_snug": true` |
| Thin or broken characters | The threshold is too low | Raise `threshold_black` (e.g. 180) |
| Clumped characters | The threshold is too high | Lower `threshold_black` (e.g. 140) |
| Windows paper form settings have no effect | They are not used at all | Odoo prints through the bridge, not through Windows |
| Ghosted or blurry characters | The print head prints two-way | Make sure `"printout_one_direction": true` (v5 default). See [sharpness](#print-sharpness) |
| Printing is slower after updating to v5 | The effect of one-way printing | Normal. Switch off `printout_one_direction` if it is too slow |

If you are still stuck, open `bridge.log`. To see exactly what Odoo
sends, set `"log_raw_requests": true` — `last_request.xml` will contain the
last request.

---

## Common misunderstandings

**The Ports dialog in Windows does not detect anything.** It only assigns.
Ticking COM1 means "when printing, send it to COM1" — it does not mean COM1
exists.

**LPT1–LPT3 and COM1–COM4 always appear** in that dialog on every Windows
PC, whether or not the hardware exists. Modern computers almost never
have a parallel port.

**The port `nul:` is a waste bin.** All data sent there is thrown away. OneNote
uses it because it does not print on paper. A printer pointed
there makes Windows report "success" while the printer stays silent.

**The port `USB001` only appears once Windows recognises a USB printer.**
Its absence is a driver symptom, not a port symptom.

**The `serial` backend does not need a printer name.** It bypasses the Windows queue
completely. A Printers & scanners list that only holds "Microsoft Print to PDF"
is normal for this route.

**The `serial` backend still needs the address in the ePos Printer field.** That is route 1,
which connects Odoo to the program. `serial_device` only sets route 2.

**The Odoo server does not send to the printer.** The browser on the cashier PC
sends it. The server only hands over the address. That is why `127.0.0.1`
never ends up at another PC even though all POS have the same value.

**`127.0.0.1` is not an address on the network.** Packets to it never leave
their computer. Being on one LAN, one access point or one switch
changes nothing.

**The `win32raw` backend is safe even with the Epson driver.** The program sends the data
as RAW, so the spooler passes it on as is. Version 4 Windows drivers
(XPS based) silently throw RAW data away; for such drivers the bridge
automatically uses the data type XPS_PASS.

---

## Command list

| Command | Function |
|---|---|
| `python odoo_epos_bridge.py` | Run the server |
| `... --doctor` | Check the whole system |
| `... --make-config` | Recreate config.json |
| `... --list-printers` | Windows printer queues |
| `... --list-ports` | COM ports (pyserial + registry) |
| `... --list-usb` | Detected USB devices |
| `... --search-printers` | Search printers on all routes: COM, Windows, network 9100, LPT, CUPS |
| `... --printer-status` | Read the receipt printer status without printing |
| `... --make-cert` | Create the HTTPS certificate |
| `... --selftest` | Test print + open the cash drawer |
| `... --calibrate` | Print the size calibration box |
| `... --delete-ca-key` | Delete `ca-key.pem` once the certificate exists |
| `... --replace-ca` | Replace an old unconstrained CA with a v6 CA (Administrator) |
| `... --test-text` | Print the text mode ruler to count `column_text` |
| `python test-odoo.py` | Test the Odoo API (read) |
| `python test-odoo.py --write` | Test the Odoo API (read + write) |
| `python test-odoo.py --ignore-ssl` | Diagnose certificate problems |

---

## Limitations

**Speed.** Odoo always sends the receipt as an image, not as text. The TM-U220
is a 9-pin impact dot-matrix printer — printing images on this kind of machine
is slow, an estimated 15 to 40 seconds per receipt. One-way printing (the v5
default) adds to that time; switch off `printout_one_direction` if speed matters more
than sharpness. This is a property of the hardware,
not a program error. Lowering `scale_percent` speeds it up at the
cost of sharpness. Thermal printers such as the TM-m30 are much faster
for the same reason.

**Already running in the field** on an Epson TM-U220B through the Epson virtual COM
port, with Odoo 19 Enterprise on Odoo Online.

**The v3–v4 features were tested with synthetic images, not all with a real printer.**
The size calculation (a 240×884 pixel receipt → 400×663 dots → 63.4 × 234 mm with
the example calibration numbers), the trimming of white rows (the first ink falls 1.06 mm
from the top edge), and the survival of 1-pixel lines after shrinking all
passed the automatic tests. What is certainly right for your printer is only known
after STEP 6b. **`cut_snug` has not been verified on the TM-U220B** — see
[cutting](#receipt-size-blank-space-and-cutting). Neither has **the effect
of `printout_one_direction` on paper**; what has been tested so far is the byte order sent.

**Local mode removes the whole problem of changing IPs**, and is
the default configuration since this version.

**The Odoo API part has been verified in the field** — connection, login, reading
and writing `pos.config` all passed on a real Odoo Online database.

**Never open this port to the internet.** The program is designed for
the shop's local network only.

**Risk summary after STEP 9 is done:**

| Risk | Closed by the program? |
|---|---|
| Other devices on the LAN | **Yes** — `listen_host` + checking the client address |
| Websites telling it to print / open the drawer | **Yes** — `allowed_origins` |
| Requests without an origin identity | **Yes** — `require_origin` |
| Data floods / hanging connections | **Yes** — 8 MB limit, 30-second timeout |
| The drawer opened over and over | **Yes** — per-minute limit |
| Old TLS versions | **Yes** — TLS 1.2 minimum |
| Expired certificates | **Yes** — automatic renewal |
| A disk full of logs | **Yes** — rotating log |
| Other programs on the same PC | **No** — see STEP 9 |

The last line is not an oversight. The ePOS protocol Odoo uses carries
no secret token, so there is nothing to check to tell
Odoo apart from another local program. An attacker who can already run code on
the cashier PC already controls that machine.

**Not an official Odoo product.** Odoo offers no support for this
approach. If Odoo ever changes the `pos_epson_printer` module, the program needs
to be adjusted.

**Odoo 19 is confirmed in the field**: the ePos Printer field still accepts
an IP address (`127.0.0.1`), and receipts print through the bridge. For Odoo 20 and
later, check that field again before upgrading.
