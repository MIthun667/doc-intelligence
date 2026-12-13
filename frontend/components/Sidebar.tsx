"use client";
import {
  Bot, FileText, GitCompareArrows, Inbox, LayoutDashboard, Loader2, PanelLeftClose, PanelLeftOpen, Search, ShieldCheck,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { DOCS_CHANGED, Doc, api } from "@/lib/api";

type Counts = { review: number; diffs: number; reading: Doc[] };

const GROUPS = [
  { title: "Workspace", items: [
    { href: "/", label: "Overview", icon: LayoutDashboard },
    { href: "/documents", label: "Documents", icon: FileText },
  ] },
  { title: "Checks", items: [
    { href: "/review", label: "Needs review", icon: Inbox, count: "review" as const },
    { href: "/matching", label: "Ledger matching", icon: GitCompareArrows, count: "diffs" as const },
    { href: "/activity", label: "AI activity", icon: Bot },
    { href: "/quality", label: "AI quality", icon: ShieldCheck },
  ] },
  { title: "Find", items: [{ href: "/search", label: "Search", icon: Search }] },
];

export function Sidebar() {
  const path = usePathname();
  const [counts, setCounts] = useState<Counts>({ review: 0, diffs: 0, reading: [] });
  const [rail, setRail] = useState(false);

  useEffect(() => {
    const saved = localStorage.getItem("sidebar:rail") === "1";
    setRail(saved);
    document.documentElement.classList.toggle("rail", saved);
  }, []);
  const toggleRail = () => {
    const next = !rail;
    setRail(next);
    localStorage.setItem("sidebar:rail", next ? "1" : "0");
    document.documentElement.classList.toggle("rail", next);
  };

  useEffect(() => {
    const load = () => {
      Promise.all([
        api<unknown[]>("/api/invoices?needs_review=true&limit=500"),
        api<{ status: string }[]>("/api/cross-checks"),
        api<Doc[]>("/api/documents?limit=200"),
      ]).then(([r, m, d]) => setCounts({
        review: r.length,
        diffs: m.filter((x) => x.status !== "match").length,
        reading: d.filter((x) => x.status === "queued" || x.status === "processing"),
      })).catch(() => {});
    };
    load();
    const t = setInterval(load, counts.reading.length ? 2500 : 10000);
    window.addEventListener(DOCS_CHANGED, load);
    return () => { clearInterval(t); window.removeEventListener(DOCS_CHANGED, load); };
  }, [path, counts.reading.length]);

  const active = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  const reading = counts.reading;

  return (
    <aside className={`sidebar ${rail ? "is-rail" : ""}`} aria-label="Sidebar">
      <div className="sidebar-top">
        <Link href="/" className="brand" title="Invoice Intelligence">
          <span className="brand-mark" aria-hidden>
            <svg viewBox="0 0 24 24" width="17" height="17"><path d="M6 3h9l4 4v14H6z" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round"/><path d="M9 12h7M9 16h5" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg>
          </span>
          <span className="brand-name">Invoice Intelligence</span>
        </Link>
        {/* Appears when the pointer is over the header (or it has keyboard focus). In the rail it covers the logo. */}
        <button className="rail-toggle" onClick={toggleRail} aria-label={rail ? "Expand sidebar" : "Collapse sidebar"} title={rail ? "Expand sidebar" : "Collapse sidebar"}>
          {rail ? <PanelLeftOpen size={18} aria-hidden /> : <PanelLeftClose size={18} aria-hidden />}
        </button>
      </div>

      <nav className="side-nav" aria-label="Main">
        {GROUPS.map((g) => (
          <div key={g.title} className="nav-group">
            <div className="nav-group-title">{g.title}</div>
            {g.items.map(({ href, label, icon: Icon, ...rest }) => {
              const n = "count" in rest && rest.count ? counts[rest.count] : 0;
              return (
                <Link key={href} href={href} className={`nav-item ${active(href) ? "active" : ""}`}
                  aria-current={active(href) ? "page" : undefined} title={rail ? label : undefined}>
                  <Icon size={19} strokeWidth={2} aria-hidden />
                  <span className="nav-label">{label}</span>
                  {n > 0 && <span className={`nav-count ${"count" in rest && rest.count === "diffs" ? "bad" : ""}`} aria-label={`${n} waiting`}>{n}</span>}
                </Link>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Only while files are being read; nothing to show otherwise. */}
      <div className="side-status-slot" aria-live="polite">
        {reading.length > 0 && (
          <div className="side-status">
            <div className="side-status-head"><Loader2 size={15} className="spin" aria-hidden /> <span>Reading {reading.length} {reading.length === 1 ? "file" : "files"}</span></div>
            {reading.slice(0, 3).map((d) => (
              <div key={d.id} className="side-file">
                <span className="side-file-name">{d.filename}</span>
                <span className="side-bar"><span style={{ width: `${Math.max(6, d.progress * 100)}%` }} /></span>
              </div>
            ))}
          </div>
        )}
      </div>
    </aside>
  );
}
