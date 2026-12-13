"""Score extracted receipts against the SROIE answer files (company, date, total)."""
import json, re, sys, urllib.request
from datetime import datetime
from difflib import SequenceMatcher

get = lambda p: json.load(urllib.request.urlopen("http://localhost:8000" + p))
SOURCES = {"receipt_000.jpg": ["000"], "receipt_001.jpg": ["001"], "receipt_002.jpg": ["002"], "receipt_003.jpg": ["003"],
           "receipt_004.png": ["004"], "receipt_007.jpg": ["007"], "receipts_005_006.tiff": ["005", "006"]}

def norm(s): return re.sub(r"[^A-Z0-9]", "", (s or "").upper())
def iso(d):
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%Y-%m-%d", "%d %b %Y", "%d-%b-%Y"):
        try: return datetime.strptime(d.strip(), fmt).date().isoformat()
        except ValueError: pass
    return d

docs = {d["filename"]: d for d in get("/api/documents?limit=200")}
score = {"company": 0, "date": 0, "total": 0}; n = 0
for fname, keys in SOURCES.items():
    invs = get(f"/api/documents/{docs[fname]['id']}/results")["invoices"]
    for k in keys:
        gold = json.load(open(f"sroie_keys/receipt_{k}.json")); n += 1
        # pair by best supplier similarity (multi-page TIFF has two receipts)
        inv = max(invs, key=lambda i: SequenceMatcher(None, norm(i["supplier_name"]), norm(gold["company"])).ratio(), default={})
        c = SequenceMatcher(None, norm(inv.get("supplier_name")), norm(gold["company"])).ratio() >= 0.9
        d = (inv.get("invoice_date") or "") == iso(gold["date"])
        t = inv.get("total") is not None and abs(float(inv["total"]) - float(gold["total"])) < 0.01
        score["company"] += c; score["date"] += d; score["total"] += t
        print(f"{k}: company {'OK ' if c else 'BAD'} {inv.get('supplier_name')!r:42} want {gold['company']!r}")
        print(f"     date    {'OK ' if d else 'BAD'} {inv.get('invoice_date')!r:42} want {iso(gold['date'])!r}")
        print(f"     total   {'OK ' if t else 'BAD'} {inv.get('total')!r:42} want {gold['total']!r}")
print(f"\nSROIE receipts ({n}): " + ", ".join(f"{k} {v}/{n}" for k, v in score.items()),
      f"| overall {sum(score.values())}/{3*n} = {sum(score.values())/(3*n):.0%}")
