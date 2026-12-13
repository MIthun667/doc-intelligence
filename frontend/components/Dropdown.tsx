"use client";
import { Check, ChevronDown, ListFilter, MoreHorizontal } from "lucide-react";
import { ReactNode, useEffect, useId, useLayoutEffect, useRef, useState } from "react";

/** Popover shell shared by the filter menu and the row action menu. Closes on Escape, outside click or selection. */
function usePopover(focusSelector: string) {
  const [open, setOpen] = useState(false);
  const [up, setUp] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  // Open upward when the menu would run past the bottom of the window and there is more room above.
  useLayoutEffect(() => {
    if (!open) { setUp(false); return; }
    const trigger = root.current?.getBoundingClientRect();
    const menu = root.current?.querySelector<HTMLElement>(".dd-menu");
    if (!trigger || !menu) return;
    const needed = menu.offsetHeight + 12;
    const below = window.innerHeight - trigger.bottom;
    setUp(below < needed && trigger.top > below);
  }, [open]);
  // Focus the first (or checked) item once when the menu opens - not on every re-render.
  useEffect(() => {
    // preventScroll: focusing must never move the page (the menu may still be flipping into place)
    if (open) root.current?.querySelector<HTMLButtonElement>(`.dd-menu ${focusSelector}`)?.focus({ preventScroll: true });
  }, [open, focusSelector]);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("mousedown", onDown); document.removeEventListener("keydown", onKey); };
  }, [open]);
  return { open, setOpen, root, up };
}

/** Arrow keys move between items, like a native menu. */
function onMenuKey(e: React.KeyboardEvent<HTMLDivElement>) {
  const items = [...e.currentTarget.querySelectorAll<HTMLButtonElement>("[role=menuitem],[role=menuitemradio]")];
  const i = items.indexOf(document.activeElement as HTMLButtonElement);
  if (e.key === "ArrowDown") { e.preventDefault(); items[(i + 1) % items.length]?.focus({ preventScroll: true }); }
  if (e.key === "ArrowUp") { e.preventDefault(); items[(i - 1 + items.length) % items.length]?.focus({ preventScroll: true }); }
}

export function FilterMenu<T extends string>({ label, value, options, onChange }:
  { label: string; value: T; options: { value: T; label: string; count?: number }[]; onChange: (v: T) => void }) {
  const { open, setOpen, root, up } = usePopover("[aria-checked=true]");
  const id = useId();
  const current = options.find((o) => o.value === value);
  return (
    <div className="dd" ref={root} onClick={(e) => e.stopPropagation()}>
      <button className={`dd-trigger ${open ? "open" : ""}`} aria-haspopup="menu" aria-expanded={open} aria-controls={id}
        aria-label={`${label}: ${current?.label}`} onClick={() => setOpen(!open)}>
        <ListFilter size={14} className="dd-icon" aria-hidden />
        <span className="dd-prefix">{label}:</span> {current?.label} <ChevronDown size={14} className="dd-caret" aria-hidden />
      </button>
      {open && (
        <div className={`dd-menu ${up ? "up" : ""}`} role="menu" id={id} onKeyDown={onMenuKey}>
          <div className="dd-heading">{label}</div>
          {options.map((o) => (
            <button key={o.value} role="menuitemradio" aria-checked={o.value === value} className="dd-item"
              onClick={() => { onChange(o.value); setOpen(false); }}>
              <span className="dd-check">{o.value === value && <Check size={14} aria-hidden />}</span>
              <span style={{ flex: 1 }}>{o.label}</span>
              {o.count !== undefined && <span className="dd-count">{o.count}</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export type Action = { label: string; icon?: ReactNode; onSelect: () => void; tone?: "danger"; disabled?: boolean };

export function ActionMenu({ actions, label = "More actions" }: { actions: Action[]; label?: string }) {
  const { open, setOpen, root, up } = usePopover("button");
  return (
    <div className="dd" ref={root} onClick={(e) => { e.stopPropagation(); e.preventDefault(); }}>
      <button className={`dd-dots ${open ? "open" : ""}`} aria-haspopup="menu" aria-expanded={open} aria-label={label}
        onClick={() => setOpen(!open)}>
        <MoreHorizontal size={18} aria-hidden />
      </button>
      {open && (
        <div className={`dd-menu dd-right ${up ? "up" : ""}`} role="menu" onKeyDown={onMenuKey}>
          {actions.map((a) => (
            <button key={a.label} role="menuitem" disabled={a.disabled} className={`dd-item ${a.tone === "danger" ? "danger" : ""}`}
              onClick={() => { setOpen(false); a.onSelect(); }}>
              <span className="dd-check">{a.icon}</span>{a.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
