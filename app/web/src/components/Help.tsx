// A small (?) button that explains the control next to it.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { T } from "../text";

const WIDTH = 300;

export function Help({ children, label = T.app.help_label }: { children: ReactNode; label?: string }) {
  const [open, setOpen] = useState(false);
  const [at, setAt] = useState({ left: 0, top: 0, up: false });
  const btn = useRef<HTMLButtonElement>(null), pop = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    if (!open || !btn.current) return;
    const b = btn.current.getBoundingClientRect(), h = pop.current?.offsetHeight ?? 120;
    const left = Math.min(Math.max(8, b.left + b.width / 2 - WIDTH / 2), window.innerWidth - WIDTH - 8);
    const up = b.bottom + 8 + h > window.innerHeight && b.top - 8 - h > 0;
    setAt({ left, top: up ? b.top - 8 - h : b.bottom + 8, up });
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => {
      if (!btn.current?.contains(e.target as Node) && !pop.current?.contains(e.target as Node)) setOpen(false);
    };
    // Esc closes the explanation only, not the dialog or drill-down level behind it.
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopImmediatePropagation(); e.preventDefault(); setOpen(false); } };
    document.addEventListener("pointerdown", close);
    window.addEventListener("keydown", key, true);
    return () => { document.removeEventListener("pointerdown", close); window.removeEventListener("keydown", key, true); };
  }, [open]);

  return (
    <>
      <button ref={btn} type="button" className={`help-btn${open ? " on" : ""}`} aria-label={label} aria-expanded={open}
        onClick={e => { e.stopPropagation(); setOpen(!open); }}>?</button>
      {open && (
        <div ref={pop} className="help-pop" role="note" style={{ left: at.left, top: at.top, width: WIDTH }}>
          {children}
        </div>
      )}
    </>
  );
}
