import { AlertCircle, AlertTriangle, CheckCircle2, Info } from "lucide-react";
import { useId } from "react";
import type { ReactNode } from "react";

export function Pill({ tone, children }: { tone: string; children: ReactNode }) {
  return <span className={`pill pill-${tone}`}>{children}</span>;
}

export function PageHeader({ title, description, info, actions }:
  { title: ReactNode; description?: ReactNode; info?: string; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1 className="page-title">{title}{info && <InfoTip text={info} />}</h1>
        {description && <p className="page-description">{description}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </header>
  );
}

export function Empty({ icon, title, children, action }:
  { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      <div className="empty-icon">{icon}</div>
      <p className="empty-title">{title}</p>
      {children && <div className="empty-body">{children}</div>}
      {action}
    </div>
  );
}

const ICONS = { danger: AlertCircle, warning: AlertTriangle, success: CheckCircle2, info: Info };

export function Notice({ tone, children }: { tone: keyof typeof ICONS; children: ReactNode }) {
  const Icon = ICONS[tone];
  return (
    <div className={`notice notice-${tone}`} role={tone === "danger" ? "alert" : "status"}>
      <Icon size={16} aria-hidden /> <div>{children}</div>
    </div>
  );
}

export function Progress({ value }: { value: number }) {
  return (
    <div className="progress" role="progressbar" aria-valuenow={Math.round(value * 100)} aria-valuemin={0} aria-valuemax={100}>
      <div style={{ width: `${Math.max(4, Math.round(value * 100))}%` }} />
    </div>
  );
}

export function Skeletons({ rows = 3 }: { rows?: number }) {
  return <div className="panel-body stack">{Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" />)}</div>;
}

/** A small (i) button that reveals an explanation on hover or keyboard focus, instead of a paragraph on the page. */
export function InfoTip({ text }: { text: string }) {
  const id = useId();
  return (
    <span className="info-tip">
      <button type="button" className="info-btn" aria-label="What is this?" aria-describedby={id}><Info size={16} aria-hidden /></button>
      <span role="tooltip" id={id} className="tip">{text}</span>
    </span>
  );
}
