"use client";
import { FileImage, FileSpreadsheet, FileText, RotateCcw, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Empty, Notice, PageHeader, Pill, Progress } from "@/components/ui";
import { Doc, api } from "@/lib/api";
import { FILE_TYPE, STATUS, fileSize, friendlyError, timeAgo } from "@/lib/format";

type UploadResult = { filename: string; duplicate: boolean; error: string | null };
type Filter = "all" | "active" | "needs_review" | "completed" | "failed";

const FILTERS: { key: Filter; label: string; match: (d: Doc) => boolean }[] = [
  { key: "all", label: "All", match: () => true },
  { key: "active", label: "In progress", match: (d) => d.status === "queued" || d.status === "processing" },
  { key: "needs_review", label: "Needs review", match: (d) => d.status === "needs_review" },
  { key: "completed", label: "Done", match: (d) => d.status === "completed" },
  { key: "failed", label: "Couldn't read", match: (d) => d.status === "failed" },
];

function pagesLabel(d: Doc): string {
  if (d.page_count == null) return "—";
  const unit = ["xlsx", "xls"].includes(d.file_type) ? "sheet" : d.file_type === "csv" ? "table" : "page";
  return `${d.page_count} ${unit}${d.page_count === 1 ? "" : "s"}`;
}

function TypeIcon({ type }: { type: string }) {
  const Icon = type === "image" ? FileImage : ["xlsx", "xls", "csv"].includes(type) ? FileSpreadsheet : FileText;
  return <span className="file-icon"><Icon size={17} aria-hidden /></span>;
}

export default function DocumentsPage() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [over, setOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [results, setResults] = useState<UploadResult[]>([]);

  const load = useCallback(() => api<Doc[]>("/api/documents?limit=200")
    .then((d) => { setDocs(d); setLoadError(null); })
    .catch(() => setLoadError("Couldn't reach the server. Check that the backend is running, then refresh.")), []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!docs?.some((d) => d.status === "queued" || d.status === "processing")) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setUploading(true);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    try {
      setResults(await api<UploadResult[]>("/api/documents", { method: "POST", body: form }));
      setFilter("all");
      await load();
    } catch {
      setResults([{ filename: "Upload", duplicate: false, error: "Upload failed. Check your connection and try again." }]);
    } finally {
      setUploading(false);
      if (input.current) input.current.value = "";
    }
  }

  async function retryFailed() {
    await api("/api/documents/reprocess-failed", { method: "POST" });
    load();
  }

  const failedCount = docs?.filter((d) => d.status === "failed").length ?? 0;
  const shown = docs?.filter(FILTERS.find((f) => f.key === filter)!.match) ?? [];
  const added = results.filter((r) => !r.error && !r.duplicate).length;
  const dupes = results.filter((r) => r.duplicate);
  const rejected = results.filter((r) => r.error);

  return (
    <>
      <PageHeader title="Documents" description="Upload invoices, receipts and ledgers. We read them, pull out the invoice details and check the numbers."
        actions={failedCount > 0 && <button className="btn" onClick={retryFailed}><RotateCcw size={16} aria-hidden /> Try failed files again</button>} />

      <label className={`dropzone ${over ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
        <input ref={input} type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
          onChange={(e) => upload(e.target.files)} />
        <span className="dropzone-icon"><Upload size={20} aria-hidden /></span>
        <span>
          <span className="dropzone-title">{uploading ? "Uploading…" : "Drop files here or click to upload"}</span><br />
          <span className="dropzone-hint">PDF, JPG, PNG, TIFF, Excel or CSV. You can add many files at once.</span>
        </span>
      </label>

      {results.length > 0 && (
        <div className="upload-results">
          {added > 0 && <Notice tone="success">{added} {added === 1 ? "file" : "files"} added. We&apos;ll read {added === 1 ? "it" : "them"} now.</Notice>}
          {dupes.length > 0 && <Notice tone="info">Already uploaded, skipped: {dupes.map((d) => d.filename).join(", ")}</Notice>}
          {rejected.map((r, i) => <Notice key={i} tone="danger"><b>{r.filename}</b>: {r.error}</Notice>)}
        </div>
      )}

      {loadError && <Notice tone="danger">{loadError}</Notice>}

      <section className="panel">
        <div className="tabs" role="tablist">
          {FILTERS.map((f) => {
            const n = docs?.filter(f.match).length ?? 0;
            if (f.key !== "all" && n === 0) return null;
            return (
              <button key={f.key} role="tab" aria-selected={filter === f.key}
                className={`tab ${filter === f.key ? "active" : ""}`} onClick={() => setFilter(f.key)}>
                {f.label} <span className="tab-count">{n}</span>
              </button>
            );
          })}
        </div>

        {docs === null && !loadError ? (
          <div className="panel-body stack">{[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}</div>
        ) : shown.length === 0 ? (
          <Empty icon={<FileText size={22} />} title={docs?.length ? "Nothing here" : "No documents yet"}>
            {docs?.length ? "No documents match this filter." : "Upload your first invoices to get started."}
          </Empty>
        ) : (
          <table className="table">
            <thead>
              <tr><th>File</th><th className="hide-sm">Size</th><th>Status</th><th className="hide-sm">Uploaded</th></tr>
            </thead>
            <tbody>
              {shown.map((d) => {
                const busy = d.status === "queued" || d.status === "processing";
                return (
                  <tr key={d.id} className="clickable" onClick={() => router.push(`/documents/${d.id}`)}>
                    <td>
                      <div className="file-cell">
                        <TypeIcon type={d.file_type} />
                        <div>
                          <Link href={`/documents/${d.id}`} className="cell-title" onClick={(e) => e.stopPropagation()}>{d.filename}</Link>
                          <div className="cell-sub">{FILE_TYPE[d.file_type] ?? d.file_type}, {fileSize(d.size_bytes)}</div>
                        </div>
                      </div>
                    </td>
                    <td className="hide-sm">{pagesLabel(d)}</td>
                    <td>
                      <div className="row">
                        <Pill tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Pill>
                        {busy && <Progress value={d.progress} />}
                      </div>
                      {d.status === "failed" && d.error && <div className="cell-sub">{friendlyError(d.error)}</div>}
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
