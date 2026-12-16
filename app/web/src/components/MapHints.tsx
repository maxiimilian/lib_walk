// What the mouse and the keyboard do on the map, at its bottom left; folds to a "?", remembered in this browser.
import { toggleFold, useStore } from "../store";
import { T, fmt } from "../text";

const CMD = /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";

export function MapHints() {
  const folded = useStore(s => !!s.folded.hints);
  if (folded) return <div className="hints folded"><button className="help-btn" aria-label={T.hints.show} title={T.hints.show} onClick={() => toggleFold("hints", false)}>?</button></div>;
  return (
    <div className="hints" role="note" aria-label={T.hints.label}>
      <dl>{T.hints.keys.map(([key, what]) => <div key={key}><dt>{fmt(key, { cmd: CMD })}</dt><dd>{what}</dd></div>)}</dl>
      <button className="icon small" aria-label={T.hints.hide} title={T.hints.hide} onClick={() => toggleFold("hints", true)}>×</button>
    </div>
  );
}
