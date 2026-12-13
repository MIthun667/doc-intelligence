"""End-to-end evaluation through the running system (API + workers + Claude), with ground truth.

    python -m eval.run_api_eval --api http://localhost:8000 --out eval/results_full

Uploads every labelled file at once (which also load-tests the queue and workers), waits for processing,
then scores what the system extracted. The headline number is accuracy on AUTO-APPROVED invoices: the data
the system would put into the books without a person. Everything else goes to review by design.

Datasets:
  eval/dataset/labels.json          synthetic invoices, all 8 fields labelled (make_dataset.py)
  eval/real/files + sroie_keys/*.json   SROIE receipts, company / date / total labelled
"""
import argparse
import json
import math
import re
import statistics
import time
import urllib.request
from datetime import datetime
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"]
MONEY = {"subtotal", "tax", "total"}


# ---------------------------------------------------------------- HTTP helpers (stdlib only)

def http(api: str, path: str, method: str = "GET", body: bytes | None = None, headers: dict | None = None):
    req = urllib.request.Request(api + path, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=300) as r:
        return json.loads(r.read() or b"null")


def upload(api: str, paths: list[Path]) -> list[dict]:
    boundary = "----evalboundary7MA4YWxkTrZu0gW"
    parts = []
    for p in paths:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{p.name}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n".encode() + p.read_bytes() + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    return http(api, "/api/documents", "POST", body, {"Content-Type": f"multipart/form-data; boundary={boundary}"})


# ---------------------------------------------------------------- labels

def iso(d: str | None) -> str | None:
    """Normalise the many date spellings in the SROIE answer files (day-first is the Malaysian norm;
    month-first is tried only when day-first is impossible, e.g. 12/28/2017)."""
    if not d:
        return None
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y", "%Y-%m-%d", "%d %b %Y", "%d-%b-%Y", "%d.%m.%Y",
                "%d %b %y", "%d-%b-%y", "%d%b%Y", "%Y%m%d", "%m/%d/%Y", "%m-%d-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(d.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return d.strip()


def load_labels(limit_sroie: int | None) -> list[dict]:
    items = []
    syn = ROOT / "dataset" / "labels.json"
    if syn.exists():
        for x in json.loads(syn.read_text()):
            items.append({**x, "path": ROOT / "dataset" / "files" / x["file"], "fields": FIELDS})
    keys = sorted((ROOT / "real" / "sroie_keys").glob("receipt_*.json"))[:limit_sroie]
    for k in keys:
        g = json.loads(k.read_text())
        f = ROOT / "real" / "files" / (k.stem + ".jpg")
        if f.exists():
            gold = {"supplier_name": g.get("company"), "invoice_date": iso(g.get("date")), "total": g.get("total")}
            # An empty SROIE label means the annotation is missing, not that the receipt lacks the value: skip it.
            fields = [k for k, v in gold.items() if v not in (None, "")]
            items.append({"file": f.name, "path": f, "source": "sroie-receipt", "fields": fields, "invoices": [gold]})
    return items


# ---------------------------------------------------------------- scoring

def norm(s) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def correct(field: str, pred, gold, source: str) -> bool:
    if gold in (None, ""):
        return pred in (None, "")  # leaving an absent field empty is right; filling it in is an invented value
    if pred in (None, ""):
        return False
    if field in MONEY:
        try:  # labels carry symbols such as "$8.20" or "RM 3.90"
            return abs(Decimal(str(pred)) - Decimal(re.sub(r"[^0-9.\-]", "", str(gold)))) <= Decimal("0.01")
        except InvalidOperation:
            return False
    if field == "invoice_number":
        return norm(pred).lstrip("0") == norm(gold).lstrip("0")
    if field in ("invoice_date", "currency"):
        return str(pred).strip().upper() == str(gold).strip().upper()
    if source == "sroie-receipt":
        # SROIE company labels differ in punctuation/spacing conventions; allow near-identical strings
        return norm(pred) == norm(gold) or SequenceMatcher(None, norm(pred), norm(gold)).ratio() >= 0.9
    return norm(pred) == norm(gold)


def match(preds: list[dict], golds: list[dict]) -> list[tuple[dict | None, dict]]:
    used, out = set(), []
    for g in golds:
        best, best_score = None, 0.0
        for i, p in enumerate(preds):
            if i in used:
                continue
            score = 0.0
            if g.get("invoice_number") and norm(p.get("invoice_number")) == norm(g["invoice_number"]):
                score += 2
            score += SequenceMatcher(None, norm(p.get("supplier_name")), norm(g.get("supplier_name"))).ratio()
            if g.get("total") and p.get("total") and correct("total", p["total"], g["total"], ""):
                score += 1
            if score > best_score:
                best, best_score = i, score
        if best is not None and best_score >= 0.6:
            used.add(best)
            out.append((preds[best], g))
        else:
            out.append((None, g))
    return out


def wilson_lower(k: int, n: int, z: float = 1.96) -> float:
    """95% lower confidence bound for a proportion (how sure we can be accuracy is at least this)."""
    if n == 0:
        return 0.0
    p = k / n
    return (p + z * z / (2 * n) - z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / (1 + z * z / n)


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--out", default=str(ROOT / "results_full"))
    ap.add_argument("--sroie", type=int, default=None, help="limit number of SROIE receipts")
    ap.add_argument("--batch", type=int, default=25)
    ap.add_argument("--reprocess", action="store_true", help="re-read files that were already uploaded")
    ap.add_argument("--score-only", action="store_true",
                    help="re-score already processed documents; keep the timing measured by the previous run")
    args = ap.parse_args()
    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    items = load_labels(args.sroie)
    print(f"{len(items)} files, {sum(len(i['invoices']) for i in items)} labelled invoices")
    agent_before = http(args.api, "/api/agent-runs/stats")

    # ---- upload everything at once (load test) ----
    t0 = time.time()
    by_name = {}
    for i in range(0, len(items), args.batch):
        chunk = items[i:i + args.batch]
        for res in upload(args.api, [c["path"] for c in chunk]):
            by_name[res["filename"]] = res
    upload_s = time.time() - t0
    for it in items:
        res = by_name.get(it["file"])
        it["doc_id"] = res["document"]["id"] if res and res.get("document") else None
        it["upload_error"] = res.get("error") if res else "not uploaded"
        if res and res.get("duplicate") and args.reprocess:
            http(args.api, f"/api/documents/{it['doc_id']}/reprocess", "POST")
    print(f"uploaded in {upload_s:.1f}s; processing...")

    # ---- wait ----
    pending = {it["doc_id"] for it in items if it["doc_id"]}
    last = None
    while pending:
        docs = {d["id"]: d for d in http(args.api, "/api/documents?limit=200")}
        # documents beyond the first 200 are polled individually
        for did in list(pending):
            d = docs.get(did) or http(args.api, f"/api/documents/{did}")
            if d["status"] not in ("queued", "processing"):
                pending.discard(did)
        if len(pending) != last:
            print(f"  {len(pending)} still processing ({time.time() - t0:.0f}s)")
            last = len(pending)
        if pending:
            time.sleep(5)
    wall_s = time.time() - t0
    agent_after = http(args.api, "/api/agent-runs/stats")

    # ---- score ----
    rows, doc_times = [], []
    totals = {"all": [0, 0], "auto": [0, 0], "review": [0, 0]}
    per_field = {f: [0, 0] for f in FIELDS}
    per_source: dict[str, list[int]] = {}
    invented = absent = 0
    inv_total = inv_auto = inv_auto_exact = inv_found = 0
    failed_docs, errors = 0, []
    for it in items:
        if not it["doc_id"]:
            failed_docs += 1; errors.append((it["file"], it["upload_error"])); continue
        d = http(args.api, f"/api/documents/{it['doc_id']}")
        if d["status"] == "failed":
            failed_docs += 1; errors.append((it["file"], d["error"]))
        latest = {}
        for j in d["jobs"]:
            if j["stage"]:
                latest[j["stage"]] = j["duration_ms"] or 0
        doc_times.append(sum(latest.values()) / 1000)
        preds = http(args.api, f"/api/documents/{it['doc_id']}/results")["invoices"]
        for pred, gold in match(preds, it["invoices"]):
            inv_total += 1
            inv_found += pred is not None
            auto = pred is not None and not pred["needs_review"]
            inv_auto += auto
            ok_all = True
            fields_out = {}
            for f in it["fields"]:
                p = pred.get(f) if pred else None
                good = correct(f, p, gold.get(f), it["source"])
                ok_all &= good
                fields_out[f] = {"pred": p, "gold": gold.get(f), "ok": good}
                totals["all"][0] += good; totals["all"][1] += 1
                bucket = "auto" if auto else "review"
                totals[bucket][0] += good; totals[bucket][1] += 1
                per_field[f][0] += good; per_field[f][1] += 1
                per_source.setdefault(it["source"], [0, 0])
                per_source[it["source"]][0] += good; per_source[it["source"]][1] += 1
                if gold.get(f) in (None, ""):
                    absent += 1; invented += p not in (None, "")
            inv_auto_exact += auto and ok_all
            rows.append({"file": it["file"], "source": it["source"], "auto_approved": auto, "found": pred is not None,
                         "confidence": pred.get("field_confidence") if pred else None, "fields": fields_out})

    acc = lambda k: totals[k][0] / totals[k][1] if totals[k][1] else None  # noqa: E731
    auto_wrong = [r for r in rows if r["auto_approved"] and not all(v["ok"] for v in r["fields"].values())]
    summary = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "documents": len(items), "invoices": inv_total, "labelled_fields": totals["all"][1],
        "document_success_rate": (len(items) - failed_docs) / len(items), "document_failure_rate": failed_docs / len(items),
        "invoices_found": inv_found / inv_total if inv_total else None,
        "straight_through_rate": inv_auto / inv_total if inv_total else None,
        "auto_approved_field_accuracy": acc("auto"),
        "auto_approved_fields": totals["auto"][1],
        "auto_approved_accuracy_95pct_lower_bound": wilson_lower(*totals["auto"]),
        "auto_approved_invoice_exact": inv_auto_exact / inv_auto if inv_auto else None,
        "overall_field_accuracy": acc("all"),
        "review_queue_field_accuracy": acc("review"),
        "invented_values_on_absent_fields": f"{invented} of {absent}",
        "per_field_accuracy": {f: (c / t if t else None) for f, (c, t) in per_field.items()},
        "per_source_accuracy": {s: c / t for s, (c, t) in per_source.items()},
        "wall_clock_seconds": round(wall_s, 1),
        "throughput_docs_per_minute": round(len(items) / (wall_s / 60), 1),
        "seconds_per_document": {"mean": round(statistics.mean(doc_times), 1), "median": round(statistics.median(doc_times), 1),
                                 "p95": round(sorted(doc_times)[int(len(doc_times) * 0.95) - 1], 1), "max": round(max(doc_times), 1)},
        "agent_runs": agent_after["runs"] - agent_before["runs"],
        "agent_cost_usd": round(agent_after["cost_usd"] - agent_before["cost_usd"], 2),
    }
    if args.score_only and (out / "results.json").exists():
        prev = json.loads((out / "results.json").read_text())["summary"]
        for k in ("wall_clock_seconds", "throughput_docs_per_minute", "agent_runs", "agent_cost_usd", "run_at"):
            summary[k] = prev[k]
        summary["rescored_at"] = datetime.now().isoformat(timespec="seconds")
    (out / "results.json").write_text(json.dumps({"summary": summary, "errors": errors, "auto_approved_mistakes": auto_wrong,
                                                  "rows": rows}, indent=1, default=str))
    (out / "report.md").write_text(render(summary, errors, auto_wrong))
    print(json.dumps(summary, indent=2))


def render(s: dict, errors: list, auto_wrong: list) -> str:
    pct = lambda v: "n/a" if v is None else f"{v:.1%}"  # noqa: E731
    L = [f"# Evaluation report ({s['run_at']})", "",
         f"{s['documents']} documents, {s['invoices']} labelled invoices, {s['labelled_fields']} labelled fields. "
         "All files were uploaded at once through the API, so the timing figures are a load test as well.", "",
         "## Headline", "",
         "| Metric | Result |", "|---|---|",
         f"| Accuracy on auto-approved invoices (fields) | **{pct(s['auto_approved_field_accuracy'])}** of {s['auto_approved_fields']} fields |",
         f"| 95% lower bound for that accuracy | {pct(s['auto_approved_accuracy_95pct_lower_bound'])} |",
         f"| Auto-approved invoices with every field right | {pct(s['auto_approved_invoice_exact'])} |",
         f"| Straight-through rate (approved without a person) | {pct(s['straight_through_rate'])} |",
         f"| Document success rate | {pct(s['document_success_rate'])} |",
         f"| Document failure rate | {pct(s['document_failure_rate'])} |", "",
         "## Accuracy", "", "| Metric | Result |", "|---|---|",
         f"| All fields, before review | {pct(s['overall_field_accuracy'])} |",
         f"| Fields of invoices sent to review | {pct(s['review_queue_field_accuracy'])} |",
         f"| Invoices found | {pct(s['invoices_found'])} |",
         f"| Invented values on fields absent from the document | {s['invented_values_on_absent_fields']} |", "",
         "| Field | Accuracy |", "|---|---|"] + [f"| {f} | {pct(v)} |" for f, v in s["per_field_accuracy"].items() if v is not None] + [
         "", "| Source | Accuracy |", "|---|---|"] + [f"| {k} | {pct(v)} |" for k, v in s["per_source_accuracy"].items()] + [
         "", "## Speed and load", "", "| Metric | Result |", "|---|---|",
         f"| Wall-clock time for all documents | {s['wall_clock_seconds']} s |",
         f"| Throughput | {s['throughput_docs_per_minute']} documents per minute |",
         f"| Pipeline time per document (mean / median / p95 / max) | {s['seconds_per_document']['mean']} / {s['seconds_per_document']['median']} / "
         f"{s['seconds_per_document']['p95']} / {s['seconds_per_document']['max']} s |",
         f"| Agent runs (referee, cross-checks) | {s['agent_runs']} |", f"| Agent cost reported by the SDK | ${s['agent_cost_usd']} |"]
    if auto_wrong:
        L += ["", "## Auto-approved invoices with a wrong field", ""]
        for r in auto_wrong:
            bad = [f"{f}: got {v['pred']!r}, expected {v['gold']!r}" for f, v in r["fields"].items() if not v["ok"]]
            L.append(f"- `{r['file']}`: " + "; ".join(bad))
    if errors:
        L += ["", "## Failed documents", ""] + [f"- `{f}`: {e}" for f, e in errors]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
