// Which Zotero item types take part, for the whole app: the clusters, the map, search, the topic list. Books start
// hidden because they are long and span many topics; the choice is remembered in this browser. A funnel in the top bar,
// with a dot while a type is hidden.
import { useShallow } from "zustand/react/shallow";
import { hiddenTypeNames, isShown, toggleType, useStore } from "../store";
import { T, fmt } from "../text";
import { Menu } from "./Menu";

export function TypesMenu() {
  const s = useStore(useShallow(s => ({ D: s.D!, hidden: s.hiddenTypes })));
  const off = hiddenTypeNames();
  const summary = !off.length ? T.types.all : off.length === s.D.types.length ? T.types.none : fmt(T.types.without, { types: off.join(", ") });
  const title = `${T.types.title}: ${summary}`, ids = Object.keys(s.D.papers);
  return (
    <Menu className="types" title={title} label={title} button={<>
      <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.5 3.5h11L9.5 8.4v4.6l-3-1.6v-3z" /></svg>
      {off.length > 0 && <i aria-hidden="true" />}
    </>}>
      {() => <>
        <p>{fmt(T.types.help, { shown: ids.filter(id => isShown(id)).length, total: ids.length })}</p>
        <ul className="type-list">
          {s.D.types.map(t => (
            <li key={t.key}>
              <label>
                <input type="checkbox" checked={!s.hidden.includes(t.key)} onChange={() => toggleType(t.key)} />
                <span className="grow">{t.name}</span>
                <span className="n">{t.count}</span>
              </label>
            </li>
          ))}
        </ul>
      </>}
    </Menu>
  );
}
