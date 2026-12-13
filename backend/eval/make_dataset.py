"""Generate a varied synthetic invoice dataset with exact ground truth.

    python -m eval.make_dataset --out eval/dataset --seed 7

Variety on purpose, so a high score means something:
  - 3 layouts (classic letterhead, boxed table, narrow receipt)
  - 6 currencies, 4 date formats that depend on the country (ISO, UK day-first, US month-first, German dotted)
  - 1-14 line items, multi-page invoices, files holding several invoices
  - scanned copies (rotation, blur, speckle, JPEG artefacts) as JPG, PNG and image-only PDF
  - missing customer or tax lines, so the eval can check that nothing is invented
"""
import argparse
import io
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

COUNTRIES = [
    # (country, currency code, symbol shown, date style, tax name, tax rate, address line)
    ("Ireland", "EUR", "€", "uk", "VAT", 0.23, "4 Grand Canal Quay, Dublin 2, Ireland"),
    ("Germany", "EUR", "€", "de", "MwSt", 0.19, "Friedrichstrasse 68, 10117 Berlin, Germany"),
    ("United Kingdom", "GBP", "£", "uk", "VAT", 0.20, "221 Baker Street, London NW1 6XE, United Kingdom"),
    ("United States", "USD", "USD", "us", "Sales tax", 0.0825, "500 Market Street, San Francisco, CA 94105, USA"),
    ("Bangladesh", "BDT", "BDT", "uk", "VAT", 0.15, "House 12, Road 7, Mohakhali, Dhaka 1212, Bangladesh"),
    ("India", "INR", "INR", "uk", "GST", 0.18, "MG Road, Bengaluru 560001, India"),
    ("Malaysia", "MYR", "RM", "uk", "SST", 0.06, "Jalan Ampang, 50450 Kuala Lumpur, Malaysia"),
]
SUPPLIERS = ["Northwind Traders Ltd", "Brightline Office Supply", "Kestrel Logistics GmbH", "Harbor & Pine Stationers",
             "Meridian Tech Solutions", "Bluepeak Packaging Co", "Lumen Print House", "Delta Facilities Services",
             "Orchard Cleaning Supplies", "Summit Hardware Depot", "Vantage IT Services", "Cobalt Catering Ltd"]
CUSTOMERS = ["Globex Corporation", "Initrode Holdings", "Umbrella Health Ltd", "Stark Industrial Group", "Wayne Logistics",
             "Acorn Care Services", "Riverside Clinics", "Pioneer Home Care"]
ITEMS = ["A4 copy paper (box)", "Toner cartridge, black", "Ergonomic chair", "Standing desk frame", "USB-C dock",
         "27 inch monitor", "Cleaning service, monthly", "Courier delivery", "Network switch, 24 port", "Printed brochures (500)",
         "Software licence, annual", "Catering, staff meeting", "HDMI cable 2m", "Wireless keyboard", "Filing cabinet",
         "Hand sanitiser (5 L)", "Laptop stand", "Webcam HD", "Conference phone", "Labels, roll of 1000"]
# A font with real € and £ glyphs (the built-in Courier has none, so scans would lose the currency).
FONT_FILE = next((f for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                              "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf") if Path(f).exists()), None)
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def fmt_date(d: date, style: str) -> str:
    if style == "uk":
        return d.strftime("%d/%m/%Y")
    if style == "us":
        return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"
    if style == "de":
        return d.strftime("%d.%m.%Y")
    return d.isoformat()


def money(v: float, sym: str) -> str:
    if FONT_FILE is None:  # no glyphs available: print the code so the document still states the currency
        sym = {"€": "EUR", "£": "GBP"}.get(sym, sym)
    s = f"{v:,.2f}"
    return f"{sym} {s}" if len(sym) > 1 else f"{sym}{s}"


def make_invoice(rnd: random.Random, n: int) -> dict:
    country = rnd.choice(COUNTRIES)
    lines = []
    for _ in range(rnd.choice([1, 2, 3, 3, 4, 5, 6, 8, 11, 14])):
        q = rnd.choice([1, 1, 2, 3, 4, 5, 10, 12, 20])
        p = round(rnd.choice([2.5, 4.99, 9.9, 12, 18.5, 24.99, 45, 89, 129, 249, 399, 649]) * rnd.uniform(0.8, 1.2), 2)
        lines.append({"description": rnd.choice(ITEMS), "quantity": q, "unit_price": p, "amount": round(q * p, 2)})
    sub = round(sum(li["amount"] for li in lines), 2)
    has_tax = rnd.random() > 0.15
    tax = round(sub * country[5], 2) if has_tax else None
    total = round(sub + (tax or 0), 2)
    d = date(2025, 1, 1) + timedelta(days=rnd.randrange(330))
    has_customer = rnd.random() > 0.15
    return {
        "invoice_number": rnd.choice(["INV-", "", "SI/", "BL-2025-"]) + str(10000 + n * 7 + rnd.randrange(7)),
        "date": d, "country": country, "supplier_name": rnd.choice(SUPPLIERS),
        "customer_name": rnd.choice(CUSTOMERS) if has_customer else None,
        "lines": lines, "subtotal": sub, "tax": tax, "total": total,
    }


def label(inv: dict) -> dict:
    return {"invoice_number": inv["invoice_number"], "invoice_date": inv["date"].isoformat(),
            "supplier_name": inv["supplier_name"], "customer_name": inv["customer_name"],
            "subtotal": f"{inv['subtotal']:.2f}", "tax": None if inv["tax"] is None else f"{inv['tax']:.2f}",
            "total": f"{inv['total']:.2f}", "currency": inv["country"][1]}


def render(inv: dict, layout: str) -> list[list[str]]:
    """Return pages of text lines for the invoice in the chosen layout."""
    c = inv["country"]
    sym = c[2]
    head = [inv["supplier_name"], c[6], ""]
    if layout == "receipt":
        head = [inv["supplier_name"].upper(), c[6], "", "TAX INVOICE / RECEIPT"]
    meta = [f"Invoice No: {inv['invoice_number']}", f"Date: {fmt_date(inv['date'], c[3])}"]
    if inv["customer_name"]:
        meta.append(f"Bill To: {inv['customer_name']}")
    meta.append(f"Currency: {c[1]}" if layout != "receipt" else "")
    width = 30 if layout == "receipt" else 44
    rows = [f"{'Description':<{width}}{'Qty':>5}{'Price':>12}{'Amount':>13}"]
    for li in inv["lines"]:
        rows.append(f"{li['description'][:width - 1]:<{width}}{li['quantity']:>5}{li['unit_price']:>12,.2f}{li['amount']:>13,.2f}")
    foot = ["", f"{'Subtotal':>{width + 17}}{money(inv['subtotal'], sym):>13}"]
    if inv["tax"] is not None:
        foot.append(f"{c[4] + ' ' + str(round(c[5] * 100, 2)).rstrip('0').rstrip('.') + '%':>{width + 17}}{money(inv['tax'], sym):>13}")
    foot += [f"{'TOTAL DUE':>{width + 17}}{money(inv['total'], sym):>13}", "", "Thank you for your business."]
    body = head + ["INVOICE" if layout != "receipt" else ""] + meta + [""] + rows + foot
    per_page = 34
    if len(body) <= per_page:
        return [body]
    pages, chunk = [], body[:per_page]
    pages.append(chunk + ["", "continued on next page"])
    rest = body[per_page:]
    while rest:
        pages.append([f"{inv['supplier_name']} - Invoice No: {inv['invoice_number']} (continued)", ""] + rest[:per_page])
        rest = rest[per_page:]
    return pages


def _font() -> dict:
    return {"fontname": "mono", "fontfile": FONT_FILE} if FONT_FILE else {"fontname": "cour"}


def write_pdf(path: Path, pages: list[tuple[list[str], str]]):
    doc = pymupdf.open()
    for lines, layout in pages:
        if layout == "receipt":
            page = doc.new_page(width=300, height=842)
            page.insert_text((18, 40), "\n".join(lines), fontsize=6.4, **_font())
        else:
            page = doc.new_page()
            if layout == "boxed":
                page.draw_rect(pymupdf.Rect(36, 36, 559, 806), color=(0.2, 0.2, 0.3), width=1)
                page.draw_rect(pymupdf.Rect(36, 36, 559, 80), color=None, fill=(0.92, 0.93, 0.96))
            page.insert_text((50, 60), "\n".join(lines), fontsize=8.6, **_font())
    doc.save(path)
    doc.close()


def scan(pdf_path: Path, rnd: random.Random) -> list[Image.Image]:
    """Render each page like a phone photo / cheap scan: rotation, blur, speckle, JPEG artefacts."""
    out = []
    with pymupdf.open(pdf_path) as doc:
        for page in doc:
            pix = page.get_pixmap(dpi=rnd.choice([150, 170, 200]))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
            img = img.rotate(rnd.uniform(-2.2, 2.2), fillcolor=255, expand=True)
            px = img.load()
            for _ in range(int(img.width * img.height / 450)):
                px[rnd.randrange(img.width), rnd.randrange(img.height)] = rnd.randrange(90, 220)
            img = img.filter(ImageFilter.GaussianBlur(rnd.uniform(0.3, 0.9)))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=rnd.choice([45, 55, 65]))
            out.append(Image.open(io.BytesIO(buf.getvalue())))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/dataset")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--single", type=int, default=40, help="digital PDFs with one invoice")
    ap.add_argument("--multi", type=int, default=10, help="digital PDFs with three invoices each")
    ap.add_argument("--scanned", type=int, default=20, help="scanned single invoices (JPG / PNG / image PDF)")
    args = ap.parse_args()
    rnd = random.Random(args.seed)
    out = Path(args.out)
    files = out / "files"
    files.mkdir(parents=True, exist_ok=True)
    labels, n = [], 0

    def next_inv():
        nonlocal n
        n += 1
        return make_invoice(rnd, n)

    for i in range(args.single):
        inv, layout = next_inv(), rnd.choice(["classic", "boxed", "receipt"])
        name = f"synthetic_{i:03d}.pdf"
        write_pdf(files / name, [(p, layout) for p in render(inv, layout)])
        labels.append({"file": name, "source": "synthetic", "invoices": [label(inv)]})
    for i in range(args.multi):
        invs = [next_inv() for _ in range(3)]
        layout = rnd.choice(["classic", "boxed"])
        name = f"synthetic_batch_{i:02d}.pdf"
        write_pdf(files / name, [(p, layout) for inv in invs for p in render(inv, layout)])
        labels.append({"file": name, "source": "synthetic", "invoices": [label(x) for x in invs]})
    tmp = out / "_tmp.pdf"
    for i in range(args.scanned):
        inv, layout = next_inv(), rnd.choice(["classic", "boxed", "receipt"])
        write_pdf(tmp, [(p, layout) for p in render(inv, layout)])
        imgs = scan(tmp, rnd)
        kind = ["jpg", "png", "pdf"][i % 3]
        name = f"scanned_{i:03d}.{kind}"
        if kind == "pdf":
            doc = pymupdf.open()
            for img in imgs:
                buf = io.BytesIO(); img.save(buf, format="JPEG", quality=70)
                page = doc.new_page(width=img.width * 72 / 170, height=img.height * 72 / 170)
                page.insert_image(page.rect, stream=buf.getvalue())
            doc.save(files / name); doc.close()
        elif len(imgs) > 1:  # multi-page scans become a single tall image is unrealistic; use the first page set as TIFF
            name = name.rsplit(".", 1)[0] + ".tiff"
            imgs[0].save(files / name, save_all=True, append_images=imgs[1:])
        else:
            imgs[0].save(files / name, quality=70) if kind == "jpg" else imgs[0].save(files / name)
        labels.append({"file": name, "source": "synthetic-scan", "invoices": [label(inv)]})
    tmp.unlink(missing_ok=True)
    (out / "labels.json").write_text(json.dumps(labels, indent=1))
    total = sum(len(x["invoices"]) for x in labels)
    print(f"{len(labels)} files, {total} invoices, {total * 8} labelled fields -> {out}")


if __name__ == "__main__":
    main()
