"use client";
import { ArrowRight, CheckCircle2, FileText, GitCompareArrows, Inbox } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Notice } from "@/components/ui";
import { Attention } from "@/components/overview/Attention";
import { Ledger } from "@/components/overview/Ledger";
import { Recent } from "@/components/overview/Recent";
import { Suppliers } from "@/components/overview/Suppliers";
import type { Inv, Match } from "@/components/overview/types";
import { DOCS_CHANGED, Doc, api } from "@/lib/api";

/** The path a document takes, drawn like the arc on the Care Guide homepage. */
function Flow() {
  const stops = [
    { x: 30, y: 150, label: "Upload" }, { x: 140, y: 62, label: "Read" },
    { x: 290, y: 62, label: "Check" }, { x: 400, y: 150, label: "Match" },
  ];
  return (
    <svg className="flow" viewBox="0 0 430 190" role="img">
      <path className="flow-path" d="M30 150 C 70 20, 360 20, 400 150" />
      {stops.map((s) => (
        <g key={s.label}>
          <circle className="flow-halo" cx={s.x} cy={s.y + (s.y === 150 ? 0 : -2)} r="11" />
          <circle className="flow-node" cx={s.x} cy={s.y + (s.y === 150 ? 0 : -2)} r="5" />
          <g className="flow-label" transform={`translate(${s.x - 36}, ${s.y === 150 ? s.y + 14 : s.y - 44})`}>
            <rect width="72" height="26" rx="13" />
            <text x="36" y="17" textAnchor="middle">{s.label}</text>
          </g>
        </g>
      ))}
    </svg>
  );
}

function greeting() {
  const h = new Date().getHours();
  return h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
}

export default function Overview() {
  const [docs, setDocs] = useState<Doc[] | null>(null);
  const [invoices, setInvoices] = useState<Inv[]>([]);
  const [matches, setMatches] = useState<Match[]>([]);
  const [error, setError] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const notify = useCallback((text: string) => {
    setToast(text);
    window.setTimeout(() => setToast((t) => (t === text ? null : t)), 3500);
  }, []);

  const load = useCallback(() => {
    Promise.all([api<Doc[]>("/api/documents?limit=200"), api<Inv[]>("/api/invoices?limit=500"), api<Match[]>("/api/cross-checks")])
      .then(([d, i, m]) => { setDocs(d); setInvoices(i); setMatches(m); setError(false); })
      .catch(() => setError(true));
  }, []);
  useEffect(() => {
    load();
    window.addEventListener(DOCS_CHANGED, load);
    const t = setInterval(load, 8000);
    return () => { window.removeEventListener(DOCS_CHANGED, load); clearInterval(t); };
  }, [load]);

  // Ledger rows describe invoices that also arrive as PDFs, so they are left out of counts and totals.
  const docInvoices = invoices.filter((i) => i.source !== "spreadsheet");
  const ledgerRows = invoices.length - docInvoices.length;
  const review = invoices.filter((i) => i.needs_review);
  const diffs = matches.filter((m) => m.status !== "match");
  const inProgress = docs?.filter((d) => d.status === "queued" || d.status === "processing").length ?? 0;
  const failed = docs?.filter((d) => d.status === "failed").length ?? 0;

  return (
    <>
      <section className="welcome" aria-label="Welcome">
        <div>
          <h1>{greeting()}</h1>
          <p>
            {docs === null ? "Loading your documents…"
              : review.length ? `${review.length} ${review.length === 1 ? "invoice needs" : "invoices need"} a quick check before they go into the books.`
              : docs.length ? "Everything is checked. Use Upload at the top right to add more."
              : "Use Upload at the top right to add invoices, receipts or a ledger. We read them, check the numbers and match them to your books."}
          </p>
          <div className="row">
            {review.length > 0
              ? <Link href="/review" className="btn btn-primary">Review {review.length} {review.length === 1 ? "invoice" : "invoices"} <ArrowRight size={16} className="arrow" aria-hidden /></Link>
              : null}

          </div>
        </div>
        <div className="flow-wrap" aria-hidden><Flow /></div>
      </section>

      {error && <div style={{ marginBottom: 16 }}><Notice tone="danger">Couldn&apos;t reach the server. Check that the backend is running.</Notice></div>}

      <section className="panel metrics" aria-label="Summary">
        <Link href="/documents" className="metric">
          <span className="metric-label"><FileText size={16} strokeWidth={2.25} aria-hidden /> Documents</span>
          <div className="metric-value">{docs?.length ?? "–"}</div>
          <div className="metric-note">{inProgress ? `${inProgress} being read now` : failed ? `${failed} couldn't be read` : "All read"}</div>
        </Link>
        <Link href="/search" className="metric">
          <span className="metric-label"><CheckCircle2 size={16} strokeWidth={2.25} aria-hidden /> Invoices found</span>
          <div className="metric-value">{docInvoices.length}</div>
          <div className="metric-note">{docInvoices.length ? `${Math.round((docInvoices.filter((i) => !i.needs_review).length / docInvoices.length) * 100)}% approved automatically` : "None yet"}{ledgerRows ? `, plus ${ledgerRows} ledger rows` : ""}</div>
        </Link>
        <Link href="/review" className={`metric ${review.length ? "attention" : ""}`}>
          <span className="metric-label"><Inbox size={16} strokeWidth={2.25} aria-hidden /> Needs review</span>
          <div className="metric-value">{review.length}</div>
          <div className="metric-note">{review.length ? "Open the review list" : "Nothing waiting"}</div>
        </Link>
        <Link href="/matching" className={`metric ${diffs.length ? "bad" : ""}`}>
          <span className="metric-label"><GitCompareArrows size={16} strokeWidth={2.25} aria-hidden /> Ledger differences</span>
          <div className="metric-value">{diffs.length}</div>
          <div className="metric-note">{matches.length - diffs.length} of {matches.length} comparisons agree</div>
        </Link>
      </section>

      <div className="overview-rows">
        <div className="stack-16">
          <Attention items={review} loading={docs === null} reload={load} notify={notify} />
          <Recent docs={docs ?? []} loading={docs === null} reload={load} notify={notify} />
        </div>
        <div className="stack-16">
          <Ledger items={matches} loading={docs === null} reload={load} notify={notify} />
          <Suppliers invoices={docInvoices} loading={docs === null} />
        </div>
      </div>

      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
