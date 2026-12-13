"use client";
import { ExternalLink, Search, Store } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ActionMenu, FilterMenu } from "@/components/Dropdown";
import { ExpandRow, Section } from "@/components/Section";
import { Empty, Pill, Skeletons } from "@/components/ui";
import { date, money } from "@/lib/format";
import type { Inv } from "./types";

type Sort = "total" | "count";
type Supplier = { name: string; invoices: Inv[]; total: number; currency: string | null };

export function Suppliers({ invoices, loading }: { invoices: Inv[]; loading: boolean }) {
  const router = useRouter();
  const [sort, setSort] = useState<Sort>("total");
  const [open, setOpen] = useState<string | null>(null);

  const map = new Map<string, Supplier>();
  invoices.forEach((i) => {
    if (!i.supplier_name) return;
    const s = map.get(i.supplier_name) ?? { name: i.supplier_name, invoices: [], total: 0, currency: i.currency };
    s.invoices.push(i); s.total += Number(i.total ?? 0);
    if (s.currency !== i.currency) s.currency = s.currency ?? i.currency;
    map.set(i.supplier_name, s);
  });
  const list = [...map.values()].sort((a, b) => sort === "total" ? b.total - a.total : b.invoices.length - a.invoices.length || b.total - a.total);
  const max = Math.max(1, ...list.map((s) => (sort === "total" ? s.total : s.invoices.length)));

  return (
    <Section id="suppliers" title="Top suppliers" count={list.length}
      tools={<FilterMenu label="Rank by" value={sort} onChange={setSort} options={[
        { value: "total", label: "Amount invoiced" }, { value: "count", label: "Number of invoices" },
      ]} />}>
      {loading ? <Skeletons /> : list.length === 0 ? (
        <Empty icon={<Store size={22} />} title="No suppliers yet">Suppliers appear once invoices are read.</Empty>
      ) : list.slice(0, 6).map((s, n) => (
        <ExpandRow key={s.name} open={open === s.name} onToggle={() => setOpen(open === s.name ? null : s.name)}
          summary={<>
            <span className="rank">{n + 1}</span>
            <span className="list-main">
              <span className="row" style={{ justifyContent: "space-between", flexWrap: "nowrap" }}>
                <span className="list-title">{s.name}</span>
                <span className="num" style={{ fontWeight: 600 }}>{sort === "total" ? money(s.total, s.currency) : `${s.invoices.length}`}</span>
              </span>
              <span className="list-sub" style={{ display: "block" }}>{s.invoices.length} {s.invoices.length === 1 ? "invoice" : "invoices"}{sort === "count" ? `, ${money(s.total, s.currency)}` : ""}</span>
              <span className="bar" style={{ display: "block" }}><span style={{ width: `${((sort === "total" ? s.total : s.invoices.length) / max) * 100}%` }} /></span>
            </span>
          </>}
          actions={<ActionMenu label={`Actions for ${s.name}`} actions={[
            { label: "View all their invoices", icon: <ExternalLink size={14} />, onSelect: () => router.push(`/search?supplier=${encodeURIComponent(s.name)}`) },
            { label: "Search their documents", icon: <Search size={14} />, onSelect: () => router.push(`/search?q=${encodeURIComponent(s.name)}`) },
          ]} />}>
          <table className="mini-table">
            <tbody>
              {s.invoices.slice(0, 6).map((i) => (
                <tr key={i.id}>
                  <td><Link className="link" href={`/documents/${i.document_id}?invoice=${i.id}`}>{i.invoice_number ?? "No number"}</Link></td>
                  <td className="muted">{date(i.invoice_date)}</td>
                  <td className="num">{money(i.total, i.currency)}</td>
                  <td style={{ width: 1 }}>{i.needs_review ? <Pill tone="warning">Review</Pill> : <Pill tone="success">Checked</Pill>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </ExpandRow>
      ))}
    </Section>
  );
}
