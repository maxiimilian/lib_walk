// Small things several components share: what an event means, the narrow layout, links out, and cut names.

/** A phone: panels become sheets (the same width as in styles.css). */
export const narrow = () => window.innerWidth <= 760;

/** Whether a key belongs to the field the cursor is in. */
export const inField = (e: KeyboardEvent) => ["INPUT", "TEXTAREA", "SELECT"].includes((e.target as HTMLElement).tagName);

type Click = { button: number; metaKey: boolean; ctrlKey: boolean; shiftKey: boolean };
/** A click that follows a link here; with a key or another button the browser opens the link in a new tab or window. */
export const plainClick = (e: Click) => e.button === 0 && !e.metaKey && !e.ctrlKey && !e.shiftKey;

export const zoteroLink = (itemKey: string) => `zotero://select/library/items/${itemKey}`;
export const doiLink = (doi: string) => `https://doi.org/${doi}`;

/** A text of at most n characters, cut with an ellipsis. */
export const cut = (text: string, n: number) => (text.length > n ? text.slice(0, n - 2) + "…" : text);
