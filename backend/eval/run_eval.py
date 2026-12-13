"""Measure real extraction accuracy, speed, success and failure rate on a labeled dataset.

Dataset layout:
    eval/dataset/files/<any supported files>
    eval/dataset/labels.json   (see labels.example.json)

Run (spends API credits - one extraction call per invoice segment):
    python -m eval.run_eval --dataset eval/dataset --out eval/results
Writes results.json (per-document detail) and report.md (summary tables).
"""
import argparse
import json
import statistics
import time
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from app import llm
from app.pipeline import extract, ocr, pdf_text, segment, spreadsheet
from app.pipeline.ingest import inspect_bytes
from app.pipeline.runner import _ocr_or_vision
from app.pipeline.validate import normalize_invoice_number

FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name",
          "subtotal", "tax", "total", "currency"]
MONEY = {"subtotal", "tax", "total"}


def pages_for(path: Path, file_type: str) -> list[tuple[int, str]]:
    if file_type == "pdf":
        out = []
        for p in pdf_text.iter_pages(str(path)):
            text = _ocr_or_vision(p.image_png)[0] if p.needs_ocr and p.image_png else p.text
            out.append((p.page_no, text))
        return out
    if file_type == "image":
        return [(n, _ocr_or_vision(ocr.image_to_png_bytes(f))[0]) for n, f in ocr.iter_image_frames(str(path))]
    raise ValueError(file_type)


def predict(path: Path) -> list[dict]:
    info = inspect_bytes(path.read_bytes(), path.name)
    if info.file_type in ("csv", "xlsx", "xls"):
        rows = []
        for sh in spreadsheet.read_sheets(str(path), info.file_type):
            rows += [{k: (str(v) if v is not None else None) for k, v in r.values.items()}
                     for r in spreadsheet.extract_invoices(sh)]
        return rows
    pages = [p for p in pages_for(path, info.file_type) if p[1].strip()]
    by_no = dict(pages)
    preds = []
    for sg in segment.segment_pages(pages):
        seg = [(n, by_no[n]) for n in range(sg.page_start, sg.page_end + 1) if n in by_no]
        preds += [i.model_dump() for i in extract.extract_invoices(seg).invoices]
    return preds


def same(field: str, pred, gold) -> bool:
    if gold is None:
        return pred in (None, "")          # correct abstention is rewarded; invention is not
    if pred in (None, ""):
        return False
    if field in MONEY:
        try:
            return abs(Decimal(str(pred)) - Decimal(str(gold))) <= Decimal("0.01")
        except InvalidOperation:
            return False
    if field == "invoice_number":
        return normalize_invoice_number(str(pred)) == normalize_invoice_number(str(gold))
    return " ".join(str(pred).lower().split()) == " ".join(str(gold).lower().split())


def match_invoices(preds: list[dict], golds: list[dict]) -> list[tuple[dict | None, dict]]:
    """Pair each gold invoice with the prediction that has the same invoice number (else by order)."""
    pairs, used = [], set()
    for i, g in enumerate(golds):
        idx = next((j for j, p in enumerate(preds) if j not in used and g.get("invoice_number")
                    and same("invoice_number", p.get("invoice_number"), g["invoice_number"])), None)
        if idx is None:
            idx = i if i < len(preds) and i not in used else None
        if idx is not None:
            used.add(idx)
        pairs.append((preds[idx] if idx is not None else None, g))
    return pairs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="eval/dataset")
    ap.add_argument("--out", default="eval/results")
    args = ap.parse_args()
    root, out = Path(args.dataset), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    labels = json.loads((root / "labels.json").read_text())

    per_field = {f: [0, 0] for f in FIELDS}   # correct, total
    docs, times, ok, failed = [], [], 0, 0
    exact_invoices = total_invoices = hallucinations = abstain_slots = 0
    for item in labels:
        path = root / "files" / item["file"]
        t0 = time.perf_counter()
        try:
            preds = predict(path)
            ok += 1
            error = None
        except Exception as e:
            preds, error = [], f"{type(e).__name__}: {e}"
            failed += 1
        elapsed = time.perf_counter() - t0
        times.append(elapsed)
        golds = item.get("invoices", [])
        detail = []
        for pred, gold in match_invoices(preds, golds):
            total_invoices += 1
            fields_ok = {}
            for f in FIELDS:
                p = pred.get(f) if pred else None
                good = same(f, p, gold.get(f))
                fields_ok[f] = good
                per_field[f][0] += good
                per_field[f][1] += 1
                if gold.get(f) is None:
                    abstain_slots += 1
                    hallucinations += p not in (None, "")
            exact_invoices += all(fields_ok.values())
            detail.append({"gold": gold, "pred": pred, "fields_correct": fields_ok})
        docs.append({"file": item["file"], "type": path.suffix.lstrip(".").lower(), "seconds": round(elapsed, 2), "error": error,
                     "predicted_invoices": len(preds), "gold_invoices": len(golds), "invoices": detail})

    n = len(labels)
    summary = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "model": extract.get_settings().extraction_model,
        "auth_mode": llm.resolve_auth(),
        "documents": n, "success_rate": ok / n if n else 0, "failure_rate": failed / n if n else 0,
        "invoices": total_invoices,
        "invoice_exact_match": exact_invoices / total_invoices if total_invoices else 0,
        "field_accuracy": {f: c / t if t else None for f, (c, t) in per_field.items()},
        "overall_field_accuracy": sum(c for c, _ in per_field.values()) / max(1, sum(t for _, t in per_field.values())),
        "hallucination_rate_on_absent_fields": hallucinations / abstain_slots if abstain_slots else None,
        "absent_field_slots": abstain_slots, "invented_values": hallucinations,
        "fields_scored": sum(t for _, t in per_field.values()),
        "seconds_per_document": {"mean": statistics.mean(times) if times else 0,
                                 "median": statistics.median(times) if times else 0,
                                 "max": max(times) if times else 0},
    }
    (out / "results.json").write_text(json.dumps({"summary": summary, "documents": docs}, indent=2, default=str))
    (out / "report.md").write_text(render(summary, docs))
    print(json.dumps(summary, indent=2))


def render(s: dict, docs: list[dict]) -> str:
    pct = lambda v: "n/a" if v is None else f"{v:.1%}"  # noqa: E731
    lines = [f"# Evaluation report ({s['run_at']})", "",
             f"Model: `{s['model']}` · auth: `{s['auth_mode']}` · {s['documents']} documents, "
             f"{s['invoices']} invoices, {s['fields_scored']} labeled fields", "",
             "| Metric | Value |", "|---|---|",
             f"| Documents | {s['documents']} |", f"| Document success rate | {pct(s['success_rate'])} |",
             f"| Document failure rate | {pct(s['failure_rate'])} |", f"| Invoices | {s['invoices']} |",
             f"| Invoice exact match (all 8 fields) | {pct(s['invoice_exact_match'])} |",
             f"| Overall field accuracy | {pct(s['overall_field_accuracy'])} |",
             f"| Invented values on fields absent from the document | {pct(s['hallucination_rate_on_absent_fields'])} "
             f"({s['invented_values']} of {s['absent_field_slots']}) |",
             f"| Seconds per document (mean / median / max) | {s['seconds_per_document']['mean']:.1f} / "
             f"{s['seconds_per_document']['median']:.1f} / {s['seconds_per_document']['max']:.1f} |",
             "", "## Accuracy by field", "", "| Field | Accuracy |", "|---|---|"]
    lines += [f"| {f} | {pct(v)} |" for f, v in s["field_accuracy"].items()]
    lines += ["", "## Per document", "", "| File | Type | Seconds | Invoices found / labeled | Fields correct | Error |",
              "|---|---|---|---|---|---|"]
    for d in docs:
        good = sum(sum(i["fields_correct"].values()) for i in d["invoices"])
        tot = sum(len(i["fields_correct"]) for i in d["invoices"])
        lines.append(f"| {d['file']} | {d['type']} | {d['seconds']} | {d['predicted_invoices']} / "
                     f"{d['gold_invoices']} | {good}/{tot} | {d['error'] or ''} |")
    misses = [(d["file"], i["gold"].get("invoice_number"), f) for d in docs for i in d["invoices"]
              for f, ok in i["fields_correct"].items() if not ok]
    if misses:
        lines += ["", "## Wrong or missing fields", ""] + [f"- `{f}` invoice {n}: {fld}" for f, n, fld in misses]
    failures = [d for d in docs if d["error"]]
    if failures:
        lines += ["", "## Failed documents", ""] + [f"- `{d['file']}`: {d['error']}" for d in failures]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
