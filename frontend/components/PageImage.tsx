"use client";
import { FileText } from "lucide-react";
import { useEffect, useState } from "react";
import { apiBlobUrl } from "@/lib/api";

/** A rendered page of the original document. Fetched with auth headers, so it works when an API key is set. */
export function PageImage({ docId, page, width = 1400, alt, className, style }:
  { docId: string; page: number; width?: number; alt: string; className?: string; style?: React.CSSProperties }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let url: string | null = null;
    let cancelled = false;
    setSrc(null); setFailed(false);
    apiBlobUrl(`/api/documents/${docId}/pages/${page}/image?width=${width}`)
      .then((u) => { url = u; if (!cancelled) setSrc(u); })
      .catch(() => !cancelled && setFailed(true));
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
  }, [docId, page, width]);
  if (failed) return <FileText size={18} aria-label="No preview" />;
  if (!src) return <div className="skeleton" style={{ width: "100%", height: "100%", borderRadius: 0 }} />;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={className} style={style} />;
}
