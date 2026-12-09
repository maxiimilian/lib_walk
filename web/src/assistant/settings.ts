// The assistant's settings: which of the server's LLMs to chat with (the local one or OpenRouter, set up in the
// server's config, which holds the API keys), the OpenRouter model and its reasoning effort. Remembered in this browser.

export type BackendId = "local" | "openrouter";
export type Effort = "" | "none" | "low" | "medium" | "high";
export type Backend = { id: BackendId; name: string; model: string; available: boolean };
export type Options = { backends: Backend[]; default: string };
export type ModelInfo = { id: string; name: string; prompt: number; completion: number; context: number | null };  // $ per million tokens
export type Settings = { backend: BackendId | ""; model: string; effort: Effort };

const KEY = "assistant-settings";

export function loadSettings(): Settings {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null");
    // Settings of the old assistant, which called the providers from the browser, held API keys: drop them.
    if (v?.providers) localStorage.removeItem(KEY);
    else if (v) return { backend: v.backend ?? "", model: v.model ?? "", effort: v.effort ?? "" };
  } catch { /* no storage */ }
  return { backend: "", model: "", effort: "" };
}

export function storeSettings(s: Settings) {
  try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* no storage: kept until the page reloads */ }
}

/** The LLM and model the next message (and the group names) go to: the one picked in the settings if the server
 * offers it, else the server's default if it answers, else the first that answers. */
export function choice(o: Options | null, s: Settings): { backend: Backend; model: string } | null {
  if (!o?.backends.length) return null;
  const answering = (x: Backend | undefined) => x?.available ? x : undefined;
  const b = o.backends.find(x => x.id === s.backend) ?? answering(o.backends.find(x => x.id === o.default))
    ?? o.backends.find(x => x.available) ?? o.backends[0];
  return { backend: b, model: b.id === "openrouter" ? s.model || b.model : b.model };
}

export async function fetchOptions(): Promise<Options> {
  const r = await fetch("/api/chat");
  if (!r.ok) throw new Error(`The server answered ${r.status}`);
  return r.json();
}

export async function fetchModels(): Promise<ModelInfo[]> {
  const r = await fetch("/api/chat/models");
  if (!r.ok) throw new Error(`The server answered ${r.status}`);
  const body: { models: ModelInfo[]; error?: string } = await r.json();
  if (body.error) throw new Error(body.error);
  return body.models;
}
