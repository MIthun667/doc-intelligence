"use client";
import { use, useCallback, useEffect, useState } from "react";
import { Doc, FIELDS, Invoice, api, jsonBody } from "@/lib/api";

type Results = { document: Doc; invoices: Invoice[] };

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [data, setData] = useState<Results | null>(null);
  const [doc, setDoc] = useState<Doc | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [r, d] = await Promise.all([api<Results>(`/api/documents/${id}/results`), api<Doc>(`/api/documents/${id}`)]);
      setData(r); setDoc(d);
    } catch (e) { setError(String(e)); }
  }, [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!doc || !["queued", "processing"].includes(doc.status)) return;
    const t = setInterval(load, 2000);
    return () => clearInterval(t);
  }, [doc, load]);

  if (error) return <p className="err">{error}</p>;
  if (!data || !doc) return <p>Loading...</p>;

  return (
    <>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h1>{doc.filename} <span className={`badge ${doc.status}`}>{doc.status.replace("_", " ")}</span></h1>
        <button onClick={async () => { await api(`/api/documents/${id}/reprocess`, { method: "POST" }); load(); }}>
          Reprocess
        </button>
      </div>
      {doc.error && <p className="err">{doc.error}</p>}
      <details className="card">
        <summary>Processing history ({doc.jobs?.length ?? 0} steps)</summary>
        <table>
          <tbody>
            {doc.jobs?.map((j) => (
              <tr key={j.id}><td>{j.stage}</td><td><span className={`badge ${j.status === "failed" ? "failed" : "completed"}`}>{j.status}</span></td>
                <td>{j.duration_ms != null ? `${j.duration_ms} ms` : ""}</td><td className="err">{j.error}</td></tr>
            ))}
          </tbody>
        </table>
      </details>
      {data.invoices.length === 0 && <p className="muted">No invoices found in this document.</p>}
      {data.invoices.map((inv) => <InvoiceCard key={inv.id} inv={inv} onChange={load} />)}
    </>
  );
}

function InvoiceCard({ inv, onChange }: { inv: Invoice; onChange: () => void }) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [status, setStatus] = useState<string | null>(null);
  const where = inv.source === "spreadsheet" ? `sheet ${inv.sheet_name}, row ${inv.row_index}`
    : `pages ${inv.page_start}-${inv.page_end}`;

  async function save() {
    const changes = Object.fromEntries(Object.entries(edits).map(([k, v]) => [k, v === "" ? null : v]));
    await api(`/api/invoices/${inv.id}`, { method: "PATCH", body: JSON.stringify({ changes }),
      headers: { "Content-Type": "application/json" } });
    setEdits({}); onChange();
  }
  async function askAgent() {
    await api(`/api/invoices/${inv.id}/resolve`, jsonBody({}));
    setStatus("Agent is investigating. Proposed corrections appear below; refresh in a minute.");
  }
  async function decide(cid: number, action: "approve" | "reject") {
    await api(`/api/corrections/${cid}/${action}`, { method: "POST" });
    onChange();
  }

  const pending = inv.corrections?.filter((c) => c.status === "pending") ?? [];
  return (
    <div className="card">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0 }}>Invoice {inv.invoice_number ?? "(no number)"} <span className="muted">· {where}</span></h2>
        {inv.needs_review ? <span className="badge needs_review">needs review</span> : <span className="badge completed">valid</span>}
      </div>

      <div className="grid" style={{ marginTop: 12 }}>
        {FIELDS.map((f) => (
          <FieldRow key={f} name={f} value={edits[f] ?? inv[f] ?? ""} uncertain={inv.field_confidence?.[f] === "uncertain"}
            onChange={(v) => setEdits({ ...edits, [f]: v })} />
        ))}
      </div>
      <div className="row" style={{ marginTop: 12 }}>
        <button className="primary" disabled={!Object.keys(edits).length} onClick={save}>Save corrections</button>
        {inv.needs_review && <button onClick={askAgent}>Ask agent to investigate</button>}
        {status && <span className="muted">{status}</span>}
      </div>

      {!!inv.issues?.length && (<>
        <h2>Validation issues</h2>
        {inv.issues.map((i) => (
          <div key={i.id}><span className={`badge ${i.severity}`}>{i.severity}</span> {i.message}</div>
        ))}
      </>)}

      {pending.length > 0 && (<>
        <h2>Agent-proposed corrections</h2>
        <table><tbody>
          {pending.map((c) => (
            <tr key={c.id}>
              <td>{c.field}</td><td>{c.old_value} → <b>{c.new_value}</b></td>
              <td className="muted">{c.evidence}</td>
              <td className="row"><button onClick={() => decide(c.id, "approve")}>Approve</button>
                <button onClick={() => decide(c.id, "reject")}>Reject</button></td>
            </tr>
          ))}
        </tbody></table>
      </>)}

      {!!inv.line_items?.length && (<>
        <h2>Line items</h2>
        <table>
          <thead><tr><th>#</th><th>Description</th><th>Qty</th><th>Unit price</th><th>Amount</th></tr></thead>
          <tbody>{inv.line_items.map((li) => (
            <tr key={li.position}><td>{li.position}</td><td>{li.description}</td><td>{li.quantity}</td>
              <td>{li.unit_price}</td><td>{li.amount}</td></tr>
          ))}</tbody>
        </table>
      </>)}
    </div>
  );
}

function FieldRow({ name, value, uncertain, onChange }:
  { name: string; value: string; uncertain: boolean; onChange: (v: string) => void }) {
  return (
    <>
      <label htmlFor={name}>{name.replace("_", " ")}{uncertain && " ⚠"}</label>
      <input id={name} value={value} className={uncertain ? "uncertain" : ""} onChange={(e) => onChange(e.target.value)}
        title={uncertain ? "The extractor was unsure about this value" : undefined} />
    </>
  );
}
