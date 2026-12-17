# DmPOS - Odoo Printer Bridge

DmPOS is a small Windows program for the cashier's PC. It receives print jobs from Odoo over a local HTTPS
connection and prints them:

- **POS receipts** on ESC/POS receipt printers (USB, serial or network) or a Windows printer, and it opens the cash
  drawer;
- **dot-matrix documents** (invoices, delivery slips, quotations, purchase orders);
- **PDF documents** on a laser or inkjet printer through the Windows printer driver, without the print dialog.

DmPOS never decides how a document looks: all layouts are made in Odoo.

## The problem it solves

- Odoo runs in the browser, and a web page cannot send a print job straight to a printer on the PC. Without an Odoo
  IoT system (IoT Box), Odoo's Point of Sale prints directly only to Epson printers that speak ePOS over the network.
  Other receipt printers (USB, serial, other brands) need the IoT system; otherwise every receipt goes through the
  browser's print dialog.
- Odoo draws receipts and documents as pictures. Impact dot-matrix printers, such as the Epson TM-U220 receipt
  printer or the Epson LX-310, print pictures slowly, noisily and with coarse dots, and Odoo has no layout for
  continuous-form paper.

DmPOS acts as an Epson ePOS printer on the PC itself: Odoo sends it what it would send to such a printer, and DmPOS
passes it on to the printers the shop already has.

> **Use at your own risk.** DmPOS was built and used with Odoo 19. Test it with your own printers before relying on
> it in a shop.

---

## Works on its own, and with the Odoo modules

DmPOS needs no Odoo module for POS receipts. Enter its address as the **ePos Printer** of the Point of Sale (see
[Connect Odoo to DmPOS](#connect-odoo-to-dmpos)) and Odoo's standard Point of Sale prints its own receipt, as a
picture, on the receipt printer, and opens the cash drawer.

Three Odoo modules of the same author send more. The first two are free, in the repository *Odoo 19 Free
Modules*; the third is a paid module of *Odoo 19 Paid Modules*, sold on the Odoo Apps store.

| Odoo module (name in Apps) | What it sends to DmPOS |
|---|---|
| POS Receipt Layout (`dm_receipt`) | Its own receipt layout, printed in the printer's text mode (sharp and fast on impact printers) or as a picture, and a large receipt on 9.5 × 5.5 inch continuous paper |
| Invoice Dot Matrix & PDF (`dm_invoice_do_format`) | Quotations, invoices, delivery slips and purchase orders for the dot-matrix printer in its text mode, and purchase PDFs for the laser printer |
| Sales Report per Brand (`dm_sales_report_per_brand`) | Payment-detail text slips from the POS |

The two sides must match, because the modules send data that DmPOS reads by name.

| DmPOS | Odoo modules |
|---|---|
| DmPOS 1.12.0 and 1.12.1 | `dm_receipt` 21.9.0 and later, `dm_invoice_do_format` 3.80.0 and later, `dm_sales_report_per_brand` 3.34.2 and later |
| DmPOS 1.11.1 | `dm_receipt` 21.8.1, `dm_invoice_do_format` 3.79.0, `dm_sales_report_per_brand` 3.34.1 |

---

## Contents

| Path | What it is |
|---|---|
| `app/` | The program (Python 3.12, Tkinter window) |
| `tests/` | Automatic tests; each file also runs on its own |
| `installer/DmPOS.iss` | The Inno Setup recipe of the installer |
| `build.bat`, `build-installer.bat` | Build the program folder and the installer |
| `run-from-source.bat`, `run-tests.bat` | Start the app from the source code; run all tests |
| `build_tools/document_html.py` | Rebuilds the `.html` guides from their `.md` |
| `docs/` | The guides listed below |

## Guides

| Guide | For whom |
|---|---|
| [`docs/DmPOS-USER-GUIDE.md`](docs/DmPOS-USER-GUIDE.md) | Users: installing, first setup, daily use, problems. Also installed with the program as HTML. |
| [`BUILDING-THE-INSTALLER.md`](BUILDING-THE-INSTALLER.md) | Whoever builds the installer, step by step |
| [`docs/TECHNICAL-OVERVIEW.md`](docs/TECHNICAL-OVERVIEW.md) | Developers: files, settings, the print server, connections, limits |
| [`docs/DM-RECEIPT-GUIDE.md`](docs/DM-RECEIPT-GUIDE.md) | The receipt layout settings of the Odoo module `dm_receipt`, written for an older version of it |
| [`docs/BRIDGE-GUIDE.md`](docs/BRIDGE-GUIDE.md) | The old stand-alone script this program grew from. History only: its file names and steps no longer apply. |

---

## Security

DmPOS only accepts requests from the Odoo addresses you allow (`allowed_origins`). The default list holds
placeholders (`https://ExampleCompany.odoo.com`, `https://ExampleCompany-testing.odoo.com`): replace them with your own Odoo
address in the app (tab *Odoo & Security*) or in `%APPDATA%\DmPOS\config.json`. Never open its port to the internet.

## Run from source

Requires Windows and Python 3.12. From this folder:

```powershell
.\build.bat
```

`build.bat` creates a virtual environment in `.venv`, installs the pinned libraries from `requirements-build.txt`,
runs the tests and builds `dist\DmPOS` with PyInstaller. After the first build, `run-from-source.bat` starts the
app straight from the source code.

## Build the installer

Install [Inno Setup](https://jrsoftware.org/isinfo.php), run `build.bat`, then `build-installer.bat`. The installer
is written to `installer_output\`. Step-by-step instructions:
[`BUILDING-THE-INSTALLER.md`](BUILDING-THE-INSTALLER.md).

## Tests

`run-tests.bat` runs all the tests. Each file in `tests/` also runs on its own and prints `PASS` or `FAIL` per test:

```powershell
.venv\Scripts\python tests\test_text.py
```

## Connect Odoo to DmPOS

- **POS receipts (standard Odoo, or POS Receipt Layout `dm_receipt`):** Settings > Point of Sale > *Connected
  Devices*: tick **ePos Printer** and enter `127.0.0.1` (add the port if DmPOS uses another one, e.g.
  `127.0.0.1:8443`).
- **Dot matrix and PDF (Invoice Dot Matrix & PDF, `dm_invoice_do_format`):** Settings > Sales > *DmPOS Address*,
  default `https://127.0.0.1`.

---

## License

**Apache License 2.0 with the Commons Clause**: see the file [`LICENSE`](LICENSE). In short: you may use, change and
share DmPOS free of charge, also in a business. You may not sell it, or sell a product, hosting or support
service whose value comes mainly from it. This makes it a source-available licence, not an open-source one.
This summary is not the licence: the `LICENSE` file is what counts.

The Python libraries listed in `requirements.txt`, which the build packs into the program, keep their own licenses.

Author: denyz427.
