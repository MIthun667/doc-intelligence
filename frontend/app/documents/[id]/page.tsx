"use client";
import { AlertCircle, AlertTriangle, ArrowLeft, Check, CheckCircle2, RotateCcw, Sparkles, X } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, use, useCallback, useEffect, useMemo, useState } from "react";
import { Empty, Notice, PageHeader, Pill, Progress } from "@/components/ui";
import { Doc, Invoice, api, jsonBody } from "@/lib/api";
import { FIELD_LABEL, STATUS, friendlyError, location, money, quantity } from "@/lib/format";

type Results = { document: Doc; invoices: Invoice[] };

const STAGES: Record<string, string> = {
  text: "Read the text", extract: "Found the invoice details", validate: "Checked the numbers",
  index: "Made it searchable", link: "Looked for the same invoice in other files",
};

const GROUPS: { title: string; fields: (keyof Invoice)[] }[] = [
  { title: "Invoice", fields: ["invoice_number", "invoice_date"] },
  { title: "Parties", fields: ["supplier_name", "customer_name"] },
  { title: "Amounts", fields: ["subtotal", "tax", "total", "currency"] },
];

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  return <Suspense><DocumentView id={use(params).id} /></Suspense>;
}

function DocumentView({ id }: { id: string }) {
  const wanted = useSearchParams().get("invoice");
  const [data, setData] = useState<Results | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(wanted);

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

  async function readAgain() {
    await api(`/api/documents/${id}/reprocess`, { method: "POST" });
    load();
  }

  if (error) return <><BackLink /><Notice tone="danger">{error}</Notice></>;
  if (!data || !doc) return <><BackLink /><div className="skeleton" style={{ width: 240, height: 22 }} /></>;

  const busy = doc.status === "queued" || doc.status === "processing";
  const current = data.invoices.find((i) => i.id === selected) ?? data.invoices[0];

  return (
    <>
      <BackLink />
      <PageHeader title={doc.filename}
        description={`${data.invoices.length} ${data.invoices.length === 1 ? "invoice" : "invoices"} found${doc.page_count ? ` in ${doc.page_count} ${doc.page_count === 1 ? "page" : "pages"}` : ""}`}
        actions={<>
          <Pill tone={STATUS[doc.status].tone}>{STATUS[doc.status].label}</Pill>
          {!busy && <button className="btn" onClick={readAgain}><RotateCcw size={16} aria-hidden /> Read again</button>}
        </>} />

      {busy && <div className="panel panel-body row" style={{ marginBottom: 16 }}>
        <Progress value={doc.progress} /> <span>Reading the document. This page updates by itself.</span>
      </div>}
      {doc.error && <div style={{ marginBottom: 16 }}><Notice tone={doc.status === "failed" ? "danger" : "warning"}>{friendlyError(doc.error)}</Notice></div>}

      {!busy && data.invoices.length === 0 && doc.status !== "failed" && (
        <section className="panel"><Empty icon={<AlertCircle size={22} />} title="No invoices found">
          We read this file but didn&apos;t find an invoice or receipt in it.</Empty></section>
      )}

      {data.invoices.length > 1 && (
        <div className="invoice-tabs" role="tablist" aria-label="Invoices in this document">
          {data.invoices.map((inv) => (
            <button key={inv.id} role="tab" aria-selected={inv.id === current?.id}
              className={`invoice-tab ${inv.id === current?.id ? "active" : ""}`} onClick={() => setSelected(inv.id)}>
              <span className={`dot ${inv.needs_review ? "warn" : ""}`} aria-hidden />
              {inv.invoice_number ?? "No number"}
              <span className="muted">{location(inv)}</span>
            </button>
          ))}
        </div>
      )}

      {current && <InvoiceEditor key={current.id} inv={current} onChange={load} />}

      {doc.jobs && doc.jobs.length > 0 && (
        <details className="history" style={{ marginTop: 24 }}>
          <summary>How this file was read</summary>
          <ol>
            {doc.jobs.filter((j) => j.stage && STAGES[j.stage]).map((j) => (
              <li key={j.id}>
                {STAGES[j.stage!]}
                {j.status === "failed" ? <span style={{ color: "var(--danger)" }}> (failed)</span>
                  : j.duration_ms != null && <span className="muted"> in {(j.duration_ms / 1000).toFixed(1)} s</span>}
              </li>
            ))}
          </ol>
        </details>
      )}
    </>
  );
}

function BackLink() {
  return <Link href="/" className="back"><ArrowLeft size={16} aria-hidden /> Documents</Link>;
}

function InvoiceEditor({ inv, onChange }: { inv: Invoice; onChange: () => void }) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);
  const flagged = useMemo(() => new Set(Object.keys(inv.field_confidence ?? {})), [inv]);
  const dirty = Object.keys(edits).length > 0;

  const value = (f: keyof Invoice) => edits[f] ?? (inv[f] == null ? "" : String(inv[f]));
  const display = (f: keyof Invoice) => {
    const v = value(f);
    if (edits[f] !== undefined) return v;
    if (["subtotal", "tax", "total"].includes(f)) return v === "" ? "" : Number(v).toFixed(2);
    return v;
  };

  async function save() {
    setSaving(true);
    const changes = Object.fromEntries(Object.entries(edits).map(([k, v]) => [k, v.trim() === "" ? null : v.trim()]));
    try {
      await api(`/api/invoices/${inv.id}`, { method: "PATCH", body: JSON.stringify({ changes }),
        headers: { "Content-Type": "application/json" } });
      setEdits({});
      setMessage({ tone: "success", text: "Changes saved. The invoice was checked again." });
      onChange();
    } catch {
      setMessage({ tone: "danger", text: "Changes weren't saved. Check the values (amounts must be numbers, dates YYYY-MM-DD) and try again." });
    } finally {
      setSaving(false);
    }
  }

  async function askAi() {
    await api(`/api/invoices/${inv.id}/resolve`, jsonBody({}));
    setMessage({ tone: "info", text: "The AI is checking this invoice against the original. Suggestions will appear on the right in about a minute." });
    setTimeout(onChange, 45000);
  }

  async function decide(cid: number, action: "approve" | "reject") {
    await api(`/api/corrections/${cid}/${action}`, { method: "POST" });
    setMessage({ tone: "success", text: action === "approve" ? "Suggestion applied." : "Suggestion dismissed." });
    onChange();
  }

  const problems = [...(inv.issues ?? [])].sort((a, b) => (a.severity === "error" ? -1 : 1) - (b.severity === "error" ? -1 : 1));
  const suggestions = inv.corrections?.filter((c) => c.status === "pending") ?? [];
  const fieldHint = (f: string) => flagged.has(f) ? "Hard to read. Check against the original." : null;

  return (
    <div className="invoice-layout">
      <div>
        <section className="panel">
          <div className="panel-head">
            <div>
              <h2>{inv.invoice_number ? `Invoice ${inv.invoice_number}` : "Invoice"}</h2>
              <div className="panel-sub">{location(inv)}{inv.source === "spreadsheet" ? " of the spreadsheet" : ""}</div>
            </div>
            {inv.needs_review ? <Pill tone="warning">Needs review</Pill> : <Pill tone="success">Checked</Pill>}
          </div>
          <div className="panel-body">
            {message && <div style={{ marginBottom: 16 }}><Notice tone={message.tone}>{message.text}</Notice></div>}
            {GROUPS.map((g) => (
              <div className="field-group" key={g.title}>
                <h3>{g.title}</h3>
                <div className="fields">
                  {g.fields.map((f) => (
                    <div className="field" key={f}>
                      <label htmlFor={`f-${f}`}>{FIELD_LABEL[f]}</label>
                      <input id={`f-${f}`} className={`input ${edits[f] !== undefined ? "changed" : flagged.has(f) ? "flagged" : ""}`}
                        value={display(f)} placeholder={f === "invoice_date" ? "YYYY-MM-DD" : "Not found"}
                        inputMode={["subtotal", "tax", "total"].includes(f) ? "decimal" : undefined}
                        onChange={(e) => setEdits({ ...edits, [f]: e.target.value })} />
                      {fieldHint(f) && <div className="field-hint"><AlertTriangle size={13} aria-hidden /> {fieldHint(f)}</div>}
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>

        {!!inv.line_items?.length && (
          <section className="panel">
            <div className="panel-head"><h2>Line items</h2><span className="panel-sub">{inv.line_items.length} lines</span></div>
            <table className="table">
              <thead><tr><th>Description</th><th className="num">Qty</th><th className="num">Unit price</th><th className="num">Amount</th></tr></thead>
              <tbody>
                {inv.line_items.map((li) => {
                  const unsure = flagged.has(`line_items[${li.position - 1}].unit_price`);
                  return (
                    <tr key={li.position}>
                      <td>{li.description ?? "—"}</td>
                      <td className="num">{quantity(li.quantity)}</td>
                      <td className="num" style={unsure ? { color: "var(--warning)" } : undefined}>
                        {li.unit_price == null && unsure ? "Unreadable" : money(li.unit_price, inv.currency)}
                      </td>
                      <td className="num">{money(li.amount, inv.currency)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
            <div className="totals">
              <div><span>Subtotal</span><span className="num">{money(inv.subtotal, inv.currency)}</span></div>
              <div><span>Tax</span><span className="num">{money(inv.tax, inv.currency)}</span></div>
              <div className="grand"><span>Total</span><span className="num">{money(inv.total, inv.currency)}</span></div>
            </div>
          </section>
        )}

        {dirty && (
          <div className="save-bar" role="region" aria-label="Unsaved changes">
            <span>You have unsaved changes</span>
            <div className="row">
              <button className="btn btn-sm" onClick={() => setEdits({})}>Discard</button>
              <button className="btn btn-sm btn-primary" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save changes"}</button>
            </div>
          </div>
        )}
      </div>

      <aside>
        <section className="panel">
          <div className="panel-head"><h2>To check</h2>{problems.length > 0 && <span className="panel-sub">{problems.length}</span>}</div>
          <div className="panel-body" style={{ paddingTop: problems.length ? 4 : 18, paddingBottom: problems.length ? 4 : 18 }}>
            {problems.length === 0 ? (
              <div className="row" style={{ color: "var(--success)" }}><CheckCircle2 size={18} aria-hidden /> Everything checks out.</div>
            ) : problems.map((p) => (
              <div key={p.id} className={`problem problem-${p.severity === "error" ? "danger" : "warning"}`}>
                {p.severity === "error" ? <AlertCircle size={16} aria-label="Problem" /> : <AlertTriangle size={16} aria-label="Warning" />}
                <span>{p.message}</span>
              </div>
            ))}
          </div>
          {inv.needs_review && (
            <div className="panel-body" style={{ borderTop: "1px solid var(--line)" }}>
              <button className="btn" style={{ width: "100%" }} onClick={askAi}><Sparkles size={16} aria-hidden /> Ask AI to check</button>
              <p className="muted" style={{ margin: "8px 0 0", fontSize: 13 }}>The AI re-reads the original and suggests fixes. You decide what to apply.</p>
            </div>
          )}
        </section>

        {suggestions.length > 0 && (
          <section className="panel">
            <div className="panel-head"><h2>AI suggestions</h2></div>
            <div className="panel-body">
              {suggestions.map((c) => (
                <div key={c.id} className="suggestion">
                  <div className="cell-sub">{FIELD_LABEL[c.field] ?? c.field}</div>
                  <div className="suggestion-change">{c.old_value && c.old_value !== "None" && <del>{c.old_value}</del>}{c.new_value ?? "(empty)"}</div>
                  {c.evidence && <div className="quote">{c.evidence}</div>}
                  <div className="row">
                    <button className="btn btn-sm btn-primary" onClick={() => decide(c.id, "approve")}><Check size={14} aria-hidden /> Apply</button>
                    <button className="btn btn-sm btn-ghost" onClick={() => decide(c.id, "reject")}><X size={14} aria-hidden /> Dismiss</button>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}
      </aside>
    </div>
  );
}
