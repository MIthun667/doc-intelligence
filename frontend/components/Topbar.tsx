"use client";
import { Search, Upload } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { DOCS_CHANGED, api } from "@/lib/api";
import { UploadDrawer } from "./UploadDrawer";

export const OPEN_UPLOAD = "upload:open";

export function Topbar() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [uploading, setUploading] = useState(false);
  const [empty, setEmpty] = useState(false);  // no documents yet: the Upload button pulses to show where to start

  useEffect(() => {
    const check = () => api<unknown[]>("/api/documents?limit=1").then((d) => setEmpty(d.length === 0)).catch(() => {});
    check();
    window.addEventListener(DOCS_CHANGED, check);
    return () => window.removeEventListener(DOCS_CHANGED, check);
  }, []);
  const box = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); box.current?.focus(); }
    };
    const open = () => setUploading(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener(OPEN_UPLOAD, open);
    return () => { window.removeEventListener("keydown", onKey); window.removeEventListener(OPEN_UPLOAD, open); };
  }, []);

  return (
    <>
      <div className="topbar">
        <div className="topbar-inner">
        <form className="global-search" role="search" onSubmit={(e) => {
          e.preventDefault();
          if (q.trim().length >= 2) router.push(`/search?q=${encodeURIComponent(q.trim())}`);
        }}>
          <Search size={16} aria-hidden />
          <input ref={box} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search invoices, suppliers or document text"
            aria-label="Search everything" />
          <span className="kbd" aria-hidden>Ctrl K</span>
        </form>
        <div style={{ flex: 1 }} />
        <button className={`btn btn-primary ${empty && !uploading ? "upload-pulse" : ""}`} onClick={() => setUploading(true)}><Upload size={16} className="lift" aria-hidden /> Upload</button>
        </div>
      </div>
      {uploading && <UploadDrawer onClose={() => setUploading(false)} />}
    </>
  );
}
