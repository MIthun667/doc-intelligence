"use client";
import { CheckCircle2, FileText, Upload, X } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Doc, api, notifyDocsChanged } from "@/lib/api";
import { STATUS, fileSize } from "@/lib/format";
import { Notice, Pill, Progress } from "./ui";

type UploadResult = { filename: string; duplicate: boolean; error: string | null; document: Doc | null };

export function UploadDrawer({ onClose }: { onClose: () => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [busy, setBusy] = useState(false);
  const [items, setItems] = useState<UploadResult[]>([]);
  const [failure, setFailure] = useState<string | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  // Follow progress of the files uploaded in this panel.
  useEffect(() => {
    const running = items.filter((i) => i.document && ["queued", "processing"].includes(i.document.status));
    if (!running.length) return;
    const t = setInterval(async () => {
      const fresh = await Promise.all(items.map(async (i) =>
        i.document ? { ...i, document: await api<Doc>(`/api/documents/${i.document.id}`).catch(() => i.document) } : i));
      setItems(fresh);
      if (fresh.every((i) => !i.document || !["queued", "processing"].includes(i.document.status))) notifyDocsChanged();
    }, 1500);
    return () => clearInterval(t);
  }, [items]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true); setFailure(null);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    try {
      const res = await api<UploadResult[]>("/api/documents", { method: "POST", body: form });
      setItems((prev) => [...res, ...prev]);
      notifyDocsChanged();
    } catch {
      setFailure("Upload failed. Check your connection and try again.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  const done = items.filter((i) => i.document && ["completed", "needs_review"].includes(i.document.status)).length;

  return (
    <div className="overlay" onClick={onClose}>
      <div className="drawer" role="dialog" aria-modal="true" aria-label="Upload documents" onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <h2>Upload documents</h2>
          <button className="btn btn-ghost btn-icon btn-sm" onClick={onClose} aria-label="Close"><X size={18} /></button>
        </div>
        <div className="drawer-body">
          <label className={`dropzone ${over ? "over" : ""}`}
            onDragOver={(e) => { e.preventDefault(); setOver(true); }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}>
            <input ref={input} type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
              onChange={(e) => upload(e.target.files)} />
            <span className="dropzone-icon"><Upload size={22} aria-hidden /></span>
            <span className="dropzone-title">{busy ? "Uploading…" : "Drop files or click to choose"}</span>
            <span className="dropzone-hint">Invoices, receipts and ledgers: PDF, JPG, PNG, TIFF, Excel or CSV</span>
          </label>

          {failure && <div style={{ marginTop: 14 }}><Notice tone="danger">{failure}</Notice></div>}

          {items.length > 0 && (
            <div style={{ marginTop: 20 }}>
              <div className="row" style={{ justifyContent: "space-between", marginBottom: 4 }}>
                <h3>This upload</h3>
                <span className="panel-sub">{done} of {items.filter((i) => i.document).length} ready</span>
              </div>
              {items.map((i, n) => {
                const d = i.document;
                const running = d && ["queued", "processing"].includes(d.status);
                return (
                  <div key={n} className="file-progress">
                    <span className="file-thumb" style={{ width: 32, height: 38 }}><FileText size={16} aria-hidden /></span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="list-title">{d ? <Link className="link" href={`/documents/${d.id}`} onClick={onClose}>{i.filename}</Link> : i.filename}</div>
                      <div className="list-sub">
                        {i.error ? <span style={{ color: "var(--danger)" }}>{i.error}</span>
                          : i.duplicate ? "Already uploaded earlier" : d ? fileSize(d.size_bytes) : ""}
                      </div>
                      {running && <div style={{ marginTop: 6 }}><Progress value={d!.progress} /></div>}
                    </div>
                    {d && !i.duplicate && (d.status === "completed"
                      ? <CheckCircle2 size={18} style={{ color: "var(--success)" }} aria-label="Done" />
                      : <Pill tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Pill>)}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
