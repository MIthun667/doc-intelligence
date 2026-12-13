"use client";
import { ExternalLink, FileText, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ActionMenu, FilterMenu } from "@/components/Dropdown";
import { FileThumb } from "@/components/FileThumb";
import { ExpandRow, Section } from "@/components/Section";
import { Empty, Pill, Progress, Skeletons } from "@/components/ui";
import { Invoice, api } from "@/lib/api";
import { FILE_TYPE, STATUS, friendlyError, location, money, timeAgo } from "@/lib/format";
import type { Doc, Notify } from "./types";

type F = "all" | "pdf" | "image" | "sheet";
const KIND: Record<F, (d: Doc) => boolean> = {
  all: () => true, pdf: (d) => d.file_type === "pdf", image: (d) => d.file_type === "image",
  sheet: (d) => ["xlsx", "xls", "csv"].includes(d.file_type),
};

export function Recent({ docs, loading, reload, notify }: { docs: Doc[]; loading: boolean; reload: () => void; notify: Notify }) {
  const router = useRouter();
  const [filter, setFilter] = useState<F>("all");
  const [open, setOpen] = useState<string | null>(null);
  const [found, setFound] = useState<Record<string, Invoice[]>>({});
  const shown = docs.filter(KIND[filter]);

  const toggle = async (d: Doc) => {
    const next = open === d.id ? null : d.id;
    setOpen(next);
    if (next && !found[d.id]) {
      const r = await api<{ invoices: Invoice[] }>(`/api/documents/${d.id}/results`).catch(() => ({ invoices: [] }));
      setFound((f) => ({ ...f, [d.id]: r.invoices }));
    }
  };
  const readAgain = async (d: Doc) => { await api(`/api/documents/${d.id}/reprocess`, { method: "POST" }); notify(`Reading ${d.filename} again`); reload(); };

  return (
    <Section id="recent" title="Recent documents" count={docs.length}
      tools={<FilterMenu label="File type" value={filter} onChange={setFilter} options={[
        { value: "all", label: "All files", count: docs.length },
        { value: "pdf", label: "PDFs", count: docs.filter(KIND.pdf).length },
        { value: "image", label: "Photos and scans", count: docs.filter(KIND.image).length },
        { value: "sheet", label: "Spreadsheets", count: docs.filter(KIND.sheet).length },
      ]} />}>
      {loading ? <Skeletons /> : shown.length === 0 ? (
        <Empty icon={<FileText size={22} />} title={docs.length ? "No files of this type" : "No documents yet"}>
          {docs.length ? "Pick another file type." : "Use Upload at the top right to add invoices, receipts or a ledger."}
        </Empty>
      ) : (
        <>
          {shown.slice(0, 6).map((d) => {
            const busy = d.status === "queued" || d.status === "processing";
            const invs = found[d.id];
            return (
              <ExpandRow key={d.id} open={open === d.id} onToggle={() => toggle(d)}
                summary={<>
                  <FileThumb id={d.id} type={d.file_type} name={d.filename} size="sm" />
                  <span className="list-main">
                    <span className="list-title" style={{ display: "block" }}>{d.filename}</span>
                    <span className="list-sub" style={{ display: "block" }}>{FILE_TYPE[d.file_type]}{d.page_count ? `, ${d.page_count} ${d.file_type === "pdf" || d.file_type === "image" ? "page" : "sheet"}${d.page_count === 1 ? "" : "s"}` : ""}, {timeAgo(d.created_at)}</span>
                  </span>
                  {busy ? <Progress value={d.progress} /> : <Pill tone={STATUS[d.status].tone}>{STATUS[d.status].label}</Pill>}
                </>}
                actions={<ActionMenu label={`Actions for ${d.filename}`} actions={[
                  { label: "Open", icon: <ExternalLink size={14} />, onSelect: () => router.push(`/documents/${d.id}`) },
                  { label: "Read again", icon: <RotateCcw size={14} />, disabled: busy, onSelect: () => readAgain(d) },
                ]} />}>
                {d.status === "failed" && d.error ? <p className="muted" style={{ marginBottom: 10 }}>{friendlyError(d.error)}</p>
                  : !invs ? <div className="skeleton" style={{ width: "60%", marginBottom: 10 }} />
                  : invs.length === 0 ? <p className="muted" style={{ marginBottom: 10 }}>No invoices found in this file.</p>
                  : (
                    <table className="mini-table" style={{ marginBottom: 10 }}>
                      <tbody>
                        {invs.slice(0, 6).map((i) => (
                          <tr key={i.id}>
                            <td><Link className="link" href={`/documents/${d.id}?invoice=${i.id}`}>{i.invoice_number ?? "No number"}</Link></td>
                            <td className="muted">{i.supplier_name ?? location(i)}</td>
                            <td className="num">{money(i.total, i.currency)}</td>
                            <td style={{ width: 1 }}>{i.needs_review ? <Pill tone="warning">Review</Pill> : <Pill tone="success">Checked</Pill>}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  )}
                <Link href={`/documents/${d.id}`} className="btn btn-sm">Open document</Link>
              </ExpandRow>
            );
          })}
          <div className="section-foot"><Link href="/documents" className="panel-link">All documents</Link></div>
        </>
      )}
    </Section>
  );
}
