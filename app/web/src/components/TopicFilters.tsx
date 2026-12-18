// What narrows the Topics page's list: the filter chips, and the table of model components by intent.
import { useMemo, useState, type ReactNode } from "react";
import { useShallow } from "zustand/react/shallow";
import { loadText, saveText } from "../lib/storage";
import { FILTER_KEYS, hasFilters, methodsOf, NO_COMPONENT, passes, valuesOf, type Entry, type FilterKey } from "../lib/topics";
import { narrow } from "../lib/ui";
import { setTopicFilters, toggleTopicFilter, useStore } from "../store";
import { T, fmt, rich } from "../text";
import { Help } from "./Help";
import { Label, type LabelKind } from "./Label";

const TOP_TERMS = 14, TOP_DATASETS = 10, TOP_METHODS = 14;  // chips offered, besides the picked ones
const OVERVIEW_KEY = "topics-overview-open";  // whether the components × intent table is unfolded, per browser

function FilterRow({ name, help, children }: { name: string; help: ReactNode; children: ReactNode }) {
  return (
    <div className="frow">
      <span className="frow-name">{name}<Help>{help}</Help></span>
      <div className="fchips">{children}</div>
    </div>
  );
}

/** The filter chips, each with how many papers it would leave given the other kinds' filters. */
export function FilterBar({ base }: { base: Entry[] }) {
  const s = useStore(useShallow(s => ({ D: s.D!, L: s.L, f: s.topicFilters })));
  const df = useMemo(() => {  // papers per term and dataset in the whole library, to rank the distinctive ones
    const n = new Map<string, number>();
    for (const p of Object.values(s.D.papers)) {
      for (const t of new Set([...p.terms, ...p.datasets])) n.set(t, (n.get(t) ?? 0) + 1);
      for (const m of new Set(methodsOf(p))) n.set(`m:${m}`, (n.get(`m:${m}`) ?? 0) + 1);
    }
    return n;
  }, [s.D]);
  const counts = useMemo(() => Object.fromEntries(FILTER_KEYS.map(k => {
    const c = new Map<string, number>();
    for (const [, p] of base) if (passes(s.L, p, s.f, [k])) for (const v of new Set(valuesOf(s.L, p, k))) c.set(v, (c.get(v) ?? 0) + 1);
    return [k, c];
  })) as Record<FilterKey, Map<string, number>>, [base, s.L, s.f]);

  const picked = (k: FilterKey, v: string) => !!s.f[k]?.includes(v);
  const top = (k: FilterKey, limit: number, score: (v: string, n: number) => number) => {
    const ranked = [...counts[k]].filter(([, n]) => n >= 2).sort((a, b) => score(b[0], b[1]) - score(a[0], a[1])).slice(0, limit).map(([v]) => v);
    return [...(s.f[k] ?? []).filter(v => !ranked.includes(v)), ...ranked];
  };
  const total = Object.keys(s.D.papers).length;
  const terms = top("term", TOP_TERMS, (v, n) => n * Math.log(total / (df.get(v) ?? 1)));
  const datasets = top("dataset", TOP_DATASETS, (_, n) => n);
  // the methods by count, damped for those half the library has (ERA5, WRF): sqrt of the rarity
  const methods = top("method", TOP_METHODS, (v, n) => n * Math.sqrt(Math.log(1 + total / (df.get(`m:${v}`) ?? 1))));
  const kinds: Record<FilterKey, LabelKind> = { intent: "intent", component: "comp", method: "method", term: "term", dataset: "dataset" };
  const chips = (k: FilterKey, values: string[], title?: (v: string) => string | undefined) =>
    values.filter(v => (counts[k].get(v) ?? 0) > 0 || picked(k, v)).map(v => (
      <Label key={v} kind={kinds[k]} count={counts[k].get(v) ?? 0} on={picked(k, v)} title={title?.(v) ?? v} onClick={() => toggleTopicFilter(k, v)}>{v}</Label>
    ));
  const intent = s.L["@intent"], comp = s.L["@component"];
  const [more, setMore] = useState(false);
  const [shown, setShown] = useState(() => !narrow());  // on a phone the chips would fill the screen
  const moreOpen = more || !!s.f.term?.length || !!s.f.dataset?.length;
  const active = FILTER_KEYS.reduce((n, k) => n + (s.f[k]?.length ?? 0), 0);

  if (!shown) return (
    <div className="filters-foot closed">
      <button onClick={() => setShown(true)}>{T.filters.show}{active ? fmt(T.filters.picked, { n: active }) : ""}</button>
      {active > 0 && <button className="link" onClick={() => setTopicFilters({})}>{T.filters.clear}</button>}
    </div>
  );
  return (
    <div className="filters">
      <FilterRow name={T.filters.intent} help={rich(T.filters.intent_help)}>
        {chips("intent", intent.cats.map(c => c.name), v => intent.cats.find(c => c.name === v)?.definition)}
      </FilterRow>
      {comp && (
        <FilterRow name={T.filters.component} help={rich(T.filters.component_help)}>
          {chips("component", [...comp.cats.map(c => c.name), NO_COMPONENT], v => comp.cats.find(c => c.name === v)?.definition)}
        </FilterRow>
      )}
      {methods.length > 0 && (
        <FilterRow name={T.filters.methods} help={rich(T.filters.methods_help)}>
          {chips("method", methods)}
        </FilterRow>
      )}
      {moreOpen ? <>
        <FilterRow name={T.filters.terms} help={rich(T.filters.terms_help)}>
          {chips("term", terms)}
        </FilterRow>
        <FilterRow name={T.filters.datasets} help={rich(T.filters.datasets_help)}>
          {chips("dataset", datasets)}
        </FilterRow>
      </> : null}
      <div className="filters-foot">
        {!moreOpen && <button className="link" onClick={() => setMore(true)}>{T.filters.more}</button>}
        {hasFilters(s.f) && <button className="link" onClick={() => setTopicFilters({})}>{T.filters.clear}</button>}
        {narrow() && <button className="link" onClick={() => setShown(false)}>{T.filters.hide}</button>}
        <span className="faint">{T.filters.rule}</span>
      </div>
    </div>
  );
}

/** Model components against intent among the listed papers: where the work is, and a click to filter to a cell. */
export function Overview({ base }: { base: Entry[] }) {
  const s = useStore(useShallow(s => ({ L: s.L, f: s.topicFilters })));
  const comp = s.L["@component"], intent = s.L["@intent"];
  const [open, setOpen] = useState(() => { const v = loadText(OVERVIEW_KEY); return v ? v === "1" : !narrow(); });
  const table = useMemo(() => {
    const n = new Map<string, number>(), rowN = new Map<string, number>(), colN = new Map<string, number>();
    for (const [, p] of base) {
      if (!passes(s.L, p, s.f, ["component", "intent"])) continue;
      const cols = valuesOf(s.L, p, "intent");
      for (const r of new Set(valuesOf(s.L, p, "component"))) {
        rowN.set(r, (rowN.get(r) ?? 0) + 1);
        for (const c of cols) n.set(`${r}\u0000${c}`, (n.get(`${r}\u0000${c}`) ?? 0) + 1);
      }
      for (const c of cols) colN.set(c, (colN.get(c) ?? 0) + 1);
    }
    return { n, rowN, colN };
  }, [base, s.L, s.f]);
  if (!comp) return null;
  const rows = [...comp.cats.map(c => c.name), NO_COMPONENT].filter(r => table.rowN.get(r));
  const cols = intent.cats.map(c => c.name).filter(c => table.colN.get(c));
  const max = Math.max(1, ...table.n.values());
  const pick = (patch: { component?: string; intent?: string }) => setTopicFilters({
    ...s.f, ...(patch.component ? { component: [patch.component] } : {}), ...(patch.intent ? { intent: [patch.intent] } : {}),
  });
  const isOn = (k: "component" | "intent", v: string) => !!s.f[k]?.includes(v);

  return (
    <details className="overview" open={open} onToggle={e => {
      const o = (e.target as HTMLDetailsElement).open;
      setOpen(o);
      saveText(OVERVIEW_KEY, o ? "1" : "0");
    }}>
      <summary>
        {T.overview.title}
        <Help>{rich(T.overview.help)}</Help>
      </summary>
      {!open ? null : rows.length ? (  // a folded table would still widen the page
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th />
                {cols.map(c => (
                  <th key={c} scope="col" className="k-intent"><button className={`link${isOn("intent", c) ? " on" : ""}`} onClick={() => pick({ intent: c })}>{c}</button></th>
                ))}
                <th scope="col" className="num">{T.overview.all}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(r => (
                <tr key={r}>
                  <th scope="row" className="k-comp">
                    <button className={`link${isOn("component", r) ? " on" : ""}`} onClick={() => pick({ component: r })}>{r}</button>
                  </th>
                  {cols.map(c => {
                    const v = table.n.get(`${r}\u0000${c}`) ?? 0;
                    return (
                      <td key={c} className={isOn("component", r) && isOn("intent", c) ? "on" : ""}
                        style={{ ["--a" as string]: `${Math.round(8 + 50 * v / max)}%` }}>
                        {v > 0 && <button onClick={() => pick({ component: r, intent: c })} aria-label={fmt(T.overview.cell, { row: r, col: c, n: v })}>{v}</button>}
                      </td>
                    );
                  })}
                  <td className="num">{table.rowN.get(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <p className="faint">{T.overview.empty}</p>}
    </details>
  );
}
