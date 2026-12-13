"use client";
import { Bot } from "lucide-react";
import { useEffect, useState } from "react";
import { AgentRun, KIND, RunList } from "@/components/AgentRuns";
import { FilterMenu } from "@/components/Dropdown";
import { Section } from "@/components/Section";
import { Empty, Notice, PageHeader, Skeletons } from "@/components/ui";
import { api } from "@/lib/api";

type Stats = { runs: number; succeeded: number; failed: number; cost_usd: number; avg_duration_ms: number | null; tool_calls: number; by_kind: Record<string, number> };
type K = "all" | "referee" | "cross_check" | "resolve" | "failed";

export default function ActivityPage() {
  const [runs, setRuns] = useState<AgentRun[] | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);
  const [kind, setKind] = useState<K>("all");
  const [error, setError] = useState(false);

  useEffect(() => {
    const load = () => Promise.all([api<AgentRun[]>("/api/agent-runs?limit=200"), api<Stats>("/api/agent-runs/stats")])
      .then(([r, s]) => { setRuns(r); setStats(s); setError(false); }).catch(() => setError(true));
    load();
    const t = setInterval(load, 8000);
    return () => clearInterval(t);
  }, []);

  const shown = (runs ?? []).filter((r) => kind === "all" ? true : kind === "failed" ? r.status === "failed" : r.kind === kind);

  return (
    <>
      <PageHeader title="AI activity" info="Every agent run: settling a disagreement between two readings, comparing a ledger, or checking a flagged invoice. Expand a run to see each step." />
      {error && <div style={{ marginBottom: 16 }}><Notice tone="danger">Couldn&apos;t load the activity log.</Notice></div>}
      <section className="panel metrics" aria-label="Agent summary" style={{ marginBottom: 16 }}>
        <div className="metric"><span className="metric-label">Runs</span><div className="metric-value">{stats?.runs ?? "–"}</div></div>
        <div className="metric"><span className="metric-label">Finished</span><div className="metric-value">{stats && stats.runs ? `${Math.round((stats.succeeded / stats.runs) * 100)}%` : "–"}</div>{stats?.failed ? <div className="metric-note">{stats.failed} stopped early</div> : null}</div>
        <div className="metric"><span className="metric-label">Avg. time</span><div className="metric-value">{stats?.avg_duration_ms ? `${(stats.avg_duration_ms / 1000).toFixed(1)} s` : "–"}</div></div>
        <div className="metric"><span className="metric-label">Cost</span><div className="metric-value">{stats ? `$${stats.cost_usd.toFixed(2)}` : "–"}</div></div>
      </section>
      <Section id="activity" title="Runs" count={shown.length}
        tools={<FilterMenu label="Show" value={kind} onChange={setKind} options={[
          { value: "all", label: "All runs", count: runs?.length ?? 0 },
          ...(["referee", "cross_check", "resolve"] as const).map((k) => ({ value: k, label: KIND[k].label, count: stats?.by_kind[k] ?? 0 })),
          { value: "failed" as const, label: "Stopped early", count: stats?.failed ?? 0 },
        ]} />}>
        {runs === null ? <Skeletons /> : shown.length === 0 ? (
          <Empty icon={<Bot size={22} />} title="No agent runs yet">The agent runs when two readings disagree, when an invoice appears in two files, or when you ask it to check an invoice.</Empty>
        ) : <RunList runs={shown} />}
      </Section>
    </>
  );
}
