"use client";
import Link from "next/link";
import { useState } from "react";
import { Invoice, api } from "@/lib/api";

type Hit = { document_id: string; filename: string; page_no: number; snippet: string; score: number };

export default function SearchPage() {
  const [q, setQ] = useState("");
  const [mode, setMode] = useState("hybrid");
  const [hits, setHits] = useState<Hit[] | null>(null);
  const [filters, setFilters] = useState({ supplier: "", invoice_number: "", min_total: "", max_total: "", needs_review: "" });
  const [invoices, setInvoices] = useState<Invoice[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function runSearch(e: React.FormEvent) {
    e.preventDefault(); setError(null);
    try { setHits(await api<Hit[]>(`/api/search?${new URLSearchParams({ q, mode })}`)); }
    catch (err) { setError(String(err)); }
  }
  async function runFilter(e: React.FormEvent) {
    e.preventDefault(); setError(null);
    const params = new URLSearchParams(Object.entries(filters).filter(([, v]) => v !== ""));
    try { setInvoices(await api<Invoice[]>(`/api/invoices?${params}`)); }
    catch (err) { setError(String(err)); }
  }

  return (
    <>
      <h1>Search</h1>
      {error && <p className="err">{error}</p>}
      <form className="card row" onSubmit={runSearch}>
        <input style={{ flex: 1 }} placeholder='Search document text, e.g. "late payment fee" or "office chairs"'
          value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="hybrid">Hybrid</option><option value="keyword">Keyword</option><option value="semantic">Semantic</option>
        </select>
        <button className="primary" disabled={q.length < 2}>Search</button>
      </form>
      {hits && (
        <table>
          <thead><tr><th>Document</th><th>Page</th><th>Snippet</th><th>Score</th></tr></thead>
          <tbody>{hits.map((h, i) => (
            <tr key={i}><td><Link href={`/documents/${h.document_id}`}>{h.filename}</Link></td><td>{h.page_no}</td>
              <td>{h.snippet}</td><td className="muted">{h.score.toFixed(3)}</td></tr>
          ))}{hits.length === 0 && <tr><td colSpan={4} className="muted">No matches</td></tr>}</tbody>
        </table>
      )}

      <h2>Filter invoices</h2>
      <form className="card row" onSubmit={runFilter}>
        <input placeholder="Supplier" value={filters.supplier} onChange={(e) => setFilters({ ...filters, supplier: e.target.value })} />
        <input placeholder="Invoice number" value={filters.invoice_number} onChange={(e) => setFilters({ ...filters, invoice_number: e.target.value })} />
        <input placeholder="Min total" type="number" value={filters.min_total} onChange={(e) => setFilters({ ...filters, min_total: e.target.value })} />
        <input placeholder="Max total" type="number" value={filters.max_total} onChange={(e) => setFilters({ ...filters, max_total: e.target.value })} />
        <select value={filters.needs_review} onChange={(e) => setFilters({ ...filters, needs_review: e.target.value })}>
          <option value="">Any status</option><option value="true">Needs review</option><option value="false">Valid</option>
        </select>
        <button className="primary">Filter</button>
      </form>
      {invoices && (
        <table>
          <thead><tr><th>Number</th><th>Date</th><th>Supplier</th><th>Customer</th><th>Total</th><th>Source</th><th>Status</th></tr></thead>
          <tbody>{invoices.map((i) => (
            <tr key={i.id}>
              <td><Link href={`/documents/${i.document_id}`}>{i.invoice_number ?? "-"}</Link></td><td>{i.invoice_date}</td>
              <td>{i.supplier_name}</td><td>{i.customer_name}</td><td>{i.total} {i.currency}</td><td>{i.source}</td>
              <td>{i.needs_review ? <span className="badge needs_review">review</span> : <span className="badge completed">valid</span>}</td>
            </tr>
          ))}</tbody>
        </table>
      )}
    </>
  );
}
