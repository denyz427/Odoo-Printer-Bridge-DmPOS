# POS Receipt Guide — ExampleCompany

> **Note:** this guide was written for `dm_receipt` 19.0.20.1.0. The module has moved on (21.9.0 goes with DmPOS
> 1.12.0); its current description is the chapter `docs/content/en/dm_receipt.md` in the repository *Odoo 19
> Free Modules*, where the module itself is kept.

- Module: `dm_receipt` (**POS Receipt Layout**), written for version **19.0.20.1.0**
- For: Odoo 19 Enterprise, **Odoo Online**
- Prints through: the **DmPOS** app on the cashier PC (1.8.0; PCs still on 1.7.3
  can still print, see [section 9](#9-compatibility-with-the-old-module-and-old-dmpos))
- Installation: **Apps → Import Module** (a module without Python code)

The whole receipt layout is set in Odoo's **Settings**, with a preview. No
file needs editing, and changing the layout does not need a module re-import.
This guide replaces the old guide (a module made by the DmPOS **Receipt Layout**
tab and editing `nota.scss`): that old way is no longer used.

---

## Contents

1. [What this module does](#1-what-this-module-does)
2. [Installing and updating](#2-installing-and-updating)
3. [Where the settings are](#3-where-the-settings-are)
4. [Using the settings dialog](#4-using-the-settings-dialog)
5. [Small receipt settings](#5-small-receipt-settings)
6. [Large receipt settings](#6-large-receipt-settings)
7. [Preview](#7-preview)
8. [Letterhead and footer](#8-letterhead-and-footer)
9. [Compatibility with the old module and old DmPOS](#9-compatibility-with-the-old-module-and-old-dmpos)
10. [Removing the module](#10-removing-the-module)
11. [When something goes wrong](#11-when-something-goes-wrong)

---

## 1. What this module does

| Part | Content |
|---|---|
| **Small receipt** | The receipt on the receipt printer (Epson TM-U220B) through DmPOS. **Text mode** (default): the receipt content is sent to DmPOS and the printer prints it with its own built-in font, sharpest and fastest. **Image mode**: Odoo draws the receipt, DmPOS prints the image. If text mode fails, the receipt is printed as an image automatically |
| **Large receipt** | A per-POS option: an invoice-format receipt on the dot matrix printer (Epson LX-310, continuous form 9.5 x 5.5 inch) through DmPOS. If it fails, the cashier is told and the small receipt is printed |
| **Invoice No.** | When the cashier makes an invoice, its number (e.g. `INV/2026/00412`) is read from the server before the receipt is printed. The server is only asked when the transaction has an invoice and the receipt really prints the Invoice No., for at most 2.5 seconds; if it is slow or fails, the receipt is still printed with the Receipt No. |
| **Settings** | Set in Odoo's Settings for one POS or all POS at once. Stored in the POS data itself, so re-importing the module does not delete them |

Things to know:

- Text mode and the large receipt use the address in the POS field **ePos Printer**
  (the DmPOS address). If that field is empty, text mode is not used and Odoo
  prints image receipts through its own route (e.g. an IoT Box), as usual.
- **Print Basic Receipt** (shown on the cashier screen when **Basic Receipt**
  is enabled in Settings) prints the small receipt **without
  prices**: the price and amount columns, the discount lines and the payment details are not
  printed. A basic receipt always goes through image mode, also on a large receipt POS.
- Every receipt printed successfully (image, text or large receipt) is counted
  by Odoo as printed, so the **Edit Payment** button no longer shows
  for that transaction, just like Odoo's own receipt.
- The cash drawer is still opened through the receipt printer. Drawer commands are never sent
  to the dot matrix printer.

---

## 2. Installing and updating

The steps are the same for the first installation and for updates:

1. Activate developer mode (**Settings**, scroll to the very bottom → **Activate
   the developer mode**), then the bug icon → **Become Superuser**.
2. **Apps → Import Module** → choose `dm_receipt.zip` → do **not** tick
   *Force init* → **Install**.
3. If the layout has not changed yet: the bug icon → **Regenerate Assets**.
4. Log out, then log in again (the only way out of Superuser mode).
   Close **all** POS tabs, then open the POS again.

Check its version in **Apps** → **POS Receipt Layout**: it must be 19.0.20.1.0 or newer.

- An update does **not** delete layout settings that were already applied.
- *Force init* is not needed and must not be ticked: that option forces
  all module data to be written again.
- This module only adds three fields to the POS data, one section on the
  Settings page, and code that runs in the browser. There is no Python code.

---

## 3. Where the settings are

In Odoo: **Settings → Point of Sale**, choose the POS at the top of the page, then
scroll to **Bills & Receipts**:

| Setting | Location | Purpose |
|---|---|---|
| **Custom Header & Footer** → **Header** and **Footer** | Odoo's own | Receipt letterhead and footer ([section 8](#8-letterhead-and-footer)) |
| **Basic Receipt** | Odoo's own | The button **Print Basic Receipt** (receipt without prices) on the cashier screen |
| **Large receipt (dot matrix)** | Next to Basic Receipt | Ticked: this POS prints large receipts. Press **Save**, then reopen the POS session |
| **Small receipt layout** → **Set up the small receipt layout** | Right below Basic Receipt | The small receipt settings dialog ([section 5](#5-small-receipt-settings)) |
| **Large receipt layout** → **Set up the large receipt layout** | Below Large receipt (dot matrix) | The large receipt settings dialog ([section 6](#6-large-receipt-settings)) |

Requirements for large receipts on that POS PC: the POS field **ePos Printer** holds the DmPOS
address, and the dot matrix printer is set up in the DmPOS **Large Printer** tab (tick
**Enable large receipt printing on this PC**, a successful test print; the small receipt tick is only
needed if the cash drawer is plugged into the small receipt printer). See the DmPOS User Guide
section 6b.

Both **Set up the … layout** buttons write directly to the POS when **Apply**
is pressed. The **Save** button of the Settings page never overwrites the layout
settings.

---

## 4. Using the settings dialog

The dialog title names the POS, for example *Small receipt layout - Shop Cashier*.

1. Change the fields. Every field is checked while you type; a wrong field gets
   a red message, and **Apply** cannot be pressed until everything is right.
   Below each field are its default value (*default: …*) and its hint.
2. **Preview** shows the result ([section 7](#7-preview)).
   **Close preview** hides it again.
3. **Apply to:**
    - **Only this POS (POS name)**: only the POS chosen on the Settings
      page.
    - **All POS (number)**: all POS, including archived ones. These settings
      also become the **default for new POS** created afterwards.
4. **Apply**. Odoo says how many POS were changed. Before
   **Apply** is pressed, nothing is saved; **Cancel** closes the dialog
   without saving.
5. **Reload** the cashier screens that are open.

**Restore defaults** fills in all default values in the dialog again (the table columns
too). Like other fields, it is only saved after **Apply**.

Only fields that differ from the default are saved. A duplicated POS takes
its settings along.

**Field rules:**

| Kind | Example | Rule |
|---|---|---|
| Sizes and spacing | `8pt`, `2.5mm` | A number with the unit `mm` or `pt` (a comma is fine, `2,5` = `2.5`). Without a unit = the unit of its default value. Must not be negative, except the **Shift …** fields. Fields whose default is in `%` must use `%` (at most 100); other fields must not use `%` |
| Line spacing | `1.20` | A number from 0.5 to 4; 1.0 = tightest |
| Column share | `22fr` or `22` | A number greater than 0 |
| Alignment, weight, arrangement | | Choose from the list: left / center / right, normal / bold, one line / two lines |
| Text | `THANK YOU` | One line. Maximum length: see the settings tables below (column titles 20 characters) |

---

## 5. Small receipt settings

Groups 1–12 follow the order of the receipt from top to bottom.

### 5a. General

| Setting | Default | Notes |
|---|---|---|
| **Print mode** | Text: printer's built-in font, sharpest and fastest | The other choice: *Image: exactly like the image preview*. Text mode only applies to POS that print through DmPOS (ePos Printer field filled in). If it fails, the receipt is printed as an image automatically |
| **Number on the receipt** | Receipt No., plus Invoice No. when there is an invoice | Other choices: *Receipt No. only*; *Invoice No. when there is an invoice, otherwise Receipt No.*; *Invoice No. only*. A transaction without an invoice does not print the Invoice No. line at all (with *Invoice No. only*: no number) |
| **Show tax details (VAT)** | not ticked | Not ticked: all figures already include tax and the VAT line is not printed. Ticked: follows the POS price setting; prices excluding tax add a VAT line, prices including tax print a line *Incl. <tax name>* (Indonesian users see PPN) |
| **Payment method names on the receipt** | `Cash`, `Transfer`, `QRIS`, `Debit Card`, `Debit`, `Customer Account` (one per line; users whose language is Indonesian: `Kas`, `Tunai`, `Transfer`, `QRIS`, `Kartu Debit`, `Debit`, `Akun Pelanggan`) | A method whose name **starts with** this name is printed with that name only (*Cash Store 1* → *Cash*). Write `Name in Odoo = Name on receipt` for other names, e.g. `Bank = Transfer`. At most 40 lines, 40 characters per name |

### 5b. Item table columns

| Column | Default title on the receipt | Default title for users whose language is Indonesian |
|---|---|---|
| Item code | `ID` | `KD_BRG` |
| Item name | `Name` | `NM_BRG` |
| Quantity | `Qty` | `KTS` |
| Unit price | `Price @` | `HARGA @` |
| Line amount | `Total` | `JUMLAH` |

- **Title on receipt**: at most 20 characters; empty = the default title. In image mode
  a title only wraps after the `_` sign (for example `KD_` / `BRG`).
- **Shown**: a hidden column gives its space to the code and
  name columns, by their shares. If both code and name are hidden, the space is
  shared equally by the remaining columns. At least one column is shown (if all are
  switched off, all are shown again).

### 5c. Groups 1–12

**1. Paper and margins**

| Setting | Default | Notes |
|---|---|---|
| Print area width | `63mm` | Make it equal to the width calibration in DmPOS (the button **Copy width for Odoo** in the Small Receipts tab) |
| Minimum length | `0mm` | 0mm = follows the receipt content |
| Shift the whole receipt right | `0mm` | May be negative |
| Top / bottom / left / right margin | `0.5mm` each | |

**2. Receipt letterhead (POS Header)**

| Setting | Default | Notes |
|---|---|---|
| Store name size (line 1) | `8pt` | The first line of the Header = the store name |
| Store name weight | bold | |
| Size of the following lines | `8pt` | |
| Weight of the following lines | bold | |
| Letterhead alignment | center | |
| Letterhead line spacing | `1.25` | 1.0 = tightest |
| Space from letterhead to column titles | `2.5mm` | |

**3. Column titles**

| Setting | Default | Notes |
|---|---|---|
| Column title size | `8pt` | |
| Safe table font limit | `8.5pt` | Image mode. Above 8.5pt, an 8-digit Total may be cut off |

**4. Item table contents**

| Setting | Default | Notes |
|---|---|---|
| Table contents font size | `8pt` | |
| Table contents weight | bold | |
| Table line spacing | `1.20` | |
| Space between item lines | `1.25mm` | |
| Code column share | `22fr` | |
| Name column share | `30fr` | |
| Space between columns | `1.5mm` | |
| Code column alignment | left | Title and content together (applies to all column alignments) |
| Name column alignment | left | |
| Quantity column alignment | left | |
| Price column alignment | center | |
| Amount column alignment | right | |
| Size of "Disc. 10%" below the item | `8pt` | |

**5. Space between items and the bottom block**

| Setting | Default | Notes |
|---|---|---|
| Space from the last item to the bottom block | `2.5mm` | |
| Shift the bottom block | `0mm` | + up, - down |

**6. Total items bought**

| Setting | Default |
|---|---|
| Font size | `11.5pt` |
| Bottom block line spacing | `1.00` |

**7. Payment details (Subtotal, Disc., TOTAL DUE, Change)**

| Setting | Default |
|---|---|
| Details font size | `9.5pt` |
| Details weight | normal |
| Details line spacing | `1.20` |
| TOTAL DUE size | `10pt` |
| Space around TOTAL DUE | `0.8mm` |
| Space around the line before payment | `1.2mm` |
| Dashed line width | `100%` |

**8. Receipt No. / Invoice No. line**

| Setting | Default |
|---|---|
| Font size | `11.5pt` |
| Weight | normal |
| Alignment | center |
| Space from the line above | `2mm` |

**9. Transaction date line**

| Setting | Default | Notes |
|---|---|---|
| Font size | `9pt` | |
| Weight | bold | |
| Alignment | center | |
| Label and time arrangement | two lines | One line: *Transaction date: 21 Sep 2026 10:09:45* |
| Space from the number line | `2mm` | |

**10. THANK YOU line**

| Setting | Default | Notes |
|---|---|---|
| Text | `THANK YOU` | At most 40 characters. Empty = this line is not printed |
| Font size | `11.5pt` | |
| Weight | normal | |
| Alignment | center | |
| Space from the transaction date | `2mm` | |

**11. Print date and cashier name**

| Setting | Default |
|---|---|
| Font size | `9pt` |
| Weight | bold |
| Line spacing | `1.15` |
| Alignment | right |
| Space from THANK YOU | `2mm` |
| Print date arrangement | two lines |

**12. Footer (POS Footer)**

| Setting | Default |
|---|---|
| Font size | `9pt` |
| Weight | normal |
| Line spacing | `1.15` |
| Alignment | left |
| Box width | `100%` |
| Space from the cashier name | `2mm` |

### 5d. Text mode

In text mode the printer uses its own font, so not every setting
applies:

- The receipt **width** = **Characters per line** in the DmPOS Small Receipts tab (TM-U220: 40,
  large size 33), not *Print area width*.
- **Font sizes** are rounded to the printer's sizes: below 13.5pt = normal,
  13.5pt up to below 22pt = double height, 22pt and above = double height & width.
  Below every font size field the dialog shows the result, for example
  *text mode: normal*.
- **Spacing** (letterhead to column titles, last item to the bottom block, number, date,
  THANK YOU, print date, footer) is rounded to blank lines:
  1 line ≈ 4.23 mm, at most 5. So `2.5mm` = 1 blank line, `2mm` =
  no blank line.
- Also used: weight, alignment, the table columns (title, shown,
  alignment, code and name shares), the date label arrangement, the THANK YOU text, and
  all choices under **General**.
- **Not used** (image mode only): group 1 (paper and margins), every
  **line spacing**, Safe table font limit, Space between item lines, Space between
  columns, Shift the bottom block, Space around TOTAL DUE, Space around the line
  before payment, Dashed line width, and the footer Box width.

---

## 6. Large receipt settings

The paper and printer are **fixed**, the same as the dot matrix invoice of the module
`dm_invoice_do_format`: continuous form 9.5 x 5.5 inch, 12 characters per inch,
6 lines per inch, print area 8 inch (96 characters per line), bottom margin 2 lines.

**Customer details** — printed in the middle column of the letterhead. Data not filled in on
the customer contact is not printed at all (no empty labels). Without a
customer, this column does not exist. An address contact without a name uses its parent's name.

| Setting | Default | Printed as |
|---|---|---|
| Name | ticked | First line, bold, labelled *Customer* |
| Address (street, lines 1 and 2) | ticked | |
| City, state, ZIP | ticked | One line |
| Country | not ticked | |
| Phone | ticked | `Phone: …` |
| Email | not ticked | `Email: …` |
| Tax ID | not ticked | `Tax ID: …` (Indonesian users: `NPWP: …`) |

**Right letterhead**

| Setting | Default | Notes |
|---|---|---|
| Document title | `RECEIPT NO.` | At most 30 characters, must not be empty. Below it always `No. <receipt number>` |
| Print Invoice No. when there is an invoice | ticked | Line `Invoice INV/…` |
| Print cashier name | ticked | Line *Cashier* |

Below them there is always **Date**. **Due Date** and **Terms** are only printed
when the transaction is paid on credit (payment method Customer Account) **and** its invoice
has a due date. The left column of the letterhead = the POS **Header**, first line
bold; if the Header is empty, the company name.

**Item table columns**

| Column | Default title | Width |
|---|---|---|
| Line number | `No` | As wide as its content |
| Item code | `Code` | 14 characters |
| Item name | `Product` | The remaining space |
| Quantity | `Qty` | As wide as its content |
| Unit of Measure | `UoM` | 5 characters |
| Unit price | `Price` | As wide as its content |
| Discount % | `Disc%` | As wide as its content |
| Line amount | `Amount` | As wide as its content |

Titles have at most 20 characters; empty = the default title. A hidden column
gives its space to **Product** (or **Code** when Product is hidden).
If both are hidden, the space is shared equally by the remaining columns. At least
one column is shown.

**Totals at bottom right** — **TOTAL** is always printed.

| Setting | Default |
|---|---|
| List Price (+VAT) | not ticked |
| TOTAL DISC. | ticked |
| Tax base (total before VAT) | not ticked |
| VAT (tax calculated by Odoo) | not ticked |
| Amount in words (Terbilang) | ticked |

Default: **TOTAL DISC.** (the sum of all discounts, a negative number; not printed when
there is no discount) then **TOTAL**;
the Amount column of the table is already after discount. The amount in words
is printed across the paper, above the signature columns.

**Signature columns** — empty a column to not print it (at most 20
characters).

| Setting | Default |
|---|---|
| Column 1 | `Prepared By` |
| Column 2 | `Checked By` |
| Column 3 | `Approved By` |
| Column 4 | `Shipped By` |
| Column 5 | `Received By` |

**Several sheets:** every sheet holds the letterhead, the table titles and the POS **Footer**
on the bottom line, with `Page 1/3` on the right of the footer line. The amount in words,
signatures and totals are only on the last sheet. If the letterhead, closing and footer
are too tall for one sheet, the preview says *The layout does not fit …*
and **Apply** is refused.

---

## 7. Preview

Press **Preview** at the bottom of the dialog. The preview is computed with the same code
as the real receipt, from the fields being typed (no need to **Apply** first).
Its example is one fixed transaction: a complete customer, items with a 10% discount,
11% VAT included in the price, an invoice, and a cash payment. The letterhead and footer
are taken from the Header and Footer **currently shown** on the Settings page,
even if not saved yet.

All numbers in the preview row (Characters per line, Print width, Sample items,
and so on) are **for the preview only** and are not saved. The real printout
is determined by the DmPOS settings on the cashier PC.

### 7a. Small receipt

The preview shows next to the fields (on a narrow screen: below them). The buttons **Image** / **Text** choose the mode
being viewed; initially the same as **Print mode**. If they differ, it says
*(not the chosen print mode)*. Choosing here does not change the Print mode.

| Mode | View | Content |
|---|---|---|
| Text | **Dot matrix** (default) | The TM-U220 printout as dots on roll paper. Set **Characters per line** and **large size** the same as the DmPOS Small Receipts tab (TM-U220: 40 and 33) |
| Text | **Plain text** | The receipt lines as plain characters, with the same Characters per line |
| Image | **Design** (default) | The receipt as drawn by Odoo. 1 mm on screen = 1 mm printed (if DmPOS is calibrated) |
| Image | **Dot matrix** | The receipt image turned into dots like the Odoo + DmPOS route. Fill in **Print width (dots)** (default 400 = TM-U220B), **Black threshold** (default 160), **Box width (mm)** (default = the Print area width saved in this POS) and **Box height (mm)** (default 70.6) the same as the DmPOS Printer tab; 0 = not calibrated yet |

### 7b. Large receipt

The preview is shown across the dialog, above the fields.

| View | Content |
|---|---|
| **Dot matrix** (default) | The LX-310 printout on continuous form, complete with tractor holes and the perforation between sheets |
| **Plain text** | Every page as plain characters, labelled *Page 1 / 2* |

**Sample items** (default 3, at most 60) adds items to the sample transaction
to see a receipt longer than one sheet.

### 7c. Size and accuracy

Every **Dot matrix** preview has the buttons **Size 100% / 150% / 200%**.
100% = the real size, roughly (depends on the screen and the browser zoom). Next to
them is a summary, for example the number of lines and the receipt length, or the
number of pages.

| Preview | Same as the printout | Only an estimate |
|---|---|---|
| Text, Dot matrix | The position of every character, line breaks, alignment, bold, and large size (if Characters per line is the same as in DmPOS) | The character shapes (the printer uses the font inside the printer); the line spacing of double-height characters; the blank space above and below the receipt (distance to the cutter) |
| Image, Dot matrix | A step-by-step simulation: the receipt drawn by the browser like the cashier screen, turned black-and-white by Odoo, then widened, corrected by the calibration, and given the black threshold as in DmPOS | The real result may differ slightly if the browser or the Arial font on the cashier PC differs from this computer |
| Large receipt, Dot matrix | Columns, lines, page breaks and bold, as DmPOS sends them to the printer | The character shapes (an imitation of the printer's draft font); the position on the paper: the 8-inch print area in the middle of the sheet and the first line 8.5 mm below the perforation, depending on the paper position in the tractor and the paper's starting position in the printer |

---

## 8. Letterhead and footer

The letterhead and footer content is **always** taken from that POS: **Settings → Point
of Sale → Bills & Receipts → Custom Header & Footer**,
fields **Header** and **Footer**, then **Save**. Their size, weight and
alignment are set in the dialog (small receipt: groups 2 and 12).

```
EXAMPLECOMPANY                ← Header line 1 = store name
00.000.000.0-000.000          ← following lines
EXAMPLE STREET NO. 10
```

- **Small receipt**: the Header at the top, the Footer at the very bottom.
- **Large receipt**: the Header in the left column of the letterhead (first line bold), the Footer at
  the bottom of every sheet. An empty Header = the company name.
- Plain text only. An empty Header or Footer prints nothing
  (the word `false` is never printed).
- Switching off **Custom Header & Footer** and then **Save** empties the Header and
  Footer of that POS.
- The preview uses the Header/Footer currently shown on the Settings page,
  but the cashier uses the **saved** ones. Press **Save** after
  changing them, then reload the cashier screen.

---

## 9. Compatibility with the old module and old DmPOS

Tested on a real Odoo 19 with 4 transactions and a frozen clock, compared
with the old module 19.0.18.1.2:

- With the default settings, the **image** receipt sent by the new module is exactly the same
  (byte for byte) as the old module, and the **large receipt** data sent to
  DmPOS is exactly the same too. This test was made before the large receipt default change
  in item (d) below.
- The **text mode** data only differs by two extra style keys (the weight of the number
  line and of THANK YOU), which DmPOS 1.7.3 and 1.8.0 read the same way.
  As a result, the ESC/POS commands sent to the printer are exactly the same with old
  and new DmPOS.
- PCs still using **DmPOS 1.7.3 can still print** with the new
  module.

**Deliberate** differences from the old module:

| | Old module | New module |
|---|---|---|
| (a) **Basic Receipt** | Prints prices | No prices, as Odoo's Basic Receipt intends |
| (b) Empty Odoo fields | The word `false` could be printed | `false` is never printed |
| (c) Text mode receipts | Not counted as printed | Counted as printed like image receipts, so **Edit Payment** is locked after the receipt is printed |
| (d) Bottom right of the large receipt | List Price (+VAT), Discount, TOTAL | **TOTAL DISC.** (formerly called Discount; only when there is a discount) and **TOTAL**. List Price (+VAT) is not printed; tick it in **Set up the large receipt layout** to print it again |

Settings that were changed in the old DmPOS **Receipt Layout** tab **do not carry
over**: the new module starts from the default layout. Set them again in the dialog if
needed.

> **Warning: do not make a module with the old DmPOS Receipt Layout tab
> any more** (Make dm_receipt.zip) and import it. If it happened anyway, Odoo
> accepts that old version **without a warning** and receipts are printed the old
> way again. The settings in Odoo are still saved but not used. Import the new
> `dm_receipt.zip` again ([section 2](#2-installing-and-updating)): everything
> comes back, including the settings already applied.

---

## 10. Removing the module

**Apps** → **POS Receipt Layout** → **Uninstall**, then reload all cashier
screens.

- What is deleted: the option **Large receipt (dot matrix)**, both **Set up the
  … layout** buttons, the layout settings of all POS (also the default for new POS), and
  the module code.
- Sales data is not touched.
- The POS prints Odoo's own receipt again.
- If the module is installed again, the layout settings start from the defaults.

---

## 11. When something goes wrong

| Symptom | Cause and solution |
|---|---|
| The button **Set up the small / large receipt layout** is missing | The module was not imported, or old assets. Check the version in Apps, then **Regenerate Assets** and reload the page ([section 2](#2-installing-and-updating)) |
| *"Choose a Point of Sale at the top of this page first."* | Choose the POS at the top of the Settings page |
| Dialog: *"The settings of this POS cannot be read …"* | The module is not installed completely. Re-import `dm_receipt.zip` ([section 2](#2-installing-and-updating)), then reload the page |
| **Apply** cannot be pressed | A field is marked red. Fix it according to its message |
| *"The large receipt layout does not fit: …"* | The letterhead, closing and footer are too tall for one sheet. Reduce the Header/Footer lines, the customer details, the total lines or the amount in words |
| Changes are not visible at the cashier | Reload the cashier screen. After importing the module: log out/in and close all POS tabs. Header/Footer: did you **Save**? |
| Saved settings damaged (e.g. changed outside the dialog) | Receipts still print: a damaged field uses its default value. Open the dialog, check, then **Apply** to write them again |
| A small receipt with the box *"Simplified receipt: some data could not be read …"* | **Emergency receipt**: Odoo data could not be read completely (usually after an Odoo upgrade). Items and totals are still printed. Report it for a module update |
| Print mode Text, but the receipt comes out as an image | Text mode failed (DmPOS off or an old version, printer problem) so it was printed as an image. Check the DmPOS log. An empty ePos Printer field and the Basic Receipt are always images anyway |
| Red: *"The large receipt could not be printed (…). The receipt was printed in the small format."* | The sale is not held up: the small receipt was printed. The cause is in brackets, e.g. *DmPOS cannot be reached*, *DmPOS refused this Odoo address (tab Odoo & Security)*, or the dot matrix printer is not set up yet (DmPOS User Guide 11j) |
| Red: *The "ePos Printer" field of this POS is empty …* | The POS has **Large receipt** ticked but ePos Printer is empty. Fill in the DmPOS address, **Save**, reopen the POS session |
| The Invoice No. is not printed | The invoice was not made yet, or the server did not answer within 2.5 seconds (the receipt uses the Receipt No.) |
| The Due Date is not printed on the large receipt | Only for credit payments (Customer Account) whose invoice has a due date |
| The **Edit Payment** button is gone | The receipt was already printed. That is intended, the same as Odoo's own receipt |
| Yellow / dialog: **Receipt not printed again** | Since 19.0.21.4 with DmPOS 1.10: the same receipt was just printed, so DmPOS does not print it twice (double receipt guard; small receipts 60 seconds, large receipts a few seconds). For a copy, print again after the seconds mentioned. That receipt is not counted as printed again |
| The receipt layout is back to the old one, the settings dialog has no effect | The old module was imported again ([section 9](#9-compatibility-with-the-old-module-and-old-dmpos)). Import the new `dm_receipt.zip` again |
