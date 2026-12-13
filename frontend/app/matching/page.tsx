"use client";
import { GitCompareArrows, Sparkles } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Empty, Notice, PageHeader, Pill } from "@/components/ui";
import { api } from "@/lib/api";
import { CAUSE, FIELD_LABEL, MATCH_STATUS, money } from "@/lib/format";

type Diff = { field: string; a: string | null; b: string | null; kind: string; likely_cause?: string; explanation?: string };
type Side = { invoice_id: string; document_id: string; filename: string; source: string; location: string;
  invoice_number: string | null; total: string | null; currency: string | null };
type Match = { id: string; status: string; diffs: Diff[]; agent_summary: string | null; created_at: string;
  a: Side | null; b: Side | null };

const MONEY = new Set(["subtotal", "tax", "total"]);
const ORDER: Record<string, number> = { mismatch: 0, inconclusive: 1, failed: 2, queued: 3, match: 4 };

export default function MatchingPage() {
  const [rows, setRows] = useState<Match[] | null>(null);
  const [error, setError] = useState(false);
  const [show, setShow] = useState<"problems" | "all">("problems");

  useEffect(() => {
    const load = () => api<Match[]>("/api/cross-checks").then((r) => { setRows(r); setError(false); }).catch(() => setError(true));
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const problems = (rows ?? []).filter((r) => r.status !== "match");
  const shown = (show === "problems" ? problems : rows ?? []).slice()
    .sort((x, y) => (ORDER[x.status] ?? 9) - (ORDER[y.status] ?? 9));
  const matched = (rows ?? []).length - problems.length;

  return (
    <>
      <PageHeader title="Ledger matching"
        description="When the same invoice number shows up in two files, such as a PDF invoice and your Excel ledger, we compare them. Differences are explained by AI." />

      {error && <Notice tone="danger">Couldn&apos;t load the comparisons. Check that the backend is running.</Notice>}

      <section className="panel">
        <div className="tabs" role="tablist">
          <button role="tab" aria-selected={show === "problems"} className={`tab ${show === "problems" ? "active" : ""}`}
            onClick={() => setShow("problems")}>Differences <span className="tab-count">{problems.length}</span></button>
          <button role="tab" aria-selected={show === "all"} className={`tab ${show === "all" ? "active" : ""}`}
            onClick={() => setShow("all")}>All comparisons <span className="tab-count">{rows?.length ?? 0}</span></button>
        </div>

        {rows === null && !error ? (
          <div className="panel-body stack">{[0, 1].map((i) => <div key={i} className="skeleton" />)}</div>
        ) : shown.length === 0 ? (
          <Empty icon={<GitCompareArrows size={22} />} title={rows?.length ? "No differences found" : "Nothing to compare yet"}>
            {rows?.length ? `All ${matched} matched invoices agree.` : "Upload an invoice and the ledger it appears in, and we'll compare them."}
          </Empty>
        ) : shown.map((m) => <MatchRow key={m.id} m={m} />)}
      </section>
    </>
  );
}

function SideBox({ label, side }: { label: string; side: Side | null }) {
  if (!side) return <div className="compare-side muted">This record was deleted.</div>;
  return (
    <div className="compare-side">
      <div className="cell-sub">{label}</div>
      <Link href={`/documents/${side.document_id}?invoice=${side.invoice_id}`} className="cell-title">{side.filename}</Link>
      <div className="cell-sub">{side.location}</div>
      <div className="diff-value" style={{ marginTop: 6 }}>{money(side.total, side.currency)}</div>
    </div>
  );
}

function MatchRow({ m }: { m: Match }) {
  const status = MATCH_STATUS[m.status] ?? { label: m.status, tone: "neutral" };
  const currency = m.a?.currency ?? m.b?.currency;
  const fmt = (field: string, v: string | null) => (v == null ? "Not shown" : MONEY.has(field) ? money(v, currency) : v);
  return (
    <div className="panel-body" style={{ borderBottom: "1px solid var(--line)" }}>
      <div className="row">
        <h2>Invoice {m.a?.invoice_number ?? m.b?.invoice_number ?? "?"}</h2>
        <Pill tone={status.tone}>{status.label}</Pill>
      </div>
      <div className="compare">
        <SideBox label="First file" side={m.a} />
        <SideBox label="Second file" side={m.b} />
      </div>
      {m.diffs.length > 0 && (
        <table className="table" style={{ border: "1px solid var(--line)", borderRadius: 6 }}>
          <thead><tr><th>Field</th><th className="num">{m.a?.filename ?? "First file"}</th><th className="num">{m.b?.filename ?? "Second file"}</th><th>Likely reason</th></tr></thead>
          <tbody>
            {m.diffs.map((d, i) => (
              <tr key={i}>
                <td>{FIELD_LABEL[d.field] ?? d.field}</td>
                <td className="num diff-value">{fmt(d.field, d.a)}</td>
                <td className="num diff-value diff-bad">{fmt(d.field, d.b)}</td>
                <td>{d.likely_cause ? CAUSE[d.likely_cause] ?? d.likely_cause : <span className="muted">Being checked</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {m.agent_summary && m.status !== "match" && (
        <div className="row" style={{ alignItems: "flex-start", marginTop: 12, gap: 10 }}>
          <Sparkles size={16} style={{ color: "var(--brand)", marginTop: 2, flexShrink: 0 }} aria-label="AI explanation" />
          <p style={{ margin: 0, color: "var(--ink-2)", maxWidth: "80ch" }}>{m.agent_summary}</p>
        </div>
      )}
    </div>
  );
}
