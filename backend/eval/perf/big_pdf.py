"""Large-document load test.

    # build a 1000-page PDF of ~5-page invoices
    python -m eval.perf.big_pdf build --pages 1000 --out eval/perf/big_1000.pdf
    # time the non-AI stages locally (text extraction + invoice segmentation), no Claude calls
    python -m eval.perf.big_pdf stages eval/perf/big_1000.pdf
    # full end-to-end run through the API, workers and Claude (uses your Claude quota)
    python -m eval.perf.big_pdf api eval/perf/big_200.pdf --api http://localhost:8000
"""
import argparse
import json
import random
import time
import urllib.request
from pathlib import Path

from eval.make_dataset import label, make_invoice, render, write_pdf


def build(pages: int, out: Path, seed: int = 11) -> dict:
    rnd = random.Random(seed)
    doc_pages, labels, n = [], [], 0
    while len(doc_pages) < pages:
        n += 1
        inv = make_invoice(rnd, n)
        # long invoices: 60-180 lines spread over several pages, like real supplier statements
        inv["lines"] = [dict(li) for li in inv["lines"] for _ in range(rnd.randint(12, 30))][: rnd.randint(60, 180)]
        inv["subtotal"] = round(sum(li["amount"] for li in inv["lines"]), 2)
        inv["tax"] = round(inv["subtotal"] * inv["country"][5], 2) if inv["tax"] is not None else None
        inv["total"] = round(inv["subtotal"] + (inv["tax"] or 0), 2)
        layout = rnd.choice(["classic", "boxed"])
        for p in render(inv, layout):
            doc_pages.append((p, layout))
        labels.append(label(inv))
    # Never cut the last invoice off mid-way (its total would not be printed): keep whole invoices, so the
    # file can be a few pages longer than asked.
    write_pdf(out, doc_pages)
    meta = {"pages": len(doc_pages), "invoices": len(labels), "labels": labels}
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1))
    return meta


def stages(path: Path) -> dict:
    from app.pipeline import pdf_text, segment
    t0 = time.perf_counter()
    pages = [(p.page_no, p.text) for p in pdf_text.iter_pages(str(path))]
    t_text = time.perf_counter() - t0
    t1 = time.perf_counter()
    segs = segment.segment_pages(pages)
    t_seg = time.perf_counter() - t1
    return {"pages": len(pages), "segments": len(segs), "text_seconds": round(t_text, 2),
            "pages_per_second_text": round(len(pages) / t_text, 1), "segment_seconds": round(t_seg, 3)}


def api_run(path: Path, api: str) -> dict:
    boundary = "----perf7MA4YWxkTrZu0gW"
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{path.name}"\r\n'
            "Content-Type: application/pdf\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(api + "/api/documents", data=body, method="POST",
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    res = json.loads(urllib.request.urlopen(req, timeout=600).read())[0]
    doc_id = res["document"]["id"]
    if res.get("duplicate"):
        urllib.request.urlopen(urllib.request.Request(f"{api}/api/documents/{doc_id}/reprocess", method="POST"))
    t0 = time.time()
    while True:
        d = json.loads(urllib.request.urlopen(f"{api}/api/documents/{doc_id}").read())
        if d["status"] not in ("queued", "processing"):
            break
        print(f"  {d['progress']:.0%} after {time.time() - t0:.0f}s")
        time.sleep(10)
    wall = time.time() - t0
    latest = {}
    for j in d["jobs"]:
        latest[j["stage"]] = j["duration_ms"]
    results = json.loads(urllib.request.urlopen(f"{api}/api/documents/{doc_id}/results").read())["invoices"]
    return {"pages": d["page_count"], "status": d["status"], "wall_seconds": round(wall, 1),
            "pages_per_minute": round(d["page_count"] / (wall / 60), 1), "stage_seconds": {k: round((v or 0) / 1000, 1) for k, v in latest.items()},
            "invoices_found": len(results), "auto_approved": sum(not i["needs_review"] for i in results), "error": d["error"]}


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build"); b.add_argument("--pages", type=int, default=1000); b.add_argument("--out", type=Path, required=True)
    s = sub.add_parser("stages"); s.add_argument("path", type=Path)
    a = sub.add_parser("api"); a.add_argument("path", type=Path); a.add_argument("--api", default="http://localhost:8000")
    args = ap.parse_args()
    if args.cmd == "build":
        meta = build(args.pages, args.out)
        print(f"{meta['pages']} pages, {meta['invoices']} invoices -> {args.out}")
    elif args.cmd == "stages":
        print(json.dumps(stages(args.path), indent=2))
    else:
        print(json.dumps(api_run(args.path, args.api), indent=2))


if __name__ == "__main__":
    main()
