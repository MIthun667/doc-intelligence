"use client";
import { AlertCircle, AlertTriangle, CheckCircle2, ExternalLink, RotateCcw, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ActionMenu, FilterMenu } from "@/components/Dropdown";
import { ExpandRow, Section } from "@/components/Section";
import { Empty, Skeletons } from "@/components/ui";
import { api, jsonBody } from "@/lib/api";
import { date, invoiceTitle, location, money } from "@/lib/format";
import type { Inv, Notify } from "./types";

type F = "all" | "problems" | "unclear" | "missing";
const has = (i: Inv, test: (rule: string, sev: string) => boolean) => i.issues.some((x) => test(x.rule, x.severity));
const MATCH: Record<F, (i: Inv) => boolean> = {
  all: () => true,
  problems: (i) => has(i, (rule) => ["total_mismatch", "line_items_mismatch", "line_item_math", "duplicate_invoice"].includes(rule)),
  unclear: (i) => has(i, (rule) => rule === "low_confidence"),
  missing: (i) => has(i, (rule) => rule === "missing_field"),
};
const severity = (i: Inv) => (has(i, (_, s) => s === "error") ? "danger" : "warning");

export function Attention({ items, loading, reload, notify }: { items: Inv[]; loading: boolean; reload: () => void; notify: Notify }) {
  const router = useRouter();
  const [filter, setFilter] = useState<F>("all");
  const [open, setOpen] = useState<string | null>(null);
  const shown = items.filter(MATCH[filter]).sort((a, b) => (severity(a) === "danger" ? -1 : 1) - (severity(b) === "danger" ? -1 : 1));
  const href = (i: Inv) => `/documents/${i.document_id}?invoice=${i.id}`;

  const markReviewed = async (i: Inv) => { await api(`/api/invoices/${i.id}/mark-reviewed`, { method: "POST" }); notify("Marked as reviewed"); reload(); };
  const askAi = async (i: Inv) => { await api(`/api/invoices/${i.id}/resolve`, jsonBody({})); notify("AI is checking the invoice. Suggestions appear on the invoice page."); };
  const readAgain = async (i: Inv) => { await api(`/api/documents/${i.document_id}/reprocess`, { method: "POST" }); notify("Reading the file again"); reload(); };

  return (
    <Section id="attention" title="Needs your attention" count={items.length}
      tools={<FilterMenu label="Show" value={filter} onChange={setFilter} options={[
        { value: "all", label: "Everything", count: items.length },
        { value: "problems", label: "Numbers or duplicates", count: items.filter(MATCH.problems).length },
        { value: "unclear", label: "Hard to read", count: items.filter(MATCH.unclear).length },
        { value: "missing", label: "Missing details", count: items.filter(MATCH.missing).length },
      ]} />}>
      {loading ? <Skeletons /> : shown.length === 0 ? (
        <Empty icon={<CheckCircle2 size={22} />} title={items.length ? "Nothing in this group" : "All caught up"}>
          {items.length ? "Try another filter." : "No invoices are waiting for a check."}
        </Empty>
      ) : (
        <>
          {shown.slice(0, 6).map((i) => {
            const sev = severity(i);
            const issues = [...i.issues].sort((a, b) => (a.severity === "error" ? -1 : 1) - (b.severity === "error" ? -1 : 1));
            return (
              <ExpandRow key={i.id} open={open === i.id} onToggle={() => setOpen(open === i.id ? null : i.id)}
                summary={<>
                  <span className={`sev sev-${sev}`}>{sev === "danger" ? <AlertCircle size={16} aria-label="Problem" /> : <AlertTriangle size={16} aria-label="Check" />}</span>
                  <span className="list-main">
                    <span className="list-title" style={{ display: "block" }}>{invoiceTitle(i)}</span>
                    <span className="list-sub" style={{ display: "block" }}>{issues[0]?.message ?? "Flagged for a check"}{issues.length > 1 ? `, and ${issues.length - 1} more` : ""}</span>
                  </span>
                  <span className="list-end num">{money(i.total, i.currency)}</span>
                </>}
                actions={<ActionMenu label={`Actions for ${invoiceTitle(i)}`} actions={[
                  { label: "Open and fix", icon: <ExternalLink size={14} />, onSelect: () => router.push(href(i)) },
                  { label: "Ask AI to check", icon: <Sparkles size={14} />, onSelect: () => askAi(i) },
                  { label: "Mark as reviewed", icon: <CheckCircle2 size={14} />, onSelect: () => markReviewed(i) },
                  { label: "Read the file again", icon: <RotateCcw size={14} />, onSelect: () => readAgain(i) },
                ]} />}>
                <dl className="kv">
                  <div><dt>Invoice number</dt><dd>{i.invoice_number ?? "—"}</dd></div>
                  <div><dt>Date</dt><dd>{date(i.invoice_date)}</dd></div>
                  <div><dt>Total</dt><dd>{money(i.total, i.currency)}</dd></div>
                  <div><dt>From</dt><dd title={i.filename ?? ""} style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{i.filename}, {location(i).toLowerCase()}</dd></div>
                </dl>
                <div className="mini-problems">
                  {issues.map((x) => (
                    <div key={x.id} className="mini-problem" style={{ color: x.severity === "error" ? "var(--danger)" : "var(--warning)" }}>
                      {x.severity === "error" ? <AlertCircle size={14} aria-hidden /> : <AlertTriangle size={14} aria-hidden />}
                      <span style={{ color: "var(--ink)" }}>{x.message}</span>
                    </div>
                  ))}
                </div>
                <div className="row">
                  <Link href={href(i)} className="btn btn-sm btn-primary">Open and fix</Link>
                  <button className="btn btn-sm" onClick={() => markReviewed(i)}><CheckCircle2 size={14} aria-hidden /> Looks right, mark reviewed</button>
                </div>
              </ExpandRow>
            );
          })}
          {shown.length > 6 && <div className="section-foot"><Link href="/review" className="panel-link">Show all {shown.length}</Link></div>}
        </>
      )}
    </Section>
  );
}
