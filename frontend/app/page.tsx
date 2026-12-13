"use client";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { API, Doc, api } from "@/lib/api";

type UploadResult = { filename: string; duplicate: boolean; error: string | null };

export default function Home() {
  const [docs, setDocs] = useState<Doc[]>([]);
  const [over, setOver] = useState(false);
  const [messages, setMessages] = useState<UploadResult[]>([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => api<Doc[]>("/api/documents?limit=100").then(setDocs).catch(() => {}), []);
  useEffect(() => { load(); }, [load]);
  // Poll while anything is still running.
  useEffect(() => {
    if (!docs.some((d) => d.status === "queued" || d.status === "processing")) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [docs, load]);

  async function upload(files: FileList | null) {
    if (!files?.length) return;
    setBusy(true);
    const form = new FormData();
    Array.from(files).forEach((f) => form.append("files", f));
    try {
      setMessages(await api<UploadResult[]>("/api/documents", { method: "POST", body: form }));
      await load();
    } catch (e) {
      setMessages([{ filename: "upload", duplicate: false, error: String(e) }]);
    } finally {
      setBusy(false);
    }
  }

  async function reprocessFailed() {
    await api("/api/documents/reprocess-failed", { method: "POST" });
    load();
  }

  return (
    <>
      <h1>Documents</h1>
      <label
        className={`drop ${over ? "over" : ""}`}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); upload(e.dataTransfer.files); }}
        style={{ display: "block", cursor: "pointer" }}
      >
        <input type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
          onChange={(e) => upload(e.target.files)} />
        {busy ? "Uploading..." : "Drop PDF, image, Excel or CSV files here, or click to choose"}
      </label>
      {messages.length > 0 && (
        <div className="card" style={{ marginTop: 12 }}>
          {messages.map((m, i) => (
            <div key={i} className={m.error ? "err" : "muted"}>
              {m.filename}: {m.error ?? (m.duplicate ? "already uploaded (same content)" : "queued")}
            </div>
          ))}
        </div>
      )}
      <div className="row" style={{ margin: "16px 0 8px", justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Processed documents</h2>
        <button onClick={reprocessFailed}>Reprocess failed</button>
      </div>
      <table>
        <thead><tr><th>File</th><th>Type</th><th>Pages</th><th>Status</th><th>Progress</th><th>Uploaded</th></tr></thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.id}>
              <td><Link href={`/documents/${d.id}`}>{d.filename}</Link>
                {d.error && <div className="err" style={{ fontSize: 12 }}>{d.error}</div>}</td>
              <td>{d.file_type}</td>
              <td>{d.page_count ?? "-"}</td>
              <td><span className={`badge ${d.status}`}>{d.status.replace("_", " ")}</span></td>
              <td><div className="bar"><div style={{ width: `${Math.round(d.progress * 100)}%` }} /></div></td>
              <td className="muted">{new Date(d.created_at).toLocaleString()}</td>
            </tr>
          ))}
          {docs.length === 0 && <tr><td colSpan={6} className="muted">No documents yet. API: {API}</td></tr>}
        </tbody>
      </table>
    </>
  );
}
