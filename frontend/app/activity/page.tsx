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
      <PageHeader title="AI activity" description="Every time the AI agent was asked to settle a disagreement, compare a ledger or check an invoice: what it looked at, what it decided and how long it took." />
      {error && <div style={{ marginBottom: 16 }}><Notice tone="danger">Couldn&apos;t load the activity log.</Notice></div>}
      <section className="panel metrics" aria-label="Agent summary" style={{ marginBottom: 16 }}>
        <div className="metric"><span className="metric-label">Agent runs</span><div className="metric-value">{stats?.runs ?? "–"}</div><div className="metric-note">{stats ? `${stats.tool_calls} tool calls in total` : ""}</div></div>
        <div className="metric"><span className="metric-label">Finished</span><div className="metric-value">{stats && stats.runs ? `${Math.round((stats.succeeded / stats.runs) * 100)}%` : "–"}</div><div className="metric-note">{stats?.failed ? `${stats.failed} stopped early` : "None stopped early"}</div></div>
        <div className="metric"><span className="metric-label">Average time</span><div className="metric-value">{stats?.avg_duration_ms ? `${(stats.avg_duration_ms / 1000).toFixed(1)} s` : "–"}</div><div className="metric-note">per run</div></div>
        <div className="metric"><span className="metric-label">Cost</span><div className="metric-value">{stats ? `$${stats.cost_usd.toFixed(2)}` : "–"}</div><div className="metric-note">as reported by the Agent SDK</div></div>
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
