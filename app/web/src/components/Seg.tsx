// A row of buttons of which one is on: the page, the facet, the kind of search, how the papers are clustered.
export function Seg<K extends string>({ label, options, value, onChange, small }: {
  label: string; options: readonly (readonly [K, string])[]; value: K; onChange: (k: K) => void; small?: boolean;
}) {
  return (
    <div className={`seg${small ? " small" : ""}`} role="radiogroup" aria-label={label}>
      {options.map(([k, name]) => (
        <button key={k} role="radio" aria-checked={value === k} className={value === k ? "on" : ""} onClick={() => onChange(k)}>{name}</button>
      ))}
    </div>
  );
}
