# DmPOS User Guide

DmPOS is a Windows app of ExampleCompany with **one job**:
connecting Odoo to printers. The same app is used on two kinds of PC:

| PC | What DmPOS prints there | Guide sections |
|---|---|---|
| **Cashier PC** | POS receipts to an Epson TM-U220B on a COM port (replacing the IoT Box) | 1 – 10 |
| **Admin PC** | Invoices and delivery notes to an Epson LX-310 dot matrix printer, with the printer's built-in font | [11](#11-invoices-and-delivery-notes-on-the-dot-matrix-printer-admin-pc) |
| **Admin PC** | Purchase Order / RFQ / vendor bill PDFs straight to a laser / inkjet printer | [12](#12-laser-printer-purchase-document-pdfs) |

One PC can do both if needed. Printing PDFs from Odoo still works
as usual on any PC.

**App name.** Since 1.10.0 DmPOS shows the name **DmPOS - Odoo
Printer Bridge** (window title: *denyz427's Odoo Printer Bridge*) in its window, the Start Menu,
the Desktop, Apps & features, and the name of its program file (`DmPOS - Odoo Printer
Bridge.exe`). Its folders are still named DmPOS (`C:\Program Files\DmPOS`,
`%APPDATA%\DmPOS`), so this guide still calls it DmPOS. In quotes of on-screen text,
**…** stands for that app name.

App version: 1.12.1

**What is new in 1.12.1:** when a module sends a dot-matrix receipt without column titles, DmPOS now prints the
English titles ID, Name, Qty, Price @ and Total (before: KD_BRG, NM_BRG, KTS, HARGA @ and JUMLAH). The current modules always
send their own titles, so their printouts do not change. Nothing else changed: the modules that work with 1.12.0 work with 1.12.1.

**What is new in 1.12.0:** the data that Odoo sends to DmPOS, and DmPOS's answers, now use English names
(for example `title`, `page`, `style` instead of `judul`, `halaman`, `gaya`). Printouts do not change. Update the
Odoo modules at the same time: `dm_receipt` 21.9.0, `dm_invoice_do_format` 3.80.0 and
`dm_sales_report_per_brand` 3.34.2 or later. With an older module version (or these module versions with an older
DmPOS) text receipts are printed as pictures instead, dot-matrix printing stops with an error and laser printing opens the browser print dialog.

**What is new in 1.11.1:** the libraries inside DmPOS were updated to close security holes
announced since 1.11.0: Pillow 13.0.0 (logo image processing), cryptography 50.0.2 (the DmPOS
HTTPS certificates) and certifi 2026.10.23 (the list of trusted certificates). Usage and printouts
do not change. The screens of DmPOS are now in English (tabs **Status**, **Odoo & Security**,
**Small Receipts**, **Large Printer**, **Laser & Inkjet Printer**); this guide uses those names, also
in the history notes below. The Start Menu shortcut of this guide is now **User Guide** ….

**What is new in 1.11.0:**

- **Two Windows users on one PC** (switching users without signing out, or Remote
  Desktop). The second user used to get only the message *"DmPOS is already running"*,
  although there was no DmPOS window on their screen. Now the second user's DmPOS
  opens a small *waiting* window: printing from Odoo is still served by the first
  user's DmPOS, and the second user's DmPOS **takes over automatically** when
  the first one is closed (or its user signs out). So that the other user's browser
  trusts the connection, install the certificate **for all Windows users** (tab
  Odoo & Security, section HTTPS certificate) in every account that runs
  DmPOS.

**What is new in 1.10.0:**

- The on-screen name **DmPOS - Odoo Printer Bridge** (formerly *DmPOS Odoo
  Printer Bridge*). Shortcuts with the old name are replaced when updating.
- Its program file now has the same name as the app, `DmPOS - Odoo Printer
  Bridge.exe` (formerly `DmPOS.exe`, which is removed when updating). Shortcuts and autostart
  are redirected automatically. Icons you pinned to the taskbar yourself from the old version must be
  pinned again. With Mode `0.0.0.0` (also from other PCs), Windows Firewall may
  ask for permission once more: choose **Allow**.
- **Enable large receipt printing on this PC** and **Enable the laser printer on this PC**
  are ticked by default. Every printout from Odoo still goes to its own printer. As long as
  no printer is chosen, that route is not in use: Checks marks it **–**
  (not a problem), Save still works, and PDFs are printed through the browser as usual.
  PCs installed since 1.9.0 keep their own settings.
- Closing DmPOS or pressing **Reload** while there are unsaved settings
  asks **Save** / **Don't Save** / **Cancel**, like Microsoft Office
  (see [7](#7-daily-use)). **Reload** also restarts the bridge when
  `config.json` changed (e.g. changed in Notepad), so that change is used right away.
- The **Allow** button in the Checks panel was removed for security: one click on **Yes** could
  let a foreign site print and open the cash drawer. The Odoo address is now always typed
  or pasted by the user in tab **Odoo & Security** ([3](#3-tab-status)).
- **Cash drawer per printer**: the tick **Open the cash drawer through this printer** in tab **Small
  Receipts** (ticked by default, the same as before) and tab **Large Printer** (not ticked by
  default, only for large ESC/POS printers that have a drawer socket). See
  [6b](#6b-large-receipt-per-pos-invoice-format-dot-matrix), part Cash drawer.
- **Receipts that are not printed again are reported to Odoo**: a receipt identical to one
  that was just printed is still not printed twice, but the cashier now sees the message
  **Receipt not printed again** with the seconds left (needs `dm_receipt` 19.0.21.4).
- **A DmPOS port other than 443** also for invoices, delivery notes and purchase document
  PDFs: fill in **DmPOS Address** in Odoo, **Settings → Sales → Document Letterhead**
  (`dm_invoice_do_format` 3.60; default `https://127.0.0.1`).
- The mouse wheel over a choice (e.g. **Connection type**) or a number box (**Black
  threshold**, **Characters per line**) no longer changes the content; the tab scrolls. The content
  is still changed by clicking (the list or the number box arrows) or by typing.
- **Laser & Inkjet Printer**: parts of a PDF page that would fall on the edge the
  printer cannot print are shifted just enough (and only shrunk when larger than the
  printable area). Pages that already fit are still printed at 100% as before.

**What is new in 1.9.1:**

- The on-screen name **DmPOS Odoo Printer Bridge**, window title *denyz427's Odoo
  Printer Bridge* (see **App name** above). Old shortcuts named
  *DmPOS* are replaced when updating. Settings, certificates and autostart do not change.
- The tabs Small Printer, Large Printer and Laser Printer became Small Receipts,
  Large Printer and Laser & Inkjet Printer.
- **Enable small receipt printing on this PC** (formerly *This PC prints POS receipts*) is only
  for small receipts. Large POS receipts, invoices and delivery notes only need **Enable
  large receipt printing on this PC** (formerly *Enable large printer printing on this PC*). If
  both are ticked, every printout from Odoo goes to its own printer automatically
  ([6b](#6b-large-receipt-per-pos-invoice-format-dot-matrix)).
- Tabs whose content is shorter than the window (e.g. **Laser & Inkjet Printer**) no
  longer slide down and leave blank space at the top when the mouse wheel is turned.
- **Search printers automatically…**: the buttons **Use for small receipts** / **Use for large
  printer** (formerly *Use for POS receipts* / *Use for dot matrix*).

**What is new in 1.9.0:**

- New tabs: the order **Status, Odoo & Security, Small Printer, Large Printer,
  Laser Printer**. *Small Printer* = the old Printer tab (POS receipts, roll paper),
  *Large Printer* = the old Large Printer tab (invoices, delivery notes, large receipts,
  continuous form). Existing settings do not change.
- Every print setting says **applies to: text / image / both**.
  The print direction can be chosen for text and images on both printers; the default is text
  **two-way** and images **one-way** (the text data stays exactly the same as
  1.8.1).
- **Letterhead logo** from Odoo (modules `dm_invoice_do_format` 3.48, `dm_receipt`):
  printed on the large printer and on small receipts. Odoo first asks whether DmPOS
  can print it; an old DmPOS still prints as usual without a logo.
- Large printer: **printer language** Epson ESC/P (default), IBM Proprinter, or
  plain text (any printer), and the print head type 9 / 24 pins for the logo
  ([11k](#11k-printer-language-print-direction-and-letterhead-logo)).
- New connections for both printers: **IPP**, **LPR** and **Direct USB**
  (without a Windows queue). The large printer can also go **through the Windows driver**.
- Tab **Laser Printer**: purchase document PDFs from Odoo straight to any laser /
  inkjet printer installed in Windows, or through IPP
  ([section 12](#12-laser-printer-purchase-document-pdfs)).
- Small printer: a list of **printer models** (python-escpos profiles) and the button
  **Test settings**. Large printer: the test page shows the settings in use
  and a test logo.
- No more new temporary folder in `%TEMP%` every time DmPOS opens (the printer profile
  cache is now one file in the data folder, removed on uninstall).

**What is new in 1.8.1:**

- Tab **Large Printer**: the option **Print text one-way** (not ticked by default) for
  dot matrix printers whose line starts are not straight. Without the tick, the data
  sent to the printer is exactly the same as 1.8.0
  ([11j](#11j-dot-matrix-problems)).

**What is new in 1.8.0:**

- **The receipt layout is set in Odoo**, no longer in this app. The **Receipt
  Layout** tab and the `dm_receipt.zip` maker were removed; DmPOS only prints. See
  [section 6a](#6a-the-receipt-layout-is-set-in-odoo), including the warning for PCs
  that still use an old DmPOS.
- **Wider printer connections**: COM port (also Bluetooth), Windows printer,
  Windows printer through driver, network printer (IPv4, IPv6, host name), LPT
  parallel port, and CUPS. The buttons **Search printers automatically…** and **Check printer
  status** (see [section 4](#4-tab-small-receipts)).
- **Dot matrix** printers can also go through a COM port, LPT or the network, they no longer
  have to go through a Windows queue ([section 11d](#11d-setting-up-dmpos-on-the-admin-pc)).
- HTTPS certificates created by 1.8.0 contain the Subject/Authority Key Identifier
  (RFC 5280), so they also pass the strict checks of Python 3.13 and newer.
  Certificates already installed are still used.
- The other Odoo modules (`dm_sales_report_per_brand`, `dm_pos_stock`,
  `dm_invoice_do_format`) are still imported separately, as before.

---

## Contents

- [1. Installing DmPOS](#1-installing-dmpos)
- [2. First setup](#2-first-setup)
- [3. Tab Status](#3-tab-status)
- [4. Tab Small Receipts](#4-tab-small-receipts)
- [5. Tab Odoo & Security](#5-tab-odoo-security)
- [6. Odoo modules](#6-odoo-modules)
- [7. Daily use](#7-daily-use)
- [8. Updating and removing DmPOS](#8-updating-and-removing-dmpos)
- [9. Security and long-term resilience](#9-security-and-long-term-resilience)
- [10. When something goes wrong](#10-when-something-goes-wrong)
- [11. Invoices and delivery notes on the dot matrix printer (admin PC)](#11-invoices-and-delivery-notes-on-the-dot-matrix-printer-admin-pc)
- [12. Laser printer (purchase document PDFs)](#12-laser-printer-purchase-document-pdfs)

---

## 1. Installing DmPOS

What the cashier PC needs:

- Windows 10 or 11, 64-bit.
- The **EPSON TM Virtual Port Driver**, with the TM-U220B printer on COM3
  (already on the shop's cashier PC).
- The installer file, for example `DmPOS-Setup-1.10.0.0.exe`, with its SHA-256 fingerprint (see 1a step 2).
- **No Python needed.**

### 1a. Installing

1. Copy `DmPOS-Setup-1.10.0.0.exe` to the cashier PC (for example to the Desktop).
2. **Check that it is genuine** (recommended, 1 minute). Open Command Prompt and type
   (adjust the file location):
   ```
   certutil -hashfile "%USERPROFILE%\Desktop\DmPOS-Setup-1.10.0.0.exe" SHA256
   ```
   The string of letters and digits shown must be **exactly the same** as the SHA-256 fingerprint
   written down when the installer was built. If it differs, the file is damaged or has been
   changed: **do not install it**, ask for a new file.
3. Double-click the installer file.
4. If **Windows protected your PC** appears: click **More info → Run anyway**.
   It appears because the installer is not signed with a paid certificate;
   its content is safe.
5. The **User Account Control** window appears → click **Yes**.
6. The installation wizard:
    1. **Select Destination Location**: leave `C:\Program Files\DmPOS` → **Next**.
    2. **Select Additional Tasks**: tick **Create a desktop shortcut** if
      you want an icon on the Desktop → **Next**.
    3. **Ready to Install** → **Install**.
    4. The last page: leave **Launch …** ticked → **Finish**.
7. DmPOS opens. Continue with [section 2](#2-first-setup).

Once installed, DmPOS can be opened from **Start Menu → …**. This guide is also
in **Start Menu → User Guide …**.

### 1b. If this PC used the copy-the-folder version of DmPOS

For example the old DmPOS is in `C:\DmPOS`.

1. Close the old DmPOS: the × button → **Yes**.
2. Install with the installer as in 1a. All settings, the calibration and the certificates
   stay in use, because they are stored in `%APPDATA%\DmPOS`, not in the program
   folder.
3. If the installer shows the message *"The … autostart on this PC still points to an
   old copy"*: in the new DmPOS, tab **Status**, **untick**
   **Run … automatically when Windows starts**, then **tick it again**. The autostart now points to the new version.
4. Delete the old folder `C:\DmPOS` and its old shortcut on the Desktop.

### 1c. If this PC used the old Python bridge (black window)

1. Close the black window of the old bridge.
2. Tab **Odoo & Security → Import from the old bridge folder…** → choose the folder that
   contains the old `config.json`.
3. Tab **Status**: if *"The OLD bridge autostart (Python) is still
   installed"* appears, press **Remove old autostart**.
4. The **Checks** panel will ask for **Replace CA**. Press it, approve the Windows confirmation
   and the UAC window, then close all Chrome/Edge windows and open them again.

---

## 2. First setup

Follow the **Checks** panel in tab **Status**. Every line marked **!**
has a button that takes you to where it is fixed. The recommended order:

1. **Printer.** Tab **Small Receipts**: **Connection type** *COM port / serial /
   Bluetooth*, **COM port** `COM3`, **Printer model / profile** `TM-U220B` (the defaults are already
   right for the shop). If the port differs, press **Refresh** or **Search printers
   automatically…** (see [4b](#4b-search-printers-automatically)), then **Save**.
2. **Odoo address.** Tab **Odoo & Security → Odoo addresses allowed to print**.
   The initial value on a new installation: `https://ExampleCompany-testing.odoo.com,
   https://ExampleCompany.odoo.com`. Several addresses are separated by **commas (,)** or **semicolons
   (;)**; the address the POS on this PC opens must be in the list. Press
   **Save**. As long as the list is empty, every print request is refused.
3. **Certificate.** Tab **Odoo & Security → Create & install certificate**. Windows
   shows a **Security Warning** → **Yes**. Then **close all Chrome/Edge
   windows** and open them again.
4. **Test print.** Tab **Small Receipts → Test print**. The printer must print.
5. **Text mode.** Tab **Small Receipts → Test text mode**, then fill in **Characters per line**
   and **Characters per line (large size)** from its printout (see
   [4e](#4e-filling-in-characters-per-line-once)).
6. **In Odoo.** Point of Sale → Configuration → Point of Sale → the printer section
   → the field **ePos Printer**: enter the address shown in tab **Status** (usually
   `127.0.0.1`). The **Copy** button in tab Status copies that address.
7. **Browser permission.** When the POS prints for the first time, Chrome/Edge may ask
   about access to the local network or devices. Press **Allow**.
8. **Automatic start.** Tab **Status** → tick **Run … automatically when
   Windows starts**.

Once every Checks line is marked ✔ (or **–** for printers not used on this PC), DmPOS
is ready.

---

## 3. Tab Status

| Part | Function |
|---|---|
| The large text at the top | **● Bridge running** or stopped |
| **Start** / **Stop** | Starts/stops the bridge |
| **■ Stop Printing** (red) | The emergency button: stops all printing, including what piles up in the Windows queues |
| ePos Printer address + **Copy** | What to enter in the ePos Printer field in Odoo |
| **Run … automatically when Windows starts** | The app opens by itself (minimised) when the PC starts |
| **Start the bridge automatically when the app opens** | Leave it ticked |
| The **Checks** panel | A list of things that must be in order. ✔ = good; ! = needs action, it has a button; – = not in use yet (large / laser printer not chosen yet), not a problem |
| **Open data folder** / **Open log file** | The folder `%APPDATA%\DmPOS` and the bridge's work log |
| **Log** | The latest events |

If a print request was refused, the Checks panel shows the address
it came from (*Refused: print request from …*). If that is the shop's Odoo, copy its address
from the address bar of the Odoo browser, paste (or type) it in tab **Odoo & Security** →
**Odoo addresses allowed to print** → **Save**. Any other address means a site
tried to use the printer: do not add it. There is deliberately no button to
allow it with one click.

---

## 4. Tab Small Receipts

Small POS receipts, roll paper (e.g. Epson TM-U220).

| Part | Content |
|---|---|
| **Enable small receipt printing on this PC** | Tick it if this PC prints small receipts, or opens the cash drawer through the small receipt printer. Large POS receipts, invoices and delivery notes only need the tick in tab **Large Printer** ([6b](#6b-large-receipt-per-pos-invoice-format-dot-matrix), [11d](#11d-setting-up-dmpos-on-the-admin-pc)). If both are ticked, every printout from Odoo goes to its own printer automatically |
| **Open the cash drawer through this printer** | Ticked by default (since 1.10). A cash drawer plugged into the small receipt printer opens when Odoo asks for it (cash payment, cash in / out). Needs the tick above. Not ticked: **Test print** does not open the drawer either |
| **Receipt printer connection** | **Search printers automatically…** ([4b](#4b-search-printers-automatically)), **Check printer status** ([4c](#4c-check-printer-status)), **Connection type** (default: *COM port / serial / Bluetooth*) and the fields for that type ([4a](#4a-connection-type)). **Refresh** reads the list of ports and printers again |
| **Paper and print result** | **Printer model / profile** (the list of models from python-escpos; TM-U220B for the TM-U220), **Print images one-way** (default; applies to images, also the receipt logo), **Print text one-way** (off by default; applies to text), **Black threshold** (150–190 recommended, at most 240), top/bottom space |
| **Text mode (the printer's built-in font)** | Characters per line, characters per line (large size), font. **Test text mode**, **Reset printer** |
| **Size calibration** | For images and the receipt logo. Once per printer. **Print calibration box**, **Copy width for Odoo** |
| Bottom buttons | **Save**, **Test print**, **Test settings** (a test logo in the image direction, text in the text direction), **System check** |

### 4a. Connection type

Choose it in **Connection type**, then fill in the fields that type uses. Other fields
are ignored.

| Connection type | For | Fields to fill in |
|---|---|---|
| **COM port / serial / Bluetooth** (default) | The TM-U220B through the EPSON TM Virtual Port (usually COM3), a serial or USB-serial cable, a Bluetooth printer (the outgoing COM port *Standard Serial over Bluetooth link*) | **COM port**. **COM port settings**: Baud, Data bits, Parity, Stop bits (default 9600, 8, N, 1). **Flow control** (default DSR/DTR) |
| **Windows printer (RAW)** | Printers registered in Windows: USB, a shared printer `\\SERVER\Printer`, a network printer already added in Windows | **Windows / CUPS printer**: the name exactly as in Printers & scanners |
| **Windows printer through driver (image)** | Printers that do not understand ESC/POS (office printers, labels, PDF) | **Windows / CUPS printer**, **Receipt width (through driver, mm)**. See [4d](#4d-printer-through-driver-image) |
| **Network printer (IP / host name, port 9100)** | A printer with a network card, directly without Windows | **Network printer**: IP (IPv4 or IPv6) or host name, **Port** (usually 9100), **Timeout (seconds)** (default 10, 1–120 allowed) |
| **LPT parallel port / device file** | A printer on a parallel cable | **Parallel port / file**: `LPT1` (Linux: `/dev/usb/lp0`) |
| **CUPS queue (Linux/macOS)** | DmPOS run from source on Linux/macOS | **Windows / CUPS printer**: the CUPS queue name. Sent as is through `lp -o raw` |
| **IPP / IPPS** (since 1.9) | A network printer or print server that accepts IPP (port 631) | **IPP address**, e.g. `ipp://192.168.1.50/ipp/print` (also `ipps://`) |
| **LPR / LPD** (since 1.9) | An older printer or print server (port 515) | The address in **Network printer**, **LPR queue** (e.g. `lp`, `raw`, `PASSTHRU`) and port |
| **Direct USB (Windows USB printer driver)** (since 1.9) | A USB printer already installed in Windows, sent without a print queue | **Direct USB**: choose the device (button **Refresh**) |
| **Direct USB (libusb)** | Rarely needed; needs the WinUSB driver | `usb_vendor_id` and `usb_product_id` in `config.json` |
| **No printer (test)** | Trying it out without a printer | — |

- **Save** refuses when a field for the chosen type is still empty
  (*"… is still empty for this connection type"*).
- **Flow control**: if characters go missing or random on long receipts with a real serial
  printer, try **RTS/CTS** or **XON/XOFF**. Epson virtual port: leave the
  default.
- **Windows printer (RAW)** with a version 4 Windows driver (XPS based)
  silently throws RAW data away. DmPOS recognises such drivers and
  automatically sends the data as **XPS_PASS**.
- If the port is not ready yet (for example the PC just woke from sleep), DmPOS tries
  to open it again a few times before printing. A stuck serial printer
  or a dead network printer does not hold up the bridge: there is a time limit.

### 4b. Search printers automatically

1. Tab **Small Receipts → Search printers automatically…**. The search window opens and
   starts searching right away, for at most about 8 seconds. What it looks for: COM ports
   (including Bluetooth and Epson virtual ports), Windows printers and shared
   printers on servers, network printers, LPT ports, CUPS queues, and Epson USB
   devices.
2. Two options at the top, both ticked (after changing them, press
   **Search again**):
    - **Ask COM ports for their status (prints nothing)**: every COM port
      is asked for its status at several baud rates. Ports that answer as a printer
      move to the top, and their baud rate is filled in too.
    - **Scan the local network (ports 9100-9102)**: tries ports 9100–9102 on
      this PC's local network. The connection is only opened and then closed, without
      sending data.
3. The result list: **Connection type**, **Address / name**, **Description** (for example
   *answers as an ESC/POS printer at 9600 baud*, *shared printer on a
   server*, *OFFLINE according to Windows*, *in use by another program*). Top
   = most likely.
4. Choose one line, then **Use for small receipts** (fills in tab Small Receipts and
   ticks **Enable small receipt printing on this PC**) or **Use for large
   printer** (fills in tab Large Printer and ticks **Enable large receipt printing on this
   PC**; only for Windows RAW printers, COM ports, network, LPT or
   CUPS).
5. The inputs are not saved yet: press **Save**, then **Test print** (dot matrix:
   **Print test page**).

### 4c. Check printer status

The button **Check printer status** reads the state of the receipt printer **without
printing**, using the inputs currently shown (no need to save first):

| Connection type | What is shown |
|---|---|
| COM port, network, USB | Connected or not. An ESC/POS printer that answers status commands: online/offline, cover open, paper out or nearly out, error. Some printers do not answer; that is normal, make sure with **Test print** |
| Windows printer (RAW / through driver) | Whether the queue exists, its driver and port, the Windows status (ready, offline, paper out, …), the number of jobs in the queue, the data type (RAW or XPS_PASS). USB printers often stay "ready" even when switched off |
| Parallel port / file | Only whether the port exists; the status cannot be read |
| CUPS | The queue state according to `lpstat` |

### 4d. Printer through driver (image)

For **Windows printer through driver (image)**:

- Receipts are printed as an **image** through the Windows driver, as wide as **Receipt width
  (through driver, mm)** in the middle of the paper. `0` = the calibrated width, or
  72 mm (80 mm paper) if not calibrated yet.
- **Text mode is not possible.** DmPOS refuses text receipts and the Odoo module automatically
  prints the same receipt as an image. To make it faster, choose **Print
  mode: Image** in Odoo ([6a](#6a-the-receipt-layout-is-set-in-odoo)).
- **The cash drawer cannot be opened** through this route (the drawer command is an
  ESC/POS command); the event is written to the log. Connect the drawer to an ESC/POS printer.
- **Test text mode**, **Reset printer** and **Print calibration box** do not
  apply (*"Does not apply to a printer through its driver (win32gdi)"*). Use
  **Test print**.

### 4e. Filling in characters per line (once)

1. Press **Test text mode**. The printer prints the blocks **FONT BUILT-IN** (the printer's own font),
   **FONT A** and **FONT B**, each with lines of dots ending in a number
   (`>28` … `>48`).
2. In block **BUILT-IN**, find the last line that is still whole on one line.
   Its number → fill in **Characters per line** (the shop's TM-U220: 40).
3. In block **A**, the same way → fill in **Characters per line (large
   size)** (the shop's TM-U220: 33).
4. **Font**: choose **built-in** (the printer's own font). **Save**.

**The printer prints random characters and does not stop:** tab Status → **■ Stop
Printing**, then tab Small Receipts → **Reset printer**. If
`RESET OK - ready` is printed, the printer is back to normal.

### 4f. Image mode calibration

Only when using image mode:

1. **Print calibration box**.
2. Measure the box with a ruler, from outer edge to outer edge.
3. Fill in **Box width (mm)** and **Box height (mm)**, then **Save**.
4. Press **Copy width for Odoo**: its width (for example `63.4mm`) is copied.
5. In Odoo: **Settings → Point of Sale → Bills & Receipts → Set up the small receipt
   layout → Print area width**: paste it, then **Apply**. The module does not need to
   be imported again.

### 4g. Network printer from another PC or server

The **Windows / CUPS printer** list in tab Small Receipts and tab Large Printer holds
every printer this PC can use, just like the Word print dialog: local
printers, network printers that were already added (for example
`\\DMKASIR\EPSON LX-310 ESC/P`), and, after the **Refresh** button, printers
**shared** on known servers even if not added on this PC
yet. A printer on another server can be typed directly, for example
`\\PC-NAME\Printer Name`, then **Save** and **Test print**. A network printer
can only be used as long as the PC/server that owns it is on and shares that printer.

---

## 5. Tab Odoo & Security

| Part | Content |
|---|---|
| **Odoo addresses allowed to print** | One or more Odoo addresses of the shop, separated by commas or semicolons. Other sites are refused |
| **Bridge server** | Mode (default `127.0.0.1` = this PC only) and port. **HTTPS is required** for Odoo Online. A port other than 443: add `:port` in the POS field **ePos Printer** and in Odoo **Settings → Sales → Document Letterhead → DmPOS Address** (e.g. `https://127.0.0.1:8443`; `dm_invoice_do_format` 3.60) |
| **HTTPS certificate** | **Create & install certificate**; **Replace CA…** when the Checks panel asks for it |
| **Moving from the old bridge (Python)** | **Import from the old bridge folder…** |
| **Advanced** | **Open config.json** for advanced settings, then **Reload** (unsaved inputs are asked about first: **Save** / **Don't Save** / **Cancel**; the bridge is restarted if `config.json` changed) |

After changing anything in this tab, press **Save**.

---

## 6. Odoo modules

DmPOS only receives print commands from Odoo and forwards them to the printer.
Without any of the modules below, it prints Odoo's standard POS receipt (a picture)
and opens the cash drawer. The receipt layout, PDF reports and the stock on product
cards are handled by **Odoo modules** that are imported separately from this app:

| Module (name in Apps) | Its relation to DmPOS |
|---|---|
| POS Receipt Layout (`dm_receipt`) | Lays out the small and large receipts. **Its layout is set in Odoo** ([6a](#6a-the-receipt-layout-is-set-in-odoo)). In **text mode**, the module sends the receipt content to DmPOS and DmPOS prints it with the printer's font |
| Sales Report per Brand (`dm_sales_report_per_brand`) | Its PDF reports are downloaded by the browser and printed through Windows. Its payment-detail slip from the POS can be sent to DmPOS and printed in text mode |
| POS Stock on Product Card (`dm_pos_stock`) | None |
| Invoice Dot Matrix & PDF (`dm_invoice_do_format`) | The invoice/delivery note PDF format **and** the buttons **Print / Dot Matrix Preview**. The whole dot matrix layout is in this module (see [section 11](#11-invoices-and-delivery-notes-on-the-dot-matrix-printer-admin-pc)) |

- After changing **Characters per line** in tab Small Receipts, nothing needs
  changing in Odoo: DmPOS uses that number when printing.
- After an image mode **calibration**, press **Copy width for Odoo** in tab
  Small Receipts and paste it into **Print area width** in Odoo
  ([4f](#4f-image-mode-calibration)).

### 6a. The receipt layout is set in Odoo

Since DmPOS 1.8.0, the **Receipt Layout** tab and the `dm_receipt.zip` maker are no
longer in this app. All receipt layout settings are in Odoo, per POS.

**Once only, for all PCs:** import the new `dm_receipt.zip` (the version
that matches this DmPOS: see the table in the DmPOS README). The module is the folder `dm_receipt` of the repository *Odoo 19 Free Modules*: make the zip from
that folder as its README describes, or download it from the Odoo Apps store. DmPOS itself no longer makes it.

1. The bug icon (developer mode) → **Become Superuser**.
2. **Apps → Import Module** → choose `dm_receipt.zip` (do **not** tick *Force
   init*) → **Import**.
3. The bug icon → **Regenerate Assets**.
4. Log out, log in, close all POS tabs, open the POS again.

**Setting up the layout:**

1. In Odoo, **Settings → Point of Sale**, choose the POS at the top, then
   the section **Bills & Receipts**:
    - **Small receipt layout** (below **Basic Receipt**) → **Set up the small
      receipt layout**.
    - **Large receipt layout** (below **Large receipt (dot matrix)**) → **Set up the
      large receipt layout**.
2. The dialog holds all settings. Small receipt: **Print mode** (Text or Image),
   **Number on the receipt**, **Show tax details (VAT)**, **Payment method
   names on the receipt**, **Item table columns**, then groups 1–12 following
   the order of the receipt from top to bottom. Large receipt: customer details, the right letterhead,
   the item table columns, the totals, and the signature columns.
3. **Preview** shows the result, including a simulation of the **Dot
   matrix** printout: the small receipt as an image or as text, each also as
   dots as they come out of the receipt printer; the large receipt as LX-310 dots
   on continuous form or as plain text.
   **Restore defaults** fills in all default values again.
4. **Apply to:** choose **Only this POS** or **All POS**, then
   **Apply**. Before **Apply** is pressed, nothing is saved.
5. Reload the cashier screens that are open.

- **The letterhead and footer** are always taken from the **Header** and **Footer** of that
  POS (section Bills & Receipts). The old option *Write in this app* no longer
  exists.
- Changing the layout does **not need** a module re-import.
- Settings that were changed in the old Receipt Layout tab **do not carry over**. The new
  module starts from ExampleCompany's default receipt layout; set it again in the dialog if
  needed.
- The details of every setting are in `docs/DM-RECEIPT-GUIDE.html`.

> **Warning for PCs that still use an old DmPOS.** PCs with DmPOS
> 1.7.3 can still print with the new `dm_receipt` module, because DmPOS
> only prints. But do **not** use the tab **Receipt Layout → Make
> dm_receipt.zip** in the old DmPOS any more to make and import a zip. That old-style
> module **replaces** the new module without a warning from Odoo: its layout
> goes back to the old version, the buttons **Set up the small / large receipt layout** disappear, and
> the saved settings are not used (but not deleted). Update all PCs
> to 1.8.0. If it happened anyway, import the new `dm_receipt.zip` again: all settings
> come back as before.

### 6b. Large receipt per POS (invoice format, dot matrix)

Every POS can choose the **small receipt** (receipt printer, as usual) or the **large
receipt**: the layout and paper are **exactly the same** as the dot matrix invoice of the module
`dm_invoice_do_format` (continuous form 9.5 x 5.5 inch, 12 characters per inch,
96 characters per line), printed on a dot matrix printer (for example an Epson LX-310).

**Choosing it:** in Odoo, **Settings → Point of Sale**, choose the POS at the top,
then in **Bills & Receipts** tick **Large receipt (dot
matrix)** → **Save**. Close and reopen that POS session. This option appears
after `dm_receipt.zip` is imported ([6a](#6a-the-receipt-layout-is-set-in-odoo)).

**Requirements on that POS PC:** the POS field **ePos Printer** holds the DmPOS address, and
the dot matrix printer is set up in the DmPOS **Large Printer** tab (tick **Enable
large receipt printing on this PC**, a successful test print). The tick **Enable small receipt
printing on this PC** is not needed to print large receipts, but it is still
needed if the cash drawer is plugged into the small receipt printer (see Cash drawer
below). A PC that also prints small receipts (another POS) ticks both: every
printout from Odoo goes to its own printer automatically, also when they arrive at the same time.

**Large receipt content** (default layout; can be changed through **Set up the large
receipt layout**):

| Part | Content |
|---|---|
| Letterhead, left column | The **Header** of the POS configuration (first line bold). If the header is empty: the company name |
| Letterhead, middle column | **Customer**: name and address. **Not printed at all** when the transaction has no customer. An address contact without a name uses its parent's name |
| Letterhead, right column | **RECEIPT NO.**, "No. &lt;number&gt;", the invoice number if any (option **Print Invoice No. when there is an invoice**), then Date, Due Date/Terms (if any), Cashier |
| Date | The transaction date |
| Due Date, Terms | **Only** when paid on credit (payment method Akun Pelanggan) **and** its invoice has a due date |
| Cashier | The name of the cashier who served (replaces Sales) |
| Table | No, Code, Product, Qty, UoM, Price, Disc%, Amount |
| Closing (last page) | The amount in words across the paper, then 5 signature columns (Prepared By … Received By) with **TOTAL DISC.** (only when there is a discount) and **TOTAL** on the right. List Price (+VAT), Tax base and VAT can be switched on (TOTAL DISC. can be switched off) in **Set up the large receipt layout** |
| Page bottom | The **Footer** of the POS configuration (replaces "invoice number Page 1/1"), one line higher than the invoice (bottom margin 2 lines) so it stays away from the perforation |

The **Reference** field is not printed. If there are many items and the receipt is longer than one
page, every page holds the header, the receipt number, the customer, the table titles and the
footer, with "Page 1/3" on the right of the footer line. The amount in words, signatures and
TOTAL are only on the last page, so the other pages are full of items.

**Cash drawer:** Odoo sends the open-drawer command through the receipt printer route (ePOS), just
like a small receipt POS. DmPOS opens it through the printer(s) ticked **Open the cash
drawer through this printer** (since 1.10):

- tab **Small Receipts** (ticked by default): a drawer on the DK port of the small receipt printer; needs
  **Enable small receipt printing on this PC**;
- tab **Large Printer** (not ticked by default): only for large printers with ESC/POS commands
  that have a drawer socket (e.g. POS slip printers); needs **Enable large receipt printing
  on this PC**, and not possible through a driver. Continuous-form printers such as the LX-310 /
  LQ-310 have **no** drawer socket: for those printers the drawer code means another
  command (proportional font) and may print as strange characters, so leave it
  unticked;
- both ticked: both are opened.

If no printer is ticked, the drawer does not open automatically. The drawer opening limit
per minute counts once per command, even when two drawers are opened.

**If it fails** (DmPOS off, dot matrix printer not set up yet, etc.), the cashier
gets a red notification and the receipt is printed in the **small format**, so
the sale is not held up.

---

## 7. Daily use

- **Do not close the DmPOS window while the shop is open.** Just minimise it. If the
  × button is pressed: **Yes** = close and stop printing, **No** = minimise.
- If DmPOS really closes while there are unsaved setting inputs,
  **Save settings changes before closing?** appears with the tab names: **Save** =
  save all those tabs and close, **Don't Save** = throw the changes away and close,
  **Cancel** = the window stays open. If an input is not valid yet, nothing is
  saved: that tab is shown with its message. The same question appears on
  **Reload** (tab Odoo & Security).
- **Backup:** copy the folder `%APPDATA%\DmPOS` (tab Status → **Open data
  folder**) to a flash drive every 6–12 months. It holds the printer settings, certificates
  and logs.
- **After Odoo is upgraded:** print one test receipt.
- **Every month:** glance at the Checks panel: all ✔?

---

## 8. Updating and removing DmPOS

**Updating:** run the installer of the new version over the old version. If DmPOS
is open, the installer asks to close it first (the × button → **Yes**, then
**OK** in the installer). Settings are not lost.

**From 1.7.x to 1.8.0:** the printer settings, calibration and certificates stay
in use. The **Receipt Layout** tab is gone; the receipt layout is now set in Odoo.
Import the new `dm_receipt.zip` **once** in Odoo (valid for all PCs) and
set up its layout there
([6a](#6a-the-receipt-layout-is-set-in-odoo)).

**Removing:**

1. Close DmPOS (the × button → **Yes**).
2. **Settings → Apps → Installed apps → DmPOS → Uninstall**.
3. The DmPOS program, shortcuts and autostart are removed.
4. What is **deliberately not removed**:
    - The data folder `%APPDATA%\DmPOS`. Delete it by hand if it is really not
      used any more.
    - The CA certificate **Odoo ePOS Bridge Local CA** in Windows. If you want it
      removed: press the Windows key, type `certmgr.msc`, open **Trusted Root
      Certification Authorities → Certificates**, right-click that certificate →
      **Delete**.
    - The modules in Odoo. Remove them from **Apps** in Odoo if they are no longer used.
    - The printers in Windows (TM-U220B, LX-310). DmPOS never installs,
      changes or removes Windows printers.

---

## 9. Security and long-term resilience

No software can be guaranteed to keep running through **every**
future change of Windows or Odoo. What DmPOS is designed for:
everyday disruptions **recover by themselves**, outside changes **fail
safely** (the cashier can still sell and print), and problems are **visible** in
the Checks panel or in the browser Console (F12), not silent.

### 9a. When Odoo is upgraded

| If what changes is … | What happens | What to do |
|---|---|---|
| Odoo's own receipt template | No effect: DM receipts use their own template | — |
| The order data structure | Receipts are still printed in a simple form, with a warning box | Send a photo of the receipt and the Console (F12) content for a module fix |
| The cashier printing connection point | Text mode does not work; receipts print as images like Odoo's default | The same |
| **A major Odoo version** (for example 19 to 20) | The way Odoo contacts the printer may change | Print one test receipt right after the upgrade |

**After every Odoo upgrade:** print one test receipt. If something changed, printing
still works; the receipt module (outside this app) may need an update.

### 9b. When Windows is updated

| Event | What happens | What to do |
|---|---|---|
| The COM port number changes after a driver update | Checks panel: *"COM3 not found. Available ports: …"* | Tab Small Receipts → **Refresh** (or **Search printers automatically…**) → choose the port → **Save** |
| The PC wakes from sleep, or the bridge gets stuck | The bridge is checked and restarted automatically | — |
| Power cut while saving settings | The settings file is restored from the `.bak` backup automatically | — |
| Chrome/Edge tighten access to `127.0.0.1` | The POS cannot print although Checks are all ✔ | Allow local network access (see the table in [section 10](#10-when-something-goes-wrong)) |
| The antivirus quarantines DmPOS | The app is missing or does not open | Restore it from quarantine; permanent solution: code signing (installer guide) |

DmPOS carries Python and all its libraries inside its program folder,
so updates of Python or other programs on the PC do not affect it.

**Windows 10** no longer gets security updates from Microsoft since
14 October 2025. DmPOS still runs there, but a cashier PC connected
to the internet should use **Windows 11**.

### 9c. What protects the shop

| Threat | Protection |
|---|---|
| Another site opened on the cashier PC tells the printer to print or open the cash drawer | Only the Odoo addresses in the list are served; an empty list = everything refused |
| The DmPOS certificate is misused to fake a bank/email site | The certificate is only valid for local addresses (`127.0.0.1`, the local network) |
| The program file is replaced by a malicious program | The program is installed in `C:\Program Files`, which cannot be changed without Administrator permission |
| The installer file is damaged or changed on the way | Check the SHA-256 fingerprint before installing (1a step 2) |
| Text from Odoo (item names, letterhead, address) contains hidden printer commands | Control characters are removed before printing, in text mode and dot matrix; tested automatically |

What remains the shop's responsibility: a cashier PC already infected by a malicious
program must be cleaned (a malicious program in the same Windows account can read
all DmPOS files), and the cashier's Odoo account should only have the right **Point of
Sale / User**.

### 9d. Maintenance schedule

| When | What |
|---|---|
| Every month | Glance at the Checks panel: all ✔? |
| Every 6–12 months | Copy the folder `%APPDATA%\DmPOS` to a flash drive |
| Every 6–12 months | Ask for the latest installer (security libraries updated), check its SHA-256, install it over the old version |

## 10. When something goes wrong

| Symptom | Cause and solution |
|---|---|
| **Windows protected your PC** when installing | Normal for an installer without a paid signature. **More info → Run anyway** |
| Installer: *"Setup has detected that DmPOS is currently running"* | Close DmPOS (× → **Yes**), then **OK** |
| *"… is already running"* | The app is already open. Look for its icon in the taskbar |
| The window *"… is being run by another Windows user"* | The DmPOS of another Windows account is serving this PC. Leave that window: your DmPOS takes over automatically when that one is closed. The browser refuses the connection: install the certificate for all Windows users in that account |
| Odoo: printer not connected | Tab Status: is the bridge running? Checks all ✔? Is the ePos Printer field in Odoo the same as the address in tab Status? |
| Log: `REFUSED: allowed_origins is still EMPTY` | The Odoo address is not filled in yet. Copy the shop's Odoo address from the browser address bar, paste (or type) it in tab **Odoo & Security** → **Save** |
| All ✔ but the POS cannot print | The browser's local network access permission was blocked. In the POS: the icon left of the address bar → **Site settings** → **Local network access** → **Allow** → reload |
| The printer prints pages of random characters | **■ Stop Printing**, then **Reset printer** |
| The certificate is installed, the browser still refuses | Close **all** Chrome/Edge windows, including the one in the tray, and open them again |
| Tab Small Receipts refuses to save: *"… is still empty for this connection type"* | Fill in the field the chosen **Connection type** uses ([4a](#4a-connection-type)), or choose another type |
| **Check printer status**: *"NOT connected: …"* | Wrong port, IP or printer name, the printer is off, or the port is used by another program. Try **Search printers automatically…** |
| An office, label or PDF printer prints blank pages or strange characters | That printer does not understand ESC/POS. Choose **Windows printer through driver (image)** ([4d](#4d-printer-through-driver-image)) |
| Printer through driver: the cash drawer does not open, receipts are always images | That is how this type works ([4d](#4d-printer-through-driver-image)) |
| *"Does not apply to a printer through its driver (win32gdi)"* | Test text mode, Reset printer and calibration are not used by this type. Use **Test print** |
| The **Receipt Layout** tab is missing | It was removed in 1.8.0. The receipt layout is set in Odoo ([6a](#6a-the-receipt-layout-is-set-in-odoo)) |
| Installer: the SHA-256 fingerprint differs | The file is damaged or changed. Do not install it; copy it again from its original source |
| The app does not open at all | See `%APPDATA%\DmPOS\crash.log` |
| The **Large Printer** tab is missing | A DmPOS version below 1.4.0. Install the latest installer over it |
| Checks: **–** *Large printer not chosen yet* / *Laser printer not chosen yet* | Not a problem: this PC does not use that printer yet. Choose the printer if needed, or untick **Enable …** in that tab → **Save** to hide the line |
| Odoo: **Receipt not printed again** (or *Printing failed* with the code `DMPOS_RECEIPT_DOUBLE_<number>`) | The same receipt was just printed; DmPOS does not print it twice (double receipt guard, 60 seconds; large receipts a few seconds). For a copy, print again after the seconds mentioned. Only the code without a message: import `dm_receipt` 19.0.21.4 |
| The cash drawer does not open | Tab **Small Receipts**: **Enable small receipt printing on this PC** and **Open the cash drawer through this printer** ticked (or tab **Large Printer** for a large ESC/POS printer with a drawer socket). In Odoo: the POS configuration, Cash drawer ticked |
| Invoices / delivery notes: *"DmPOS cannot be reached at https://…"* | DmPOS is not running, or the address / port in Odoo **Settings → Sales → Document Letterhead → DmPOS Address** differs from the DmPOS tab **Odoo & Security** |

---

## 11. Invoices and delivery notes on the dot matrix printer (admin PC)

### 11a. How it works

```
Odoo (module dm_invoice_do_format)
  dot matrix QWeb template  ──►  layout engine (render.js) in the browser:
      │                            word wrap, page split, repeated letterhead,
      │                            totals & signatures at the bottom of the last page
      │  POST https://127.0.0.1/dmpos/dotmatrix   (finished pages)
      ▼
DmPOS on the SAME PC  ──►  check & clean  ──►  ESC/P  ──►  Epson LX-310
                              (Windows RAW queue, COM port, LPT parallel port, or network)
```

- **The whole layout is in Odoo**: columns, column widths, letterhead content, totals,
  signatures, font size, paper height, margins. Changing it only takes
  editing the template and re-importing `dm_invoice_do_format.zip`.
  **DmPOS does not need to be reinstalled.**
- DmPOS is only a bridge: it checks the allowed Odoo addresses, removes control
  characters (text from Odoo cannot become a printer command), then sends the
  pages to the printer chosen in tab **Large Printer**.
- The browser **always** contacts DmPOS on its own PC (`127.0.0.1`), just
  like a POS in local mode. It does not use the IP of another PC.
- **No text is cut off**: long item names and addresses are wrapped per
  word without a line limit; number columns widen to fit their content; an item taller
  than the rest of the page continues on the next page. If it really does not fit
  (e.g. a table wider than the paper), printing stops with a clear message.
- Text mode cannot print logos or barcodes. For those, still use the ordinary **Print**
  (PDF) in Odoo.

### 11b. What you need

- DmPOS **1.4.0 or newer** on the admin PC (**1.8.0** if the printer is
  connected without a Windows queue).
- An Epson LX-310 printer installed in Windows on the admin PC (USB or LPT), or
  connected directly through an LPT parallel port, a COM port or the network (print
  server, usually port 9100).
- The Odoo module **`dm_invoice_do_format.zip`** (the folder `dm_invoice_do_format` of the repository
  *Odoo 19 Free Modules*, zipped as its README describes; technical name `dm_invoice_do_format`,
  in the version that matches this DmPOS: see the table in the DmPOS README), imported **once** for all PCs.
- Continuous-form paper. The template default: 9.5 × 5.5 inch.

### 11c. Installing the LX-310 printer in Windows (once)

1. Connect the LX-310 and switch it on.
2. Install the **Epson LX-310** driver from the Epson site, or Windows' own **Generic / Text
   Only** driver. DmPOS sends raw data (RAW), so both work.
3. **Settings → Bluetooth & devices → Printers & scanners**: make sure the printer
   appears, for example `EPSON LX-310`. This is the name chosen in DmPOS.
4. A printer on the parallel port: **Printer properties → Ports** → tick **LPT1**.

Without a Windows printer (for example an LX-310 directly on LPT1 or on a print server),
this part may be skipped: choose its connection type in tab **Large Printer**
([11d](#11d-setting-up-dmpos-on-the-admin-pc)).

**Paper width and the perforated strips.** The 9.5-inch paper already **includes** two perforated
strips (about ½ inch each). The LX-310 prints at most 8 inches wide,
so the template attribute `width="8.0"` already leaves room, **as long as the first
character does not fall on the left strip** ([11f](#11f-paper-position)).

### 11d. Setting up DmPOS on the admin PC

1. Install DmPOS as in [section 1a](#1a-installing).
2. Tab **Odoo & Security**: fill in the shop's Odoo address, **Save**, then **Create & install
   certificate** (Windows asks → **Yes**). Close all Chrome/Edge windows and
   open them again.
3. Tab **Small Receipts**: **untick "Enable small receipt printing on this PC"** →
   **Save**. Invoices, delivery notes and large receipts do not need it.
4. Tab **Large Printer**: **Enable large receipt printing on this PC** (ticked by default), then
   **Search printers automatically…** ([4b](#4b-search-printers-automatically), choose the LX-310 →
   **Use for large printer**) or fill it in yourself as below, then
   **Save**. Those are all its settings; everything else is set in Odoo.
    - **Connection type** default *Windows printer (RAW)*: press **Refresh** and
      choose the LX-310 in **Windows / CUPS printer** (also `\\SERVER\Printer`).
    - Without a Windows queue: *LPT parallel port / device file* (**Parallel port
      / file**: `LPT1`), *COM port / serial / Bluetooth* (**COM port**, **Baud**,
      **Flow control**; a serial LX-310 usually 9600, DSR/DTR), or *Network
      printer (IP / host name, port 9100)* (**Network**: the address and **Port**, usually
      9100).
    - **Print text one-way**: leave it unticked. Tick it only if the line starts
      of this printer's printouts are not straight ([11j](#11j-dot-matrix-problems)).
5. Load the paper ([11f](#11f-paper-position)) and press **Print test page**:
   a character ruler 1–96 is printed. It is used to set the left position.
6. Tab **Status** → tick **Run … automatically when Windows starts**.

### 11e. Installing the module in Odoo (once)

1. If an old `dm_report_format` or `dm_printout_*` is still installed: **Apps** →
   Uninstall it first.
2. The bug icon (developer mode) → **Become Superuser**.
3. **Apps → Import Module** → choose `dm_invoice_do_format.zip` → **Import**.
4. Reload the Odoo page (F5).
5. Open a customer invoice that is **Posted**: the buttons **Print Dot Matrix**
   and **Dot Matrix Preview** appear. On deliveries (WH/OUT) the buttons appear as long as
   their status is not Draft or Cancelled.

If DmPOS on the admin PC uses a port other than 443: inside the zip, open
`views/dotmatrix_button.xml` and change `'https://127.0.0.1'` to for example
`'https://127.0.0.1:8443'`, then import again.

### 11f. Paper position

- Every document starts with the command "page length = paper height" and every
  page ends with the command **move to the next sheet**, so the printout always fits
  the sheet **as long as the paper was loaded correctly from the start**.
- When loading paper: pull it until the **perforation is exactly a little above the print
  head**, then switch the printer off and on (or **Load/Eject**). That position becomes
  the top of the page for the printer. Do not turn the paper by hand in the middle of a job.
- **Left position**: slide the left tractor so the left perforated strip is to the left of the
  print head, then **Print test page**. If the first ruler digit falls on the
  strip, raise the template attribute `margin-left-mm` ([11h](#11h-changing-the-layout-in-odoo)).
  If the last digit is cut off on the right, reduce `width`.
- The printout moves lower on every sheet: the attribute `height` does not match the paper.
  Count the strip holes from perforation to perforation: 11 holes = 5.5 inch.

### 11g. Daily printing

1. In Odoo, open an invoice (Posted) or a delivery (WH/OUT).
2. **Dot Matrix Preview** (uses no paper): shows the arrangement of characters and
   lines exactly as it will be printed. Only the character shapes differ.
3. **Print Dot Matrix**: the top right corner of Odoo shows *"Sent to the dot
   matrix printer (n pages)"*.

- The first time on that PC, Chrome/Edge may ask about access to devices on
  the local network: press **Allow**.
- A double click within 5 seconds prints only once.
- Long documents automatically become several pages: the letterhead and column titles are repeated;
  totals, the amount in words and the signatures only on the last page, always at the bottom;
  every page gets the document number and "Page x/y".
- The invoice **Amount** column = the value **including tax** per line (qty × price at
  a price including VAT). Tax base and VAT are taken from Odoo. The Disc% column only appears when
  there is a discount.

### 11h. Changing the layout in Odoo

Everything is in two files inside `dm_invoice_do_format.zip`:
`views/dotmatrix_invoice.xml` and `views/dotmatrix_dispatch_slip.xml`. A full
explanation of every element is in the comment at the top of `dotmatrix_invoice.xml`.

| What you want to change | Where |
|---|---|
| Font size, lines per inch, paper height, width, margins, quality | The attributes `<document cpi lpi height width margin-top margin-bottom margin-left-mm quality>` |
| Letterhead content (shop name, address, right-hand info) | `<letterhead>` → `<block>` → `<left>` / `<right label="...">` |
| Table columns (title, width, alignment, format) | `<column title width align format>` and the matching `<cell>` in `<line>`; the number of `<cell>` must equal the number of `<column>` |
| Totals, amount in words, signatures | `<closing>` |

| Attribute | Choices | Notes |
|---|---|---|
| `cpi` | 10 / **12** / 17 | Width 8 inch: 80 / 96 / 137 characters per line |
| `lpi` | **6** / 8 | 5.5-inch paper: 33 / 44 lines |
| `height` | **5.5** | Perforation to perforation, inches |
| `width` | **8.0** | The printer's print width, inches |
| `margin-top` / `margin-bottom` | **1** / **1** | Lines. Bottom margin at least 1, so no blank sheet is skipped |
| `margin-left-mm` | **0** | Moves the text away from the left strip; the content width shrinks by as much |
| `quality` | **draft** / nlq | nlq is neater, slower |

How to test a change: import the zip again → open an invoice → **Dot Matrix
Preview**. Template errors (e.g. the number of `<cell>` differs from `<column>`)
show as a message in Odoo, without wasting paper. The template can also be
edited directly in **Settings → Technical → Views** (search `dm_invoice`), but
such a change is overwritten when the zip is imported again.

### 11i. Safe to install and remove

- **DmPOS**: the receipt route and the dot matrix route are separate (each with its own printer, queue and
  lock). As long as no large printer is chosen, its route is not used, and
  enabling it does not change small receipt printing. Removing DmPOS does not touch any Windows printer.
- **Module `dm_invoice_do_format`**: no Python code. Besides templates and browser
  code, since version 3 this module also contains lock rules for sales, invoices
  and deliveries and some custom fields (`x_...`); uninstalling also deletes
  those fields with their content (see the module description). The dot matrix reports do not appear
  in the **Print** menu, so the PDF menu stays as usual. Uninstalling returns the
  reports to Odoo's standard form.
- Test it first on a **duplicate database** before using it in the production Odoo.

### 11k. Printer language, print direction and letterhead logo

Since 1.9, tab **Large Printer** → box **Printer language and print direction**:

| Setting | Applies to | Content |
|---|---|---|
| **Printer language** | both | **Epson ESC/P** (default: LX, FX, LQ, DFX, and other brands set to Epson emulation), **IBM Proprinter** (printers set to IBM / Proprinter / 2380 / 2390), or **Plain text** (any other printer; no bold and no logo; the character size and page length are set on the printer) |
| **Print head** | image | **9 pins** (LX-310, LX-350, FX, DFX) or **24 pins** (LQ, DLQ). Determines the dot spacing of the logo |
| **Print text one-way** | text | Off by default (two-way). See the problem of line starts that are not straight in [11j](#11j-dot-matrix-problems) |
| **Print images (letterhead logo) one-way** | image | On by default: the logo pieces line up |

The **letterhead logo** is set in Odoo (Settings → Sales / Purchase → Document Letterhead →
Letterhead per Warehouse). DmPOS prints it as an image next to the company
name, in two passes per text line, so the line spacing and page length
stay the same. Odoo only sends the logo when DmPOS answers that it can print it:
ESC/P 9 or 24 pins, IBM 9 pins, or through a driver. Plain text and IBM 24
pins are printed without a logo, without an error message. **Print test page** prints
the settings in use and a test logo: its border, cross and flat lines must be straight
without white gaps between the three text lines next to it. If there are gaps or
the lines shift, check the **Print head** (9 / 24 pins) and its printer language.

**Through the Windows driver** (connection type *Windows printer through driver*): for
printers that refuse raw data. The pages are drawn by the driver in the Courier
New font in the same columns and lines; the paper size = the paper setting of the Windows
driver (make it match the continuous-form paper).

### 11j. Dot matrix problems

| Symptom | Cause and solution |
|---|---|
| *"DmPOS cannot be reached on this PC"* | DmPOS is not running yet, the certificate is not installed yet, or the browser's local network permission is blocked (the icon left of the address bar → **Site settings** → **Local network access** → **Allow**) |
| *"DmPOS refused the request from …"* | The Odoo address is not in tab **Odoo & Security** yet: paste (or type) the address the message names in **Odoo addresses allowed to print** → **Save** |
| *"printing on the large printer is not enabled"* | Tab **Large Printer** → tick **Enable large receipt printing on this PC** → **Save** |
| *"printer … does not exist in Windows"* | Tab **Large Printer** → **Refresh** → choose it again → **Save** |
| *"large printer not chosen yet"* | Tab **Large Printer**: fill in the field for the chosen **Connection type** (printer, COM port, network address or LPT) → **Save** |
| A message containing *"port COM…"*, *"LPT1: …"* or *"…:9100: …"* | Wrong port or address, the printer is off, or the port is used by another program. Check tab **Large Printer**, then **Print test page** |
| *"old Odoo module version"* | Uninstall the old `dm_printout_*` modules, import the latest `dm_invoice_do_format.zip` |
| *"The dot matrix layout cannot be made: the table does not fit …"* | The table is wider than the paper. In the template: `cpi="17"`, reduce `margin-left-mm`, or narrow other columns |
| *"… page too short …"* | Letterhead + closing are taller than the paper. Reduce the letterhead/closing content or use `lpi="8"` |
| *"… line n has x cells, there are y columns"* | After editing the template: the number of `<cell>` differs from the number of `<column>` |
| The buttons do not appear | The invoice is not Posted, it is not a customer invoice, the delivery is still Draft, or the module is not imported. Reload the page |
| One blank sheet comes out between documents | `margin-bottom` is 0 or `height` is too small |
| Strange characters / long pages full of symbols | The driver does not pass RAW on: use the Epson LX-310 driver or Generic / Text Only. Press **■ Stop Printing** to clear the queue |
| Line starts are not straight: some lines shift to the right (differently per line or per printout), the numbers on the right run into the perforated strip, while the **Dot Matrix Preview** is straight and other printers print straight | The mechanics of that printer: the data sent is exactly the same for all printers. Reinstall the ribbon until it turns smoothly; make sure nothing blocks the print head; set the paper thickness lever; clean the print head rail; run the bidirectional adjustment (see the printer manual). If it persists: tab **Large Printer** → tick **Print text one-way** → **Save** (slower; only applies on that PC). If it still shifts: have the printer serviced |
| Odoo says it succeeded, nothing is printed | The Windows printer queue is stuck/offline: open the LX-310 queue, delete stuck jobs, make sure it is *Online* |

---

## 12. Laser printer (purchase document PDFs)

Since 1.9, the module `dm_invoice_do_format` 3.48 adds the buttons **Print PO** /
**Print RFQ** on Purchase Orders and **Print Bill** / **Print Bill without
Payment** on vendor bills / credit notes. The order when a button is pressed:

1. If DmPOS on that PC has the laser printer enabled and answers within 1.5
   seconds: the PDF is printed directly, without a dialog.
2. If not: the browser opens the print dialog with the PDF already loaded (press
   **Print** / Enter).
3. If the browser cannot: the PDF is downloaded.

Odoo's own PDF buttons and menus do not change.

**Setting it up:** tab **Laser & Inkjet Printer** → **Enable the laser printer on this PC**
(ticked by default) → choose the **Connection type**:

| Connection type | For | Fields |
|---|---|---|
| **Windows printer** (default) | Every printer already installed in Windows: USB, network cable, Wi-Fi, WSD, IPP / LPR added in Windows, shared printers on a server, RDP printers | **Windows printer** (button **Refresh**). Paper size and type follow the printer settings in Windows |
| **IPP directly** | A network printer that accepts PDF directly (most recent Epson / HP / Brother / Canon printers) | **IPP address**, e.g. `ipp://192.168.1.60/ipp/print` |

Parts of a page that would fall on the edge the printer cannot print (usually 3–5
mm) are shifted just enough, and only shrunk when the content is larger than the printable area
(since 1.10). Pages that already fit are printed at 100% in the middle of the paper, as
before; PDF margins and printer edges are not added up.

Press **Save**, then **Print test page**: the frame must be 1 cm from every
edge of the A4 paper and not cut off. **Double click (seconds)**: the same PDF within
a few seconds is printed once.

The PDF exists only in DmPOS's memory: no file is left behind. DmPOS
only accepts real PDFs (no other files), at most 25 MB and 300 pages,
from the Odoo addresses allowed in tab **Odoo & Security**.
