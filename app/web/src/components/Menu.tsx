// A button of the top bar that opens a small panel below it: the collections, the item types. A press elsewhere or Esc
// closes it.
import { useEffect, useRef, useState, type ReactNode } from "react";

/** Whether a press on the map only closes what is open above it: a menu, or an explanation (Help.tsx). */
export const popupOpen = () => document.querySelector(".menu-pop, .help-pop") !== null;

export function Menu({ button, title, label, className = "", on, children }: {
  button: ReactNode; title: string;
  label?: string;        // the button's name for screen readers, where it shows no text
  className?: string; on?: boolean;
  children: (close: () => void) => ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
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
      {open && <div className="menu-pop" role="group" aria-label={label ?? title}>{children(() => setOpen(false))}</div>}
    </div>
  );
}
