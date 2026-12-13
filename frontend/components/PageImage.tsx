"use client";
import { FileText } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { apiBlobUrl } from "@/lib/api";

/** A rendered page of the original document. Fetched with auth headers, so it works when an API key is set.
 *  With `lazy`, the image is only requested once it scrolls into view (long documents have many thumbnails). */
export function PageImage({ docId, page, width = 1400, alt, className, style, lazy = false }:
  { docId: string; page: number; width?: number; alt: string; className?: string; style?: React.CSSProperties; lazy?: boolean }) {
  const [src, setSrc] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [visible, setVisible] = useState(!lazy);
  const holder = useRef<HTMLSpanElement>(null);

  useEffect(() => {
    if (visible || !holder.current) return;
    const io = new IntersectionObserver(([e]) => { if (e.isIntersecting) { setVisible(true); io.disconnect(); } }, { rootMargin: "200px" });
    io.observe(holder.current);
    return () => io.disconnect();
  }, [visible]);

  useEffect(() => {
    if (!visible) return;
    let url: string | null = null;
    let cancelled = false;
    setSrc(null); setFailed(false);
    apiBlobUrl(`/api/documents/${docId}/pages/${page}/image?width=${width}`)
      .then((u) => { url = u; if (!cancelled) setSrc(u); })
      .catch(() => !cancelled && setFailed(true));
    return () => { cancelled = true; if (url) URL.revokeObjectURL(url); };
  }, [docId, page, width, visible]);

  if (failed) return <FileText size={18} aria-label="No preview" />;
  if (!src) return <span ref={holder} className="skeleton" style={{ display: "block", width: "100%", height: "100%", borderRadius: 0 }} />;
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={src} alt={alt} className={className} style={style} />;
}
