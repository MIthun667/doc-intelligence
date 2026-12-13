"use client";
import {
  AlertTriangle, ArrowLeftRight, CheckCircle2, CopyX, ExternalLink, FileWarning, GitCompareArrows, Keyboard,
  RefreshCw, Search, Sparkles, XCircle,
} from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { AgentRun, RunList } from "@/components/AgentRuns";
import { ActionMenu, FilterMenu } from "@/components/Dropdown";
import { ExpandRow, Section } from "@/components/Section";
import { Empty, Notice, PageHeader, Pill, Skeletons } from "@/components/ui";
import { FIELDS, Invoice, api, jsonBody } from "@/lib/api";
import { FIELD_LABEL, money } from "@/lib/format";

type Diff = { field: string; a: string | null; b: string | null; kind: string; likely_cause?: string; explanation?: string; delta?: string };
type Side = { invoice_id: string; document_id: string; filename: string; source: string; location: string;
  invoice_number: string | null; total: string | null; currency: string | null };
type Match = { id: string; status: string; diffs: Diff[]; agent_summary: string | null; created_at: string; a: Side | null; b: Side | null };

/** Why a comparison came out the way it did, in words a finance team uses. */
type Reason = "agree" | "typing" | "different" | "reading" | "unclear" | "checking";
const REASON: Record<Reason, { label: string; short: string; tone: string; icon: typeof CheckCircle2; color: string }> = {
  agree: { label: "Everything agrees", short: "Agrees", tone: "success", icon: CheckCircle2, color: "var(--success)" },
  typing: { label: "Typing error in the ledger", short: "Typing error", tone: "danger", icon: Keyboard, color: "var(--danger)" },
  different: { label: "Different invoices sharing a number", short: "Number clash", tone: "warning", icon: CopyX, color: "#d97706" },
  reading: { label: "Read differently from a scan", short: "Reading difference", tone: "info", icon: FileWarning, color: "var(--info)" },
  unclear: { label: "Unclear, needs a person", short: "Unclear", tone: "warning", icon: AlertTriangle, color: "#a16207" },
  checking: { label: "Being compared", short: "Checking", tone: "neutral", icon: RefreshCw, color: "var(--ink-3)" },
};
const ATTENTION: Reason[] = ["typing", "different", "unclear"];
const MONEY = new Set(["subtotal", "tax", "total"]);

function reasonOf(m: Match): Reason {
  if (m.status === "queued") return "checking";
  if (m.status === "inconclusive" || m.status === "failed") return "unclear";
  const causes = m.diffs.map((d) => d.likely_cause);
  if (m.status === "match") return m.diffs.length ? "reading" : "agree";
  if (causes.filter((c) => c === "genuine_difference").length >= 3) return "different";
  if (causes.includes("data_entry_error")) return "typing";
  if (causes.includes("extraction_error")) return "reading";
  return "unclear";
}

function rankAmount(x: { reason: Reason; delta: number | null }): number {
  return x.reason === "different" ? -1 : Math.abs(x.delta ?? 0);
}

function totalDelta(m: Match): number | null {
  const d = m.diffs.find((x) => x.field === "total");
  if (!d) return null;
  if (d.delta) return Number(d.delta);
  return d.a != null && d.b != null ? Number(d.b) - Number(d.a) : null;
}

export default function MatchingPage() {
  const [rows, setRows] = useState<Match[] | null>(null);
  const [error, setError] = useState(false);
  const [show, setShow] = useState<"attention" | "agree" | "all">("attention");
  const [sort, setSort] = useState<"amount" | "newest" | "number">("amount");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);

  const load = useCallback(() => api<Match[]>("/api/cross-checks").then((r) => { setRows(r); setError(false); }).catch(() => setError(true)), []);
  useEffect(() => { load(); const t = setInterval(load, 6000); return () => clearInterval(t); }, [load]);
  const notify = (t: string) => { setToast(t); setTimeout(() => setToast((x) => (x === t ? null : x)), 3500); };

  const all = useMemo(() => (rows ?? []).map((m) => ({ m, reason: reasonOf(m), delta: totalDelta(m) })), [rows]);
  const counts = all.reduce<Record<Reason, number>>((acc, x) => ({ ...acc, [x.reason]: (acc[x.reason] ?? 0) + 1 }),
    { agree: 0, typing: 0, different: 0, reading: 0, unclear: 0, checking: 0 });
  const agreeing = counts.agree + counts.reading;
  const attention = all.filter((x) => ATTENTION.includes(x.reason));

  const needle = q.trim().toLowerCase();
  const shown = all
    .filter((x) => show === "all" || (show === "attention" ? ATTENTION.includes(x.reason) : !ATTENTION.includes(x.reason)))
    .filter((x) => !needle || [x.m.a?.invoice_number, x.m.a?.filename, x.m.b?.filename].some((v) => v?.toLowerCase().includes(needle)))
    // For "different invoices sharing a number" the amount gap means nothing, so it doesn't rank them.
    .sort((p, r) => sort === "amount" ? rankAmount(r) - rankAmount(p)
      : sort === "newest" ? r.m.created_at.localeCompare(p.m.created_at)
      : (p.m.a?.invoice_number ?? "").localeCompare(r.m.a?.invoice_number ?? ""));

  // "Typing errors" are what change the books: show their combined value per currency.
  const atStake = attention.filter((x) => x.reason === "typing" && x.delta != null)
    .reduce<Record<string, number>>((acc, x) => { const c = x.m.a?.currency ?? ""; acc[c] = (acc[c] ?? 0) + Math.abs(x.delta!); return acc; }, {});

  return (
    <>
      <PageHeader title="Ledger matching"
        info="When the same invoice number appears in two files, such as a PDF invoice and your Excel ledger, every field is compared and the AI explains each difference." />
      {error && <div style={{ marginBottom: 16 }}><Notice tone="danger">Couldn&apos;t load the comparisons. Check that the backend is running.</Notice></div>}

      {rows && rows.length > 0 && (
        <section className="panel recon" aria-label="Summary">
          <div className="recon-ring">
            <Ring parts={(["agree", "reading", "typing", "different", "unclear", "checking"] as Reason[]).map((r) => ({ value: counts[r], color: REASON[r].color }))} />
            <div className="recon-ring-label">
              <b>{Math.round((agreeing / rows.length) * 100)}%</b>
              <span>agree</span>
            </div>
          </div>
          <div className="recon-copy">
            <h2>{attention.length ? `${attention.length} of ${rows.length} need a look` : `All ${rows.length} agree`}</h2>
            <p className="muted">{agreeing} of {rows.length} match</p>
          </div>
          <div className="recon-reasons">
            {(["typing", "different", "reading", "unclear", "agree"] as Reason[]).filter((r) => counts[r]).map((r) => {
              const R = REASON[r];
              return (
                <button key={r} className="reason" onClick={() => { setShow(ATTENTION.includes(r) ? "attention" : "agree"); setQ(""); }}>
                  <span className="reason-dot" style={{ background: R.color }} aria-hidden />
                  <span className="reason-label">{R.label}</span>
                  <span className="reason-count num">{counts[r]}</span>
                  <span className="reason-bar" aria-hidden><span style={{ width: `${(counts[r] / rows.length) * 100}%`, background: R.color }} /></span>
                </button>
              );
            })}
          </div>
          <div className="recon-stake">
            <span className="metric-label">Value of typing errors</span>
            <div className="metric-value">{Object.keys(atStake).length ? Object.entries(atStake).map(([c, v]) => money(v, c)).join(" + ") : money(0)}</div>
            {counts.typing > 0 && <span className="metric-note">{counts.typing} to correct</span>}
          </div>
        </section>
      )}

      <Section id="matching" title="Comparisons" count={shown.length}
        tools={<>
          <label className="mini-search">
            <Search size={14} aria-hidden />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Invoice or file" aria-label="Filter comparisons" />
          </label>
          <FilterMenu label="Show" value={show} onChange={setShow} options={[
            { value: "attention", label: "Need a look", count: attention.length },
            { value: "agree", label: "Agree", count: agreeing },
            { value: "all", label: "Everything", count: rows?.length ?? 0 },
          ]} />
          <FilterMenu label="Sort" value={sort} onChange={setSort} options={[
            { value: "amount", label: "Biggest difference" }, { value: "newest", label: "Newest" }, { value: "number", label: "Invoice number" },
          ]} />
        </>}>
        {rows === null && !error ? <Skeletons rows={3} /> : shown.length === 0 ? (
          <Empty icon={<GitCompareArrows size={22} />}
            title={!rows?.length ? "Nothing to compare yet" : needle ? "No matching comparisons" : show === "attention" ? "Nothing needs a look" : "None here"}>
            {!rows?.length ? "Upload an invoice and the ledger it appears in, and we'll compare them."
              : needle ? "Try another invoice number or file name." : "Switch the filter to see other comparisons."}
          </Empty>
        ) : shown.map(({ m, reason, delta }) => (
          <MatchRow key={m.id} m={m} reason={reason} delta={delta} open={open === m.id}
            onToggle={() => setOpen(open === m.id ? null : m.id)} notify={notify} reload={load} />
        ))}
      </Section>
      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}

function Ring({ parts }: { parts: { value: number; color: string }[] }) {
  const total = parts.reduce((t, p) => t + p.value, 0) || 1;
  const r = 42, c = 2 * Math.PI * r;
  let offset = 0;
  return (
    <svg viewBox="0 0 100 100" className="ring" aria-hidden>
      <circle cx="50" cy="50" r={r} fill="none" stroke="var(--sunken)" strokeWidth="10" />
      {parts.filter((p) => p.value).map((p, i) => {
        const len = (p.value / total) * c;
        const el = <circle key={i} cx="50" cy="50" r={r} fill="none" stroke={p.color} strokeWidth="10" strokeDasharray={`${Math.max(len - 1.5, 0.5)} ${c}`}
          strokeDashoffset={-offset} transform="rotate(-90 50 50)" strokeLinecap="butt" />;
        offset += len;
        return el;
      })}
    </svg>
  );
}

function MatchRow({ m, reason, delta, open, onToggle, notify, reload }:
  { m: Match; reason: Reason; delta: number | null; open: boolean; onToggle: () => void; notify: (t: string) => void; reload: () => void }) {
  const router = useRouter();
  const R = REASON[reason];
  const Icon = R.icon;
  const differing = m.diffs.map((d) => FIELD_LABEL[d.field] ?? d.field);
  const compareAgain = async () => {
    if (!m.a || !m.b) return;
    await api("/api/cross-checks", jsonBody({ invoice_a_id: m.a.invoice_id, invoice_b_id: m.b.invoice_id }));
    notify("Comparing the two files again"); reload();
  };
  const openSide = (s: Side | null) => s && router.push(`/documents/${s.document_id}?invoice=${s.invoice_id}`);
  return (
    <ExpandRow open={open} onToggle={onToggle}
      summary={<>
        <span className={`sev sev-${R.tone === "danger" ? "danger" : R.tone === "success" ? "ok" : "warning"}`} style={R.tone === "info" ? { background: "var(--info-bg)", color: "var(--info)" } : undefined}>
          <Icon size={16} aria-hidden />
        </span>
        <span className="list-main">
          <span className="list-title" style={{ display: "block" }}>Invoice {m.a?.invoice_number ?? m.b?.invoice_number}</span>
          <span className="list-sub match-files">
            <span>{m.a?.filename ?? "deleted"}</span><ArrowLeftRight size={12} aria-hidden /><span>{m.b?.filename ?? "deleted"}</span>
          </span>
          {differing.length > 0 && (
            <span className="chips">
              {differing.slice(0, 3).map((f) => <span key={f} className="chip">{f}</span>)}
              {differing.length > 3 && <span className="chip muted">+{differing.length - 3}</span>}
            </span>
          )}
        </span>
        <span className="match-end">
          {delta != null && reason !== "different" && <span className={`delta ${delta < 0 ? "neg" : "pos"}`}>{delta > 0 ? "+" : ""}{money(delta, m.a?.currency)}</span>}
          <Pill tone={R.tone}>{R.short}</Pill>
        </span>
      </>}
      actions={<ActionMenu label="Comparison actions" actions={[
        { label: `Open ${m.a?.filename ?? "first file"}`, icon: <ExternalLink size={14} />, disabled: !m.a, onSelect: () => openSide(m.a) },
        { label: `Open ${m.b?.filename ?? "second file"}`, icon: <ExternalLink size={14} />, disabled: !m.b, onSelect: () => openSide(m.b) },
        { label: "Compare again", icon: <RefreshCw size={14} />, onSelect: compareAgain },
      ]} />}>
      <MatchDetails m={m} reason={reason} compareAgain={compareAgain} />
    </ExpandRow>
  );
}

function MatchDetails({ m, reason, compareAgain }: { m: Match; reason: Reason; compareAgain: () => void }) {
  const [a, setA] = useState<Invoice | null>(null);
  const [b, setB] = useState<Invoice | null>(null);
  const [runs, setRuns] = useState<AgentRun[]>([]);
  useEffect(() => {
    if (m.a) api<Invoice>(`/api/invoices/${m.a.invoice_id}`).then(setA).catch(() => {});
    if (m.b) api<Invoice>(`/api/invoices/${m.b.invoice_id}`).then(setB).catch(() => {});
    api<AgentRun[]>(`/api/agent-runs?cross_check_id=${m.id}&limit=5`).then(setRuns).catch(() => {});
  }, [m.a, m.b, m.id]);
  const byField = Object.fromEntries(m.diffs.map((d) => [d.field, d]));
  const cur = m.a?.currency ?? m.b?.currency;
  const fmt = (f: string, v: unknown) => (v == null || v === "" ? <span className="muted">Not shown</span> : MONEY.has(f) ? money(String(v), cur) : String(v));
  return (
    <div className="match-details">
      {reason === "different" && <div style={{ marginBottom: 12 }}><Notice tone="warning">These look like two different invoices that share the number {m.a?.invoice_number}. Check whether a supplier reused a number or one was keyed in wrong.</Notice></div>}
      <table className="compare-table">
        <thead>
          <tr>
            <th>Field</th>
            <th><Link className="link" href={m.a ? `/documents/${m.a.document_id}?invoice=${m.a.invoice_id}` : "#"}>{m.a?.filename}</Link><div className="cell-sub">{m.a?.location}</div></th>
            <th><Link className="link" href={m.b ? `/documents/${m.b.document_id}?invoice=${m.b.invoice_id}` : "#"}>{m.b?.filename}</Link><div className="cell-sub">{m.b?.location}</div></th>
          </tr>
        </thead>
        <tbody>
          {FIELDS.map((f) => {
            const d = byField[f];
            const va = d ? d.a : a?.[f as keyof Invoice], vb = d ? d.b : b?.[f as keyof Invoice];
            return (
              <tr key={f} className={d ? "differs" : ""}>
                <td>
                  <span className="cmp-field">{d ? <XCircle size={14} aria-hidden /> : <CheckCircle2 size={14} aria-hidden />} {FIELD_LABEL[f]}</span>
                  {d?.likely_cause && <div className="cell-sub">{({ data_entry_error: "Typing error", extraction_error: "Read differently", genuine_difference: "Different on the documents", unknown: "Unclear" } as Record<string, string>)[d.likely_cause] ?? d.likely_cause}</div>}
                </td>
                <td className={MONEY.has(f) ? "num" : ""}>{a || d ? fmt(f, va) : <span className="skeleton" style={{ display: "inline-block", width: 80 }} />}</td>
                <td className={MONEY.has(f) ? "num" : ""}>{b || d ? fmt(f, vb) : <span className="skeleton" style={{ display: "inline-block", width: 80 }} />}
                  {d?.delta && <span className={`delta sm ${Number(d.delta) < 0 ? "neg" : "pos"}`}>{Number(d.delta) > 0 ? "+" : ""}{money(d.delta, cur)}</span>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {m.agent_summary && m.status !== "match" && <div className="ai-note" style={{ marginTop: 12 }}><Sparkles size={16} aria-label="AI explanation" /><p>{m.agent_summary}</p></div>}
      {m.diffs.some((d) => d.explanation) && (
        <details className="history" style={{ marginTop: 10 }}>
          <summary>AI notes per field</summary>
          <ul style={{ margin: "8px 0 0", paddingLeft: 18 }}>
            {m.diffs.filter((d) => d.explanation).map((d) => <li key={d.field}><b>{FIELD_LABEL[d.field] ?? d.field}:</b> {d.explanation}</li>)}
          </ul>
        </details>
      )}
      {runs.length > 0 && (
        <div className="panel" style={{ marginTop: 12, boxShadow: "none", border: "1px solid var(--line)" }}>
          <div style={{ padding: "10px 14px 0" }}><h3>How the AI checked</h3></div>
          <RunList runs={runs} showFile={false} />
        </div>
      )}
      <div className="row" style={{ marginTop: 12 }}>
        {m.a && <Link className="btn btn-sm" href={`/documents/${m.a.document_id}?invoice=${m.a.invoice_id}`}>Open {m.a.filename}</Link>}
        {m.b && <Link className="btn btn-sm" href={`/documents/${m.b.document_id}?invoice=${m.b.invoice_id}`}>Open {m.b.filename}</Link>}
        <button className="btn btn-sm btn-ghost" onClick={compareAgain}><RefreshCw size={14} aria-hidden /> Compare again</button>
      </div>
    </div>
  );
}
