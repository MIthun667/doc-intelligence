"use client";
import { FileSearch, Search as SearchIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Empty, Notice, PageHeader, Pill } from "@/components/ui";
import { Invoice, api } from "@/lib/api";
import { date, location, money } from "@/lib/format";

type Hit = { document_id: string; filename: string; page_no: number; snippet: string; score: number };
type Row = Invoice & { filename: string | null };
const MODES = [
  { key: "hybrid", label: "Best match" },
  { key: "keyword", label: "Exact words" },
  { key: "semantic", label: "Similar meaning" },
];

export default function SearchPage() {
  const [q, setQ] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [filters, setFilters] = useState({ supplier: "", invoice_number: "", min_total: "", max_total: "", needs_review: "" });
  const [rows, setRows] = useState<Row[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function search(e: React.FormEvent) {
    e.preventDefault();
    if (q.trim().length < 2) return;
    setError(null);
    try { setHits(await api<Hit[]>(`/api/search?${new URLSearchParams({ q: q.trim(), mode })}`)); }
    catch { setError("Search isn't available right now. Try again in a moment."); }
  }
  async function find(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    const params = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== ""));
    try { setRows(await api<Row[]>(`/api/invoices?${params}`)); }
    catch { setError("Couldn't load invoices. Check the amounts are numbers and try again."); }
  }
  const set = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setFilters({ ...filters, [k]: e.target.value });

  return (
    <>
      <PageHeader title="Search" description="Search the text of every document, or find invoices by supplier, number or amount." />
      {error && <div style={{ marginBottom: 16 }}><Notice tone="danger">{error}</Notice></div>}

      <section className="panel">
        <form className="searchbar" onSubmit={search} role="search">
          <input className="input" aria-label="Search documents" placeholder="Try “office chairs” or “late payment fee”"
            value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn btn-primary" disabled={q.trim().length < 2}><SearchIcon size={16} aria-hidden /> Search</button>
        </form>
        <div className="row" style={{ padding: "0 14px 14px" }}>
          <div className="segmented" role="radiogroup" aria-label="Search type">
            {MODES.map((m) => (
              <button key={m.key} type="button" role="radio" aria-checked={mode === m.key}
                className={mode === m.key ? "active" : ""} onClick={() => setMode(m.key)}>{m.label}</button>
            ))}
          </div>
        </div>
        {hits && (hits.length === 0 ? (
          <Empty icon={<FileSearch size={22} />} title="No matches">Try other words, or switch to “Similar meaning”.</Empty>
        ) : (
          <div style={{ borderTop: "1px solid var(--line)" }}>
            {hits.map((h, i) => (
              <div key={i} className="hit">
                <Link href={`/documents/${h.document_id}`} className="cell-title">{h.filename}</Link>
                <span className="cell-sub"> page {h.page_no}</span>
                <p>{h.snippet}</p>
              </div>
            ))}
          </div>
        ))}
      </section>

      <section className="panel">
        <div className="panel-head"><h2>Find invoices</h2></div>
        <form className="filters" onSubmit={find}>
          <input className="input" aria-label="Supplier" placeholder="Supplier" value={filters.supplier} onChange={set("supplier")} />
          <input className="input" aria-label="Invoice number" placeholder="Invoice number" value={filters.invoice_number} onChange={set("invoice_number")} />
          <input className="input" aria-label="Minimum total" placeholder="Min total" inputMode="decimal" value={filters.min_total} onChange={set("min_total")} />
          <input className="input" aria-label="Maximum total" placeholder="Max total" inputMode="decimal" value={filters.max_total} onChange={set("max_total")} />
          <select className="select" aria-label="Status" value={filters.needs_review} onChange={set("needs_review")}>
            <option value="">Any status</option><option value="true">Needs review</option><option value="false">Checked</option>
          </select>
          <button className="btn btn-primary">Find</button>
        </form>
        {rows && (rows.length === 0 ? (
          <Empty icon={<FileSearch size={22} />} title="No invoices found">Try fewer filters.</Empty>
        ) : (
          <table className="table" style={{ borderTop: "1px solid var(--line)" }}>
            <thead><tr><th>Invoice</th><th className="hide-sm">Date</th><th className="hide-sm">File</th><th className="num">Total</th><th>Status</th></tr></thead>
            <tbody>{rows.map((r) => (
              <tr key={r.id}>
                <td><Link href={`/documents/${r.document_id}?invoice=${r.id}`} className="cell-title">{r.invoice_number ?? "No number"}</Link>
                  <div className="cell-sub">{r.supplier_name ?? "Unknown supplier"}</div></td>
                <td className="hide-sm">{date(r.invoice_date)}</td>
                <td className="hide-sm"><div>{r.filename}</div><div className="cell-sub">{location(r)}</div></td>
                <td className="num">{money(r.total, r.currency)}</td>
                <td>{r.needs_review ? <Pill tone="warning">Needs review</Pill> : <Pill tone="success">Checked</Pill>}</td>
              </tr>
            ))}</tbody>
          </table>
        ))}
      </section>
    </>
  );
}
