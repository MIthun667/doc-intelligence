"use client";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { PageImage } from "./PageImage";

/** Row of page thumbnails with scroll buttons. The current page is kept in view; thumbnails load lazily. */
export function PageStrip({ docId, pages, page, setPage, inInvoice }:
  { docId: string; pages: number; page: number; setPage: (n: number) => void; inInvoice: (n: number) => boolean }) {
  const strip = useRef<HTMLDivElement>(null);
  const [canLeft, setCanLeft] = useState(false);
  const [canRight, setCanRight] = useState(false);

  const update = useCallback(() => {
    const el = strip.current;
    if (!el) return;
    setCanLeft(el.scrollLeft > 2);
    setCanRight(el.scrollLeft + el.clientWidth < el.scrollWidth - 2);
  }, []);

  useEffect(() => {
    update();
    const el = strip.current;
    if (!el) return;
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [update, pages]);

  // Keep the selected page visible when it changes (buttons, keyboard, or picking another invoice).
  useEffect(() => {
    strip.current?.querySelector<HTMLElement>(`[data-page="${page}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest", behavior: "smooth" });
  }, [page]);

  const scrollBy = (dir: number) => strip.current?.scrollBy({ left: dir * strip.current.clientWidth * 0.8, behavior: "smooth" });

  return (
    <div className="strip">
      <button className={`strip-btn left ${canLeft ? "" : "hidden"}`} aria-label="Scroll pages left" tabIndex={canLeft ? 0 : -1}
        onClick={() => scrollBy(-1)}><ChevronLeft size={18} aria-hidden /></button>
      <div className="thumbs" ref={strip} role="tablist" aria-label="Pages" onScroll={update}>
        {Array.from({ length: pages }, (_, i) => i + 1).map((n) => (
          <button key={n} data-page={n} role="tab" aria-selected={n === page} aria-label={`Page ${n}`}
            className={`thumb ${n === page ? "active" : ""} ${inInvoice(n) && n !== page ? "in-invoice" : ""}`}
            onClick={() => setPage(n)}>
            <PageImage docId={docId} page={n} width={200} alt="" lazy />
            <span>{n}</span>
          </button>
        ))}
      </div>
      <button className={`strip-btn right ${canRight ? "" : "hidden"}`} aria-label="Scroll pages right" tabIndex={canRight ? 0 : -1}
        onClick={() => scrollBy(1)}><ChevronRight size={18} aria-hidden /></button>
    </div>
  );
}
