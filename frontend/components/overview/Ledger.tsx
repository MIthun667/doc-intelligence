"use client";
import { ArrowLeftRight, CheckCircle2, ExternalLink, GitCompareArrows, RefreshCw, Sparkles, XCircle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ActionMenu, FilterMenu } from "@/components/Dropdown";
import { ExpandRow, Section } from "@/components/Section";
import { Empty, Pill, Skeletons } from "@/components/ui";
import { jsonBody, api } from "@/lib/api";
import { CAUSE, FIELD_LABEL, MATCH_STATUS, money } from "@/lib/format";
import type { Match, Notify } from "./types";

const MONEY = new Set(["subtotal", "tax", "total"]);

/** "Total differs", "Total and tax differ", "Total, tax and date differ". */
function differs(m: Match): string {
  if (!m.diffs.length) return "Being compared";
  const names = m.diffs.map((d) => (FIELD_LABEL[d.field] ?? d.field).toLowerCase());
  const list = names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `${list[0].toUpperCase()}${list.slice(1)} ${names.length === 1 ? "differs" : "differ"}`;
}

export function Ledger({ items, loading, notify, reload }: { items: Match[]; loading: boolean; notify: Notify; reload: () => void }) {
  const router = useRouter();
  const [filter, setFilter] = useState<"diff" | "all">("diff");
  const [open, setOpen] = useState<string | null>(null);
  const diffs = items.filter((m) => m.status !== "match");
  const ok = items.length - diffs.length;
  const shown = (filter === "diff" ? diffs : items).slice().sort((a, b) => (a.status === "match" ? 1 : 0) - (b.status === "match" ? 1 : 0));

  const checkAgain = async (m: Match) => {
    if (!m.a || !m.b) return;
    await api("/api/cross-checks", jsonBody({ invoice_a_id: m.a.invoice_id, invoice_b_id: m.b.invoice_id }));
    notify("Comparing the two files again"); reload();
  };
  const fmt = (m: Match, field: string, v: string | null) => (v == null ? "Not shown" : MONEY.has(field) ? money(v, m.a?.currency ?? m.b?.currency) : v);

  return (
    <Section id="ledger" title="Ledger differences" count={diffs.length}
      tools={<FilterMenu label="Show" value={filter} onChange={setFilter} options={[
        { value: "diff", label: "Differences only", count: diffs.length },
        { value: "all", label: "All comparisons", count: items.length },
      ]} />}>
      {items.length > 0 && (
        <div className="ledger-summary">
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="panel-sub">{ok} of {items.length} invoices agree with the ledger</span>
            <Link href="/matching" className="panel-link">Open matching</Link>
          </div>
          <div className="seg" aria-hidden>
            <span className="ok" style={{ width: `${(ok / items.length) * 100}%` }} />
            <span className="bad" style={{ width: `${(diffs.length / items.length) * 100}%` }} />
          </div>
        </div>
      )}
      {loading ? <Skeletons rows={2} /> : shown.length === 0 ? (
        <Empty icon={<GitCompareArrows size={22} />} title={items.length ? "No differences" : "Nothing to compare yet"}>
          {items.length ? "Every invoice matches the ledger." : "Upload an invoice and the ledger it appears in."}
        </Empty>
      ) : (
        <div style={{ marginTop: 8 }}>
          {shown.slice(0, 5).map((m) => {
            const bad = m.status !== "match";
            const st = MATCH_STATUS[m.status] ?? { label: m.status, tone: "neutral" };
            return (
              <ExpandRow key={m.id} open={open === m.id} onToggle={() => setOpen(open === m.id ? null : m.id)}
                summary={<>
                  <span className={`sev ${bad ? "sev-danger" : "sev-ok"}`}>{bad ? <XCircle size={16} aria-hidden /> : <CheckCircle2 size={16} aria-hidden />}</span>
                  <span className="list-main">
                    <span className="list-title" style={{ display: "block" }}>Invoice {m.a?.invoice_number ?? m.b?.invoice_number}</span>
                    <span className="list-sub" style={{ display: "block" }}>{bad ? differs(m) : "All fields agree"}</span>
                  </span>
                  <Pill tone={st.tone}>{st.label}</Pill>
                </>}
                actions={<ActionMenu label="Comparison actions" actions={[
                  { label: `Open ${m.a?.filename ?? "first file"}`, icon: <ExternalLink size={14} />, disabled: !m.a, onSelect: () => m.a && router.push(`/documents/${m.a.document_id}?invoice=${m.a.invoice_id}`) },
                  { label: `Open ${m.b?.filename ?? "second file"}`, icon: <ExternalLink size={14} />, disabled: !m.b, onSelect: () => m.b && router.push(`/documents/${m.b.document_id}?invoice=${m.b.invoice_id}`) },
                  { label: "Compare again", icon: <RefreshCw size={14} />, onSelect: () => checkAgain(m) },
                ]} />}>
                {(m.diffs.length ? m.diffs : [{ field: "total", a: m.a?.total ?? null, b: m.b?.total ?? null, kind: "same" }]).map((d) => (
                  <div key={d.field}>
                    <div className="cell-sub">{FIELD_LABEL[d.field] ?? d.field}{d.likely_cause ? `: ${CAUSE[d.likely_cause] ?? d.likely_cause}` : ""}</div>
                    <div className="vs">
                      <div className="vs-side"><div className="cell-sub">{m.a?.filename}</div><div className="diff-value">{fmt(m, d.field, d.a)}</div></div>
                      {d.delta ? <span className="vs-delta">{Number(d.delta) > 0 ? "+" : ""}{money(d.delta, m.a?.currency)}</span> : <ArrowLeftRight size={16} className="muted" aria-hidden />}
                      <div className="vs-side"><div className="cell-sub">{m.b?.filename}</div><div className={`diff-value ${bad ? "diff-bad" : ""}`}>{fmt(m, d.field, d.b)}</div></div>
                    </div>
                  </div>
                ))}
                {m.agent_summary && bad && <div className="ai-note" style={{ marginTop: 4 }}><Sparkles size={16} aria-label="AI explanation" /><p>{m.agent_summary}</p></div>}
              </ExpandRow>
            );
          })}
        </div>
      )}
    </Section>
  );
}
