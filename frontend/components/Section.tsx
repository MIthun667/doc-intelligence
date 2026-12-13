"use client";
import { ChevronDown } from "lucide-react";
import { ReactNode, useEffect, useId, useState } from "react";
import { InfoTip } from "./ui";

/** A panel whose body can be collapsed. The choice is remembered per section in this browser. */
export function Section({ id, title, count, tools, info, children, className = "" }:
  { id: string; title: string; count?: number; tools?: ReactNode; info?: string; children: ReactNode; className?: string }) {
  const bodyId = useId();
  const key = `section:${id}:collapsed`;
  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => { setCollapsed(localStorage.getItem(key) === "1"); }, [key]);
  const toggle = () => setCollapsed((c) => { localStorage.setItem(key, c ? "0" : "1"); return !c; });
  return (
    <section className={`panel section ${collapsed ? "collapsed" : ""} ${className}`}>
      <div className="section-head">
        <button className="section-toggle" aria-expanded={!collapsed} aria-controls={bodyId} onClick={toggle}>
          <ChevronDown size={16} className="section-chevron" aria-hidden />
          <h2>{title}</h2>
          {count !== undefined && <span className="section-count">{count}</span>}
        </button>
        {info && <InfoTip text={info} />}
        {!collapsed && tools && <div className="section-tools">{tools}</div>}
      </div>
      <div id={bodyId} className="section-body" hidden={collapsed}>{children}</div>
    </section>
  );
}

/** A row that drops down its details when clicked. */
export function ExpandRow({ open, onToggle, summary, actions, children, dataId }:
  { open: boolean; onToggle: () => void; summary: ReactNode; actions?: ReactNode; children: ReactNode; dataId?: string }) {
  const detailsId = useId();
  return (
    <div className={`xrow ${open ? "open" : ""}`} data-id={dataId}>
      <div className="xrow-summary">
        <button className="xrow-toggle" aria-expanded={open} aria-controls={detailsId} onClick={onToggle}>
          {summary}
          <ChevronDown size={16} className="xrow-chevron" aria-label={open ? "Hide details" : "Show details"} />
        </button>
        {actions && <div className="xrow-actions">{actions}</div>}
      </div>
      {open && <div id={detailsId} className="xrow-details">{children}</div>}
    </div>
  );
}
