"use client";
import { FileText, GitCompareArrows, Inbox, Search } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const NAV = [
  { href: "/", label: "Documents", icon: FileText },
  { href: "/review", label: "Needs review", icon: Inbox, count: true },
  { href: "/matching", label: "Ledger matching", icon: GitCompareArrows },
  { href: "/search", label: "Search", icon: Search },
];

export function Sidebar() {
  const path = usePathname();
  const [reviewCount, setReviewCount] = useState<number | null>(null);

  useEffect(() => {
    const load = () => api<unknown[]>("/api/invoices?needs_review=true&limit=500")
      .then((r) => setReviewCount(r.length)).catch(() => {});
    load();
    const t = setInterval(load, 10000);
    return () => clearInterval(t);
  }, [path]);

  const active = (href: string) => (href === "/" ? path === "/" || path.startsWith("/documents") : path.startsWith(href));

  return (
    <aside className="sidebar">
      <Link href="/" className="brand">
        <span className="brand-mark" aria-hidden>
          <svg viewBox="0 0 24 24" width="18" height="18"><path d="M6 3h9l4 4v14H6z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round"/><path d="M9 12h7M9 16h5" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
        </span>
        <span>Invoice Intelligence</span>
      </Link>
      <nav aria-label="Main">
        {NAV.map(({ href, label, icon: Icon, count }) => (
          <Link key={href} href={href} className={`nav-item ${active(href) ? "active" : ""}`}
            aria-current={active(href) ? "page" : undefined}>
            <Icon size={18} aria-hidden />
            <span>{label}</span>
            {count && reviewCount ? <span className="nav-count">{reviewCount}</span> : null}
          </Link>
        ))}
      </nav>
    </aside>
  );
}
