// Every user-facing text of the UI lives in text.yaml (typed through text.gen.ts). In the texts, {name} is a value
// filled in by fmt; rich shows `x` as code, **x** bold, and newlines as line breaks.
import { Fragment, type ReactNode } from "react";
export { T } from "./text.gen";

/** The text with each {name} replaced by its value. */
export function fmt(text: string, values: Record<string, string | number>): string {
  return text.replace(/\{(\w+)\}/g, (m, k: string) => (k in values ? String(values[k]) : m));
}

/** The text with `x` as code, **x** bold, and a line break for each newline, after filling in values as fmt does. */
export function rich(text: string, values: Record<string, string | number> = {}): ReactNode {
  return fmt(text, values).split("\n").map((line, l) => (
    <Fragment key={l}>
      {l > 0 && <br />}
      {line.split(/(`[^`]+`|\*\*[^*]+\*\*)/).map((part, i) =>
        part.startsWith("`") ? <code key={i}>{part.slice(1, -1)}</code>
          : part.startsWith("**") ? <b key={i}>{part.slice(2, -2)}</b> : <Fragment key={i}>{part}</Fragment>)}
    </Fragment>
  ));
}

/** 'one' or 'other' of a pair by count, e.g. plural(n, T.word.paper). */
export const plural = (n: number, forms: { one: string; other: string }) => (n === 1 ? forms.one : forms.other);
