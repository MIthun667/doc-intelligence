"use client";
import { AlertCircle, Bot, CheckCircle2, Eye, FileSearch, GitCompareArrows, Search, Sparkles, ZoomIn } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ExpandRow } from "./Section";
import { Pill } from "./ui";
import { FIELD_LABEL, timeAgo } from "@/lib/format";

export type ToolCall = { tool: string; input: Record<string, unknown>; result?: string; is_error?: boolean; at_ms?: number };
export type AgentRun = {
  id: string; kind: string; document_id: string | null; invoice_id: string | null; model: string | null; status: string;
  prompt: string; output: Record<string, unknown> | null; tool_calls: ToolCall[]; num_turns: number | null;
  cost_usd: number | null; duration_ms: number | null; error: string | null; started_at: string; filename: string | null;
};

export const KIND: Record<string, { label: string; icon: typeof Bot }> = {
  referee: { label: "Settled a disagreement", icon: Sparkles },
  cross_check: { label: "Compared with the ledger", icon: GitCompareArrows },
  resolve: { label: "Checked a flagged invoice", icon: FileSearch },
};

const TOOL: Record<string, { label: string; icon: typeof Bot }> = {
  view_page: { label: "Looked at the page", icon: Eye },
  zoom_page: { label: "Zoomed in", icon: ZoomIn },
  get_document_pages: { label: "Read the page text", icon: FileSearch },
  get_invoice: { label: "Opened the invoice", icon: FileSearch },
  find_invoices: { label: "Looked up invoices", icon: Search },
  search_documents: { label: "Searched documents", icon: Search },
  compare_invoices: { label: "Compared two records", icon: GitCompareArrows },
  propose_correction: { label: "Suggested a correction", icon: Sparkles },
};

function describeInput(c: ToolCall): string {
  const i = c.input as Record<string, number | string>;
  if (c.tool === "zoom_page") {
    const pct = (v: unknown) => Math.round(Number(v) * 100);
    return `page ${i.page}, area ${pct(i.left)}–${pct(i.right)}% across, ${pct(i.top)}–${pct(i.bottom)}% down`;
  }
  if (c.tool === "view_page" || c.tool === "get_document_pages") return `page ${i.page ?? `${i.page_start}–${i.page_end}`}`;
  if (c.tool === "propose_correction") return `${FIELD_LABEL[String(i.field)] ?? i.field} → ${i.value}`;
  if (c.tool === "search_documents") return `“${i.query}”`;
  return "";
}

/** What the agent was asked, in words (the raw prompt contains internal ids). */
function askedFor(r: AgentRun): string | null {
  if (r.kind === "referee") {
    const parts = [...r.prompt.matchAll(/- (\w+): reading A = (.*?), reading B = (.*)/g)].map(([, f, a, b]) => {
      const v = (x: string) => (x === "None" || x === "" ? "not found" : x.replace(/^'|'$/g, ""));
      return `${(FIELD_LABEL[f] ?? f).toLowerCase()} (${v(a)} vs ${v(b)})`;
    });
    return parts.length ? `The two readings disagreed on ${parts.join(", ")}.` : null;
  }
  if (r.kind === "cross_check") return "Asked to compare the two records and explain each difference.";
  if (r.kind === "resolve") return "Asked to re-check a flagged invoice against the original pages.";
  return null;
}

/** One-line result of a run, in words. */
export function runSummary(r: AgentRun): string {
  if (r.status === "failed") return r.error?.includes("max_turns") ? "Ran out of steps before deciding" : "Couldn't finish";
  const o = r.output ?? {};
  if (r.kind === "referee") {
    const ds = (o.decisions as { field: string; value: string | null; sure: boolean }[]) ?? [];
    return ds.map((d) => `${FIELD_LABEL[d.field] ?? d.field}: ${d.sure ? d.value ?? "not on the page" : "unsure"}`).join(", ") || "No decision";
  }
  if (r.kind === "cross_check") return String(o.summary ?? "");
  return String(o.summary ?? "");
}

export function RunRow({ run, open, onToggle, showFile = true }: { run: AgentRun; open: boolean; onToggle: () => void; showFile?: boolean }) {
  const k = KIND[run.kind] ?? { label: run.kind, icon: Bot };
  const Icon = k.icon;
  const decisions = run.kind === "referee" ? ((run.output?.decisions as { field: string; value: string | null; sure: boolean; evidence: string }[]) ?? []) : [];
  return (
    <ExpandRow open={open} onToggle={onToggle} dataId={run.id}
      summary={<>
        <span className={`sev ${run.status === "failed" ? "sev-danger" : "sev-ok"}`}><Icon size={16} aria-hidden /></span>
        <span className="list-main">
          <span className="list-title" style={{ display: "block" }}>{k.label}{showFile && run.filename ? <span className="muted" style={{ fontWeight: 400 }}> in {run.filename}</span> : null}</span>
          <span className="list-sub" style={{ display: "block" }}>{runSummary(run)}</span>
        </span>
        <span className="list-end">
          <span className="num" style={{ display: "block", fontWeight: 500 }}>{run.duration_ms != null ? `${(run.duration_ms / 1000).toFixed(1)} s` : "—"}</span>
          <span className="cell-sub">{run.tool_calls.length} {run.tool_calls.length === 1 ? "step" : "steps"}, {timeAgo(run.started_at)}</span>
        </span>
      </>}>
      {askedFor(run) && <p className="cell-sub" style={{ marginBottom: 8 }}>{askedFor(run)}</p>}
      <ol className="timeline">
        {run.tool_calls.map((c, i) => {
          const t = TOOL[c.tool] ?? { label: c.tool, icon: Bot };
          const TIcon = t.icon;
          return (
            <li key={i} className={c.is_error ? "bad" : ""}>
              <span className="tl-icon"><TIcon size={14} aria-hidden /></span>
              <div>
                <div><b>{t.label}</b> <span className="muted">{describeInput(c)}</span></div>
                {/* page and zoom steps return an image; their text caption is only worth showing when the step failed */}
                {c.result && (c.is_error || !["view_page", "zoom_page"].includes(c.tool)) && c.result !== "[page image]" &&
                  <div className="cell-sub tl-result">{c.result}</div>}
              </div>
              {c.at_ms != null && <span className="cell-sub num">{(c.at_ms / 1000).toFixed(1)} s</span>}
            </li>
          );
        })}
        <li>
          <span className="tl-icon">{run.status === "failed" ? <AlertCircle size={14} aria-hidden /> : <CheckCircle2 size={14} aria-hidden />}</span>
          <div><b>{run.status === "failed" ? "Stopped" : "Decided"}</b> <span className="muted">{run.status === "failed" ? run.error : runSummary(run)}</span></div>
        </li>
      </ol>
      {decisions.length > 0 && (
        <div className="stack" style={{ gap: 8, marginTop: 10 }}>
          {decisions.map((d) => (
            <div key={d.field} className="quote" style={{ margin: 0 }}>
              <b>{FIELD_LABEL[d.field] ?? d.field}: {d.value ?? "not on the page"}</b> {d.sure ? <Pill tone="success">Sure</Pill> : <Pill tone="warning">Unsure</Pill>}
              <div>{d.evidence}</div>
            </div>
          ))}
        </div>
      )}
      <div className="row cell-sub" style={{ marginTop: 10 }}>
        <span>{run.model}</span><span>{run.num_turns ?? "?"} turns</span>
        {run.cost_usd != null && <span>${run.cost_usd.toFixed(4)}</span>}
        {run.document_id && <Link className="link" href={`/documents/${run.document_id}${run.invoice_id ? `?invoice=${run.invoice_id}` : ""}`}>Open document</Link>}
      </div>
    </ExpandRow>
  );
}

export function RunList({ runs, showFile }: { runs: AgentRun[]; showFile?: boolean }) {
  const [open, setOpen] = useState<string | null>(null);
  return <>{runs.map((r) => <RunRow key={r.id} run={r} showFile={showFile} open={open === r.id} onToggle={() => setOpen(open === r.id ? null : r.id)} />)}</>;
}
