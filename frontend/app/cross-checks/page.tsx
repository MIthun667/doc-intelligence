"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type Diff = { field: string; a: string | null; b: string | null; kind: string; likely_cause?: string; explanation?: string };
type Side = { invoice_id: string; document_id: string; filename: string; source: string; location: string;
  invoice_number: string | null; total: string | null; currency: string | null };
type CrossCheck = { id: string; status: string; diffs: Diff[]; agent_summary: string | null;
  cost_usd: number | null; created_at: string; a: Side | null; b: Side | null };

// Problems first, then pending, then clean matches.
const ORDER: Record<string, number> = { mismatch: 0, inconclusive: 1, failed: 2, queued: 3, match: 4 };

function SideLink({ side }: { side: Side | null }) {
  if (!side) return <span className="muted">(record deleted)</span>;
  return (
    <span>
      <Link href={`/documents/${side.document_id}`}>{side.filename}</Link>
      <span className="muted"> · {side.location}</span>
    </span>
  );
}

export default function CrossChecks() {
  const [rows, setRows] = useState<CrossCheck[]>([]);
  const [onlyProblems, setOnlyProblems] = useState(false);
  useEffect(() => {
    const load = () => api<CrossCheck[]>("/api/cross-checks").then(setRows).catch(() => {});
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const shown = rows
    .filter((c) => !onlyProblems || c.status !== "match")
    .sort((x, y) => (ORDER[x.status] ?? 9) - (ORDER[y.status] ?? 9));
  const counts = rows.reduce<Record<string, number>>((m, c) => ({ ...m, [c.status]: (m[c.status] ?? 0) + 1 }), {});

  return (
    <>
      <h1>Cross-verification</h1>
      <p className="muted">Records from different files that share an invoice number (PDF vs PDF, PDF vs spreadsheet)
        are paired automatically. Pairs that already agree are marked as matches without running the agent; the
        agent investigates and explains every real difference.</p>
      <div className="row" style={{ marginBottom: 12 }}>
        {Object.entries(counts).map(([k, v]) => <span key={k} className={`badge ${k}`}>{v} {k}</span>)}
        <label className="row" style={{ marginLeft: "auto" }}>
          <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} />
          Only show problems
        </label>
      </div>
      {shown.map((c) => (
        <div className="card" key={c.id}>
          <div className="row" style={{ justifyContent: "space-between" }}>
            <h2 style={{ margin: 0 }}>
              Invoice {c.a?.invoice_number ?? c.b?.invoice_number ?? "?"}{" "}
              <span className={`badge ${c.status}`}>{c.status}</span>
            </h2>
            <span className="muted">
              {c.cost_usd ? `agent cost $${c.cost_usd.toFixed(4)}` : c.status === "match" ? "no agent needed" : ""}
            </span>
          </div>
          <div style={{ margin: "8px 0" }}>
            <div><b>A</b> <SideLink side={c.a} /></div>
            <div><b>B</b> <SideLink side={c.b} /></div>
          </div>
          {c.agent_summary && c.status !== "match" && <p>{c.agent_summary}</p>}
          {c.diffs.length > 0 && (
            <table>
              <thead><tr><th>Field</th><th>A: {c.a?.filename}</th><th>B: {c.b?.filename}</th>
                <th>Likely cause</th><th>Explanation</th></tr></thead>
              <tbody>{c.diffs.map((d, i) => (
                <tr key={i}><td>{d.field}</td><td>{d.a ?? "—"}</td><td>{d.b ?? "—"}</td>
                  <td>{d.likely_cause?.replaceAll("_", " ") ?? ""}</td><td className="muted">{d.explanation ?? ""}</td></tr>
              ))}</tbody>
            </table>
          )}
        </div>
      ))}
      {shown.length === 0 && <p className="muted">{rows.length ? "No problems found." : "No cross-checks yet."}</p>}
    </>
  );
}
