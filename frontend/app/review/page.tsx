"use client";
import { CheckCircle2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Empty, PageHeader } from "@/components/ui";
import { Invoice, Issue, api } from "@/lib/api";
import { location, money } from "@/lib/format";

type Item = Invoice & { filename: string | null; issues: Issue[] };

export default function ReviewPage() {
  const router = useRouter();
  const [items, setItems] = useState<Item[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    api<Item[]>("/api/invoices?needs_review=true&limit=500").then(setItems).catch(() => setError(true));
  }, []);

  // Most serious first: invoices with errors, then those with only warnings.
  const sorted = [...(items ?? [])].sort((a, b) => score(b) - score(a));

  return (
    <>
      <PageHeader title="Needs review" description="Invoices where something looks wrong or was hard to read. Open one to check it against the original and fix it." />
      <section className="panel">
        {error ? (
          <Empty icon={<CheckCircle2 size={22} />} title="Couldn't load the review list">Check that the backend is running, then refresh.</Empty>
        ) : items === null ? (
          <div className="panel-body stack">{[0, 1, 2].map((i) => <div key={i} className="skeleton" />)}</div>
        ) : sorted.length === 0 ? (
          <Empty icon={<CheckCircle2 size={22} />} title="All caught up">No invoices need checking right now.</Empty>
        ) : (
          <table className="table">
            <thead><tr><th>Invoice</th><th className="hide-sm">From</th><th className="num">Total</th><th>What to check</th></tr></thead>
            <tbody>
              {sorted.map((inv) => {
                const issues = [...inv.issues].sort((a, b) => (a.severity === "error" ? -1 : 1) - (b.severity === "error" ? -1 : 1));
                const href = `/documents/${inv.document_id}?invoice=${inv.id}`;
                return (
                  <tr key={inv.id} className="clickable" onClick={() => router.push(href)}>
                    <td>
                      <Link href={href} className="cell-title" onClick={(e) => e.stopPropagation()}>
                        {inv.invoice_number ?? "No invoice number"}
                      </Link>
                      <div className="cell-sub">{inv.supplier_name ?? "Unknown supplier"}</div>
                    </td>
                    <td className="hide-sm">
                      <div>{inv.filename}</div>
                      <div className="cell-sub">{location(inv)}</div>
                    </td>
                    <td className="num">{money(inv.total, inv.currency)}</td>
                    <td>
                      <div>{issues[0]?.message ?? "Please check this invoice"}</div>
                      {issues.length > 1 && <div className="cell-sub">and {issues.length - 1} more</div>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </>
  );
}

function score(inv: Item) {
  return inv.issues.filter((i) => i.severity === "error").length * 10 + inv.issues.length;
}
