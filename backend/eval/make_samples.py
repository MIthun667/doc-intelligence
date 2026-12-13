"""Generate a small labeled sample set with known ground truth.

    python -m eval.make_samples --out eval/samples

Creates:
  acme_batch.pdf      digital PDF, 3 invoices on 4 pages (one spans two pages)
  scanned_initech.pdf image-only PDF (no text layer), slightly rotated and noisy -> OCR / vision path
  ledger.xlsx         accounts ledger with the same invoices; one row has a data-entry error
  labels.json         ground truth in the eval format
"""
import argparse
import io
import json
import random
from pathlib import Path

import pandas as pd
import pymupdf
from PIL import Image, ImageDraw, ImageFilter, ImageFont

INVOICES = [
    {"invoice_number": "ACM-2025-0141", "invoice_date": "2025-04-02", "supplier_name": "ACME Office Supplies Ltd",
     "customer_name": "Globex Corporation", "currency": "EUR", "tax_rate": 0.20,
     "lines": [("A4 copy paper, box of 5 reams", 10, 24.50), ("Ballpoint pens, pack of 50", 4, 12.00),
               ("Desk organiser", 3, 18.90)]},
    {"invoice_number": "ACM-2025-0142", "invoice_date": "2025-04-09", "supplier_name": "ACME Office Supplies Ltd",
     "customer_name": "Globex Corporation", "currency": "EUR", "tax_rate": 0.20,
     "lines": [(f"Ergonomic office chair, model {m}", 1, p) for m, p in
               [("E-100", 189.00), ("E-200", 249.00), ("E-300", 319.00), ("E-400", 359.00), ("E-500", 429.00),
                ("E-600", 469.00), ("E-700", 499.00), ("E-800", 529.00), ("E-900", 589.00), ("E-1000", 649.00)]]
              + [("Assembly service", 10, 15.00)]},
    {"invoice_number": "ACM-2025-0150", "invoice_date": "2025-04-21", "supplier_name": "ACME Office Supplies Ltd",
     "customer_name": "Globex Corporation", "currency": "EUR", "tax_rate": 0.20,
     "lines": [("Printer toner, black", 6, 64.99)]},
    {"invoice_number": "IT-88213", "invoice_date": "2025-05-06", "supplier_name": "Initech Hardware GmbH",
     "customer_name": "Globex Corporation", "currency": "EUR", "tax_rate": 0.19,
     "lines": [("27 inch monitor", 2, 219.00), ("USB-C docking station", 2, 145.50), ("HDMI cable 2m", 4, 9.90)]},
]


def totals(inv):
    sub = round(sum(q * p for _, q, p in inv["lines"]), 2)
    tax = round(sub * inv["tax_rate"], 2)
    return sub, tax, round(sub + tax, 2)


def invoice_lines(inv) -> list[str]:
    sub, tax, total = totals(inv)
    out = [inv["supplier_name"], "12 Commerce Street, Dublin, Ireland", "",
           "INVOICE", f"Invoice No: {inv['invoice_number']}", f"Invoice Date: {inv['invoice_date']}",
           f"Bill To: {inv['customer_name']}", "", f"{'Description':<44}{'Qty':>5}{'Unit':>11}{'Amount':>12}"]
    for d, q, p in inv["lines"]:
        out.append(f"{d:<44}{q:>5}{p:>11.2f}{q * p:>12.2f}")
    out += ["", f"{'Subtotal':>60}{sub:>12.2f}", f"{'VAT ' + str(int(inv['tax_rate'] * 100)) + '%':>60}{tax:>12.2f}",
            f"{'Total (EUR)':>60}{total:>12.2f}", "", "Payment terms: 30 days. Thank you for your business."]
    return out


def digital_pdf(path: Path):
    doc = pymupdf.open()
    for inv in INVOICES[:3]:
        lines = invoice_lines(inv)
        # the long invoice spills onto a second page, like real multi-page invoices
        chunks = [lines[:15], ["(continued) Invoice No: " + inv["invoice_number"], ""] + lines[15:]] \
            if len(lines) > 22 else [lines]
        for chunk in chunks:
            page = doc.new_page()
            page.insert_text((50, 60), "\n".join(chunk), fontname="cour", fontsize=9.5)
    doc.save(path)


def scanned_pdf(path: Path):
    img = Image.new("L", (1700, 2200), 255)
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=26)
    y = 120
    for line in invoice_lines(INVOICES[3]):
        draw.text((90, y), line, fill=0, font=font)
        y += 42
    rnd = random.Random(7)
    for _ in range(4000):  # scanner speckle
        draw.point((rnd.randrange(1700), rnd.randrange(2200)), fill=rnd.randrange(80, 200))
    img = img.rotate(1.2, fillcolor=255, expand=False).filter(ImageFilter.GaussianBlur(0.8))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=55)
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_image(page.rect, stream=buf.getvalue())  # image only: no text layer
    doc.save(path)


def ledger(path: Path):
    rows = []
    for inv in INVOICES:
        sub, tax, total = totals(inv)
        rows.append([inv["invoice_number"], inv["invoice_date"], inv["supplier_name"], sub, tax, total, inv["currency"]])
    rows[1][5] = round(rows[1][5] - 90, 2)  # data-entry error in the ledger for ACM-2025-0142
    with pd.ExcelWriter(path) as w:
        pd.DataFrame([["Globex Corporation - Accounts payable ledger, Q2 2025"]]).to_excel(
            w, sheet_name="AP Ledger", header=False, index=False)
        pd.DataFrame(rows, columns=["Invoice No", "Invoice Date", "Supplier", "Net Amount", "VAT", "Total", "Currency"]
                     ).to_excel(w, sheet_name="AP Ledger", startrow=3, index=False)
        pd.DataFrame({"Note": ["Exported from ERP"]}).to_excel(w, sheet_name="Notes", index=False)


def labels() -> list[dict]:
    def gold(inv):
        sub, tax, total = totals(inv)
        return {k: inv[k] for k in ("invoice_number", "invoice_date", "supplier_name", "customer_name", "currency")} \
            | {"subtotal": f"{sub:.2f}", "tax": f"{tax:.2f}", "total": f"{total:.2f}"}
    def ledger_gold(i, inv):
        # The ledger is labeled with what it *says* (including the keyed-in error): the eval measures
        # reading accuracy; catching the error is the validator's and the agent's job.
        g = gold(inv) | {"customer_name": None}  # the ledger has no customer column
        if i == 1:
            g["total"] = f"{totals(inv)[2] - 90:.2f}"
        return g
    return [{"file": "acme_batch.pdf", "invoices": [gold(i) for i in INVOICES[:3]]},
            {"file": "scanned_initech.pdf", "invoices": [gold(INVOICES[3])]},
            {"file": "ledger.xlsx", "invoices": [ledger_gold(i, inv) for i, inv in enumerate(INVOICES)]}]


def write_labels(out: Path):
    (out / "labels.json").write_text(json.dumps(labels(), indent=2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/samples")
    out = Path(ap.parse_args().out)
    (out / "files").mkdir(parents=True, exist_ok=True)
    digital_pdf(out / "files" / "acme_batch.pdf")
    scanned_pdf(out / "files" / "scanned_initech.pdf")
    ledger(out / "files" / "ledger.xlsx")
    write_labels(out)
    for inv in INVOICES:
        print(inv["invoice_number"], *totals(inv))


if __name__ == "__main__":
    main()
