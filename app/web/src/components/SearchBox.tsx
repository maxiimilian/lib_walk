// The search box of the top bar, on the map and on the Topics page: Semantic or Keyword, typing searches as you go
// (Semantic after a pause), / focuses it from anywhere. Each page keeps its own query; `children` adds controls next to
// the box (the Topics page's choice of what semantic search ranks by).
import { useEffect, useRef, useState, type ReactNode } from "react";
import { inField } from "../lib/ui";
import { T } from "../text";
import { Help } from "./Help";
import { Seg } from "./Seg";

type SearchKind = "words" | "meaning";
const KINDS: [SearchKind, string][] = [["meaning", T.searchbox.kinds.meaning], ["words", T.searchbox.kinds.words]];

type Props = {
  kind: SearchKind; q: string;
  onSearch: (kind: SearchKind, q: string) => void;
  placeholder: Record<SearchKind, string>;
  help: ReactNode;
  children?: ReactNode;
};

export function SearchBox({ kind, q, onSearch, placeholder, help, children }: Props) {
  const [text, setText] = useState(q);
  const input = useRef<HTMLInputElement>(null), timer = useRef(0);

  // The query can change elsewhere (cleared, a link, back and forward): follow it unless you are typing.
  useEffect(() => { if (document.activeElement !== input.current || !q) setText(q); }, [q]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.key === "/" && !inField(e)) { e.preventDefault(); input.current?.focus(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => () => clearTimeout(timer.current), []);

  const submit = (value: string, k: SearchKind, delay: number) => {
    clearTimeout(timer.current);
    if (delay) timer.current = window.setTimeout(() => onSearch(k, value), delay);
    else onSearch(k, value);  // at once, so that typing on does not cancel a switch to the other kind
  };
  return (
    <div className="search">
      <Seg small label={T.searchbox.by} options={KINDS} value={kind} onChange={k => submit(text, k, 0)} />
      <input ref={input} type="search" value={text} placeholder={placeholder[kind]} aria-label={T.searchbox.search}
        onChange={e => { setText(e.target.value); submit(e.target.value, kind, kind === "meaning" ? 450 : 120); }}
        onKeyDown={e => { if (e.key === "Enter") submit(text, kind, 0); if (e.key === "Escape") { e.stopPropagation(); input.current?.blur(); } }} />
      {children}
      <Help>{help}</Help>
    </div>
  );
}
