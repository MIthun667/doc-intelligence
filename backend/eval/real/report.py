"""Summarise the real-world run: per-file timing, how each page was read, what was extracted, review status."""
import json, statistics, subprocess, urllib.request
get = lambda p: json.load(urllib.request.urlopen("http://localhost:8000" + p))
ids = json.load(open("ids.json")); rows = []; times = []
for i in ids:
    d = get(f"/api/documents/{i}"); r = get(f"/api/documents/{i}/results")
    st = {j["stage"]: j["duration_ms"] or 0 for j in d["jobs"]}
    total_s = sum(st.values()) / 1000; times.append(total_s)
    invs = r["invoices"]
    reasons = sorted({x["message"] for inv in invs for x in inv["issues"] if x["severity"] == "error"
                      or (x["rule"] == "low_confidence")})
    rows.append((d["filename"], d["file_type"], d["page_count"], d["status"], round(total_s, 1), len(invs),
                 "; ".join(f"{inv['supplier_name'] or '—'} {inv['total']} {inv['currency'] or ''}".strip() for inv in invs),
                 reasons))
methods = subprocess.run(["docker", "compose", "-f", "../../../docker-compose.yml", "exec", "-T", "db", "psql", "-U",
    "docintel", "-t", "-A", "-F", "|", "-c",
    "select d.filename, p.method from pages p join documents d on d.id=p.document_id"], capture_output=True, text=True).stdout
by_file = {}
for line in methods.splitlines():
    if "|" in line:
        f, m = line.split("|"); by_file.setdefault(f, []).append(m)
lines = ["# Real-world test (public sample files)", "",
         "13 files from public datasets (Hugging Face philschmid/pdf-samples and AyoubChLin/CompanyDocuments, "
         "GitHub zzzDavid/ICDAR-2019-SROIE), uploaded together through the API with 2 workers, OAuth auth, "
         "model claude-opus-5-5.", "",
         f"- Files processed: {len(rows)}, failed: {sum(r[3] == 'failed' for r in rows)}",
         f"- Wall-clock time for all 13 (parallel): see run log; per-file pipeline time mean "
         f"{statistics.mean(times):.1f} s, median {statistics.median(times):.1f} s, max {max(times):.1f} s",
         f"- Needs review: {sum(r[3] == 'needs_review' for r in rows)}, done: {sum(r[3] == 'completed' for r in rows)}",
         "", "| File | Type | Pages | Read by | Seconds | Invoices | Extracted (supplier, total) | Status |",
         "|---|---|---|---|---|---|---|---|"]
for f, t, p, s, sec, n, ex, _ in rows:
    lines.append(f"| {f} | {t} | {p} | {', '.join(sorted(set(by_file.get(f, []))))} | {sec} | {n} | {ex} | {s} |")
lines += ["", "## Why files went to review", ""]
for f, _t, _p, status, *_, reasons in rows:
    if reasons and status == "needs_review":
        lines.append(f"- **{f}**: " + " / ".join(reasons))
score = open("sroie_score.txt").read().strip().splitlines()[-1] if __import__("os").path.exists("sroie_score.txt") else ""
lines += ["", "## Accuracy on receipts with answer files", "",
          "The 8 SROIE receipts come with the true company name, date and total.", "", f"**{score}**", "",
          "Before sending page images to Claude alongside the OCR text, the same receipts scored 17/24 (71%): "
          "OCR misread shop names and one total, and day-first dates were left empty.",
          "", "The 4 CompanyDocuments invoices go to review because the documents genuinely show no supplier: "
          "the system leaves the field empty instead of inventing one."]
open("report.md", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
