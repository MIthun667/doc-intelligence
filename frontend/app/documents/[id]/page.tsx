"use client";
import {
  AlertCircle, AlertTriangle, ArrowLeft, Check, CheckCircle2, FileSpreadsheet, Minus, Plus, RotateCcw, Sparkles, X,
} from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, use, useCallback, useEffect, useMemo, useState } from "react";
import { AgentRun, RunList } from "@/components/AgentRuns";
import { PageImage } from "@/components/PageImage";
import { Empty, Notice, PageHeader, Pill, Progress } from "@/components/ui";
import { Doc, Invoice, api, jsonBody } from "@/lib/api";
import { FIELD_LABEL, STATUS, friendlyError, location, money, quantity } from "@/lib/format";

type Results = { document: Doc; invoices: Invoice[] };

const STAGES: Record<string, string> = {
  text: "Read the text", extract: "Found the invoice details", validate: "Checked the numbers",
  verify: "Settled disagreements between the two readings", index: "Made it searchable",
  link: "Looked for the same invoice in other files",
};
const SECTIONS: { title: string; fields: { key: keyof Invoice; wide?: boolean }[] }[] = [
  { title: "Invoice", fields: [{ key: "invoice_number" }, { key: "invoice_date" }] },
  { title: "Parties", fields: [{ key: "supplier_name", wide: true }, { key: "customer_name", wide: true }] },
  { title: "Amounts", fields: [{ key: "subtotal" }, { key: "tax" }, { key: "total" }, { key: "currency" }] },
];
const MONEY = new Set(["subtotal", "tax", "total"]);

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  return <Suspense><DocumentView id={use(params).id} /></Suspense>;
}

function DocumentView({ id }: { id: string }) {
  const wanted = useSearchParams().get("invoice");
  const [data, setData] = useState<Results | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(wanted);
  const [page, setPage] = useState(1);

  const load = useCallback(async () => {
    try {
      const [r, d] = await Promise.all([api<Results>(`/api/documents/${id}/results`), api<Doc>(`/api/documents/${id}`)]);
      setData(r); setDoc(d);
    } catch {
      setError("This document couldn't be loaded. It may have been deleted, or the server isn't reachable.");
    }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!doc || !["queued", "processing"].includes(doc.status)) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [doc, load]);

  const current = data?.invoices.find((i) => i.id === selected) ?? data?.invoices[0];
  // Jump the preview to the selected invoice's first page.
  useEffect(() => { if (current?.page_start) setPage(current.page_start); }, [current?.id, current?.page_start]);

  if (error) return <><BackLink /><Notice tone="danger">{error}</Notice></>;
  if (!data || !doc) return <><BackLink /><div className="skeleton" style={{ width: 260, height: 26 }} /></>;

  const busy = doc.status === "queued" || doc.status === "processing";
  const isSheet = ["xlsx", "xls", "csv"].includes(doc.file_type);
  const count = data.invoices.length;

  return (
    <>
      <BackLink />
      <PageHeader title={doc.filename}
        description={busy ? "Reading the document. This page updates by itself."
          : `${count} ${count === 1 ? "invoice" : "invoices"} found${doc.page_count ? ` in ${doc.page_count} ${isSheet ? "sheet" : "page"}${doc.page_count === 1 ? "" : "s"}` : ""}`}
        actions={<>
          <Pill tone={STATUS[doc.status].tone}>{STATUS[doc.status].label}</Pill>
          {!busy && <button className="btn" onClick={async () => { await api(`/api/documents/${id}/reprocess`, { method: "POST" }); load(); }}>
            <RotateCcw size={16} aria-hidden /> Read again</button>}
        </>} />

      {busy && <div className="panel panel-body row" style={{ marginBottom: 16 }}><Progress value={doc.progress} /> <span className="muted">{Math.round(doc.progress * 100)}%</span></div>}
      {doc.error && <div style={{ marginBottom: 16 }}><Notice tone={doc.status === "failed" ? "danger" : "warning"}>{friendlyError(doc.error)}</Notice></div>}

      <div className="review">
        <Viewer doc={doc} page={page} setPage={setPage} isSheet={isSheet} highlight={current} />
        <div>
          {count > 1 && (
            <div className="panel" style={{ marginBottom: 16 }}>
              <div className="invoice-switch" role="tablist" aria-label="Invoices in this document">
                {data.invoices.map((inv) => (
                  <button key={inv.id} role="tab" aria-selected={inv.id === current?.id}
                    className={`invoice-chip ${inv.id === current?.id ? "active" : ""}`} onClick={() => setSelected(inv.id)}>
                    <span className={`dot ${inv.needs_review ? "warn" : ""}`} aria-hidden />
                    {inv.invoice_number ?? "No number"} <span className="muted">{location(inv)}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {!busy && count === 0 && doc.status !== "failed" && (
            <section className="panel"><Empty icon={<AlertCircle size={22} />} title="No invoices found">
              We read this file but didn&apos;t find an invoice or receipt in it.</Empty></section>
          )}
          {current && <InvoiceEditor key={current.id} inv={current} onChange={load} />}
          {doc.jobs && doc.jobs.length > 0 && <History jobs={doc.jobs} />}
        </div>
      </div>
    </>
  );
}

function BackLink() {
  return <Link href="/documents" className="back"><ArrowLeft size={16} aria-hidden /> Documents</Link>;
}

function Viewer({ doc, page, setPage, isSheet, highlight }:
  { doc: Doc; page: number; setPage: (n: number) => void; isSheet: boolean; highlight?: Invoice }) {
  const [zoom, setZoom] = useState(100);
  const pages = doc.page_count ?? 1;
  if (isSheet) {
    return (
      <section className="panel viewer">
        <div className="viewer-stage" style={{ alignItems: "center" }}>
          <div className="viewer-empty">
            <FileSpreadsheet size={34} aria-hidden />
            <p style={{ marginTop: 8, fontWeight: 600, color: "var(--ink)" }}>Spreadsheet</p>
            <p>{highlight ? `This record is ${location(highlight).toLowerCase()} of ${doc.filename}.` : doc.filename}</p>
          </div>
        </div>
      </section>
    );
  }
  const inInvoice = (n: number) => highlight?.page_start != null && n >= highlight.page_start && n <= (highlight.page_end ?? highlight.page_start);
  return (
    <section className="panel viewer" aria-label="Original document">
      <div className="viewer-bar">
        <span className="panel-sub">Page {page} of {pages}</span>
        <div style={{ flex: 1 }} />
        <button className="btn btn-ghost btn-sm btn-icon" aria-label="Zoom out" onClick={() => setZoom((z) => Math.max(50, z - 25))}><Minus size={16} /></button>
        <span className="panel-sub num" style={{ width: 42, textAlign: "center" }}>{zoom}%</span>
        <button className="btn btn-ghost btn-sm btn-icon" aria-label="Zoom in" onClick={() => setZoom((z) => Math.min(250, z + 25))}><Plus size={16} /></button>
      </div>
      <div className="viewer-stage">
        <PageImage docId={doc.id} page={page} width={1600} alt={`Page ${page} of ${doc.filename}`}
          style={{ width: `${zoom}%` }} />
      </div>
      {pages > 1 && (
        <div className="thumbs" role="tablist" aria-label="Pages">
          {Array.from({ length: Math.min(pages, 60) }, (_, i) => i + 1).map((n) => (
            <button key={n} role="tab" aria-selected={n === page} aria-label={`Page ${n}`}
              className={`thumb ${n === page ? "active" : ""}`} style={inInvoice(n) && n !== page ? { borderColor: "var(--line-strong)" } : undefined}
              onClick={() => setPage(n)}>
              <PageImage docId={doc.id} page={n} width={160} alt="" />
              <span>{n}</span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}

function InvoiceEditor({ inv, onChange }: { inv: Invoice; onChange: () => void }) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);
  // Fields a person should look at: unsure readings, unresolved disagreements, or a single reading.
  const conf = inv.field_confidence ?? {};
  const flagged = useMemo(() => new Set(Object.entries(inv.field_confidence ?? {})
    .filter(([, c]) => ["uncertain", "disputed", "single"].includes(c)).map(([f]) => f)), [inv]);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  useEffect(() => {
    api<AgentRun[]>(`/api/agent-runs?invoice_id=${inv.id}&limit=20`).then(setRuns).catch(() => setRuns([]));
  }, [inv.id, inv.corrections?.length]);
  const dirty = Object.keys(edits).length > 0;

  const display = (f: keyof Invoice) => {
    if (edits[f] !== undefined) return edits[f];
    const v = inv[f];
    if (v == null) return "";
    return MONEY.has(f) ? Number(v).toFixed(2) : String(v);
  };

  async function save() {
    setSaving(true);
    const changes = Object.fromEntries(Object.entries(edits).map(([k, v]) => [k, v.trim() === "" ? null : v.trim()]));
    try {
      await api(`/api/invoices/${inv.id}`, { method: "PATCH", body: JSON.stringify({ changes }), headers: { "Content-Type": "application/json" } });
      setEdits({});
      setMessage({ tone: "success", text: "Changes saved. The invoice was checked again." });
      onChange();
    } catch {
      setMessage({ tone: "danger", text: "Changes weren't saved. Amounts must be numbers and dates YYYY-MM-DD." });
    } finally {
      setSaving(false);
    }
  }
  async function askAi() {
    await api(`/api/invoices/${inv.id}/resolve`, jsonBody({}));
    setMessage({ tone: "info", text: "The AI is re-reading the original. Suggestions appear below in about a minute." });
    setTimeout(onChange, 45000);
  }
  async function decide(cid: number, action: "approve" | "reject") {
    await api(`/api/corrections/${cid}/${action}`, { method: "POST" });
    setMessage({ tone: "success", text: action === "approve" ? "Suggestion applied." : "Suggestion dismissed." });
    onChange();
  }

  const problems = [...(inv.issues ?? [])].sort((a, b) => (a.severity === "error" ? -1 : 1) - (b.severity === "error" ? -1 : 1));
  const suggestions = inv.corrections?.filter((c) => c.status === "pending") ?? [];

  return (
    <>
      <section className="panel">
        <div className="panel-head">
          <div>
            <h2>{inv.invoice_number ? `Invoice ${inv.invoice_number}` : "Invoice"}</h2>
            <div className="panel-sub">{location(inv)}</div>
          </div>
          {inv.needs_review ? <Pill tone="warning">Needs review</Pill> : <Pill tone="success">Checked</Pill>}
        </div>
        <div className="panel-body">
          {message && <div style={{ marginBottom: 16 }}><Notice tone={message.tone}>{message.text}</Notice></div>}

          <h3 className="section-title">What to check</h3>
          {problems.length === 0 ? (
            <div className="all-good"><CheckCircle2 size={17} aria-hidden /> Everything checks out</div>
          ) : (
            <div className="problems">
              {problems.map((p) => (
                <div key={p.id} className={`problem problem-${p.severity === "error" ? "danger" : "warning"}`}>
                  {p.severity === "error" ? <AlertCircle size={16} aria-label="Problem" /> : <AlertTriangle size={16} aria-label="Warning" />}
                  <span>{p.message}</span>
                </div>
              ))}
            </div>
          )}
          {inv.needs_review && suggestions.length === 0 && (
            <div className="ai-box">
              <div className="row" style={{ justifyContent: "space-between" }}>
                <b style={{ fontWeight: 600 }}>Not sure what&apos;s right?</b>
                <button className="btn btn-sm" onClick={askAi}><Sparkles size={15} aria-hidden /> Ask AI to check</button>
              </div>
              <p>The AI re-reads the original and suggests fixes with a quote from the page. You decide what to apply.</p>
            </div>
          )}
          {suggestions.map((c) => (
            <div key={c.id} className="suggestion">
              <div className="row" style={{ gap: 6 }}><Sparkles size={14} style={{ color: "var(--info)" }} aria-hidden /><span className="cell-sub">AI suggestion for {FIELD_LABEL[c.field] ?? c.field}</span></div>
              <div className="suggestion-change">{c.old_value && c.old_value !== "None" && <del>{c.old_value}</del>}{c.new_value ?? "(empty)"}</div>
              {c.evidence && <div className="quote">{c.evidence}</div>}
              <div className="row">
                <button className="btn btn-sm btn-primary" onClick={() => decide(c.id, "approve")}><Check size={14} aria-hidden /> Apply</button>
                <button className="btn btn-sm btn-ghost" onClick={() => decide(c.id, "reject")}><X size={14} aria-hidden /> Dismiss</button>
              </div>
            </div>
          ))}

          {SECTIONS.map((sec) => (
            <div key={sec.title}>
              <h3 className="section-title">{sec.title}</h3>
              <div className="fields">
                {sec.fields.map(({ key: f, wide }) => (
                  <div className={`field ${wide ? "wide" : ""}`} key={f}>
                    <label htmlFor={`f-${f}`}>{FIELD_LABEL[f]}{edits[f] === undefined && <Badge c={conf[f]} />}</label>
                    <input id={`f-${f}`} className={`input ${edits[f] !== undefined ? "changed" : flagged.has(f) ? "flagged" : ""} ${MONEY.has(f) ? "num" : ""}`}
                      value={display(f)} placeholder={f === "invoice_date" ? "YYYY-MM-DD" : "Not on the document"}
                      inputMode={MONEY.has(f) ? "decimal" : undefined}
                      onChange={(e) => setEdits({ ...edits, [f]: e.target.value })} />
                    {flagged.has(f) && edits[f] === undefined && <div className="field-hint"><AlertTriangle size={13} aria-hidden /> {conf[f] === "disputed" ? "The two readings disagree. Compare with the page." : conf[f] === "single" ? "Only one reading. Compare with the page." : "Hard to read. Compare with the page."}</div>}
                  </div>
                ))}
              </div>
            </div>
          ))}

          {!!inv.line_items?.length && (
            <>
              <h3 className="section-title">Line items</h3>
              <table className="lines">
                <thead><tr><th>Description</th><th className="num">Qty</th><th className="num">Price</th><th className="num">Amount</th></tr></thead>
                <tbody>
                  {inv.line_items.map((li) => {
                    const unsure = flagged.has(`line_items[${li.position - 1}].unit_price`);
                    return (
                      <tr key={li.position}>
                        <td>{li.description ?? "—"}</td>
                        <td className="num">{quantity(li.quantity)}</td>
                        <td className="num" style={unsure ? { color: "var(--warning)" } : undefined}>{li.unit_price == null && unsure ? "Unreadable" : money(li.unit_price, inv.currency)}</td>
                        <td className="num">{money(li.amount, inv.currency)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              <div className="totals">
                <div><span className="muted">Subtotal</span><span className="num">{money(inv.subtotal, inv.currency)}</span></div>
                <div><span className="muted">Tax</span><span className="num">{money(inv.tax, inv.currency)}</span></div>
                <div className="grand"><span>Total</span><span className="num">{money(inv.total, inv.currency)}</span></div>
              </div>
            </>
          )}
        </div>
      </section>
      {runs.length > 0 && (
        <section className="panel" style={{ marginTop: 16 }}>
          <div className="panel-head"><div><h2>AI checks</h2><div className="panel-sub">What the agent looked at for this invoice</div></div></div>
          <div className="panel-body" style={{ padding: 0, borderTop: "1px solid var(--line)" }}><RunList runs={runs} showFile={false} /></div>
        </section>
      )}
      {dirty && (
        <div className="save-bar" role="region" aria-label="Unsaved changes">
          <span>{Object.keys(edits).length} unsaved {Object.keys(edits).length === 1 ? "change" : "changes"}</span>
          <div className="row">
            <button className="btn btn-sm" onClick={() => setEdits({})}>Discard</button>
            <button className="btn btn-sm btn-primary" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save changes"}</button>
          </div>
        </div>
      )}
    </>
  );
}

const BADGE: Record<string, { text: string; title: string }> = {
  agreed: { text: "Verified", title: "Both independent readings found the same value" },
  referee: { text: "Settled by AI", title: "The readings disagreed; the AI agent checked the original page and decided" },
  disputed: { text: "Readings disagree", title: "The two readings disagree and the AI couldn't confirm it" },
  single: { text: "One reading", title: "Only one reading found this invoice" },
  uncertain: { text: "Hard to read", title: "The value was hard to read" },
};

function Badge({ c }: { c?: string }) {
  const b = c ? BADGE[c] : undefined;
  return b ? <span className={`vbadge ${c}`} title={b.title}>{b.text}</span> : null;
}

function History({ jobs }: { jobs: NonNullable<Doc["jobs"]> }) {
  // Only the latest run of each step (earlier runs are from re-reading the file).
  const latest = new Map<string, (typeof jobs)[number]>();
  jobs.forEach((j) => j.stage && STAGES[j.stage] && latest.set(j.stage, j));
  const steps = Object.keys(STAGES).filter((s) => latest.has(s)).map((s) => latest.get(s)!);
  const total = steps.reduce((t, j) => t + (j.duration_ms ?? 0), 0);
  return (
    <details className="history">
      <summary>How this file was read ({(total / 1000).toFixed(1)} s)</summary>
      <ol>
        {steps.map((j) => (
          <li key={j.id}>{STAGES[j.stage!]}{j.status === "failed"
            ? <span style={{ color: "var(--danger)" }}> (failed)</span>
            : j.duration_ms != null && <span className="muted"> in {(j.duration_ms / 1000).toFixed(1)} s</span>}</li>
        ))}
      </ol>
    </details>
  );
}
