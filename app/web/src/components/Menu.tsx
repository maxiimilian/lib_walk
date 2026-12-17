// A button of the top bar that opens a small panel below it: the collections, the item types. The panel ends where the
// button does, or further right where it would leave the screen. A press elsewhere or Esc closes it.
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";

/** Whether a press on the map only closes what is open above it: a menu, or an explanation (Help.tsx). */
export const popupOpen = () => document.querySelector(".menu-pop, .help-pop") !== null;

const MARGIN = 8;  // between the panel and the screen's edge

export function Menu({ button, title, label, className = "", on, children }: {
  button: ReactNode; title: string;
  label?: string;        // the button's name for screen readers, where it shows no text
  className?: string; on?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [right, setRight] = useState(0);
  const box = useRef<HTMLDivElement>(null), pop = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!open) return;
    const place = () => setRight(Math.min(0, box.current!.getBoundingClientRect().right - pop.current!.offsetWidth - MARGIN));
    place();
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const press = (e: PointerEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); setOpen(false); } };  // and nothing behind it
    document.addEventListener("pointerdown", press);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", press); document.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div className={`menu ${className}`} ref={box}>
      <button className={on || open ? "on" : ""} aria-expanded={open} aria-haspopup="true" aria-label={label} title={title} onClick={() => setOpen(!open)}>{button}</button>
      {open && <div className="menu-pop" ref={pop} style={{ right }} role="group" aria-label={label ?? title}>{children(() => setOpen(false))}</div>}
    </div>
  );
}
