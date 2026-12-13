"use client";
import { FileText, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { FileThumb } from "@/components/FileThumb";
import { Empty, Notice, PageHeader, Pill, Progress, Skeletons } from "@/components/ui";
import { DOCS_CHANGED, Doc, api } from "@/lib/api";
import { FILE_TYPE, STATUS, fileSize, friendlyError, timeAgo } from "@/lib/format";

type Filter = "all" | "active" | "needs_review" | "completed" | "failed";
const FILTERS: { key: Filter; label: string; match: (d: Doc) => boolean }[] = [
  { key: "all", label: "All", match: () => true },
  { key: "active", label: "In progress", match: (d) => d.status === "queued" || d.status === "processing" },
  { key: "needs_review", label: "Needs review", match: (d) => d.status === "needs_review" },
  { key: "completed", label: "Done", match: (d) => d.status === "completed" },
  { key: "failed", label: "Couldn't read", match: (d) => d.status === "failed" },
];

function sizeLabel(d: Doc): string {
  if (d.page_count == null) return fileSize(d.size_bytes);
  const unit = ["xlsx", "xls"].includes(d.file_type) ? "sheet" : d.file_type === "csv" ? "table" : "page";
  return `${d.page_count} ${unit}${d.page_count === 1 ? "" : "s"}, ${fileSize(d.size_bytes)}`;
}

export default function DocumentsPage() {
  const router = useRouter();
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [error, setError] = useState(false);
  const [filter, setFilter] = useState<Filter>("all");

  const load = useCallback(() => api<Doc[]>("/api/documents?limit=200")
    .then((d) => { setDocs(d); setError(false); }).catch(() => setError(true)), []);
  useEffect(() => {
    load();
    window.addEventListener(DOCS_CHANGED, load);
    return () => window.removeEventListener(DOCS_CHANGED, load);
  }, [load]);
  useEffect(() => {
    if (!docs?.some((d) => d.status === "queued" || d.status === "processing")) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [docs, load]);

  const failed = docs?.filter((d) => d.status === "failed").length ?? 0;
  const shown = docs?.filter(FILTERS.find((f) => f.key === filter)!.match) ?? [];

  return (
    <>
      <PageHeader title="Documents" description="Every file you've uploaded, and how far along it is."
        actions={failed > 0 && <button className="btn" onClick={async () => { await api("/api/documents/reprocess-failed", { method: "POST" }); load(); }}>
          <RotateCcw size={16} aria-hidden /> Try failed files again</button>} />
      {error && <div style={{ marginBottom: 16 }}><Notice tone="danger">Couldn&apos;t reach the server. Check that the backend is running, then refresh.</Notice></div>}
      <section className="panel">
        <div className="tabs" role="tablist">
          {FILTERS.map((f) => {
            const n = docs?.filter(f.match).length ?? 0;
            if (f.key !== "all" && n === 0) return null;
            return <button key={f.key} role="tab" aria-selected={filter === f.key} className={`tab ${filter === f.key ? "active" : ""}`}
              onClick={() => setFilter(f.key)}>{f.label} <span className="tab-count">{n}</span></button>;
          })}
        </div>
        {docs === null && !error ? <Skeletons /> : shown.length === 0 ? (
          <Empty icon={<FileText size={22} />} title={docs?.length ? "Nothing here" : "No documents yet"}>
            {docs?.length ? "No documents match this filter." : "Use Upload at the top right to add invoices, receipts or a ledger."}
          </Empty>
        ) : (
          <table className="table">
            <thead><tr><th>File</th><th className="hide-sm">Type</th><th>Status</th><th className="hide-sm">Uploaded</th></tr></thead>
            <tbody>
              {shown.map((d) => {
                const busy = d.status === "queued" || d.status === "processing";
                return (
                  <tr key={d.id} className="clickable" onClick={() => router.push(`/documents/${d.id}`)}>
                    <td>
                      <div className="file-cell">
                        <FileThumb id={d.id} type={d.file_type} name={d.filename} />
                        <div style={{ minWidth: 0 }}>
                          <Link href={`/documents/${d.id}`} className="cell-title" onClick={(e) => e.stopPropagation()}>{d.filename}</Link>
                          <div className="cell-sub">{sizeLabel(d)}</div>
                        </div>
                      </div>
                    </td>
                    <td className="hide-sm">{FILE_TYPE[d.file_type] ?? d.file_type}</td>
                    <td>
                      <Pill tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Pill>
                      {busy && <div style={{ marginTop: 6 }}><Progress value={d.progress} /></div>}
                      {d.status === "failed" && d.error && <div className="cell-sub" style={{ marginTop: 4, maxWidth: 360 }}>{friendlyError(d.error)}</div>}
                    </td>
                    <td className="hide-sm muted">{timeAgo(d.created_at)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}
