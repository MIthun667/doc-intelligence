"use client";
import { BadgeCheck, Gauge, ShieldCheck, Sparkles, UserCheck } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Section } from "@/components/Section";
import { Notice, PageHeader, Skeletons } from "@/components/ui";
import { api } from "@/lib/api";
import { FIELD_LABEL, date } from "@/lib/format";

type Quality = {
  invoices: number; auto_approved: number; straight_through_rate: number | null; verified_field_share: number | null;
  field_verification: Record<string, Record<string, number>>; review_reasons: Record<string, number>;
  referee: { runs: number; failed: number; decisions: number; sure: number; avg_seconds: number | null; cost_usd: number };
  corrections: { total: number; by_field: Record<string, number>; to_verified_fields: number };
  daily: { day: string; auto: number; total: number }[];
  evaluation: null | {
    run_at: string; rescored_at?: string; documents: number; invoices: number; labelled_fields: number;
    auto_approved_field_accuracy: number; auto_approved_fields: number; auto_approved_accuracy_95pct_lower_bound: number;
    auto_approved_invoice_exact: number; straight_through_rate: number; overall_field_accuracy: number;
    invented_values_on_absent_fields: string; per_field_accuracy: Record<string, number | null>;
    per_source_accuracy: Record<string, number>; document_success_rate: number; throughput_docs_per_minute: number;
  };
};

const VERIFY: { key: string; label: string; color: string }[] = [
  { key: "agreed", label: "Both readings agreed", color: "var(--success)" },
  { key: "referee", label: "Settled by the AI referee", color: "var(--info)" },
  { key: "user", label: "Checked by a person", color: "#7c3aed" },
  { key: "uncertain", label: "Hard to read", color: "#d97706" },
  { key: "disputed", label: "Readings disagree", color: "var(--danger)" },
  { key: "single", label: "One reading only", color: "#a16207" },
  { key: "single_pass", label: "Read before double-checking", color: "#c4c9d4" },
];
const REASON: Record<string, string> = {
  total_mismatch: "Total doesn't add up", line_items_mismatch: "Line items don't add up", missing_field: "Required detail missing",
  low_confidence: "Hard to read", unverified: "The two readings disagree", duplicate_invoice: "Possible duplicate",
  invalid_date: "Date isn't valid", line_item_math: "Line maths is off",
};
const SOURCE: Record<string, string> = { synthetic: "Digital PDFs", "synthetic-scan": "Scans and photos (synthetic)", "sroie-receipt": "Real shop receipts" };
const pct = (v: number | null | undefined, d = 1) => (v == null ? "–" : `${(v * 100).toFixed(d)}%`);

export default function QualityPage() {
  const [q, setQ] = useState<Quality | null>(null);
  const [error, setError] = useState(false);
  useEffect(() => { api<Quality>("/api/quality").then(setQ).catch(() => setError(true)); }, []);
  const ev = q?.evaluation;

  return (
    <>
      <PageHeader title="AI quality"
        info="Accuracy is measured on labelled test documents (last evaluation run). Everything else is live data." />
      {error && <Notice tone="danger">Couldn&apos;t load quality figures. Check that the backend is running.</Notice>}
      {!q && !error && <section className="panel"><Skeletons rows={4} /></section>}
      {q && (
        <>
          <section className="panel quality-hero">
            <div className="qh-main">
              <span className="qh-label"><ShieldCheck size={16} aria-hidden /> Accuracy on invoices approved automatically</span>
              <div className="qh-value">{ev ? pct(ev.auto_approved_field_accuracy) : "Not measured yet"}</div>
              {ev && <p className="muted">At least <b>{pct(ev.auto_approved_accuracy_95pct_lower_bound)}</b> with 95% confidence</p>}
              <Bar value={ev?.auto_approved_accuracy_95pct_lower_bound ?? 0} mark={0.99} />
            </div>
            <div className="qh-side">
              <Metric icon={<Gauge size={16} />} label="Approved automatically" value={pct(q.straight_through_rate, 0)} note={`${q.auto_approved} of ${q.invoices}`} />
              <Metric icon={<BadgeCheck size={16} />} label="Fields double-checked" value={pct(q.verified_field_share, 0)} />
              <Metric icon={<UserCheck size={16} />} label="Verified fields people fixed" value={String(q.corrections.to_verified_fields)} tone={q.corrections.to_verified_fields ? "bad" : "good"} />
            </div>
          </section>

          <div className="quality-grid">
            <Section id="q-verify" title="How fields were verified">
              <div className="panel-body">
                <div className="legend">{VERIFY.filter((v) => Object.values(q.field_verification).some((c) => c[v.key])).map((v) => (
                  <span key={v.key}><i style={{ background: v.color }} />{v.label}</span>))}</div>
                {Object.entries(q.field_verification).map(([f, counts]) => {
                  const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
                  return (
                    <div key={f} className="vrow">
                      <span className="vrow-label">{FIELD_LABEL[f] ?? f}</span>
                      <span className="stack-bar" role="img" aria-label={VERIFY.filter((v) => counts[v.key]).map((v) => `${v.label}: ${counts[v.key]}`).join(", ")}>
                        {VERIFY.filter((v) => counts[v.key]).map((v) => <span key={v.key} title={`${v.label}: ${counts[v.key]}`} style={{ width: `${(counts[v.key] / total) * 100}%`, background: v.color }} />)}
                      </span>
                      <span className="vrow-pct num">{pct(((counts.agreed ?? 0) + (counts.referee ?? 0)) / total, 0)}</span>
                    </div>
                  );
                })}
              </div>
            </Section>

            <Section id="q-reasons" title="Why invoices go to review" count={q.invoices - q.auto_approved}>
              <div className="panel-body">
                {Object.keys(q.review_reasons).length === 0 ? <p className="muted">Nothing is waiting for review.</p> : (() => {
                  const max = Math.max(...Object.values(q.review_reasons));
                  return Object.entries(q.review_reasons).map(([r, n]) => (
                    <div key={r} className="hbar">
                      <span className="hbar-label">{REASON[r] ?? r}</span>
                      <span className="hbar-track"><span style={{ width: `${(n / max) * 100}%` }} /></span>
                      <span className="num hbar-n">{n}</span>
                    </div>
                  ));
                })()}
                <div style={{ marginTop: 10 }}><Link className="panel-link" href="/review">Open the review list</Link></div>
              </div>
            </Section>

            <Section id="q-eval" title="Last evaluation">
              {!ev ? <div className="panel-body muted">Run <code>python -m eval.run_api_eval</code> to measure accuracy on labelled documents.</div> : (
                <div className="panel-body">
                  <p className="cell-sub" style={{ marginBottom: 12 }}>{ev.documents} documents, {ev.labelled_fields.toLocaleString()} fields, {date(ev.rescored_at ?? ev.run_at)}</p>
                  <div className="eval-grid">
                    <div>
                      <h3 style={{ marginBottom: 8 }}>By field</h3>
                      {Object.entries(ev.per_field_accuracy).filter(([, v]) => v != null).map(([f, v]) => (
                        <div key={f} className="hbar">
                          <span className="hbar-label">{FIELD_LABEL[f] ?? f}</span>
                          <span className="hbar-track good"><span style={{ width: `${(v ?? 0) * 100}%` }} /></span>
                          <span className="num hbar-n">{pct(v)}</span>
                        </div>
                      ))}
                    </div>
                    <div>
                      <h3 style={{ marginBottom: 8 }}>By document type</h3>
                      {Object.entries(ev.per_source_accuracy).map(([k, v]) => (
                        <div key={k} className="hbar">
                          <span className="hbar-label">{SOURCE[k] ?? k}</span>
                          <span className="hbar-track good"><span style={{ width: `${v * 100}%` }} /></span>
                          <span className="num hbar-n">{pct(v)}</span>
                        </div>
                      ))}
                      <dl className="kv" style={{ marginTop: 14 }}>
                        <div><dt>Before review</dt><dd>{pct(ev.overall_field_accuracy)}</dd></div>
                        <div><dt>Invented values</dt><dd>{ev.invented_values_on_absent_fields}</dd></div>
                        <div><dt>Processed</dt><dd>{pct(ev.document_success_rate, 0)}</dd></div>
                        <div><dt>Throughput</dt><dd>{ev.throughput_docs_per_minute} docs/min</dd></div>
                      </dl>
                    </div>
                  </div>
                </div>
              )}
            </Section>

            <Section id="q-referee" title="AI referee" info="When the two readings disagree, the referee looks at the original page, zooms in and decides. If it can't read the value clearly, the invoice goes to a person.">
              <div className="panel-body">
                <dl className="kv">
                  <div><dt>Disagreements</dt><dd>{q.referee.decisions}</dd></div>
                  <div><dt>Settled</dt><dd>{q.referee.decisions ? pct(q.referee.sure / q.referee.decisions, 0) : "–"}</dd></div>
                  <div><dt>Average time</dt><dd>{q.referee.avg_seconds != null ? `${q.referee.avg_seconds} s` : "–"}</dd></div>
                  <div><dt>Cost</dt><dd>${q.referee.cost_usd.toFixed(2)}</dd></div>
                </dl>
                <Link className="panel-link" href="/activity"><Sparkles size={14} aria-hidden /> Every decision</Link>
                {q.daily.length > 1 && (
                  <>
                    <h3 style={{ margin: "18px 0 8px" }}>Auto-approved by day</h3>
                    <div className="spark">
                      {q.daily.map((d) => (
                        <span key={d.day} title={`${date(d.day)}: ${d.auto} of ${d.total}`}>
                          <i style={{ height: `${Math.max(4, (d.auto / Math.max(1, d.total)) * 100)}%` }} />
                        </span>
                      ))}
                    </div>
                  </>
                )}
              </div>
            </Section>
          </div>
        </>
      )}
    </>
  );
}

function Bar({ value, mark }: { value: number; mark: number }) {
  // Scale 95-100% so the difference between 98% and 99.9% is visible.
  const pos = (v: number) => `${Math.min(100, Math.max(0, ((v - 0.95) / 0.05) * 100))}%`;
  return (
    <div className="acc-bar" aria-hidden>
      <span className="acc-fill" style={{ width: pos(value) }} />
      <span className="acc-mark" style={{ left: pos(mark) }} />
      <span className="acc-scale"><span>95%</span><span>100%</span></span>
    </div>
  );
}

function Metric({ icon, label, value, note, tone }: { icon: React.ReactNode; label: string; value: string; note?: string; tone?: "good" | "bad" }) {
  return (
    <div className="qmetric">
      <span className="metric-label">{icon} {label}</span>
      <div className={`qmetric-value ${tone ?? ""}`}>{value}</div>
      {note && <span className="metric-note">{note}</span>}
    </div>
  );
}
